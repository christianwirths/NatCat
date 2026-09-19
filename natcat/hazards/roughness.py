"""Aerodynamic surface roughness (:math:`z_0`) from satellite land cover.

The land-surface wind model needs a map of the aerodynamic roughness length
:math:`z_0` at a few hundred metres resolution. This module builds one from a
categorical land-cover raster: every land-cover class is given a published
roughness length, and the classes inside a target cell are aggregated to one
effective :math:`z_0` through the **logarithmic mean**

.. math::  z_{0,\\mathrm{cell}} = \\exp\\Big(\\sum_i f_i \\, \\ln z_{0,i}\\Big)

where :math:`f_i` is the area fraction of class :math:`i`. Class *codes* are
never averaged, and :math:`z_0` itself is never averaged arithmetically: the
log-law wind ratio is linear in :math:`\\ln z_0`, so the logarithmic (geometric)
mean is the average that preserves the mean-wind ratio of the cell. This is the
simplest member of the family of "effective roughness" rules that go back to
Wieringa (1986, *Q. J. R. Meteorol. Soc.* **112**, 867-889, blending-height
averaging); Hazus instead uses a plain area-weighted arithmetic average of
:math:`z_0` (Hazus 5.1 Hurricane Model Technical Manual, section 4.4.4), which
is biased high for mixed cells.

Data source
-----------
The default dataset is **ESA WorldCover 10 m v200 (2021)**: global, 11 classes,
CC-BY 4.0, distributed as cloud-optimised GeoTIFFs on a public AWS bucket with
no login, in 3x3 degree tiles on an EPSG:4326 grid of 1/12000 degree pixels.
Overviews are built with MODE resampling, so a decimated read still returns
valid class codes. Any published figure or dataset derived from it must carry
:data:`ESA_WORLDCOVER_ATTRIBUTION`.

Optional dependencies (``rasterio``, ``requests``) are imported inside the
functions that need them, so ``import natcat.hazards.roughness`` works without
them and the pure-python parts of the module stay testable offline.

Caveat for validation
---------------------
WorldCover 2020/2021 postdates Hurricane Michael (October 2018), which felled
of order 1.4 million hectares of Florida Panhandle forest. Inside the damage
swath the map therefore shows *less* tree cover than the storm actually met.

Examples
--------
>>> roughness_from_land_cover([10, 30, 50])      # tree cover, grass, built-up
array([0.9  , 0.04 , 0.394])
>>> grid = load_roughness((24.3, 33.2, -89.0, -79.0))       # doctest: +SKIP
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ..config import get_data_dir

__all__ = [
    "BUILT_UP_CLASSES",
    "DEFAULT_DATASET",
    "DEFAULT_MARINE_ROUGHNESS_M",
    "DEFAULT_RESOLUTION_DEG",
    "DEFAULT_TILE_DEG",
    "DEFAULT_WORLDCOVER_VERSION",
    "ESA_WORLDCOVER_ATTRIBUTION",
    "ESA_WORLDCOVER_CITATION",
    "FOREST_CLASSES",
    "LAND_COVER_CLASS_NAMES",
    "LAND_COVER_ROUGHNESS",
    "MARINE_CLASSES",
    "RoughnessGrid",
    "WORLDCOVER_BASE_URL",
    "WORLDCOVER_OVERVIEWS",
    "WORLDCOVER_VERSIONS",
    "aggregate_roughness",
    "available_datasets",
    "class_fractions",
    "load_roughness",
    "roughness_from_land_cover",
    "substitute_class_roughness",
    "worldcover_tile_name",
    "worldcover_tile_url",
]

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

#: Over-water roughness length used for open water and for cells outside the
#: land-cover coverage, metres.
#:
#: This is a *local default* so that this module never imports
#: :mod:`natcat.hazards.land_surface` at import time. It is the "Open Water"
#: value of Hazus 5.1 Hurricane Model Technical Manual Table 4-13 (FEMA, 2022),
#: and sits inside the 0.0002-0.005 m "Sea" band of Harper, Kepert and Ginger
#: (2010) Table 2.1. The physics module defines its own ``MARINE_ROUGHNESS_M``
#: for the marine boundary layer under tropical-cyclone winds; pass it as
#: ``marine_z0=`` to keep the two consistent.
DEFAULT_MARINE_ROUGHNESS_M: float = 0.003

#: Default land-cover dataset key of :data:`LAND_COVER_ROUGHNESS`.
DEFAULT_DATASET: str = "esa_worldcover"

#: Default target cell size in degrees (0.002 deg ~ 222 m north-south).
DEFAULT_RESOLUTION_DEG: float = 0.002

#: Default edge length in degrees of the separately cached tiles of
#: :func:`load_roughness` (``tile_deg=``). Three degrees is the ESA WorldCover
#: tile size, so one cache tile holds exactly one source tile.
DEFAULT_TILE_DEG: float = 3.0

#: Default ESA WorldCover product version.
DEFAULT_WORLDCOVER_VERSION: str = "v200"

#: Attribution required by the CC-BY 4.0 licence of ESA WorldCover.
ESA_WORLDCOVER_ATTRIBUTION: str = (
    "ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) "
    "processed by the ESA WorldCover consortium, CC-BY 4.0"
)

#: Citation required by the ESA WorldCover terms of use (v200).
ESA_WORLDCOVER_CITATION: str = (
    "Zanaga, D., Van De Kerchove, R., Daems, D., De Keersmaecker, W., Brockmann, C., "
    "Kirches, G., Wevers, J., Cartus, O., Santoro, M., Fritz, S., Lesiv, M., Herold, M., "
    "Tsendbazar, N.E., Xu, P., Ramoino, F., Arino, O., 2022. ESA WorldCover 10 m 2021 v200. "
    "https://doi.org/10.5281/zenodo.7254221"
)

# --------------------------------------------------------------------------
# Class names
# --------------------------------------------------------------------------

#: ESA WorldCover legend (identical in v100 and v200), from the ``legend`` tag
#: of the product GeoTIFFs and the WorldCover Product User Manual.
_WORLDCOVER_NAMES: dict[int, str] = {
    0: "No data",
    10: "Tree cover",
    20: "Shrubland",
    30: "Grassland",
    40: "Cropland",
    50: "Built-up",
    60: "Bare / sparse vegetation",
    70: "Snow and ice",
    80: "Permanent water bodies",
    90: "Herbaceous wetland",
    95: "Mangroves",
    100: "Moss and lichen",
}

#: NLCD 2011/2016/2019 legend as used by Hazus (Hazus 5.1 Table 4-11).
_NLCD_NAMES: dict[int, str] = {
    0: "No data",
    11: "Open Water",
    12: "Perennial Ice/Snow",
    21: "Developed, Open Space",
    22: "Developed, Low Intensity",
    23: "Developed, Medium Intensity",
    24: "Developed, High Intensity",
    31: "Barren Land",
    32: "Unconsolidated Shore",
    41: "Deciduous Forest",
    42: "Evergreen Forest",
    43: "Mixed Forest",
    52: "Shrub/Scrub",
    71: "Grassland/Herbaceous",
    81: "Pasture/Hay",
    82: "Cultivated Crops",
    90: "Woody Wetlands",
    95: "Emergent Herbaceous Wetlands",
}

LAND_COVER_CLASS_NAMES: dict[str, dict[int, str]] = {
    "esa_worldcover": dict(_WORLDCOVER_NAMES),
    "esa_worldcover_davenport": dict(_WORLDCOVER_NAMES),
    "nlcd_hazus": dict(_NLCD_NAMES),
}

# --------------------------------------------------------------------------
# Roughness tables
# --------------------------------------------------------------------------

#: Built-up roughness for ESA WorldCover, derived from Hazus.
#:
#: WorldCover has a single "Built-up" class where Hazus distinguishes three
#: developed-intensity classes (NLCD 22/23/24 = 0.33 / 0.53 / 0.35 m in the
#: Florida Panhandle column of Table 4-13). Not knowing the intensity mix, the
#: class is given the logarithmic mean of those three published values, i.e.
#: the same combination rule this module uses everywhere else. NLCD 21
#: "Developed, Open Space" (0.09 m) is excluded because it is lawn and park,
#: which WorldCover maps as grassland or tree cover rather than built-up.
_HAZUS_DEVELOPED_Z0: tuple[float, float, float] = (0.330, 0.530, 0.350)
_WORLDCOVER_BUILT_UP_Z0: float = round(float(np.exp(np.mean(np.log(_HAZUS_DEVELOPED_Z0)))), 3)

#: Roughness length z0 (metres) per land-cover class code, per dataset.
#:
#: ``"esa_worldcover"`` (the default, **primary** table)
#:     ESA WorldCover classes mapped through their NLCD analogue to the
#:     empirical roughness lengths of **Hazus 5.1 Hurricane Model Technical
#:     Manual, Table 4-13** (FEMA, July 2022), Florida Panhandle ("Pan FL")
#:     column -- the column covering Hurricane Michael's landfall. Hazus
#:     derived those numbers by estimating z0 from aerial photography for
#:     sampled areas of each NLCD class and area-weighting the result
#:     (manual section 4.4.2). They are chosen as primary because they are the
#:     only published table that assigns z0 to *land-cover classes* (rather
#:     than to verbal terrain descriptions) and because they were calibrated
#:     for exactly this application -- United States Gulf/Atlantic hurricane
#:     wind fields. Table 4-13 also shows the values vary by state
#:     (e.g. "Developed, High Intensity" 0.33 m in NC to 1.55 m in Manhattan);
#:     only the Gulf column is used here.
#:
#: ``"esa_worldcover_davenport"`` (**alternative**, for sensitivity tests)
#:     The same classes mapped to the Davenport-Wieringa roughness
#:     classification as tabulated for tropical-cyclone conditions by
#:     **Harper, B.A., Kepert, J.D. and Ginger, J.D. (2010), "Guidelines for
#:     converting between various wind averaging periods in tropical cyclone
#:     conditions", WMO/TD-No. 1555, Table 2.1** (adapted from Wieringa et al.
#:     2001). Each Davenport class is represented by the lower bound of its
#:     range, which is the conventional class value: Sea 0.0002, Smooth 0.005,
#:     Open 0.03, Roughly Open 0.10, Rough 0.25, Very Rough 0.50, Closed 1.0,
#:     Skimming 2.0 m. The two tables disagree most on forest (0.90 vs 0.50 m)
#:     and wetland (0.09 vs 0.03 m); run both to bound that uncertainty.
#:
#: ``"nlcd_hazus"``
#:     Hazus 5.1 Table 4-13, Florida Panhandle column, verbatim, for NLCD class
#:     codes. No reader is implemented for NLCD; the table is kept so the
#:     crosswalk behind ``"esa_worldcover"`` is auditable and so an NLCD raster
#:     supplied by the caller can be converted with
#:     :func:`roughness_from_land_cover`.
#:
#: Nothing in these tables is fitted to losses or to wind observations.
LAND_COVER_ROUGHNESS: dict[str, dict[int, float]] = {
    # ESA WorldCover -> NLCD analogue -> Hazus 5.1 Table 4-13 (Pan FL column).
    "esa_worldcover": {
        0: DEFAULT_MARINE_ROUGHNESS_M,  # No data: outside coverage, treated as water
        10: 0.900,  # Tree cover        <- NLCD 41/42/43 Deciduous/Evergreen/Mixed Forest
        20: 0.120,  # Shrubland         <- NLCD 52 Shrub/Scrub
        30: 0.040,  # Grassland         <- NLCD 71 Grassland/Herbaceous
        40: 0.050,  # Cropland          <- NLCD 82 Cultivated Crops
        50: _WORLDCOVER_BUILT_UP_Z0,  # Built-up <- log mean of NLCD 22/23/24
        60: 0.090,  # Bare / sparse     <- NLCD 31 Barren Land
        70: 0.012,  # Snow and ice      <- NLCD 12 Perennial Ice/Snow
        80: DEFAULT_MARINE_ROUGHNESS_M,  # Permanent water <- NLCD 11 Open Water (0.003)
        90: 0.090,  # Herbaceous wetland<- NLCD 95 Emergent Herbaceous Wetlands
        95: 0.900,  # Mangroves         <- NLCD 90 Woody Wetlands
        100: 0.030,  # Moss and lichen  -- no NLCD analogue; Harper Table 2.1
        #                                  "Smooth"/"Open" boundary. Absent from
        #                                  tropical-cyclone basins.
    },
    # ESA WorldCover -> Davenport-Wieringa class -> Harper et al. (2010) Table 2.1.
    "esa_worldcover_davenport": {
        0: DEFAULT_MARINE_ROUGHNESS_M,  # No data, treated as water
        10: 0.500,  # Tree cover          -> Very Rough ("mangrove forests, palm plantations")
        20: 0.100,  # Shrubland           -> Roughly Open ("occasional bushes")
        30: 0.030,  # Grassland           -> Open ("level country with low grass")
        40: 0.100,  # Cropland            -> Roughly Open ("low crops, few trees")
        50: 0.500,  # Built-up            -> Very Rough ("metropolitan areas")
        60: 0.005,  # Bare / sparse       -> Smooth ("negligible vegetation")
        70: 0.005,  # Snow and ice        -> Smooth
        80: DEFAULT_MARINE_ROUGHNESS_M,  # Permanent water -> Sea band (0.0002-0.005)
        90: 0.030,  # Herbaceous wetland  -> Open (low marsh grass)
        95: 0.500,  # Mangroves           -> Very Rough ("mangrove forests")
        100: 0.005,  # Moss and lichen    -> Smooth
    },
    # Hazus 5.1 Hurricane Model Technical Manual Table 4-13, "Pan FL" column.
    "nlcd_hazus": {
        0: DEFAULT_MARINE_ROUGHNESS_M,
        11: 0.003,  # Open Water
        12: 0.012,  # Perennial Ice/Snow
        21: 0.090,  # Developed, Open Space
        22: 0.330,  # Developed, Low Intensity
        23: 0.530,  # Developed, Medium Intensity
        24: 0.350,  # Developed, High Intensity
        31: 0.090,  # Barren Land
        32: 0.090,  # Unconsolidated Shore
        41: 0.900,  # Deciduous Forest
        42: 0.900,  # Evergreen Forest
        43: 0.900,  # Mixed Forest
        52: 0.120,  # Shrub/Scrub
        71: 0.040,  # Grassland/Herbaceous
        81: 0.050,  # Pasture/Hay
        82: 0.050,  # Cultivated Crops
        90: 0.900,  # Woody Wetlands
        95: 0.090,  # Emergent Herbaceous Wetlands
    },
}

#: Class codes that are open water or no data, and therefore take ``marine_z0``.
MARINE_CLASSES: dict[str, tuple[int, ...]] = {
    "esa_worldcover": (0, 80),
    "esa_worldcover_davenport": (0, 80),
    "nlcd_hazus": (0, 11),
}

#: Class codes that carry buildings. Buildings stand in built-up cells, not in
#: the forest next to them, so a wind footprint aggregated onto a coarse
#: exposure tile should be weighted by the area fraction of these classes.
BUILT_UP_CLASSES: dict[str, tuple[int, ...]] = {
    "esa_worldcover": (50,),
    "esa_worldcover_davenport": (50,),
    "nlcd_hazus": (21, 22, 23, 24),
}

#: Class codes whose roughness length is the disputed one (0.50 m in the
#: Davenport-Wieringa table, 0.90 m in Hazus Table 4-13). Kept as a named group
#: so the forest sensitivity can be run without re-reading the raster.
FOREST_CLASSES: dict[str, tuple[int, ...]] = {
    "esa_worldcover": (10, 95),
    "esa_worldcover_davenport": (10, 95),
    "nlcd_hazus": (41, 42, 43, 90),
}


def available_datasets() -> tuple[str, ...]:
    """Return the dataset keys understood by this module.

    Returns
    -------
    tuple of str
        Keys of :data:`LAND_COVER_ROUGHNESS`, sorted.

    Examples
    --------
    >>> "esa_worldcover" in available_datasets()
    True
    """
    return tuple(sorted(LAND_COVER_ROUGHNESS))


def _resolved_table(dataset: str, marine_z0: float | None) -> dict[int, float]:
    """Return the roughness table for ``dataset`` with water set to ``marine_z0``."""
    try:
        table = dict(LAND_COVER_ROUGHNESS[dataset])
    except KeyError:
        raise ValueError(
            f"Unknown land-cover dataset {dataset!r}. Known datasets: {available_datasets()}."
        ) from None
    if marine_z0 is not None:
        marine = float(marine_z0)
        if not marine > 0.0:
            raise ValueError(f"marine_z0 must be positive, got {marine_z0!r}.")
        for code in MARINE_CLASSES[dataset]:
            table[code] = marine
    return table


# --------------------------------------------------------------------------
# Pure lookup and aggregation
# --------------------------------------------------------------------------


def roughness_from_land_cover(
    classes: Any,
    dataset: str = DEFAULT_DATASET,
    *,
    marine_z0: float | None = None,
) -> np.ndarray:
    """Map land-cover class codes to roughness lengths.

    Parameters
    ----------
    classes : array_like of int
        Land-cover class codes of ``dataset``. Any shape.
    dataset : str, default ``'esa_worldcover'``
        Key of :data:`LAND_COVER_ROUGHNESS`.
    marine_z0 : float, optional
        Roughness length for open water and no-data classes, metres. Defaults
        to the table value, which is :data:`DEFAULT_MARINE_ROUGHNESS_M`. Pass
        ``natcat.hazards.land_surface.MARINE_ROUGHNESS_M`` to use the marine
        boundary-layer value of the physics module.

    Returns
    -------
    numpy.ndarray
        ``z0`` in metres, float64, same shape as ``classes``.

    Raises
    ------
    ValueError
        If ``dataset`` is unknown or a class code is not in the table.

    Examples
    --------
    >>> roughness_from_land_cover([10, 80, 30])
    array([0.9  , 0.003, 0.04 ])
    >>> roughness_from_land_cover([10], "esa_worldcover_davenport")
    array([0.5])
    """
    table = _resolved_table(dataset, marine_z0)
    codes = np.asarray(classes)
    if codes.dtype.kind not in "iu":
        codes = codes.astype(np.int64)
    unknown = sorted(set(np.unique(codes).tolist()) - set(table))
    if unknown:
        raise ValueError(
            f"Land-cover codes {unknown} are not in the {dataset!r} roughness table. "
            f"Known codes: {sorted(table)}."
        )
    lookup = np.zeros(int(max(table)) + 1, dtype=np.float64)
    for code, value in table.items():
        lookup[code] = value
    return lookup[codes]


def class_fractions(classes: Any, block: int) -> tuple[np.ndarray, np.ndarray]:
    """Area fraction of every land-cover class in each ``block`` x ``block`` cell.

    This is the first half of the aggregation rule: categorical codes are
    counted, never averaged.

    Parameters
    ----------
    classes : array_like of int
        2-D array of class codes. Both dimensions must be multiples of
        ``block``.
    block : int
        Number of source pixels per target cell along each axis.

    Returns
    -------
    codes : numpy.ndarray
        Sorted unique class codes present, shape ``(n_classes,)``.
    fractions : numpy.ndarray
        Shape ``(n_classes, ny, nx)``, float64, summing to 1 along axis 0.

    Raises
    ------
    ValueError
        If ``classes`` is not 2-D, ``block`` is not positive, or the shape is
        not a multiple of ``block``.

    Examples
    --------
    >>> arr = np.array([[10, 10], [10, 80]])
    >>> codes, fractions = class_fractions(arr, 2)
    >>> codes
    array([10, 80])
    >>> fractions[:, 0, 0]
    array([0.75, 0.25])
    """
    array = np.asarray(classes)
    if array.ndim != 2:
        raise ValueError(f"classes must be 2-D, got shape {array.shape}.")
    block = int(block)
    if block < 1:
        raise ValueError(f"block must be >= 1, got {block}.")
    height, width = array.shape
    if height % block or width % block:
        raise ValueError(f"shape {array.shape} is not a multiple of block {block}.")

    ny, nx = height // block, width // block
    codes, inverse = np.unique(array, return_inverse=True)
    n_codes = codes.size
    blocks = (
        inverse.reshape(height, width)
        .reshape(ny, block, nx, block)
        .transpose(0, 2, 1, 3)
        .reshape(ny * nx, block * block)
    )
    offsets = np.arange(ny * nx, dtype=np.int64)[:, None] * n_codes
    counts = np.bincount((blocks + offsets).ravel(), minlength=ny * nx * n_codes)
    fractions = counts.reshape(ny, nx, n_codes).transpose(2, 0, 1) / float(block * block)
    return codes, fractions


def aggregate_roughness(
    classes: Any,
    block: int,
    dataset: str = DEFAULT_DATASET,
    *,
    marine_z0: float | None = None,
) -> np.ndarray:
    """Aggregate a categorical land-cover array to an effective ``z0`` grid.

    Class fractions first (:func:`class_fractions`), then the logarithmic mean
    of the class roughness lengths, ``exp(sum_i f_i ln z0_i)``.

    Parameters
    ----------
    classes : array_like of int
        2-D array of class codes, both dimensions multiples of ``block``.
    block : int
        Source pixels per target cell along each axis.
    dataset : str, default ``'esa_worldcover'``
        Key of :data:`LAND_COVER_ROUGHNESS`.
    marine_z0 : float, optional
        Roughness for open water and no data, metres.

    Returns
    -------
    numpy.ndarray
        Effective ``z0`` in metres, float64, shape ``(ny, nx)``.

    Examples
    --------
    >>> arr = np.full((2, 2), 10)
    >>> float(aggregate_roughness(arr, 2)[0, 0])
    0.9
    """
    codes, fractions = class_fractions(classes, block)
    z0 = roughness_from_land_cover(codes, dataset, marine_z0=marine_z0)
    return np.exp(np.tensordot(np.log(z0), fractions, axes=(0, 0)))


def substitute_class_roughness(
    grid: RoughnessGrid,
    changes: Mapping[int, float],
    *,
    dataset: str | None = None,
    marine_z0: float | None = None,
    source_suffix: str = "",
) -> RoughnessGrid:
    """Rebuild a roughness grid with different roughness lengths for some classes.

    The aggregation rule is a logarithmic mean, so the cell value is linear in
    the class roughness lengths through ``ln z0``::

        ln z0_new = ln z0_old + sum_c f_c * (ln z0_c,new - ln z0_c,old)

    With the affected classes' area fractions stored on the grid (see
    ``fractions=`` of :func:`load_roughness`), the substitution is therefore
    *exact* and needs no second pass over the land-cover raster. That is what
    makes the "forest is 0.50 m, not 0.90 m" and "open water is 0.003 m, not
    0.0005 m" sensitivities free.

    Parameters
    ----------
    grid : RoughnessGrid
        Grid carrying at least the fractions of the classes in ``changes`` and
        a ``metadata`` dict naming its ``dataset`` and ``marine_z0``.
    changes : mapping of {int: float}
        New roughness length in metres per class code.
    dataset : str, optional
        Dataset key of the original table; default ``grid.metadata['dataset']``.
    marine_z0 : float, optional
        Marine roughness of the original table; default
        ``grid.metadata['marine_z0']``.
    source_suffix : str, default ""
        Appended to the new grid's ``source`` string.

    Returns
    -------
    RoughnessGrid
        A new grid, carrying the same class fractions.

    Raises
    ------
    KeyError
        If a changed class has no stored fraction, or the dataset and marine
        roughness are neither given nor recorded in the metadata.

    Examples
    --------
    >>> grid = RoughnessGrid(
    ...     lat=np.array([0.0, 1.0]), lon=np.array([0.0, 1.0]),
    ...     z0=np.full((2, 2), 0.9, dtype=np.float32), source="s",
    ...     metadata={"dataset": "esa_worldcover", "marine_z0": 0.0005},
    ...     fractions={10: np.ones((2, 2), dtype=np.float32)})
    >>> float(substitute_class_roughness(grid, {10: 0.5}).z0[0, 0])
    0.5
    """
    metadata = dict(grid.metadata or {})
    dataset = dataset if dataset is not None else metadata.get("dataset")
    if dataset is None:
        raise KeyError("dataset is neither given nor recorded in grid.metadata.")
    if marine_z0 is None:
        marine_z0 = metadata.get("marine_z0")
    old_table = _resolved_table(str(dataset), marine_z0)

    log_z0 = np.log(grid.z0.astype(np.float64))
    for code, new_z0 in changes.items():
        code = int(code)
        if code not in grid.fractions:
            raise KeyError(
                f"Class {code} has no stored area fraction; rebuild the grid with "
                f"load_roughness(..., fractions={tuple(sorted(int(c) for c in changes))})."
            )
        if code not in old_table:
            raise KeyError(f"Class {code} is not in the {dataset!r} roughness table.")
        if not float(new_z0) > 0.0:
            raise ValueError(f"roughness for class {code} must be positive, got {new_z0!r}.")
        delta = np.log(float(new_z0)) - np.log(float(old_table[code]))
        log_z0 += grid.fractions[code].astype(np.float64) * delta

    new_metadata = dict(metadata)
    new_metadata["class_roughness_overrides"] = {str(k): float(v) for k, v in changes.items()}
    return RoughnessGrid(
        lat=grid.lat,
        lon=grid.lon,
        z0=np.exp(log_z0).astype(np.float32),
        source=grid.source + (f"; {source_suffix}" if source_suffix else ""),
        metadata=new_metadata,
        fractions=grid.fractions,
    )


def _log_z0_lookup(dataset: str, marine_z0: float | None) -> np.ndarray:
    """Return a 256-entry ``ln z0`` lookup table for ``uint8`` class rasters."""
    table = _resolved_table(dataset, marine_z0)
    if max(table) > 255:
        raise ValueError(f"dataset {dataset!r} has class codes above 255.")
    lookup = np.full(256, np.nan, dtype=np.float32)
    for code, value in table.items():
        lookup[code] = np.log(value)
    return lookup


def _block_log_mean(codes: np.ndarray, block: int, log_lookup: np.ndarray) -> np.ndarray:
    """Effective ``z0`` of ``block`` x ``block`` cells, memory-lean variant.

    Mathematically identical to :func:`aggregate_roughness` -- the block mean of
    ``ln z0`` *is* ``sum_i f_i ln z0_i`` -- but it never materialises the class
    fractions, which matters for the 10^8-pixel arrays the tile reader handles.
    The equivalence is covered by the test suite.
    """
    height, width = codes.shape
    ny, nx = height // block, width // block
    out = np.empty((ny, nx), dtype=np.float64)
    stripe = max(1, min(ny, 20_000_000 // max(1, width * block)))
    for start in range(0, ny, stripe):
        stop = min(ny, start + stripe)
        chunk = log_lookup[codes[start * block : stop * block]]
        out[start:stop] = chunk.reshape(stop - start, block, nx, block).mean(
            axis=(1, 3), dtype=np.float64
        )
    return np.exp(out)


def _block_class_fraction(codes: np.ndarray, block: int, code: int) -> np.ndarray:
    """Area fraction of one class in each ``block`` x ``block`` cell.

    The memory-lean counterpart of :func:`class_fractions` for a single class,
    stripe by stripe like :func:`_block_log_mean`.
    """
    height, width = codes.shape
    ny, nx = height // block, width // block
    out = np.empty((ny, nx), dtype=np.float32)
    stripe = max(1, min(ny, 20_000_000 // max(1, width * block)))
    for start in range(0, ny, stripe):
        stop = min(ny, start + stripe)
        hit = codes[start * block : stop * block] == int(code)
        out[start:stop] = hit.reshape(stop - start, block, nx, block).mean(
            axis=(1, 3), dtype=np.float32
        )
    return out


# --------------------------------------------------------------------------
# Grid container
# --------------------------------------------------------------------------


def _nearest_index(axis: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Index of the nearest element of a strictly ascending ``axis``."""
    if axis.size == 1:
        return np.zeros(values.shape, dtype=np.intp)
    upper = np.clip(np.searchsorted(axis, values), 1, axis.size - 1)
    take_lower = np.abs(values - axis[upper - 1]) <= np.abs(values - axis[upper])
    return np.where(take_lower, upper - 1, upper)


