"""Tests for natcat.vulnerability.datacentre.

Hand-built single-location portfolios wherever a number has to be checkable with
a pencil: the downtime model is a piecewise-constant integral, so every expected
value below can be read off the breakpoints. No data files, no network.
"""

from __future__ import annotations

import copy
import logging

import numpy as np
import pandas as pd
import pytest

from natcat.exposure import Coverage, Portfolio
from natcat.vulnerability import CurveLibrary, DataCentreModel, DataCentreParams
from natcat.vulnerability.datacentre import (
    DAYS_PER_YEAR,
    ComponentDamage,
    GridOutage,
    TierDefaults,
)
from natcat.vulnerability.uncertainty import UncertaintyConfig

BUILDING = int(Coverage.BUILDING)
OTHER = int(Coverage.OTHER)
CONTENTS = int(Coverage.CONTENTS)
BI = int(Coverage.BI)


@pytest.fixture(scope="module")
def library() -> CurveLibrary:
    """The packaged curve library, including the data-centre parameters."""
    return CurveLibrary.load()


@pytest.fixture(scope="module")
def model(library: CurveLibrary) -> DataCentreModel:
    """A deterministic data-centre model on the packaged library."""
    return DataCentreModel(library)


def make_portfolio(n: int = 1, **columns) -> Portfolio:
    """A data-centre portfolio of ``n`` locations with the given OED columns."""
    base = {
        "LocNumber": [str(i + 1) for i in range(n)],
        "Latitude": np.full(n, 30.0),
        "Longitude": np.full(n, -85.0),
        "OccupancyCode": np.full(n, 2306),
        "BuildingTIV": np.full(n, 10_000_000.0),
        "ContentsTIV": np.full(n, 20_000_000.0),
        "BITIV": np.full(n, 3_650_000.0),
    }
    base.update(columns)
    return Portfolio.from_records(**base)


def params_with(**overrides) -> DataCentreParams:
    """The packaged parameter set with some groups overridden."""
    spec = copy.deepcopy(CurveLibrary.load().extra["datacentre"])
    for group, values in overrides.items():
        spec[group].update(values)
    return DataCentreParams.from_mapping(spec)


def zero_damage(n: int = 1) -> ComponentDamage:
    """Undamaged components: the downtime is then purely a power story."""
    return ComponentDamage(*(np.zeros(n) for _ in range(6)))


# -- 3.1 the YAML skeleton -------------------------------------------------
def test_library_carries_the_datacentre_block(library: CurveLibrary):
    assert "datacentre" in library.extra
    block = library.extra["datacentre"]
    expected = {
        "version",
        "value_split",
        "it_contents",
        "grid",
        "restoration",
        "failure_thresholds",
        "onsite",
        "tier_defaults",
    }
    assert expected <= set(block)


@pytest.mark.parametrize(
    "group", ["value_split", "it_contents", "grid", "restoration", "failure_thresholds", "onsite"]
)
def test_every_parameter_group_carries_provenance(library: CurveLibrary, group: str):
    block = library.extra["datacentre"][group]
    assert block["source"]
    assert block["notes"]
    assert block["confidence"]


def test_all_parameters_load_from_the_library(library: CurveLibrary):
    params = DataCentreParams.from_library(library)
    assert (params.value_split.envelope, params.value_split.mande) == (0.55, 0.45)
    assert params.value_split.other_is_mande is True
    assert (params.it_contents.a, params.it_contents.b, params.it_contents.cap) == (1.6, 1.05, 0.85)
    assert (params.grid.t_max, params.grid.k, params.grid.v50) == (30.0, 0.047, 105.0)
    assert params.grid.threshold_kt == 34.0
    assert (params.restoration.envelope.base, params.restoration.envelope.span) == (2.0, 200.0)
    assert params.restoration.mande.gamma == 0.7
    assert params.restoration.it.span == 180.0
    assert params.failure_thresholds.d_me_fail == 0.45
    assert params.failure_thresholds.d_it_fail == 0.7
    assert params.failure_thresholds.d_env_fail == 0.3
    assert params.onsite.switch_days == 0.17
    assert params.onsite.resupply_days == 3.0
    assert params.onsite.v_noresupply_kt == 64.0
    assert set(params.tier_defaults.by_tier) == {1, 2, 3, 4}
    assert params.tier_defaults.unknown == TierDefaults("diesel", 0.9, 36.0)


def test_the_value_split_is_the_only_placeholder_left(library: CurveLibrary):
    """WP6 sourced every data-centre parameter except the shell/M&E capex split."""
    block = library.extra["datacentre"]
    unsourced = [
        name
        for name, group in block.items()
        if isinstance(group, dict) and "TODO" in str(group.get("source", ""))
    ]
    assert unsourced == ["value_split"]
    assert block["value_split"]["confidence"] == "placeholder"
    # The parameter *set* version says 1.0, but a group inside it is a guess, so
    # the set as a whole is a placeholder and names the group responsible.
    params = DataCentreParams.from_library(library)
    assert params.version == "1.0"
    assert params.placeholder_groups == ("value_split",)
    assert params.is_placeholder


