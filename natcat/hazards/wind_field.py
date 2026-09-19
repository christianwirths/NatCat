"""Parametric tropical-cyclone wind field and footprint computation.

The wind at a point is the sum of a symmetric vortex profile and an asymmetry
term driven by the storm's own motion::

    v(r, theta) = v_sym(r) + factor * translation_speed * sin(theta - heading)

so that the right-hand side of the track (northern hemisphere) is enhanced and
the left-hand side reduced. A best-track maximum wind already contains the
motion contribution, so the symmetric vortex is built on
``vmax - factor * translation_speed`` and the strongest wind of the total
field, to the right of the track at the radius of maximum wind, equals the
best-track value.

The vortex is a modified Rankine profile whose decay exponent grows with
intensity (:func:`intensity_decay_exponent`). Exponent relation and asymmetry
factor are fitted to observed NHC 34/50/64 kt wind radii, never to losses; see
:mod:`natcat.calibration.wind_radii` and ``docs/methodology/wind-field.md``.

That field is an over-water wind. Passing a ``land_surface`` (the site
coefficients of :mod:`natcat.hazards.land_surface`) multiplies it, at every
track fix separately, by the coefficient of the wind-direction sector the site
sees at that fix, so the footprint is the maximum over time of the *product*
and the spatial pattern of roughness and shelter survives. Without a
``land_surface`` nothing changes: the over-water field is returned unmodified.

Both :func:`max_wind_footprint` and :func:`max_wind_history` broadcast the whole
track against the whole location array in one shot, chunking over locations to
bound peak memory.  The history is a single cumulative pass
(:func:`numpy.maximum.accumulate`) rather than one footprint per timestamp.
"""

from __future__ import annotations

import logging
from typing import Protocol

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray

from ..config import EARTH_RADIUS_NM
from ..utils.geo import bearing

__all__ = [
    "DECAY_EXPONENT_BOUNDS",
    "DECAY_EXPONENT_INTERCEPT",
    "DECAY_EXPONENT_SLOPE",
    "DEFAULT_ASYMMETRY_FACTOR",
    "DEFAULT_DECAY_EXPONENT",
    "DEFAULT_INFLOW_ANGLE_DEG",
    "INTENSITY_MEASURES",
    "SiteCoefficientLookup",
    "intensity_decay_exponent",
    "rankine_vortex",
    "symmetric_vmax",
    "motion_asymmetry",
    "wind_direction",
    "max_wind_footprint",
    "max_wind_history",
    "wind_snapshots",
]

logger = logging.getLogger(__name__)

#: Decay exponent used by default outside the eyewall. ``None`` selects the
#: intensity-dependent exponent of :func:`intensity_decay_exponent`; a float
#: forces one exponent for every storm (``1`` is the classical Rankine vortex,
#: ``0.5`` the loss-tuned default of natcat 0.1, ``2`` the original behaviour).
DEFAULT_DECAY_EXPONENT: float | None = None
#: Intensity-dependent decay exponent ``n = INTERCEPT + SLOPE * (v - 100) / 100``
#: with ``v`` the symmetric maximum wind in knots, clipped to ``BOUNDS``. Fitted
#: by ``scripts/calibrate_wind_field.py`` to 5,254 observed 34/50/64 kt quadrant
#: wind radii of 131 Atlantic hurricanes (NHC best tracks 2004-2020); 4-fold
#: cross-validation by storm gives the same error as the in-sample fit.
DECAY_EXPONENT_INTERCEPT: float = 0.55
DECAY_EXPONENT_SLOPE: float = 0.27
DECAY_EXPONENT_BOUNDS: tuple[float, float] = (0.3, 1.0)
#: Motion-asymmetry factor used by default (share of the translation speed
#: added on the right of the track and removed on the left). Fitted jointly
#: with the exponent relation to the same observed wind radii.
DEFAULT_ASYMMETRY_FACTOR: float = 0.35
#: The symmetric maximum wind never drops below this share of the best-track
#: maximum wind, whatever the translation speed.
MIN_SYMMETRIC_SHARE: float = 0.5
#: Mean near-surface inflow angle of a hurricane, in degrees, positive inwards:
#: the angle by which the surface wind is turned towards the storm centre from
#: the purely tangential direction. Zhang and Uhlhorn (2012), "Hurricane Sea
#: Surface Inflow Angle and an Observation-Based Parametric Model", *Monthly
#: Weather Review* 140(11), 3587-3605, doi:10.1175/MWR-D-11-00339.1, report a
#: storm-mean inflow angle of -22.6 +/- 2.2 degrees (95% confidence) from more
#: than 1,600 GPS dropwindsondes released on 187 flights into 18 hurricanes,
#: under the convention ``alpha = arctan(v_radial / v_tangential)`` in which a
#: negative angle means flow towards the centre. Their dependence on radius,
#: intensity and azimuth is weak, so the storm mean is used as a single
#: constant rather than a fitted profile.
DEFAULT_INFLOW_ANGLE_DEG: float = 22.6
#: Intensity measures a footprint can report. ``"sustained_1min"`` is the
#: 1-minute sustained wind at 10 m that the vortex itself produces;
#: ``"gust_3s"`` is the 3-second gust, which only a land surface can supply
#: because the gust factor is a function of the surface roughness.
INTENSITY_MEASURES: tuple[str, ...] = ("sustained_1min", "gust_3s")