@dataclass(frozen=True)
class RoughnessGrid:
    """A regular latitude/longitude raster of aerodynamic roughness length.

    Attributes
    ----------
    lat : numpy.ndarray
        Cell-centre latitudes, shape ``(ny,)``, strictly ascending, degrees.
    lon : numpy.ndarray
        Cell-centre longitudes, shape ``(nx,)``, strictly ascending, degrees.
    z0 : numpy.ndarray
        Roughness length in metres, shape ``(ny, nx)``, float32,
        ``z0[j, i]`` at ``(lat[j], lon[i])``.
    source : str
        Human-readable provenance, including the licence attribution.
    metadata : dict
        Free-form provenance: dataset key, product version, resolution, the
        marine roughness used, the bounds requested.
    fractions : dict of {int: numpy.ndarray}
        Optional area fraction of individual land-cover classes on the same
        grid, float32 in ``[0, 1]``, shape ``(ny, nx)`` each. Requested through
        ``fractions=`` of :func:`load_roughness`. They make two things possible
        without touching the raster again: weighting a coarse aggregate by the
        built-up fraction, and :func:`substitute_class_roughness`.

    Examples
    --------
    >>> grid = RoughnessGrid(
    ...     lat=np.array([0.0, 1.0]),
    ...     lon=np.array([0.0, 1.0]),
    ...     z0=np.full((2, 2), 0.1, dtype=np.float32),
    ...     source="synthetic",
    ... )
    >>> grid.shape
    (2, 2)
    """

    lat: np.ndarray
    lon: np.ndarray
    z0: np.ndarray
    source: str
    metadata: dict[str, Any] | None = None
    fractions: dict[int, np.ndarray] = field(default_factory=dict)

    def __post_init__(self) -> None:
        lat = np.asarray(self.lat, dtype=np.float64)
        lon = np.asarray(self.lon, dtype=np.float64)
        z0 = np.asarray(self.z0, dtype=np.float32)
        if lat.ndim != 1 or lon.ndim != 1:
            raise ValueError("lat and lon must be 1-D arrays.")
        if z0.shape != (lat.size, lon.size):
            raise ValueError(
                f"z0 has shape {z0.shape}, expected {(lat.size, lon.size)} from lat/lon."
            )
        if lat.size > 1 and not np.all(np.diff(lat) > 0):
            raise ValueError("lat must be strictly ascending.")
        if lon.size > 1 and not np.all(np.diff(lon) > 0):
            raise ValueError("lon must be strictly ascending.")
        if not np.all(z0 > 0.0):
            raise ValueError("z0 must be strictly positive everywhere.")
        fractions = {
            int(code): np.asarray(values, dtype=np.float32)
            for code, values in dict(self.fractions or {}).items()
        }
        for code, values in fractions.items():
            if values.shape != z0.shape:
                raise ValueError(
                    f"fraction of class {code} has shape {values.shape}, expected {z0.shape}."
                )
        object.__setattr__(self, "lat", lat)
        object.__setattr__(self, "lon", lon)
        object.__setattr__(self, "z0", z0)
        object.__setattr__(self, "fractions", fractions)

    def fraction_of(self, codes: Sequence[int]) -> np.ndarray:
        """Summed area fraction of a group of land-cover classes.

        Parameters
        ----------
        codes : sequence of int
            Class codes, e.g. ``BUILT_UP_CLASSES['esa_worldcover']``.

        Returns
        -------
        numpy.ndarray
            Shape ``(ny, nx)`` float32 fractions in ``[0, 1]``.

        Raises
        ------
        KeyError
            If any requested class was not stored in :attr:`fractions`.
        """
        missing = [int(code) for code in codes if int(code) not in self.fractions]
        if missing:
            raise KeyError(
                f"Class fractions {missing} were not stored; rebuild the grid with "
                f"load_roughness(..., fractions={tuple(sorted(set(int(c) for c in codes)))})."
            )
        total = np.zeros(self.z0.shape, dtype=np.float32)
        for code in codes:
            total += self.fractions[int(code)]
        return total

    @property
    def shape(self) -> tuple[int, int]:
        """Grid shape ``(ny, nx)``."""
        return (int(self.lat.size), int(self.lon.size))

    @property
    def resolution_deg(self) -> float:
        """Cell size in degrees, from the first latitude step."""
        if self.lat.size < 2:
            return float("nan")
        return float(self.lat[1] - self.lat[0])

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """Cell-centre bounds ``(lat_min, lat_max, lon_min, lon_max)`` in degrees."""
        return (
            float(self.lat[0]),
            float(self.lat[-1]),
            float(self.lon[0]),
            float(self.lon[-1]),
        )

    def at(self, coords: Any, *, fill: float | None = None) -> np.ndarray:
        """Nearest-cell roughness at scattered points.

        Parameters
        ----------
        coords : array_like
            ``(N, 2)`` array of ``[latitude, longitude]`` in degrees.
        fill : float, optional
            Value for points more than half a cell outside the grid. With
            the default ``None`` such points take the nearest edge cell.

        Returns
        -------
        numpy.ndarray
            ``z0`` in metres, float64, shape ``(N,)``.

        Examples
        --------
        >>> grid = RoughnessGrid(
        ...     lat=np.array([0.0, 1.0]), lon=np.array([0.0, 1.0]),
        ...     z0=np.array([[0.1, 0.2], [0.3, 0.4]], dtype=np.float32), source="s")
        >>> float(grid.at([[0.9, 0.1]])[0])
        0.30000001192092896
        """
        points = np.atleast_2d(np.asarray(coords, dtype=np.float64))
        if points.ndim != 2 or points.shape[1] != 2:
            raise ValueError(f"coords must be (N, 2) [latitude, longitude], got {points.shape}.")
        rows = _nearest_index(self.lat, points[:, 0])
        cols = _nearest_index(self.lon, points[:, 1])
        values = self.z0[rows, cols].astype(np.float64)
        if fill is not None:
            half = 0.5 * abs(self.resolution_deg)
            outside = (
                (points[:, 0] < self.lat[0] - half)
                | (points[:, 0] > self.lat[-1] + half)
                | (points[:, 1] < self.lon[0] - half)
                | (points[:, 1] > self.lon[-1] + half)
            )
            values = np.where(outside, float(fill), values)
        return values

    def save(self, path: str | Path) -> Path:
        """Write the grid to a compressed ``.npz`` file.

        Parameters
        ----------
        path : str or pathlib.Path
            Destination. Parent directories are created.

        Returns
        -------
        pathlib.Path
            The path written.
        """
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            destination,
            lat=self.lat,
            lon=self.lon,
            z0=self.z0,
            source=np.array(self.source),
            metadata=np.array(json.dumps(self.metadata or {})),
            **{f"fraction_{code}": values for code, values in self.fractions.items()},
        )
        return destination

    @classmethod
    def load(cls, path: str | Path) -> RoughnessGrid:
        """Read a grid written by :meth:`save`.

        Parameters
        ----------
        path : str or pathlib.Path
            File written by :meth:`save`.

        Returns
        -------
        RoughnessGrid
        """
        with np.load(Path(path), allow_pickle=False) as data:
            return cls(
                lat=data["lat"],
                lon=data["lon"],
                z0=data["z0"],
                source=str(data["source"].item()),
                metadata=json.loads(str(data["metadata"].item())),
                fractions={
                    int(name.removeprefix("fraction_")): data[name]
                    for name in data.files
                    if name.startswith("fraction_")
                },
            )


