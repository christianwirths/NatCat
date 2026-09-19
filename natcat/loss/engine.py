"""Per-coverage loss engine over an OED :class:`~natcat.exposure.Portfolio`.

:class:`LossEngine` is the piece that ties the model together for one event: it
asks the hazard for a footprint over the portfolio coordinates, routes each
location to the vulnerability model that knows about it (data centres to
:class:`~natcat.vulnerability.datacentre.DataCentreModel`, everything else to
the curve library), applies the location policy terms, and returns a
:class:`LossResult` carrying ground-up and gross loss per location and per OED
coverage.

Three things worth knowing about the v1 engine:

* **One peril.** The loop is peril-keyed so that storm surge (``WSS``) or river
  flood (``ORF``) slot in once a hazard model for them exists, but any peril
  *configured on the engine* other than ``WTC`` raises
  :exc:`NotImplementedError` before a single number is computed. Hazards handed
  in for other perils are ignored, so one mapping can feed several engines. A
  hazard whose ``peril_type`` is ``'TC'`` is accepted for ``WTC``: ``TC`` is
  natcat's internal peril name, ``WTC`` the OED code.
* **One uniform per location per event.** When secondary uncertainty is on, the
  engine draws a single uniform variate per location and feeds it to every
  coverage and component of that location (decision Q16), so a site whose
  building is in the tail of its damage distribution has its contents and its
  M&E yard in the tail too, while different sites stay independent.
* **Business interruption is a data-centre feature in v1.** Coverage 4 is zero
  for every non-data-centre location, because natcat has no downtime model for
  ordinary property yet. It is a modelling gap, not a zero result.

Examples
--------
>>> from natcat.exposure import Portfolio, synthetic_portfolio
>>> from natcat.vulnerability import LibraryVulnerability
>>> portfolio = Portfolio.from_dataframe(synthetic_portfolio(50, seed=0))
>>> engine = LossEngine(LibraryVulnerability())
>>> result = engine.compute(hazard, portfolio, event_id="AL142018")  # doctest: +SKIP
>>> result.by_coverage()                                            # doctest: +SKIP
>>> result.gross <= result.ground_up                                # doctest: +SKIP
True
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from ..exposure.oed import PERIL_WTC, Coverage, OEDCodes
from ..exposure.portfolio import Portfolio
from ..financial.terms import apply_location_terms, check_type_codes, has_terms
from ..hazards.base import HazardModel
from ..vulnerability.base import VulnerabilityModel
from ..vulnerability.curve_library import LibraryVulnerability
from ..vulnerability.datacentre import DataCentreModel
from ..vulnerability.uncertainty import UncertaintyConfig, draw_uniform

__all__ = ["COVERAGES", "LossEngine", "LossResult", "warn_on_intensity_basis_mismatch"]

logger = logging.getLogger(__name__)

#: Coverages the engine reports, in order: Building, Other, Contents, BI.
COVERAGES: tuple[int, ...] = (
    int(Coverage.BUILDING),
    int(Coverage.OTHER),
    int(Coverage.CONTENTS),
    int(Coverage.BI),
)

#: Hazard ``peril_type`` values accepted for the OED peril ``WTC``.
_WTC_ALIASES: frozenset[str] = frozenset({"WTC", "TC"})

#: Column holding the modelled downtime, present whenever a data-centre model is configured.
BI_DAYS_COLUMN: str = "bi_days"


def warn_on_intensity_basis_mismatch(vulnerability: object, hazard: object) -> None:
    """Warn if a vulnerability model's wind basis is not the hazard's.

    A damage curve is a function of *a* wind speed. Feeding a curve fitted on
    the over-water 1-minute sustained wind with an over-land wind (or the
    reverse) is silently wrong by a large factor -- Hurricane Michael comes
    out at $0.90 B instead of $5.33 B -- because both are just knots and
    nothing in the arithmetic objects.

    Duck-typed on purpose, in both directions: only a vulnerability model that
    exposes ``check_intensity_basis`` is asked (today
    :class:`~natcat.vulnerability.EmanuelVulnerability`; the curve library has
    no basis of its own yet), and what it is asked about is any object with
    the optional ``land_surface`` / ``intensity_measure`` attributes. The
    default marine path -- a hazard with no land surface and a curve on the
    marine basis -- says nothing at all.

    Parameters
    ----------
    vulnerability : object
        The damage model. Anything without ``check_intensity_basis`` is
        skipped, including ``None``.
    hazard : object
        The hazard the intensities come from.
    """
    check = getattr(vulnerability, "check_intensity_basis", None)
    if callable(check):
        check(hazard)


def _ground_up_column(coverage: int) -> str:
    """Name of the ground-up column for one coverage."""
    return f"gu_{int(coverage)}"


def _gross_column(coverage: int) -> str:
    """Name of the gross column for one coverage."""
    return f"gross_{int(coverage)}"


def _tiv_column(coverage: int) -> str:
    """Name of the snapshotted TIV column for one coverage."""
    return f"tiv_{int(coverage)}"


@functools.cache
def _default_coverage_names() -> dict[int, str]:
    """Coverage names from the packaged OED code tables, loaded once."""
    codes = OEDCodes.load()
    return {coverage: codes.coverage_columns(coverage).name for coverage in COVERAGES}


def _integer_like(values: pd.Series) -> bool:
    """True if every string in ``values`` is a plain (possibly signed) integer."""
    if values.empty:
        return False
    return bool(values.str.fullmatch(r"-?\d+").all())


def _reconfigured(model, uncertainty: UncertaintyConfig | None):
    """Return ``model`` set up to use the engine's uncertainty configuration.

    The sampling itself happens inside the vulnerability models, each of which
    holds its own :class:`~natcat.vulnerability.uncertainty.UncertaintyConfig`.
    An engine built with an explicit ``uncertainty`` therefore hands the models
    a reconfigured copy, so that drawing the uniforms and using them cannot
    disagree. ``uncertainty=None`` leaves every model exactly as it was given.
    """
    if model is None or uncertainty is None or getattr(model, "uncertainty", None) is uncertainty:
        return model

    if isinstance(model, LibraryVulnerability):
        return LibraryVulnerability(model.library, peril=model.peril, uncertainty=uncertainty)

    if isinstance(model, DataCentreModel):
        return DataCentreModel(model.library, params=model.params, uncertainty=uncertainty)

    logger.warning(
        "%s carries its own uncertainty settings; the engine's UncertaintyConfig "
        "cannot be applied to it.",
        type(model).__name__,
    )
    return model


def _first_uncertainty(*candidates: object) -> UncertaintyConfig | None:
    """First non-``None`` uncertainty configuration among the candidates.

    A candidate is either an :class:`~natcat.vulnerability.uncertainty.UncertaintyConfig`
    itself or a model carrying one, so that an engine inherits the settings of
    whichever of its models was configured.
    """
    for candidate in candidates:
        if isinstance(candidate, UncertaintyConfig):
            return candidate
        found = getattr(candidate, "uncertainty", None)
        if found is not None:
            return found
    return None


@dataclass
class _PortfolioPlan:
    """Portfolio-constant quantities an engine reuses across events.

    Resolving them per event is ``O(N)`` work whose answer never changes, which
    an event set pays thousands of times over. The plan holds a strong reference
    to the portfolio it describes, so the ``id()`` it is keyed by cannot be
    recycled by a different object.
    """

    portfolio: Portfolio
    has_terms: bool
    terms_checked: bool = False
    covered: dict[str, NDArray[np.bool_]] = field(default_factory=dict)
    snapshot: dict[str, np.ndarray] | None = None


@dataclass
class LossResult:
    """Ground-up and gross loss of one event over one portfolio.

    Parameters
    ----------
    locations : pandas.DataFrame
        One row per portfolio location, in portfolio order, with columns
        ``LocNumber``, the exposure snapshot (``latitude``, ``longitude``,
        ``model_class``, ``tiv_1``..``tiv_4``), ``intensity_<peril>``,
        ``gu_1``..``gu_4``, ``gross_1``..``gross_4`` and, whenever a data-centre
        model is configured, ``bi_days`` (``NaN`` for non-data-centre rows). The
        snapshot is what the summaries read, so a result stays valid however the
        portfolio object is used afterwards.
    peril : str
        OED peril code the losses belong to, e.g. ``'WTC'``. Several modelled
        perils are joined with ``'+'``; an engine with no perils gives ``''``.
    event_id : str or None
        Identifier of the event, e.g. ``'AL142018'``. ``None`` for an unnamed
        footprint.
    library_version : str
        Version tag of the curve library the losses came from, so a stored
        result can be traced back to the curves that produced it.
    exposure : natcat.exposure.Portfolio
        The portfolio the losses were computed on, kept for reference only.
        Held by reference and never mutated.
    coverage_names : mapping of int to str, optional
        Human-readable coverage names for :meth:`by_coverage`. Defaults to the
        packaged OED code tables.

    Examples
    --------
    >>> import numpy as np, pandas as pd
    >>> from natcat.exposure import Portfolio
    >>> portfolio = Portfolio.from_records(
    ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0],
    ...     BuildingTIV=[1_000_000.0], ContentsTIV=[500_000.0]
    ... )
    >>> locations = pd.DataFrame(
    ...     {"LocNumber": ["1"], "latitude": [30.0], "longitude": [-85.0],
    ...      "model_class": ["RES"], "tiv_1": [1_000_000.0], "tiv_2": [0.0],
    ...      "tiv_3": [500_000.0], "tiv_4": [0.0], "intensity_WTC": [120.0],
    ...      "gu_1": [100_000.0], "gu_2": [0.0], "gu_3": [20_000.0], "gu_4": [0.0],
    ...      "gross_1": [80_000.0], "gross_2": [0.0], "gross_3": [20_000.0],
    ...      "gross_4": [0.0]}
    ... )
    >>> result = LossResult(locations, "WTC", "AL142018", "2026.09.1", portfolio)
    >>> result.ground_up, result.gross
    (120000.0, 100000.0)
    >>> result.by_coverage()["name"].tolist()
    ['Building', 'Other', 'Contents', 'BI']
    """

    locations: pd.DataFrame
    peril: str
    event_id: str | None
    library_version: str
    exposure: Portfolio
    coverage_names: Mapping[int, str] = field(default_factory=_default_coverage_names)

    def __repr__(self) -> str:
        event = self.event_id if self.event_id is not None else "unnamed"
        return (
            f"<LossResult {event} {self.peril}: {len(self.locations)} locations, "
            f"ground-up {self.ground_up:,.0f}, gross {self.gross:,.0f}>"
        )

    # -- totals ------------------------------------------------------------
    @property
    def intensity_column(self) -> str:
        """Name of the hazard-intensity column, e.g. ``'intensity_WTC'``."""
        return f"intensity_{self.peril}"

    @property
    def ground_up(self) -> float:
        """Total ground-up loss over every location and coverage."""
        return self._total(_ground_up_column)

    @property
    def gross(self) -> float:
        """Total gross loss (after location deductibles and limits)."""
        return self._total(_gross_column)

    def _total(self, namer: Callable[[int], str]) -> float:
        """Sum one family of coverage columns over the whole portfolio."""
        columns = [namer(coverage) for coverage in COVERAGES if namer(coverage) in self.locations]
        if not columns:
            return 0.0
        return float(self.locations[columns].to_numpy(dtype=np.float64).sum())

    # -- summaries ---------------------------------------------------------
    def by_coverage(self) -> pd.DataFrame:
        """Portfolio totals per OED coverage.

        Returns
        -------
        pandas.DataFrame
            Columns ``coverage``, ``name``, ``tiv``, ``ground_up``, ``gross``;
            one row per coverage 1-4, so the ``ground_up`` and ``gross``
            columns sum to :attr:`ground_up` and :attr:`gross`.

        Examples
        --------
        >>> result.by_coverage()   # doctest: +SKIP
        """
        names = self.coverage_names
        rows = [
            {
                "coverage": coverage,
                "name": names.get(coverage, _default_coverage_names()[coverage]),
                "tiv": float(self.locations[_tiv_column(coverage)].sum()),
                "ground_up": float(self.locations[_ground_up_column(coverage)].sum()),
                "gross": float(self.locations[_gross_column(coverage)].sum()),
            }
            for coverage in COVERAGES
        ]
        return pd.DataFrame(rows, columns=["coverage", "name", "tiv", "ground_up", "gross"])

    def by_model_class(self) -> pd.DataFrame:
        """Portfolio totals per natcat model class (``RES``, ``DC``, ...).

        Returns
        -------
        pandas.DataFrame
            Columns ``model_class``, ``n``, ``tiv``, ``ground_up``, ``gross``,
            sorted by model class. ``tiv`` is the sum of coverages 1-4.

        Examples
        --------
        >>> result.by_model_class()   # doctest: +SKIP
        """
        classes = self.locations["model_class"].to_numpy(dtype=object).astype(str)
        tiv = self._row_totals(_tiv_column)
        ground_up = self._row_totals(_ground_up_column)
        gross = self._row_totals(_gross_column)

        rows = []
        for model_class in sorted(set(classes.tolist())):
            selection = classes == model_class
            rows.append(
                {
                    "model_class": model_class,
                    "n": int(selection.sum()),
                    "tiv": float(tiv[selection].sum()),
                    "ground_up": float(ground_up[selection].sum()),
                    "gross": float(gross[selection].sum()),
                }
            )
        return pd.DataFrame(rows, columns=["model_class", "n", "tiv", "ground_up", "gross"])

    def _row_totals(self, namer: Callable[[int], str]) -> NDArray[np.float64]:
        """Per-location sum over the coverages of one family of columns."""
        columns = [namer(coverage) for coverage in COVERAGES]
        return self.locations[columns].to_numpy(dtype=np.float64).sum(axis=1)

    # -- exports -----------------------------------------------------------
    def to_legacy_frame(self) -> pd.DataFrame:
        """Return the result in the legacy single-coverage natcat shape.

        This is what :class:`~natcat.loss.LossCalculator` stores on
        :attr:`~natcat.loss.LossCalculator.results` so that code written against
        natcat < 0.2 -- notebooks, plots, the calibration helpers -- keeps
        working. Only the Building coverage is represented: ``damage_ratio`` is
        ``gu_1 / BuildingTIV`` (zero where the building TIV is zero) and
        ``loss`` is ``gu_1``.

        Everything comes from the snapshot on :attr:`locations`, so the frame is
        the exposure as it was when the event was computed. ``location_id`` is
        returned as integers when every ``LocNumber`` is integer-like, matching
        :meth:`Portfolio.to_legacy_frame
        <natcat.exposure.Portfolio.to_legacy_frame>`.

        Returns
        -------
        pandas.DataFrame
            Columns ``location_id``, ``latitude``, ``longitude``, ``tiv``,
            ``intensity``, ``damage_ratio``, ``loss``.

        Examples
        --------
        >>> result.to_legacy_frame().columns.tolist()   # doctest: +SKIP
        ['location_id', 'latitude', 'longitude', 'tiv', 'intensity', 'damage_ratio', 'loss']
        """
        loc_numbers = self.locations["LocNumber"].astype(str)
        location_id = (
            loc_numbers.to_numpy(dtype=np.int64)
            if _integer_like(loc_numbers)
            else loc_numbers.to_numpy(dtype=object)
        )
        building = self.locations[_tiv_column(Coverage.BUILDING)].to_numpy(dtype=np.float64)
        loss = self.locations[_ground_up_column(Coverage.BUILDING)].to_numpy(dtype=np.float64)
        intensity = (
            self.locations[self.intensity_column].to_numpy(dtype=np.float64)
            if self.intensity_column in self.locations
            else np.zeros(len(self.locations), dtype=np.float64)
        )
        return pd.DataFrame(
            {
                "location_id": location_id,
                "latitude": self.locations["latitude"].to_numpy(dtype=np.float64),
                "longitude": self.locations["longitude"].to_numpy(dtype=np.float64),
                "tiv": building,
                "intensity": intensity,
                "damage_ratio": np.divide(
                    loss, building, out=np.zeros_like(loss), where=building > 0.0
                ),
                "loss": loss,
            }
        )

    def to_elt_rows(self) -> pd.DataFrame:
        """Return one row per location and coverage, for an ELT sink.

        Returns
        -------
        pandas.DataFrame
            Long format with columns ``event_id``, ``LocNumber``, ``coverage``,
            ``ground_up``, ``gross``; ``4 * len(locations)`` rows, ordered by
            coverage then location. ``event_id`` is a pandas ``string`` column,
            empty where the result carries no identifier.

        Examples
        --------
        >>> len(result.to_elt_rows()) == 4 * len(result.locations)   # doctest: +SKIP
        True
        """
        loc_numbers = self.locations["LocNumber"].to_numpy()
        event_id = pd.array(
            np.full(len(loc_numbers), self.event_id if self.event_id is not None else ""),
            dtype="string",
        )
        blocks = [
            pd.DataFrame(
                {
                    "event_id": event_id,
                    "LocNumber": loc_numbers,
                    "coverage": coverage,
                    "ground_up": self.locations[_ground_up_column(coverage)].to_numpy(
                        dtype=np.float64
                    ),
                    "gross": self.locations[_gross_column(coverage)].to_numpy(dtype=np.float64),
                }
            )
            for coverage in COVERAGES
        ]
        return pd.concat(blocks, ignore_index=True)


class LossEngine:
    """Compute per-coverage ground-up and gross loss for one event.

    Parameters
    ----------
    vulnerability : LibraryVulnerability or VulnerabilityModel
        The damage functions. A
        :class:`~natcat.vulnerability.curve_library.LibraryVulnerability` gives
        the full per-coverage treatment; any other
        :class:`~natcat.vulnerability.base.VulnerabilityModel` is driven through
        the legacy single-curve interface on the Building coverage only (see
        Notes).
    perils : sequence of str, default ``('WTC',)``
        OED peril codes to model. Anything but ``'WTC'`` raises
        :exc:`NotImplementedError`; the argument exists so that the call site
        reads the same once surge and flood are implemented. An empty sequence
        models nothing and gives a zero result.
    datacentre : DataCentreModel, optional
        Model for ``OccupancyCode`` 2306 locations. ``None`` routes data centres
        through the curve library like any other occupancy, which gives them
        building and contents damage but no business interruption.
    uncertainty : UncertaintyConfig, optional
        Secondary-uncertainty settings. Defaults to the ``uncertainty``
        attribute of ``vulnerability``, then of ``datacentre``, so an engine
        inherits the configuration of the models it was given. Whichever
        configuration wins is pushed onto *both* models, so that drawing the
        uniforms and using them cannot disagree.
    apply_terms : bool, default True
        Whether location deductibles and limits are applied. ``False`` makes
        gross equal ground-up everywhere the peril is covered.

    Attributes
    ----------
    perils : tuple of str
        The peril codes as OED spells them, upper-cased, with natcat's ``TC``
        mapped onto ``WTC``.
    uncertainty : UncertaintyConfig or None
        The resolved secondary-uncertainty settings.

    Raises
    ------
    TypeError
        If secondary uncertainty is configured but ``vulnerability`` is not a
        :class:`~natcat.vulnerability.curve_library.LibraryVulnerability`: the
        legacy single-curve interface has no way to use the uniforms.

    Notes
    -----
    With a legacy :class:`~natcat.vulnerability.base.VulnerabilityModel` the
    engine calls ``damage_ratio(intensity, None, tiv=BuildingTIV)``: construction
    classes are not passed, because the legacy interface takes free-text strings
    that the OED portfolio no longer carries. Models with a per-construction
    parameter table and no default (for instance
    :class:`~natcat.vulnerability.wind.WindVulnerability`) will therefore raise;
    use a :class:`~natcat.vulnerability.curve_library.LibraryVulnerability` for
    OED portfolios.

    Examples
    --------
    >>> from natcat.exposure import Portfolio, synthetic_portfolio
    >>> from natcat.vulnerability import LibraryVulnerability
    >>> engine = LossEngine(LibraryVulnerability())
    >>> engine.perils
    ('WTC',)
    >>> engine.compute(hazard, Portfolio.from_dataframe(synthetic_portfolio(10)))  # doctest: +SKIP
    """

    def __init__(
        self,
        vulnerability: LibraryVulnerability | VulnerabilityModel,
        *,
        perils: Sequence[str] = (PERIL_WTC,),
        datacentre: DataCentreModel | None = None,
        uncertainty: UncertaintyConfig | None = None,
        apply_terms: bool = True,
    ) -> None:
        self.perils = tuple(self._normalise_peril(peril) for peril in perils)
        self.uncertainty = _first_uncertainty(uncertainty, vulnerability, datacentre)
        if self.uncertainty is not None and not isinstance(vulnerability, LibraryVulnerability):
            raise TypeError(
                f"Secondary uncertainty requires a LibraryVulnerability; got "
                f"{type(vulnerability).__name__}, whose single-curve interface cannot take "
                f"the uniform variates. Drop the UncertaintyConfig or pass a "
                f"LibraryVulnerability."
            )
        self.vulnerability = _reconfigured(vulnerability, self.uncertainty)
        self.datacentre = _reconfigured(datacentre, self.uncertainty)
        self.apply_terms = bool(apply_terms)
        self._rng = (
            np.random.default_rng(self.uncertainty.seed)  # type: ignore[union-attr]
            if self._sampling
            else None
        )
        self._plans: dict[int, _PortfolioPlan] = {}

    def __repr__(self) -> str:
        return (
            f"LossEngine(perils={self.perils}, "
            f"datacentre={'on' if self.datacentre is not None else 'off'}, "
            f"uncertainty={'on' if self._sampling else 'off'}, terms={self.apply_terms})"
        )

    @property
    def _sampling(self) -> bool:
        """Whether secondary uncertainty is switched on for this engine."""
        return self.uncertainty is not None and self.uncertainty.enabled

    # -- peril plumbing ----------------------------------------------------
    def _hazard_map(self, hazards: Mapping[str, HazardModel]) -> dict[str, HazardModel]:
        """Normalise the keys of a peril-to-hazard mapping.

        Hazards for perils the engine does not model are kept out of the way
        rather than rejected: a caller may hold one mapping for a whole event
        set and point several engines at it.

        Raises
        ------
        ValueError
            If two keys mean the same peril, e.g. ``'TC'`` and ``'WTC'``.
        """
        available: dict[str, HazardModel] = {}
        source: dict[str, str] = {}
        for key, value in hazards.items():
            code = self._normalise_peril(key)
            if code in available:
                raise ValueError(
                    f"Hazard mapping keys {source[code]!r} and {key!r} both mean peril "
                    f"{code!r}; pass one hazard model per peril."
                )
            available[code] = value
            source[code] = str(key)

        ignored = sorted(set(available) - set(self.perils))
        if ignored:
            logger.debug("Ignoring hazard model(s) for unmodelled peril(s) %s.", ignored)
        return available

    def _resolve_hazard(
        self,
        hazards: HazardModel | Mapping[str, HazardModel],
        peril: str,
    ) -> HazardModel:
        """Pick the hazard modelling ``peril`` out of the argument.

        Raises
        ------
        KeyError
            If a mapping was given and it has no hazard for ``peril``.
        ValueError
            If a single hazard model was given whose ``peril_type`` is not the
            requested peril, or if a mapping keys two hazards to one peril.
        """
        if isinstance(hazards, Mapping):
            available = self._hazard_map(hazards)
            if peril not in available:
                raise KeyError(
                    f"No hazard model given for peril {peril!r}; got {sorted(available)}."
                )
            return available[peril]

        found = self._normalise_peril(hazards.peril_type)
        if found != peril:
            raise ValueError(
                f"Hazard model has peril_type {hazards.peril_type!r}, which is not the "
                f"modelled peril {peril!r}. Pass a mapping of peril to hazard instead."
            )
        return hazards

    @staticmethod
    def _normalise_peril(peril: str) -> str:
        """Upper-case a peril code and map natcat's ``TC`` onto OED's ``WTC``."""
        code = str(peril).strip().upper()
        return PERIL_WTC if code in _WTC_ALIASES else code

    def _check_perils(self) -> None:
        """Reject every configured peril natcat cannot model, before any computation.

        Raises
        ------
        NotImplementedError
            For any engine peril other than ``WTC``. Hazards handed in for
            other perils are ignored, not rejected.
        """
        for peril in self.perils:
            if self._normalise_peril(peril) != PERIL_WTC:
                raise NotImplementedError(
                    f"Peril {peril!r} has no hazard/vulnerability implementation yet; "
                    f"only {PERIL_WTC!r} (tropical cyclone wind) is modelled."
                )

    # -- portfolio-constant plumbing ---------------------------------------
    def _plan(self, portfolio: Portfolio) -> _PortfolioPlan:
        """Return (building once) the cached constants for one portfolio."""
        cached = self._plans.get(id(portfolio))
        if cached is not None and cached.portfolio is portfolio:
            return cached
        plan = _PortfolioPlan(portfolio=portfolio, has_terms=has_terms(portfolio))
        self._plans[id(portfolio)] = plan
        return plan

    @staticmethod
    def _covered(plan: _PortfolioPlan, peril: str) -> NDArray[np.bool_]:
        """Per-location peril-cover mask, resolved once per portfolio and peril."""
        mask = plan.covered.get(peril)
        if mask is None:
            mask = np.asarray(plan.portfolio.covers(peril), dtype=bool)
            plan.covered[peril] = mask
        return mask

    @staticmethod
    def _snapshot(plan: _PortfolioPlan) -> dict[str, np.ndarray]:
        """Exposure columns copied onto every result, built once per portfolio."""
        if plan.snapshot is None:
            portfolio = plan.portfolio
            coords = portfolio.coords
            snapshot: dict[str, np.ndarray] = {
                "LocNumber": portfolio.loc_numbers,
                "latitude": coords[:, 0],
                "longitude": coords[:, 1],
                "model_class": np.asarray(portfolio.model_class, dtype=object).astype(str),
            }
            for coverage in COVERAGES:
                snapshot[_tiv_column(coverage)] = portfolio.tiv(coverage)
            plan.snapshot = snapshot
        return plan.snapshot

    # -- ground-up ---------------------------------------------------------
    def _uniform(
        self,
        n_locations: int,
        rng: np.random.Generator | None,
    ) -> NDArray[np.float64] | None:
        """One uniform variate per location, shared across every coverage.

        Returns ``None`` in deterministic mode, which skips the beta sampling
        downstream entirely.
        """
        if not self._sampling:
            return None
        generator = rng if rng is not None else self._rng
        if generator is None:  # pragma: no cover - defensive
            generator = np.random.default_rng()
        return draw_uniform(generator, n_locations)

    def _library_ground_up(
        self,
        model: LibraryVulnerability,
        intensity: NDArray[np.float64],
        portfolio: Portfolio,
        mask: NDArray[np.bool_],
        uniform: NDArray[np.float64] | None,
        ground_up: dict[int, NDArray[np.float64]],
    ) -> None:
        """Add curve-library ground-up loss for the masked locations, in place.

        Coverage 2 (Other) is evaluated with the *building* curve, because the
        library keys damage functions on the physical component, not on the
        accounting split: appurtenant structures fail like the envelope they
        stand next to. Coverage 4 (BI) stays zero -- natcat has a downtime model
        for data centres only.
        """
        building = model.coverage_damage_ratio(
            intensity, portfolio, Coverage.BUILDING, uniform=uniform, mask=mask
        )
        contents = model.coverage_damage_ratio(
            intensity, portfolio, Coverage.CONTENTS, uniform=uniform, mask=mask
        )
        ground_up[int(Coverage.BUILDING)] += portfolio.tiv(Coverage.BUILDING) * building
        ground_up[int(Coverage.OTHER)] += portfolio.tiv(Coverage.OTHER) * building
        ground_up[int(Coverage.CONTENTS)] += portfolio.tiv(Coverage.CONTENTS) * contents

    def _legacy_ground_up(
        self,
        model: VulnerabilityModel,
        intensity: NDArray[np.float64],
        portfolio: Portfolio,
        mask: NDArray[np.bool_],
        ground_up: dict[int, NDArray[np.float64]],
    ) -> None:
        """Add single-curve ground-up loss on the Building coverage, in place."""
        building_tiv = portfolio.tiv(Coverage.BUILDING)
        ratios = np.asarray(
            model.damage_ratio(intensity, None, tiv=building_tiv), dtype=np.float64
        ).ravel()
        ground_up[int(Coverage.BUILDING)] += np.where(mask, ratios * building_tiv, 0.0)

    def _datacentre_ground_up(
        self,
        intensity: NDArray[np.float64],
        portfolio: Portfolio,
        mask: NDArray[np.bool_],
        uniform: NDArray[np.float64] | None,
        ground_up: dict[int, NDArray[np.float64]],
        bi_days: NDArray[np.float64],
    ) -> None:
        """Scatter the data-centre losses and downtime into the full-length arrays.

        ``ground_up`` and ``bi_days`` are written in place on the masked rows;
        rows outside ``mask`` keep whatever they had, ``NaN`` for ``bi_days``.
        """
        assert self.datacentre is not None  # narrowed by the caller
        losses, _components, downtime = self.datacentre.coverage_losses_detailed(
            intensity, portfolio, mask, uniform=uniform
        )
        for coverage, values in losses.items():
            ground_up[int(coverage)][mask] += np.asarray(values, dtype=np.float64).ravel()
        bi_days[mask] = np.asarray(downtime.bi_days, dtype=np.float64).ravel()

    # -- public API --------------------------------------------------------
    def compute(
        self,
        hazards: HazardModel | Mapping[str, HazardModel],
        portfolio: Portfolio,
        *,
        event_id: str | None = None,
        rng: np.random.Generator | None = None,
    ) -> LossResult:
        """Compute ground-up and gross loss for one event.

        Parameters
        ----------
        hazards : HazardModel or mapping of str to HazardModel
            The footprint. A bare hazard model is taken to be the ``WTC``
            hazard (its ``peril_type`` may be either ``'WTC'`` or natcat's
            ``'TC'``); a mapping is keyed by OED peril code, and entries for
            perils this engine does not model are ignored.
        portfolio : natcat.exposure.Portfolio
            The exposure. Never mutated.
        event_id : str, optional
            Identifier carried through onto the result and the ELT rows.
        rng : numpy.random.Generator, optional
            Source of randomness for secondary uncertainty. ``None`` uses the
            engine's own generator, seeded from the
            :class:`~natcat.vulnerability.uncertainty.UncertaintyConfig` and
            advanced by every call, so a whole event set stays reproducible.

        Returns
        -------
        LossResult
            Per-location, per-coverage ground-up and gross loss.

        Raises
        ------
        NotImplementedError
            If a peril configured on the engine is not ``WTC``. Raised before
            the footprint is computed.
        TypeError
            If ``portfolio`` is not a :class:`~natcat.exposure.Portfolio`.
        KeyError
            If a peril mapping has no entry for a modelled peril.
        ValueError
            If a single hazard model models a different peril, or a mapping
            keys two hazard models to the same peril.

        Warns
        -----
        UserWarning
            If the vulnerability model (or the data-centre model) knows which
            wind basis it was calibrated on and the hazard produces another
            one; see :func:`warn_on_intensity_basis_mismatch`.

        Notes
        -----
        Locations whose ``LocPerilsCovered`` excludes the peril still get a
        ground-up loss -- the building is damaged whether or not the policy
        responds -- but their gross loss is forced to zero.

        Examples
        --------
        >>> engine.compute(hazard, portfolio, event_id="AL142018")   # doctest: +SKIP
        """
        if not isinstance(portfolio, Portfolio):
            raise TypeError(
                f"LossEngine needs a natcat Portfolio, got {type(portfolio).__name__}. "
                f"Use Portfolio.from_dataframe() to adapt a legacy natcat frame."
            )
        self._check_perils()

        n_locations = len(portfolio)
        plan = self._plan(portfolio)
        uniform = self._uniform(n_locations, rng)
        ground_up = {coverage: np.zeros(n_locations, dtype=np.float64) for coverage in COVERAGES}
        intensities: dict[str, NDArray[np.float64]] = {}

        bi_days: NDArray[np.float64] | None = (
            np.full(n_locations, np.nan, dtype=np.float64) if self.datacentre is not None else None
        )
        is_datacentre = np.asarray(portfolio.is_datacentre, dtype=bool)
        modelled_as_dc = is_datacentre & (self.datacentre is not None)
        conventional = ~modelled_as_dc

        for peril in self.perils:
            # Only WTC gets here: _check_perils() rejected everything else.
            hazard = self._resolve_hazard(hazards, peril)
            warn_on_intensity_basis_mismatch(self.vulnerability, hazard)
            warn_on_intensity_basis_mismatch(self.datacentre, hazard)
            intensity = np.asarray(
                hazard.compute_intensity(portfolio.coords), dtype=np.float64
            ).ravel()
            if intensity.shape != (n_locations,):
                raise ValueError(
                    f"Hazard returned {intensity.shape} intensities for {n_locations} locations."
                )
            intensities[peril] = intensity

            if conventional.any():
                if isinstance(self.vulnerability, LibraryVulnerability):
                    self._library_ground_up(
                        self.vulnerability, intensity, portfolio, conventional, uniform, ground_up
                    )
                else:
                    self._legacy_ground_up(
                        self.vulnerability, intensity, portfolio, conventional, ground_up
                    )

            if modelled_as_dc.any():
                assert bi_days is not None  # allocated with the data-centre model
                self._datacentre_ground_up(
                    intensity, portfolio, modelled_as_dc, uniform, ground_up, bi_days
                )

        gross = self._apply_terms(ground_up, plan)
        return self._build_result(plan, event_id, intensities, ground_up, gross, bi_days)

    def _apply_terms(
        self,
        ground_up: Mapping[int, NDArray[np.float64]],
        plan: _PortfolioPlan,
    ) -> dict[int, NDArray[np.float64]]:
        """Turn ground-up loss into gross loss: policy terms, then the peril mask.

        A location covered for none of the modelled perils pays no gross loss;
        with a single modelled peril -- all natcat does today -- that is exactly
        the ``LocPerilsCovered`` test.
        """
        portfolio = plan.portfolio
        if self.apply_terms and plan.has_terms:
            if not plan.terms_checked:
                # Validate once per portfolio: the codes cannot change under us.
                check_type_codes(portfolio, COVERAGES)
                plan.terms_checked = True
            gross = apply_location_terms(
                dict(ground_up), portfolio, coverages=COVERAGES, validate=False
            )
        else:
            gross = {int(coverage): values.copy() for coverage, values in ground_up.items()}

        if not self.perils:
            return gross

        covered = self._covered(plan, self.perils[0])
        for peril in self.perils[1:]:
            covered = covered | self._covered(plan, peril)
        if not covered.all():
            for coverage in gross:
                gross[coverage] = np.where(covered, gross[coverage], 0.0)
        return gross

    @property
    def library_version(self) -> str:
        """Version of the curve library behind the vulnerability model, if any."""
        library = getattr(self.vulnerability, "library", None)
        return str(getattr(library, "version", ""))

    def _build_result(
        self,
        plan: _PortfolioPlan,
        event_id: str | None,
        intensities: Mapping[str, NDArray[np.float64]],
        ground_up: Mapping[int, NDArray[np.float64]],
        gross: Mapping[int, NDArray[np.float64]],
        bi_days: NDArray[np.float64] | None,
    ) -> LossResult:
        """Assemble the per-location frame and wrap it in a :class:`LossResult`.

        The exposure columns the summaries need -- coordinates, model class and
        the per-coverage TIVs -- are snapshotted here, so the result is a
        self-contained record of the event rather than a view onto a live
        portfolio.
        """
        portfolio = plan.portfolio
        columns: dict[str, np.ndarray] = dict(self._snapshot(plan))
        for peril, intensity in intensities.items():
            columns[f"intensity_{peril}"] = intensity
        for coverage in COVERAGES:
            columns[_ground_up_column(coverage)] = ground_up[coverage]
        for coverage in COVERAGES:
            columns[_gross_column(coverage)] = gross[coverage]
        if bi_days is not None:
            columns[BI_DAYS_COLUMN] = bi_days

        codes = portfolio.codes
        return LossResult(
            locations=pd.DataFrame(columns),
            peril="+".join(self.perils),
            event_id=event_id,
            library_version=self.library_version,
            exposure=portfolio,
            coverage_names={
                coverage: codes.coverage_columns(coverage).name for coverage in COVERAGES
            },
        )