#: Track columns required to evaluate the wind field.
_REQUIRED_TRACK_COLUMNS: tuple[str, ...] = (
    "latitude",
    "longitude",
    "max_wind_speed_kt",
    "radius_max_wind_nm",
    "translation_speed_kt",
    "heading_deg",
)


def intensity_decay_exponent(vmax: ArrayLike) -> NDArray[np.float64]:
    """Modified-Rankine decay exponent as a function of storm intensity.

    Intense hurricanes have compact wind fields that fall off quickly outside
    the eyewall; weak ones are broad and flat. Observed NHC wind radii imply a
    median exponent of about 0.45 for Category 1 and 0.68 for Category 5, which
    a single exponent cannot serve: 0.5 makes a Category 5 wind field almost
    twice too wide. The linear relation here removes that trend.

    Parameters
    ----------
    vmax : array_like
        Symmetric maximum wind in knots (best-track maximum wind less the
        motion contribution).

    Returns
    -------
    numpy.ndarray
        Decay exponent, clipped to :data:`DECAY_EXPONENT_BOUNDS`.

    Examples
    --------
    >>> intensity_decay_exponent([70.0, 100.0, 150.0]).round(3).tolist()
    [0.469, 0.55, 0.685]
    """
    wind = np.asarray(vmax, dtype=np.float64)
    exponent = DECAY_EXPONENT_INTERCEPT + DECAY_EXPONENT_SLOPE * (wind - 100.0) / 100.0
    return np.clip(exponent, *DECAY_EXPONENT_BOUNDS)


def symmetric_vmax(
    vmax: ArrayLike, translation_speed: ArrayLike, asymmetry_factor: float
) -> NDArray[np.float64]:
    """Maximum wind of the symmetric vortex underlying a best-track maximum wind.

    A best-track maximum wind is the strongest wind anywhere in the storm,
    which sits to the right of the track and already includes the motion
    contribution ``asymmetry_factor * translation_speed``. Removing it before
    the vortex is built keeps the peak of the total field at the best-track
    value instead of above it.

    Parameters
    ----------
    vmax : array_like
        Best-track maximum sustained wind, in knots.
    translation_speed : array_like
        Storm forward speed, in knots.
    asymmetry_factor : float
        Share of the translation speed that projects onto the wind field.

    Returns
    -------
    numpy.ndarray
        Symmetric maximum wind in knots, at least
        :data:`MIN_SYMMETRIC_SHARE` of ``vmax``.

    Examples
    --------
    >>> float(symmetric_vmax(100.0, 20.0, 0.35))
    93.0
    """
    peak = np.asarray(vmax, dtype=np.float64)
    motion = asymmetry_factor * np.asarray(translation_speed, dtype=np.float64)
    return np.maximum(peak - motion, MIN_SYMMETRIC_SHARE * peak)


def rankine_vortex(
    r: ArrayLike,
    vmax: ArrayLike,
    rmw: ArrayLike,
    exponent: ArrayLike | None = DEFAULT_DECAY_EXPONENT,
) -> NDArray[np.float64]:
    """Evaluate a (modified) Rankine vortex wind profile.

    Wind grows linearly inside the radius of maximum wind and decays as a power
    law outside it::

        v(r) = vmax * r / rmw            for r <  rmw
        v(r) = vmax * (rmw / r)**exponent for r >= rmw

    Parameters
    ----------
    r : array_like
        Distance from the storm centre, in nautical miles. Broadcasts against
        ``vmax`` and ``rmw``.
    vmax : array_like
        Maximum sustained wind speed at the RMW, in knots.
    rmw : array_like
        Radius of maximum wind, in nautical miles. Must be positive.
    exponent : array_like or None, default None
        Decay exponent outside the eyewall. ``None`` uses
        :func:`intensity_decay_exponent` of ``vmax``; ``1`` is the classical
        Rankine vortex.

    Returns
    -------
    numpy.ndarray
        Wind speed in knots, broadcast to the common shape of the inputs.

    Examples
    --------
    >>> float(rankine_vortex(0.0, 100.0, 20.0))
    0.0
    >>> float(rankine_vortex(20.0, 100.0, 20.0))
    100.0
    >>> float(rankine_vortex(40.0, 100.0, 20.0, exponent=1.0))
    50.0
    >>> float(rankine_vortex(40.0, 100.0, 20.0).round(1))  # exponent 0.55 at 100 kt
    68.3
    """
    radius = np.asarray(r, dtype=np.float64)
    peak = np.asarray(vmax, dtype=np.float64)
    core = np.asarray(rmw, dtype=np.float64)
    decay = intensity_decay_exponent(peak) if exponent is None else np.asarray(exponent)

    with np.errstate(divide="ignore", invalid="ignore"):
        inner = peak * (radius / core)
        outer = peak * (core / radius) ** decay
    return np.where(radius < core, inner, outer)


