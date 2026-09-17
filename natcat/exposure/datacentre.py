"""Synthetic data-centre portfolios.

Real data-centre exposure is commercially sensitive and effectively unavailable
in public form, so natcat ships a documented synthetic generator: locations are
drawn uniformly inside a bounding box and rejected over water, and every
monetary value is derived from one driver, the site's IT capacity in megawatts.

.. warning::
   **The value splits below are placeholders.** They are order-of-magnitude
   figures chosen so that the model produces sensible-looking numbers, not
   researched market values. Replacing them with sourced capex/insured-value
   evidence is a separate work package; until then, treat absolute losses from
   these portfolios as illustrative and only compare them with each other.

Value model, per MW of IT capacity:

===================  =============================  ==============================
Column               Placeholder rate               Meaning
===================  =============================  ==============================
``BuildingTIV``      4.0 M USD/MW                   Shell, fit-out and the
                                                    mechanical/electrical plant
``ContentsTIV``      6.0 M USD/MW                   IT equipment (servers,
                                                    storage, network)
``BITIV``            1.5 M USD/MW per year          Annualised business
                                                    interruption value
===================  =============================  ==============================

Examples
--------
>>> portfolio = synthetic_datacentre_portfolio(5, seed=0)
>>> len(portfolio)
5
>>> bool(portfolio.is_datacentre.all())
True
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from ..stochastic.genesis import is_land
from .portfolio import Portfolio

__all__ = [
    "BI_TIV_PER_MW_YEAR",
    "BUILDING_TIV_PER_MW",
    "CONTENTS_TIV_PER_MW",
    "DEFAULT_DC_BOUNDS",
    "TIER_BACKUP_DEFAULTS",
    "datacentre_attribute_columns",
    "datacentre_value_columns",
    "synthetic_datacentre_portfolio",
]

logger = logging.getLogger(__name__)

#: Default bounding box ``(lat_min, lat_max, lon_min, lon_max)``: the Florida
#: peninsula, the same region the calibration storms hit.
DEFAULT_DC_BOUNDS: tuple[float, float, float, float] = (24.5, 31.0, -87.6, -80.0)

#: OED occupancy code 2306, "IFM: Data Center".
DATACENTRE_OCCUPANCY_CODE: int = 2306
#: OED construction codes used by the generator: steel frame and reinforced concrete.
_CONSTRUCTION_CODES: tuple[int, int] = (5200, 5150)
#: Probability of steel vs reinforced concrete.
_CONSTRUCTION_PROBS: tuple[float, float] = (0.6, 0.4)

#: PLACEHOLDER building (shell + M&E) value per MW of IT capacity, USD.
BUILDING_TIV_PER_MW: float = 4.0e6
#: PLACEHOLDER IT contents value per MW of IT capacity, USD.
CONTENTS_TIV_PER_MW: float = 6.0e6
#: PLACEHOLDER annualised business-interruption value per MW, USD per year.
BI_TIV_PER_MW_YEAR: float = 1.5e6

#: Median site capacity, MW, and log-normal shape parameter.
_CAPACITY_MEDIAN_MW: float = 10.0
_CAPACITY_SIGMA: float = 0.8
#: Capacity is clipped to this range, MW.
_CAPACITY_RANGE: tuple[float, float] = (1.0, 200.0)

#: Year-built sampling range, inclusive.
_YEAR_BUILT_RANGE: tuple[int, int] = (2005, 2024)

#: On-site power type and its probability.
_POWER_TYPES: tuple[str, ...] = ("diesel", "gas_turbine", "none")
_POWER_PROBS: tuple[float, ...] = (0.85, 0.10, 0.05)

#: Fraction of locations whose backup columns are left blank, as they would be
#: in a real submission. The data-centre model fills those from tier defaults.
_BLANK_FRACTION: float = 0.5

#: PLACEHOLDER tier-typical ``(NatCatOnsiteCapacityFrac, NatCatFuelHours)``.
TIER_BACKUP_DEFAULTS: dict[int, tuple[float, float]] = {
    1: (0.0, 0.0),
    2: (0.8, 12.0),
    3: (1.0, 48.0),
    4: (1.0, 96.0),
}


def datacentre_value_columns(capacity_mw: np.ndarray) -> dict[str, np.ndarray]:
    """Derive the coverage TIVs from IT capacity.

    Parameters
    ----------
    capacity_mw : numpy.ndarray
        IT capacity per site, in MW.

    Returns
    -------
    dict of str to numpy.ndarray
        ``BuildingTIV``, ``ContentsTIV`` and ``BITIV`` in USD, using the
        placeholder rates documented in this module.

    Examples
    --------
    >>> datacentre_value_columns(np.array([10.0]))["ContentsTIV"].tolist()
    [60000000.0]
    """
    capacity = np.asarray(capacity_mw, dtype=np.float64)
    return {
        "BuildingTIV": capacity * BUILDING_TIV_PER_MW,
        "ContentsTIV": capacity * CONTENTS_TIV_PER_MW,
        "BITIV": capacity * BI_TIV_PER_MW_YEAR,
    }


def _sample_capacity(rng: np.random.Generator, n: int) -> np.ndarray:
    """Draw log-normal IT capacities in MW, clipped to a plausible range."""
    capacity = rng.lognormal(mean=np.log(_CAPACITY_MEDIAN_MW), sigma=_CAPACITY_SIGMA, size=n)
    return np.clip(capacity, *_CAPACITY_RANGE)


def _sample_land_points(
    rng: np.random.Generator,
    n: int,
    bounds: tuple[float, float, float, float],
    *,
    max_rounds: int = 200,
) -> tuple[np.ndarray, np.ndarray]:
    """Rejection-sample ``n`` points inside ``bounds`` that fall on land."""
    if n <= 0:
        return np.empty(0, dtype=np.float64), np.empty(0, dtype=np.float64)

    lat_min, lat_max, lon_min, lon_max = bounds
    latitudes: list[np.ndarray] = []
    longitudes: list[np.ndarray] = []
    found = 0
    for _ in range(max_rounds):
        if found >= n:
            break
        draw = max(4 * (n - found), 32)
        lat = rng.uniform(lat_min, lat_max, draw)
        lon = rng.uniform(lon_min, lon_max, draw)
        keep = is_land(lat, lon)
        take = min(int(keep.sum()), n - found)
        if take:
            latitudes.append(lat[keep][:take])
            longitudes.append(lon[keep][:take])
            found += take
    if found < n:
        raise ValueError(
            f"Could only place {found} of {n} data centres on land inside {bounds}; "
            f"widen the bounding box."
        )
    return np.concatenate(latitudes)[:n], np.concatenate(longitudes)[:n]


def _sample_backup(
    rng: np.random.Generator, tiers: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sample on-site power type and the (partly blank) backup columns."""
    n = tiers.size
    power_type = rng.choice(np.asarray(_POWER_TYPES), size=n, p=np.asarray(_POWER_PROBS))

    capacity_frac = np.array([TIER_BACKUP_DEFAULTS[int(t)][0] for t in tiers], dtype=np.float64)
    fuel_hours = np.array([TIER_BACKUP_DEFAULTS[int(t)][1] for t in tiers], dtype=np.float64)

    # A site with no on-site generation has no autonomy, whatever its tier.
    no_power = power_type == "none"
    capacity_frac[no_power] = 0.0
    fuel_hours[no_power] = 0.0

    # Leave half the submissions blank, as real ones are.
    blank = rng.random(n) < _BLANK_FRACTION
    capacity_frac[blank] = np.nan
    fuel_hours[blank] = np.nan
    return power_type, capacity_frac, fuel_hours


