"""Tests for natcat.loss.simulation and natcat.loss.sink.

The catalog is a stub whose ``generate`` returns a fixed two-storm event set, so
these tests need neither a fitted :class:`~natcat.stochastic.SyntheticTCCatalog`
nor the ATCF archive and run offline in well under a second. What is exercised
is the simulator's own plumbing: the portfolio adapter, the hazard parameters,
the gross/ground-up bookkeeping and the event loss table sink.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from natcat.exposure import Portfolio, synthetic_portfolio
from natcat.loss import LossSimulator, NullSink, SimulationResults
from natcat.loss.sink import ELT_COLUMNS
from natcat.vulnerability import (
    LibraryVulnerability,
    UncertaintyConfig,
    ValueDependentVulnerability,
    WindVulnerability,
)

try:  # pragma: no cover - depends on the environment
    import pyarrow  # noqa: F401

    HAS_PYARROW = True
except ImportError:  # pragma: no cover - depends on the environment
    HAS_PYARROW = False

requires_pyarrow = pytest.mark.skipif(not HAS_PYARROW, reason="pyarrow is not installed")

N_LOCATIONS = 12
N_YEARS = 3


class StubCatalog:
    """Minimal stand-in for :class:`~natcat.stochastic.SyntheticTCCatalog`.

    Yields two hurricanes per run: one that crosses the portfolio and one that
    stays far out in the Atlantic, so the bounding-box filter has something to
    reject.
    """

    #: ``(storm_id, year, longitude)`` of every storm the stub can produce.
    STORMS: tuple[tuple[object, int, float], ...] = (
        ("S0001", 0, -85.0),
        ("S0002", 1, -40.0),
        ("S0003", 2, -84.5),
    )

    def __init__(self) -> None:
        self.rng = np.random.default_rng(0)
        self.n_generate = 0

    @staticmethod
    def _track(storm_id: object, year: int, longitude: float) -> pd.DataFrame:
        times = pd.date_range("2020-09-01", periods=6, freq="6h")
        return pd.DataFrame(
            {
                "storm_id": storm_id,
                "year": year,
                "time": times,
                "latitude": np.linspace(26.0, 31.0, len(times)),
                "longitude": np.full(len(times), longitude),
                "max_wind_speed_kt": [70.0, 95.0, 115.0, 120.0, 100.0, 80.0],
                "radius_max_wind_nm": [35.0, 30.0, 25.0, 25.0, 30.0, 40.0],
                "hour": np.arange(len(times)) * 6.0,
            }
        )

    def generate(self, n_years: int | None = None, n_storms: int | None = None) -> pd.DataFrame:
        """Return the storms of the first ``n_years`` years, deterministically.

        Years outside ``[0, n_years)`` are dropped rather than clamped, so
        ``run(0)`` really does see an empty catalog.
        """
        self.n_generate += 1
        years = 1 if n_years is None else int(n_years)
        frames = [
            self._track(storm_id, year, longitude)
            for storm_id, year, longitude in self.STORMS
            if year < years
        ]
        if not frames:
            return self._track("S0000", 0, -85.0).iloc[:0]
        return pd.concat(frames, ignore_index=True)


@pytest.fixture
def catalog() -> StubCatalog:
    return StubCatalog()


@pytest.fixture
def legacy_frame() -> pd.DataFrame:
    """A small legacy natcat portfolio in the path of the stub storms."""
    return synthetic_portfolio(N_LOCATIONS, bounds=(28.0, 31.0, -86.0, -84.0), seed=7)


@pytest.fixture
def vulnerability() -> ValueDependentVulnerability:
    return ValueDependentVulnerability.calibrated()


@pytest.fixture
def datacentre_portfolio() -> Portfolio:
    """Four data centres on the stub storms' track, with a site deductible."""
    n = 4
    return Portfolio.from_records(
        LocNumber=[f"DC{i}" for i in range(n)],
        Latitude=np.linspace(29.0, 30.5, n),
        Longitude=np.linspace(-85.2, -84.6, n),
        OccupancyCode=[2306] * n,
        ConstructionCode=[5100] * n,
        BuildingTIV=np.full(n, 40_000_000.0),
        OtherTIV=np.zeros(n),
        ContentsTIV=np.full(n, 90_000_000.0),
        BITIV=np.full(n, 30_000_000.0),
        BIPOI=np.full(n, 365.0),
        BIWaitingPeriod=np.zeros(n),
        NatCatTier=[1, 2, 3, 4],
        LocDed6All=np.full(n, 1_000_000.0),
        LocDedType6All=np.zeros(n, dtype=int),
    )


