"""Multi-year loss simulation over a synthetic event set."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike

from ..exposure.portfolio import Portfolio
from ..hazards.tropical_cyclone import TropicalCycloneHazard
from ..stochastic.catalog import SyntheticTCCatalog
from ..tracks.processing import (
    DEFAULT_TRACK_FREQ,
    add_heading,
    add_translation_velocity,
    interpolate_track,
    truncate_after_hurricane,
)
from ..vulnerability.base import DamageRatios, VulnerabilityModel
from ..vulnerability.curve_library import LibraryVulnerability
from ..vulnerability.uncertainty import UncertaintyConfig
from .engine import LossEngine
from .sink import ELTSink

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..vulnerability.datacentre import DataCentreModel

__all__ = ["SimulationResults", "LossSimulator"]

logger = logging.getLogger(__name__)


class _LegacyConstructionVulnerability(VulnerabilityModel):
    """Feed per-location construction classes to a legacy damage function.

    :class:`~natcat.loss.engine.LossEngine` calls a legacy
    :class:`~natcat.vulnerability.base.VulnerabilityModel` with
    ``construction_types=None``, because an OED
    :class:`~natcat.exposure.Portfolio` carries numeric construction codes
    rather than the free-text classes those models expect. The classes are
    recoverable either way -- straight from a legacy frame's ``construction``
    column, or from
    :attr:`Portfolio.construction_class <natcat.exposure.Portfolio.construction_class>`
    through :attr:`OEDCodes.legacy_construction_names
    <natcat.exposure.oed.OEDCodes.legacy_construction_names>` -- so this adapter
    supplies them and the losses stay bit-for-bit what natcat < 0.2 produced,
    whichever exposure type the simulator was handed. It is what lets models
    such as :class:`~natcat.vulnerability.wind.WindVulnerability`, which have no
    default class and would otherwise raise, run on an OED portfolio at all.

    Parameters
    ----------
    model : natcat.vulnerability.VulnerabilityModel
        The wrapped damage function.
    construction : numpy.ndarray
        ``(N,)`` per-location legacy construction classes, in portfolio order.

    Attributes
    ----------
    uncertainty : None
        Always ``None``: a legacy damage function has no secondary-uncertainty
        configuration of its own, and the adapter adds none.
    """

    def __init__(self, model: VulnerabilityModel, construction: np.ndarray) -> None:
        self.model = model
        self.construction = np.asarray(construction, dtype=object)

    def damage_ratio(
        self,
        intensity: ArrayLike,
        construction_types: ArrayLike | None = None,
        *,
        tiv: ArrayLike | None = None,
    ) -> DamageRatios:
        """Delegate to the wrapped model, defaulting to the stored classes."""
        classes = self.construction if construction_types is None else construction_types
        return self.model.damage_ratio(intensity, classes, tiv=tiv)

    @property
    def params(self) -> dict[str, float]:
        """The wrapped model's calibratable parameters."""
        return self.model.params

    def with_params(self, **updates: float) -> _LegacyConstructionVulnerability:
        """Return a copy wrapping the re-parameterised model.

        Parameters
        ----------
        **updates : float
            Parameters passed straight to the wrapped model's
            :meth:`~natcat.vulnerability.base.VulnerabilityModel.with_params`.

        Returns
        -------
        _LegacyConstructionVulnerability
            A new adapter over the updated model, with the same construction
            classes, so calibration keeps working through the wrapper.
        """
        return type(self)(self.model.with_params(**updates), self.construction)

    @property
    def uncertainty(self) -> None:
        """``None``; the wrapped legacy model never samples."""
        return None

    def __repr__(self) -> str:
        return f"_LegacyConstructionVulnerability({self.model!r})"


