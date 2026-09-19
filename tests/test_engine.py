"""Tests for natcat.loss.engine and the Portfolio path of LossCalculator.

Everything here runs on the four-point ``tiny_processed`` track from
``conftest``, so the suite stays offline. The default synthetic portfolio sits
around Panama City, 500 km from that track, where the footprint is below the
damage threshold; the portfolios below are therefore drawn inside
:data:`NEAR_BOUNDS`, a box the tiny storm actually crosses.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from natcat.exposure import (
    Coverage,
    Portfolio,
    synthetic_datacentre_portfolio,
    synthetic_portfolio,
)
from natcat.hazards import TropicalCycloneHazard
from natcat.hazards.base import HazardModel
from natcat.loss import LossCalculator, LossEngine, LossResult
from natcat.vulnerability import (
    DataCentreModel,
    EmanuelVulnerability,
    LibraryVulnerability,
    UncertaintyConfig,
)

#: A box the tiny track passes through, so the footprint is damaging.
NEAR_BOUNDS: tuple[float, float, float, float] = (25.5, 27.5, -81.0, -79.5)

COVERAGES: tuple[int, ...] = (1, 2, 3, 4)


# -- helpers ----------------------------------------------------------------
class ExplodingHazard(HazardModel):
    """A hazard that fails if anyone asks it for a footprint."""

    peril_type = "TC"

    def compute_intensity(self, coordinates):  # pragma: no cover - must never run
        raise AssertionError("The engine computed a footprint for an unmodelled peril.")

    def compute_intensity_history(self, coordinates, times):  # pragma: no cover
        raise AssertionError("The engine computed a footprint for an unmodelled peril.")


class FixedUniforms:
    """Stand-in for a numpy Generator that hands back preset uniforms."""

    def __init__(self, values):
        self.values = np.asarray(values, dtype=np.float64)
        self.calls = 0

    def random(self, n, dtype=np.float64):
        self.calls += 1
        if int(n) != self.values.size:
            raise AssertionError(f"Expected one uniform per location, asked for {n}.")
        return self.values.astype(dtype)


def mixed_portfolio(**columns) -> Portfolio:
    """Four locations under the tiny track: two commercial, two residential."""
    base = {
        "LocNumber": ["1", "2", "3", "4"],
        "Latitude": [26.0, 26.5, 27.0, 27.2],
        "Longitude": [-80.05, -80.1, -80.02, -80.2],
        "OccupancyCode": [1100, 1100, 1050, 1050],
        "BuildingTIV": [1_000_000.0, 2_000_000.0, 500_000.0, 800_000.0],
        "OtherTIV": [100_000.0, 0.0, 50_000.0, 0.0],
        "ContentsTIV": [400_000.0, 800_000.0, 250_000.0, 300_000.0],
        "BITIV": [365_000.0, 0.0, 0.0, 0.0],
    }
    base.update(columns)
    return Portfolio.from_records(**base)


# -- fixtures ---------------------------------------------------------------
@pytest.fixture
def hazard(tiny_processed):
    """Tropical cyclone hazard built from the tiny synthetic track."""
    return TropicalCycloneHazard(tiny_processed)


@pytest.fixture
def legacy_frame():
    """A legacy natcat frame inside the tiny track's footprint."""
    return synthetic_portfolio(300, seed=5, bounds=NEAR_BOUNDS)


@pytest.fixture
def oed_portfolio(legacy_frame):
    """The same exposure as an OED portfolio (occupancy 1000 -> UNK)."""
    return Portfolio.from_dataframe(legacy_frame)


@pytest.fixture
def engine():
    """Deterministic engine on the packaged curve library."""
    return LossEngine(LibraryVulnerability())


# -- peril handling ---------------------------------------------------------
def test_unmodelled_peril_raises_before_any_computation(oed_portfolio):
    engine = LossEngine(LibraryVulnerability(), perils=("WSS",))
    with pytest.raises(NotImplementedError, match="WSS"):
        engine.compute(ExplodingHazard(), oed_portfolio)


def test_unmodelled_peril_in_the_mapping_is_ignored(hazard, oed_portfolio, engine):
    """A mapping may carry hazards this engine does not model; they are skipped."""
    mapped = engine.compute({"WTC": hazard, "ORF": ExplodingHazard()}, oed_portfolio)
    single = engine.compute(hazard, oed_portfolio)
    pd.testing.assert_frame_equal(mapped.locations, single.locations)


