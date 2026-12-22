"""Location-level policy terms: OED deductibles and limits.

The model produces *ground-up* loss per coverage; an insurer pays the *gross*
loss, which is what is left after the deductibles and limits written on the
location. This module applies those terms, reading them straight from the OED
fields carried by :class:`~natcat.exposure.portfolio.Portfolio`
(``LocDed{1..4,6}*``, ``LocDedType{1..4,6}*``, ``LocLimit{1..4,6}*``,
``LocLimitType{1..4,6}*``).

Order of operations, per location:

1. per coverage *c*: subtract the coverage deductible, floored at zero;
2. per coverage *c*: cap the remainder at the coverage limit (``0`` means
   *unlimited*, per OED);
3. site: subtract the combined (coverage 6, "All") deductible from the sum of
   the per-coverage nets, floored at zero;
4. site: cap that at the combined limit;
5. pro-rate the site result back to the coverages by each coverage's share of
   the post-own-terms net, so the gross columns stay additive.

Supported OED financial type codes are ``0`` (flat currency amount) and ``2``
(percentage of TIV, expressed as a fraction). Type ``1`` (percentage of loss)
raises :exc:`NotImplementedError` naming the offending ``LocNumber`` values;
anything else raises :exc:`ValueError`.

Everything is vectorised across locations: the cost is a handful of numpy
passes per coverage, with no Python loop over the portfolio.

Examples
--------
>>> import numpy as np
>>> from natcat.exposure import Portfolio
>>> portfolio = Portfolio.from_records(
...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0],
...     BuildingTIV=[1_000_000.0], ContentsTIV=[500_000.0],
...     LocDed1Building=[50_000.0], LocLimit1Building=[200_000.0],
... )
>>> gross = apply_location_terms(
...     {1: np.array([300_000.0]), 3: np.array([100_000.0])}, portfolio
... )
>>> gross[1].tolist()
[200000.0]
>>> gross[3].tolist()
[100000.0]
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from ..exposure.oed import Coverage
from ..exposure.portfolio import Portfolio

__all__ = [
    "DEFAULT_COVERAGES",
    "apply_location_terms",
    "check_type_codes",
    "has_terms",
    "terms_waterfall",
]

#: OED financial type code: a flat currency amount.
TYPE_FLAT: int = 0
#: OED financial type code: a percentage of the loss. Not supported by natcat.
TYPE_PCT_LOSS: int = 1
#: OED financial type code: a percentage of the TIV, given as a fraction.
TYPE_PCT_TIV: int = 2

#: Coverages that carry their own terms, in application order.
DEFAULT_COVERAGES: tuple[int, ...] = (1, 2, 3, 4)

#: How many ``LocNumber`` values an error message lists before truncating.
_MAX_LISTED: int = 8


def _format_locations(loc_numbers: Iterable[str]) -> str:
    """Render a ``LocNumber`` list for an error message, truncating long ones."""
    values = list(loc_numbers)
    shown = ", ".join(repr(value) for value in values[:_MAX_LISTED])
    if len(values) > _MAX_LISTED:
        shown += f", ... ({len(values) - _MAX_LISTED} more)"
    return shown


def _coverage_order(
    ground_up: Mapping[int, NDArray[np.float64]],
    coverages: Sequence[int],
) -> tuple[int, ...]:
    """Validate the requested coverages and the keys of ``ground_up``."""
    order = tuple(int(coverage) for coverage in coverages)
    if int(Coverage.ALL) in order:
        raise ValueError(
            f"Coverage {int(Coverage.ALL)} is the site-level combined coverage and is applied "
            f"automatically; pass only the coverages with a TIV, e.g. {DEFAULT_COVERAGES}."
        )
    if len(set(order)) != len(order):
        raise ValueError(f"Duplicate coverage codes in {order}.")

    unexpected = sorted(int(key) for key in ground_up if int(key) not in order)
    if unexpected:
        raise ValueError(
            f"Ground-up loss given for coverage(s) {unexpected}, which are not in {order}."
        )
    return order


def _ground_up_array(
    ground_up: Mapping[int, NDArray[np.float64]],
    coverage: int,
    n_locations: int,
) -> NDArray[np.float64]:
    """Fetch one coverage's ground-up loss, zero-filling a missing coverage."""
    if coverage not in ground_up:
        return np.zeros(n_locations, dtype=np.float64)
    values = np.asarray(ground_up[coverage], dtype=np.float64).ravel()
    if values.size != n_locations:
        raise ValueError(
            f"Ground-up loss for coverage {coverage} has {values.size} value(s), "
            f"but the portfolio has {n_locations} location(s)."
        )
    return values


