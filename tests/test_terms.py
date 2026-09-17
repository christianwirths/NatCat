"""Tests for natcat.financial.terms.

Small hand-built OED portfolios, so every expected gross loss below can be
checked with a pencil. No data files, no network.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from natcat.exposure import Coverage, Portfolio
from natcat.financial import apply_location_terms, has_terms, terms_waterfall

BUILDING = int(Coverage.BUILDING)
CONTENTS = int(Coverage.CONTENTS)


def make_portfolio(n: int = 1, **columns) -> Portfolio:
    """A portfolio of ``n`` locations with the given OED columns."""
    base = {
        "LocNumber": [str(i + 1) for i in range(n)],
        "Latitude": np.full(n, 30.0),
        "Longitude": np.full(n, -85.0),
        "BuildingTIV": np.full(n, 1_000_000.0),
        "ContentsTIV": np.full(n, 500_000.0),
    }
    base.update(columns)
    return Portfolio.from_records(**base)


def gross_of(portfolio: Portfolio, **losses) -> dict[int, np.ndarray]:
    """Apply terms to ground-up losses given as ``cov1=...``-style keywords."""
    ground_up = {
        int(name[3:]): np.atleast_1d(np.asarray(value, dtype=float))
        for name, value in losses.items()
    }
    return apply_location_terms(ground_up, portfolio)


# -- per-coverage deductibles ----------------------------------------------
def test_flat_deductible_is_subtracted():
    portfolio = make_portfolio(LocDed1Building=[50_000.0])
    gross = gross_of(portfolio, cov1=[300_000.0])
    assert gross[BUILDING].tolist() == [250_000.0]


def test_flat_deductible_floors_at_zero():
    portfolio = make_portfolio(LocDed1Building=[50_000.0])
    gross = gross_of(portfolio, cov1=[20_000.0])
    assert gross[BUILDING].tolist() == [0.0]


def test_percent_of_tiv_deductible_uses_that_coverage_tiv():
    portfolio = make_portfolio(
        LocDed1Building=[0.05],
        LocDedType1Building=[2],
        LocDed3Contents=[0.05],
        LocDedType3Contents=[2],
    )
    gross = gross_of(portfolio, cov1=[300_000.0], cov3=[100_000.0])
    # 5 % of 1,000,000 building TIV and 5 % of 500,000 contents TIV.
    assert gross[BUILDING].tolist() == [250_000.0]
    assert gross[CONTENTS].tolist() == [75_000.0]


# -- per-coverage limits ----------------------------------------------------
def test_zero_limit_means_unlimited():
    portfolio = make_portfolio(LocLimit1Building=[0.0])
    gross = gross_of(portfolio, cov1=[750_000.0])
    assert gross[BUILDING].tolist() == [750_000.0]


def test_flat_limit_caps_the_loss():
    portfolio = make_portfolio(LocLimit1Building=[200_000.0])
    gross = gross_of(portfolio, cov1=[750_000.0])
    assert gross[BUILDING].tolist() == [200_000.0]


def test_percent_of_tiv_limit_caps_the_loss():
    portfolio = make_portfolio(LocLimit1Building=[0.25], LocLimitType1Building=[2])
    gross = gross_of(portfolio, cov1=[750_000.0])
    assert gross[BUILDING].tolist() == [250_000.0]


def test_deductible_applies_before_the_limit():
    portfolio = make_portfolio(LocDed1Building=[100_000.0], LocLimit1Building=[500_000.0])
    gross = gross_of(portfolio, cov1=[750_000.0])
    assert gross[BUILDING].tolist() == [500_000.0]


# -- site terms -------------------------------------------------------------
def test_site_deductible_pro_rates_and_stays_additive():
    portfolio = make_portfolio(LocDed6All=[60_000.0])
    gross = gross_of(portfolio, cov1=[300_000.0], cov3=[100_000.0])
    # 400,000 net less a 60,000 site deductible = 340,000, split 3:1.
    assert gross[BUILDING] == pytest.approx([255_000.0])
    assert gross[CONTENTS] == pytest.approx([85_000.0])
    total = gross[BUILDING] + gross[CONTENTS]
    assert total == pytest.approx([340_000.0])


def test_site_deductible_as_percent_of_total_tiv():
    portfolio = make_portfolio(LocDed6All=[0.1], LocDedType6All=[2])
    gross = gross_of(portfolio, cov1=[200_000.0], cov3=[200_000.0])
    # 10 % of the 1,500,000 combined TIV = 150,000 off 400,000, split evenly.
    assert gross[BUILDING] == pytest.approx([125_000.0])
    assert gross[CONTENTS] == pytest.approx([125_000.0])


def test_site_deductible_can_wipe_out_the_loss():
    portfolio = make_portfolio(LocDed6All=[500_000.0])
    gross = gross_of(portfolio, cov1=[300_000.0], cov3=[100_000.0])
    assert gross[BUILDING].tolist() == [0.0]
    assert gross[CONTENTS].tolist() == [0.0]


def test_site_limit_caps_and_pro_rates():
    portfolio = make_portfolio(LocLimit6All=[200_000.0])
    gross = gross_of(portfolio, cov1=[300_000.0], cov3=[100_000.0])
    assert gross[BUILDING] == pytest.approx([150_000.0])
    assert gross[CONTENTS] == pytest.approx([50_000.0])


def test_site_limit_as_percent_of_total_tiv():
    portfolio = make_portfolio(LocLimit6All=[0.2], LocLimitType6All=[2])
    gross = gross_of(portfolio, cov1=[600_000.0], cov3=[200_000.0])
    # 20 % of 1,500,000 = 300,000, split 3:1.
    assert gross[BUILDING] == pytest.approx([225_000.0])
    assert gross[CONTENTS] == pytest.approx([75_000.0])


def test_zero_site_limit_means_unlimited():
    portfolio = make_portfolio(LocLimit6All=[0.0])
    gross = gross_of(portfolio, cov1=[900_000.0])
    assert gross[BUILDING].tolist() == [900_000.0]


def test_combined_coverage_and_site_terms():
    portfolio = make_portfolio(
        LocDed1Building=[50_000.0],
        LocLimit1Building=[200_000.0],
        LocDed3Contents=[10_000.0],
        LocDed6All=[60_000.0],
        LocLimit6All=[150_000.0],
    )
    gross = gross_of(portfolio, cov1=[400_000.0], cov3=[110_000.0])
    # Building: 400,000 - 50,000 = 350,000, capped at 200,000.
    # Contents: 110,000 - 10,000 = 100,000. Site net 300,000.
    # Site: 300,000 - 60,000 = 240,000, capped at 150,000; split 2:1.
    assert gross[BUILDING] == pytest.approx([100_000.0])
    assert gross[CONTENTS] == pytest.approx([50_000.0])


def test_terms_are_applied_per_location():
    portfolio = make_portfolio(
        2, LocDed1Building=[50_000.0, 0.0], LocLimit1Building=[0.0, 80_000.0]
    )
    gross = gross_of(portfolio, cov1=[300_000.0, 300_000.0])
    assert gross[BUILDING] == pytest.approx([250_000.0, 80_000.0])


# -- unsupported and invalid type codes ------------------------------------
def test_percent_of_loss_deductible_raises_naming_the_location():
    portfolio = make_portfolio(
        3,
        LocDed1Building=[0.0, 0.1, 0.0],
        LocDedType1Building=[0, 1, 0],
    )
    with pytest.raises(NotImplementedError) as excinfo:
        gross_of(portfolio, cov1=[1.0, 1.0, 1.0])
    message = str(excinfo.value)
    assert "LocDedType1Building" in message
    assert "'2'" in message
    assert "'1'" not in message


def test_percent_of_loss_limit_raises():
    portfolio = make_portfolio(LocLimit6All=[0.5], LocLimitType6All=[1])
    with pytest.raises(NotImplementedError, match="LocLimitType6All"):
        gross_of(portfolio, cov1=[1.0])


def test_zero_amount_percent_of_loss_is_ignored():
    portfolio = make_portfolio(LocDed1Building=[0.0], LocDedType1Building=[1])
    gross = gross_of(portfolio, cov1=[100.0])
    assert gross[BUILDING].tolist() == [100.0]


def test_unknown_type_code_raises_value_error():
    portfolio = make_portfolio(LocDed1Building=[1000.0], LocDedType1Building=[7])
    with pytest.raises(ValueError, match="LocDedType1Building"):
        gross_of(portfolio, cov1=[1.0])


# -- no terms ---------------------------------------------------------------
def test_no_terms_returns_ground_up_unchanged():
    portfolio = make_portfolio(3)
    ground_up = {BUILDING: np.array([1.0, 2.0, 3.0]), CONTENTS: np.array([4.0, 5.0, 6.0])}
    gross = apply_location_terms(ground_up, portfolio)
    for coverage, values in ground_up.items():
        assert gross[coverage] == pytest.approx(values)


def test_has_terms_is_false_without_terms():
    assert has_terms(make_portfolio(3)) is False


@pytest.mark.parametrize(
    "column", ["LocDed1Building", "LocLimit3Contents", "LocDed6All", "LocLimit6All"]
)
def test_has_terms_is_true_with_any_term(column):
    assert has_terms(make_portfolio(1, **{column: [10.0]})) is True


# -- coverage bookkeeping ---------------------------------------------------
def test_missing_coverage_keys_are_absent_from_the_result():
    portfolio = make_portfolio(LocDed6All=[10_000.0])
    gross = apply_location_terms({BUILDING: np.array([100_000.0])}, portfolio)
    assert set(gross) == {BUILDING}
    assert gross[BUILDING] == pytest.approx([90_000.0])


def test_missing_coverages_do_not_contribute_to_the_site_sum():
    """A coverage absent from ``ground_up`` must not feed the site waterfall.

    The site deductible is taken off the *sum* of the capped coverage losses,
    so adding a contents loss changes what the building loss gets back. Run it
    both ways: with the contents key absent the building result must be the one
    computed from the building loss alone.
    """
    portfolio = make_portfolio(LocDed6All=[50_000.0])

    only_building = apply_location_terms({BUILDING: np.array([100_000.0])}, portfolio)
    # 100,000 site sum - 50,000 site deductible, all of it the building share.
    assert only_building[BUILDING] == pytest.approx([50_000.0])

    with_contents = apply_location_terms(
        {BUILDING: np.array([100_000.0]), CONTENTS: np.array([100_000.0])}, portfolio
    )
    # 200,000 site sum - 50,000 deductible = 150,000, pro-rated 50/50.
    assert with_contents[BUILDING] == pytest.approx([75_000.0])
    assert with_contents[CONTENTS] == pytest.approx([75_000.0])
    assert with_contents[BUILDING] > only_building[BUILDING]


def test_site_coverage_may_not_be_requested():
    portfolio = make_portfolio()
    with pytest.raises(ValueError, match="site-level"):
        apply_location_terms({BUILDING: np.array([1.0])}, portfolio, coverages=(1, 6))


def test_unexpected_coverage_key_raises():
    portfolio = make_portfolio()
    with pytest.raises(ValueError, match="not in"):
        apply_location_terms({BUILDING: np.array([1.0])}, portfolio, coverages=(3,))


def test_wrong_length_ground_up_raises():
    portfolio = make_portfolio(2)
    with pytest.raises(ValueError, match="location"):
        apply_location_terms({BUILDING: np.array([1.0])}, portfolio)


def test_empty_ground_up_returns_empty():
    assert apply_location_terms({}, make_portfolio(2)) == {}


# -- properties -------------------------------------------------------------
def test_gross_never_exceeds_ground_up():
    rng = np.random.default_rng(20260917)
    n = 200
    building_tiv = rng.uniform(1e5, 1e7, n)
    contents_tiv = building_tiv * rng.uniform(0.1, 0.8, n)
    portfolio = make_portfolio(
        n,
        BuildingTIV=building_tiv,
        ContentsTIV=contents_tiv,
        LocDed1Building=rng.choice([0.0, 25_000.0, 0.02], n),
        LocDedType1Building=rng.choice([0, 2], n),
        LocLimit1Building=rng.choice([0.0, 500_000.0, 0.4], n),
        LocLimitType1Building=rng.choice([0, 2], n),
        LocDed3Contents=rng.choice([0.0, 10_000.0], n),
        LocLimit3Contents=rng.choice([0.0, 250_000.0], n),
        LocDed6All=rng.choice([0.0, 100_000.0, 0.01], n),
        LocDedType6All=rng.choice([0, 2], n),
        LocLimit6All=rng.choice([0.0, 2_000_000.0], n),
    )
    ground_up = {
        BUILDING: building_tiv * rng.uniform(0.0, 1.0, n),
        CONTENTS: contents_tiv * rng.uniform(0.0, 1.0, n),
    }
    gross = apply_location_terms(ground_up, portfolio)
    for coverage, values in ground_up.items():
        assert np.all(gross[coverage] >= 0.0)
        assert np.all(gross[coverage] <= values + 1e-9)
    total_gross = gross[BUILDING] + gross[CONTENTS]
    total_ground_up = ground_up[BUILDING] + ground_up[CONTENTS]
    assert np.all(total_gross <= total_ground_up + 1e-9)


def test_site_result_equals_the_sum_of_the_pro_rated_coverages():
    portfolio = make_portfolio(
        2,
        LocDed1Building=[20_000.0, 0.0],
        LocDed6All=[50_000.0, 100_000.0],
        LocLimit6All=[180_000.0, 0.0],
    )
    ground_up = {
        BUILDING: np.array([300_000.0, 50_000.0]),
        CONTENTS: np.array([80_000.0, 90_000.0]),
    }
    gross = apply_location_terms(ground_up, portfolio)
    net = np.maximum(ground_up[BUILDING] - np.array([20_000.0, 0.0]), 0.0) + ground_up[CONTENTS]
    site = np.maximum(net - np.array([50_000.0, 100_000.0]), 0.0)
    site[0] = min(site[0], 180_000.0)
    assert gross[BUILDING] + gross[CONTENTS] == pytest.approx(site)


# -- waterfall --------------------------------------------------------------
def test_waterfall_totals_are_consistent():
    portfolio = make_portfolio(
        2,
        LocDed1Building=[50_000.0, 50_000.0],
        LocLimit1Building=[200_000.0, 0.0],
        LocDed6All=[25_000.0, 0.0],
    )
    ground_up = {
        BUILDING: np.array([400_000.0, 150_000.0]),
        CONTENTS: np.array([60_000.0, 40_000.0]),
    }
    table = terms_waterfall(ground_up, portfolio)
    assert isinstance(table, pd.DataFrame)
    assert list(table.columns) == [
        "coverage",
        "ground_up",
        "after_deductible",
        "after_limit",
        "gross",
    ]
    assert table["coverage"].tolist() == [BUILDING, CONTENTS]

    gross = apply_location_terms(ground_up, portfolio)
    for _, row in table.iterrows():
        coverage = int(row["coverage"])
        assert row["ground_up"] == pytest.approx(ground_up[coverage].sum())
        assert row["gross"] == pytest.approx(gross[coverage].sum())
        assert row["after_limit"] <= row["after_deductible"] <= row["ground_up"]
        assert row["gross"] <= row["after_limit"] + 1e-9


def test_waterfall_without_terms_repeats_the_ground_up():
    portfolio = make_portfolio(2)
    ground_up = {BUILDING: np.array([10.0, 20.0])}
    row = terms_waterfall(ground_up, portfolio).iloc[0]
    assert row["ground_up"] == row["after_deductible"] == row["after_limit"] == row["gross"] == 30.0