class CollectingSink:
    """An :class:`~natcat.loss.ELTSink` that keeps every result it is given."""

    def __init__(self) -> None:
        self.results: list = []
        self.events: list[tuple[int, object]] = []
        self.closed = False

    def write(self, result, *, year: int, storm_id: str) -> None:
        self.results.append(result)
        self.events.append((year, storm_id))

    def close(self) -> None:
        self.closed = True


def simulate(catalog, portfolio, vulnerability, **kwargs) -> SimulationResults:
    """Run the simulator with the fast settings used throughout this module."""
    kwargs.setdefault("freq", "1h")
    simulator = LossSimulator(catalog, portfolio, vulnerability, **kwargs)
    return simulator.run(N_YEARS, progress=False)


# -- events frame -----------------------------------------------------------
def test_events_frame_has_ground_up_and_gross(catalog, legacy_frame, vulnerability):
    results = simulate(catalog, legacy_frame, vulnerability)
    assert list(results.events.columns) == ["year", "storm_id", "ground_up", "gross", "loss"]
    assert not results.events.empty


def test_loss_column_aliases_gross(catalog, legacy_frame, vulnerability):
    results = simulate(catalog, legacy_frame, vulnerability)
    assert np.allclose(results.events["loss"], results.events["gross"])


def test_gross_never_exceeds_ground_up(catalog, datacentre_portfolio):
    results = simulate(catalog, datacentre_portfolio, LibraryVulnerability())
    events = results.events
    assert not events.empty
    assert (events["gross"] <= events["ground_up"] * (1 + 1e-12)).all()
    assert (events["gross"] < events["ground_up"]).any()  # the site deductible bites


def test_annual_losses_match_events(catalog, legacy_frame, vulnerability):
    results = simulate(catalog, legacy_frame, vulnerability)
    by_year = results.events.groupby("year")["gross"].sum()
    for year, total in by_year.items():
        assert results.annual_losses[int(year)] == pytest.approx(total)
    assert np.all(results.max_event_losses <= results.annual_losses + 1e-6)


def test_ground_up_annual_losses_match_events(catalog, legacy_frame, vulnerability):
    results = simulate(catalog, legacy_frame, vulnerability)
    by_year = results.events.groupby("year")["ground_up"].sum()
    for year, total in by_year.items():
        assert results.ground_up_annual_losses[int(year)] == pytest.approx(total)
    assert results.aal_ground_up == pytest.approx(float(np.mean(results.ground_up_annual_losses)))


def test_storms_outside_the_buffer_are_skipped(catalog, legacy_frame, vulnerability):
    results = simulate(catalog, legacy_frame, vulnerability)
    assert "S0002" not in set(results.events["storm_id"])
    assert set(results.events["storm_id"]) == {"S0001", "S0003"}


# -- results container ------------------------------------------------------
def test_to_frame_columns(catalog, legacy_frame, vulnerability):
    results = simulate(catalog, legacy_frame, vulnerability)
    frame = results.to_frame()
    assert list(frame.columns) == ["year", "annual_loss", "max_event_loss", "annual_ground_up"]
    assert len(frame) == N_YEARS


def test_to_frame_without_ground_up_keeps_legacy_columns():
    results = SimulationResults(np.zeros(2), np.zeros(2), pd.DataFrame(), n_years=2)
    assert list(results.to_frame().columns) == ["year", "annual_loss", "max_event_loss"]
    assert results.aal_ground_up == results.aal


def test_exceedance_probability_reads_gross(catalog, legacy_frame, vulnerability):
    from natcat.financial import ExceedanceProbability

    results = simulate(catalog, legacy_frame, vulnerability)
    ep = ExceedanceProbability.from_simulation(results)
    assert ep.n_years == N_YEARS
    assert ep.aal == pytest.approx(results.aal)