def check_type_codes(portfolio: Portfolio, coverages: Sequence[int] = DEFAULT_COVERAGES) -> None:
    """Reject unknown financial type codes and percent-of-loss terms.

    The check is portfolio-constant, so a caller applying terms event after
    event -- the loss engine -- runs it once per portfolio and then passes
    ``validate=False`` to :func:`apply_location_terms`.

    Parameters
    ----------
    portfolio : Portfolio
        The exposure whose ``LocDedType*`` / ``LocLimitType*`` fields are read.
    coverages : sequence of int, default ``(1, 2, 3, 4)``
        Coverages checked alongside the site coverage 6.

    Raises
    ------
    ValueError
        If a ``LocDedType*`` / ``LocLimitType*`` value is not an OED code.
    NotImplementedError
        If a non-zero term uses type 1 (percentage of loss).

    Examples
    --------
    >>> from natcat.exposure import Portfolio
    >>> check_type_codes(Portfolio.from_records(
    ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0], BuildingTIV=[1e6]
    ... ))
    """
    codes = portfolio.codes
    unknown: list[str] = []
    pct_loss: list[str] = []

    for coverage in (*coverages, int(Coverage.ALL)):
        columns = codes.coverage_columns(coverage)
        terms = (
            (portfolio.deductible(coverage), columns.ded_type, codes.deductible_types),
            (portfolio.limit(coverage), columns.limit_type, codes.limit_types),
        )
        for (amount, code), column, known in terms:
            invalid = ~np.isin(code, np.asarray(sorted(known), dtype=np.int64))
            if invalid.any():
                values = sorted({int(value) for value in code[invalid]})
                unknown.append(
                    f"{column}: code(s) {values} at LocNumber "
                    f"{_format_locations(portfolio.loc_numbers[invalid])}"
                )
            offending = (code == TYPE_PCT_LOSS) & (amount != 0.0)
            if offending.any():
                pct_loss.append(
                    f"{column} at LocNumber {_format_locations(portfolio.loc_numbers[offending])}"
                )

    if unknown:
        raise ValueError(
            "Unknown OED financial type code(s); natcat supports "
            f"{TYPE_FLAT} (flat) and {TYPE_PCT_TIV} (percent of TIV). " + "; ".join(unknown)
        )
    if pct_loss:
        raise NotImplementedError(
            f"Percent-of-loss terms (OED type {TYPE_PCT_LOSS}) are not implemented: "
            + "; ".join(pct_loss)
        )