def test_a_placeholder_group_is_warned_about(library: CurveLibrary, caplog):
    with caplog.at_level(logging.WARNING, logger="natcat.vulnerability.datacentre"):
        DataCentreModel(library)
    assert "value_split" in caplog.text
    assert "placeholder" in caplog.text


def test_a_group_marked_placeholder_by_confidence_alone_still_counts():
    """Either signal is enough: a `TODO` source, or a `confidence: placeholder` tag."""
    spec = copy.deepcopy(CurveLibrary.load().extra["datacentre"])
    spec["value_split"]["source"] = "a real cost consultancy, 2026"
    spec["value_split"]["confidence"] = "placeholder"
    assert DataCentreParams.from_mapping(spec).placeholder_groups == ("value_split",)

    spec["value_split"]["confidence"] = "medium"
    assert DataCentreParams.from_mapping(spec).placeholder_groups == ()
    assert not DataCentreParams.from_mapping(spec).is_placeholder

    spec["onsite"]["source"] = "TODO-from-research: nothing found"
    assert DataCentreParams.from_mapping(spec).placeholder_groups == ("onsite",)


def test_it_contents_block_matches_the_derived_curve(library: CurveLibrary):
    curve = library.get_by_id("wtc.contents.DC.it")
    params = DataCentreParams.from_library(library).it_contents
    assert (params.a, params.b, params.cap) == (
        curve.params["a"],
        curve.params["b"],
        curve.params["cap"],
    )


def test_missing_datacentre_block_raises(library: CurveLibrary):
    bare = CurveLibrary(library.curves, library.modifiers, version="bare")
    with pytest.raises(KeyError, match="datacentre"):
        DataCentreParams.from_library(bare)


def test_missing_group_raises():
    spec = copy.deepcopy(CurveLibrary.load().extra["datacentre"])
    del spec["grid"]
    with pytest.raises(KeyError, match="grid"):
        DataCentreParams.from_mapping(spec)


def test_missing_parameter_inside_a_group_raises():
    spec = copy.deepcopy(CurveLibrary.load().extra["datacentre"])
    del spec["grid"]["k"]
    with pytest.raises(KeyError, match="'k'"):
        DataCentreParams.from_mapping(spec)


# -- 3.2 tier defaults ------------------------------------------------------
def test_tier_defaults_fill_blank_columns(model: DataCentreModel):
    portfolio = make_portfolio(5, NatCatTier=[1.0, 2.0, 3.0, 4.0, np.nan])
    attributes = model.resolve_attributes(portfolio)
    # The Uptime Topology standard makes an engine generator mandatory at every
    # tier, so even Tier I has diesel, derated rather than absent.
    assert attributes["power_type"].tolist() == [
        "diesel",
        "diesel",
        "diesel",
        "diesel",
        "diesel",
    ]
    assert attributes["capacity_frac"].tolist() == [0.7, 1.0, 1.0, 1.0, 0.9]
    assert attributes["fuel_hours"].tolist() == [12.0, 24.0, 48.0, 72.0, 36.0]


def test_stated_attributes_win_over_tier_defaults(model: DataCentreModel):
    portfolio = make_portfolio(
        2,
        NatCatTier=[2.0, 2.0],
        NatCatOnsitePowerType=["gas_turbine", None],
        NatCatFuelHours=[np.nan, 240.0],
    )
    attributes = model.resolve_attributes(portfolio)
    assert attributes["power_type"].tolist() == ["gas_turbine", "diesel"]
    # Each column is filled independently: stated fuel, tier-default capacity.
    assert attributes["fuel_hours"].tolist() == [24.0, 240.0]
    assert attributes["capacity_frac"].tolist() == [1.0, 1.0]


def test_resolve_attributes_honours_the_mask(model: DataCentreModel):
    portfolio = make_portfolio(3, NatCatTier=[1.0, 4.0, 3.0])
    attributes = model.resolve_attributes(portfolio, np.array([False, True, False]))
    assert attributes["fuel_hours"].tolist() == [72.0]


# -- 3.3 components ---------------------------------------------------------
def test_components_are_zero_at_zero_wind(model: DataCentreModel):
    portfolio = make_portfolio(2, NatCatTier=[2.0, 4.0])
    damage = model.components(np.zeros(2), portfolio)
    assert damage.dr_env.tolist() == [0.0, 0.0]
    assert damage.dr_me.tolist() == [0.0, 0.0]
    assert damage.dr_it.tolist() == [0.0, 0.0]