# -- portfolio inputs -------------------------------------------------------
@pytest.mark.parametrize(
    "make_model",
    [ValueDependentVulnerability.calibrated, WindVulnerability],
    ids=["value_dependent", "wind"],
)
def test_portfolio_and_legacy_frame_agree(catalog, legacy_frame, make_model):
    """A legacy frame and the Portfolio built from it give identical losses.

    ``WindVulnerability()`` has no default construction class, so it only works
    at all when the construction adapter is installed for both input types.
    """
    from_frame = simulate(catalog, legacy_frame, make_model())
    from_portfolio = simulate(catalog, Portfolio.from_dataframe(legacy_frame), make_model())
    assert from_frame.aal > 0.0
    assert np.allclose(from_frame.annual_losses, from_portfolio.annual_losses, rtol=1e-12)
    assert np.allclose(
        from_frame.events["ground_up"], from_portfolio.events["ground_up"], rtol=1e-12
    )


def test_portfolio_input_gets_the_construction_adapter(catalog, legacy_frame):
    """The adapter translates OED codes back to the legacy class names."""
    portfolio = Portfolio.from_dataframe(legacy_frame)
    simulator = LossSimulator(catalog, portfolio, WindVulnerability(), freq="1h")
    adapted = simulator.engine.vulnerability
    assert adapted.construction.tolist() == legacy_frame["construction"].tolist()
    assert adapted.uncertainty is None


def test_construction_adapter_forwards_calibration_hooks(catalog, legacy_frame, vulnerability):
    """``params`` and ``with_params`` reach the wrapped model, re-wrapped."""
    simulator = LossSimulator(catalog, legacy_frame, vulnerability, freq="1h")
    adapted = simulator.engine.vulnerability
    assert adapted.params == vulnerability.params

    name, value = next(iter(vulnerability.params.items()))
    updated = adapted.with_params(**{name: value * 1.5})
    assert type(updated) is type(adapted)
    assert updated.params[name] == pytest.approx(value * 1.5)
    assert np.array_equal(updated.construction, adapted.construction)


def test_no_construction_information_leaves_the_model_alone(catalog):
    """Without construction classes the model keeps its own default."""
    portfolio = Portfolio.from_records(
        LocNumber=["L1", "L2"],
        Latitude=[29.0, 30.0],
        Longitude=[-85.0, -84.8],
        BuildingTIV=[1e6, 2e6],
    )
    model = WindVulnerability("Frame")
    simulator = LossSimulator(catalog, portfolio, model, freq="1h")
    assert simulator.engine.vulnerability is model


def test_legacy_losses_match_the_loss_calculator(catalog, legacy_frame, vulnerability):
    """One event through the simulator equals the legacy LossCalculator path."""
    from natcat.hazards import TropicalCycloneHazard
    from natcat.loss import LossCalculator

    simulator = LossSimulator(catalog, legacy_frame, vulnerability, freq="1h")
    storms = catalog.generate(n_years=N_YEARS)
    storm = storms[storms["storm_id"] == "S0001"].reset_index(drop=True)
    hazard = TropicalCycloneHazard(simulator._process(storm))
    calculator = LossCalculator(hazard, vulnerability)
    calculator.compute(legacy_frame)

    results = simulator.run(N_YEARS, progress=False)
    row = results.events[results.events["storm_id"] == "S0001"].iloc[0]
    assert row["ground_up"] == pytest.approx(calculator.total_loss, rel=1e-12)


def test_rejects_unknown_portfolio_type(catalog, vulnerability):
    with pytest.raises(TypeError, match="Portfolio"):
        LossSimulator(catalog, [1, 2, 3], vulnerability)


def test_rejects_negative_years(catalog, legacy_frame, vulnerability):
    simulator = LossSimulator(catalog, legacy_frame, vulnerability)
    with pytest.raises(ValueError):
        simulator.run(-1)


# -- hazard parameters ------------------------------------------------------
def test_decay_exponent_changes_losses(catalog, legacy_frame, vulnerability):
    """A steeper radial decay shrinks the footprint and so the loss."""
    shallow = simulate(catalog, legacy_frame, vulnerability, hazard_params={"decay_exponent": 0.3})
    steep = simulate(catalog, legacy_frame, vulnerability, hazard_params={"decay_exponent": 0.7})
    assert shallow.aal > 0.0
    assert not np.allclose(shallow.annual_losses, steep.annual_losses)
    assert shallow.aal > steep.aal