def motion_asymmetry(
    bearing_to_point: ArrayLike,
    heading: ArrayLike,
    translation_speed: ArrayLike,
    factor: float = 0.5,
) -> NDArray[np.float64]:
    """Wind contribution from the storm's forward motion.

    Parameters
    ----------
    bearing_to_point : array_like
        Bearing from the storm centre to the location, degrees clockwise from
        north.
    heading : array_like
        Storm heading, degrees clockwise from north.
    translation_speed : array_like
        Storm forward speed, in knots.
    factor : float, default 0.5 (the hazard classes pass DEFAULT_ASYMMETRY_FACTOR, 0.35)
        Fraction of the translation speed that projects onto the wind field.

    Returns
    -------
    numpy.ndarray
        Signed wind speed contribution in knots: positive to the right of the
        track, negative to the left.

    Examples
    --------
    >>> float(motion_asymmetry(90.0, 0.0, 10.0))   # due east of a northbound storm
    5.0
    >>> float(motion_asymmetry(270.0, 0.0, 10.0))  # due west
    -5.0
    """
    relative = np.asarray(bearing_to_point, dtype=np.float64) - np.asarray(
        heading, dtype=np.float64
    )
    delta = (relative + 180.0) % 360.0 - 180.0
    return factor * np.asarray(translation_speed, dtype=np.float64) * np.sin(np.radians(delta))


class SiteCoefficientLookup(Protocol):
    """Structural type of the land-surface object the wind field consumes.

    :class:`natcat.hazards.land_surface.SiteCoefficients` implements it. Only
    these two members are ever touched here, so any object that provides them
    can be passed as ``land_surface``.

    Attributes
    ----------
    n_sectors : int
        Number of wind-direction sectors ``S``. Sector ``s`` is centred on the
        meteorological wind direction ``360 * s / S``, i.e. the direction the
        wind blows *from*, in degrees clockwise from north.
    """

    n_sectors: int

    def at(
        self, coords: ArrayLike, measure: str = "sustained_1min"
    ) -> NDArray[np.float64]:  # pragma: no cover - protocol stub
        """Return the ``(N, S)`` table of coefficients for ``coords``."""
        ...


def wind_direction(
    center_lat: ArrayLike,
    center_lon: ArrayLike,
    coords: ArrayLike,
    *,
    inflow_angle_deg: float = DEFAULT_INFLOW_ANGLE_DEG,
) -> NDArray[np.float64]:
    """Direction the vortex wind blows *from* at each location.

    Tropical-cyclone flow is cyclonic and turned slightly inwards. With
    ``beta`` the bearing from the storm centre to the site and ``alpha`` the
    inflow angle, the wind heads towards ``beta - 90 - alpha`` in the northern
    hemisphere and towards ``beta + 90 + alpha`` in the southern; the
    meteorological direction reported here is that plus 180 degrees, which is
    what the land-surface sectors are indexed by.

    The storm motion vector is deliberately left out of the direction in this
    version: it turns the local wind by a few degrees at most for ordinary
    translation speeds, comfortably inside the +/- 2.2 degree uncertainty of
    the inflow angle itself, and leaving it out makes the sector a function of
    geometry alone.

    Parameters
    ----------
    center_lat, center_lon : array_like
        Storm centre position(s), in degrees. Scalars give an ``(N,)`` result;
        a shape ``(T,)`` sequence of track fixes gives ``(T, N)``.
    coords : array_like
        Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs, in degrees.
    inflow_angle_deg : float, default DEFAULT_INFLOW_ANGLE_DEG (22.6)
        Inflow angle in degrees, positive towards the storm centre.

    Returns
    -------
    numpy.ndarray
        Direction the wind blows from, degrees clockwise from north, in
        ``[0, 360)``.

    Raises
    ------
    ValueError
        If ``coords`` is not ``(N, 2)``.

    Examples
    --------
    A site due east of a northern-hemisphere storm sees the wind blow from the
    south-south-east; the southern-hemisphere mirror image is north-north-east.

    >>> float(wind_direction(25.0, -80.0, [[25.0, -79.0]])[0].round(1))
    157.2
    >>> float(wind_direction(-25.0, -80.0, [[-25.0, -79.0]])[0].round(1))
    22.8
    """
    lat_p, lon_p = _as_coords(coords)
    lat_c = np.asarray(center_lat, dtype=np.float64)
    lon_c = np.asarray(center_lon, dtype=np.float64)
    if lat_c.ndim:
        lat_c = lat_c[..., None]
        lon_c = lon_c[..., None]

    beta = bearing(lat_c, lon_c, lat_p, lon_p)
    turn = np.where(lat_c >= 0.0, 90.0 - inflow_angle_deg, inflow_angle_deg - 90.0)
    return (beta + turn) % 360.0