def test_colliding_mapping_keys_raise(hazard, oed_portfolio, engine):
    with pytest.raises(ValueError, match="'TC'|'WTC'"):
        engine.compute({"TC": hazard, "WTC": hazard}, oed_portfolio)


def test_no_perils_gives_a_zero_result(oed_portfolio):
    engine = LossEngine(LibraryVulnerability(), perils=())
    result = engine.compute(ExplodingHazard(), oed_portfolio)
    assert result.peril == ""
    assert result.ground_up == 0.0
    assert result.gross == 0.0
    assert len(result.locations) == len(oed_portfolio)
    frame = result.to_legacy_frame()  # no intensity column to read
    assert frame["intensity"].tolist() == [0.0] * len(oed_portfolio)
    assert frame["loss"].sum() == 0.0


def test_mapping_and_single_hazard_agree(hazard, oed_portfolio, engine):
    single = engine.compute(hazard, oed_portfolio)
    mapped = engine.compute({"WTC": hazard}, oed_portfolio)
    pd.testing.assert_frame_equal(single.locations, mapped.locations)


def test_natcat_tc_peril_type_is_accepted_as_wtc(hazard, oed_portfolio, engine):
    assert hazard.peril_type == "TC"
    assert engine.compute({"TC": hazard}, oed_portfolio).peril == "WTC"


def test_natcat_tc_peril_name_is_normalised_on_the_engine(hazard, oed_portfolio):
    engine = LossEngine(LibraryVulnerability(), perils=("tc",))
    assert engine.perils == ("WTC",)
    assert engine.compute({"WTC": hazard}, oed_portfolio).peril == "WTC"


def test_missing_peril_in_mapping_raises_key_error(hazard, oed_portfolio, engine):
    with pytest.raises(KeyError, match="WTC"):
        engine.compute({}, oed_portfolio)


def test_legacy_frame_is_rejected(hazard, legacy_frame, engine):
    with pytest.raises(TypeError, match="Portfolio"):
        engine.compute(hazard, legacy_frame)


# -- ground-up and gross ----------------------------------------------------
def test_result_is_populated(hazard, oed_portfolio, engine):
    result = engine.compute(hazard, oed_portfolio, event_id="E1")
    assert isinstance(result, LossResult)
    assert result.event_id == "E1"
    assert result.peril == "WTC"
    assert result.library_version
    assert len(result.locations) == len(oed_portfolio)
    assert result.ground_up > 0.0


def test_locations_columns(hazard, engine):
    result = engine.compute(hazard, mixed_portfolio())
    assert result.locations.columns.tolist() == [
        "LocNumber",
        "latitude",
        "longitude",
        "model_class",
        "tiv_1",
        "tiv_2",
        "tiv_3",
        "tiv_4",
        "intensity_WTC",
        "gu_1",
        "gu_2",
        "gu_3",
        "gu_4",
        "gross_1",
        "gross_2",
        "gross_3",
        "gross_4",
    ]


def test_other_coverage_uses_the_building_curve(hazard, engine):
    portfolio = mixed_portfolio()
    result = engine.compute(hazard, portfolio)
    building = result.locations["gu_1"].to_numpy() / portfolio.tiv(Coverage.BUILDING)
    other_tiv = portfolio.tiv(Coverage.OTHER)
    expected = np.where(other_tiv > 0.0, building * other_tiv, 0.0)
    assert np.allclose(result.locations["gu_2"], expected)


def test_business_interruption_is_zero_without_a_datacentre_model(hazard, engine):
    result = engine.compute(hazard, mixed_portfolio(BITIV=[1e6, 1e6, 1e6, 1e6]))
    assert result.locations["gu_4"].to_numpy().tolist() == [0.0, 0.0, 0.0, 0.0]


def test_no_bi_days_column_without_a_datacentre_model(hazard, engine):
    result = engine.compute(hazard, mixed_portfolio())
    assert "bi_days" not in result.locations.columns