def _amount(
    raw: NDArray[np.float64],
    code: NDArray[np.int64],
    tiv: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Convert an OED (amount, type) pair into a currency amount."""
    return np.where(code == TYPE_PCT_TIV, raw * tiv, raw)


def _stages(
    ground_up: Mapping[int, NDArray[np.float64]],
    portfolio: Portfolio,
    coverages: Sequence[int],
    validate: bool = True,
) -> tuple[
    dict[int, NDArray[np.float64]],
    dict[int, NDArray[np.float64]],
    dict[int, NDArray[np.float64]],
    dict[int, NDArray[np.float64]],
]:
    """Run the waterfall and return the ground-up and each intermediate stage."""
    n_locations = len(portfolio)
    if validate:
        check_type_codes(portfolio, coverages)

    gross_up: dict[int, NDArray[np.float64]] = {}
    after_deductible: dict[int, NDArray[np.float64]] = {}
    after_limit: dict[int, NDArray[np.float64]] = {}

    site_net = np.zeros(n_locations, dtype=np.float64)
    for coverage in coverages:
        values = _ground_up_array(ground_up, coverage, n_locations)
        tiv = portfolio.tiv(coverage)

        raw_ded, ded_code = portfolio.deductible(coverage)
        net = np.maximum(values - _amount(raw_ded, ded_code, tiv), 0.0)
        after_deductible[coverage] = net

        raw_limit, limit_code = portfolio.limit(coverage)
        capped = np.where(
            raw_limit > 0.0, np.minimum(net, _amount(raw_limit, limit_code, tiv)), net
        )
        after_limit[coverage] = capped

        gross_up[coverage] = values
        site_net += capped

    total_tiv = portfolio.tiv(Coverage.ALL)
    raw_ded, ded_code = portfolio.deductible(Coverage.ALL)
    site = np.maximum(site_net - _amount(raw_ded, ded_code, total_tiv), 0.0)

    raw_limit, limit_code = portfolio.limit(Coverage.ALL)
    site = np.where(
        raw_limit > 0.0, np.minimum(site, _amount(raw_limit, limit_code, total_tiv)), site
    )

    positive = site_net > 0.0
    scale = np.divide(site, site_net, out=np.zeros(n_locations, dtype=np.float64), where=positive)
    gross = {coverage: after_limit[coverage] * scale for coverage in coverages}
    return gross_up, after_deductible, after_limit, gross


def apply_location_terms(
    ground_up: Mapping[int, NDArray[np.float64]],
    portfolio: Portfolio,
    *,
    coverages: Sequence[int] = DEFAULT_COVERAGES,
    validate: bool = True,
) -> dict[int, NDArray[np.float64]]:
    """Apply location deductibles and limits to per-coverage ground-up loss.

    Parameters
    ----------
    ground_up : mapping of int to numpy.ndarray
        Ground-up loss per OED coverage code, each an ``(N,)`` array aligned
        with ``portfolio``. Coverages in ``coverages`` but missing from the
        mapping are treated as zero and are absent from the result.
    portfolio : Portfolio
        The exposure the losses were computed on; supplies TIVs and terms.
    coverages : sequence of int, default ``(1, 2, 3, 4)``
        Coverages that participate in the site (coverage 6) waterfall. The
        site coverage itself must not appear here.
    validate : bool, default True
        Whether the OED financial type codes are checked. Pass ``False`` only
        when the caller has already run :func:`check_type_codes` on this
        portfolio, as the loss engine does once per portfolio.

    Returns
    -------
    dict of int to numpy.ndarray
        Gross loss per coverage, with exactly the keys of ``ground_up``.

    Raises
    ------
    ValueError
        If ``ground_up`` carries a coverage outside ``coverages``, an array of
        the wrong length, or a location uses an unknown OED financial type
        code.
    NotImplementedError
        If a non-zero deductible or limit uses OED type 1 (percent of loss).

    Notes
    -----
    Because the site result is pro-rated back by each coverage's share of the
    post-own-terms net, the per-coverage gross values always sum to the gross
    loss of the location, and each is bounded by its ground-up loss.

    Examples
    --------
    >>> import numpy as np
    >>> from natcat.exposure import Portfolio
    >>> portfolio = Portfolio.from_records(
    ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0],
    ...     BuildingTIV=[1_000_000.0], ContentsTIV=[1_000_000.0],
    ...     LocDed6All=[0.1], LocDedType6All=[2],
    ... )
    >>> gross = apply_location_terms(
    ...     {1: np.array([150_000.0]), 3: np.array([50_000.0])}, portfolio
    ... )
    >>> [float(gross[1][0]), float(gross[3][0])]
    [0.0, 0.0]
    """
    order = _coverage_order(ground_up, coverages)
    _, _, _, gross = _stages(ground_up, portfolio, order, validate=validate)
    return {int(coverage): gross[int(coverage)] for coverage in ground_up}


def has_terms(portfolio: Portfolio, *, coverages: Sequence[int] = DEFAULT_COVERAGES) -> bool:
    """Whether any location carries a non-zero deductible or limit.

    Lets the loss engine skip :func:`apply_location_terms` entirely on a
    portfolio written without policy terms, where gross equals ground-up.

    Parameters
    ----------
    portfolio : Portfolio
        The exposure to inspect.
    coverages : sequence of int, default ``(1, 2, 3, 4)``
        Coverages checked alongside the site coverage 6.

    Returns
    -------
    bool
        True if at least one deductible or limit amount is non-zero.

    Examples
    --------
    >>> from natcat.exposure import Portfolio
    >>> bare = Portfolio.from_records(
    ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0], BuildingTIV=[1e6]
    ... )
    >>> has_terms(bare)
    False
    >>> insured = Portfolio.from_records(
    ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0], BuildingTIV=[1e6],
    ...     LocDed1Building=[10_000.0],
    ... )
    >>> has_terms(insured)
    True
    """
    for coverage in (*(int(c) for c in coverages), int(Coverage.ALL)):
        for amount, _ in (portfolio.deductible(coverage), portfolio.limit(coverage)):
            if np.any(amount != 0.0):
                return True
    return False


def terms_waterfall(
    ground_up: Mapping[int, NDArray[np.float64]],
    portfolio: Portfolio,
    *,
    coverages: Sequence[int] = DEFAULT_COVERAGES,
) -> pd.DataFrame:
    """Portfolio totals at each stage of the terms waterfall.

    Parameters
    ----------
    ground_up : mapping of int to numpy.ndarray
        Ground-up loss per coverage, as for :func:`apply_location_terms`.
    portfolio : Portfolio
        The exposure the losses were computed on.
    coverages : sequence of int, default ``(1, 2, 3, 4)``
        Coverages participating in the site waterfall.

    Returns
    -------
    pandas.DataFrame
        One row per coverage present in ``ground_up``, with columns
        ``coverage``, ``ground_up``, ``after_deductible``, ``after_limit`` and
        ``gross``, each a portfolio total. ``gross`` includes the pro-rated
        site terms, so it can be below ``after_limit``.

    Examples
    --------
    >>> import numpy as np
    >>> from natcat.exposure import Portfolio
    >>> portfolio = Portfolio.from_records(
    ...     LocNumber=[1], Latitude=[30.0], Longitude=[-85.0],
    ...     BuildingTIV=[1_000_000.0], LocDed1Building=[25_000.0],
    ... )
    >>> terms_waterfall({1: np.array([100_000.0])}, portfolio)
       coverage  ground_up  after_deductible  after_limit    gross
    0         1   100000.0           75000.0      75000.0  75000.0
    """
    order = _coverage_order(ground_up, coverages)
    values, after_deductible, after_limit, gross = _stages(ground_up, portfolio, order)
    rows = [
        {
            "coverage": int(coverage),
            "ground_up": float(values[int(coverage)].sum()),
            "after_deductible": float(after_deductible[int(coverage)].sum()),
            "after_limit": float(after_limit[int(coverage)].sum()),
            "gross": float(gross[int(coverage)].sum()),
        }
        for coverage in sorted(int(key) for key in ground_up)
    ]
    return pd.DataFrame(
        rows, columns=["coverage", "ground_up", "after_deductible", "after_limit", "gross"]
    )