# --------------------------------------------------------------------------
# ESA WorldCover reader
# --------------------------------------------------------------------------

#: Public HTTPS endpoint of the ESA WorldCover AWS bucket (no login required).
WORLDCOVER_BASE_URL: str = "https://esa-worldcover.s3.eu-central-1.amazonaws.com"

#: ``version -> (year, version tag)`` for the WorldCover products.
WORLDCOVER_VERSIONS: dict[str, str] = {"v100": "2020", "v200": "2021"}

#: Tile size of the WorldCover grid, degrees.
WORLDCOVER_TILE_DEG: int = 3

#: Native pixels per degree (10 m at the equator).
WORLDCOVER_PIXELS_PER_DEGREE: int = 12000

#: Decimation factors for which the WorldCover COGs carry a MODE overview.
WORLDCOVER_OVERVIEWS: tuple[int, ...] = (1, 2, 4, 8, 16, 32, 64)

_TILE_PIXELS: int = WORLDCOVER_TILE_DEG * WORLDCOVER_PIXELS_PER_DEGREE  # 36000


def worldcover_tile_name(lat: float, lon: float) -> str:
    """Name of the WorldCover tile whose south-west corner is ``(lat, lon)``.

    Parameters
    ----------
    lat, lon : float
        South-west corner of the tile, a multiple of 3 degrees.

    Returns
    -------
    str
        For example ``'N30W087'``.

    Examples
    --------
    >>> worldcover_tile_name(30, -87)
    'N30W087'
    >>> worldcover_tile_name(-18, 174)
    'S18E174'
    """
    lat_i, lon_i = int(round(lat)), int(round(lon))
    ns = "N" if lat_i >= 0 else "S"
    ew = "E" if lon_i >= 0 else "W"
    return f"{ns}{abs(lat_i):02d}{ew}{abs(lon_i):03d}"