def test_gross_never_exceeds_ground_up_per_location_and_coverage(hazard, engine):
    portfolio = mixed_portfolio(
        LocDed1Building=[50_000.0, 0.0, 10_000.0, 0.0],
        LocLimit1Building=[200_000.0, 0.0, 0.0, 100_000.0],
        LocDed3Contents=[5_000.0, 5_000.0, 0.0, 0.0],
        LocDed6All=[0.0, 25_000.0, 0.0, 0.0],
        LocLimit6All=[0.0, 0.0, 150_000.0, 0.0],
    )
    result = engine.compute(hazard, portfolio)
    for coverage in COVERAGES:
        ground_up = result.locations[f"gu_{coverage}"].to_numpy()
        gross = result.locations[f"gross_{coverage}"].to_numpy()
        assert np.all(gross <= ground_up + 1e-9)
        assert np.all(gross >= 0.0)
    assert result.gross < result.ground_up


def test_terms_are_applied_only_when_asked(hazard):
    portfolio = mixed_portfolio(LocDed1Building=[50_000.0, 50_000.0, 50_000.0, 50_000.0])
    with_terms = LossEngine(LibraryVulnerability()).compute(hazard, portfolio)
    without = LossEngine(LibraryVulnerability(), apply_terms=False).compute(hazard, portfolio)
    assert with_terms.gross < without.gross
    assert without.gross == pytest.approx(without.ground_up)


def test_gross_equals_ground_up_without_terms(hazard, oed_portfolio, engine):
    result = engine.compute(hazard, oed_portfolio)
    assert result.gross == pytest.approx(result.ground_up)


def test_uncovered_locations_keep_ground_up_but_lose_gross(hazard, engine):
    portfolio = mixed_portfolio(LocPerilsCovered=["WTC", "WSS", "WTC", "WSS"])
    result = engine.compute(hazard, portfolio)
    uncovered = ~portfolio.covers("WTC")
    ground_up = result.locations[[f"gu_{c}" for c in COVERAGES]].to_numpy().sum(axis=1)
    gross = result.locations[[f"gross_{c}" for c in COVERAGES]].to_numpy().sum(axis=1)
    assert np.all(ground_up[uncovered] > 0.0)
    assert np.all(gross[uncovered] == 0.0)
    assert np.all(gross[~uncovered] > 0.0)


def test_compute_does_not_mutate_the_portfolio(hazard, engine):
    portfolio = mixed_portfolio()
    before = portfolio.to_frame()
    engine.compute(hazard, portfolio)
    pd.testing.assert_frame_equal(portfolio.to_frame(), before)


# -- portfolio-constant caching ---------------------------------------------
def test_portfolio_constants_are_resolved_once_per_portfolio(hazard, monkeypatch):
    """covers(), has_terms() and the type-code check are portfolio-constant."""
    from natcat.loss import engine as engine_module

    calls = {"covers": 0, "has_terms": 0, "check_type_codes": 0}
    original_covers = Portfolio.covers
    original_has_terms = engine_module.has_terms
    original_check = engine_module.check_type_codes

    def counting_covers(self, peril):
        calls["covers"] += 1
        return original_covers(self, peril)

    def counting_has_terms(portfolio, **kwargs):
        calls["has_terms"] += 1
        return original_has_terms(portfolio, **kwargs)

    def counting_check(portfolio, coverages=(1, 2, 3, 4)):
        calls["check_type_codes"] += 1
        return original_check(portfolio, coverages)

    monkeypatch.setattr(Portfolio, "covers", counting_covers)
    monkeypatch.setattr(engine_module, "has_terms", counting_has_terms)
    monkeypatch.setattr(engine_module, "check_type_codes", counting_check)

    portfolio = mixed_portfolio(LocDed1Building=[10_000.0, 0.0, 0.0, 0.0])
    loss_engine = LossEngine(LibraryVulnerability())
    first = loss_engine.compute(hazard, portfolio)
    second = loss_engine.compute(hazard, portfolio)
    pd.testing.assert_frame_equal(first.locations, second.locations)
    assert calls == {"covers": 1, "has_terms": 1, "check_type_codes": 1}

    loss_engine.compute(hazard, mixed_portfolio(LocDed1Building=[10_000.0, 0.0, 0.0, 0.0]))
    assert calls == {"covers": 2, "has_terms": 2, "check_type_codes": 2}


