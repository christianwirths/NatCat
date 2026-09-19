"""Land-surface effects on the tropical-cyclone surface wind.

The parametric vortex of :mod:`natcat.hazards.wind_field` paints a *marine*
1-minute sustained wind at 10 m. What a building on land actually sees is
slower, because the land is rougher than the sea, and gustier, for the same
reason. This module turns a surface-roughness length into the two multipliers
that carry the over-water wind onto land::

    v_sustained_land = v_water_1min * site_coefficient(z0_eff)
    v_gust_3s_land   = v_water_1min * gust_coefficient(z0_eff)

Both are precomputed per location and per wind-direction sector, because the
roughness that matters is the roughness of the few kilometres *upwind*, which
depends on where the wind comes from. That is the structure used operationally
by the Florida Public Hurricane Loss Model (Powell et al. 2005) and, with
machine-learned coefficients, by Reask Metryc (Mani, B., et al. 2026); here the
coefficients come from published boundary-layer physics instead.

The chain, all at the standard reference height of 10 m
-------------------------------------------------------

1. **Over-water 1-min sustained -> over-water mean wind.** A "1-minute
   sustained" wind is the highest 1-min average within a longer observation
   period, i.e. a *gust* of 60 s duration, so it exceeds the true mean wind by
   the gust factor ``G_60`` for at-sea exposure (Harper, Kepert & Ginger 2010,
   WMO/TD-1555, sections 1.3-1.4). "Within a longer observation period" has to
   be made concrete: everything here uses Harper's hourly reference block,
   ``To = 3600`` s. See :data:`REFERENCE_PERIOD_S` for what the 10-minute
   block would do instead (about 6 % lower coefficients at typical land
   roughness).

2. **Over-water mean -> over-land mean.** The wind aloft is unchanged by the
   surface, so a change of roughness changes the friction velocity and the
   log-law profile together (Simiu & Scanlan 1996, *Wind Effects on
   Structures*, 3rd ed., Eqs. 2.2.18 and 2.2.32)::

       u*_2 / u*_1 = (z0_2 / z0_1) ** 0.0706
       V_2(z) / V_1(z) = (z0_2 / z0_1) ** 0.0706 * ln(z / z0_2) / ln(z / z0_1)

   Vickery et al. (2009, *J. Appl. Meteor. Climatol.* 48, 381-405, their
   Fig. 12) show that for the shallow (~600 m) tropical-cyclone boundary layer
   this relation agrees with their own sea-to-land transition model and with
   ESDU (1982); it is also the relation the FPHLM uses (Powell et al. 2005).

3. **Over-land mean -> over-land sustained and gust.** Harper et al. (2010)
   Eq. 14 writes every gust factor as ``G = 1 + g * Iu`` with ``Iu`` the
   longitudinal turbulence intensity and ``g`` a duration-dependent peak
   factor, and their Eq. 11 ties ``Iu`` to roughness under the strong-wind,
   neutral-stability assumptions of tropical cyclones::

       Iu(z0) = 1 / ln(z / z0)

Why this parameterisation and not the full modified-ESDU machinery
------------------------------------------------------------------

Harper et al. (2010) Appendix D derives the peak factor ``g`` spectrally and
then calibrates it against assembled tropical-cyclone gust data; the result is
their recommended Table 1.1. Rather than re-implement a spectral model whose
published form we could only read as scanned equations, we take the peak
factors *from* Table 1.1, which is the calibrated end product: dividing
``G - 1`` by the ``Iu`` of Table 4.1 gives the same ``g`` for all four
exposure classes, as the theory requires - exactly at 3 s and 180 s, and to
the rounding of the two-decimal published table (3 % at 60 s, 8 % at 120 s,
11 % at 600 s) elsewhere. See :data:`PEAK_FACTORS` for the numbers.

This has two useful consequences. Eq. 11 reproduces Harper's Table 4.1
``Iu``-to-``z0`` mapping to three decimals (0.1010 / 0.1505 / 0.2015 / 0.2489
against 0.100 / 0.150 / 0.200 / 0.250), and ``1 + g * Iu`` reproduces the whole
hourly-reference block of Table 1.1 (20 cells) with a maximum error of 0.0068
and an rms error of 0.0030 - 19 of the 20 within the +/-0.005 rounding of the
published table, the last (in-land, 120 s) just outside it. The gust factors
are therefore a smooth function of
``z0`` that passes through Harper's four named exposure classes instead of
snapping to them.

Cross-checks against independent published numbers
--------------------------------------------------

=========================================================  ========  ==========
Quantity                                                   here      published
=========================================================  ========  ==========
``G_3,3600`` at open terrain, z0 = 0.03 m                   1.516     1.52 [1]_
mean wind, z0 0.03 -> 0.35 m (reduction)                    31.4 %    ~32 % [2]_
1-min wind, z0 0.03 -> 0.35 m (reduction)                   23.3 %    ~25 % [2]_
3-s gust, z0 0.03 -> 0.35 m (reduction)                     14.2 %    ~18 % [2]_
mean wind, z0 0.0013 -> 0.03 m (land / water)               0.810     ~0.81 [3]_
=========================================================  ========  ==========

.. [1] Durst (1960) / ASCE 7 open-terrain 3-s gust factor, as tabulated by
       Harper et al. (2010) Figure 4.1b.
.. [2] Hazus 5.1 Hurricane Model Technical Manual, section 4.4.7.
.. [3] Vickery et al. (2009) Figure 12, Simiu & Scanlan curve; Hazus 5.1
       Figure 4-12.

The 3-s gust reduction is the one visible disagreement: Hazus works from the
extra-tropical ESDU turbulence intensities, Harper's are the higher
tropical-cyclone values, and a higher ``Iu`` makes the gust factor grow faster
with roughness, which partly offsets the mean-wind reduction. We follow Harper
because the whole chain here is tropical-cyclone specific, and record the
discrepancy rather than tuning it away.

Effective upwind roughness
--------------------------

:func:`effective_roughness` averages ``ln z0`` over a wedge of +/- 180/S
degrees pointing upwind, out to ``fetch_km`` (default 3 km, the distance
Powell et al. 2005 identify as most influential), with an exponential
distance weight. The decay length :data:`FETCH_DECAY_KM` comes from a 1-D
reading of the statement in Vickery et al. (2009) section 4 and Hazus 5.1
Figure 4-13 that "at a distance of about 1 km approximately 60 % of the
transition has already occurred": ``1 - exp(-1 / L) = 0.60``. Because the
kernel is two-dimensional, 33 % of its weight - not 60 % - actually lies
within 1 km, and its weighted-mean fetch is 1.45 km; see
:data:`FETCH_DECAY_KM`, which also records that this whole construction is a
heuristic substitute for an internal-boundary-layer model. Averaging is
logarithmic because ``z0`` enters the profile only through ``ln z0``
(Wieringa 1986; Powell et al. 2005 use the Schmid & Oke 1990 source area model
for the same purpose).

Water cells carry the marine roughness, so a coastal site in onshore flow
averages mostly sea and comes out close to marine exposure, while the same
site in offshore flow sees the land behind it. The sea-to-land transition is
therefore an emergent property of the averaging, not a separate model.

Nothing in this module is fitted to losses. Every constant carries its source.

References
----------
Harper, B. A., J. D. Kepert and J. D. Ginger, 2010: *Guidelines for converting
between various wind averaging periods in tropical cyclone conditions*.
WMO/TD-No. 1555, World Meteorological Organization, 54 pp.

Hazus 5.1 Hurricane Model Technical Manual, FEMA, 2022, section 4.4.

Powell, M. D., P. J. Vickery and T. A. Reinhold, 2003: Reduced drag
coefficient for high wind speeds in tropical cyclones. *Nature* 422, 279-283.

Powell, M. D. and co-authors, 2005: State of Florida hurricane loss projection
model: atmospheric science component. *J. Wind Eng. Ind. Aerodyn.* 93,
651-674.

Schmid, H. P. and T. R. Oke, 1990: A model to estimate the source area
contributing to turbulent exchange in the surface layer over patchy terrain.
*Quart. J. Roy. Meteor. Soc.* 116, 965-988.

Simiu, E. and R. H. Scanlan, 1996: *Wind Effects on Structures: Fundamentals
and Applications to Design*, 3rd ed., Wiley.

Vickery, P. J., D. Wadhera, M. D. Powell and Y. Chen, 2009: A hurricane
boundary layer and wind field model for use in engineering applications.
*J. Appl. Meteor. Climatol.* 48, 381-405.
"""

from __future__ import annotations

import hashlib
import logging
import warnings
import weakref
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.signal import oaconvolve

from ..config import EARTH_RADIUS_KM