def test_components_are_monotone_in_wind(model: DataCentreModel):
    winds = np.arange(30.0, 200.0, 5.0)
    portfolio = make_portfolio(winds.size, NatCatTier=np.full(winds.size, 3.0))
    damage = model.components(winds, portfolio)
    for ratios in (damage.dr_env, damage.dr_me, damage.dr_it):
        assert np.all(np.diff(ratios) >= -1e-12)
        assert np.all((ratios >= 0.0) & (ratios <= 1.0))


def test_me_yard_is_the_weak_component(model: DataCentreModel):
    portfolio = make_portfolio(1, NatCatTier=[3.0])
    damage = model.components(np.array([120.0]), portfolio)
    assert damage.dr_me[0] > damage.dr_env[0]


def test_tier_modifier_reaches_the_me_yard(model: DataCentreModel):
    portfolio = make_portfolio(2, NatCatTier=[1.0, 4.0])
    damage = model.components(np.full(2, 110.0), portfolio)
    assert damage.dr_me[0] > damage.dr_me[1]
    assert damage.dr_env[0] == pytest.approx(damage.dr_env[1])


def test_value_split_uses_other_tiv_when_present(model: DataCentreModel):
    portfolio = make_portfolio(1, BuildingTIV=[1e7], OtherTIV=[4e6])
    damage = model.components(np.array([120.0]), portfolio)
    assert damage.value_env.tolist() == [1e7]
    assert damage.value_me.tolist() == [4e6]


def test_value_split_falls_back_to_fractions_without_other_tiv(model: DataCentreModel):
    portfolio = make_portfolio(1, BuildingTIV=[1e7])
    damage = model.components(np.array([120.0]), portfolio)
    assert damage.value_env.tolist() == [5.5e6]
    assert damage.value_me.tolist() == [4.5e6]
    assert damage.value_env[0] + damage.value_me[0] == pytest.approx(1e7)


def test_value_split_flag_can_be_switched_off(library: CurveLibrary):
    """The flag says how BuildingTIV is read; OtherTIV is yard value either way.

    With the flag off, ``BuildingTIV`` is taken to include the M&E plant and is
    split by the fractions, and the reported ``OtherTIV`` is *added* as yard
    value rather than dropping out of the loss entirely.
    """
    params = params_with(value_split={"other_is_mande": False})
    model = DataCentreModel(library, params=params)
    portfolio = make_portfolio(1, BuildingTIV=[1e7], OtherTIV=[4e6])
    losses, damage, _ = model.coverage_losses_detailed(np.array([120.0]), portfolio)

    assert damage.value_env.tolist() == [5.5e6]
    assert damage.value_me.tolist() == [4.5e6 + 4e6]
    # OtherTIV is still booked to coverage 2, at the yard damage ratio.
    assert losses[OTHER][0] > 0.0
    assert losses[OTHER][0] == pytest.approx(4e6 * damage.dr_me[0])
    assert losses[BUILDING][0] == pytest.approx(5.5e6 * damage.dr_env[0] + 4.5e6 * damage.dr_me[0])


def test_other_tiv_is_never_lost_whichever_way_the_flag_points(library: CurveLibrary):
    """Total damaged value must not depend on a bookkeeping flag -- only its split."""
    portfolio = make_portfolio(1, BuildingTIV=[1e7], OtherTIV=[4e6])
    winds = np.array([130.0])
    on = DataCentreModel(library, params=params_with(value_split={"other_is_mande": True}))
    off = DataCentreModel(library, params=params_with(value_split={"other_is_mande": False}))

    for model in (on, off):
        losses, damage, _ = model.coverage_losses_detailed(winds, portfolio)
        assert losses[OTHER][0] == pytest.approx(4e6 * damage.dr_me[0])
        assert losses[BUILDING][0] + losses[OTHER][0] == pytest.approx(
            damage.value_env[0] * damage.dr_env[0] + damage.value_me[0] * damage.dr_me[0]
        )
    # With the flag on, BuildingTIV is the shell alone, so the exposed value is
    # larger: 1e7 of envelope against 5.5e6, and 4e6 of yard against 8.5e6.
    on_damage = on.components(winds, portfolio)
    off_damage = off.components(winds, portfolio)
    assert on_damage.value_env[0] > off_damage.value_env[0]
    assert on_damage.value_me[0] < off_damage.value_me[0]


# -- 3.4 downtime -----------------------------------------------------------
def test_no_wind_means_no_lost_days(model: DataCentreModel):
    portfolio = make_portfolio(1, NatCatTier=[3.0])
    downtime = model.downtime(zero_damage(), np.array([20.0]), portfolio)
    assert downtime.bi_days.tolist() == [0.0]
    assert downtime.availability_days_lost is downtime.bi_days


