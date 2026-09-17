"""OED (Open Exposure Data) code tables, coverages and peril helpers.

natcat stores exposure with the OED column names verbatim (``LocNumber``,
``BuildingTIV``, ``LocDed1Building``, ...). This module is the thin translation
layer between those codes and the handful of *model classes* the vulnerability
library knows about: every OED occupancy code pools into ``RES``, ``COM``,
``IND``, ``DC`` or ``UNK``, and every construction code into ``WOOD``,
``MASONRY``, ``RC``, ``STEEL`` or ``UNK``.

The code tables themselves live in :data:`DEFAULT_CODES_PATH`
(``natcat/exposure/data/oed_codes.yaml``) so that they can be inspected,
version-tagged and overridden without touching Python.

Examples
--------
>>> from natcat.exposure.oed import Coverage, OEDCodes, occupancy_class
>>> int(Coverage.BUILDING)
1
>>> occupancy_class([2306, 1100, 9999]).tolist()
['DC', 'COM', 'UNK']
>>> OEDCodes.load().coverages[1].tiv
'BuildingTIV'
"""

from __future__ import annotations

import functools
import logging
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from numpy.typing import ArrayLike

__all__ = [
    "CONSTRUCTION_CLASSES",
    "DEFAULT_CODES_PATH",
    "MODEL_CLASSES",
    "PERIL_ORF",
    "PERIL_WSS",
    "PERIL_WTC",
    "UNKNOWN_CLASS",
    "Coverage",
    "CoverageColumns",
    "OEDCodes",
    "construction_class",
    "expand_perils",
    "legacy_construction_code",
    "occupancy_class",
]

logger = logging.getLogger(__name__)

#: Directory holding the packaged OED code tables.
DATA_DIR: Path = Path(__file__).resolve().parent / "data"
#: Packaged ``oed_codes.yaml``, used when :meth:`OEDCodes.load` gets no path.
DEFAULT_CODES_PATH: Path = DATA_DIR / "oed_codes.yaml"

#: natcat model classes, in the order they appear in the curve library.
MODEL_CLASSES: tuple[str, ...] = ("RES", "COM", "IND", "DC", "UNK")
#: natcat construction classes.
CONSTRUCTION_CLASSES: tuple[str, ...] = ("WOOD", "MASONRY", "RC", "STEEL", "UNK")
#: Class assigned to codes that are missing or not in the tables.
UNKNOWN_CLASS: str = "UNK"

#: OED peril code: strong wind from a tropical cyclone.
PERIL_WTC: str = "WTC"
#: OED peril code: storm surge driven by strong wind.
PERIL_WSS: str = "WSS"
#: OED peril code: river / fluvial flood.
PERIL_ORF: str = "ORF"

#: Fallback construction code (OED 5000, "Unknown").
UNKNOWN_CONSTRUCTION_CODE: int = 5000


class Coverage(IntEnum):
    """OED coverage codes.

    ``ALL`` (6) is the site-level combined coverage: it carries deductible and
    limit fields but no TIV column of its own.
    """

    BUILDING = 1
    OTHER = 2
    CONTENTS = 3
    BI = 4
    ALL = 6


@dataclass(frozen=True)
class CoverageColumns:
    """OED column names belonging to one coverage.

    Parameters
    ----------
    name : str
        Human-readable coverage name, e.g. ``'Building'``.
    tiv : str or None
        Total-insured-value column, ``None`` for :attr:`Coverage.ALL`.
    ded, ded_type : str
        Deductible amount and deductible-type columns.
    limit, limit_type : str
        Limit amount and limit-type columns.
    """

    name: str
    tiv: str | None
    ded: str
    ded_type: str
    limit: str
    limit_type: str