__all__ = [
    "DEFAULT_FETCH_KM",
    "DEFAULT_N_SECTORS",
    "FETCH_DECAY_KM",
    "GUST_DURATION_S",
    "MARINE_ROUGHNESS_M",
    "MAX_ROUGHNESS_M",
    "MEASURES",
    "MIN_ROUGHNESS_M",
    "OPEN_TERRAIN_ROUGHNESS_M",
    "OUTSIDE_GRID_WARN_FRACTION",
    "PEAK_FACTORS",
    "PEAK_FACTOR_DURATIONS_S",
    "REFERENCE_HEIGHT_M",
    "REFERENCE_PERIOD_S",
    "ROUGHNESS_CHANGE_EXPONENT",
    "SUSTAINED_DURATION_S",
    "TILE_AGGREGATIONS",
    "PointCoefficients",
    "SiteCoefficients",
    "effective_roughness",
    "gust_coefficient",
    "gust_factor",
    "mean_wind_ratio",
    "peak_factor",
    "site_coefficient",
    "turbulence_intensity",
    "wind_sector",
]

logger = logging.getLogger(__name__)

#: Number of wind-direction sectors. Sector ``s`` is centred on the
#: meteorological wind direction ``360 * s / S`` (the direction the wind blows
#: *from*), so sector 0 is wind from the north and its fetch lies to the north.
#: Eight matches the 45-degree octants of the Florida Public Hurricane Loss
#: Model (Powell et al. 2005).
DEFAULT_N_SECTORS: int = 8

#: Standard anemometer reference height in metres. Every relation here is
#: written at +10 m (Harper et al. 2010 section 2.1; WMO practice).
REFERENCE_HEIGHT_M: float = 10.0

#: Over-water roughness length under tropical-cyclone winds, in metres.
#: Harper et al. (2010) Table 4.1 "at-sea" class, chosen there to be consistent
#: with the GPS-dropsonde estimates of Powell et al. (2003), whose ``z0`` stops
#: growing above about 40 m/s and falls back towards 5e-4 m in the eyewall.
#: With :func:`turbulence_intensity` it gives ``Iu = 0.101`` against Harper's
#: tabulated 0.100.
MARINE_ROUGHNESS_M: float = 0.0005

#: "Standard exposure" over land, in metres: level country, low grass, airport
#: surrounds. Harper et al. (2010) section 2.1 and Table 2.1; the same value
#: anchors ASCE 7 Exposure C and the Hazus hurricane hazard (Hazus 5.1
#: section 4.4).
OPEN_TERRAIN_ROUGHNESS_M: float = 0.03

#: Roughness lengths are clipped into this range before use. The lower bound
#: keeps ``ln(z / z0)`` finite for numerically zero roughness; the upper bound
#: is the top of Harper et al. (2010) Table 2.1's "closed" class (mature
#: rainforest, inner-city buildings), beyond which a 10 m reference height sits
#: inside the roughness sublayer and the log law stops being meaningful.
MIN_ROUGHNESS_M: float = 1e-6
MAX_ROUGHNESS_M: float = 2.0

#: Exponent of the roughness-change relation ``u*_2 / u*_1 =
#: (z0_2 / z0_1) ** 0.0706``. Simiu & Scanlan (1996) Eq. 2.2.32, quoted
#: verbatim in that form by Simiu, Vickery & Kareem (2007,
#: *J. Struct. Eng.* 133, 1043-1045); the same relation underlies the terrain
#: conversion of the FPHLM (Powell et al. 2005) and of Eurocode 1991-1-4.
ROUGHNESS_CHANGE_EXPONENT: float = 0.0706

#: Gust duration of the "1-minute sustained" wind, in seconds.
SUSTAINED_DURATION_S: float = 60.0
#: Gust duration used for damage, in seconds (Hazus 5.1 section 4.4.7 states
#: all Hazus damage functions are driven by the peak 3-s gust).
GUST_DURATION_S: float = 3.0

#: Peak factors ``g`` of Harper et al. (2010) Eq. 14, ``G_tau,3600 = 1 + g *
#: Iu``, for gust durations :data:`PEAK_FACTOR_DURATIONS_S` and an hourly
#: reference period. Obtained from the 3600 s block of their Table 1.1 by
#: dividing ``G - 1`` by the turbulence intensity of their Table 4.1, and
#: averaging over the four exposure classes.
#:
#: How well the four classes agree, exactly:
#:
#: ======  =====================================  =======  ==============
#: tau     g per class (at-sea ... in-land)       mean     spread
#: ======  =====================================  =======  ==============
#: 3 s     3.00 / 3.00 / 3.00 / 3.00              3.000    0 %
#: 60 s    1.10 / 1.133 / 1.10 / 1.12             1.113    3.0 %
#: 120 s   0.70 / 0.733 / 0.75 / 0.76             0.736    8.2 %
#: 180 s   0.60 / 0.60 / 0.60 / 0.60              0.600    0 %
#: 600 s   0.30 / 0.333 / 0.30 / 0.32             0.313    10.6 %
#: ======  =====================================  =======  ==============
#:
#: The agreement is *exact* only at 3 s and 180 s. Everywhere else the spread
#: is what the rounding of a two-decimal ``G`` produces: taking the mean ``g``
#: reproduces every published ``G`` to within the +/-0.005 of its own
#: rounding, with one exception (the in-land class at 120 s, which misses by
#: 0.001). That the four classes agree at all is still the check that
#: ``1 + g * Iu`` is the form Harper used - the two durations natcat's own
#: chain uses, 3 s and 60 s, are the exact one and the tightest inexact one -
#: but the constants for 120 s and 600 s carry a few per cent of the table's
#: rounding with them.
PEAK_FACTOR_DURATIONS_S: tuple[float, ...] = (3.0, 60.0, 120.0, 180.0, 600.0)
PEAK_FACTORS: tuple[float, ...] = (3.000, 1.113, 0.736, 0.600, 0.313)

#: Reference observation period ``To`` of every gust factor here, in seconds.
#:
#: Harper et al. (2010) Table 1.1 is indexed by *both* the gust duration and
#: the observation period the gust is the maximum within, and the answer
#: depends on the second as much as on the first. This chain takes the whole
#: hourly-reference block: the best-track "1-minute sustained" wind is read as
#: the strongest 1-minute average within an hour, and the over-land sustained
#: wind and gust it produces are on the same hourly reference.
#:
#: That is a *choice*, and it is the one that matters most after the roughness
#: table. Reading the best-track wind on a 10-minute reference instead
#: (``To = 600`` s, the next block of the same table) lowers every coefficient:
#: -2.2 % at open terrain, -5.7 % at z0 = 0.4 m, -7.9 % at forest, and
#: -2 to -5.5 % for the gust coefficient. It is not used, for two reasons.
#: WMO practice and the NHC's own definition put the 1-minute sustained wind
#: in a longer observing context than ten minutes, and the 600 s block of
#: Table 1.1 is far less self-consistent than the 3600 s one: the implied peak
#: factors spread by 47 % across the four exposure classes at 60 s (against
#: 3 % for the hourly block), because its entries are rounded two-decimal
#: numbers close to 1.
REFERENCE_PERIOD_S: float = 3600.0

#: Default upwind fetch in km over which the effective roughness is averaged.
#: Powell et al. (2005): "the flow is most influenced by the roughness of the
#: terrain 3 km upstream of the zip code centroid".
DEFAULT_FETCH_KM: float = 3.0

#: e-folding length in km of the exponential distance weight applied inside the
#: upwind wedge, ``exp(-r / FETCH_DECAY_KM)``. Set from a *one-dimensional*
#: reading of the ESDU/Vickery fetch response: Vickery et al. (2009) section 4
#: and Hazus 5.1 Figure 4-13 state that about 60 % of the sea-to-land
#: transition of the 10 m wind is complete after 1 km of new fetch, and
#: ``1 - exp(-1 / L) = 0.60`` gives this ``L``.
#:
#: The kernel of :func:`effective_roughness` is two-dimensional, so it does
#: **not** put 60 % of its weight inside 1 km: spreading the same weight over
#: a widening wedge pushes it outwards. In the shipped configuration (0.002
#: degree raster, 3 km fetch, eight sectors, at 30 N) 33 % of the kernel
#: weight lies within 1 km, the weighted-mean fetch is 1.45 km and the median
#: 1.39 km. Reading the 60 % statement onto the 1-D decay rather than onto the
#: 2-D kernel is a choice, and it is not the only defensible one.
#:
#: More generally, the whole construction - an equilibrium roughness-change
#: relation evaluated on a distance-weighted log mean - is a **heuristic
#: substitute for an internal-boundary-layer model**. A real IBL model carries
#: the height of the layer that has adjusted to the new surface and therefore
#: the memory of terrain much further upwind: Hazus 5.1 limits its fetch at
#: 20 km, and the FPHLM (Powell et al. 2005) runs a separate coastal-transition
#: model on top of its terrain reduction. Neither is implemented here. The
#: measured sensitivity is small - the station validation moves by 0.4 m/s of
#: RMSE between a 1 km and a 10 km fetch - which is why the constant is left
#: where the literature reading put it rather than being re-derived or fitted.
FETCH_DECAY_KM: float = 1.0913566679372915  # -1 / ln(0.4)

#: Intensity measures a :class:`SiteCoefficients` table can be read for.
MEASURES: tuple[str, ...] = ("sustained_1min", "gust_3s")