def test_grid_outage_is_exactly_zero_below_the_threshold(model: DataCentreModel):
    """Without the threshold the logistic books spurious hours across the whole footprint."""
    grid = model.params.grid
    assert grid.threshold_kt == 34.0
    assert grid.days(np.array([0.0, 10.0, 33.9])).tolist() == [0.0, 0.0, 0.0]

    bare = GridOutage(grid.t_max, grid.k, grid.v50)
    assert float(bare.days(0.0)) > 0.1, "the bare logistic has a non-zero floor"
    assert float(bare.days(20.0)) > float(bare.days(0.0))


def test_grid_outage_rises_smoothly_above_the_threshold(model: DataCentreModel):
    grid = model.params.grid
    onset = float(grid.days(grid.threshold_kt))
    assert 0.0 < onset < 1.5, "the step at onset is about a day, not a cliff"
    winds = np.arange(grid.threshold_kt, 160.0, 1.0)
    days = grid.days(winds)
    assert np.all(np.diff(days) > 0.0)
    assert days[-1] < grid.t_max


def test_grid_block_without_a_threshold_still_loads():
    """`threshold_kt` is optional, so a parameter block written before it keeps working."""
    grid = GridOutage.from_mapping({"T_max": 20.0, "k": 0.06, "v50": 100.0})
    assert grid.threshold_kt == 0.0
    assert float(grid.days(0.0)) > 0.0


def test_analytic_single_location_case(library: CurveLibrary):
    """T_grid = 10 d, two days of fuel, no resupply, undamaged: 8 days lost.

    The grid logistic is centred on 100 kt with a maximum of 20 days, so at
    100 kt exactly it returns half of that. The site runs on fuel over
    ``[0, 2]`` and on the utility from day 10, leaving the eight days between.

    Unchanged by the two WP6 model-form fixes: 100 kt is well above the 34 kt
    grid threshold, and an undamaged yard has ``S_me = 1`` at every time, so
    making ``S_me`` time-dependent cannot move it.
    """
    params = params_with(
        grid={"T_max": 20.0, "k": 0.06, "v50": 100.0},
        onsite={"switch_days": 0.0, "resupply_days": 5.0, "v_noresupply_kt": 90.0},
    )
    portfolio = make_portfolio(
        1,
        NatCatTier=[3.0],
        NatCatOnsitePowerType=["diesel"],
        NatCatOnsiteCapacityFrac=[1.0],
        NatCatFuelHours=[48.0],
        BIPOI=[365.0],
        BIWaitingPeriod=[0.0],
    )
    model = DataCentreModel(library, params=params)
    downtime = model.downtime(zero_damage(), np.array([100.0]), portfolio)
    assert downtime.t_grid[0] == pytest.approx(10.0)
    assert downtime.t_fuel[0] == pytest.approx(2.0)
    assert downtime.bi_days[0] == pytest.approx(8.0)


def test_resupply_extends_the_run_below_the_wind_threshold(library: CurveLibrary):
    params = params_with(
        grid={"T_max": 20.0, "k": 0.06, "v50": 100.0},
        onsite={"switch_days": 0.0, "resupply_days": 5.0, "v_noresupply_kt": 110.0},
    )
    portfolio = make_portfolio(
        1,
        NatCatOnsitePowerType=["diesel"],
        NatCatOnsiteCapacityFrac=[1.0],
        NatCatFuelHours=[48.0],
    )
    model = DataCentreModel(library, params=params)
    downtime = model.downtime(zero_damage(), np.array([100.0]), portfolio)
    assert downtime.t_fuel[0] == pytest.approx(7.0)
    assert downtime.bi_days[0] == pytest.approx(3.0)


def test_an_empty_tank_gets_no_resupply_grant(library: CurveLibrary):
    """A diesel site with zero fuel hours is as dark as one with no plant at all.

    Regression: the resupply grant used to be added to every diesel location
    below ``v_noresupply_kt``, so a site reporting ``NatCatFuelHours = 0`` ran
    three days on an empty tank. The grant is conditional on there being fuel to
    resupply, so row 0 (empty diesel) must now match row 1 (no standby plant),
    while row 2 (12 h in the tank) still gets its three extra days.
    """
    params = params_with(grid={"T_max": 20.0, "k": 0.06, "v50": 100.0})
    portfolio = make_portfolio(
        3,
        NatCatOnsitePowerType=["diesel", "none", "diesel"],
        NatCatOnsiteCapacityFrac=[1.0, 1.0, 1.0],
        NatCatFuelHours=[0.0, 0.0, 12.0],
    )
    model = DataCentreModel(library, params=params)
    # 55 kt is below v_noresupply_kt = 64 kt, so the grant would otherwise apply.
    downtime = model.downtime(zero_damage(3), np.full(3, 55.0), portfolio)

    assert downtime.t_fuel[0] == 0.0
    assert downtime.bi_days[0] == pytest.approx(downtime.bi_days[1])
    assert downtime.bi_days[0] == pytest.approx(downtime.t_grid[0])
    # 12 h of autonomy plus the 3-day resupply grant, and the site stays up.
    assert downtime.t_fuel[2] == pytest.approx(0.5 + model.params.onsite.resupply_days)
    assert downtime.bi_days[2] == pytest.approx(model.params.onsite.switch_days)
    assert downtime.bi_days[2] < downtime.bi_days[0]