def test_hazard_params_reach_the_hazard(catalog, legacy_frame, vulnerability, monkeypatch):
    """Every hazard the run builds is constructed with the given keywords."""
    from natcat.hazards import TropicalCycloneHazard

    seen: list[dict] = []

    def record(track, **kwargs):
        seen.append(kwargs)
        return TropicalCycloneHazard(track, **kwargs)

    monkeypatch.setattr("natcat.loss.simulation.TropicalCycloneHazard", record)
    results = simulate(
        catalog, legacy_frame, vulnerability, hazard_params={"asymmetry_factor": 0.0}
    )
    assert len(seen) == len(results.events)
    assert seen and all(kwargs == {"asymmetry_factor": 0.0} for kwargs in seen)


# -- seeding ----------------------------------------------------------------
def test_seed_reproduces_an_uncertainty_run(catalog, legacy_frame):
    """``seed`` covers the secondary uncertainty, not just the catalog."""
    config = UncertaintyConfig(enabled=True)
    first = simulate(catalog, legacy_frame, LibraryVulnerability(), seed=11, uncertainty=config)
    again = simulate(catalog, legacy_frame, LibraryVulnerability(), seed=11, uncertainty=config)
    other = simulate(catalog, legacy_frame, LibraryVulnerability(), seed=12, uncertainty=config)

    assert first.aal > 0.0
    assert np.array_equal(first.annual_losses, again.annual_losses)
    assert not np.allclose(first.annual_losses, other.annual_losses)


def test_seed_does_not_override_an_explicit_uncertainty_seed(catalog, legacy_frame):
    """A config that carries its own seed keeps it, whatever the run seed is."""
    config = UncertaintyConfig(enabled=True, seed=3)
    first = simulate(catalog, legacy_frame, LibraryVulnerability(), seed=11, uncertainty=config)
    other = simulate(catalog, legacy_frame, LibraryVulnerability(), seed=12, uncertainty=config)

    assert np.array_equal(first.annual_losses, other.annual_losses)


def test_uncertainty_config_is_passed_through_unseeded(catalog, legacy_frame):
    """Without a run seed the configuration reaches the engine untouched."""
    config = UncertaintyConfig(enabled=True)
    simulator = LossSimulator(
        catalog, legacy_frame, LibraryVulnerability(), freq="1h", uncertainty=config
    )
    assert simulator.uncertainty is config


def test_run_seed_fills_in_the_uncertainty_seed(catalog, legacy_frame):
    config = UncertaintyConfig(enabled=True, cv_override=0.4)
    simulator = LossSimulator(
        catalog, legacy_frame, LibraryVulnerability(), freq="1h", seed=11, uncertainty=config
    )
    assert simulator.uncertainty is not config
    assert simulator.uncertainty.seed is not None
    assert simulator.uncertainty.cv_override == 0.4
    assert config.seed is None  # the caller's config is not mutated


# -- tracks -----------------------------------------------------------------
def test_tracks_are_kept_by_default(catalog, legacy_frame, vulnerability):
    results = simulate(catalog, legacy_frame, vulnerability)
    assert set(results.tracks) == {
        (int(row.year), str(row.storm_id)) for row in results.events.itertuples()
    }


def test_keep_tracks_false_drops_the_tracks(catalog, legacy_frame, vulnerability):
    """The interpolated tracks are large; a run can be told not to hold them."""
    results = simulate(catalog, legacy_frame, vulnerability, keep_tracks=False)
    assert not results.events.empty
    assert results.tracks == {}


# -- storm identifiers ------------------------------------------------------
class IntegerIdCatalog(StubCatalog):
    """A catalog whose ``storm_id`` is an integer, as a fitted one's can be."""

    STORMS = ((1, 0, -85.0), (2, 1, -40.0), (3, 2, -84.5))


def test_storm_ids_are_strings_everywhere(legacy_frame, vulnerability):
    """Events, tracks and the sink agree on one string identifier per storm."""
    sink = CollectingSink()
    results = simulate(IntegerIdCatalog(), legacy_frame, vulnerability, sink=sink)

    assert set(results.events["storm_id"]) == {"1", "3"}
    assert set(results.tracks) == {(0, "1"), (2, "3")}
    assert sink.events == [(0, "1"), (2, "3")]