#: How :meth:`SiteCoefficients.from_roughness` reduces the fine roughness grid
#: onto a coarser target cell.
#:
#: ``"centre"``
#:     Sample the fine-grid coefficient at the target cell centre. Cheapest and
#:     what a point location would see, but a 4.6 km exposure tile sampled at
#:     one 222 m point is noisy: whether the centre happens to fall in a wood
#:     or on a field swings the coefficient by 20 %.
#: ``"mean"``
#:     Average the fine-grid coefficients over the target cell's footprint.
#: ``"built_up"``
#:     Average them weighted by the built-up area fraction, falling back to the
#:     plain mean in cells with no built-up land. Buildings stand in built-up
#:     cells, not in the forest beside them, so this is the average the
#:     *exposure* of the cell actually experiences.
TILE_AGGREGATIONS: tuple[str, ...] = ("centre", "mean", "built_up")

#: Kilometres per degree of latitude on natcat's spherical Earth.
_KM_PER_DEGREE: float = np.pi * EARTH_RADIUS_KM / 180.0

#: Largest half-width, in cells, of a directional fetch kernel. A 3 km fetch on
#: a 100 m raster needs 30; anything beyond this means the raster resolution and
#: the fetch are wildly mismatched and the convolution would be ruinous.
_MAX_KERNEL_HALF_WIDTH: int = 1024

#: How many ``coords`` arrays :meth:`SiteCoefficients.at` remembers indices for.
_INDEX_CACHE_SIZE: int = 4

#: Share of requested locations that may fall outside a :class:`SiteCoefficients`
#: grid before :meth:`SiteCoefficients.at` warns. Those locations silently get
#: marine exposure, which is right for a handful of genuinely offshore points
#: and wrong - by 30 % of the wind - for a portfolio the grid does not cover,
#: so the threshold is set low enough to catch the second case and high enough
#: to stay quiet about the first.
OUTSIDE_GRID_WARN_FRACTION: float = 0.05


def _clip_roughness(z0: ArrayLike) -> NDArray[np.float64]:
    """Roughness lengths as float64, clipped to the usable log-law range."""
    values = np.asarray(z0, dtype=np.float64)
    if np.any(~np.isfinite(values)):
        raise ValueError("roughness lengths must be finite")
    if np.any(values <= 0.0):
        raise ValueError("roughness lengths must be positive")
    return np.clip(values, MIN_ROUGHNESS_M, MAX_ROUGHNESS_M)


def turbulence_intensity(
    z0: ArrayLike, height_m: float = REFERENCE_HEIGHT_M
) -> NDArray[np.float64]:
    """Longitudinal turbulence intensity of a strong wind over roughness ``z0``.

    Harper et al. (2010) Eq. 11: combining the neutral log law with the
    strong-wind approximation ``sigma_u = 2.5 * u*`` removes the friction
    velocity and von Karman's constant and leaves ``Iu = 1 / ln(z / z0)``.

    Parameters
    ----------
    z0 : array_like
        Surface roughness length in metres, clipped to
        ``[MIN_ROUGHNESS_M, MAX_ROUGHNESS_M]``.
    height_m : float, default REFERENCE_HEIGHT_M (10)
        Height above the surface in metres.

    Returns
    -------
    numpy.ndarray
        Turbulence intensity, dimensionless.

    Examples
    --------
    Harper et al. (2010) Table 4.1 pairs at-sea / off-sea / off-land / in-land
    exposure with ``Iu`` of 0.100 / 0.150 / 0.200 / 0.250; Eq. 11 recovers the
    same numbers from the tabulated roughness lengths.

    >>> turbulence_intensity([0.0005, 0.013, 0.07, 0.18]).round(3).tolist()
    [0.101, 0.15, 0.202, 0.249]
    """
    if height_m <= MAX_ROUGHNESS_M:
        raise ValueError("height_m must be above the maximum roughness length")
    return 1.0 / np.log(height_m / _clip_roughness(z0))


def peak_factor(duration_s: ArrayLike) -> NDArray[np.float64]:
    """Peak factor ``g`` for a gust of ``duration_s`` within an hourly period.

    The number of standard deviations by which the expected strongest
    ``duration_s`` average within an hour exceeds the true mean wind, so that
    ``G = 1 + g * Iu`` (Harper et al. 2010 Eq. 14). Values are interpolated
    linearly in ``ln(duration)`` between :data:`PEAK_FACTOR_DURATIONS_S` and
    :data:`PEAK_FACTORS`, and held constant outside that range; the two
    durations natcat actually uses, 3 s and 60 s, are tabulated points.

    Parameters
    ----------
    duration_s : array_like
        Gust duration in seconds.

    Returns
    -------
    numpy.ndarray
        Peak factor, dimensionless.

    Examples
    --------
    >>> peak_factor([3.0, 60.0]).tolist()
    [3.0, 1.113]
    """
    duration = np.asarray(duration_s, dtype=np.float64)
    if np.any(~np.isfinite(duration)) or np.any(duration <= 0.0):
        raise ValueError("gust durations must be finite and positive")
    return np.interp(np.log(duration), np.log(PEAK_FACTOR_DURATIONS_S), np.asarray(PEAK_FACTORS))


def wind_sector(
    direction_from_deg: ArrayLike, n_sectors: int = DEFAULT_N_SECTORS
) -> NDArray[np.intp]:
    """Wind-direction sector index of a meteorological wind direction.

    Sector ``s`` is centred on ``360 * s / n_sectors`` degrees clockwise from
    north, measured as the direction the wind blows *from*, so sector 0 is wind
    from the north and its upwind fetch lies to the north of the site.

    Parameters
    ----------
    direction_from_deg : array_like
        Direction the wind blows from, degrees clockwise from north. Values
        outside ``[0, 360)`` are wrapped.
    n_sectors : int, default DEFAULT_N_SECTORS (8)
        Number of sectors.

    Returns
    -------
    numpy.ndarray
        Sector indices in ``[0, n_sectors)``.

    Examples
    --------
    With eight sectors the boundaries sit at 22.5, 67.5, ... degrees.

    >>> wind_sector([0.0, 22.4, 22.6, 180.0, 350.0]).tolist()
    [0, 0, 1, 4, 0]
    """
    if n_sectors < 1:
        raise ValueError("n_sectors must be at least 1")
    width = 360.0 / n_sectors
    direction = np.asarray(direction_from_deg, dtype=np.float64)
    sector = ((direction + 0.5 * width) % 360.0) // width
    return sector.astype(np.intp)


def mean_wind_ratio(
    z0: ArrayLike,
    z0_ref: float = MARINE_ROUGHNESS_M,
    height_m: float = REFERENCE_HEIGHT_M,
) -> NDArray[np.float64]:
    """Equilibrium mean-wind ratio between two surface roughnesses.

    The wind well above the surface is unchanged by a change of roughness, so
    the surface stress and the log-law profile adjust together. Simiu &
    Scanlan (1996) Eqs. 2.2.32 and 2.2.18::

        V(z; z0) / V(z; z0_ref)
            = (z0 / z0_ref) ** 0.0706 * ln(z / z0) / ln(z / z0_ref)

    This is a *fully transitioned* ratio: it assumes the boundary layer is in
    equilibrium with ``z0`` at height ``z``. Vickery et al. (2009) show the
    relation matches their tropical-cyclone sea-to-land transition model for
    the boundary-layer heights typical of hurricanes.

    Parameters
    ----------
    z0 : array_like
        Local surface roughness length in metres.
    z0_ref : float, default MARINE_ROUGHNESS_M
        Roughness length the wind is referenced to, in metres.
    height_m : float, default REFERENCE_HEIGHT_M (10)
        Height above the surface in metres.

    Returns
    -------
    numpy.ndarray
        Mean-wind ratio, dimensionless; 1 where ``z0 == z0_ref``.

    Examples
    --------
    Vickery et al. (2009) Figure 12 gives a fully transitioned land/water mean
    wind ratio of about 0.81 for ``z0`` 0.0013 m at sea and 0.03 m over open
    terrain.

    >>> float(mean_wind_ratio(0.03, 0.0013).round(3))
    0.81

    Hazus 5.1 section 4.4.7 puts the hourly-mean reduction from open (0.03 m)
    to suburban (0.35 m) terrain at about 32 %.

    >>> float((mean_wind_ratio(0.35, 0.03)).round(3))
    0.686
    """
    local = _clip_roughness(z0)
    reference = float(_clip_roughness(z0_ref))
    if height_m <= MAX_ROUGHNESS_M:
        raise ValueError("height_m must be above the maximum roughness length")
    stress_ratio = (local / reference) ** ROUGHNESS_CHANGE_EXPONENT
    profile_ratio = np.log(height_m / local) / np.log(height_m / reference)
    return stress_ratio * profile_ratio


def _amplification(z0: ArrayLike, duration_s: float, height_m: float) -> NDArray[np.float64]:
    """``1 + g * Iu``: gust of ``duration_s`` relative to the true mean wind."""
    return 1.0 + float(peak_factor(duration_s)) * turbulence_intensity(z0, height_m)


