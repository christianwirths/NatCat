"""Track processing: interpolation, kinematics and RMW gap filling.

Every function here is pure: the input DataFrame is copied before any column is
written, so callers can chain transformations without surprises.

The processed-track schema produced by :func:`prepare_track` is

===================== ================ =======
column                dtype            unit
===================== ================ =======
``time``              datetime64[ns]
``latitude``          float            deg N
``longitude``         float            deg E
``max_wind_speed_kt`` float            kt
``radius_max_wind_nm``float            nm
``translation_speed_kt`` float         kt
``heading_deg``       float            deg (0 = N, clockwise)
===================== ================ =======
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike

from ..utils.geo import bearing, haversine_distance
from ..utils.units import KM_PER_NM, MS_PER_KT

__all__ = [
    "INTERPOLATED_COLUMNS",
    "interpolate_track",
    "add_translation_velocity",
    "add_heading",
    "fill_missing_rmw",
    "prepare_track",
]

logger = logging.getLogger(__name__)

#: Numeric columns interpolated onto the new time grid when present.
INTERPOLATED_COLUMNS: tuple[str, ...] = (
    "latitude",
    "longitude",
    "max_wind_speed_kt",
    "radius_max_wind_nm",
    "min_pressure_mb",
)

#: Interpolation methods of :func:`interpolate_track`.
INTERPOLATION_METHODS: tuple[str, ...] = ("linear", "cubic", "spline")

#: Columns that ``method="spline"`` runs a smooth (C2) cubic spline through. Every
#: other numeric column gets a shape-preserving interpolant instead.
_POSITION_COLUMNS: tuple[str, ...] = ("latitude", "longitude")

#: (Vmax upper bound in kt, heuristic RMW in nm) pairs, ascending in Vmax.
_RMW_HEURISTIC: tuple[tuple[float, float], ...] = (
    (35.0, 80.0),
    (64.0, 60.0),
    (96.0, 40.0),
    (137.0, 25.0),
)
#: RMW used for Vmax at or above the last heuristic threshold.
_RMW_DEFAULT: float = 15.0
#: Willoughby et al. (2006) RMW fit: ``46.4 * exp(-0.0155 * Vmax[m/s] + 0.0169 * |lat|)`` km.
_WILLOUGHBY_A_KM: float = 46.4
_WILLOUGHBY_B: float = 0.0155
_WILLOUGHBY_C: float = 0.0169
#: Multiplier applied to RMW for extratropical (``TY == 'EX'``) fixes.
_EX_RMW_FACTOR: float = 1.5

#: Default time step for processed tracks. The hazard footprint is the maximum
#: wind over the *discrete* track positions, so a coarse step under-samples the
#: swath of a compact, fast-moving storm: at 1 h Hurricane Michael (RMW ~10 nm
#: at landfall, 13 kt translation) leaves gaps between successive centres and
#: the modelled loss halves. Five minutes keeps the centre spacing well inside
#: the radius of maximum wind for any realistic storm.
DEFAULT_TRACK_FREQ: str = "5min"

#: Sustained wind at which a tropical cyclone is classified as a hurricane.
HURRICANE_WIND_KT: float = 64.0


def interpolate_track(
    df: pd.DataFrame,
    freq: str = DEFAULT_TRACK_FREQ,
    method: str = "linear",
) -> pd.DataFrame:
    """Resample a track onto a regular time grid.

    Numeric columns are interpolated in time; non-numeric columns
    (``storm_type``, ``storm_id``, ...) are carried forward from the most recent
    original fix.

    Best tracks are six-hourly, so the choice of interpolant decides what the
    storm does between fixes:

    ``'linear'``
        Straight segments between fixes. The path has a kink, and the heading and
        translation speed a jump, at every fix.
    ``'spline'``
        A smooth curve through the fixes. Latitude and longitude follow a natural
        cubic spline (continuous heading and curvature), with longitude unwrapped
        so a track may cross the antimeridian. Every other numeric column
        (maximum wind, radius of maximum wind, pressure, ...) follows a monotone
        PCHIP interpolant (Fritsch & Carlson 1980), which is smooth but never
        overshoots the observed values, so the interpolated peak wind cannot
        exceed the best-track peak and a radius cannot turn negative.
    ``'cubic'``
        A not-a-knot cubic spline through *every* numeric column. Kept for
        backward compatibility; it overshoots rapidly changing intensities, so
        prefer ``'spline'``.

    Parameters
    ----------
    df : pandas.DataFrame
        Track with a unique, sorted ``time`` column and at least ``latitude``
        and ``longitude``. Never mutated.
    freq : str, default DEFAULT_TRACK_FREQ ('5min')
        Pandas frequency string for the output grid, e.g. ``'30min'``.
    method : {'linear', 'spline', 'cubic'}, default 'linear'
        Interpolation kind, see above. ``'spline'`` and ``'cubic'`` degrade to
        ``'linear'`` (with a logged warning) when fewer than four fixes are
        available.

    Returns
    -------
    pandas.DataFrame
        Interpolated track with a fresh ``RangeIndex``. Tracks with fewer than
        two fixes, or whose span is shorter than ``freq``, are returned as a
        copy of the input.

    Raises
    ------
    KeyError
        If ``df`` has no ``time`` column.
    ValueError
        If ``time`` is not unique or not sorted ascending, or if ``method``
        is unknown.

    Examples
    --------
    >>> import pandas as pd
    >>> df = pd.DataFrame({
    ...     "time": pd.to_datetime(["2018-10-07", "2018-10-08"]),
    ...     "latitude": [20.0, 22.0],
    ...     "longitude": [-86.0, -86.0],
    ... })
    >>> len(interpolate_track(df, freq="12h"))
    3
    """
    from scipy.interpolate import CubicSpline, PchipInterpolator, interp1d

    if "time" not in df.columns:
        raise KeyError("interpolate_track requires a 'time' column")
    if method not in INTERPOLATION_METHODS:
        raise ValueError(
            f"Unknown interpolation method {method!r}; use one of {INTERPOLATION_METHODS}"
        )

    out = df.copy()
    out["time"] = pd.to_datetime(out["time"])
    if len(out) <= 1:
        return out.reset_index(drop=True)

    if not out["time"].is_unique:
        raise ValueError("interpolate_track requires unique timestamps; de-duplicate first")
    if not out["time"].is_monotonic_increasing:
        raise ValueError("interpolate_track requires 'time' sorted ascending")

    grid = pd.date_range(start=out["time"].iloc[0], end=out["time"].iloc[-1], freq=freq)
    if len(grid) <= 1:
        return out.reset_index(drop=True)

    kind = method
    if kind in ("cubic", "spline") and len(out) < 4:
        logger.warning("%s interpolation needs >= 4 fixes; falling back to linear.", kind)
        kind = "linear"

    x_old = out["time"].to_numpy(dtype="datetime64[ns]").astype(np.int64)
    x_new = grid.to_numpy(dtype="datetime64[ns]").astype(np.int64)

    data: dict[str, np.ndarray] = {}
    carry: list[str] = []
    for column in out.columns:
        if column == "time":
            continue
        series = out[column]
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            values = series.to_numpy(dtype=np.float64)
            if kind == "spline":
                data[column] = _spline_column(
                    column, x_old, values, x_new, CubicSpline, PchipInterpolator
                )
                continue
            interpolator = interp1d(
                x_old, values, kind=kind, fill_value="extrapolate", bounds_error=False
            )
            data[column] = interpolator(x_new)
        else:
            carry.append(column)

    result = pd.DataFrame({"time": grid, **data})

    if carry:
        # Step function: take the value of the most recent original fix.
        idx = np.clip(np.searchsorted(x_old, x_new, side="right") - 1, 0, len(x_old) - 1)
        for column in carry:
            result[column] = out[column].to_numpy()[idx]

    return result[["time", *[c for c in out.columns if c != "time"]]].reset_index(drop=True)


def _spline_column(column, x_old, values, x_new, cubic_spline, pchip) -> np.ndarray:
    """Interpolate one numeric column for ``method="spline"``.

    Positions get a natural cubic spline, everything else a monotone PCHIP
    interpolant. Knots with missing values are skipped; a column with fewer
    than two finite knots comes back as NaN.
    """
    # Hours since the first fix: nanosecond integers are badly conditioned for a spline.
    t_old = (x_old - x_old[0]) / 3.6e12
    t_new = (x_new - x_old[0]) / 3.6e12
    finite = np.isfinite(values)
    if finite.sum() < 2:
        return np.full(t_new.shape, np.nan)
    t_knots, knots = t_old[finite], values[finite]

    if column == "longitude":
        unwrapped = np.degrees(np.unwrap(np.radians(knots)))
        smooth = cubic_spline(t_knots, unwrapped, bc_type="natural")(t_new)
        if np.allclose(unwrapped, knots):
            return smooth  # no antimeridian crossing: keep the input convention untouched
        return (smooth + 180.0) % 360.0 - 180.0
    if column in _POSITION_COLUMNS:
        return cubic_spline(t_knots, knots, bc_type="natural")(t_new)
    return pchip(t_knots, knots, extrapolate=False)(t_new)


def add_translation_velocity(df: pd.DataFrame) -> pd.DataFrame:
    """Add the storm translation speed between consecutive fixes.

    The speed of the final fix is forward-filled from the previous step, which
    avoids a spurious drop to zero at the end of the track.

    Parameters
    ----------
    df : pandas.DataFrame
        Track with ``time``, ``latitude`` and ``longitude``. Never mutated.

    Returns
    -------
    pandas.DataFrame
        Copy of ``df`` with a ``translation_speed_kt`` column (knots).
    """
    out = df.copy()
    if len(out) == 0:
        out["translation_speed_kt"] = pd.Series(dtype=float)
        return out
    if len(out) == 1:
        out["translation_speed_kt"] = 0.0
        return out

    lat = out["latitude"].to_numpy(dtype=np.float64)
    lon = out["longitude"].to_numpy(dtype=np.float64)
    distances = haversine_distance(lat[:-1], lon[:-1], lat[1:], lon[1:], unit="nm")

    times = pd.to_datetime(out["time"]).to_numpy(dtype="datetime64[ns]")
    hours = np.diff(times) / np.timedelta64(1, "h")
    with np.errstate(divide="ignore", invalid="ignore"):
        speeds = np.where(hours > 0, distances / hours, 0.0)

    out["translation_speed_kt"] = np.append(speeds, speeds[-1])
    return out


def add_heading(df: pd.DataFrame) -> pd.DataFrame:
    """Add the storm heading between consecutive fixes.

    The heading of the final fix is forward-filled from the previous step.

    Parameters
    ----------
    df : pandas.DataFrame
        Track with ``latitude`` and ``longitude``. Never mutated.

    Returns
    -------
    pandas.DataFrame
        Copy of ``df`` with a ``heading_deg`` column (degrees clockwise from
        true north).
    """
    out = df.copy()
    if len(out) == 0:
        out["heading_deg"] = pd.Series(dtype=float)
        return out
    if len(out) == 1:
        out["heading_deg"] = 0.0
        return out

    lat = out["latitude"].to_numpy(dtype=np.float64)
    lon = out["longitude"].to_numpy(dtype=np.float64)
    headings = bearing(lat[:-1], lon[:-1], lat[1:], lon[1:])

    out["heading_deg"] = np.append(headings, headings[-1])
    return out


def willoughby_rmw(vmax_kt: ArrayLike, latitude_deg: ArrayLike) -> np.ndarray:
    """Radius of maximum wind (nm) from intensity and latitude.

    The empirical fit of Willoughby, Darling & Rahn (2006), eq. 7a::

        RMW [km] = 46.4 * exp(-0.0155 * Vmax [m/s] + 0.0169 * |latitude|)

    Stronger storms have tighter cores; storms at higher latitude are broader.

    Parameters
    ----------
    vmax_kt : array_like
        Maximum sustained wind in knots.
    latitude_deg : array_like
        Latitude in degrees (sign is ignored).

    Returns
    -------
    numpy.ndarray
        RMW in nautical miles, same shape as the broadcast inputs.

    Examples
    --------
    >>> float(willoughby_rmw(100.0, 25.0).round(1))
    17.2
    """
    vmax_ms = np.asarray(vmax_kt, dtype=np.float64) * MS_PER_KT
    lat = np.abs(np.asarray(latitude_deg, dtype=np.float64))
    rmw_km = _WILLOUGHBY_A_KM * np.exp(-_WILLOUGHBY_B * vmax_ms + _WILLOUGHBY_C * lat)
    return rmw_km / KM_PER_NM


def _step_rmw(winds: np.ndarray) -> np.ndarray:
    conditions = [winds < upper for upper, _ in _RMW_HEURISTIC]
    choices = [value for _, value in _RMW_HEURISTIC]
    return np.select(conditions, choices, default=_RMW_DEFAULT)


def fill_missing_rmw(df: pd.DataFrame, *, method: str = "willoughby") -> pd.DataFrame:
    """Fill missing radius-of-maximum-wind values from intensity (and latitude).

    Missing (``NaN`` or non-positive) values are replaced by a climatological
    radius. ``method="willoughby"`` (default) uses :func:`willoughby_rmw`,
    which needs a ``latitude`` column; ``method="step"`` uses the coarse
    intensity-class table ``< 35`` kt -> 80 nm, ``< 64`` -> 60, ``< 96`` -> 40,
    ``< 137`` -> 25, otherwise 15 nm. Extratropical fixes (``storm_type ==
    'EX'``) then have their RMW scaled by 1.5, whether filled or observed.

    Parameters
    ----------
    df : pandas.DataFrame
        Track with ``max_wind_speed_kt`` and optionally ``radius_max_wind_nm``,
        ``latitude`` and ``storm_type``. Never mutated.
    method : {"willoughby", "step"}, default "willoughby"
        Relation used for the missing values.

    Returns
    -------
    pandas.DataFrame
        Copy of ``df`` with ``radius_max_wind_nm`` filled.

    Raises
    ------
    KeyError
        If ``max_wind_speed_kt`` is absent, or ``latitude`` is absent with
        ``method="willoughby"``.
    ValueError
        For an unknown method.

    Examples
    --------
    >>> import pandas as pd
    >>> df = pd.DataFrame({"max_wind_speed_kt": [30.0, 140.0], "latitude": [20.0, 30.0],
    ...                    "radius_max_wind_nm": [float("nan"), float("nan")]})
    >>> fill_missing_rmw(df)["radius_max_wind_nm"].round(1).tolist()
    [27.7, 13.6]
    >>> fill_missing_rmw(df, method="step")["radius_max_wind_nm"].tolist()
    [80.0, 15.0]
    """
    if "max_wind_speed_kt" not in df.columns:
        raise KeyError("fill_missing_rmw requires a 'max_wind_speed_kt' column")
    if method not in ("willoughby", "step"):
        raise ValueError(f"Unknown RMW method {method!r}; use 'willoughby' or 'step'")

    out = df.copy()
    if "radius_max_wind_nm" not in out.columns:
        out["radius_max_wind_nm"] = np.nan

    winds = out["max_wind_speed_kt"].fillna(0.0).to_numpy(dtype=np.float64)
    if method == "willoughby":
        if "latitude" not in out.columns:
            raise KeyError("fill_missing_rmw(method='willoughby') requires a 'latitude' column")
        estimate = willoughby_rmw(winds, out["latitude"].fillna(0.0).to_numpy(dtype=np.float64))
    else:
        estimate = _step_rmw(winds)

    rmw = out["radius_max_wind_nm"].to_numpy(dtype=np.float64)
    needs_fill = np.isnan(rmw) | (rmw <= 0)
    rmw = np.where(needs_fill, estimate, rmw)

    if "storm_type" in out.columns:
        is_ex = (out["storm_type"].astype(str).str.strip().str.upper() == "EX").to_numpy()
        rmw = np.where(is_ex, rmw * _EX_RMW_FACTOR, rmw)

    out["radius_max_wind_nm"] = rmw
    return out


def truncate_after_hurricane(df: pd.DataFrame) -> pd.DataFrame:
    """Drop every fix after the storm's last hurricane-strength fix.

    Once a landfalling storm has decayed below hurricane strength, best tracks
    describe a broad, weak circulation (radius of maximum wind of 100 nm and
    more). Paired with a damage function that starts at tropical-storm force,
    a Rankine vortex turns that into trace damage over a wide area far from
    the track. This filter stops the track at the last fix classified as a
    hurricane. It is an opt-in since natcat 0.2: with a 50 kt damage threshold
    the weak phase produces no spurious damage, and cutting it removes real
    wind loss. Fixes
    *before* the storm reaches hurricane strength are kept, as are weaker
    fixes between two hurricane phases (re-intensification).

    Classification uses the ATCF ``storm_type`` column (``'HU'``) when present
    and otherwise falls back to ``max_wind_speed_kt >= HURRICANE_WIND_KT``,
    which is what synthetic tracks rely on.

    Parameters
    ----------
    df : pandas.DataFrame
        Track sorted by time with ``max_wind_speed_kt`` and optionally
        ``storm_type``. Never mutated.

    Returns
    -------
    pandas.DataFrame
        The truncated track (a copy). Tracks that never reach hurricane
        strength are returned unchanged.

    Examples
    --------
    >>> import pandas as pd
    >>> df = pd.DataFrame({"max_wind_speed_kt": [50.0, 70.0, 80.0, 45.0, 30.0]})
    >>> truncate_after_hurricane(df)["max_wind_speed_kt"].tolist()
    [50.0, 70.0, 80.0]
    """
    if "storm_type" in df.columns and df["storm_type"].notna().any():
        is_hurricane = df["storm_type"].astype(str).str.strip().str.upper() == "HU"
    elif "max_wind_speed_kt" in df.columns:
        is_hurricane = df["max_wind_speed_kt"] >= HURRICANE_WIND_KT
    else:
        raise KeyError("truncate_after_hurricane requires 'storm_type' or 'max_wind_speed_kt'")

    if not is_hurricane.any():
        return df.copy()
    last = int(np.flatnonzero(is_hurricane.to_numpy())[-1])
    return df.iloc[: last + 1].copy()


_truncate_after_hurricane = truncate_after_hurricane


def prepare_track(
    df: pd.DataFrame,
    *,
    freq: str = DEFAULT_TRACK_FREQ,
    method: str = "linear",
    truncate_after_hurricane: bool = False,
    rmw_method: str = "willoughby",
) -> pd.DataFrame:
    """Turn a raw best track into a processed track.

    Pipeline: de-duplicate timestamps, optionally cut the track after its last
    hurricane-strength fix, fill missing RMW, interpolate onto a regular grid,
    then derive translation speed and heading.

    Parameters
    ----------
    df : pandas.DataFrame
        Raw track, e.g. from :func:`natcat.data.read_best_track`. Never mutated.
    freq : str, default DEFAULT_TRACK_FREQ ('5min')
        Time step of the output grid. Keep it fine: the wind footprint is a
        maximum over the discrete track positions, and a step coarser than the
        time the storm needs to travel one radius of maximum wind produces a
        "string of pearls" footprint and under-estimates loss (see
        :data:`DEFAULT_TRACK_FREQ`).
    method : {'linear', 'spline', 'cubic'}, default 'linear'
        Interpolation kind, see :func:`interpolate_track`. ``'spline'`` gives a
        smooth path with a continuously turning heading.
    truncate_after_hurricane : bool, default False
        Drop every fix after the last hurricane-strength fix (see
        :func:`truncate_after_hurricane`). Off by default since natcat 0.2:
        the decaying phase still carries winds above the damage threshold
        (Isaias 2020 did most of its damage as a tropical storm), and a damage
        function with a 50 kt threshold no longer turns its broad, weak wind
        field into trace damage.
    rmw_method : {"willoughby", "step"}, default "willoughby"
        Relation used by :func:`fill_missing_rmw` for fixes without an
        observed radius of maximum wind.

    Returns
    -------
    pandas.DataFrame
        Processed track carrying ``time``, ``latitude``, ``longitude``,
        ``max_wind_speed_kt``, ``radius_max_wind_nm``, ``translation_speed_kt``
        and ``heading_deg``, plus any extra columns of ``df``.

    Examples
    --------
    >>> from natcat.data import read_best_track  # doctest: +SKIP
    >>> prepare_track(read_best_track("data/raw/bal142018.dat"))  # doctest: +SKIP
    """
    out = df.copy()
    out["time"] = pd.to_datetime(out["time"])
    out = out.sort_values("time", kind="stable").drop_duplicates(subset=["time"], keep="first")
    out = out.reset_index(drop=True)

    if truncate_after_hurricane:
        out = _truncate_after_hurricane(out)
    out = fill_missing_rmw(out, method=rmw_method)
    out = interpolate_track(out, freq=freq, method=method)
    out = add_translation_velocity(out)
    out = add_heading(out)
    return out