# -- run() guard rails ------------------------------------------------------
def test_zero_years_gives_an_empty_result(catalog, legacy_frame, vulnerability):
    simulator = LossSimulator(catalog, legacy_frame, vulnerability, freq="1h")
    results = simulator.run(0, progress=False)
    assert results.n_years == 0
    assert results.events.empty
    assert results.aal == 0.0
    assert results.annual_losses.shape == (0,)


def test_run_rejects_a_closed_sink_before_generating(catalog, legacy_frame, vulnerability):
    sink = CollectingSink()
    sink.close()
    simulator = LossSimulator(catalog, legacy_frame, vulnerability, freq="1h", sink=sink)
    with pytest.raises(ValueError, match="closed"):
        simulator.run(N_YEARS, progress=False)
    assert catalog.n_generate == 0


def test_a_year_outside_the_simulated_range_raises(legacy_frame, vulnerability):
    class FutureCatalog(StubCatalog):
        def generate(self, n_years=None, n_storms=None):
            return self._track("S0009", 7, -85.0)

    simulator = LossSimulator(FutureCatalog(), legacy_frame, vulnerability, freq="1h")
    with pytest.raises(ValueError, match="year 7"):
        simulator.run(N_YEARS, progress=False)


def test_a_failed_run_clears_the_previous_results(catalog, legacy_frame, vulnerability):
    simulator = LossSimulator(catalog, legacy_frame, vulnerability, freq="1h")
    simulator.run(N_YEARS, progress=False)
    assert simulator.results is not None

    def boom(*args, **kwargs):
        raise RuntimeError("engine failure")

    simulator.engine.compute = boom
    with pytest.raises(RuntimeError, match="engine failure"):
        simulator.run(N_YEARS, progress=False)
    assert simulator.results is None


def test_progress_bar_runs(catalog, legacy_frame, vulnerability):
    """Smoke test for the tqdm branch, which the other tests switch off."""
    simulator = LossSimulator(catalog, legacy_frame, vulnerability, freq="1h")
    results = simulator.run(N_YEARS, progress=True)
    assert not results.events.empty


# -- data centres -----------------------------------------------------------
def test_datacentre_portfolio_gets_business_interruption(catalog, datacentre_portfolio):
    """A curve-library run builds a data-centre model by itself, so BI is non-zero."""
    sink = CollectingSink()
    simulator = LossSimulator(
        catalog, datacentre_portfolio, LibraryVulnerability(), freq="1h", sink=sink
    )
    assert simulator.engine.datacentre is not None

    results = simulator.run(N_YEARS, progress=False)
    bi_total = sum(
        float(result.by_coverage().set_index("coverage").loc[4, "ground_up"])
        for result in sink.results
    )

    assert results.events["ground_up"].sum() > 0.0
    assert bi_total > 0.0
    assert sink.closed


def test_no_datacentre_model_without_data_centres(catalog, legacy_frame):
    """A book with no ``OccupancyCode`` 2306 does not pay for the DC curves."""
    simulator = LossSimulator(catalog, legacy_frame, LibraryVulnerability(), freq="1h")
    assert simulator.engine.datacentre is None


def test_datacentre_construction_failure_degrades(catalog, datacentre_portfolio, caplog):
    """A broken data-centre model is logged and skipped, not raised."""
    import natcat.vulnerability.datacentre as datacentre_module

    def boom(*args, **kwargs):
        raise ValueError("missing DC curve")

    caplog.set_level("WARNING")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(datacentre_module, "DataCentreModel", boom)
        simulator = LossSimulator(catalog, datacentre_portfolio, LibraryVulnerability(), freq="1h")

    assert simulator.engine.datacentre is None
    assert "Data-centre model unavailable" in caplog.text


# -- sinks ------------------------------------------------------------------
def test_null_sink_is_a_no_op(catalog, legacy_frame, vulnerability):
    sink = NullSink()
    results = simulate(catalog, legacy_frame, vulnerability, sink=sink)
    assert sink.n_events == len(results.events)
    sink.close()