def gust_factor(
    z0: ArrayLike,
    *,
    gust_s: float = GUST_DURATION_S,
    base_s: float | None = SUSTAINED_DURATION_S,
    height_m: float = REFERENCE_HEIGHT_M,
) -> NDArray[np.float64]:
    """Gust factor between two averaging durations at the same site.

    Both durations are read as gusts, i.e. as the strongest average of that
    length within an hour, and both are referred to the same true mean wind
    (Harper et al. 2010 section 1.4 is emphatic that gusts may only be
    converted via the mean)::

        G(gust_s | base_s) = (1 + g(gust_s) * Iu) / (1 + g(base_s) * Iu)

    Parameters
    ----------
    z0 : array_like
        Surface roughness length in metres.
    gust_s : float, default GUST_DURATION_S (3)
        Duration of the gust, in seconds.
    base_s : float or None, default SUSTAINED_DURATION_S (60)
        Duration the gust is expressed relative to, in seconds. ``None`` gives
        the gust factor relative to the true mean wind.
    height_m : float, default REFERENCE_HEIGHT_M (10)
        Height above the surface in metres.

    Returns
    -------
    numpy.ndarray
        Gust factor, dimensionless.

    Examples
    --------
    Relative to the mean wind this is Harper et al. (2010) Table 1.1 with an
    hourly reference period. Their at-sea / off-sea / off-land / in-land 3-s
    values are 1.30 / 1.45 / 1.60 / 1.75.

    >>> gust_factor([0.0005, 0.013, 0.07, 0.18], base_s=None).round(2).tolist()
    [1.3, 1.45, 1.6, 1.75]

    The 1-minute column of the same table is 1.11 / 1.17 / 1.22 / 1.28.

    >>> gust_factor([0.0005, 0.013, 0.07, 0.18], gust_s=60.0, base_s=None).round(2).tolist()
    [1.11, 1.17, 1.22, 1.28]

    Over open terrain a 3-s gust is about 1.27 times the 1-minute sustained
    wind at the same place.

    >>> float(gust_factor(0.03).round(3))
    1.273
    """
    numerator = _amplification(z0, gust_s, height_m)
    if base_s is None:
        return numerator
    return numerator / _amplification(z0, base_s, height_m)


def site_coefficient(
    z0_eff: ArrayLike,
    *,
    z0_ref: float = MARINE_ROUGHNESS_M,
    height_m: float = REFERENCE_HEIGHT_M,
    sustained_s: float = SUSTAINED_DURATION_S,
) -> NDArray[np.float64]:
    """Over-water 1-min sustained wind to over-land 1-min sustained wind.

    The full chain of the module docstring: strip the marine gust factor off
    the over-water sustained wind, move the mean wind onto the new roughness,
    put the over-land gust factor back on::

        C_sustained = mean_wind_ratio(z0_eff, z0_ref)
                      * (1 + g(60) * Iu(z0_eff)) / (1 + g(60) * Iu(z0_ref))

    Parameters
    ----------
    z0_eff : array_like
        Effective upwind roughness length at the site, in metres.
    z0_ref : float, default MARINE_ROUGHNESS_M
        Roughness the incoming wind is referenced to, in metres.
    height_m : float, default REFERENCE_HEIGHT_M (10)
        Height above the surface in metres.
    sustained_s : float, default SUSTAINED_DURATION_S (60)
        Averaging duration of the sustained wind, in seconds.

    Returns
    -------
    numpy.ndarray
        Multiplier on the over-water 1-minute sustained wind, dimensionless.
        Exactly 1 at ``z0_eff == z0_ref``.

    Examples
    --------
    Open terrain loses about 16 % of the over-water sustained wind, inside the
    15-20 % that Hazus 5.1 section 4.4.7 implies for open exposure.

    >>> float(site_coefficient(0.03).round(3))
    0.839
    >>> float(site_coefficient(MARINE_ROUGHNESS_M))
    1.0
    """
    ratio = mean_wind_ratio(z0_eff, z0_ref, height_m)
    local = _amplification(z0_eff, sustained_s, height_m)
    reference = float(_amplification(z0_ref, sustained_s, height_m))
    return ratio * local / reference


def gust_coefficient(
    z0_eff: ArrayLike,
    *,
    z0_ref: float = MARINE_ROUGHNESS_M,
    height_m: float = REFERENCE_HEIGHT_M,
    gust_s: float = GUST_DURATION_S,
    sustained_s: float = SUSTAINED_DURATION_S,
) -> NDArray[np.float64]:
    """Over-water 1-min sustained wind to over-land 3-second peak gust.

    As :func:`site_coefficient`, but the over-land gust factor put back on is
    the one for a ``gust_s`` gust rather than a ``sustained_s`` one.

    Parameters
    ----------
    z0_eff : array_like
        Effective upwind roughness length at the site, in metres.
    z0_ref : float, default MARINE_ROUGHNESS_M
        Roughness the incoming wind is referenced to, in metres.
    height_m : float, default REFERENCE_HEIGHT_M (10)
        Height above the surface in metres.
    gust_s : float, default GUST_DURATION_S (3)
        Gust duration in seconds.
    sustained_s : float, default SUSTAINED_DURATION_S (60)
        Averaging duration of the incoming sustained wind, in seconds.

    Returns
    -------
    numpy.ndarray
        Multiplier on the over-water 1-minute sustained wind, dimensionless.

    Examples
    --------
    Over open terrain the 3-s gust is only slightly above the over-water
    1-minute wind: the roughness slows the mean wind by about as much as the
    gustiness adds back.

    >>> float(gust_coefficient(0.03).round(3))
    1.068

    At marine roughness this is the at-sea 3-s-in-1-min gust factor implied by
    Harper et al. (2010) Table 1.1, ``1.30 / 1.11``.

    >>> float(gust_coefficient(MARINE_ROUGHNESS_M).round(3))
    1.171
    """
    ratio = mean_wind_ratio(z0_eff, z0_ref, height_m)
    local = _amplification(z0_eff, gust_s, height_m)
    reference = float(_amplification(z0_ref, sustained_s, height_m))
    return ratio * local / reference


def _as_axes(grid: Any) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """Pull ``lat``, ``lon`` and ``z0`` off a roughness grid and validate them.

    Duck-typed on purpose: anything with ascending regular ``lat`` and ``lon``
    axes and a matching ``(ny, nx)`` ``z0`` raster works, which keeps this
    module independent of :mod:`natcat.hazards.roughness`.
    """
    try:
        lat = np.asarray(grid.lat, dtype=np.float64)
        lon = np.asarray(grid.lon, dtype=np.float64)
        z0 = np.asarray(grid.z0, dtype=np.float64)
    except AttributeError as exc:  # pragma: no cover - defensive
        raise TypeError("z0_grid must expose lat, lon and z0 attributes") from exc
    if lat.ndim != 1 or lon.ndim != 1:
        raise ValueError("lat and lon must be one-dimensional axes")
    if lat.size < 2 or lon.size < 2:
        raise ValueError("lat and lon must each have at least two points")
    if z0.shape != (lat.size, lon.size):
        raise ValueError(f"z0 must have shape {(lat.size, lon.size)}, got {z0.shape}")
    if np.any(np.diff(lat) <= 0.0) or np.any(np.diff(lon) <= 0.0):
        raise ValueError("lat and lon must be strictly ascending")
    return lat, lon, _clip_roughness(z0)


def _cell_size_km(lat: NDArray[np.float64], lon: NDArray[np.float64]) -> tuple[float, float]:
    """Cell size in kilometres at the mean latitude of the grid.

    Longitude is scaled by ``cos(lat)`` once, at the centre of the raster. Over
    a raster spanning a few degrees that costs a few per cent in the east-west
    extent of a 3 km wedge, which is far below the uncertainty of the fetch
    length itself.
    """
    mid_lat = float(0.5 * (lat[0] + lat[-1]))
    dy = float(lat[1] - lat[0]) * _KM_PER_DEGREE
    dx = float(lon[1] - lon[0]) * _KM_PER_DEGREE * np.cos(np.radians(mid_lat))
    if dy <= 0.0 or dx <= 0.0:
        raise ValueError("grid spacing must be positive; is the latitude near a pole?")
    return dy, dx


def _kernel_half_widths(dy_km: float, dx_km: float, fetch_km: float) -> tuple[int, int]:
    """Half-width in cells of a ``fetch_km`` wedge kernel, north-south and east-west."""
    half_i = int(np.ceil(fetch_km / dy_km))
    half_j = int(np.ceil(fetch_km / dx_km))
    if max(half_i, half_j) > _MAX_KERNEL_HALF_WIDTH:
        raise ValueError(
            f"fetch_km={fetch_km} needs {max(half_i, half_j)} cells on the roughness "
            f"grid, more than the {_MAX_KERNEL_HALF_WIDTH} allowed; coarsen the grid "
            "or shorten the fetch"
        )
    return max(1, half_i), max(1, half_j)