@dataclass
class SimulationResults:
    """Per-year and per-event losses from a :class:`LossSimulator` run.

    Attributes
    ----------
    annual_losses : numpy.ndarray
        Shape ``(n_years,)`` aggregate **gross** loss for each simulated year.
    max_event_losses : numpy.ndarray
        Shape ``(n_years,)`` largest single-event gross loss per year; ``0`` for
        years with no landfalling storm.
    events : pandas.DataFrame
        One row per contributing event, columns ``year``, ``storm_id``,
        ``ground_up``, ``gross``, ``loss``. ``loss`` is an alias of ``gross``
        kept for backwards compatibility with natcat < 0.2, where the simulator
        reported ground-up loss under that name; on a portfolio without policy
        terms the two are equal.
    tracks : dict
        Maps ``(year, storm_id)`` to the processed track of every storm that
        reached the portfolio. Empty when the run was made with
        ``keep_tracks=False``.
    n_years : int
        Number of simulated years.
    ground_up_annual_losses : numpy.ndarray or None
        Shape ``(n_years,)`` aggregate ground-up loss per year, or ``None`` for
        results built without it.

    Examples
    --------
    >>> results = SimulationResults(np.array([1.0, 3.0]), np.array([1.0, 2.0]),
    ...                             pd.DataFrame(), n_years=2)
    >>> results.aal
    2.0
    """

    annual_losses: np.ndarray
    max_event_losses: np.ndarray
    events: pd.DataFrame
    tracks: dict[tuple[int, str], pd.DataFrame] = field(default_factory=dict)
    n_years: int = 0
    ground_up_annual_losses: np.ndarray | None = None

    @property
    def aal(self) -> float:
        """Average annual gross loss over the simulated years."""
        if self.n_years == 0:
            return 0.0
        return float(np.mean(self.annual_losses))

    @property
    def aal_ground_up(self) -> float:
        """Average annual ground-up loss, or :attr:`aal` when none was recorded."""
        if self.ground_up_annual_losses is None:
            return self.aal
        if self.n_years == 0:
            return 0.0
        return float(np.mean(self.ground_up_annual_losses))

    def to_frame(self) -> pd.DataFrame:
        """Return the per-year losses as a DataFrame.

        Returns
        -------
        pandas.DataFrame
            Columns ``year``, ``annual_loss``, ``max_event_loss`` and, when
            ground-up losses were recorded, ``annual_ground_up``.
        """
        columns: dict[str, np.ndarray] = {
            "year": np.arange(self.n_years),
            "annual_loss": self.annual_losses,
            "max_event_loss": self.max_event_losses,
        }
        if self.ground_up_annual_losses is not None:
            columns["annual_ground_up"] = self.ground_up_annual_losses
        return pd.DataFrame(columns)

    def __repr__(self) -> str:
        return (
            f"SimulationResults(n_years={self.n_years}, n_events={len(self.events)}, "
            f"aal={self.aal:,.0f})"
        )