def test_bad_financial_type_codes_still_raise_every_time(hazard, engine):
    portfolio = mixed_portfolio(
        LocDed1Building=[10_000.0, 0.0, 0.0, 0.0], LocDedType1Building=[1, 0, 0, 0]
    )
    for _ in range(2):
        with pytest.raises(NotImplementedError, match="Percent-of-loss"):
            engine.compute(hazard, portfolio)


# -- secondary uncertainty --------------------------------------------------
def test_deterministic_engine_repeats_itself(hazard, oed_portfolio, engine):
    first = engine.compute(hazard, oed_portfolio)
    second = engine.compute(hazard, oed_portfolio)
    pd.testing.assert_frame_equal(first.locations, second.locations)


def test_seeded_rng_is_reproducible(hazard, oed_portfolio):
    """The engine's own generator, seeded from the config, makes a run repeatable."""

    def run(seed: int) -> pd.DataFrame:
        engine = LossEngine(LibraryVulnerability(), uncertainty=UncertaintyConfig(seed=seed))
        return engine.compute(hazard, oed_portfolio).locations

    pd.testing.assert_frame_equal(run(11), run(11))
    assert run(11)["gu_1"].sum() != pytest.approx(run(12)["gu_1"].sum())


def test_caller_rng_is_reproducible(hazard, oed_portfolio):
    engine = LossEngine(LibraryVulnerability(), uncertainty=UncertaintyConfig(seed=11))
    first = engine.compute(hazard, oed_portfolio, rng=np.random.default_rng(3))
    second = engine.compute(hazard, oed_portfolio, rng=np.random.default_rng(3))
    pd.testing.assert_frame_equal(first.locations, second.locations)


def test_sampling_changes_the_loss_and_advances_the_engine_rng(hazard, oed_portfolio):
    deterministic = LossEngine(LibraryVulnerability()).compute(hazard, oed_portfolio)
    engine = LossEngine(LibraryVulnerability(), uncertainty=UncertaintyConfig(seed=11))
    first = engine.compute(hazard, oed_portfolio)
    second = engine.compute(hazard, oed_portfolio)
    assert first.ground_up != pytest.approx(deterministic.ground_up)
    assert first.ground_up != pytest.approx(second.ground_up)


def test_disabled_uncertainty_stays_deterministic(hazard, oed_portfolio):
    engine = LossEngine(
        LibraryVulnerability(), uncertainty=UncertaintyConfig(enabled=False, seed=11)
    )
    sampled = engine.compute(hazard, oed_portfolio)
    plain = LossEngine(LibraryVulnerability()).compute(hazard, oed_portfolio)
    assert sampled.ground_up == pytest.approx(plain.ground_up)


def test_engine_inherits_the_vulnerability_uncertainty(hazard, oed_portfolio):
    model = LibraryVulnerability(uncertainty=UncertaintyConfig(seed=5))
    engine = LossEngine(model)
    assert engine.uncertainty is model.uncertainty
    assert engine.compute(hazard, oed_portfolio).ground_up != pytest.approx(
        LossEngine(LibraryVulnerability()).compute(hazard, oed_portfolio).ground_up
    )


def test_engine_uncertainty_reconfigures_the_model_without_mutating_it(hazard, oed_portfolio):
    model = LibraryVulnerability()
    engine = LossEngine(model, uncertainty=UncertaintyConfig(seed=2))
    assert model.uncertainty is None  # the caller's model is left alone
    assert engine.vulnerability is not model
    assert engine.vulnerability.uncertainty is engine.uncertainty
    assert engine.compute(hazard, oed_portfolio).ground_up != pytest.approx(
        LossEngine(model).compute(hazard, oed_portfolio).ground_up
    )


def test_uncertainty_with_a_legacy_vulnerability_raises():
    with pytest.raises(TypeError, match="LibraryVulnerability"):
        LossEngine(EmanuelVulnerability.calibrated(), uncertainty=UncertaintyConfig(seed=1))


def test_legacy_vulnerability_without_uncertainty_never_draws(hazard, oed_portfolio):
    engine = LossEngine(EmanuelVulnerability.calibrated())
    assert engine.uncertainty is None
    assert engine._sampling is False
    assert engine._rng is None

    uniforms = FixedUniforms(np.full(len(oed_portfolio), 0.99))
    first = engine.compute(hazard, oed_portfolio, rng=uniforms)
    second = engine.compute(hazard, oed_portfolio, rng=uniforms)
    assert uniforms.calls == 0  # no draw, so no generator advance
    pd.testing.assert_frame_equal(first.locations, second.locations)