def test_gas_turbine_never_runs_dry_while_diesel_does(library: CurveLibrary):
    params = params_with(grid={"T_max": 20.0, "k": 0.06, "v50": 100.0})
    portfolio = make_portfolio(
        2,
        NatCatTier=[4.0, 2.0],
        NatCatOnsitePowerType=["gas_turbine", "diesel"],
        NatCatOnsiteCapacityFrac=[1.0, 1.0],
    )
    model = DataCentreModel(library, params=params)
    downtime = model.downtime(zero_damage(2), np.full(2, 130.0), portfolio)
    assert np.isinf(downtime.t_fuel[0])
    assert downtime.t_fuel[1] == pytest.approx(1.0)
    # The turbine site loses only the four-hour IT recovery after the transfer.
    assert downtime.bi_days[0] == pytest.approx(model.params.onsite.switch_days)
    assert downtime.bi_days[1] > downtime.bi_days[0]


def test_a_site_without_on_site_power_is_out_for_the_whole_outage(library: CurveLibrary):
    params = params_with(grid={"T_max": 20.0, "k": 0.06, "v50": 100.0})
    portfolio = make_portfolio(1, NatCatOnsitePowerType=["none"])
    downtime = DataCentreModel(library, params=params).downtime(
        zero_damage(), np.array([100.0]), portfolio
    )
    assert downtime.t_fuel[0] == 0.0
    assert downtime.bi_days[0] == pytest.approx(10.0)


def test_lost_days_are_capped_by_the_indemnity_period(library: CurveLibrary):
    params = params_with(grid={"T_max": 20.0, "k": 0.06, "v50": 100.0})
    portfolio = make_portfolio(1, NatCatOnsitePowerType=["none"], BIPOI=[3.0])
    downtime = DataCentreModel(library, params=params).downtime(
        zero_damage(), np.array([100.0]), portfolio
    )
    assert downtime.bi_days[0] == pytest.approx(3.0)


def test_waiting_period_reduces_lost_days(library: CurveLibrary):
    params = params_with(grid={"T_max": 20.0, "k": 0.06, "v50": 100.0})
    portfolio = make_portfolio(
        2,
        NatCatOnsitePowerType=["none", "none"],
        BIPOI=[10.0, 10.0],
        BIWaitingPeriod=[0.0, 2.0],
    )
    downtime = DataCentreModel(library, params=params).downtime(
        zero_damage(2), np.full(2, 100.0), portfolio
    )
    assert downtime.bi_days[0] == pytest.approx(10.0)
    assert downtime.bi_days[1] == pytest.approx(8.0)


def test_component_damage_adds_days_beyond_the_grid_outage(model: DataCentreModel):
    portfolio = make_portfolio(1, NatCatTier=[3.0], NatCatOnsitePowerType=["gas_turbine"])
    winds = np.array([150.0])
    damaged = model.components(winds, portfolio)
    intact = model.downtime(zero_damage(), winds, portfolio).bi_days[0]
    hurt = model.downtime(damaged, winds, portfolio).bi_days[0]
    # An undamaged turbine site only loses the transfer window.
    assert intact == pytest.approx(model.params.onsite.switch_days)
    assert hurt > intact


def wrecked_me_yard(n: int = 1) -> ComponentDamage:
    """M&E yard destroyed, envelope and IT untouched."""
    return ComponentDamage(
        dr_env=np.zeros(n),
        dr_me=np.ones(n),
        dr_it=np.zeros(n),
        value_env=np.zeros(n),
        value_me=np.zeros(n),
        value_it=np.zeros(n),
    )