def _fetch_kernel(
    direction_from_deg: float,
    *,
    half_i: int,
    half_j: int,
    dy_km: float,
    dx_km: float,
    fetch_km: float,
    decay_km: float,
    half_width_deg: float,
) -> NDArray[np.float64]:
    """Normalised convolution kernel for one upwind sector.

    The kernel weights the raster cells that lie within ``half_width_deg`` of
    the bearing ``direction_from_deg`` from the site and within ``fetch_km`` of
    it, by ``exp(-r / decay_km)``. The site's own cell always carries weight,
    whatever the direction. The array is returned already reversed on both
    axes, so that a convolution with it evaluates the *upwind* average.
    """
    north = np.arange(-half_i, half_i + 1, dtype=np.float64)[:, None] * dy_km
    east = np.arange(-half_j, half_j + 1, dtype=np.float64)[None, :] * dx_km
    radius = np.hypot(north, east)
    bearing = np.degrees(np.arctan2(east, north))
    offset = np.abs((bearing - direction_from_deg + 180.0) % 360.0 - 180.0)

    inside = (radius <= fetch_km) & (offset <= half_width_deg + 1e-9)
    weights = np.where(inside, np.exp(-radius / decay_km), 0.0)
    weights[half_i, half_j] = 1.0
    weights /= weights.sum()
    return weights[::-1, ::-1]


def _sector_log_roughness(
    log_z0: NDArray[np.float32],
    *,
    n_sectors: int,
    dy_km: float,
    dx_km: float,
    fetch_km: float,
    decay_km: float,
):
    """Yield the ``(ny, nx)`` field of upwind-mean ``ln z0`` for each sector.

    One sector at a time, so peak memory stays at a small multiple of the
    raster however many sectors are asked for. The raster is edge-replicated
    by the kernel half-width first and the convolution is then taken over
    valid positions only: a wedge that runs off the raster sees the nearest
    known terrain continuing, which is both cheaper than renormalising and
    closer to the truth than treating the outside as smooth.

    A weighted mean of values in ``[min, max]`` lies in ``[min, max]``, so the
    result is clipped back into the range of the raster it came from. The
    overlap-add convolution is a pair of float32 FFTs and overshoots the range
    by a few times 1e-7 relative, which is invisible everywhere except at the
    marine end, where it turned a coefficient that should be exactly 1 into
    1.0000001 for about 0.03 % of the cells of a coastal mosaic.
    """
    half_width_deg = 180.0 / n_sectors
    half_i, half_j = _kernel_half_widths(dy_km, dx_km, fetch_km)
    low, high = float(log_z0.min()), float(log_z0.max())
    padded = np.pad(log_z0, ((half_i, half_i), (half_j, half_j)), mode="edge")
    for sector in range(n_sectors):
        kernel = _fetch_kernel(
            360.0 * sector / n_sectors,
            half_i=half_i,
            half_j=half_j,
            dy_km=dy_km,
            dx_km=dx_km,
            fetch_km=fetch_km,
            decay_km=decay_km,
            half_width_deg=half_width_deg,
        ).astype(np.float32)
        yield sector, np.clip(oaconvolve(padded, kernel, mode="valid"), low, high)


def _nearest_indices(
    axis: NDArray[np.float64], values: NDArray[np.float64]
) -> tuple[NDArray[np.intp], NDArray[np.bool_]]:
    """Nearest cell index on a regular ascending axis, plus an in-range mask.

    "In range" means within half a cell of the first and last cell centre, so
    the grid covers the cells it describes and nothing beyond them.
    """
    step = float(axis[1] - axis[0])
    position = (values - axis[0]) / step
    inside = (position >= -0.5) & (position <= axis.size - 0.5)
    index = np.clip(np.rint(position), 0, axis.size - 1).astype(np.intp)
    return index, inside


def _as_coords(coords: ArrayLike) -> NDArray[np.float64]:
    """Validate an ``(N, 2)`` ``[latitude, longitude]`` array."""
    array = np.asarray(coords, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] != 2:
        raise ValueError(f"coords must have shape (N, 2), got {array.shape}")
    return array


def effective_roughness(
    z0_grid: Any,
    coords: ArrayLike,
    *,
    n_sectors: int = DEFAULT_N_SECTORS,
    fetch_km: float = DEFAULT_FETCH_KM,
    decay_km: float = FETCH_DECAY_KM,
) -> NDArray[np.float64]:
    """Effective upwind roughness at each site, for each wind-direction sector.

    For sector ``s`` the wind comes from ``360 * s / n_sectors`` degrees, so the
    terrain that matters lies in a wedge of ``+/- 180 / n_sectors`` degrees in
    that direction. The wedge average is logarithmic - ``z0`` enters the wind
    profile only as ``ln z0`` - and weighted by ``exp(-r / decay_km)`` so that
    the terrain immediately upwind dominates (:data:`FETCH_DECAY_KM`).

    The whole raster is convolved once per sector with a precomputed wedge
    kernel and then sampled at ``coords``, so the cost is set by the raster and
    not by the number of sites: 200,000 sites cost no more than 200.

    Parameters
    ----------
    z0_grid : object
        Roughness raster with ascending regular ``lat`` (ny,) and ``lon`` (nx,)
        axes in degrees and a ``z0`` (ny, nx) array in metres, e.g. a
        :class:`natcat.hazards.roughness.RoughnessGrid`.
    coords : array_like
        Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs, in degrees.
    n_sectors : int, default DEFAULT_N_SECTORS (8)
        Number of wind-direction sectors.
    fetch_km : float, default DEFAULT_FETCH_KM (3)
        Upwind fetch in kilometres.
    decay_km : float, default FETCH_DECAY_KM
        e-folding length of the distance weight, in kilometres.

    Returns
    -------
    numpy.ndarray
        Shape ``(N, n_sectors)`` array of effective roughness lengths in
        metres. Sites outside the raster get :data:`MARINE_ROUGHNESS_M`.

    Raises
    ------
    ValueError
        If the grid axes are not ascending and regular, if ``coords`` is not
        ``(N, 2)``, or if the fetch needs an unreasonably large kernel.
    """
    if n_sectors < 1:
        raise ValueError("n_sectors must be at least 1")
    if fetch_km <= 0.0 or decay_km <= 0.0:
        raise ValueError("fetch_km and decay_km must be positive")

    lat, lon, z0 = _as_axes(z0_grid)
    points = _as_coords(coords)
    dy_km, dx_km = _cell_size_km(lat, lon)

    row, row_ok = _nearest_indices(lat, points[:, 0])
    col, col_ok = _nearest_indices(lon, points[:, 1])
    inside = row_ok & col_ok

    log_z0 = np.log(z0).astype(np.float32)
    out = np.full((points.shape[0], n_sectors), np.log(MARINE_ROUGHNESS_M))
    for sector, field in _sector_log_roughness(
        log_z0,
        n_sectors=n_sectors,
        dy_km=dy_km,
        dx_km=dx_km,
        fetch_km=fetch_km,
        decay_km=decay_km,
    ):
        out[inside, sector] = field[row[inside], col[inside]]
    return np.exp(out)


def _tile_weights(
    aggregate: str, weights: ArrayLike | None, shape: tuple[int, ...]
) -> NDArray[np.float64] | None:
    """Validate the built-up weights of :meth:`SiteCoefficients.from_roughness`."""
    if aggregate != "built_up":
        if weights is not None:
            raise ValueError(f"weights are only used with aggregate='built_up', not {aggregate!r}")
        return None
    if weights is None:
        raise ValueError(
            "aggregate='built_up' needs weights, e.g. the built-up area fraction from "
            "load_roughness(..., fractions=BUILT_UP_CLASSES['esa_worldcover'])"
        )
    array = np.asarray(weights, dtype=np.float64)
    if array.shape != shape:
        raise ValueError(f"weights must have the raster shape {shape}, got {array.shape}")
    if np.any(array < 0.0):
        raise ValueError("weights must be non-negative")
    return array