def datacentre_attribute_columns(
    n: int,
    *,
    rng: np.random.Generator,
    tier_probs: tuple[float, float, float, float] = (0.05, 0.25, 0.55, 0.15),
) -> dict[str, np.ndarray | float | str]:
    """Sample every non-geographic column of a synthetic data centre.

    Shared by :func:`synthetic_datacentre_portfolio` and
    :func:`natcat.exposure.osm.osm_datacentre_portfolio` so that both use the
    same documented placeholder value model.

    Parameters
    ----------
    n : int
        Number of sites.
    rng : numpy.random.Generator
        Source of randomness; consumed in a fixed order, so a seeded generator
        gives a reproducible portfolio.
    tier_probs : tuple of float, default ``(0.05, 0.25, 0.55, 0.15)``
        Probabilities of Uptime-Institute tiers I to IV.

    Returns
    -------
    dict
        Column name to value, ready to hand to :class:`pandas.DataFrame`.

    Raises
    ------
    ValueError
        If ``tier_probs`` does not have four entries summing to one.

    Examples
    --------
    >>> columns = datacentre_attribute_columns(3, rng=np.random.default_rng(0))
    >>> columns["OccupancyCode"]
    2306
    """
    if len(tier_probs) != 4 or not np.isclose(sum(tier_probs), 1.0):
        raise ValueError(f"tier_probs must be four probabilities summing to 1, got {tier_probs}")

    capacity = _sample_capacity(rng, n).round(2)
    tiers = rng.choice(np.array([1, 2, 3, 4]), size=n, p=np.asarray(tier_probs))
    power_type, capacity_frac, fuel_hours = _sample_backup(rng, tiers)

    return {
        "OccupancyCode": DATACENTRE_OCCUPANCY_CODE,
        "ConstructionCode": rng.choice(
            np.asarray(_CONSTRUCTION_CODES), size=n, p=np.asarray(_CONSTRUCTION_PROBS)
        ),
        "YearBuilt": rng.integers(_YEAR_BUILT_RANGE[0], _YEAR_BUILT_RANGE[1] + 1, size=n),
        "LocPerilsCovered": "WTC",
        "LocCurrency": "USD",
        "NatCatCapacityMW": capacity,
        **{key: value.round(2) for key, value in datacentre_value_columns(capacity).items()},
        "BIPOI": 365.0,
        "BIWaitingPeriod": rng.choice(np.array([0.0, 2.0]), size=n),
        "NatCatTier": tiers.astype(np.float64),
        "NatCatOnsitePowerType": power_type,
        "NatCatOnsiteCapacityFrac": capacity_frac,
        "NatCatFuelHours": fuel_hours,
    }