def test_me_repair_brings_the_on_site_power_back(library: CurveLibrary):
    """A wrecked yard repaired at T_me carries the load again from T_me on.

    The site has an unlimited fuel supply and a 50-day utility outage, so the
    only thing standing between it and availability is the state of the yard.
    Repairing it at day 10 must save the 40 days between.
    """
    common = {
        "grid": {"T_max": 100.0, "k": 0.06, "v50": 100.0},
        "onsite": {"switch_days": 0.0},
    }
    repaired = params_with(
        **common, restoration={"mande": {"base": 10.0, "span": 0.0, "gamma": 1.0}}
    )
    never = params_with(**common, restoration={"mande": {"base": 1e6, "span": 0.0, "gamma": 1.0}})
    portfolio = make_portfolio(
        1,
        NatCatOnsitePowerType=["gas_turbine"],
        NatCatOnsiteCapacityFrac=[1.0],
        BIPOI=[365.0],
    )
    winds = np.array([100.0])

    with_repair = DataCentreModel(library, params=repaired).downtime(
        wrecked_me_yard(), winds, portfolio
    )
    without_repair = DataCentreModel(library, params=never).downtime(
        wrecked_me_yard(), winds, portfolio
    )

    assert with_repair.s_me[0] == 0.0, "a destroyed yard carries none of the load"
    assert with_repair.t_me[0] == pytest.approx(10.0)
    assert with_repair.bi_days[0] == pytest.approx(10.0)
    assert without_repair.bi_days[0] == pytest.approx(50.0)
    assert with_repair.bi_days[0] < without_repair.bi_days[0]


def test_me_repair_does_not_help_a_site_that_has_run_out_of_fuel(library: CurveLibrary):
    """S_me only matters while the on-site plant can actually run."""
    params = params_with(
        grid={"T_max": 100.0, "k": 0.06, "v50": 100.0},
        onsite={"switch_days": 0.0, "resupply_days": 0.0, "v_noresupply_kt": 64.0},
        restoration={"mande": {"base": 10.0, "span": 0.0, "gamma": 1.0}},
    )
    portfolio = make_portfolio(
        1, NatCatOnsitePowerType=["diesel"], NatCatFuelHours=[24.0], NatCatOnsiteCapacityFrac=[1.0]
    )
    downtime = DataCentreModel(library, params=params).downtime(
        wrecked_me_yard(), np.array([100.0]), portfolio
    )
    assert downtime.t_fuel[0] == pytest.approx(1.0)
    assert downtime.bi_days[0] == pytest.approx(50.0)


def test_restoration_durations_are_zero_without_damage(model: DataCentreModel):
    portfolio = make_portfolio(1, NatCatTier=[3.0])
    downtime = model.downtime(zero_damage(), np.array([150.0]), portfolio)
    assert downtime.t_env[0] == 0.0
    assert downtime.t_me[0] == 0.0
    assert downtime.t_it[0] == 0.0
    assert downtime.s_me[0] == 1.0


def test_downtime_frame_has_one_row_per_location(model: DataCentreModel):
    portfolio = make_portfolio(3, NatCatTier=[1.0, 2.0, 3.0])
    frame = model.downtime(zero_damage(3), np.full(3, 120.0), portfolio).to_frame()
    assert len(frame) == 3
    assert "bi_days" in frame.columns


def test_mismatched_damage_length_raises(model: DataCentreModel):
    portfolio = make_portfolio(2)
    with pytest.raises(ValueError, match="same mask"):
        model.downtime(zero_damage(1), np.full(2, 100.0), portfolio)


def test_unknown_power_type_raises(model: DataCentreModel):
    frame = pd.DataFrame(
        {
            "LocNumber": ["1"],
            "Latitude": [30.0],
            "Longitude": [-85.0],
            "OccupancyCode": [2306],
            "BuildingTIV": [1e7],
            "NatCatOnsitePowerType": ["nuclear"],
        }
    )
    portfolio = Portfolio(frame, validate=False)
    with pytest.raises(ValueError, match="Unknown NatCatOnsitePowerType"):
        model.downtime(zero_damage(), np.array([100.0]), portfolio)


def test_bad_mask_length_raises(model: DataCentreModel):
    portfolio = make_portfolio(2)
    with pytest.raises(ValueError, match="mask must have length 2"):
        model.components(np.full(2, 100.0), portfolio, np.array([True]))


# -- availability timeline --------------------------------------------------
def worked_example_site(n: int = 1, **columns) -> Portfolio:
    """The methodology page's worked example: 40 M / 60 M / 15 M BI, Tier III diesel."""
    return make_portfolio(
        n,
        BuildingTIV=np.full(n, 40e6),
        ContentsTIV=np.full(n, 60e6),
        BITIV=np.full(n, 15e6),
        NatCatTier=np.full(n, 3.0),
        **columns,
    )


@pytest.mark.parametrize(("wind", "bi_days"), [(100.0, 22.113), (120.0, 101.974)])
def test_availability_timeline_integrates_to_the_bi_days(
    model: DataCentreModel, wind: float, bi_days: float
):
    portfolio = worked_example_site()
    winds = np.array([wind])
    damage = model.components(winds, portfolio)
    downtime = model.downtime(damage, winds, portfolio)
    timeline = model.availability_timeline(damage, winds, portfolio)

    assert timeline.days_lost[0] == pytest.approx(downtime.bi_days[0], abs=1e-12)
    assert downtime.bi_days[0] == pytest.approx(bi_days, abs=1e-3)
    # Independently of the midpoint rule: sample A(t) finely and integrate 1 - A.
    edges = timeline.breakpoints[0]
    t = np.linspace(edges[0], edges[-1], 365 * 200 + 1)
    interval = np.clip(np.searchsorted(edges, t, side="right") - 1, 0, edges.size - 2)
    lost = np.sum((1.0 - timeline.availability[0][interval][:-1]) * np.diff(t))
    assert lost == pytest.approx(downtime.bi_days[0], abs=1e-2)