def _wind_sector_block(
    x: NDArray[np.float64],
    y: NDArray[np.float64],
    lat_t: NDArray[np.float64],
    inflow_angle_deg: float,
    n_sectors: int,
) -> NDArray[np.intp]:
    """Wind-direction sector of every (track point, location) pair.

    ``x`` and ``y`` are the numerator and denominator of the bearing from the
    storm centre to the location (``beta = arctan2(x, y)``), which
    :func:`_wind_block` has already computed for the asymmetry term. The wind
    blows from ``beta + sign * (90 - alpha)`` with ``sign`` +1 in the northern
    hemisphere and -1 in the southern (see :func:`wind_direction`), and sector
    ``s`` is that direction to within half a sector.

    Rotating the bearing vector by ``sign * (90 - alpha) + 180 / S`` puts the
    sector boundaries on the axes of the rotated frame. For the default
    ``S = 8`` the sector is then the octant the rotated vector falls in, read
    off from two sign tests and one magnitude comparison; that is about 3.5
    times faster than an ``arctan2``, a modulo and a floor division per
    element, which is what any other ``S`` falls back to.

    **Known and deliberate**: on the boundaries themselves the two branches can
    disagree by one sector. The ``arctan2`` branch puts a rotated vector lying
    exactly on a boundary ray into the sector that *starts* there; the octant
    branch does so for five of the eight rays and picks the neighbour for the
    positive-x axis, the x = -y ray with x > 0, the negative-y axis and the
    origin. That set has measure zero -- it needs a component of the rotated
    bearing vector to be exactly 0.0 or ``|x| == |y|`` in binary floating
    point, i.e. the site exactly on the storm's own meridian or exactly on a
    45-degree ray of the rotated frame -- and the wind at such a point differs
    from its neighbour's by whatever the two sector coefficients differ by, so
    nothing published here depends on it. It is not fixed because it is not
    free: the tie-breaking comparisons that would make the octant branch exact
    cost about 60 % more than the branch itself (measured on a 400 x 200,000
    block), which is roughly 15 % of a land-surface footprint, to change an
    answer for a set of inputs of probability zero.
    """
    turn = np.where(lat_t >= 0.0, 90.0 - inflow_angle_deg, inflow_angle_deg - 90.0)
    phi = np.radians(turn + 180.0 / n_sectors)
    cos_phi, sin_phi = np.cos(phi), np.sin(phi)
    x_rot = x * cos_phi + y * sin_phi
    y_rot = y * cos_phi - x * sin_phi

    if n_sectors == 8:
        east = x_rot >= 0.0
        north = y_rot >= 0.0
        wide = np.abs(x_rot) >= np.abs(y_rot)
        # Quadrant 0 = NE, 1 = SE, 2 = SW, 3 = NW; within a quadrant the wider
        # of the two components picks the octant, alternating with the quadrant.
        half = east ^ north
        sector = 4 * (~east) + 2 * half + (wide ^ half)
        return sector.astype(np.intp, copy=False)

    width = 360.0 / n_sectors
    sector = (np.degrees(np.arctan2(x_rot, y_rot)) % 360.0) // width
    return sector.astype(np.intp)


def _resolve_coefficients(
    land_surface: SiteCoefficientLookup | None,
    coords: ArrayLike,
    n_locations: int,
    intensity_measure: str,
) -> NDArray[np.float64] | None:
    """Look the land-surface coefficients up once for a whole footprint.

    Resolving the ``(N, S)`` table here rather than inside :func:`_wind_block`
    keeps the lookup out of the chunk loop - the contract caches ``at`` per
    ``coords`` array, and every chunk then only needs a row slice of the result.

    Raises
    ------
    ValueError
        If ``intensity_measure`` is unknown, if a gust measure is requested
        without a land surface, or if ``at`` returns the wrong shape.
    """
    if intensity_measure not in INTENSITY_MEASURES:
        raise ValueError(
            f"Unknown intensity_measure {intensity_measure!r}; expected one of "
            f"{list(INTENSITY_MEASURES)}"
        )
    if land_surface is None:
        if intensity_measure != "sustained_1min":
            raise ValueError(
                f"intensity_measure={intensity_measure!r} needs a land_surface to supply the "
                "gust factor; the bare wind field is a 1-minute sustained wind over water."
            )
        return None
    if n_locations == 0:
        return None

    table = np.asarray(land_surface.at(coords, intensity_measure), dtype=np.float64)
    expected = (n_locations, int(land_surface.n_sectors))
    if table.shape != expected:
        raise ValueError(
            f"land_surface.at returned shape {table.shape}, expected {expected} "
            "(n_locations, n_sectors)"
        )
    return table


