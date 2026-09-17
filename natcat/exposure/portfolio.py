"""OED-native exposure portfolio.

:class:`Portfolio` wraps a pandas DataFrame that uses OED (Open Exposure Data)
column names verbatim -- ``LocNumber``, ``Latitude``, ``BuildingTIV``,
``LocDed1Building`` and friends -- and exposes typed numpy arrays to the rest of
the model. Nothing downstream of this module reads DataFrame columns by name.

Three things the class does beyond holding a frame:

* **fills defaults** for optional OED columns (occupancy 1000, construction
  5000, ``BIPOI`` 365 days, ``LocPerilsCovered`` ``WTC``, zero deductibles and
  limits) so that accessors never have to test for a missing column. A *blank
  cell* in one of those columns is filled the same way as a missing column; a
  cell that holds something unparseable is an error, never a silent zero;
* **validates** coordinates, TIVs, key uniqueness and the natcat extension
  columns, pooling unknown occupancy / construction codes into ``UNK`` with one
  aggregated warning rather than an error;
* **adapts** the legacy natcat frame (``location_id, latitude, longitude, tiv,
  construction``) in both directions, so portfolios built for natcat < 0.2 keep
  working unchanged.

Examples
--------
>>> from natcat.exposure import synthetic_portfolio
>>> portfolio = Portfolio.from_dataframe(synthetic_portfolio(5, seed=0))
>>> len(portfolio)
5
>>> portfolio.coords.shape
(5, 2)
>>> sorted(set(portfolio.model_class))
['UNK']
>>> sorted(set(portfolio.construction_class))
['MASONRY', 'WOOD']
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .oed import (
    UNKNOWN_CLASS,
    Coverage,
    CoverageColumns,
    OEDCodes,
    construction_class,
    expand_perils,
    legacy_construction_code,
    occupancy_class,
)

__all__ = ["Portfolio"]

logger = logging.getLogger(__name__)

#: Legacy natcat portfolio columns, in order.
LEGACY_COLUMNS: tuple[str, ...] = ("location_id", "latitude", "longitude", "tiv", "construction")

#: Legacy column -> OED column for :meth:`Portfolio.from_dataframe`.
_LEGACY_TO_OED: dict[str, str] = {
    "location_id": "LocNumber",
    "latitude": "Latitude",
    "longitude": "Longitude",
    "tiv": "BuildingTIV",
}

#: Columns stored as strings.
_STRING_COLUMNS: tuple[str, ...] = ("LocNumber", "AccNumber", "PortNumber", "LocPerilsCovered")


def _is_missing(value: Any) -> bool:
    """True for ``None``, ``NaN``, ``pandas.NA`` and ``NaT``, False otherwise."""
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):  # arrays and other non-scalars
        return False


def _to_string(series: pd.Series) -> pd.Series:
    """Convert an identifier column to plain strings without ``1.0`` artefacts.

    Missing cells -- ``None``, ``NaN``, :data:`pandas.NA`, ``NaT`` -- become the
    empty string rather than the literal ``'<NA>'`` that ``astype(str)`` would
    produce.
    """
    missing = series.isna()
    if not bool(missing.any()):
        if pd.api.types.is_integer_dtype(series):
            return series.astype(str)
        if pd.api.types.is_float_dtype(series):
            values = series.to_numpy(dtype=np.float64)
            if np.isfinite(values).all() and np.all(values == np.floor(values)):
                return pd.Series(values.astype(np.int64).astype(str), index=series.index)
        elif pd.api.types.infer_dtype(series, skipna=False) == "string":
            return series.astype(str)

    def convert(value: Any) -> str:
        if _is_missing(value):
            return ""
        if isinstance(value, (int, np.integer)):
            return str(int(value))
        if isinstance(value, (float, np.floating)) and float(value).is_integer():
            return str(int(value))
        return str(value)

    return pd.Series(
        [convert(value) for value in series.to_numpy(dtype=object)],
        index=series.index,
        dtype=object,
    )


def _all_integer_like(values: np.ndarray) -> bool:
    """True if every string in ``values`` is a plain (possibly signed) integer."""
    if values.size == 0:
        return False
    return bool(pd.Series(values).str.fullmatch(r"-?\d+").all())


def _is_present(series: pd.Series) -> pd.Series:
    """Boolean mask of cells that carry a value: not missing and not blank."""
    present = series.notna()
    if not pd.api.types.is_numeric_dtype(series):
        present &= series.astype(str).str.strip().ne("")
    return present


def _examples(values: pd.Series, limit: int = 5) -> list[str]:
    """Up to ``limit`` distinct offending values, for an error message."""
    seen: list[str] = []
    for value in values.to_numpy(dtype=object):
        text = str(value)
        if text not in seen:
            seen.append(text)
        if len(seen) == limit:
            break
    return seen


def _numeric_column(series: pd.Series, column: str, *, default: float, integral: bool) -> pd.Series:
    """Coerce one OED column to numbers, refusing to guess at junk.

    Blank and missing cells take ``default`` -- the documented OED behaviour.
    Anything else that is not a number, or (when ``integral``) not a whole
    number, raises rather than silently becoming ``0``.

    Parameters
    ----------
    series : pandas.Series
        The raw column.
    column : str
        Column name, used in the error messages.
    default : float
        Value substituted for blank and missing cells.
    integral : bool
        Whether the column holds OED integer codes (deductible / limit types,
        occupancy, construction) rather than an amount.

    Returns
    -------
    pandas.Series
        ``int64`` when ``integral``, otherwise ``float64``.

    Raises
    ------
    ValueError
        If any populated cell is not numeric, or not integral when required.
    """
    present = _is_present(series)
    numeric = pd.to_numeric(series, errors="coerce")

    bad = present & numeric.isna()
    if bool(bad.any()):
        raise ValueError(
            f"Column {column} has {int(bad.sum())} non-numeric value(s), e.g. "
            f"{_examples(series[bad])}. Blank cells are allowed and mean {default}, "
            f"but natcat will not guess at a value it cannot parse."
        )

    if integral:
        fractional = present & numeric.notna() & (numeric != np.floor(numeric))
        if bool(fractional.any()):
            raise ValueError(
                f"Column {column} has {int(fractional.sum())} non-integer value(s), e.g. "
                f"{_examples(series[fractional])}. OED codes in this column are integers."
            )
        return numeric.fillna(default).astype(np.int64)
    return numeric.fillna(default).astype(np.float64)


class Portfolio:
    """An OED exposure portfolio.

    Parameters
    ----------
    data : pandas.DataFrame
        Exposure using OED column names. Copied, never mutated.
    validate : bool, default True
        Run the validation checks described in :meth:`_validate`. ``False`` is
        for internally produced frames (e.g. :meth:`subset`) that are known
        good.
    codes : OEDCodes, optional
        Code tables. Defaults to the packaged ``oed_codes.yaml``.

    Attributes
    ----------
    codes : OEDCodes
        The code tables in use.
    accounts : pandas.DataFrame or None
        Optional OED account file, set by :meth:`from_oed`. Not merged in v1.

    Raises
    ------
    TypeError
        If ``data`` is not a DataFrame.
    ValueError
        If ``validate`` is true and the exposure fails a check.

    Examples
    --------
    >>> frame = pd.DataFrame(
    ...     {"LocNumber": ["1"], "Latitude": [30.0], "Longitude": [-85.0],
    ...      "BuildingTIV": [1e6], "OccupancyCode": [2306]}
    ... )
    >>> portfolio = Portfolio(frame)
    >>> portfolio.model_class.tolist()
    ['DC']
    >>> bool(portfolio.is_datacentre[0])
    True
    """

    #: Columns every portfolio must carry.
    REQUIRED: tuple[str, ...] = ("LocNumber", "Latitude", "Longitude")

    def __init__(
        self,
        data: pd.DataFrame,
        *,
        validate: bool = True,
        codes: OEDCodes | None = None,
    ) -> None:
        if not isinstance(data, pd.DataFrame):
            raise TypeError(f"Portfolio needs a pandas DataFrame, got {type(data).__name__}")

        self.codes = codes if codes is not None else OEDCodes.load()
        self.accounts: pd.DataFrame | None = None
        self._cache: dict[str, np.ndarray] = {}

        frame = data.copy().reset_index(drop=True)
        if validate:
            self._check_columns(frame)
        self._data = self._prepare(frame)
        if validate:
            self._validate()

    # -- construction helpers ---------------------------------------------
    def _check_columns(self, frame: pd.DataFrame) -> None:
        """Raise if a required or TIV column is missing."""
        missing = [column for column in self.REQUIRED if column not in frame.columns]
        if missing:
            raise ValueError(
                f"Portfolio is missing required OED column(s) {missing}. "
                f"Use Portfolio.from_dataframe() to adapt a legacy natcat frame."
            )
        tiv_columns = [column for column in self.codes.tiv_columns if column in frame.columns]
        if not tiv_columns:
            raise ValueError(
                "Portfolio has no TIV column; at least one of "
                f"{list(self.codes.tiv_columns)} is required."
            )

    def _prepare(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Fill defaults and coerce dtypes on a copied frame."""
        for column, value in self.codes.defaults.items():
            if column not in frame.columns:
                frame[column] = value

        for column in ("Latitude", "Longitude"):
            if column in frame.columns:
                frame[column] = pd.to_numeric(frame[column], errors="coerce").astype(np.float64)

        for coverage in sorted(self.codes.coverages):
            columns = self.codes.coverages[coverage]
            if columns.tiv is not None and columns.tiv in frame.columns:
                frame[columns.tiv] = (
                    pd.to_numeric(frame[columns.tiv], errors="coerce")
                    .fillna(0.0)
                    .astype(np.float64)
                )
            for column in (columns.ded, columns.limit):
                frame[column] = (
                    _numeric_column(frame[column], column, default=0.0, integral=False)
                    if column in frame.columns
                    else 0.0
                )
            for column in (columns.ded_type, columns.limit_type):
                frame[column] = (
                    _numeric_column(frame[column], column, default=0, integral=True)
                    if column in frame.columns
                    else 0
                )

        for column, default in (
            ("OccupancyCode", self.codes.occupancy_default),
            ("ConstructionCode", self.codes.construction_default),
        ):
            frame[column] = _numeric_column(frame[column], column, default=default, integral=True)

        for column in ("BIPOI", "BIWaitingPeriod"):
            if column in frame.columns:
                default = float(self.codes.defaults.get(column, 0.0))
                frame[column] = (
                    pd.to_numeric(frame[column], errors="coerce").fillna(default).astype(np.float64)
                )

        for column in _STRING_COLUMNS:
            if column in frame.columns:
                frame[column] = _to_string(frame[column])

        # A blank per-row LocPerilsCovered means "the default cover", not "no
        # cover at all" -- without this the gross loss of such a row is zeroed.
        if "LocPerilsCovered" in frame.columns:
            perils = frame["LocPerilsCovered"]
            blank = perils.str.strip().eq("")
            if bool(blank.any()):
                frame.loc[blank, "LocPerilsCovered"] = str(
                    self.codes.defaults.get("LocPerilsCovered", "")
                )

        for name, rule in self.codes.extensions.items():
            if name in frame.columns and rule.get("dtype") == "float":
                frame[name] = pd.to_numeric(frame[name], errors="coerce").astype(np.float64)

        return frame

    def _validate(self) -> None:
        """Check coordinates, TIVs, key uniqueness, codes and extensions.

        Raises
        ------
        ValueError
            On NaN or out-of-range coordinates, negative TIVs, duplicate
            ``(PortNumber, AccNumber, LocNumber)`` keys, or extension values
            outside their allowed set / range.
        """
        frame = self._data
        latitude = frame["Latitude"].to_numpy(dtype=np.float64)
        longitude = frame["Longitude"].to_numpy(dtype=np.float64)

        if np.isnan(latitude).any() or np.isnan(longitude).any():
            bad = int(np.count_nonzero(np.isnan(latitude) | np.isnan(longitude)))
            raise ValueError(f"Portfolio has {bad} location(s) with missing coordinates.")
        if not np.all((latitude >= -90.0) & (latitude <= 90.0)):
            raise ValueError("Latitude must lie in [-90, 90]; found values outside that range.")
        if not np.all((longitude >= -180.0) & (longitude <= 180.0)):
            raise ValueError("Longitude must lie in [-180, 180]; found values outside that range.")

        for column in self.codes.tiv_columns:
            if column in frame.columns:
                values = frame[column].to_numpy(dtype=np.float64)
                if (values < 0.0).any():
                    raise ValueError(
                        f"Column {column} has {int((values < 0.0).sum())} negative value(s); "
                        f"TIVs must be non-negative."
                    )
                if not np.isfinite(values).all():
                    raise ValueError(
                        f"Column {column} has {int((~np.isfinite(values)).sum())} non-finite "
                        f"value(s) (NaN or infinity); TIVs must be finite."
                    )

        key = ["PortNumber", "AccNumber", "LocNumber"]
        duplicated = frame.duplicated(subset=key, keep=False)
        if duplicated.any():
            examples = frame.loc[duplicated, "LocNumber"].unique()[:5].tolist()
            raise ValueError(
                f"Portfolio keys (PortNumber, AccNumber, LocNumber) must be unique; "
                f"{int(duplicated.sum())} duplicated row(s), e.g. LocNumber {examples}."
            )

        self._warn_unknown_codes("OccupancyCode", self.model_class)
        self._warn_unknown_codes("ConstructionCode", self.construction_class)
        self._warn_unknown_perils()
        self._warn_mixed_currency()
        self._validate_extensions()

    def _warn_unknown_perils(self) -> None:
        """Warn once about ``LocPerilsCovered`` codes natcat does not know.

        Unknown codes are not an error: they simply do not expand to the
        modelled peril, so a location covered only by them counts as not
        covering it. That is quiet enough to be worth one warning.
        """
        if "LocPerilsCovered" not in self._data.columns:
            return
        known = set(self.codes.perils) | set(self.codes.peril_groups)
        tokens = {
            token.strip().upper()
            for spec in pd.unique(self._data["LocPerilsCovered"].to_numpy(dtype=object))
            for token in str(spec).split(";")
            if token.strip()
        }
        unknown = sorted(tokens - known)
        if unknown:
            logger.warning(
                "LocPerilsCovered carries %d code(s) %s that are in neither the OED peril "
                "table nor the peril-group table; locations covered only by those count as "
                "not covering the modelled peril.",
                len(unknown),
                unknown,
            )

    def _warn_mixed_currency(self) -> None:
        """Warn once when the portfolio mixes currencies, which natcat ignores."""
        if "LocCurrency" not in self._data.columns:
            return
        values = self._data["LocCurrency"].to_numpy(dtype=object)
        distinct = sorted(
            {str(value).strip().upper() for value in values if not _is_missing(value)} - {""}
        )
        if len(distinct) > 1:
            logger.warning(
                "Portfolio mixes %d currencies %s; natcat treats every TIV, deductible and "
                "limit as being in one currency and applies no conversion.",
                len(distinct),
                distinct,
            )

    def _warn_unknown_codes(self, column: str, classes: np.ndarray) -> None:
        """Emit one aggregated warning for codes that pooled into ``UNK``."""
        codes = self._data[column].to_numpy()
        unknown = codes[(classes == UNKNOWN_CLASS) & (codes != self.codes.defaults.get(column))]
        if unknown.size:
            values = sorted({int(code) for code in unknown})
            logger.warning(
                "%d location(s) carry unrecognised %s value(s) %s; classified as %s.",
                int(unknown.size),
                column,
                values,
                UNKNOWN_CLASS,
            )

    def _validate_extensions(self) -> None:
        """Validate natcat extension columns against the rules in the YAML."""
        for name, rule in self.codes.extensions.items():
            if name not in self._data.columns:
                continue
            column = self._data[name]
            present = column.notna()
            if not present.any():
                continue
            values = column[present]

            allowed = rule.get("allowed")
            if allowed is not None:
                if rule.get("dtype") == "str":
                    bad = sorted(set(values.astype(str)) - {str(a) for a in allowed})
                else:
                    bad = sorted(set(values.astype(float)) - {float(a) for a in allowed})
                if bad:
                    raise ValueError(f"Column {name} has value(s) {bad} outside {allowed}.")

            if rule.get("dtype") == "float":
                numeric = values.astype(float)
                low, high = rule.get("min"), rule.get("max")
                if low is not None and (numeric < float(low)).any():
                    raise ValueError(f"Column {name} has value(s) below the minimum {low}.")
                if high is not None and (numeric > float(high)).any():
                    raise ValueError(f"Column {name} has value(s) above the maximum {high}.")

    # -- constructors ------------------------------------------------------
    @classmethod
    def from_dataframe(
        cls,
        df: pd.DataFrame,
        *,
        occupancy_code: int = 1000,
        construction_code: int | None = None,
        codes: OEDCodes | None = None,
    ) -> Portfolio:
        """Build a portfolio from a legacy natcat frame.

        A frame that already carries ``BuildingTIV`` is treated as OED and
        passed straight through. Otherwise ``location_id``, ``latitude``,
        ``longitude``, ``tiv`` and ``construction`` are renamed to their OED
        equivalents, the free-text construction strings are mapped to OED
        codes, and every other column is carried through untouched.

        Parameters
        ----------
        df : pandas.DataFrame
            Legacy or OED exposure frame.
        occupancy_code : int, default 1000
            OED occupancy code assigned to every location (1000 = Unknown,
            which routes to the calibrated fallback curve).
        construction_code : int, optional
            OED construction code used when the frame has no ``construction``
            column. Defaults to 5000 (Unknown).
        codes : OEDCodes, optional
            Code tables. Defaults to the packaged ones.

        Returns
        -------
        Portfolio
            The adapted portfolio.

        Examples
        --------
        >>> from natcat.exposure import synthetic_portfolio
        >>> portfolio = Portfolio.from_dataframe(synthetic_portfolio(3, seed=1))
        >>> portfolio.tiv(Coverage.BUILDING).shape
        (3,)
        """
        table = codes if codes is not None else OEDCodes.load()
        if "BuildingTIV" in df.columns:
            return cls(df, codes=table)

        frame = pd.DataFrame(index=pd.RangeIndex(len(df)))
        source = df.reset_index(drop=True)

        if "location_id" in source.columns:
            frame["LocNumber"] = source["location_id"].to_numpy()
        else:
            frame["LocNumber"] = np.arange(1, len(source) + 1)

        for legacy, oed in _LEGACY_TO_OED.items():
            if legacy == "location_id" or legacy not in source.columns:
                continue
            frame[oed] = source[legacy].to_numpy()
        if "BuildingTIV" not in frame.columns:
            frame["BuildingTIV"] = 0.0

        frame["OccupancyCode"] = int(occupancy_code)
        if "construction" in source.columns:
            frame["ConstructionCode"] = legacy_construction_code(
                source["construction"].to_numpy(), table=table
            )
        else:
            frame["ConstructionCode"] = int(
                construction_code if construction_code is not None else table.construction_default
            )

        passthrough = [column for column in source.columns if column not in LEGACY_COLUMNS]
        for column in passthrough:
            frame[column] = source[column].to_numpy()

        return cls(frame, codes=table)

    @classmethod
    def from_oed(
        cls,
        location_path: str | Path,
        *,
        account_path: str | Path | None = None,
        sep: str | None = None,
        codes: OEDCodes | None = None,
    ) -> Portfolio:
        """Read an OED location file (and optionally an account file) from CSV.

        Parameters
        ----------
        location_path : str or pathlib.Path
            OED location CSV.
        account_path : str or pathlib.Path, optional
            OED account CSV. Stored on :attr:`accounts`; v1 does no merging.
        sep : str, optional
            Field separator. ``None`` (the default) sniffs the dialect with
            pandas' python engine.
        codes : OEDCodes, optional
            Code tables. Defaults to the packaged ones.

        Returns
        -------
        Portfolio
            Portfolio built from the location file.

        Notes
        -----
        The key columns are read as strings, so a zero-padded ``LocNumber``
        such as ``'001'`` survives, and both files are decoded as ``utf-8-sig``
        so that the byte-order mark Excel writes does not end up glued to the
        first header name.

        Examples
        --------
        >>> Portfolio.from_oed("oed_loc.csv")   # doctest: +SKIP
        """
        read_kwargs: dict[str, Any] = {
            # Keys stay strings so that a zero-padded "001" survives the read,
            # and utf-8-sig strips the BOM Excel writes in front of the header.
            "dtype": {"PortNumber": str, "AccNumber": str, "LocNumber": str},
            "encoding": "utf-8-sig",
        }
        read_kwargs.update({"sep": None, "engine": "python"} if sep is None else {"sep": sep})
        locations = pd.read_csv(location_path, **read_kwargs)
        portfolio = cls(locations, codes=codes)
        if account_path is not None:
            portfolio.accounts = pd.read_csv(account_path, **read_kwargs)
        return portfolio

    @classmethod
    def from_records(cls, **columns: Any) -> Portfolio:
        """Build a portfolio from column arrays given as keyword arguments.

        Parameters
        ----------
        **columns
            OED column name to array-like of values.

        Returns
        -------
        Portfolio
            The portfolio.

        Examples
        --------
        >>> portfolio = Portfolio.from_records(
        ...     LocNumber=[1, 2], Latitude=[30.0, 30.1], Longitude=[-85.0, -85.1],
        ...     BuildingTIV=[1e6, 2e6]
        ... )
        >>> len(portfolio)
        2
        """
        return cls(pd.DataFrame(columns))

    # -- accessors ---------------------------------------------------------
    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        classes = pd.Series(self.model_class).value_counts().to_dict()
        return (
            f"<Portfolio: {len(self)} locations, "
            f"total TIV {float(self.total_tiv.sum()):,.0f}, classes {classes}>"
        )

    @property
    def data(self) -> pd.DataFrame:
        """A copy of the underlying OED frame.

        A copy, not the live frame: the derived arrays (:attr:`coords`,
        :attr:`model_class`, ...) are cached on first use, so handing out the
        frame itself would let a caller edit the exposure and keep reading
        stale classes. Build a new :class:`Portfolio` from the edited copy
        instead. :meth:`to_frame` is the same copy plus the derived columns.
        """
        return self._data.copy()

    @property
    def coords(self) -> np.ndarray:
        """``(N, 2)`` float64 array of ``[latitude, longitude]``."""
        if "coords" not in self._cache:
            self._cache["coords"] = np.column_stack(
                [
                    self._data["Latitude"].to_numpy(dtype=np.float64),
                    self._data["Longitude"].to_numpy(dtype=np.float64),
                ]
            )
        return self._cache["coords"]

    @property
    def model_class(self) -> np.ndarray:
        """``(N,)`` string array of natcat model classes (``RES``/``DC``/...)."""
        if "model_class" not in self._cache:
            self._cache["model_class"] = occupancy_class(
                self._data["OccupancyCode"].to_numpy(), table=self.codes
            )
        return self._cache["model_class"]

    @property
    def construction_class(self) -> np.ndarray:
        """``(N,)`` string array of natcat construction classes."""
        if "construction_class" not in self._cache:
            self._cache["construction_class"] = construction_class(
                self._data["ConstructionCode"].to_numpy(), table=self.codes
            )
        return self._cache["construction_class"]

    @property
    def is_datacentre(self) -> np.ndarray:
        """``(N,)`` boolean array, true where the model class is ``DC``."""
        return self.model_class == "DC"

    @property
    def loc_numbers(self) -> np.ndarray:
        """``(N,)`` string array of ``LocNumber``. Cached, so treat as read-only."""
        if "loc_numbers" not in self._cache:
            self._cache["loc_numbers"] = self._data["LocNumber"].to_numpy(dtype=object).astype(str)
        return self._cache["loc_numbers"]

    @property
    def total_tiv(self) -> np.ndarray:
        """``(N,)`` per-location sum of coverages 1-4. Same as ``tiv(Coverage.ALL)``."""
        return self.tiv(Coverage.ALL)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """Bounding box ``(lat_min, lat_max, lon_min, lon_max)`` in degrees.

        Raises
        ------
        ValueError
            If the portfolio has no locations.
        """
        coords = self.coords
        if coords.shape[0] == 0:
            raise ValueError("Portfolio is empty; bounds are undefined.")
        return (
            float(coords[:, 0].min()),
            float(coords[:, 0].max()),
            float(coords[:, 1].min()),
            float(coords[:, 1].max()),
        )

    def _coverage(self, coverage: int | Coverage) -> CoverageColumns:
        return self.codes.coverage_columns(coverage)

    def _numeric(self, column: str, fill: float = 0.0) -> np.ndarray:
        if column in self._data.columns:
            return self._data[column].to_numpy(dtype=np.float64)
        return np.full(len(self), fill, dtype=np.float64)

    def tiv(self, coverage: int | Coverage = Coverage.BUILDING) -> np.ndarray:
        """Total insured value for one coverage.

        Parameters
        ----------
        coverage : int or Coverage, default ``Coverage.BUILDING``
            OED coverage code. :attr:`Coverage.ALL` returns the sum of
            coverages 1-4.

        Returns
        -------
        numpy.ndarray
            ``(N,)`` float64 array in the portfolio currency.

        Raises
        ------
        KeyError
            If the coverage code is unknown.

        Examples
        --------
        >>> portfolio = Portfolio.from_records(
        ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0],
        ...     BuildingTIV=[1e6], ContentsTIV=[5e5]
        ... )
        >>> portfolio.tiv(Coverage.ALL).tolist()
        [1500000.0]
        """
        if int(coverage) == int(Coverage.ALL):
            total = np.zeros(len(self), dtype=np.float64)
            for column in self.codes.tiv_columns:
                total += self._numeric(column)
            return total
        columns = self._coverage(coverage)
        if columns.tiv is None:
            raise KeyError(f"Coverage {int(coverage)} has no TIV column.")
        return self._numeric(columns.tiv)

    def deductible(self, coverage: int | Coverage) -> tuple[np.ndarray, np.ndarray]:
        """Deductible amount and type code for one coverage.

        Parameters
        ----------
        coverage : int or Coverage
            OED coverage code.

        Returns
        -------
        amount : numpy.ndarray
            ``(N,)`` float64 deductible amounts.
        type_code : numpy.ndarray
            ``(N,)`` int64 OED deductible-type codes (0 flat, 1 percent of
            loss, 2 percent of TIV). natcat implements 0 and 2; type 1 is
            rejected where the terms are applied, not here.
        """
        columns = self._coverage(coverage)
        return self._numeric(columns.ded), self._int(columns.ded_type)

    def limit(self, coverage: int | Coverage) -> tuple[np.ndarray, np.ndarray]:
        """Limit amount and type code for one coverage.

        Parameters
        ----------
        coverage : int or Coverage
            OED coverage code.

        Returns
        -------
        amount : numpy.ndarray
            ``(N,)`` float64 limits. Per OED, ``0`` means *unlimited*.
        type_code : numpy.ndarray
            ``(N,)`` int64 OED limit-type codes.
        """
        columns = self._coverage(coverage)
        return self._numeric(columns.limit), self._int(columns.limit_type)

    def _int(self, column: str) -> np.ndarray:
        if column in self._data.columns:
            return self._data[column].to_numpy(dtype=np.int64)
        return np.zeros(len(self), dtype=np.int64)

    def covers(self, peril: str) -> np.ndarray:
        """Whether each location's policy covers a peril.

        ``LocPerilsCovered`` is a semicolon-separated list of peril codes and/or
        peril group codes; groups are expanded before the test. The lookup runs
        once per distinct string, not once per location, and the resulting mask
        is cached per peril, since the loss engine asks for it on every event.

        Parameters
        ----------
        peril : str
            Atomic OED peril code, e.g. ``'WTC'``.

        Returns
        -------
        numpy.ndarray
            ``(N,)`` boolean array.

        Examples
        --------
        >>> portfolio = Portfolio.from_records(
        ...     LocNumber=[1, 2], Latitude=[30.0, 30.0], Longitude=[-85.0, -85.0],
        ...     BuildingTIV=[1.0, 1.0], LocPerilsCovered=["WW1", "WSS"]
        ... )
        >>> portfolio.covers("WTC").tolist()
        [True, False]
        """
        wanted = str(peril).strip().upper()
        key = f"covers:{wanted}"
        if key not in self._cache:
            specs = self._data["LocPerilsCovered"].to_numpy(dtype=object).astype(str)
            unique, inverse = np.unique(specs, return_inverse=True)
            flags = np.array(
                [wanted in expand_perils(spec, table=self.codes) for spec in unique], dtype=bool
            )
            self._cache[key] = flags[inverse]
        return self._cache[key]

    def ext(self, name: str, default: Any = np.nan) -> np.ndarray:
        """Return a natcat extension column, or a filled default if absent.

        Parameters
        ----------
        name : str
            Extension column name, e.g. ``'NatCatTier'``.
        default : object, default ``numpy.nan``
            Value used for every location when the column is missing.

        Returns
        -------
        numpy.ndarray
            ``(N,)`` array; float64 where the extension is numeric.

        Examples
        --------
        >>> portfolio = Portfolio.from_records(
        ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0], BuildingTIV=[1.0]
        ... )
        >>> bool(np.isnan(portfolio.ext("NatCatTier")[0]))
        True
        """
        if name in self._data.columns:
            return self._data[name].to_numpy()
        return np.full(len(self), default)

    def column(self, name: str, default: Any = None) -> np.ndarray:
        """Return any OED column as an array.

        Parameters
        ----------
        name : str
            OED column name, e.g. ``'YearBuilt'`` or ``'BIPOI'``.
        default : object, optional
            Value used for every location when the column is missing. When
            ``None`` a missing column raises.

        Returns
        -------
        numpy.ndarray
            ``(N,)`` array.

        Raises
        ------
        KeyError
            If the column is missing and no ``default`` was given.

        Examples
        --------
        >>> portfolio = Portfolio.from_records(
        ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0], BuildingTIV=[1.0]
        ... )
        >>> portfolio.column("BIPOI").tolist()
        [365.0]
        """
        if name in self._data.columns:
            return self._data[name].to_numpy()
        if default is None:
            raise KeyError(f"Portfolio has no column {name!r} and no default was given.")
        return np.full(len(self), default)

    # -- transformation ----------------------------------------------------
    def subset(self, mask: Any) -> Portfolio:
        """Return a new portfolio holding a subset of the locations.

        Parameters
        ----------
        mask : array_like
            Boolean mask or integer positions.

        Returns
        -------
        Portfolio
            New portfolio; not re-validated, since the source already was.

        Examples
        --------
        >>> portfolio = Portfolio.from_records(
        ...     LocNumber=[1, 2], Latitude=[30.0, 31.0], Longitude=[-85.0, -85.0],
        ...     BuildingTIV=[1.0, 2.0]
        ... )
        >>> len(portfolio.subset([True, False]))
        1
        """
        indexer = np.asarray(mask)
        positions = np.flatnonzero(indexer) if indexer.dtype == bool else indexer.astype(int)
        selected = Portfolio(self._data.iloc[positions], validate=False, codes=self.codes)
        selected.accounts = self.accounts
        return selected

    def to_frame(self, *, with_derived: bool = False) -> pd.DataFrame:
        """Return a copy of the OED frame.

        Parameters
        ----------
        with_derived : bool, default False
            Also append the derived ``model_class`` and ``construction_class``
            columns.

        Returns
        -------
        pandas.DataFrame
            Copy of the stored frame.
        """
        frame = self._data.copy()
        if with_derived:
            frame["model_class"] = self.model_class
            frame["construction_class"] = self.construction_class
        return frame

    def to_legacy_frame(self) -> pd.DataFrame:
        """Return the portfolio in the legacy natcat schema.

        ``tiv`` is ``BuildingTIV`` only and ``construction`` comes back as the
        legacy free-text name (``UNK`` becomes ``NaN``). ``location_id`` is
        returned as integers when every ``LocNumber`` is integer-like, so a
        round trip through :meth:`from_dataframe` is exact.

        Returns
        -------
        pandas.DataFrame
            Columns ``location_id``, ``latitude``, ``longitude``, ``tiv``,
            ``construction``.

        Examples
        --------
        >>> from natcat.exposure import synthetic_portfolio
        >>> legacy = synthetic_portfolio(5, seed=7)
        >>> back = Portfolio.from_dataframe(legacy).to_legacy_frame()
        >>> bool((back["construction"] == legacy["construction"]).all())
        True
        """
        loc_numbers = self.loc_numbers
        location_id: np.ndarray = (
            loc_numbers.astype(np.int64) if _all_integer_like(loc_numbers) else loc_numbers
        )
        names = self.codes.legacy_construction_names
        construction = pd.Series(self.construction_class).map(names)
        return pd.DataFrame(
            {
                "location_id": location_id,
                "latitude": self.coords[:, 0],
                "longitude": self.coords[:, 1],
                "tiv": self.tiv(Coverage.BUILDING),
                "construction": construction.to_numpy(dtype=object),
            }
        )