@dataclass(frozen=True)
class OEDCodes:
    """The OED code tables natcat uses, loaded from YAML.

    Parameters
    ----------
    version : str
        Version tag of the table file.
    occupancy_map : dict of int to str
        Exact occupancy code to model class.
    occupancy_ranges : tuple of dict
        Fallback ranges, each ``{'min': int, 'max': int, 'class': str}``.
    occupancy_default : int
        Occupancy code used when a portfolio has none.
    construction_map : dict of int to str
        Exact construction code to construction class.
    construction_ranges : tuple of dict
        Fallback construction ranges.
    construction_default : int
        Construction code used when a portfolio has none.
    legacy_construction_strings : dict of str to int
        Legacy free-text construction name to OED code.
    legacy_construction_names : dict of str to str
        Construction class back to a legacy free-text name.
    coverages : dict of int to CoverageColumns
        Column names per coverage code.
    deductible_types, limit_types : dict of int to str
        OED financial type codes (0 flat, 1 percent of loss, 2 percent of TIV).
    perils : dict of str to str
        Atomic peril codes natcat knows, with descriptions.
    peril_groups : dict of str to tuple of str
        OED ``PerilsCovered`` group codes and the atomic codes they expand to.
    extensions : dict of str to dict
        natcat extension columns and their validation rules.
    defaults : dict of str to object
        Default values for optional OED columns.

    Examples
    --------
    >>> codes = OEDCodes.load()
    >>> codes.occupancy_map[2306]
    'DC'
    >>> sorted(codes.extensions)[0]
    'NatCatFuelHours'
    """

    version: str
    occupancy_map: dict[int, str]
    occupancy_ranges: tuple[dict[str, Any], ...]
    occupancy_default: int
    construction_map: dict[int, str]
    construction_ranges: tuple[dict[str, Any], ...]
    construction_default: int
    legacy_construction_strings: dict[str, int]
    legacy_construction_names: dict[str, str]
    coverages: dict[int, CoverageColumns]
    deductible_types: dict[int, str]
    limit_types: dict[int, str]
    perils: dict[str, str]
    peril_groups: dict[str, tuple[str, ...]]
    extensions: dict[str, dict[str, Any]]
    defaults: dict[str, Any]

    # -- construction ------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path | None = None) -> OEDCodes:
        """Load the code tables from YAML.

        Parameters
        ----------
        path : str or pathlib.Path, optional
            YAML file to read. ``None`` (the default) reads the packaged
            :data:`DEFAULT_CODES_PATH` and caches the result, so repeated calls
            are free.

        Returns
        -------
        OEDCodes
            The parsed code tables.

        Raises
        ------
        FileNotFoundError
            If ``path`` does not exist.

        Examples
        --------
        >>> OEDCodes.load() is OEDCodes.load()
        True
        """
        if path is None:
            return _load_default_codes()
        return cls._from_yaml(Path(path))

    @classmethod
    def _from_yaml(cls, path: Path) -> OEDCodes:
        """Parse one YAML code-table file."""
        if not path.exists():
            raise FileNotFoundError(f"OED code table not found: {path}")
        with path.open("r", encoding="utf-8") as handle:
            raw = yaml.safe_load(handle)

        occupancy = raw.get("occupancy", {})
        construction = raw.get("construction", {})
        legacy = raw.get("legacy", {})

        coverages = {
            int(code): CoverageColumns(
                name=spec["name"],
                tiv=spec.get("tiv"),
                ded=spec["ded"],
                ded_type=spec["ded_type"],
                limit=spec["limit"],
                limit_type=spec["limit_type"],
            )
            for code, spec in raw.get("coverages", {}).items()
        }

        return cls(
            version=str(raw.get("version", "unknown")),
            occupancy_map={int(k): str(v) for k, v in occupancy.get("map", {}).items()},
            occupancy_ranges=tuple(dict(r) for r in occupancy.get("ranges", ())),
            occupancy_default=int(occupancy.get("default", 1000)),
            construction_map={int(k): str(v) for k, v in construction.get("map", {}).items()},
            construction_ranges=tuple(dict(r) for r in construction.get("ranges", ())),
            construction_default=int(construction.get("default", UNKNOWN_CONSTRUCTION_CODE)),
            legacy_construction_strings={
                str(k): int(v) for k, v in legacy.get("construction_strings", {}).items()
            },
            legacy_construction_names={
                str(k): str(v) for k, v in legacy.get("construction_names", {}).items()
            },
            coverages=coverages,
            deductible_types={int(k): str(v) for k, v in raw.get("deductible_types", {}).items()},
            limit_types={int(k): str(v) for k, v in raw.get("limit_types", {}).items()},
            perils={str(k): str(v) for k, v in raw.get("perils", {}).items()},
            peril_groups={
                str(k): tuple(str(p) for p in v) for k, v in raw.get("peril_groups", {}).items()
            },
            extensions={str(k): dict(v) for k, v in raw.get("extensions", {}).items()},
            defaults=dict(raw.get("defaults", {})),
        )

    # -- convenience -------------------------------------------------------
    def coverage_columns(self, coverage: int | Coverage) -> CoverageColumns:
        """Return the column names for one coverage code.

        Parameters
        ----------
        coverage : int or Coverage
            OED coverage code.

        Returns
        -------
        CoverageColumns
            Column names for that coverage.

        Raises
        ------
        KeyError
            If the coverage code is unknown.
        """
        code = int(coverage)
        if code not in self.coverages:
            raise KeyError(f"Unknown OED coverage code {code}; known: {sorted(self.coverages)}")
        return self.coverages[code]

    @property
    def tiv_columns(self) -> tuple[str, ...]:
        """TIV column names of coverages 1-4, in coverage order."""
        return tuple(
            cols.tiv for code, cols in sorted(self.coverages.items()) if cols.tiv is not None
        )