def _validate_track(track: pd.DataFrame) -> None:
    """Raise if ``track`` lacks a column the wind field needs."""
    missing = [c for c in _REQUIRED_TRACK_COLUMNS if c not in track.columns]
    if missing:
        raise KeyError(
            f"Track is missing column(s) {missing}. "
            "Run natcat.tracks.prepare_track() to build a processed track."
        )


def _track_arrays(track: pd.DataFrame) -> tuple[NDArray[np.float64], ...]:
    """Extract the wind-field inputs as float columns of shape ``(T, 1)``."""
    _validate_track(track)
    return tuple(
        track[column].to_numpy(dtype=np.float64)[:, None] for column in _REQUIRED_TRACK_COLUMNS
    )


def _as_coords(coords: ArrayLike) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Split an ``(N, 2)`` coordinate array into latitude and longitude."""
    array = np.asarray(coords, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] != 2:
        raise ValueError(f"coords must have shape (N, 2), got {array.shape}")
    return array[:, 0], array[:, 1]


def _chunk_slices(n_locations: int, n_times: int, chunk_size: int):
    """Yield location slices whose (T x n) block stays under ``chunk_size``."""
    per_chunk = max(1, int(chunk_size) // max(1, n_times))
    for start in range(0, n_locations, per_chunk):
        yield slice(start, min(start + per_chunk, n_locations))


def _wind_block(
    lat_t: NDArray[np.float64],
    lon_t: NDArray[np.float64],
    vmax: NDArray[np.float64],
    rmw: NDArray[np.float64],
    speed: NDArray[np.float64],
    heading: NDArray[np.float64],
    lat_p: NDArray[np.float64],
    lon_p: NDArray[np.float64],
    *,
    vortex: str,
    asymmetry_factor: float,
    exponent: float | None,
    vmax_includes_motion: bool = True,
    coefficients: NDArray[np.float64] | None = None,
    inflow_angle_deg: float = DEFAULT_INFLOW_ANGLE_DEG,
) -> NDArray[np.float64]:
    """Total wind speed for every (track point, location) pair, shape ``(T, n)``.

    The great-circle distance and the along-track angle share their expensive
    trigonometric sub-expressions, and the asymmetry term is evaluated as
    ``sin(bearing - heading)`` in closed form, which removes an ``arctan2``, a
    modulo and a ``sin`` per element relative to the naive composition of
    :func:`~natcat.utils.geo.haversine_distance`,
    :func:`~natcat.utils.geo.bearing` and :func:`motion_asymmetry`.

    ``coefficients`` is the ``(n, S)`` land-surface table for these locations,
    already resolved by :func:`_resolve_coefficients` (the caller does it once
    for all chunks). When it is given, each element is multiplied by the
    coefficient of the sector its wind blows from at that track fix, so a
    maximum over the returned block is a maximum over products, never a product
    of maxima. When it is ``None`` not a single extra array is touched and the
    over-water field is returned exactly as before.
    """
    if vortex == "lamb-oseen":
        raise NotImplementedError("Lamb-Oseen vortex is not implemented yet.")
    if vortex != "rankine":
        raise ValueError(f"Unknown vortex type: {vortex!r}")

    phi_t = np.radians(lat_t)
    phi_p = np.radians(lat_p)[None, :]
    sin_phi_t, cos_phi_t = np.sin(phi_t), np.cos(phi_t)
    sin_phi_p, cos_phi_p = np.sin(phi_p), np.cos(phi_p)

    half_delta_lambda = 0.5 * np.radians(lon_p[None, :] - lon_t)
    sin_half_lambda = np.sin(half_delta_lambda)
    cos_half_lambda = np.cos(half_delta_lambda)
    sin_half_phi = np.sin(0.5 * (phi_p - phi_t))

    # Haversine great-circle distance, in nautical miles.
    a = sin_half_phi**2 + cos_phi_t * cos_phi_p * sin_half_lambda**2
    distances = EARTH_RADIUS_NM * 2.0 * np.arctan2(np.sqrt(a), np.sqrt(1.0 - a))

    peak = symmetric_vmax(vmax, speed, asymmetry_factor) if vmax_includes_motion else vmax
    decay = intensity_decay_exponent(peak) if exponent is None else exponent
    with np.errstate(divide="ignore", invalid="ignore"):
        inner = peak * (distances / rmw)
        outer = peak * (rmw / distances) ** decay
    v_sym = np.where(distances < rmw, inner, outer)

    # sin(bearing_to_point - heading) without evaluating the bearing itself:
    # bearing = arctan2(x, y), so sin(b - h) = (x cos h - y sin h) / hypot(x, y).
    sin_lambda = 2.0 * sin_half_lambda * cos_half_lambda
    cos_lambda = 1.0 - 2.0 * sin_half_lambda**2
    x = sin_lambda * cos_phi_p
    y = cos_phi_t * sin_phi_p - sin_phi_t * cos_phi_p * cos_lambda

    heading_rad = np.radians(heading)
    with np.errstate(divide="ignore", invalid="ignore"):
        sin_relative = (x * np.cos(heading_rad) - y * np.sin(heading_rad)) / np.hypot(x, y)
    sin_relative = np.nan_to_num(sin_relative, nan=0.0, posinf=0.0, neginf=0.0)

    wind = v_sym + asymmetry_factor * speed * sin_relative
    if coefficients is None:
        return wind

    sector = _wind_sector_block(x, y, lat_t, inflow_angle_deg, coefficients.shape[1])
    # coefficients[k, sector[t, k]], as one flat gather over the (T, n) block.
    row_start = np.arange(coefficients.shape[0], dtype=np.intp) * coefficients.shape[1]
    wind *= np.ravel(coefficients).take(sector + row_start)
    return wind


def max_wind_footprint(
    track: pd.DataFrame,
    coords: ArrayLike,
    *,
    vortex: str = "rankine",
    asymmetry_factor: float = DEFAULT_ASYMMETRY_FACTOR,
    exponent: float | None = DEFAULT_DECAY_EXPONENT,
    vmax_includes_motion: bool = True,
    land_surface: SiteCoefficientLookup | None = None,
    intensity_measure: str = "sustained_1min",
    inflow_angle_deg: float = DEFAULT_INFLOW_ANGLE_DEG,
    chunk_size: int = 200_000,
) -> NDArray[np.float64]:
    """Maximum wind speed experienced at each location over a whole track.

    Parameters
    ----------
    track : pandas.DataFrame
        Processed track carrying ``latitude``, ``longitude``,
        ``max_wind_speed_kt``, ``radius_max_wind_nm``, ``translation_speed_kt``
        and ``heading_deg``.
    coords : array_like
        Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs, in degrees.
    vortex : {'rankine'}, default 'rankine'
        Symmetric wind profile.
    asymmetry_factor : float, default DEFAULT_ASYMMETRY_FACTOR (0.35)
        Fraction of the translation speed added to the wind field.
    exponent : float or None, default None
        Radial decay exponent outside the eyewall. ``None`` uses the
        intensity-dependent :func:`intensity_decay_exponent`.
    vmax_includes_motion : bool, default True
        Build the symmetric vortex on :func:`symmetric_vmax`, so the peak of
        the total field equals the best-track maximum wind. ``False`` adds the
        motion term on top of the full ``vmax`` (natcat 0.1 behaviour).
    land_surface : SiteCoefficientLookup or None, default None
        Land-surface site coefficients, e.g. a
        :class:`natcat.hazards.land_surface.SiteCoefficients`. ``None`` reports
        the over-water wind unchanged. With a land surface the value at (track
        fix, location) is the over-water wind times the coefficient of the
        sector the wind blows from at that fix, and the maximum is taken over
        that product.
    intensity_measure : {'sustained_1min', 'gust_3s'}, default 'sustained_1min'
        Which coefficient table to ask the land surface for: over-land 1-minute
        sustained wind, or 3-second gust. ``'gust_3s'`` requires a land surface.
    inflow_angle_deg : float, default DEFAULT_INFLOW_ANGLE_DEG (22.6)
        Inflow angle used to turn the vortex geometry into a wind direction
        (:func:`wind_direction`). Only used when ``land_surface`` is given.
    chunk_size : int, default 200_000
        Maximum number of (track point x location) elements held in memory at
        once. Locations are processed in slices of ``chunk_size // len(track)``.

    Returns
    -------
    numpy.ndarray
        Shape ``(N,)`` array of maximum wind speeds in knots, clipped at zero.

    Raises
    ------
    KeyError
        If ``track`` is missing a required column.
    ValueError
        If ``coords`` is not ``(N, 2)``, ``vortex`` is unknown, or the land
        surface and ``intensity_measure`` do not go together.

    Examples
    --------
    >>> from natcat.tracks import load_best_track  # doctest: +SKIP
    >>> max_wind_footprint(load_best_track(2018, "al", "14"), coords)  # doctest: +SKIP
    """
    lat_p, lon_p = _as_coords(coords)
    coefficients = _resolve_coefficients(land_surface, coords, lat_p.size, intensity_measure)
    out = np.zeros(lat_p.size, dtype=np.float64)
    if len(track) == 0 or lat_p.size == 0:
        return out

    lat_t, lon_t, vmax, rmw, speed, heading = _track_arrays(track)

    for sl in _chunk_slices(lat_p.size, len(track), chunk_size):
        block = _wind_block(
            lat_t,
            lon_t,
            vmax,
            rmw,
            speed,
            heading,
            lat_p[sl],
            lon_p[sl],
            vortex=vortex,
            asymmetry_factor=asymmetry_factor,
            exponent=exponent,
            vmax_includes_motion=vmax_includes_motion,
            coefficients=None if coefficients is None else coefficients[sl],
            inflow_angle_deg=inflow_angle_deg,
        )
        np.maximum(out[sl], block.max(axis=0), out=out[sl])

    return out


def max_wind_history(
    track: pd.DataFrame,
    coords: ArrayLike,
    times: ArrayLike,
    *,
    vortex: str = "rankine",
    asymmetry_factor: float = DEFAULT_ASYMMETRY_FACTOR,
    exponent: float | None = DEFAULT_DECAY_EXPONENT,
    vmax_includes_motion: bool = True,
    land_surface: SiteCoefficientLookup | None = None,
    intensity_measure: str = "sustained_1min",
    inflow_angle_deg: float = DEFAULT_INFLOW_ANGLE_DEG,
    chunk_size: int = 200_000,
) -> NDArray[np.float64]:
    """Running-maximum wind speed at each location, sampled at given times.

    The cumulative maximum along the track is computed once with
    :func:`numpy.maximum.accumulate` and then sampled, so the cost is the same
    as a single footprint rather than one footprint per requested time.

    Parameters
    ----------
    track : pandas.DataFrame
        Processed track; must also carry a ``time`` column sorted ascending.
    coords : array_like
        Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs.
    times : array_like
        Shape ``(T,)`` sequence of timestamps at which to report the running
        maximum. Times before the first track fix yield zeros.
    vortex : {'rankine'}, default 'rankine'
        Symmetric wind profile.
    asymmetry_factor : float, default DEFAULT_ASYMMETRY_FACTOR (0.35)
        Fraction of the translation speed added to the wind field.
    exponent : float or None, default None
        Radial decay exponent outside the eyewall. ``None`` uses the
        intensity-dependent :func:`intensity_decay_exponent`.
    vmax_includes_motion : bool, default True
        Build the symmetric vortex on :func:`symmetric_vmax`, so the peak of
        the total field equals the best-track maximum wind. ``False`` adds the
        motion term on top of the full ``vmax`` (natcat 0.1 behaviour).
    land_surface : SiteCoefficientLookup or None, default None
        Land-surface site coefficients, e.g. a
        :class:`natcat.hazards.land_surface.SiteCoefficients`. ``None`` reports
        the over-water wind unchanged. With a land surface the value at (track
        fix, location) is the over-water wind times the coefficient of the
        sector the wind blows from at that fix, and the maximum is taken over
        that product.
    intensity_measure : {'sustained_1min', 'gust_3s'}, default 'sustained_1min'
        Which coefficient table to ask the land surface for: over-land 1-minute
        sustained wind, or 3-second gust. ``'gust_3s'`` requires a land surface.
    inflow_angle_deg : float, default DEFAULT_INFLOW_ANGLE_DEG (22.6)
        Inflow angle used to turn the vortex geometry into a wind direction
        (:func:`wind_direction`). Only used when ``land_surface`` is given.
    chunk_size : int, default 200_000
        Maximum number of (track point x location) elements per chunk.

    Returns
    -------
    numpy.ndarray
        Shape ``(T, N)`` array of wind speeds in knots. Each column is
        non-decreasing in time, and the last row equals
        :func:`max_wind_footprint` when ``times[-1]`` covers the whole track.

    Raises
    ------
    KeyError
        If ``track`` is missing a required column or ``time``.
    ValueError
        If ``coords`` is not ``(N, 2)``, or the land surface and
        ``intensity_measure`` do not go together.
    """
    if "time" not in track.columns:
        raise KeyError("max_wind_history requires a 'time' column on the track")

    lat_p, lon_p = _as_coords(coords)
    coefficients = _resolve_coefficients(land_surface, coords, lat_p.size, intensity_measure)
    requested = pd.to_datetime(pd.Series(np.asarray(times).ravel())).to_numpy(
        dtype="datetime64[ns]"
    )
    out = np.zeros((requested.size, lat_p.size), dtype=np.float64)
    if len(track) == 0 or lat_p.size == 0 or requested.size == 0:
        return out

    track_times = pd.to_datetime(track["time"]).to_numpy(dtype="datetime64[ns]")
    # Row index of the last track fix at or before each requested time; -1 = none.
    row_index = np.searchsorted(track_times, requested, side="right") - 1
    covered = row_index >= 0
    if not covered.any():
        return out

    lat_t, lon_t, vmax, rmw, speed, heading = _track_arrays(track)

    for sl in _chunk_slices(lat_p.size, len(track), chunk_size):
        block = _wind_block(
            lat_t,
            lon_t,
            vmax,
            rmw,
            speed,
            heading,
            lat_p[sl],
            lon_p[sl],
            vortex=vortex,
            asymmetry_factor=asymmetry_factor,
            exponent=exponent,
            vmax_includes_motion=vmax_includes_motion,
            coefficients=None if coefficients is None else coefficients[sl],
            inflow_angle_deg=inflow_angle_deg,
        )
        running = np.maximum.accumulate(block, axis=0)
        np.maximum(running, 0.0, out=running)
        out[covered, sl] = running[row_index[covered]]

    return out


def wind_snapshots(
    track: pd.DataFrame,
    coords: ArrayLike,
    times: ArrayLike,
    *,
    vortex: str = "rankine",
    asymmetry_factor: float = DEFAULT_ASYMMETRY_FACTOR,
    exponent: float | None = DEFAULT_DECAY_EXPONENT,
    vmax_includes_motion: bool = True,
    land_surface: SiteCoefficientLookup | None = None,
    intensity_measure: str = "sustained_1min",
    inflow_angle_deg: float = DEFAULT_INFLOW_ANGLE_DEG,
    chunk_size: int = 200_000,
) -> NDArray[np.float64]:
    """Instantaneous wind speed at each location, sampled at given times.

    Where :func:`max_wind_history` reports the running maximum, this reports the
    wind field of the storm *as it stands* at each requested time: the field of
    the last track fix at or before that time. It is what a map of the moving
    storm shows, and what :func:`~natcat.plotting.animate_footprint` overlays.

    Parameters
    ----------
    track : pandas.DataFrame
        Processed track; must also carry a ``time`` column sorted ascending.
    coords : array_like
        Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs.
    times : array_like
        Shape ``(T,)`` sequence of timestamps. Times before the first track fix
        yield zeros; times after the last fix yield the field of the last fix.
    vortex : {'rankine'}, default 'rankine'
        Symmetric wind profile.
    asymmetry_factor : float, default DEFAULT_ASYMMETRY_FACTOR (0.35)
        Fraction of the translation speed added to the wind field.
    exponent : float or None, default None
        Radial decay exponent outside the eyewall. ``None`` uses the
        intensity-dependent :func:`intensity_decay_exponent`.
    vmax_includes_motion : bool, default True
        Build the symmetric vortex on :func:`symmetric_vmax`, so the peak of
        the total field equals the best-track maximum wind.
    land_surface : SiteCoefficientLookup or None, default None
        Land-surface site coefficients, e.g. a
        :class:`natcat.hazards.land_surface.SiteCoefficients`. ``None`` reports
        the over-water wind unchanged. With a land surface the value at (track
        fix, location) is the over-water wind times the coefficient of the
        sector the wind blows from at that fix, and the maximum is taken over
        that product.
    intensity_measure : {'sustained_1min', 'gust_3s'}, default 'sustained_1min'
        Which coefficient table to ask the land surface for: over-land 1-minute
        sustained wind, or 3-second gust. ``'gust_3s'`` requires a land surface.
    inflow_angle_deg : float, default DEFAULT_INFLOW_ANGLE_DEG (22.6)
        Inflow angle used to turn the vortex geometry into a wind direction
        (:func:`wind_direction`). Only used when ``land_surface`` is given.
    chunk_size : int, default 200_000
        Maximum number of (time x location) elements per chunk.

    Returns
    -------
    numpy.ndarray
        Shape ``(T, N)`` array of wind speeds in knots, floored at zero.

    Raises
    ------
    KeyError
        If ``track`` is missing a required column or ``time``.
    ValueError
        If ``coords`` is not ``(N, 2)``, or the land surface and
        ``intensity_measure`` do not go together.
    """
    if "time" not in track.columns:
        raise KeyError("wind_snapshots requires a 'time' column on the track")

    lat_p, lon_p = _as_coords(coords)
    coefficients = _resolve_coefficients(land_surface, coords, lat_p.size, intensity_measure)
    requested = pd.to_datetime(pd.Series(np.asarray(times).ravel())).to_numpy(
        dtype="datetime64[ns]"
    )
    out = np.zeros((requested.size, lat_p.size), dtype=np.float64)
    if len(track) == 0 or lat_p.size == 0 or requested.size == 0:
        return out

    track_times = pd.to_datetime(track["time"]).to_numpy(dtype="datetime64[ns]")
    # Row index of the last track fix at or before each requested time; -1 = none.
    row_index = np.searchsorted(track_times, requested, side="right") - 1
    covered = row_index >= 0
    if not covered.any():
        return out

    # Only the fixes that are actually sampled need a wind field.
    rows = row_index[covered]
    lat_t, lon_t, vmax, rmw, speed, heading = (a[rows] for a in _track_arrays(track))

    for sl in _chunk_slices(lat_p.size, rows.size, chunk_size):
        block = _wind_block(
            lat_t,
            lon_t,
            vmax,
            rmw,
            speed,
            heading,
            lat_p[sl],
            lon_p[sl],
            vortex=vortex,
            asymmetry_factor=asymmetry_factor,
            exponent=exponent,
            vmax_includes_motion=vmax_includes_motion,
            coefficients=None if coefficients is None else coefficients[sl],
            inflow_angle_deg=inflow_angle_deg,
        )
        out[covered, sl] = np.maximum(block, 0.0)

    return out