def synthetic_datacentre_portfolio(
    n: int = 25,
    *,
    bounds: tuple[float, float, float, float] = DEFAULT_DC_BOUNDS,
    seed: int | None = 42,
    tier_probs: tuple[float, float, float, float] = (0.05, 0.25, 0.55, 0.15),
) -> Portfolio:
    """Generate a synthetic data-centre portfolio.

    Every location is OED occupancy 2306 ("IFM: Data Center"), sits on land
    inside ``bounds``, and gets its TIVs from a log-normally distributed IT
    capacity via the placeholder rates documented at module level. Half of the
    ``NatCatOnsiteCapacityFrac`` / ``NatCatFuelHours`` values are deliberately
    left blank so that the tier-default path gets exercised.

    Parameters
    ----------
    n : int, default 25
        Number of data centres.
    bounds : tuple of float, default :data:`DEFAULT_DC_BOUNDS`
        ``(lat_min, lat_max, lon_min, lon_max)`` in degrees.
    seed : int, optional
        Seed for :func:`numpy.random.default_rng`. ``None`` gives a
        non-deterministic portfolio.
    tier_probs : tuple of float, default ``(0.05, 0.25, 0.55, 0.15)``
        Probabilities of Uptime-Institute tiers I to IV.

    Returns
    -------
    Portfolio
        Portfolio with ``BuildingTIV``, ``ContentsTIV``, ``BITIV``,
        ``YearBuilt``, ``NatCatCapacityMW`` and the natcat extension columns.

    Raises
    ------
    ValueError
        If ``n`` is negative, ``bounds`` is malformed, ``tier_probs`` does not
        have four entries summing to one, or too few land points can be found.
    ImportError
        If ``global_land_mask`` is not installed.

    Examples
    --------
    >>> portfolio = synthetic_datacentre_portfolio(10, seed=3)
    >>> sorted(set(portfolio.model_class))
    ['DC']
    >>> bool((portfolio.tiv(3) > 0).all())
    True
    """
    if n < 0:
        raise ValueError(f"n must be non-negative, got {n}")
    if len(bounds) != 4:
        raise ValueError("bounds must be (lat_min, lat_max, lon_min, lon_max)")
    lat_min, lat_max, lon_min, lon_max = bounds
    if lat_min > lat_max or lon_min > lon_max:
        raise ValueError(f"Malformed bounds: {bounds}")
    if len(tier_probs) != 4 or not np.isclose(sum(tier_probs), 1.0):
        raise ValueError(f"tier_probs must be four probabilities summing to 1, got {tier_probs}")

    rng = np.random.default_rng(seed)
    latitude, longitude = _sample_land_points(rng, n, bounds)

    frame = pd.DataFrame(
        {
            "PortNumber": "1",
            "AccNumber": "1",
            "LocNumber": [f"DC{i:04d}" for i in range(1, n + 1)],
            "Latitude": latitude,
            "Longitude": longitude,
            **datacentre_attribute_columns(n, rng=rng, tier_probs=tier_probs),
        },
        index=pd.RangeIndex(n),
    )
    logger.info("Generated %d synthetic data centres with placeholder value splits.", n)
    return Portfolio(frame)