def test_one_uniform_per_location_shared_across_coverages(hazard):
    """A high uniform lifts every coverage of that site, a low one drops them all."""
    portfolio = mixed_portfolio()
    model = LibraryVulnerability(uncertainty=UncertaintyConfig(cv_override=0.5))
    engine = LossEngine(model, uncertainty=UncertaintyConfig(cv_override=0.5))
    mean = LossEngine(LibraryVulnerability()).compute(hazard, portfolio).locations

    uniforms = FixedUniforms([0.999, 0.001, 0.999, 0.001])
    sampled = engine.compute(hazard, portfolio, rng=uniforms).locations

    assert uniforms.calls == 1  # one draw per event, not one per coverage
    high = np.array([True, False, True, False])
    for coverage in (1, 2, 3):
        column = f"gu_{coverage}"
        positive = mean[column].to_numpy() > 0.0
        above = sampled[column].to_numpy() > mean[column].to_numpy()
        assert np.all(above[high & positive])
        assert not np.any(above[~high & positive])


# -- LossResult -------------------------------------------------------------
def test_by_coverage_sums_to_the_totals(hazard, engine):
    result = engine.compute(hazard, mixed_portfolio(LocDed1Building=[1e4, 1e4, 1e4, 1e4]))
    summary = result.by_coverage()
    assert summary["coverage"].tolist() == [1, 2, 3, 4]
    assert summary["name"].tolist() == ["Building", "Other", "Contents", "BI"]
    assert summary["ground_up"].sum() == pytest.approx(result.ground_up)
    assert summary["gross"].sum() == pytest.approx(result.gross)
    assert summary.loc[0, "tiv"] == pytest.approx(result.exposure.tiv(1).sum())


def test_by_model_class_sums_to_the_totals(hazard, engine):
    result = engine.compute(hazard, mixed_portfolio())
    summary = result.by_model_class()
    assert summary["model_class"].tolist() == ["COM", "RES"]
    assert summary["n"].tolist() == [2, 2]
    assert summary["ground_up"].sum() == pytest.approx(result.ground_up)
    assert summary["gross"].sum() == pytest.approx(result.gross)


def test_exposure_is_snapshotted_onto_the_locations_frame(hazard, engine):
    portfolio = mixed_portfolio()
    rows = engine.compute(hazard, portfolio).locations
    assert np.allclose(rows["latitude"], portfolio.coords[:, 0])
    assert np.allclose(rows["longitude"], portfolio.coords[:, 1])
    assert rows["model_class"].tolist() == list(portfolio.model_class)
    for coverage in COVERAGES:
        assert np.allclose(rows[f"tiv_{coverage}"], portfolio.tiv(coverage))


