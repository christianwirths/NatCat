"""Portfolio loss calculation from a hazard and a vulnerability model."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike

from ..exposure.portfolio import Portfolio
from ..hazards.base import HazardModel
from ..vulnerability.base import VulnerabilityModel
from ..vulnerability.curve_library import LibraryVulnerability
from ..vulnerability.datacentre import DataCentreModel
from .engine import LossEngine, LossResult, warn_on_intensity_basis_mismatch

__all__ = ["LossCalculator"]

#: Columns a *legacy* portfolio frame needs. An OED
#: :class:`~natcat.exposure.Portfolio` carries its own schema and skips this check.
_REQUIRED_PORTFOLIO_COLUMNS: tuple[str, ...] = ("latitude", "longitude", "tiv")


class LossCalculator:
    """Combine a hazard footprint with a vulnerability curve to get losses.

    The calculator takes either kind of exposure. A legacy natcat DataFrame
    (``latitude``, ``longitude``, ``tiv``) is evaluated as it always was, with a
    single curve on a single value column, and :meth:`compute` returns the
    annotated frame. An OED :class:`~natcat.exposure.Portfolio` is delegated to
    :class:`~natcat.loss.engine.LossEngine`, which gives per-coverage ground-up
    and gross loss and returns a :class:`~natcat.loss.engine.LossResult`; the
    legacy view of it is still stored on :attr:`results`. :attr:`total_loss`
    always sums that legacy view (Building only); the all-coverage totals are
    :attr:`total_ground_up` and :attr:`total_gross`.

    Parameters
    ----------
    hazard : natcat.hazards.HazardModel
        Any hazard model, e.g. :class:`natcat.hazards.TropicalCycloneHazard`.
    vulnerability : natcat.vulnerability.VulnerabilityModel
        Any vulnerability model, e.g. :class:`natcat.vulnerability.WindVulnerability`.
        Only a :class:`~natcat.vulnerability.curve_library.LibraryVulnerability`
        exercises the per-coverage and data-centre paths of the engine.

    Attributes
    ----------
    results : pandas.DataFrame or None
        Output of the most recent :meth:`compute` call, always in the legacy
        shape -- for a Portfolio it is
        :meth:`LossResult.to_legacy_frame <natcat.loss.engine.LossResult.to_legacy_frame>`.

    Examples
    --------
    >>> calculator = LossCalculator(hazard, vulnerability)   # doctest: +SKIP
    >>> results = calculator.compute(portfolio)              # doctest: +SKIP
    >>> calculator.total_loss                                # doctest: +SKIP
    """

    def __init__(self, hazard: HazardModel, vulnerability: VulnerabilityModel) -> None:
        self.hazard = hazard
        self.vulnerability = vulnerability
        self.results: pd.DataFrame | None = None
        self._last_result: LossResult | None = None
        self._engine_cache: LossEngine | None = None

    # -- internals ---------------------------------------------------------
    def _engine(self) -> LossEngine:
        """Build (once) the engine used for OED portfolios.

        A :class:`~natcat.vulnerability.curve_library.LibraryVulnerability` also
        gets a :class:`~natcat.vulnerability.datacentre.DataCentreModel` on the
        same library, so that data centres in the portfolio are modelled with
        their components and downtime rather than as generic buildings.
        """
        if self._engine_cache is None:
            datacentre = None
            if isinstance(self.vulnerability, LibraryVulnerability):
                datacentre = DataCentreModel(self.vulnerability.library)
            self._engine_cache = LossEngine(self.vulnerability, datacentre=datacentre)
        return self._engine_cache

    @staticmethod
    def _check_portfolio(portfolio: pd.DataFrame) -> None:
        """Raise if a legacy portfolio frame lacks a required column."""
        missing = [c for c in _REQUIRED_PORTFOLIO_COLUMNS if c not in portfolio.columns]
        if missing:
            raise KeyError(f"Portfolio is missing column(s) {missing}")

    @staticmethod
    def _construction(portfolio: pd.DataFrame) -> np.ndarray | None:
        """Return the per-asset construction classes, if the portfolio has any."""
        if "construction" in portfolio.columns:
            return portfolio["construction"].to_numpy()
        return None

    # -- public API --------------------------------------------------------
    def compute(self, portfolio: pd.DataFrame | Portfolio) -> pd.DataFrame | LossResult:
        """Compute the ground-up loss for every location in the portfolio.

        Parameters
        ----------
        portfolio : pandas.DataFrame or natcat.exposure.Portfolio
            Exposure. A legacy frame needs ``latitude``, ``longitude`` and
            ``tiv`` columns plus an optional ``construction`` column; an OED
            :class:`~natcat.exposure.Portfolio` needs nothing extra. Never
            mutated.

        Returns
        -------
        pandas.DataFrame or natcat.loss.engine.LossResult
            For a legacy frame, a copy of ``portfolio`` with added
            ``intensity``, ``damage_ratio`` and ``loss`` columns. For a
            :class:`~natcat.exposure.Portfolio`, the per-coverage
            :class:`~natcat.loss.engine.LossResult`. Either way :attr:`results`
            holds the legacy-shaped frame.

        Warns
        -----
        UserWarning
            If the vulnerability model knows which wind basis it was
            calibrated on and the hazard produces another one; see
            :func:`~natcat.loss.engine.warn_on_intensity_basis_mismatch`.

        Raises
        ------
        KeyError
            If a required portfolio column is missing.

        Examples
        --------
        >>> calculator.compute(legacy_frame)["loss"].sum()      # doctest: +SKIP
        >>> calculator.compute(oed_portfolio).by_coverage()     # doctest: +SKIP
        """
        if isinstance(portfolio, Portfolio):
            result = self._engine().compute(self.hazard, portfolio)
            self._last_result = result
            self.results = result.to_legacy_frame()
            return result

        self._last_result = None
        self._check_portfolio(portfolio)
        warn_on_intensity_basis_mismatch(self.vulnerability, self.hazard)

        coordinates = portfolio[["latitude", "longitude"]].to_numpy(dtype=np.float64)
        intensity = self.hazard.compute_intensity(coordinates)
        tiv = portfolio["tiv"].to_numpy(dtype=np.float64)
        damage_ratio = self.vulnerability.damage_ratio(
            intensity, self._construction(portfolio), tiv=tiv
        )

        out = portfolio.copy()
        out["intensity"] = intensity
        out["damage_ratio"] = damage_ratio
        out["loss"] = damage_ratio * tiv

        self.results = out
        return out

    def compute_history(self, portfolio: pd.DataFrame, times: ArrayLike) -> pd.DataFrame:
        """Compute the cumulative loss at each of a series of timestamps.

        Uses :meth:`~natcat.hazards.HazardModel.compute_intensity_history`, so
        the whole time evolution costs one pass over the track rather than one
        footprint per timestamp.

        Parameters
        ----------
        portfolio : pandas.DataFrame
            Exposure with ``latitude``, ``longitude`` and ``tiv`` columns.
            Never mutated. Legacy frames only.
        times : array_like
            Timestamps to report. Sorted ascending internally.

        Returns
        -------
        pandas.DataFrame
            Long-format frame: the portfolio columns repeated per timestamp,
            plus ``time``, ``intensity``, ``damage_ratio`` and ``loss``.

        Warns
        -----
        UserWarning
            On a hazard/vulnerability wind-basis mismatch, as :meth:`compute`.

        Raises
        ------
        KeyError
            If a required portfolio column is missing.
        TypeError
            If an OED :class:`~natcat.exposure.Portfolio` is passed: the time
            evolution is a legacy single-coverage view and is not implemented on
            the per-coverage engine.
        ValueError
            If ``times`` is empty.
        """
        if isinstance(portfolio, Portfolio):
            raise TypeError(
                "compute_history() works on a legacy natcat frame only; it has no "
                "per-coverage equivalent yet. Pass portfolio.to_legacy_frame(), or use "
                "compute() for the full OED result."
            )
        self._check_portfolio(portfolio)
        warn_on_intensity_basis_mismatch(self.vulnerability, self.hazard)

        stamps = pd.to_datetime(pd.Series(np.asarray(times).ravel())).sort_values()
        stamps = stamps.reset_index(drop=True)
        if stamps.empty:
            raise ValueError("At least one timestamp must be provided.")

        coordinates = portfolio[["latitude", "longitude"]].to_numpy(dtype=np.float64)
        history = self.hazard.compute_intensity_history(coordinates, stamps.to_numpy())

        construction = self._construction(portfolio)
        tiv = portfolio["tiv"].to_numpy(dtype=np.float64)

        frames = []
        for i, stamp in enumerate(stamps):
            intensity = history[i]
            damage_ratio = self.vulnerability.damage_ratio(intensity, construction, tiv=tiv)
            frame = portfolio.copy()
            frame["time"] = stamp
            frame["intensity"] = intensity
            frame["damage_ratio"] = damage_ratio
            frame["loss"] = damage_ratio * tiv
            frames.append(frame)

        return pd.concat(frames, ignore_index=True)

    @property
    def total_loss(self) -> float:
        """Total loss in the legacy single-coverage view.

        Always the sum of the ``loss`` column of :attr:`results`, whichever kind
        of exposure was passed. After a :class:`~natcat.exposure.Portfolio` call
        that is the *Building* ground-up loss, matching what the legacy frame
        shows; :attr:`total_ground_up` and :attr:`total_gross` give the
        all-coverage totals.

        Returns
        -------
        float
            Sum of the ``loss`` column of the last :meth:`compute` call.

        Raises
        ------
        RuntimeError
            If :meth:`compute` has not been called yet.
        """
        if self.results is None:
            raise RuntimeError("No results yet. Call compute(portfolio) first.")
        return float(self.results["loss"].sum())

    def _require_result(self) -> LossResult:
        """The per-coverage result of the last call, or a helpful error."""
        if self._last_result is None:
            raise RuntimeError(
                "No per-coverage result: the last compute() call was on a legacy frame "
                "(or has not happened yet). Pass a natcat Portfolio, or use total_loss."
            )
        return self._last_result

    @property
    def total_ground_up(self) -> float:
        """Ground-up loss over every coverage of the last Portfolio call.

        Returns
        -------
        float
            :attr:`LossResult.ground_up <natcat.loss.engine.LossResult.ground_up>`
            of the last :meth:`compute` call.

        Raises
        ------
        RuntimeError
            If the last :meth:`compute` call was not on a
            :class:`~natcat.exposure.Portfolio`.
        """
        return self._require_result().ground_up

    @property
    def total_gross(self) -> float:
        """Gross loss over every coverage of the last Portfolio call.

        Returns
        -------
        float
            :attr:`LossResult.gross <natcat.loss.engine.LossResult.gross>` of
            the last :meth:`compute` call, i.e. after location deductibles and
            limits.

        Raises
        ------
        RuntimeError
            If the last :meth:`compute` call was not on a
            :class:`~natcat.exposure.Portfolio`.
        """
        return self._require_result().gross

    def calculate_portfolio_loss(
        self, portfolio: pd.DataFrame | Portfolio
    ) -> pd.DataFrame | LossResult:
        """Deprecated alias of :meth:`compute`.

        Parameters
        ----------
        portfolio : pandas.DataFrame or natcat.exposure.Portfolio
            Exposure portfolio.

        Returns
        -------
        pandas.DataFrame or natcat.loss.engine.LossResult
            Same as :meth:`compute`.

        Warns
        -----
        DeprecationWarning
            Always; use :meth:`compute` instead.
        """
        warnings.warn(
            "LossCalculator.calculate_portfolio_loss() is deprecated; use compute().",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.compute(portfolio)

    def __repr__(self) -> str:
        state = "computed" if self.results is not None else "not computed"
        return f"LossCalculator(peril={self.hazard.peril_type!r}, status={state})"