@functools.lru_cache(maxsize=1)
def _load_default_codes() -> OEDCodes:
    """Load and cache the packaged code tables."""
    return OEDCodes._from_yaml(DEFAULT_CODES_PATH)


def _as_numeric(values: ArrayLike) -> pd.Series:
    """Coerce any input to a float Series, non-numeric entries becoming NaN."""
    array = np.asarray(values, dtype=object).ravel()
    return pd.to_numeric(pd.Series(array, dtype=object), errors="coerce")


def _classify(
    values: ArrayLike,
    exact: dict[int, str],
    ranges: tuple[dict[str, Any], ...],
) -> np.ndarray:
    """Vectorised code-to-class lookup: exact map, then ranges, then ``UNK``."""
    numeric = _as_numeric(values)
    if len(numeric) == 0:
        return np.empty(0, dtype="<U8")

    conditions = [
        (numeric >= float(spec["min"])).to_numpy() & (numeric <= float(spec["max"])).to_numpy()
        for spec in ranges
    ]
    choices = [str(spec["class"]) for spec in ranges]
    if conditions:
        classes = np.select(conditions, choices, default=UNKNOWN_CLASS)
    else:
        classes = np.full(len(numeric), UNKNOWN_CLASS, dtype=object)

    # Exact codes win over the ranges. Float keys so that 1050.0 matches 1050.
    lookup = {float(code): name for code, name in exact.items()}
    mapped = numeric.map(lookup)
    out = np.where(mapped.notna().to_numpy(), mapped.to_numpy(dtype=object), classes)
    return out.astype(str)


def occupancy_class(codes: ArrayLike, *, table: OEDCodes | None = None) -> np.ndarray:
    """Map OED occupancy codes to natcat model classes.

    Exact codes are looked up first, then the fallback ranges; anything left,
    including ``NaN`` and ``None``, becomes ``'UNK'``.

    Parameters
    ----------
    codes : array_like
        OED occupancy codes.
    table : OEDCodes, optional
        Code tables to use. Defaults to the packaged ones.

    Returns
    -------
    numpy.ndarray
        String array of model classes, same length as ``codes``.

    Examples
    --------
    >>> occupancy_class([2306, 1050, 1123, 9999, None]).tolist()
    ['DC', 'RES', 'COM', 'UNK', 'UNK']
    """
    table = table if table is not None else OEDCodes.load()
    return _classify(codes, table.occupancy_map, table.occupancy_ranges)