class _TileReducer:
    """Average a fine-grid field over the footprint of each coarse target cell.

    Every raster cell is assigned to the nearest target cell; the reduction is
    then a weighted ``bincount``, which costs one pass over the raster per
    sector and no intermediate of target-by-raster size. Target cells that no
    raster cell falls into are reported through the ``filled`` mask so the
    caller can fall back to a centre sample.
    """

    def __init__(
        self,
        src_lat: NDArray[np.float64],
        src_lon: NDArray[np.float64],
        target_lat: NDArray[np.float64],
        target_lon: NDArray[np.float64],
        *,
        weights: NDArray[np.float64] | None,
    ) -> None:
        self.shape = (target_lat.size, target_lon.size)
        row, row_ok = _nearest_indices(target_lat, src_lat)
        col, col_ok = _nearest_indices(target_lon, src_lon)
        inside = row_ok[:, None] & col_ok[None, :]
        flat = (row[:, None] * target_lon.size + col[None, :]).astype(np.intp)
        self._index = flat[inside]
        self._inside = inside
        size = target_lat.size * target_lon.size
        plain = np.bincount(self._index, minlength=size)
        self._filled = (plain > 0).reshape(self.shape)
        if weights is None:
            self._weights = None
            self._denominator = np.where(plain > 0, plain, 1.0).astype(np.float64)
            return
        selected = weights[inside]
        weighted = np.bincount(self._index, weights=selected, minlength=size)
        # Cells with built-up land use the weighted mean, the rest the plain one.
        use_weighted = weighted > 0.0
        self._weights = np.where(use_weighted[self._index], selected, 1.0)
        self._denominator = np.where(use_weighted, weighted, np.where(plain > 0, plain, 1.0))

    def reduce(self, field: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
        """Return the cell means of ``field`` and the mask of cells that got any."""
        values = field[self._inside]
        if self._weights is not None:
            values = values * self._weights
        total = np.bincount(self._index, weights=values, minlength=self._denominator.size)
        return (total / self._denominator).reshape(self.shape), self._filled


@dataclass(eq=False, repr=False)
class PointCoefficients:
    """Coefficients at scattered sites, off any grid.

    The same contract as :class:`SiteCoefficients` -- ``n_sectors`` and
    ``at(coords, measure)`` -- so the wind field consumes it unchanged, but the
    values live at the sites themselves rather than on a raster. Validation
    against weather stations uses it: a station's effective roughness is read
    from the 222 m raster at the station's own position, with no resampling
    onto an exposure grid in between, and a sensitivity run is then a matter of
    handing in a different ``z0_eff``.

    Attributes
    ----------
    coords : numpy.ndarray
        Shape ``(N, 2)`` ``[latitude, longitude]`` the coefficients belong to.
    sustained, gust : numpy.ndarray
        Shape ``(N, n_sectors)`` float64 coefficients.
    source : str
        Free-text provenance.

    Examples
    --------
    >>> points = PointCoefficients.from_effective_roughness(
    ...     [[30.0, -85.0]], np.full((1, 8), 0.03))
    >>> float(points.at([[30.0, -85.0]])[0, 0].round(3))
    0.839
    """

    coords: NDArray[np.float64]
    sustained: NDArray[np.float64]
    gust: NDArray[np.float64]
    source: str = ""

    def __post_init__(self) -> None:
        self.coords = _as_coords(self.coords)
        self.sustained = np.asarray(self.sustained, dtype=np.float64)
        self.gust = np.asarray(self.gust, dtype=np.float64)
        if self.sustained.ndim != 2 or self.sustained.shape != self.gust.shape:
            raise ValueError("sustained and gust must both have shape (N, n_sectors)")
        if self.sustained.shape[0] != self.coords.shape[0]:
            raise ValueError(
                f"coords has {self.coords.shape[0]} rows but the tables have "
                f"{self.sustained.shape[0]}"
            )

    def __repr__(self) -> str:
        return (
            f"PointCoefficients(n_sites={self.coords.shape[0]}, "
            f"n_sectors={self.n_sectors}, source={self.source!r})"
        )

    @property
    def n_sectors(self) -> int:
        """Number of wind-direction sectors."""
        return int(self.sustained.shape[1])

    def at(self, coords: ArrayLike, measure: str = "sustained_1min") -> NDArray[np.float64]:
        """Coefficient table for ``coords``, which must be the sites of this object.

        Parameters
        ----------
        coords : array_like
            Shape ``(N, 2)`` ``[latitude, longitude]``; must equal
            :attr:`coords` to within 1e-9 degrees.
        measure : {"sustained_1min", "gust_3s"}, default "sustained_1min"
            Which table to read.

        Returns
        -------
        numpy.ndarray
            Shape ``(N, n_sectors)`` float64 coefficients.

        Raises
        ------
        ValueError
            If ``measure`` is unknown or ``coords`` is not the stored one.
        """
        if measure not in MEASURES:
            raise ValueError(f"measure must be one of {MEASURES}, got {measure!r}")
        points = _as_coords(coords)
        if points.shape != self.coords.shape or not np.allclose(points, self.coords, atol=1e-9):
            raise ValueError(
                "PointCoefficients only knows the sites it was built for; pass the same coords"
            )
        return self.sustained if measure == "sustained_1min" else self.gust

    @classmethod
    def from_effective_roughness(
        cls,
        coords: ArrayLike,
        z0_eff: ArrayLike,
        *,
        z0_ref: float = MARINE_ROUGHNESS_M,
        height_m: float = REFERENCE_HEIGHT_M,
        source: str = "",
    ) -> PointCoefficients:
        """Build from an ``(N, n_sectors)`` array of effective upwind roughness.

        Parameters
        ----------
        coords : array_like
            Shape ``(N, 2)`` ``[latitude, longitude]``.
        z0_eff : array_like
            Shape ``(N, n_sectors)`` effective upwind roughness in metres, e.g.
            from :func:`effective_roughness`.
        z0_ref : float, default MARINE_ROUGHNESS_M
            Roughness the incoming over-water wind is referenced to.
        height_m : float, default REFERENCE_HEIGHT_M (10)
            Height above the surface in metres.
        source : str, default ""
            Free-text provenance.

        Returns
        -------
        PointCoefficients
        """
        roughness = np.asarray(z0_eff, dtype=np.float64)
        if roughness.ndim != 2:
            raise ValueError(f"z0_eff must have shape (N, n_sectors), got {roughness.shape}")
        return cls(
            coords=coords,
            sustained=site_coefficient(roughness, z0_ref=z0_ref, height_m=height_m),
            gust=gust_coefficient(roughness, z0_ref=z0_ref, height_m=height_m),
            source=source,
        )


@dataclass(eq=False, repr=False)
class SiteCoefficients:
    """Per-location, per-sector multipliers from marine wind to land wind.

    The object the hazard consumes. ``sustained[s, i, j]`` multiplies the
    over-water 1-minute sustained wind at grid cell ``(i, j)`` to give the
    over-land 1-minute sustained wind when the wind blows from sector ``s``;
    ``gust[s, i, j]`` gives the 3-second peak gust instead.

    Attributes
    ----------
    lat : numpy.ndarray
        Ascending regular latitude axis, shape ``(ny,)``, degrees.
    lon : numpy.ndarray
        Ascending regular longitude axis, shape ``(nx,)``, degrees.
    sustained : numpy.ndarray
        Shape ``(n_sectors, ny, nx)`` float32 sustained-wind coefficients.
    gust : numpy.ndarray
        Shape ``(n_sectors, ny, nx)`` float32 gust coefficients.
    n_sectors : int
        Number of wind-direction sectors, ``sustained.shape[0]``.
    source : str
        Free-text provenance, carried through :meth:`save` and :meth:`load`.

    Examples
    --------
    >>> coefficients = SiteCoefficients.uniform(0.03)
    >>> coefficients.at([[27.0, -82.0]]).round(3).tolist()
    [[0.839, 0.839, 0.839, 0.839, 0.839, 0.839, 0.839, 0.839]]
    """

    lat: NDArray[np.float64]
    lon: NDArray[np.float64]
    sustained: NDArray[np.float32]
    gust: NDArray[np.float32]
    source: str = ""

    def __post_init__(self) -> None:
        self.lat = np.asarray(self.lat, dtype=np.float64)
        self.lon = np.asarray(self.lon, dtype=np.float64)
        self.sustained = np.asarray(self.sustained, dtype=np.float32)
        self.gust = np.asarray(self.gust, dtype=np.float32)
        if self.lat.ndim != 1 or self.lon.ndim != 1:
            raise ValueError("lat and lon must be one-dimensional axes")
        if self.lat.size < 2 or self.lon.size < 2:
            raise ValueError("lat and lon must each have at least two points")
        if np.any(np.diff(self.lat) <= 0.0) or np.any(np.diff(self.lon) <= 0.0):
            raise ValueError("lat and lon must be strictly ascending")
        expected = (self.sustained.shape[0], self.lat.size, self.lon.size)
        if self.sustained.shape != expected or self.gust.shape != expected:
            raise ValueError(
                f"sustained and gust must both have shape {expected}, got "
                f"{self.sustained.shape} and {self.gust.shape}"
            )
        self._index_cache: OrderedDict[
            bytes, tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.bool_]]
        ] = OrderedDict()
        self._identity: tuple[weakref.ref, bytes] | None = None

    def __getstate__(self) -> dict[str, Any]:
        """Pickle the tables, never the lookup caches.

        The index cache holds one set of index arrays per ``coords`` array it
        has seen, which is derived state as large as the exposure it was built
        for; pickling it would silently multiply the size of a cached object
        (``natcat.calibration.save_cases`` and any multiprocessing hand-off go
        through :mod:`pickle`).
        """
        state = dict(self.__dict__)
        state.pop("_index_cache", None)
        state.pop("_identity", None)
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        """Restore the tables and start with empty lookup caches."""
        self.__dict__.update(state)
        self._index_cache = OrderedDict()
        self._identity = None

    def __repr__(self) -> str:
        return (
            f"SiteCoefficients(n_sectors={self.n_sectors}, "
            f"grid={self.lat.size}x{self.lon.size}, "
            f"lat=[{self.lat[0]:.3f}, {self.lat[-1]:.3f}], "
            f"lon=[{self.lon[0]:.3f}, {self.lon[-1]:.3f}], source={self.source!r})"
        )

    @property
    def n_sectors(self) -> int:
        """Number of wind-direction sectors."""
        return int(self.sustained.shape[0])

    @property
    def marine_gust_factor(self) -> float:
        """Gust coefficient applied where the model has nothing to say.

        Sites off the grid are treated as marine exposure: the sustained wind
        is the one the vortex already gives, and the gust is that wind times
        the at-sea 3-s-in-1-min gust factor of Harper et al. (2010) Table 1.1.
        """
        return float(gust_coefficient(MARINE_ROUGHNESS_M))

    def _lookup(
        self, coords: ArrayLike
    ) -> tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.bool_]]:
        """Nearest-cell indices for ``coords``, cached on the array's contents.

        Footprint and history calls hand the same location array back many
        times, and hashing a few megabytes is far cheaper than repeating the
        search; the cache is keyed on the contents so an equal-but-distinct
        array hits too.

        The first check is on object *identity*, held by a weak reference so a
        recycled ``id`` cannot collide: an event set that evaluates thousands
        of footprints on one portfolio then pays the content hash once instead
        of once per event. That path assumes a caller does not mutate a
        coordinate array in place between two calls with the same object; an
        array with new contents is a new key everywhere else.
        """
        points = _as_coords(coords)
        identity = self._identity
        if identity is not None and identity[0]() is points:
            cached = self._index_cache.get(identity[1])
            if cached is not None:
                self._index_cache.move_to_end(identity[1])
                return cached
        digest = hashlib.blake2b(
            np.ascontiguousarray(points).view(np.uint8), digest_size=16
        ).digest()
        key = digest + repr(points.shape).encode()
        try:
            self._identity = (weakref.ref(points), key)
        except TypeError:  # pragma: no cover - ndarray subclasses without weakrefs
            self._identity = None
        cached = self._index_cache.get(key)
        if cached is not None:
            self._index_cache.move_to_end(key)
            return cached

        row, row_ok = _nearest_indices(self.lat, points[:, 0])
        col, col_ok = _nearest_indices(self.lon, points[:, 1])
        inside = row_ok & col_ok
        self._warn_if_outside(points, inside)
        entry = (row, col, inside)
        self._index_cache[key] = entry
        if len(self._index_cache) > _INDEX_CACHE_SIZE:
            self._index_cache.popitem(last=False)
        return entry

    def _warn_if_outside(self, points: NDArray[np.float64], inside: NDArray[np.bool_]) -> None:
        """Warn when a material share of ``points`` lies off the grid.

        Off-grid locations fall back to marine exposure without any error,
        which is right for a genuinely offshore point and badly wrong for a
        portfolio the coefficient grid simply does not cover - the commonest
        cause being longitudes on the 0-360 convention against a grid written
        on -180 to 180. Called once per distinct ``coords`` array, from the
        cache miss in :meth:`_lookup`.
        """
        outside = int((~inside).sum())
        if not outside or outside <= OUTSIDE_GRID_WARN_FRACTION * inside.size:
            return
        hint = ""
        missed = points[~inside]
        if np.all(missed[:, 1] > float(self.lon[-1])) and np.any(missed[:, 1] > 180.0):
            hint = (
                " The longitudes look like the 0-360 convention; this grid runs "
                f"from {self.lon[0]:.2f} to {self.lon[-1]:.2f}, so subtract 360."
            )
        warnings.warn(
            f"{outside} of {inside.size} locations ({outside / inside.size:.0%}) lie outside "
            f"the site-coefficient grid (lat {self.lat[0]:.2f} to {self.lat[-1]:.2f}, "
            f"lon {self.lon[0]:.2f} to {self.lon[-1]:.2f}) and are treated as marine "
            f"exposure, i.e. with no land-surface reduction at all.{hint}",
            UserWarning,
            stacklevel=4,
        )

    def at(self, coords: ArrayLike, measure: str = "sustained_1min") -> NDArray[np.float64]:
        """Coefficient table for a set of locations.

        Parameters
        ----------
        coords : array_like
            Shape ``(N, 2)`` array of ``[latitude, longitude]`` pairs, degrees.
        measure : {"sustained_1min", "gust_3s"}, default "sustained_1min"
            Which table to read.

        Returns
        -------
        numpy.ndarray
            Shape ``(N, n_sectors)`` float64 coefficients. Locations outside
            the grid get marine exposure: 1 for ``sustained_1min`` and
            :attr:`marine_gust_factor` for ``gust_3s``.

        Warns
        -----
        UserWarning
            If more than :data:`OUTSIDE_GRID_WARN_FRACTION` of the locations
            lie outside the grid, once per distinct ``coords`` array.

        Raises
        ------
        ValueError
            If ``measure`` is not one of :data:`MEASURES` or ``coords`` is not
            ``(N, 2)``.
        """
        if measure not in MEASURES:
            raise ValueError(f"measure must be one of {MEASURES}, got {measure!r}")
        table = self.sustained if measure == "sustained_1min" else self.gust
        fallback = 1.0 if measure == "sustained_1min" else self.marine_gust_factor

        row, col, inside = self._lookup(coords)
        out = np.full((row.size, self.n_sectors), fallback, dtype=np.float64)
        if np.any(inside):
            out[inside] = table[:, row[inside], col[inside]].T
        return out

    def save(self, path: str | Path) -> Path:
        """Write the tables to a compressed ``.npz`` file.

        Parameters
        ----------
        path : str or pathlib.Path
            Destination. ``.npz`` is appended if missing.

        Returns
        -------
        pathlib.Path
            The path written.
        """
        destination = Path(path)
        if destination.suffix != ".npz":
            destination = destination.with_suffix(".npz")
        destination.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            destination,
            lat=self.lat,
            lon=self.lon,
            sustained=self.sustained,
            gust=self.gust,
            source=np.array(self.source),
        )
        logger.info("Wrote site coefficients to %s", destination)
        return destination

    @classmethod
    def load(cls, path: str | Path) -> SiteCoefficients:
        """Read tables written by :meth:`save`.

        Parameters
        ----------
        path : str or pathlib.Path
            File to read.

        Returns
        -------
        SiteCoefficients
        """
        with np.load(Path(path), allow_pickle=False) as data:
            return cls(
                lat=data["lat"],
                lon=data["lon"],
                sustained=data["sustained"],
                gust=data["gust"],
                source=str(data["source"]) if "source" in data else "",
            )

    @classmethod
    def from_roughness(
        cls,
        z0_grid: Any,
        *,
        lat: ArrayLike | None = None,
        lon: ArrayLike | None = None,
        n_sectors: int = DEFAULT_N_SECTORS,
        fetch_km: float = DEFAULT_FETCH_KM,
        decay_km: float = FETCH_DECAY_KM,
        z0_ref: float = MARINE_ROUGHNESS_M,
        height_m: float = REFERENCE_HEIGHT_M,
        water_as_marine: bool = True,
        aggregate: str = "centre",
        weights: ArrayLike | None = None,
        source: str = "",
    ) -> SiteCoefficients:
        """Build coefficients on a target grid from a roughness raster.

        The effective upwind roughness is computed on the *source* raster, at
        its own resolution, and then sampled onto the target axes. That is the
        right order: the wedge average is a physical smoothing over a few
        kilometres and must see the fine-scale land cover, whereas the target
        grid only has to be fine enough to resolve how the answer varies.

        Parameters
        ----------
        z0_grid : object
            Roughness raster with ``lat``, ``lon`` and ``z0`` (see
            :func:`effective_roughness`).
        lat, lon : array_like, optional
            Target grid axes in degrees, ascending and regular. Default: the
            raster's own axes.
        n_sectors : int, default DEFAULT_N_SECTORS (8)
            Number of wind-direction sectors.
        fetch_km : float, default DEFAULT_FETCH_KM (3)
            Upwind fetch in kilometres.
        decay_km : float, default FETCH_DECAY_KM
            e-folding length of the distance weight, in kilometres.
        z0_ref : float, default MARINE_ROUGHNESS_M
            Roughness the incoming over-water wind is referenced to.
        height_m : float, default REFERENCE_HEIGHT_M (10)
            Height above the surface in metres.
        water_as_marine : bool, default True
            Force cells whose own roughness is at or below ``z0_ref`` to marine
            coefficients, so that open water keeps the wind the vortex gives it
            even when there is land in the upwind wedge.
        aggregate : {"centre", "mean", "built_up"}, default "centre"
            How a target cell coarser than the raster is reduced; see
            :data:`TILE_AGGREGATIONS`. ``"built_up"`` needs ``weights``.
            Averaging is over the *coefficients*, not over ``z0``: the
            coefficient is what multiplies the wind at each building, so the
            mean coefficient is the mean wind the cell's assets see.
        weights : array_like, optional
            Non-negative weights on the raster grid, shape ``(ny, nx)``, for
            ``aggregate="built_up"`` -- normally the built-up area fraction
            (:data:`natcat.hazards.roughness.BUILT_UP_CLASSES`). Target cells
            whose weights sum to zero fall back to the unweighted mean.
        source : str, default ""
            Free-text provenance stored with the tables.

        Returns
        -------
        SiteCoefficients

        Raises
        ------
        ValueError
            If ``aggregate`` is unknown, if ``weights`` is missing or the wrong
            shape for ``aggregate="built_up"``, or if the sector/fetch
            arguments are out of range.
        """
        if n_sectors < 1:
            raise ValueError("n_sectors must be at least 1")
        if fetch_km <= 0.0 or decay_km <= 0.0:
            raise ValueError("fetch_km and decay_km must be positive")
        if aggregate not in TILE_AGGREGATIONS:
            raise ValueError(f"aggregate must be one of {TILE_AGGREGATIONS}, got {aggregate!r}")

        src_lat, src_lon, src_z0 = _as_axes(z0_grid)
        target_lat = src_lat if lat is None else np.asarray(lat, dtype=np.float64)
        target_lon = src_lon if lon is None else np.asarray(lon, dtype=np.float64)
        dy_km, dx_km = _cell_size_km(src_lat, src_lon)

        row, row_ok = _nearest_indices(src_lat, target_lat)
        col, col_ok = _nearest_indices(src_lon, target_lon)
        covered = row_ok[:, None] & col_ok[None, :]
        picker = np.ix_(row, col)

        shape = (n_sectors, target_lat.size, target_lon.size)
        sustained = np.empty(shape, dtype=np.float32)
        gust = np.empty(shape, dtype=np.float32)
        marine_gust = float(gust_coefficient(z0_ref, z0_ref=z0_ref, height_m=height_m))
        reducer = (
            None
            if aggregate == "centre"
            else _TileReducer(
                src_lat,
                src_lon,
                target_lat,
                target_lon,
                weights=_tile_weights(aggregate, weights, src_z0.shape),
            )
        )

        log_z0 = np.log(src_z0).astype(np.float32)
        for sector, field in _sector_log_roughness(
            log_z0,
            n_sectors=n_sectors,
            dy_km=dy_km,
            dx_km=dx_km,
            fetch_km=fetch_km,
            decay_km=decay_km,
        ):
            if reducer is None:
                z0_eff = np.exp(field[picker].astype(np.float64))
                sector_sustained = site_coefficient(z0_eff, z0_ref=z0_ref, height_m=height_m)
                sector_gust = gust_coefficient(z0_eff, z0_ref=z0_ref, height_m=height_m)
                marine = ~covered
                if water_as_marine:
                    marine = marine | (src_z0[picker] <= z0_ref)
            else:
                z0_eff = np.exp(field.astype(np.float64))
                fine_sustained = site_coefficient(z0_eff, z0_ref=z0_ref, height_m=height_m)
                fine_gust = gust_coefficient(z0_eff, z0_ref=z0_ref, height_m=height_m)
                if water_as_marine:
                    water = src_z0 <= z0_ref
                    fine_sustained = np.where(water, 1.0, fine_sustained)
                    fine_gust = np.where(water, marine_gust, fine_gust)
                sector_sustained, filled = reducer.reduce(fine_sustained)
                sector_gust, _ = reducer.reduce(fine_gust)
                # A target cell no raster cell falls into keeps the centre sample.
                centre_z0 = np.exp(field[picker].astype(np.float64))
                sector_sustained = np.where(
                    filled,
                    sector_sustained,
                    site_coefficient(centre_z0, z0_ref=z0_ref, height_m=height_m),
                )
                sector_gust = np.where(
                    filled,
                    sector_gust,
                    gust_coefficient(centre_z0, z0_ref=z0_ref, height_m=height_m),
                )
                marine = ~covered
                if water_as_marine:
                    marine = marine | (~filled & (src_z0[picker] <= z0_ref))

            sustained[sector] = sector_sustained
            gust[sector] = sector_gust
            sustained[sector][marine] = 1.0
            gust[sector][marine] = marine_gust

        return cls(
            lat=target_lat,
            lon=target_lon,
            sustained=sustained,
            gust=gust,
            source=source,
        )

    @classmethod
    def mosaic(
        cls,
        parts: Sequence[SiteCoefficients],
        *,
        source: str = "",
    ) -> SiteCoefficients:
        """Assemble tiles that share one grid into the rectangle they cover.

        The pipeline builds the coefficients region by region so that the
        222 m roughness raster never has to be held whole; this glues the
        pieces back together. Every part must lie on the same underlying
        regular grid (same cell size and the same phase), which is what
        ``load_roughness(..., tile_deg=...)`` guarantees. Cells inside the
        covering rectangle that no part supplies are left at marine exposure.

        Parameters
        ----------
        parts : sequence of SiteCoefficients
            Tiles with a common cell size, phase and number of sectors.
        source : str, default ""
            Free-text provenance for the mosaic.

        Returns
        -------
        SiteCoefficients

        Raises
        ------
        ValueError
            If ``parts`` is empty, the sector counts differ, or the parts do
            not lie on a common grid.
        """
        items = list(parts)
        if not items:
            raise ValueError("mosaic needs at least one part")
        first = items[0]
        step_lat = float(first.lat[1] - first.lat[0])
        step_lon = float(first.lon[1] - first.lon[0])
        n_sectors = first.n_sectors
        for part in items:
            if part.n_sectors != n_sectors:
                raise ValueError("all parts must have the same number of sectors")
            if not (
                np.isclose(part.lat[1] - part.lat[0], step_lat, rtol=1e-9)
                and np.isclose(part.lon[1] - part.lon[0], step_lon, rtol=1e-9)
            ):
                raise ValueError("all parts must share one cell size")

        def axis(values: list[float], step: float, name: str) -> tuple[NDArray[np.float64], float]:
            origin = min(values)
            offsets = [(value - origin) / step for value in values]
            if max(abs(offset - round(offset)) for offset in offsets) > 1e-4:
                raise ValueError(f"parts are not on a common {name} grid")
            return origin, step

        lat_origin, _ = axis([float(part.lat[0]) for part in items], step_lat, "latitude")
        lon_origin, _ = axis([float(part.lon[0]) for part in items], step_lon, "longitude")
        n_lat = max(
            int(round((float(part.lat[0]) - lat_origin) / step_lat)) + part.lat.size
            for part in items
        )
        n_lon = max(
            int(round((float(part.lon[0]) - lon_origin) / step_lon)) + part.lon.size
            for part in items
        )
        lat = lat_origin + np.arange(n_lat) * step_lat
        lon = lon_origin + np.arange(n_lon) * step_lon

        marine_gust = float(gust_coefficient(MARINE_ROUGHNESS_M))
        sustained = np.ones((n_sectors, n_lat, n_lon), dtype=np.float32)
        gust = np.full((n_sectors, n_lat, n_lon), marine_gust, dtype=np.float32)
        for part in items:
            i0 = int(round((float(part.lat[0]) - lat_origin) / step_lat))
            j0 = int(round((float(part.lon[0]) - lon_origin) / step_lon))
            window = (slice(i0, i0 + part.lat.size), slice(j0, j0 + part.lon.size))
            sustained[(slice(None), *window)] = part.sustained
            gust[(slice(None), *window)] = part.gust
        return cls(lat=lat, lon=lon, sustained=sustained, gust=gust, source=source)

    @classmethod
    def uniform(
        cls,
        z0: float,
        *,
        lat: ArrayLike = (-90.0, 90.0),
        lon: ArrayLike = (-180.0, 180.0),
        n_sectors: int = DEFAULT_N_SECTORS,
        z0_ref: float = MARINE_ROUGHNESS_M,
        height_m: float = REFERENCE_HEIGHT_M,
        source: str = "",
    ) -> SiteCoefficients:
        """Constant-roughness coefficients, for tests and sensitivity runs.

        Every cell and every sector gets the same pair of coefficients, so the
        land surface reduces to a flat factor. That is degenerate with the
        damage curve for loss purposes - which is exactly why the real model
        varies with direction - but it is the right control when asking what
        the spatial pattern is worth.

        Parameters
        ----------
        z0 : float
            Roughness length in metres.
        lat, lon : array_like, default global
            Grid axes in degrees. The default two-point global axes put every
            location inside the grid.
        n_sectors : int, default DEFAULT_N_SECTORS (8)
            Number of wind-direction sectors.
        z0_ref : float, default MARINE_ROUGHNESS_M
            Roughness the incoming over-water wind is referenced to.
        height_m : float, default REFERENCE_HEIGHT_M (10)
            Height above the surface in metres.
        source : str, default ""
            Free-text provenance stored with the tables.

        Returns
        -------
        SiteCoefficients
        """
        if n_sectors < 1:
            raise ValueError("n_sectors must be at least 1")
        axes_lat = np.asarray(lat, dtype=np.float64)
        axes_lon = np.asarray(lon, dtype=np.float64)
        shape = (n_sectors, axes_lat.size, axes_lon.size)
        sustained = np.full(
            shape,
            float(site_coefficient(z0, z0_ref=z0_ref, height_m=height_m)),
            dtype=np.float32,
        )
        gust = np.full(
            shape,
            float(gust_coefficient(z0, z0_ref=z0_ref, height_m=height_m)),
            dtype=np.float32,
        )
        return cls(
            lat=axes_lat,
            lon=axes_lon,
            sustained=sustained,
            gust=gust,
            source=source or f"uniform z0={z0} m",
        )