@requires_pyarrow
def test_parquet_sink_round_trip(catalog, legacy_frame, vulnerability, tmp_path):
    from natcat.loss import ParquetELTSink, read_elt

    path = tmp_path / "elt.parquet"
    sink = ParquetELTSink(path)
    results = simulate(catalog, legacy_frame, vulnerability, sink=sink)

    assert sink.closed
    elt = read_elt(path)
    assert list(elt.columns) == [
        "year",
        "storm_id",
        "event_id",
        "LocNumber",
        "coverage",
        "ground_up",
        "gross",
    ]
    assert len(elt) == len(results.events) * N_LOCATIONS * 4

    totals = elt.groupby("storm_id")["gross"].sum()
    expected = results.events.groupby("storm_id")["gross"].sum()
    for storm_id, value in expected.items():
        assert totals[storm_id] == pytest.approx(value)


@requires_pyarrow
def test_parquet_sink_writes_one_row_group_per_event(
    catalog, legacy_frame, vulnerability, tmp_path
):
    import pyarrow.parquet as pq

    from natcat.loss import ParquetELTSink

    path = tmp_path / "elt.parquet"
    results = simulate(catalog, legacy_frame, vulnerability, sink=ParquetELTSink(path))
    assert pq.ParquetFile(path).num_row_groups == len(results.events)


@requires_pyarrow
def test_parquet_sink_location_major_order(catalog, legacy_frame, vulnerability, tmp_path):
    from natcat.loss import ParquetELTSink, read_elt

    path = tmp_path / "elt.parquet"
    simulate(catalog, legacy_frame, vulnerability, sink=ParquetELTSink(path, location_major=True))
    first_event = read_elt(path)
    first_event = first_event[first_event["event_id"] == first_event["event_id"].iloc[0]]
    assert first_event["coverage"].tolist()[:4] == [1, 2, 3, 4]


class EmptyResult:
    """A :class:`~natcat.loss.LossResult` stand-in with nothing to write."""

    event_id = "0-S0001"

    @staticmethod
    def to_elt_rows() -> pd.DataFrame:
        return pd.DataFrame(
            {
                "LocNumber": pd.Series(dtype=str),
                "coverage": pd.Series(dtype=int),
                "ground_up": pd.Series(dtype=float),
                "gross": pd.Series(dtype=float),
            }
        )


@requires_pyarrow
def test_unused_parquet_sink_leaves_no_file(tmp_path):
    """Constructing a sink must not create a half-written file."""
    from natcat.loss import ParquetELTSink

    path = tmp_path / "nested" / "elt.parquet"
    sink = ParquetELTSink(path)
    assert not path.exists()
    assert not sink.closed


@requires_pyarrow
def test_closing_an_unwritten_parquet_sink_gives_a_valid_empty_file(tmp_path):
    from natcat.loss import ParquetELTSink, read_elt

    path = tmp_path / "nested" / "elt.parquet"
    ParquetELTSink(path).close()
    elt = read_elt(path)
    assert elt.empty
    assert list(elt.columns) == list(ELT_COLUMNS)


@requires_pyarrow
def test_parquet_sink_counts_events_with_no_rows(tmp_path):
    """An event that produced no rows still counts towards ``n_events``."""
    from natcat.loss import ParquetELTSink, read_elt

    path = tmp_path / "elt.parquet"
    with ParquetELTSink(path) as sink:
        sink.write(EmptyResult(), year=0, storm_id="S0001")
        assert sink.n_events == 1
        assert sink.n_rows == 0
    assert read_elt(path).empty


@requires_pyarrow
def test_parquet_sink_rejects_writing_after_close(tmp_path):
    from natcat.loss import ParquetELTSink

    sink = ParquetELTSink(tmp_path / "elt.parquet")
    sink.close()
    sink.close()  # idempotent
    with pytest.raises(ValueError, match="closed"):
        sink.write(None, year=0, storm_id="S0001")


@requires_pyarrow
def test_parquet_sink_is_a_context_manager(tmp_path):
    from natcat.loss import ELTSink, ParquetELTSink

    with ParquetELTSink(tmp_path / "elt.parquet") as sink:
        assert isinstance(sink, ELTSink)
    assert sink.closed