def construction_class(codes: ArrayLike, *, table: OEDCodes | None = None) -> np.ndarray:
    """Map OED construction codes to natcat construction classes.

    Parameters
    ----------
    codes : array_like
        OED construction codes.
    table : OEDCodes, optional
        Code tables to use. Defaults to the packaged ones.

    Returns
    -------
    numpy.ndarray
        String array of construction classes, same length as ``codes``.

    Examples
    --------
    >>> construction_class([5050, 5200, 5999]).tolist()
    ['WOOD', 'STEEL', 'UNK']
    """
    table = table if table is not None else OEDCodes.load()
    return _classify(codes, table.construction_map, table.construction_ranges)


def expand_perils(spec: str, *, table: OEDCodes | None = None) -> frozenset[str]:
    """Expand an OED ``LocPerilsCovered`` string into atomic peril codes.

    The OED field is a semicolon-separated list of peril codes and/or peril
    *group* codes (``WW1``, ``AA1``, ...). Group codes are replaced by their
    members; unknown codes are passed through unchanged.

    Parameters
    ----------
    spec : str
        e.g. ``'WTC;WSS'`` or ``'WW1'``. ``None``, ``NaN``, :data:`pandas.NA`
        and the empty string all give an empty set.
    table : OEDCodes, optional
        Code tables to use. Defaults to the packaged ones.

    Returns
    -------
    frozenset of str
        Atomic peril codes, upper-cased.

    Examples
    --------
    >>> sorted(expand_perils("WTC;WSS"))
    ['WSS', 'WTC']
    >>> "WTC" in expand_perils("WW1")
    True
    """
    table = table if table is not None else OEDCodes.load()
    # pd.isna covers NaN, None, NaT and pandas.NA; it is False for any str.
    if spec is None or (not isinstance(spec, str) and bool(pd.isna(spec))):
        return frozenset()

    out: set[str] = set()
    for token in str(spec).split(";"):
        code = token.strip().upper()
        if not code:
            continue
        out.update(table.peril_groups.get(code, (code,)))
    return frozenset(out)


def legacy_construction_code(values: ArrayLike, *, table: OEDCodes | None = None) -> np.ndarray:
    """Map legacy free-text construction names to OED construction codes.

    natcat portfolios before the OED schema carried a ``construction`` column
    holding strings such as ``'Frame'`` or ``'Masonry'``. The lookup is
    case-insensitive; unknown and missing values become OED 5000 (Unknown) and
    are reported in a single aggregated warning.

    Parameters
    ----------
    values : array_like
        Legacy construction strings.
    table : OEDCodes, optional
        Code tables to use. Defaults to the packaged ones.

    Returns
    -------
    numpy.ndarray
        Integer array of OED construction codes.

    Examples
    --------
    >>> legacy_construction_code(["Frame", "masonry", None]).tolist()
    [5050, 5100, 5000]
    """
    table = table if table is not None else OEDCodes.load()
    default = table.construction_default

    array = np.asarray(values, dtype=object).ravel()
    if array.size == 0:
        return np.empty(0, dtype=np.int64)

    series = pd.Series(array, dtype=object)
    keys = series.astype("string").str.strip().str.lower()
    lookup = {name.lower(): int(code) for name, code in table.legacy_construction_strings.items()}
    codes = keys.map(lookup)

    filled = keys.fillna("")
    unresolved = codes.isna().to_numpy() & (filled != "").to_numpy(dtype=bool)
    if unresolved.any():
        unknown = sorted({str(v) for v in series[unresolved]})
        logger.warning(
            "Unrecognised construction value(s) %s mapped to OED code %d (Unknown).",
            unknown,
            default,
        )
    return codes.fillna(default).to_numpy(dtype=np.int64)