def test_availability_timeline_is_the_minimum_of_its_constraints(model: DataCentreModel):
    winds = np.array([60.0, 100.0, 140.0])
    portfolio = worked_example_site(3, BIWaitingPeriod=[0.0, 2.0, 0.0], BIPOI=[365, 365, 30])
    damage = model.components(winds, portfolio)
    timeline = model.availability_timeline(damage, winds, portfolio)

    assert timeline.breakpoints.shape == (3, 9)
    assert np.all(np.diff(timeline.breakpoints, axis=1) >= 0.0)
    assert timeline.breakpoints[:, 0].tolist() == [0.0, 2.0, 0.0]
    assert timeline.breakpoints[:, -1].tolist() == [365.0, 367.0, 30.0]
    np.testing.assert_array_equal(
        timeline.availability,
        np.minimum(timeline.power, np.minimum(timeline.q_env, timeline.q_it)),
    )
    np.testing.assert_allclose(
        timeline.days_lost, model.downtime(damage, winds, portfolio).bi_days, atol=1e-12
    )


def test_availability_timeline_checks_the_mask(model: DataCentreModel):
    portfolio = make_portfolio(2)
    with pytest.raises(ValueError, match="availability_timeline"):
        model.availability_timeline(zero_damage(1), np.full(2, 100.0), portfolio)


# -- the default mask -------------------------------------------------------
def mixed_portfolio() -> Portfolio:
    """Two data centres with a warehouse between them."""
    return Portfolio.from_records(
        LocNumber=["1", "2", "3"],
        Latitude=[30.0, 30.0, 30.0],
        Longitude=[-85.0, -85.0, -85.0],
        OccupancyCode=[2306, 1150, 2306],
        BuildingTIV=[1e7, 5e6, 2e7],
        ContentsTIV=[2e7, 1e6, 3e7],
        BITIV=[1e6, 5e5, 2e6],
        NatCatTier=[3.0, np.nan, 2.0],
    )


@pytest.mark.parametrize(
    "call",
    [
        lambda m, p, w: m.components(w, p).dr_env,
        lambda m, p, w: m.resolve_attributes(p)["fuel_hours"],
        lambda m, p, w: m.coverage_losses(w, p)[BUILDING],
    ],
)
def test_the_default_mask_is_the_data_centres_not_every_row(model: DataCentreModel, call):
    """This model has nothing sensible to say about the warehouse in the middle."""
    portfolio = mixed_portfolio()
    winds = np.full(3, 130.0)
    result = call(model, portfolio, winds)
    assert result.shape == (2,)
    np.testing.assert_array_equal(result, call(model, portfolio, winds))


def test_the_default_mask_matches_an_explicit_is_datacentre(model: DataCentreModel):
    portfolio = mixed_portfolio()
    winds = np.full(3, 130.0)
    implicit = model.coverage_losses(winds, portfolio)
    explicit = model.coverage_losses(winds, portfolio, portfolio.is_datacentre)
    for coverage, values in implicit.items():
        np.testing.assert_array_equal(values, explicit[coverage])


def test_an_all_true_mask_still_forces_every_row(model: DataCentreModel):
    """A caller who really wants the warehouse modelled as a data centre can say so."""
    portfolio = mixed_portfolio()
    losses = model.coverage_losses(np.full(3, 130.0), portfolio, np.ones(3, dtype=bool))
    assert losses[BUILDING].shape == (3,)


# -- 3.5 coverage losses ----------------------------------------------------
def test_bi_loss_is_the_daily_value_times_the_lost_days(model: DataCentreModel):
    portfolio = make_portfolio(1, NatCatTier=[2.0], BITIV=[3_650_000.0])
    losses, _, downtime = model.coverage_losses_detailed(np.array([140.0]), portfolio)
    assert downtime.bi_days[0] > 0.0
    assert losses[BI][0] == pytest.approx(10_000.0 * downtime.bi_days[0])
    assert losses[BI][0] == pytest.approx(3_650_000.0 / DAYS_PER_YEAR * downtime.bi_days[0])


def test_building_loss_carries_the_me_yard_when_it_was_split_out(model: DataCentreModel):
    portfolio = make_portfolio(1, BuildingTIV=[1e7], NatCatTier=[3.0])
    losses, damage, _ = model.coverage_losses_detailed(np.array([130.0]), portfolio)
    expected = damage.value_env[0] * damage.dr_env[0] + damage.value_me[0] * damage.dr_me[0]
    assert losses[BUILDING][0] == pytest.approx(expected)
    assert losses[OTHER][0] == 0.0


