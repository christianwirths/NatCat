"""Event loss table sinks: where per-location, per-coverage rows are written.

A multi-year run produces far more detail than it keeps. Decision Q17 of the
design is that :class:`~natcat.loss.SimulationResults` holds per-event *totals*
only -- ground-up and gross -- and that anything finer is streamed out to a sink
as it is produced. The sink protocol is deliberately tiny so that a user can
write their own (a database, a message queue, a CSV) in a dozen lines.

Two implementations ship with natcat:

* :class:`NullSink` -- an explicit no-op sink, which discards everything;
* :class:`ParquetELTSink` -- one Parquet row group per event, written straight
  to disk, so the memory a run needs does not grow with the number of events.

The Parquet sink needs ``pyarrow``, an optional dependency::

    pip install "natcat[elt]"

Examples
--------
>>> from natcat.loss import LossSimulator, ParquetELTSink        # doctest: +SKIP
>>> with ParquetELTSink("elt.parquet") as sink:                  # doctest: +SKIP
...     results = LossSimulator(catalog, portfolio, vulnerability, sink=sink).run(100)
>>> read_elt("elt.parquet").groupby("event_id")["gross"].sum()   # doctest: +SKIP
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

import pandas as pd

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .engine import LossResult

__all__ = ["ELT_COLUMNS", "ELTSink", "NullSink", "ParquetELTSink", "read_elt"]

logger = logging.getLogger(__name__)

#: Columns of an event loss table, in order.
ELT_COLUMNS: tuple[str, ...] = (
    "year",
    "storm_id",
    "event_id",
    "LocNumber",
    "coverage",
    "ground_up",
    "gross",
)

_PYARROW_HINT = (
    "The Parquet event loss table needs pyarrow, which natcat does not install "
    'by default. Install it with: pip install "natcat[elt]"'
)


@runtime_checkable
class ELTSink(Protocol):
    """Destination for the per-location, per-coverage rows of one event.

    An object is a sink if it has :meth:`write` and :meth:`close`; there is no
    base class to inherit from. :meth:`close` must be idempotent, because the
    simulator closes the sink at the end of a run whether or not the caller
    also used it as a context manager.
    """

    def write(self, result: LossResult, *, year: int, storm_id: str) -> None:
        """Record the detailed rows of one event.

        Parameters
        ----------
        result : natcat.loss.LossResult
            The event result, whose
            :meth:`~natcat.loss.LossResult.to_elt_rows` gives the long-format
            rows.
        year : int
            Simulated year the event belongs to.
        storm_id : str
            Identifier of the storm within the catalog.
        """
        ...  # pragma: no cover - protocol

    def close(self) -> None:
        """Flush and release whatever the sink holds open."""
        ...  # pragma: no cover - protocol


class NullSink:
    """A sink that discards every row.

    Useful as an explicit "no ELT wanted" argument and as a base for tests.

    Examples
    --------
    >>> sink = NullSink()
    >>> sink.close()
    >>> sink.n_events
    0
    """

    def __init__(self) -> None:
        self.n_events = 0

    def write(self, result: LossResult, *, year: int, storm_id: str) -> None:
        """Count the event and drop its rows."""
        self.n_events += 1

    def close(self) -> None:
        """Do nothing."""

    def __enter__(self) -> NullSink:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"NullSink(n_events={self.n_events})"


class ParquetELTSink:
    """Stream the event loss table to a Parquet file, one row group per event.

    Rows are handed to :class:`pyarrow.parquet.ParquetWriter` as they arrive and
    are never accumulated in Python, so a million-event run costs the memory of
    its largest single event rather than of the whole table.

    The file itself is opened lazily, on the first :meth:`write` or on
    :meth:`close`, so constructing a sink that is never used touches nothing on
    disk. A sink that is closed without ever having been written to still
    produces a valid, empty Parquet file with the full :attr:`schema`.

    Parameters
    ----------
    path : str or pathlib.Path
        Destination file, opened on first use. Overwritten if it exists.
        Parent directories are created.
    compression : str, default 'zstd'
        Parquet compression codec, passed to the writer.
    location_major : bool, default False
        Row order within an event. ``False`` keeps
        :meth:`~natcat.loss.LossResult.to_elt_rows` order (coverage first, then
        location), which compresses better; ``True`` groups the four coverages
        of a location together, which reads better by location.

    Attributes
    ----------
    path : pathlib.Path
        The destination file.
    n_events : int
        Number of events handed to :meth:`write` so far, including events with
        no rows at all.
    n_rows : int
        Number of rows written so far.

    Raises
    ------
    ImportError
        If ``pyarrow`` is not installed.

    Examples
    --------
    >>> with ParquetELTSink("elt.parquet") as sink:      # doctest: +SKIP
    ...     sink.write(result, year=0, storm_id="S0001")
    >>> read_elt("elt.parquet").columns.tolist()         # doctest: +SKIP
    ['year', 'storm_id', 'event_id', 'LocNumber', 'coverage', 'ground_up', 'gross']
    """

    def __init__(
        self,
        path: str | Path,
        *,
        compression: str = "zstd",
        location_major: bool = False,
    ) -> None:
        pa, _ = _pyarrow()
        self.path = Path(path)
        self.compression = str(compression)
        self.location_major = bool(location_major)
        self.n_events = 0
        self.n_rows = 0

        self._pa = pa
        self._schema = pa.schema(
            [
                ("year", pa.int32()),
                ("storm_id", pa.string()),
                ("event_id", pa.string()),
                ("LocNumber", pa.string()),
                ("coverage", pa.int8()),
                ("ground_up", pa.float64()),
                ("gross", pa.float64()),
            ]
        )
        self._writer: Any = None
        self._closed = False

    @property
    def schema(self) -> Any:
        """The fixed :class:`pyarrow.Schema` every row group is written with."""
        return self._schema

    @property
    def closed(self) -> bool:
        """Whether the file has been finalised. Writing to a closed sink raises."""
        return self._closed

    def _open(self) -> Any:
        """Return the Parquet writer, creating the file on first use.

        Returns
        -------
        pyarrow.parquet.ParquetWriter
            The open writer; the same object on every later call.
        """
        if self._writer is None:
            _, pq = _pyarrow()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._writer = pq.ParquetWriter(self.path, self._schema, compression=self.compression)
        return self._writer

    def write(self, result: LossResult, *, year: int, storm_id: str) -> None:
        """Append one event as a single Parquet row group.

        Parameters
        ----------
        result : natcat.loss.LossResult
            Event result; its
            :meth:`~natcat.loss.LossResult.to_elt_rows` supplies ``LocNumber``,
            ``coverage``, ``ground_up`` and ``gross``.
        year : int
            Simulated year, stored on every row of the event.
        storm_id : str
            Catalog storm identifier, stored on every row of the event.

        Raises
        ------
        ValueError
            If the sink has already been closed.

        Notes
        -----
        An event with no rows -- a portfolio where nothing was in the footprint
        -- still counts towards :attr:`n_events`; it simply adds no row group.
        """
        if self._closed:
            raise ValueError(f"ParquetELTSink({self.path}) is closed; open a new sink.")

        rows = result.to_elt_rows()
        if self.location_major:
            rows = rows.sort_values(["LocNumber", "coverage"], kind="stable", ignore_index=True)
        self.n_events += 1
        if rows.empty:
            return

        pa = self._pa
        n = len(rows)
        event_id = result.event_id
        table = pa.Table.from_arrays(
            [
                pa.array([int(year)] * n, type=pa.int32()),
                pa.array([str(storm_id)] * n, type=pa.string()),
                pa.array([event_id if event_id is None else str(event_id)] * n, type=pa.string()),
                pa.array(rows["LocNumber"].astype(str).to_numpy(), type=pa.string()),
                pa.array(rows["coverage"].to_numpy(), type=pa.int8()),
                pa.array(rows["ground_up"].to_numpy(), type=pa.float64()),
                pa.array(rows["gross"].to_numpy(), type=pa.float64()),
            ],
            schema=self._schema,
        )
        self._open().write_table(table, row_group_size=n)
        self.n_rows += n

    def close(self) -> None:
        """Finalise the Parquet footer. Idempotent.

        A sink that was never written to is opened here, so that closing it
        always leaves a readable, empty file behind rather than nothing.
        """
        if self._closed:
            return
        self._open().close()
        self._writer = None
        self._closed = True
        logger.info(
            "Wrote %d ELT row(s) for %d event(s) to %s.",
            self.n_rows,
            self.n_events,
            self.path,
        )

    def __enter__(self) -> ParquetELTSink:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __repr__(self) -> str:
        state = "closed" if self.closed else "open"
        return (
            f"ParquetELTSink({str(self.path)!r}, n_events={self.n_events}, "
            f"n_rows={self.n_rows}, {state})"
        )


def read_elt(path: str | Path) -> pd.DataFrame:
    """Read an event loss table written by :class:`ParquetELTSink`.

    Parameters
    ----------
    path : str or pathlib.Path
        The Parquet file.

    Returns
    -------
    pandas.DataFrame
        Columns :data:`ELT_COLUMNS`; one row per event, location and coverage.

    Raises
    ------
    ImportError
        If ``pyarrow`` is not installed.

    Examples
    --------
    >>> read_elt("elt.parquet").groupby("event_id")["gross"].sum()   # doctest: +SKIP
    """
    _pyarrow()
    return pd.read_parquet(path)


def _pyarrow():
    """Import ``pyarrow`` and ``pyarrow.parquet``, with an actionable error.

    Returns
    -------
    tuple of module
        ``(pyarrow, pyarrow.parquet)``.

    Raises
    ------
    ImportError
        If ``pyarrow`` is not installed.
    """
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as error:  # pragma: no cover - depends on the environment
        raise ImportError(_PYARROW_HINT) from error
    return pa, pq