class LossSimulator:
    """Run a synthetic catalog through the loss pipeline, year by year.

    Storms whose track never enters the portfolio bounding box (expanded by
    ``buffer_deg``) are skipped before any wind field is evaluated. Every storm
    that does reach it goes through :class:`~natcat.loss.engine.LossEngine`, so
    a run produces per-coverage ground-up *and* gross loss; only the per-event
    totals are kept in memory, with the detailed rows streamed to ``sink``
    (decision Q17 of the design).

    Parameters
    ----------
    catalog : natcat.stochastic.SyntheticTCCatalog
        Fitted stochastic catalog.
    portfolio : natcat.exposure.Portfolio or pandas.DataFrame
        Exposure. A legacy natcat frame (``latitude``, ``longitude``, ``tiv``,
        optional ``construction``) is converted once with
        :meth:`Portfolio.from_dataframe <natcat.exposure.Portfolio.from_dataframe>`
        and gives the same losses it always did. Never mutated.
    vulnerability : natcat.vulnerability.VulnerabilityModel
        Damage function. A
        :class:`~natcat.vulnerability.curve_library.LibraryVulnerability` gives
        the full per-coverage treatment; any other model is driven through the
        legacy single-curve interface on the Building coverage.
    buffer_deg : float, default 5.0
        Degrees of padding around the portfolio bounding box.
    freq : str, default DEFAULT_TRACK_FREQ ('5min')
        Time step the synthetic tracks are interpolated to before the wind
        field is evaluated. The footprint is a maximum over discrete track
        positions, so a coarse step under-samples compact storms and biases
        losses low: on the Florida LitPop portfolio a 1-hour step gives about
        25 % less AAL than 5 minutes (and a thinner tail) for roughly one
        eighth of the run time. Use ``'1h'`` for quick exploration only.
    truncate_after_hurricane : bool, default False
        Cut each synthetic track after its last fix at or above hurricane
        strength (``max_wind_speed_kt >= 64``) before evaluating the wind
        field, mirroring :func:`natcat.tracks.prepare_track`. Storms that
        never reach hurricane strength are kept in full.
    seed : int, optional
        If given, makes the whole run reproducible: it re-seeds the catalog's
        generator *and*, when ``uncertainty`` was given without a seed of its
        own, supplies the engine's secondary-uncertainty seed as an independent
        child of it (:class:`numpy.random.SeedSequence`). An
        ``UncertaintyConfig`` that carries its own ``seed`` is left untouched,
        so it keeps drawing the same damage ratios across catalogs.
    hazard_params : mapping, optional
        Extra keyword arguments for every
        :class:`~natcat.hazards.TropicalCycloneHazard` the run builds, e.g.
        ``{"decay_exponent": 0.7, "asymmetry_factor": 0.3, "chunk_size": 500_000}``.
        Sensitivity studies on the wind field are run by varying this.
    datacentre : natcat.vulnerability.DataCentreModel, optional
        Model for ``OccupancyCode`` 2306 locations. When it is ``None`` and
        ``vulnerability`` is a
        :class:`~natcat.vulnerability.curve_library.LibraryVulnerability`, a
        :class:`~natcat.vulnerability.datacentre.DataCentreModel` is built on
        the same curve library automatically, so data centres in the portfolio
        get their components and business interruption rather than being
        treated as generic buildings. Pass a model explicitly to override the
        parameters, or keep a legacy vulnerability model to switch it off.
    uncertainty : natcat.vulnerability.UncertaintyConfig, optional
        Secondary-uncertainty settings. ``None`` (the default) is deterministic.
    sink : ELTSink, optional
        Destination for the per-location, per-coverage rows of every event, e.g.
        a :class:`~natcat.loss.ParquetELTSink`. ``None`` keeps event totals
        only. The sink is closed when :meth:`run` finishes.
    apply_terms : bool, default True
        Whether location deductibles and limits are applied. ``False`` makes
        gross loss equal ground-up loss.
    keep_tracks : bool, default True
        Whether :attr:`SimulationResults.tracks` keeps the processed track of
        every contributing storm. Those tracks are the interpolated ones, which
        are large: a ten-day storm at the default 5-minute step is about
        390 KB, so a long run can hold hundreds of megabytes of them long after
        the losses are computed. Pass ``False`` for production runs that only
        need the losses; ``results.tracks`` is then empty.

    Attributes
    ----------
    portfolio : natcat.exposure.Portfolio
        The exposure, always as an OED portfolio.
    engine : natcat.loss.engine.LossEngine
        The engine used for every event, built once.
    uncertainty : natcat.vulnerability.UncertaintyConfig or None
        The configuration actually handed to the engine, i.e. the one passed in
        with its ``seed`` filled in from ``seed`` when it had none.
    results : SimulationResults or None
        Output of the most recent :meth:`run`, or ``None`` before the first one
        and while one is in flight.

    Examples
    --------
    >>> simulator = LossSimulator(catalog, portfolio, vulnerability)  # doctest: +SKIP
    >>> results = simulator.run(1000)                                 # doctest: +SKIP
    >>> results.aal                                                   # doctest: +SKIP
    """

    def __init__(
        self,
        catalog: SyntheticTCCatalog,
        portfolio: Portfolio | pd.DataFrame,
        vulnerability: VulnerabilityModel,
        *,
        buffer_deg: float = 5.0,
        freq: str = DEFAULT_TRACK_FREQ,
        truncate_after_hurricane: bool = False,
        seed: int | None = None,
        hazard_params: Mapping[str, Any] | None = None,
        datacentre: DataCentreModel | None = None,
        uncertainty: UncertaintyConfig | None = None,
        sink: ELTSink | None = None,
        apply_terms: bool = True,
        keep_tracks: bool = True,
    ) -> None:
        self.catalog = catalog
        self.vulnerability = vulnerability
        self.buffer_deg = float(buffer_deg)
        self.freq = freq
        self.truncate_after_hurricane = truncate_after_hurricane
        self.hazard_params: dict[str, Any] = dict(hazard_params or {})
        self.sink = sink
        self.keep_tracks = bool(keep_tracks)
        if seed is not None:
            self.catalog.rng = np.random.default_rng(seed)
        self.uncertainty = self._seeded_uncertainty(uncertainty, seed)

        self.portfolio = self._as_portfolio(portfolio)
        lat_min, lat_max, lon_min, lon_max = self.portfolio.bounds
        self.lat_min = lat_min - self.buffer_deg
        self.lat_max = lat_max + self.buffer_deg
        self.lon_min = lon_min - self.buffer_deg
        self.lon_max = lon_max + self.buffer_deg

        self.engine = LossEngine(
            self._engine_vulnerability(portfolio),
            datacentre=self._resolve_datacentre(datacentre, self.uncertainty),
            uncertainty=self.uncertainty,
            apply_terms=apply_terms,
        )

        self.results: SimulationResults | None = None

    # -- construction helpers ---------------------------------------------
    @staticmethod
    def _as_portfolio(portfolio: Portfolio | pd.DataFrame) -> Portfolio:
        """Adapt the exposure argument to an OED portfolio, exactly once."""
        if isinstance(portfolio, Portfolio):
            return portfolio
        if not isinstance(portfolio, pd.DataFrame):
            raise TypeError(
                f"portfolio must be a natcat Portfolio or a pandas DataFrame, "
                f"got {type(portfolio).__name__}."
            )
        return Portfolio.from_dataframe(portfolio)

    @staticmethod
    def _seeded_uncertainty(
        uncertainty: UncertaintyConfig | None,
        seed: int | None,
    ) -> UncertaintyConfig | None:
        """Give an unseeded uncertainty configuration a child of the run seed.

        The engine seeds its generator from
        :attr:`UncertaintyConfig.seed <natcat.vulnerability.UncertaintyConfig.seed>`,
        which defaults to ``None``, so without this the simulator's ``seed``
        would reproduce the catalog but not the damage-ratio draws.

        Parameters
        ----------
        uncertainty : natcat.vulnerability.UncertaintyConfig or None
            The configuration as the caller gave it.
        seed : int or None
            The simulator's seed.

        Returns
        -------
        natcat.vulnerability.UncertaintyConfig or None
            ``uncertainty`` unchanged when it is ``None``, already carries a
            seed, or there is no run seed; otherwise a copy seeded from an
            independent child of ``seed``, so the catalog and the secondary
            uncertainty consume separate random streams.
        """
        if uncertainty is None or seed is None or uncertainty.seed is not None:
            return uncertainty
        child = int(np.random.SeedSequence(seed).generate_state(1, dtype=np.uint32)[0])
        return replace(uncertainty, seed=child)

    def _engine_vulnerability(self, portfolio: Portfolio | pd.DataFrame) -> VulnerabilityModel:
        """The damage function as the engine should see it.

        A legacy vulnerability model is wrapped in the
        :class:`_LegacyConstructionVulnerability` adapter whenever the exposure
        carries construction information, which is what keeps pre-0.2 losses
        unchanged -- and what makes a legacy frame and the
        :class:`~natcat.exposure.Portfolio` built from it agree.
        """
        if isinstance(self.vulnerability, LibraryVulnerability):
            return self.vulnerability
        construction = self._legacy_construction(portfolio)
        if construction is None:
            return self.vulnerability
        return _LegacyConstructionVulnerability(self.vulnerability, construction)

    def _legacy_construction(self, portfolio: Portfolio | pd.DataFrame) -> np.ndarray | None:
        """Per-location legacy construction classes, or ``None`` if there are none.

        A legacy frame keeps its free-text ``construction`` column verbatim. An
        OED portfolio's numeric codes are translated back through
        :attr:`OEDCodes.legacy_construction_names
        <natcat.exposure.oed.OEDCodes.legacy_construction_names>` (``WOOD`` to
        ``Frame`` and so on), with ``UNK`` becoming ``None``; when nothing maps,
        the exposure carries no construction information and the wrapped model
        is left to use its own default class.
        """
        if isinstance(portfolio, pd.DataFrame):
            if "construction" not in portfolio.columns:
                return None
            return portfolio["construction"].to_numpy()

        names = self.portfolio.codes.legacy_construction_names
        classes = np.array(
            [names.get(str(value)) for value in self.portfolio.construction_class], dtype=object
        )
        if not classes.size or all(value is None for value in classes):
            return None
        return classes

    def _resolve_datacentre(
        self,
        datacentre: DataCentreModel | None,
        uncertainty: UncertaintyConfig | None,
    ) -> DataCentreModel | None:
        """Build a default data-centre model for a curve-library vulnerability.

        Skipped entirely when the portfolio holds no data centre, so a plain
        commercial book never pays for loading the component curves.
        """
        if datacentre is not None or not isinstance(self.vulnerability, LibraryVulnerability):
            return datacentre
        if not bool(np.any(self.portfolio.is_datacentre)):
            return None
        try:
            from ..vulnerability.datacentre import DataCentreModel

            return DataCentreModel(self.vulnerability.library, uncertainty=uncertainty)
        except (ImportError, KeyError, ValueError) as error:
            logger.warning(
                "Data-centre model unavailable (%s: %s); data centres fall back to the "
                "curve library and get no business-interruption loss.",
                type(error).__name__,
                error,
            )
            return None

    # -- per-storm plumbing ------------------------------------------------
    def _reaches_portfolio(self, track: pd.DataFrame) -> bool:
        """Whether any track point falls inside the buffered bounding box."""
        return bool(
            (
                track["latitude"].between(self.lat_min, self.lat_max)
                & track["longitude"].between(self.lon_min, self.lon_max)
            ).any()
        )

    def _process(self, track: pd.DataFrame) -> pd.DataFrame:
        """Truncate, interpolate a synthetic track and recompute its kinematics."""
        out = truncate_after_hurricane(track) if self.truncate_after_hurricane else track
        out = interpolate_track(out, freq=self.freq)
        out = add_translation_velocity(out)
        return add_heading(out)

    def run(self, n_years: int, *, progress: bool = True) -> SimulationResults:
        """Simulate ``n_years`` synthetic seasons and accumulate losses.

        Parameters
        ----------
        n_years : int
            Number of years to simulate.
        progress : bool, default True
            Show a tqdm progress bar over storms.

        Returns
        -------
        SimulationResults
            Per-year and per-event losses. Annual and max-event losses are
            **gross**; the per-event ground-up loss is in
            ``events["ground_up"]`` and its annual total in
            :attr:`SimulationResults.ground_up_annual_losses`. Also stored on
            :attr:`results`.

        Raises
        ------
        ValueError
            If ``n_years`` is negative, if the sink has already been closed, or
            if the catalog yields a storm whose ``year`` is outside
            ``[0, n_years)``.

        Notes
        -----
        The ELT sink, if any, is closed before this method returns, whether the
        run completed or raised; :attr:`results` is cleared on entry, so a run
        that raises does not leave the previous run's losses behind.

        Every contributing storm's interpolated track is kept in
        :attr:`SimulationResults.tracks`, which is where a long run's memory
        goes; build the simulator with ``keep_tracks=False`` to drop them.
        """
        if n_years < 0:
            raise ValueError(f"n_years must be non-negative, got {n_years}")
        self.results = None
        if self.sink is not None and getattr(self.sink, "closed", False):
            raise ValueError(
                f"{type(self.sink).__name__} is already closed; a run needs an open sink. "
                f"Build a new sink, or pass sink=None to keep event totals only."
            )

        annual = np.zeros(n_years, dtype=np.float64)
        annual_ground_up = np.zeros(n_years, dtype=np.float64)
        max_event = np.zeros(n_years, dtype=np.float64)
        rows: list[dict[str, object]] = []
        tracks: dict[tuple[int, str], pd.DataFrame] = {}

        try:
            catalog = self.catalog.generate(n_years=n_years)
            if not catalog.empty:
                groups = list(catalog.groupby(["year", "storm_id"], sort=True))
                iterator = groups
                if progress:
                    from tqdm.auto import tqdm

                    iterator = tqdm(groups, desc="Simulating storms", unit="storm")

                for (year, storm_id), storm in iterator:
                    year = int(year)
                    storm_id = str(storm_id)
                    if not 0 <= year < n_years:
                        raise ValueError(
                            f"Catalog storm {storm_id!r} has year {year}, outside the "
                            f"{n_years} simulated year(s) [0, {n_years})."
                        )
                    if not self._reaches_portfolio(storm):
                        continue
                    processed = self._process(storm.reset_index(drop=True))
                    hazard = TropicalCycloneHazard(processed, **self.hazard_params)

                    result = self.engine.compute(
                        hazard, self.portfolio, event_id=f"{year}-{storm_id}"
                    )
                    ground_up = result.ground_up
                    gross = result.gross

                    annual[year] += gross
                    annual_ground_up[year] += ground_up
                    max_event[year] = max(max_event[year], gross)
                    rows.append(
                        {
                            "year": year,
                            "storm_id": storm_id,
                            "ground_up": ground_up,
                            "gross": gross,
                            "loss": gross,
                        }
                    )
                    if self.keep_tracks:
                        tracks[(year, storm_id)] = processed
                    if self.sink is not None:
                        self.sink.write(result, year=year, storm_id=storm_id)
        finally:
            if self.sink is not None:
                self.sink.close()

        events = pd.DataFrame(rows, columns=["year", "storm_id", "ground_up", "gross", "loss"])
        self.results = SimulationResults(
            annual_losses=annual,
            max_event_losses=max_event,
            events=events,
            tracks=tracks,
            n_years=n_years,
            ground_up_annual_losses=annual_ground_up,
        )
        logger.info("Simulated %d years, %d contributing events.", n_years, len(events))
        return self.results

    def __repr__(self) -> str:
        n = 0 if self.results is None else self.results.n_years
        return (
            f"LossSimulator(n_locations={len(self.portfolio)}, buffer_deg={self.buffer_deg}, "
            f"freq={self.freq!r}, years_run={n})"
        )