def test_other_loss_carries_the_me_yard_when_other_tiv_is_given(model: DataCentreModel):
    portfolio = make_portfolio(1, BuildingTIV=[1e7], OtherTIV=[4e6], NatCatTier=[3.0])
    losses, damage, _ = model.coverage_losses_detailed(np.array([130.0]), portfolio)
    assert losses[BUILDING][0] == pytest.approx(1e7 * damage.dr_env[0])
    assert losses[OTHER][0] == pytest.approx(4e6 * damage.dr_me[0])


def test_contents_loss_is_the_it_damage(model: DataCentreModel):
    portfolio = make_portfolio(1, ContentsTIV=[2e7], NatCatTier=[3.0])
    losses, damage, _ = model.coverage_losses_detailed(np.array([150.0]), portfolio)
    assert losses[CONTENTS][0] == pytest.approx(2e7 * damage.dr_it[0])
    assert damage.dr_it[0] > 0.0


def test_losses_have_one_entry_per_masked_location(model: DataCentreModel):
    portfolio = Portfolio.from_records(
        LocNumber=["1", "2", "3"],
        Latitude=[30.0, 30.0, 30.0],
        Longitude=[-85.0, -85.0, -85.0],
        OccupancyCode=[2306, 1050, 2306],
        BuildingTIV=[1e7, 1e6, 2e7],
        BITIV=[1e6, 0.0, 2e6],
    )
    mask = portfolio.is_datacentre
    losses = model.coverage_losses(np.full(3, 130.0), portfolio, mask)
    assert sorted(losses) == [BUILDING, OTHER, CONTENTS, BI]
    for values in losses.values():
        assert values.shape == (int(mask.sum()),)


def test_losses_are_zero_for_an_empty_mask(model: DataCentreModel):
    portfolio = make_portfolio(2)
    losses = model.coverage_losses(np.full(2, 150.0), portfolio, np.zeros(2, dtype=bool))
    for values in losses.values():
        assert values.shape == (0,)


def test_coverage_losses_keeps_the_last_downtime(model: DataCentreModel):
    portfolio = make_portfolio(1, NatCatTier=[2.0])
    model.coverage_losses(np.array([140.0]), portfolio)
    assert model.last_downtime is not None
    assert len(model.last_downtime) == 1


# -- uncertainty and provenance --------------------------------------------
def test_deterministic_without_uncertainty(model: DataCentreModel):
    portfolio = make_portfolio(3, NatCatTier=[2.0, 3.0, 4.0])
    winds = np.full(3, 120.0)
    first = model.coverage_losses(winds, portfolio, uniform=np.full(3, 0.1))
    second = model.coverage_losses(winds, portfolio, uniform=np.full(3, 0.9))
    for coverage, values in first.items():
        assert np.allclose(values, second[coverage])


def test_uniform_draws_move_the_loss_when_uncertainty_is_on(library: CurveLibrary):
    sampled = DataCentreModel(library, uncertainty=UncertaintyConfig(seed=1))
    portfolio = make_portfolio(3, NatCatTier=[2.0, 3.0, 4.0])
    winds = np.full(3, 120.0)
    low = sampled.coverage_losses(winds, portfolio, uniform=np.full(3, 0.05))
    high = sampled.coverage_losses(winds, portfolio, uniform=np.full(3, 0.95))
    assert not np.allclose(low[BUILDING], high[BUILDING])
    assert np.all(high[BUILDING] > low[BUILDING])
    assert not np.allclose(low[BI], high[BI])


def test_disabled_uncertainty_stays_deterministic(library: CurveLibrary):
    sampled = DataCentreModel(library, uncertainty=UncertaintyConfig(enabled=False))
    portfolio = make_portfolio(2, NatCatTier=[2.0, 3.0])
    winds = np.full(2, 120.0)
    low = sampled.coverage_losses(winds, portfolio, uniform=np.full(2, 0.05))
    high = sampled.coverage_losses(winds, portfolio, uniform=np.full(2, 0.95))
    assert np.allclose(low[BUILDING], high[BUILDING])


def test_describe_lists_every_parameter_with_provenance(model: DataCentreModel):
    frame = model.describe()
    assert isinstance(frame, pd.DataFrame)
    assert list(frame.columns) == ["group", "parameter", "value", "source", "notes"]
    assert len(frame) > 20
    groups = set(frame["group"])
    assert {"value_split", "grid", "restoration", "onsite", "tier_defaults"} <= groups
    sourced = frame[frame["group"] != "model"]
    assert bool(sourced["source"].str.len().gt(0).all())


def test_repr_mentions_the_parameter_version(model: DataCentreModel):
    assert model.params.version in repr(model)