def test_summaries_read_the_snapshot_not_the_portfolio(hazard, engine, monkeypatch):
    """by_coverage/by_model_class/to_legacy_frame must not go back to the exposure."""
    portfolio = mixed_portfolio()
    result = engine.compute(hazard, portfolio)

    def boom(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("a summary read the live portfolio")

    monkeypatch.setattr(Portfolio, "tiv", boom)
    monkeypatch.setattr(Portfolio, "model_class", property(boom))
    monkeypatch.setattr(Portfolio, "to_legacy_frame", boom)
    monkeypatch.setattr(Portfolio, "coords", property(boom))

    assert result.by_coverage()["tiv"].sum() > 0.0
    assert result.by_model_class()["tiv"].sum() > 0.0
    assert result.to_legacy_frame()["loss"].sum() > 0.0


def test_to_elt_rows_has_one_row_per_location_and_coverage(hazard, engine):
    result = engine.compute(hazard, mixed_portfolio(), event_id="E9")
    rows = result.to_elt_rows()
    assert rows.columns.tolist() == ["event_id", "LocNumber", "coverage", "ground_up", "gross"]
    assert len(rows) == 4 * len(result.locations)
    assert set(rows["event_id"]) == {"E9"}
    assert rows["ground_up"].sum() == pytest.approx(result.ground_up)


def test_to_elt_rows_without_an_event_id_is_a_string_column(hazard, engine):
    rows = engine.compute(hazard, mixed_portfolio()).to_elt_rows()
    assert rows["event_id"].dtype == "string"
    assert set(rows["event_id"]) == {""}
    assert rows["event_id"].notna().all()


def test_to_legacy_frame_shape(hazard, engine):
    portfolio = mixed_portfolio()  # carries Contents and Other TIV as well as Building
    result = engine.compute(hazard, portfolio)
    frame = result.to_legacy_frame()
    assert frame.columns.tolist() == [
        "location_id",
        "latitude",
        "longitude",
        "tiv",
        "intensity",
        "damage_ratio",
        "loss",
    ]
    assert np.allclose(frame["tiv"], portfolio.tiv(Coverage.BUILDING))
    assert np.allclose(frame["loss"], frame["damage_ratio"] * frame["tiv"])

    building = result.by_coverage().set_index("coverage").loc[1, "ground_up"]
    assert frame["loss"].sum() == pytest.approx(building)
    assert frame["loss"].sum() < result.ground_up  # the legacy view is Building only


def test_to_legacy_frame_matches_the_portfolio_view(hazard, oed_portfolio, engine):
    frame = engine.compute(hazard, oed_portfolio).to_legacy_frame()
    expected = oed_portfolio.to_legacy_frame().drop(columns=["construction"])
    pd.testing.assert_frame_equal(frame[expected.columns.tolist()], expected)


def test_to_legacy_frame_damage_ratio_is_zero_without_value(hazard, engine):
    portfolio = mixed_portfolio(BuildingTIV=[0.0, 2_000_000.0, 500_000.0, 800_000.0])
    frame = engine.compute(hazard, portfolio).to_legacy_frame()
    assert frame.loc[0, "damage_ratio"] == 0.0
    assert frame.loc[0, "loss"] == 0.0


def test_repr_mentions_the_event(hazard, oed_portfolio, engine):
    assert "AL142018" in repr(engine.compute(hazard, oed_portfolio, event_id="AL142018"))


# -- LossCalculator delegation ----------------------------------------------
def test_calculator_returns_a_loss_result_for_a_portfolio(hazard, oed_portfolio):
    calculator = LossCalculator(hazard, LibraryVulnerability())
    result = calculator.compute(oed_portfolio)
    assert isinstance(result, LossResult)
    assert calculator.total_loss == pytest.approx(calculator.results["loss"].sum())
    assert calculator.total_ground_up == pytest.approx(result.ground_up)
    assert calculator.total_gross == pytest.approx(result.gross)
    assert calculator.results.columns.tolist() == [
        "location_id",
        "latitude",
        "longitude",
        "tiv",
        "intensity",
        "damage_ratio",
        "loss",
    ]


def test_calculator_switches_back_to_the_legacy_path(hazard, oed_portfolio, legacy_frame):
    calculator = LossCalculator(hazard, LibraryVulnerability())
    calculator.compute(oed_portfolio)
    legacy = calculator.compute(legacy_frame)
    assert isinstance(legacy, pd.DataFrame)
    assert calculator.total_loss == pytest.approx(legacy["loss"].sum())


def test_calculator_total_loss_is_the_legacy_column_sum(hazard):
    """After a Portfolio call, total_loss stays the Building-only legacy total."""
    portfolio = mixed_portfolio()  # Contents and Other TIV make the two totals differ
    calculator = LossCalculator(hazard, LibraryVulnerability())
    result = calculator.compute(portfolio)
    assert calculator.total_loss == pytest.approx(calculator.results["loss"].sum())
    assert calculator.total_loss < calculator.total_ground_up
    assert calculator.total_ground_up == pytest.approx(result.ground_up)


def test_calculator_per_coverage_totals_need_a_portfolio(hazard, legacy_frame):
    calculator = LossCalculator(hazard, LibraryVulnerability())
    with pytest.raises(RuntimeError, match="Portfolio"):
        _ = calculator.total_ground_up

    calculator.compute(legacy_frame)
    with pytest.raises(RuntimeError, match="Portfolio"):
        _ = calculator.total_ground_up
    with pytest.raises(RuntimeError, match="Portfolio"):
        _ = calculator.total_gross


def test_calculator_compute_history_rejects_a_portfolio(hazard, oed_portfolio):
    calculator = LossCalculator(hazard, LibraryVulnerability())
    with pytest.raises(TypeError, match="legacy"):
        calculator.compute_history(oed_portfolio, ["2020-01-01 12:00"])


# -- legacy equivalence (task 4.5) ------------------------------------------
def test_engine_reproduces_the_aggregate_model_loss(hazard, legacy_frame, oed_portfolio, engine):
    """The library fallback is the calibrated aggregate curve, to the last digit."""
    aggregate = LossCalculator(hazard, EmanuelVulnerability.calibrated()).compute(legacy_frame)
    assert aggregate["loss"].sum() > 0.0
    assert engine.compute(hazard, oed_portfolio).ground_up == pytest.approx(
        aggregate["loss"].sum(), rel=1e-12
    )


def test_calculator_gives_the_same_loss_on_both_input_types(hazard, legacy_frame, oed_portfolio):
    calculator = LossCalculator(hazard, LibraryVulnerability())
    legacy = calculator.compute(legacy_frame)["loss"].sum()
    result = calculator.compute(oed_portfolio)
    assert result.ground_up == pytest.approx(legacy, rel=1e-12)


# -- data centres -----------------------------------------------------------
def test_datacentre_locations_get_business_interruption(hazard):
    pytest.importorskip("natcat.vulnerability.datacentre")
    from natcat.exposure import synthetic_datacentre_portfolio
    from natcat.vulnerability.datacentre import DataCentreModel

    portfolio = synthetic_datacentre_portfolio(20, seed=7, bounds=NEAR_BOUNDS)
    model = LibraryVulnerability()
    engine = LossEngine(model, datacentre=DataCentreModel(model.library))
    result = engine.compute(hazard, portfolio, event_id="DC")

    assert "bi_days" in result.locations.columns
    assert result.locations["bi_days"].notna().all()
    assert (result.locations["bi_days"] >= 0.0).all()
    assert (result.locations["gu_4"] >= 0.0).all()
    assert result.locations["gu_4"].sum() > 0.0
    assert result.gross <= result.ground_up + 1e-9
    assert result.by_model_class()["model_class"].tolist() == ["DC"]


def test_datacentre_model_changes_the_loss(hazard):
    pytest.importorskip("natcat.vulnerability.datacentre")
    from natcat.exposure import synthetic_datacentre_portfolio
    from natcat.vulnerability.datacentre import DataCentreModel

    portfolio = synthetic_datacentre_portfolio(20, seed=7, bounds=NEAR_BOUNDS)
    model = LibraryVulnerability()
    without = LossEngine(model).compute(hazard, portfolio)
    with_model = LossEngine(model, datacentre=DataCentreModel(model.library)).compute(
        hazard, portfolio
    )
    assert "bi_days" not in without.locations.columns
    assert without.locations["gu_4"].sum() == 0.0
    assert with_model.ground_up > without.ground_up


def test_engine_uncertainty_reaches_the_datacentre_model(hazard):
    pytest.importorskip("natcat.vulnerability.datacentre")
    from natcat.exposure import synthetic_datacentre_portfolio
    from natcat.vulnerability.datacentre import DataCentreModel

    portfolio = synthetic_datacentre_portfolio(20, seed=7, bounds=NEAR_BOUNDS)
    model = LibraryVulnerability()
    config = UncertaintyConfig(seed=4)
    engine = LossEngine(model, datacentre=DataCentreModel(model.library), uncertainty=config)
    assert engine.datacentre.uncertainty is config
    plain = LossEngine(model, datacentre=DataCentreModel(model.library)).compute(hazard, portfolio)
    sampled = engine.compute(hazard, portfolio)
    assert sampled.ground_up != pytest.approx(plain.ground_up)


def test_mixed_portfolio_routes_only_datacentres_to_the_datacentre_model(hazard):
    pytest.importorskip("natcat.vulnerability.datacentre")
    from natcat.vulnerability.datacentre import DataCentreModel

    portfolio = mixed_portfolio(
        OccupancyCode=[2306, 1100, 1050, 1050], BITIV=[3_650_000.0, 1e6, 1e6, 1e6]
    )
    model = LibraryVulnerability()
    result = LossEngine(model, datacentre=DataCentreModel(model.library)).compute(hazard, portfolio)
    bi_days = result.locations["bi_days"].to_numpy()
    assert not np.isnan(bi_days[0])
    assert np.isnan(bi_days[1:]).all()
    assert result.locations["gu_4"].to_numpy()[1:].tolist() == [0.0, 0.0, 0.0]


def test_bi_days_column_is_emitted_without_any_datacentre_rows(hazard):
    """The column belongs to the model configuration, not to the exposure mix."""
    model = LibraryVulnerability()
    engine = LossEngine(model, datacentre=DataCentreModel(model.library))
    result = engine.compute(hazard, mixed_portfolio())  # no occupancy 2306 anywhere
    assert "bi_days" in result.locations.columns
    assert result.locations["bi_days"].isna().all()
    assert result.locations["gu_4"].sum() == 0.0


def test_mixed_datacentre_losses_are_additive(hazard):
    """Every location is scored exactly once, by one model or the other."""
    portfolio = mixed_portfolio(
        OccupancyCode=[2306, 2306, 1100, 1050],
        BITIV=[3_650_000.0, 1_825_000.0, 1e6, 1e6],
    )
    model = LibraryVulnerability()

    def run(exposure):
        return LossEngine(model, datacentre=DataCentreModel(model.library)).compute(
            hazard, exposure
        )

    result = run(portfolio)
    rows = result.locations
    is_dc = (rows["model_class"] == "DC").to_numpy()
    assert is_dc.tolist() == [True, True, False, False]

    per_row = rows[[f"gu_{c}" for c in COVERAGES]].to_numpy().sum(axis=1)
    assert per_row[is_dc].sum() + per_row[~is_dc].sum() == pytest.approx(result.ground_up)
    assert run(portfolio.subset(is_dc)).ground_up + run(
        portfolio.subset(~is_dc)
    ).ground_up == pytest.approx(result.ground_up)

    bi = rows["gu_4"].to_numpy()
    assert bi[is_dc].sum() > 0.0
    assert bi[~is_dc].tolist() == [0.0, 0.0]
    assert rows["bi_days"].notna().to_numpy().tolist() == is_dc.tolist()


def test_vulnerability_uncertainty_reaches_the_datacentre_model(hazard):
    """An UncertaintyConfig on the curve model alone still samples the DC rows."""
    portfolio = synthetic_datacentre_portfolio(20, seed=7, bounds=NEAR_BOUNDS)
    library = LibraryVulnerability().library

    def run(seed):
        model = LibraryVulnerability(library, uncertainty=UncertaintyConfig(seed=seed))
        engine = LossEngine(model, datacentre=DataCentreModel(library))
        assert engine.uncertainty is model.uncertainty
        assert engine.datacentre.uncertainty is model.uncertainty
        return engine.compute(hazard, portfolio)

    plain = LossEngine(LibraryVulnerability(library), datacentre=DataCentreModel(library)).compute(
        hazard, portfolio
    )
    assert run(1).locations["gu_4"].sum() != pytest.approx(plain.locations["gu_4"].sum())
    assert run(1).locations["gu_4"].sum() != pytest.approx(run(2).locations["gu_4"].sum())


def test_datacentre_uncertainty_is_inherited_by_the_engine(hazard):
    """An UncertaintyConfig on the data-centre model alone drives the whole engine."""
    portfolio = synthetic_datacentre_portfolio(20, seed=7, bounds=NEAR_BOUNDS)
    library = LibraryVulnerability().library

    def run(seed):
        config = UncertaintyConfig(seed=seed)
        engine = LossEngine(
            LibraryVulnerability(library),
            datacentre=DataCentreModel(library, uncertainty=config),
        )
        assert engine.uncertainty is config
        assert engine.vulnerability.uncertainty is config
        return engine.compute(hazard, portfolio)

    plain = LossEngine(LibraryVulnerability(library), datacentre=DataCentreModel(library)).compute(
        hazard, portfolio
    )
    assert run(1).locations["gu_4"].sum() != pytest.approx(plain.locations["gu_4"].sum())
    assert run(1).locations["gu_4"].sum() != pytest.approx(run(2).locations["gu_4"].sum())