def worldcover_tile_url(lat: float, lon: float, version: str = DEFAULT_WORLDCOVER_VERSION) -> str:
    """HTTPS URL of one ESA WorldCover map tile.

    Parameters
    ----------
    lat, lon : float
        South-west corner of the tile, a multiple of 3 degrees.
    version : {'v100', 'v200'}, default 'v200'
        Product version; ``v100`` is the 2020 map, ``v200`` the 2021 map.

    Returns
    -------
    str
        Public URL of the cloud-optimised GeoTIFF.

    Raises
    ------
    ValueError
        If ``version`` is unknown.

    Examples
    --------
    >>> worldcover_tile_url(30, -87).endswith("ESA_WorldCover_10m_2021_v200_N30W087_Map.tif")
    True
    """
    try:
        year = WORLDCOVER_VERSIONS[version]
    except KeyError:
        raise ValueError(
            f"Unknown WorldCover version {version!r}; known: {sorted(WORLDCOVER_VERSIONS)}."
        ) from None
    tile = worldcover_tile_name(lat, lon)
    return (
        f"{WORLDCOVER_BASE_URL}/{version}/{year}/map/"
        f"ESA_WorldCover_10m_{year}_{version}_{tile}_Map.tif"
    )


def _divisors(value: int) -> list[int]:
    """Ascending divisors of ``value``."""
    small = [d for d in range(1, int(value**0.5) + 1) if value % d == 0]
    return sorted(set(small + [value // d for d in small]))


def _snap_resolution(resolution_deg: float) -> tuple[float, int]:
    """Snap a requested cell size onto the WorldCover pixel grid.

    The cell size becomes ``k / 12000`` degrees with ``k`` a divisor of 36000,
    so every 3-degree tile holds a whole number of cells and no cell straddles
    a tile boundary.

    Returns
    -------
    resolution : float
        Snapped cell size, degrees.
    pixels_per_cell : int
        ``k``, native pixels per cell along each axis.
    """
    if not resolution_deg > 0:
        raise ValueError(f"resolution_deg must be positive, got {resolution_deg!r}.")
    target = resolution_deg * WORLDCOVER_PIXELS_PER_DEGREE
    candidates = _divisors(_TILE_PIXELS)
    pixels = min(candidates, key=lambda k: (abs(np.log(k / target)), k))
    return pixels / WORLDCOVER_PIXELS_PER_DEGREE, int(pixels)


def _decimation(pixels_per_cell: int, min_samples: int) -> int:
    """Largest usable overview factor for ``pixels_per_cell`` source pixels.

    The factor must divide the cell size in pixels (so cell boundaries stay on
    the decimated grid) and must leave at least ``min_samples`` samples per cell
    edge, so class fractions mean something.
    """
    usable = [
        d
        for d in WORLDCOVER_OVERVIEWS
        if pixels_per_cell % d == 0 and pixels_per_cell // d >= min_samples
    ]
    return max(usable) if usable else 1


def _tile_exists(url: str, timeout: float) -> bool:
    """Whether a WorldCover tile is published (ocean-only tiles are not)."""
    try:
        import requests
    except ImportError as exc:  # pragma: no cover - requests is a hard dependency
        raise ImportError(
            "requests is required to check ESA WorldCover tile availability."
        ) from exc

    response = requests.head(url, timeout=timeout)
    if response.status_code == 404:
        return False
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code} for {url}.")
    return True


def _cache_path(key: dict[str, Any], cache_dir: str | Path | None) -> Path:
    """Cache file for one :func:`load_roughness` call.

    Follows the convention of :mod:`natcat.exposure.osm`: a hash of the request
    under ``<data dir>/raw/<source>/``.
    """
    directory = Path(cache_dir) if cache_dir is not None else get_data_dir() / "raw" / "worldcover"
    digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return directory / f"roughness_{key['dataset']}_{digest}.npz"


def load_roughness(
    bounds: tuple[float, float, float, float],
    *,
    resolution_deg: float = DEFAULT_RESOLUTION_DEG,
    dataset: str = DEFAULT_DATASET,
    cache_dir: str | Path | None = None,
    marine_z0: float | None = None,
    version: str = DEFAULT_WORLDCOVER_VERSION,
    min_samples: int = 4,
    timeout: float = 60.0,
    refresh: bool = False,
    fractions: Sequence[int] = (),
    tile_deg: float | None = None,
) -> RoughnessGrid:
    """Build a roughness grid for a bounding box from ESA WorldCover.

    Only the tiles and the decimation level actually needed are read, straight
    out of the cloud-optimised GeoTIFFs over HTTPS; the assembled grid is
    cached on disk, so a repeated call for the same request touches no network.
    Tiles that do not exist -- WorldCover publishes none for open ocean -- and
    the "permanent water bodies" class both take ``marine_z0``.

    Parameters
    ----------
    bounds : tuple of float
        ``(lat_min, lat_max, lon_min, lon_max)`` in degrees, the natcat
        convention. The returned grid covers at least this box, snapped
        outward to whole cells.
    resolution_deg : float, default 0.002
        Requested cell size, degrees. Snapped to ``k / 12000`` with ``k`` a
        divisor of 36000 (:func:`_snap_resolution`); 0.002 deg is about 222 m.
    dataset : str, default ``'esa_worldcover'``
        ``'esa_worldcover'`` (Hazus table) or ``'esa_worldcover_davenport'``
        (Davenport-Wieringa table). Both read the same raster.
    cache_dir : str or pathlib.Path, optional
        Cache directory. Defaults to ``<data dir>/raw/worldcover``.
    marine_z0 : float, optional
        Roughness length for open water, no data, and tiles outside the
        WorldCover coverage, metres. Defaults to
        ``natcat.hazards.land_surface.MARINE_ROUGHNESS_M`` (0.0005 m), the
        over-water reference of the physics module, so that water cells come
        out at exactly marine exposure in
        :meth:`~natcat.hazards.land_surface.SiteCoefficients.from_roughness`.
    version : {'v100', 'v200'}, default 'v200'
        WorldCover product version (2020 / 2021 map).
    min_samples : int, default 4
        Minimum number of source samples per cell edge; controls which overview
        level is read. 4 gives at least 16 samples per cell for the fractions.
    timeout : float, default 60
        HTTP timeout for the tile-existence check, seconds.
    refresh : bool, default False
        Ignore any cached grid and rebuild.
    fractions : sequence of int, default ()
        Land-cover class codes whose area fraction is to be kept on the grid,
        in :attr:`RoughnessGrid.fractions`. Cells with no published tile count
        as class 0 (no data). See :data:`BUILT_UP_CLASSES`,
        :data:`FOREST_CLASSES`, :data:`MARINE_CLASSES` and
        :func:`substitute_class_roughness`.
    tile_deg : float, optional
        When given, cover the request with aligned tiles of this size in
        degrees (whole multiples from the equator and the prime meridian),
        cache each tile separately, and stitch the result. Different requests
        that overlap then share their tiles instead of downloading the same
        pixels twice, which is what makes a region-wide build affordable.
        The tile size must be a whole multiple of the cell size.

    Returns
    -------
    RoughnessGrid
        ``z0`` in metres on a regular ascending lat/lon grid.

    Raises
    ------
    ImportError
        If ``rasterio`` or ``requests`` is not installed.
    ValueError
        If ``bounds``, ``dataset`` or ``version`` are invalid.

    Notes
    -----
    Data are © ESA WorldCover project, CC-BY 4.0. Any published figure or
    derived dataset must carry :data:`ESA_WORLDCOVER_ATTRIBUTION` and cite
    :data:`ESA_WORLDCOVER_CITATION`.

    Examples
    --------
    >>> grid = load_roughness((29.5, 30.5, -86.0, -85.0))       # doctest: +SKIP
    >>> grid.shape                                              # doctest: +SKIP
    (500, 500)
    """
    if not dataset.startswith("esa_worldcover"):
        raise ValueError(
            f"load_roughness only reads ESA WorldCover; {dataset!r} has a table but no reader. "
            "Use roughness_from_land_cover() on your own raster instead."
        )
    lat_min, lat_max, lon_min, lon_max = (float(value) for value in bounds)
    if not (lat_min < lat_max and lon_min < lon_max):
        raise ValueError(
            f"bounds must be (lat_min, lat_max, lon_min, lon_max) with min < max, got {bounds}."
        )
    if marine_z0 is None:
        from .land_surface import MARINE_ROUGHNESS_M

        marine_z0 = MARINE_ROUGHNESS_M
    table = _resolved_table(dataset, marine_z0)  # validates dataset and marine_z0
    worldcover_tile_url(0, 0, version)  # validates version
    wanted = tuple(sorted({int(code) for code in fractions}))
    unknown = [code for code in wanted if code not in table]
    if unknown:
        raise ValueError(f"fractions {unknown} are not classes of dataset {dataset!r}.")

    resolution, pixels_per_cell = _snap_resolution(resolution_deg)
    decimation = _decimation(pixels_per_cell, int(min_samples))

    if tile_deg is not None:
        return _load_roughness_tiled(
            (lat_min, lat_max, lon_min, lon_max),
            tile_deg=float(tile_deg),
            resolution=resolution,
            dataset=dataset,
            cache_dir=cache_dir,
            marine_z0=float(marine_z0),
            version=version,
            min_samples=min_samples,
            timeout=timeout,
            refresh=refresh,
            fractions=wanted,
        )

    key = {
        "dataset": dataset,
        "version": version,
        "bounds": [round(value, 6) for value in (lat_min, lat_max, lon_min, lon_max)],
        "pixels_per_cell": pixels_per_cell,
        "decimation": decimation,
        "marine_z0": round(float(marine_z0), 8),
    }
    if wanted:
        key["fractions"] = list(wanted)
    path = _cache_path(key, cache_dir)
    if path.exists() and not refresh:
        logger.info("Reading cached roughness grid from %s", path)
        return RoughnessGrid.load(path)

    try:
        import rasterio
        from rasterio.windows import Window
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise ImportError(
            "rasterio is required to read ESA WorldCover. Install it with: pip install rasterio"
        ) from exc

    # Global cell indices: cell j spans latitude [-90 + j*res, -90 + (j+1)*res).
    row0 = int(np.floor((lat_min + 90.0) / resolution))
    row1 = int(np.ceil((lat_max + 90.0) / resolution))
    col0 = int(np.floor((lon_min + 180.0) / resolution))
    col1 = int(np.ceil((lon_max + 180.0) / resolution))
    n_rows, n_cols = row1 - row0, col1 - col0
    lat = -90.0 + (np.arange(row0, row1) + 0.5) * resolution
    lon = -180.0 + (np.arange(col0, col1) + 0.5) * resolution

    z0 = np.full((n_rows, n_cols), float(marine_z0), dtype=np.float32)
    # Cells with no published tile are open ocean, which WorldCover codes as
    # "no data" (0) wherever it does map the sea floor's neighbourhood.
    class_fraction = {
        code: np.full((n_rows, n_cols), 1.0 if code == 0 else 0.0, dtype=np.float32)
        for code in wanted
    }
    log_lookup = _log_z0_lookup(dataset, marine_z0)
    block = pixels_per_cell // decimation

    cells_per_tile = _TILE_PIXELS // pixels_per_cell
    half = 0.5 * resolution
    tile_lat0 = int(np.floor((lat[0] - half) / WORLDCOVER_TILE_DEG) * WORLDCOVER_TILE_DEG)
    tile_lat1 = int(np.ceil((lat[-1] + half) / WORLDCOVER_TILE_DEG) * WORLDCOVER_TILE_DEG)
    tile_lon0 = int(np.floor((lon[0] - half) / WORLDCOVER_TILE_DEG) * WORLDCOVER_TILE_DEG)
    tile_lon1 = int(np.ceil((lon[-1] + half) / WORLDCOVER_TILE_DEG) * WORLDCOVER_TILE_DEG)

    n_read = 0
    # EMPTY_DIR stops GDAL probing for sidecar files next to every tile;
    # the retry settings ride out the occasional dropped range request.
    with rasterio.Env(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        GDAL_HTTP_MAX_RETRY="5",
        GDAL_HTTP_RETRY_DELAY="1",
    ):
        for tile_lat in range(tile_lat0, tile_lat1, WORLDCOVER_TILE_DEG):
            for tile_lon in range(tile_lon0, tile_lon1, WORLDCOVER_TILE_DEG):
                # Global cell index range covered by this tile.
                tile_row0 = int(round((tile_lat + 90.0) / resolution))
                tile_col0 = int(round((tile_lon + 180.0) / resolution))
                r0 = max(row0, tile_row0)
                r1 = min(row1, tile_row0 + cells_per_tile)
                c0 = max(col0, tile_col0)
                c1 = min(col1, tile_col0 + cells_per_tile)
                if r0 >= r1 or c0 >= c1:
                    continue

                url = worldcover_tile_url(tile_lat, tile_lon, version)
                if not _tile_exists(url, timeout):
                    logger.info("No WorldCover tile at %s: treated as open water", url)
                    continue

                # Rows in the GeoTIFF run north to south.
                col_off = (c0 - tile_col0) * pixels_per_cell
                row_off = (tile_row0 + cells_per_tile - r1) * pixels_per_cell
                width = (c1 - c0) * pixels_per_cell
                height = (r1 - r0) * pixels_per_cell
                window = Window(col_off, row_off, width, height)
                logger.info("Reading %s window %s at 1/%d", url, window, decimation)
                with rasterio.open(f"/vsicurl/{url}") as src:
                    codes = src.read(
                        1,
                        window=window,
                        out_shape=(height // decimation, width // decimation),
                    )
                n_read += 1
                patch = _block_log_mean(codes, block, log_lookup)
                z0[r0 - row0 : r1 - row0, c0 - col0 : c1 - col0] = patch[::-1].astype(np.float32)
                for code, values in class_fraction.items():
                    values[r0 - row0 : r1 - row0, c0 - col0 : c1 - col0] = _block_class_fraction(
                        codes, block, code
                    )[::-1]

    source = (
        f"ESA WorldCover 10 m {WORLDCOVER_VERSIONS[version]} {version}; roughness table "
        f"{dataset!r}; {ESA_WORLDCOVER_ATTRIBUTION}"
    )
    metadata = dict(key)
    metadata.update(
        {
            "resolution_deg": resolution,
            "citation": ESA_WORLDCOVER_CITATION,
            "attribution": ESA_WORLDCOVER_ATTRIBUTION,
            "tiles_read": n_read,
            "aggregation": "class fractions, then logarithmic mean of z0",
        }
    )
    grid = RoughnessGrid(
        lat=lat, lon=lon, z0=z0, source=source, metadata=metadata, fractions=class_fraction
    )
    grid.save(path)
    logger.info("Cached roughness grid at %s (%s)", path, ESA_WORLDCOVER_ATTRIBUTION)
    return grid


def _load_roughness_tiled(
    bounds: tuple[float, float, float, float],
    *,
    tile_deg: float,
    resolution: float,
    fractions: tuple[int, ...],
    **kwargs: Any,
) -> RoughnessGrid:
    """Cover ``bounds`` with aligned, separately cached tiles and stitch them.

    Every tile is an ordinary :func:`load_roughness` request for a box whose
    corners are whole multiples of ``tile_deg``, so any two overlapping
    requests hit the same cache entries. Tiles are read one at a time and
    copied straight into the output, so peak memory is the output plus one
    tile.
    """
    if not tile_deg > 0.0:
        raise ValueError(f"tile_deg must be positive, got {tile_deg!r}.")
    cells_per_tile = tile_deg / resolution
    if abs(cells_per_tile - round(cells_per_tile)) > 1e-6:
        raise ValueError(
            f"tile_deg={tile_deg} is not a whole multiple of the {resolution} deg cell size."
        )
    lat_min, lat_max, lon_min, lon_max = bounds

    row0 = int(np.floor((lat_min + 90.0) / resolution))
    row1 = int(np.ceil((lat_max + 90.0) / resolution))
    col0 = int(np.floor((lon_min + 180.0) / resolution))
    col1 = int(np.ceil((lon_max + 180.0) / resolution))
    lat = -90.0 + (np.arange(row0, row1) + 0.5) * resolution
    lon = -180.0 + (np.arange(col0, col1) + 0.5) * resolution

    z0 = np.zeros((lat.size, lon.size), dtype=np.float32)
    class_fraction = {code: np.zeros(z0.shape, dtype=np.float32) for code in fractions}
    tile_lat0 = int(np.floor(lat_min / tile_deg))
    tile_lat1 = int(np.ceil(lat_max / tile_deg))
    tile_lon0 = int(np.floor(lon_min / tile_deg))
    tile_lon1 = int(np.ceil(lon_max / tile_deg))
    source = ""
    metadata: dict[str, Any] = {}
    n_tiles = 0

    for i in range(tile_lat0, tile_lat1):
        for j in range(tile_lon0, tile_lon1):
            tile = load_roughness(
                (i * tile_deg, (i + 1) * tile_deg, j * tile_deg, (j + 1) * tile_deg),
                resolution_deg=resolution,
                fractions=fractions,
                **kwargs,
            )
            n_tiles += 1
            source, metadata = tile.source, dict(tile.metadata or {})
            t_row0 = int(round((tile.lat[0] + 90.0) / resolution - 0.5))
            t_col0 = int(round((tile.lon[0] + 180.0) / resolution - 0.5))
            r0, r1 = max(row0, t_row0), min(row1, t_row0 + tile.lat.size)
            c0, c1 = max(col0, t_col0), min(col1, t_col0 + tile.lon.size)
            if r0 >= r1 or c0 >= c1:
                continue
            out = (slice(r0 - row0, r1 - row0), slice(c0 - col0, c1 - col0))
            src = (slice(r0 - t_row0, r1 - t_row0), slice(c0 - t_col0, c1 - t_col0))
            z0[out] = tile.z0[src]
            for code, values in class_fraction.items():
                values[out] = tile.fractions[code][src]

    metadata.update(
        {
            "bounds": [round(value, 6) for value in bounds],
            "tile_deg": tile_deg,
            "tiles_stitched": n_tiles,
        }
    )
    metadata.pop("tiles_read", None)
    return RoughnessGrid(
        lat=lat, lon=lon, z0=z0, source=source, metadata=metadata, fractions=class_fraction
    )
