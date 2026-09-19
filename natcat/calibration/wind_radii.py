"""Fit the wind field to observed wind radii, independently of any loss.

NHC best tracks report, for every fix since 2004, how far the 34, 50 and 64 kt
winds extend in each quadrant (NE, SE, SW, NW). Those radii constrain exactly
the two things the parametric wind field has to get right outside the eyewall:
how quickly the wind decays with distance, and how much stronger the right of
the track is than the left. This module evaluates the natcat wind field at
every fix, measures the modelled extent of each threshold wind in each
quadrant the way NHC defines it (the *largest* radius in the quadrant), and
fits the decay-exponent relation and the asymmetry factor to the observations.

Because no exposure, vulnerability or loss enters, a vulnerability curve
calibrated afterwards cannot compensate for a mis-shaped wind field, and the
wind field cannot absorb errors that belong to the vulnerability.

Workflow::

    radii = load_wind_radii("data/raw")
    fit = fit_wind_field(radii)
    print(fit.summary())
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..hazards.wind_field import (
    DECAY_EXPONENT_BOUNDS,
    DECAY_EXPONENT_INTERCEPT,
    DECAY_EXPONENT_SLOPE,
    DEFAULT_ASYMMETRY_FACTOR,
    MIN_SYMMETRIC_SHARE,
)

__all__ = [
    "QUADRANTS",
    "WindFieldFit",
    "fit_wind_field",
    "load_wind_radii",
    "model_wind_radii",
    "wind_radii_error",
]

logger = logging.getLogger(__name__)

#: Quadrant columns, in the ATCF ``NEQ`` order.
QUADRANTS: tuple[str, ...] = ("ne", "se", "sw", "nw")
_THRESHOLDS: tuple[float, ...] = (34.0, 50.0, 64.0)
_CATEGORY_EDGES: tuple[float, ...] = (63.0, 82.0, 95.0, 112.0, 136.0, 250.0)
_CATEGORY_LABELS: tuple[str, ...] = ("C1", "C2", "C3", "C4", "C5")

#: Radial search grid (nm): fine near the core, coarser far out.
_RADIUS_GRID = np.concatenate(
    [np.arange(2.0, 100.0, 2.0), np.arange(100.0, 300.0, 5.0), np.arange(300.0, 620.0, 20.0)]
)
#: Bearings sampled inside the quadrants, six per quadrant, degrees from north.
_BEARINGS = np.arange(7.5, 360.0, 15.0)


def _parse_coordinate(text: str) -> float:
    value = float(text[:-1]) / 10.0
    return -value if text[-1] in "SW" else value


def load_wind_radii(
    source: str | Path,
    *,
    years: tuple[int, int] = (2004, 2020),
    min_wind_kt: float = 64.0,
    max_latitude: float = 45.0,
) -> pd.DataFrame:
    """Read observed quadrant wind radii from ATCF best-track files.

    Parameters
    ----------
    source : str or pathlib.Path
        A B-deck file or a directory of ``b*.dat`` files.
    years : tuple of int, default (2004, 2020)
        Inclusive season range. NHC has post-analysed ("best tracked") wind
        radii since 2004; earlier values are operational estimates.
    min_wind_kt : float, default 64.0
        Only fixes classified ``HU`` at or above this intensity are kept. The
        radius of maximum wind of weaker systems is too poorly defined to
        invert a vortex profile.
    max_latitude : float, default 45.0
        Fixes poleward of this are dropped (extratropical transition).

    Returns
    -------
    pandas.DataFrame
        One row per fix and wind threshold with ``storm_id``, ``time``,
        ``latitude``, ``longitude``, ``vmax``, ``rmw``, ``threshold``, the
        quadrant radii ``ne``/``se``/``sw``/``nw`` (nm, 0 = not reported),
        ``translation_speed_kt`` and ``heading_deg``.

    Examples
    --------
    >>> load_wind_radii("data/raw")["storm_id"].nunique()  # doctest: +SKIP
    131
    """
    source = Path(source)
    paths = sorted(source.glob("b*.dat")) if source.is_dir() else [source]
    rows = []
    for path in paths:
        with path.open(errors="ignore") as handle:
            for line in handle:
                fields = [item.strip() for item in line.split(",")]
                if len(fields) < 20 or fields[4].upper() != "BEST":
                    continue
                try:
                    year = int(fields[2][:4])
                    record = (
                        f"{fields[0]}{fields[1]}{year}",
                        fields[2],
                        _parse_coordinate(fields[6]),
                        _parse_coordinate(fields[7]),
                        float(fields[8]),
                        fields[10].upper(),
                        float(fields[11]),
                        *(float(item) for item in fields[13:17]),
                        float(fields[19]) if fields[19] else np.nan,
                    )
                except (ValueError, IndexError):
                    continue
                if years[0] <= year <= years[1]:
                    rows.append(record)
    columns = ["storm_id", "time", "latitude", "longitude", "vmax", "storm_type", "threshold"]
    table = pd.DataFrame(rows, columns=[*columns, *QUADRANTS, "rmw"])
    if table.empty:
        return table.assign(translation_speed_kt=[], heading_deg=[]).drop(columns="storm_type")
    table["time"] = pd.to_datetime(table["time"], format="%Y%m%d%H")

    motion = []
    fixes = table.drop_duplicates(["storm_id", "time"]).sort_values(["storm_id", "time"])
    for _, group in fixes.groupby("storm_id"):
        if len(group) < 3:
            continue
        seconds = group["time"].to_numpy().astype("datetime64[s]").astype(np.float64)
        lat = group["latitude"].to_numpy()
        north = np.gradient(lat, seconds)
        east = np.gradient(group["longitude"].to_numpy(), seconds) * np.cos(np.radians(lat))
        motion.append(
            pd.DataFrame(
                {
                    "storm_id": group["storm_id"].to_numpy(),
                    "time": group["time"].to_numpy(),
                    # degrees per second -> nautical miles per hour
                    "translation_speed_kt": np.hypot(north, east) * 60.0 * 3600.0,
                    "heading_deg": np.degrees(np.arctan2(east, north)) % 360.0,
                }
            )
        )
    if not motion:
        return table.iloc[0:0].drop(columns="storm_type")
    table = table.merge(pd.concat(motion), on=["storm_id", "time"])

    keep = (
        table["threshold"].isin(_THRESHOLDS)
        & (table["storm_type"] == "HU")
        & (table["vmax"] >= min_wind_kt)
        & (table["vmax"] > table["threshold"])
        & (table["rmw"] > 0)
        & (table["latitude"].abs() < max_latitude)
        & (table[list(QUADRANTS)] > 0).any(axis=1)
    )
    return table[keep].drop(columns="storm_type").reset_index(drop=True)


def model_wind_radii(
    radii: pd.DataFrame,
    *,
    intercept: float = DECAY_EXPONENT_INTERCEPT,
    slope: float = DECAY_EXPONENT_SLOPE,
    asymmetry_factor: float = DEFAULT_ASYMMETRY_FACTOR,
    exponent: float | None = None,
    vmax_includes_motion: bool = True,
) -> np.ndarray:
    """Modelled extent of the threshold wind in each quadrant.

    Mirrors the NHC definition: the largest radius inside the quadrant at
    which the total wind (symmetric vortex plus motion asymmetry) reaches the
    threshold.

    Parameters
    ----------
    radii : pandas.DataFrame
        Output of :func:`load_wind_radii`.
    intercept, slope : float
        Decay-exponent relation ``n = intercept + slope * (v - 100) / 100``.
    asymmetry_factor : float
        Share of the translation speed projected onto the wind field.
    exponent : float, optional
        Use this single exponent for every fix instead of the relation.
    vmax_includes_motion : bool, default True
        Remove the motion contribution from ``vmax`` before building the
        symmetric vortex (see :func:`natcat.hazards.wind_field.symmetric_vmax`).

    Returns
    -------
    numpy.ndarray
        Shape ``(len(radii), 4)`` in :data:`QUADRANTS` order, nm; zero where
        the modelled wind never reaches the threshold in the quadrant.
    """
    grid = _RADIUS_GRID[None, None, :]
    vmax = radii["vmax"].to_numpy(dtype=np.float64)[:, None, None]
    rmw = radii["rmw"].to_numpy(dtype=np.float64)[:, None, None]
    speed = radii["translation_speed_kt"].to_numpy(dtype=np.float64)[:, None, None]
    heading = radii["heading_deg"].to_numpy(dtype=np.float64)[:, None, None]
    threshold = radii["threshold"].to_numpy(dtype=np.float64)[:, None, None]

    motion = asymmetry_factor * speed
    peak = np.maximum(vmax - motion, MIN_SYMMETRIC_SHARE * vmax) if vmax_includes_motion else vmax
    if exponent is None:
        decay = np.clip(intercept + slope * (peak - 100.0) / 100.0, *DECAY_EXPONENT_BOUNDS)
    else:
        decay = float(exponent)
    symmetric = peak * (rmw / np.maximum(grid, rmw)) ** decay
    total = symmetric + motion * np.sin(np.radians(_BEARINGS[None, :, None] - heading))
    reached = (total >= threshold) & (grid >= rmw)
    extent = np.where(reached, grid, 0.0).max(axis=2)
    return extent.reshape(len(radii), len(QUADRANTS), -1).max(axis=2)


def _log_ratios(radii: pd.DataFrame, modelled: np.ndarray) -> np.ndarray:
    """``log10(modelled / observed)`` per quadrant; NaN where nothing was observed.

    A quadrant the model misses entirely is scored at the radius of maximum
    wind, the smallest extent the vortex can express.
    """
    observed = radii[list(QUADRANTS)].to_numpy(dtype=np.float64)
    floor = np.broadcast_to(radii["rmw"].to_numpy(dtype=np.float64)[:, None], modelled.shape)
    filled = np.where(modelled > 0, modelled, floor)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(observed > 0, np.log10(filled / observed), np.nan)


def wind_radii_error(radii: pd.DataFrame, modelled: np.ndarray) -> dict:
    """Error of modelled against observed wind radii.

    Parameters
    ----------
    radii : pandas.DataFrame
        Output of :func:`load_wind_radii`.
    modelled : numpy.ndarray
        Output of :func:`model_wind_radii`.

    Returns
    -------
    dict
        ``objective`` (mean squared log10 ratio), ``factor_error``
        (``10**sqrt(objective)``), ``bias`` (median modelled/observed ratio;
        above one is too wide) and the same bias ``by_category`` (Saffir-
        Simpson) and ``by_threshold``.
    """
    ratios = _log_ratios(radii, modelled)
    objective = float(np.nanmean(ratios**2))
    category = pd.cut(radii["vmax"], _CATEGORY_EDGES, labels=_CATEGORY_LABELS).to_numpy()
    threshold = radii["threshold"].to_numpy()
    return {
        "objective": objective,
        "factor_error": float(10 ** np.sqrt(objective)),
        "bias": float(10 ** np.nanmedian(ratios)),
        "by_category": {
            label: float(10 ** np.nanmedian(ratios[category == label]))
            for label in _CATEGORY_LABELS
            if (category == label).any()
        },
        "by_threshold": {
            f"{value:g}": float(10 ** np.nanmedian(ratios[threshold == value]))
            for value in _THRESHOLDS
            if (threshold == value).any()
        },
    }


@dataclass
class WindFieldFit:
    """Outcome of :func:`fit_wind_field`.

    Attributes
    ----------
    intercept, slope : float
        Fitted decay-exponent relation ``n = intercept + slope * (v - 100) / 100``.
    asymmetry_factor : float
        Fitted motion-asymmetry factor.
    error : dict
        :func:`wind_radii_error` of the fitted wind field.
    cv_factor_error : float
        Factor error on held-out storms, averaged over the folds. Close to
        ``error["factor_error"]`` when the fit does not overfit.
    n_observations, n_storms : int
        Size of the data set (fix-threshold rows, storms).
    fold_params : list of dict
        Parameters fitted on each training fold, showing their stability.
    """

    intercept: float
    slope: float
    asymmetry_factor: float
    error: dict
    cv_factor_error: float
    n_observations: int
    n_storms: int
    fold_params: list[dict] = field(default_factory=list)

    def summary(self) -> str:
        """Human-readable multi-line summary."""
        by_category = "  ".join(f"{k} {v:.2f}" for k, v in self.error["by_category"].items())
        return "\n".join(
            [
                f"Wind-field fit on {self.n_observations} radii of {self.n_storms} storms:",
                f"  decay exponent n = {self.intercept:.3f} + {self.slope:.3f} * (v - 100) / 100",
                f"  asymmetry factor = {self.asymmetry_factor:.3f}",
                f"  factor error {self.error['factor_error']:.3f}x in sample, "
                f"{self.cv_factor_error:.3f}x cross-validated by storm",
                f"  bias (modelled / observed radius) overall {self.error['bias']:.2f}; "
                f"by category {by_category}",
            ]
        )


def _fit(radii: pd.DataFrame, start: Sequence[float]) -> np.ndarray:
    from scipy.optimize import minimize

    def objective(x: np.ndarray) -> float:
        modelled = model_wind_radii(radii, intercept=x[0], slope=x[1], asymmetry_factor=x[2])
        return float(np.nanmean(_log_ratios(radii, modelled) ** 2))

    outcome = minimize(
        objective,
        np.asarray(start, dtype=np.float64),
        method="Nelder-Mead",
        options={"xatol": 2e-3, "fatol": 1e-7, "maxiter": 400},
    )
    return outcome.x


def fit_wind_field(radii: pd.DataFrame, *, folds: int = 4, seed: int = 0) -> WindFieldFit:
    """Fit decay-exponent relation and asymmetry factor to observed wind radii.

    Minimises the mean squared ``log10`` ratio of modelled to observed quadrant
    radii over three parameters, then repeats the fit with whole storms held
    out to check that the error carries over to storms the fit never saw.

    Parameters
    ----------
    radii : pandas.DataFrame
        Output of :func:`load_wind_radii`.
    folds : int, default 4
        Number of storm-wise cross-validation folds; ``0`` skips it.
    seed : int, default 0
        Seed of the fold assignment.

    Returns
    -------
    WindFieldFit
    """
    if len(radii) == 0:
        raise ValueError("fit_wind_field needs at least one observed radius")
    start = (DECAY_EXPONENT_INTERCEPT, DECAY_EXPONENT_SLOPE, DEFAULT_ASYMMETRY_FACTOR)
    best = _fit(radii, start)
    error = wind_radii_error(
        radii,
        model_wind_radii(radii, intercept=best[0], slope=best[1], asymmetry_factor=best[2]),
    )

    storms = radii["storm_id"].unique()
    fold_params: list[dict] = []
    held_out: list[float] = []
    if folds and len(storms) >= folds:
        order = np.random.default_rng(seed).permutation(storms)
        for held in np.array_split(order, folds):
            is_test = radii["storm_id"].isin(held)
            train = radii[~is_test].reset_index(drop=True)
            test = radii[is_test].reset_index(drop=True)
            x = _fit(train, best)
            fold_params.append(
                {"intercept": float(x[0]), "slope": float(x[1]), "asymmetry_factor": float(x[2])}
            )
            modelled = model_wind_radii(test, intercept=x[0], slope=x[1], asymmetry_factor=x[2])
            held_out.append(wind_radii_error(test, modelled)["objective"])
    cv = float(10 ** np.sqrt(np.mean(held_out))) if held_out else float("nan")

    return WindFieldFit(
        intercept=float(best[0]),
        slope=float(best[1]),
        asymmetry_factor=float(best[2]),
        error=error,
        cv_factor_error=cv,
        n_observations=len(radii),
        n_storms=len(storms),
        fold_params=fold_params,
    )
