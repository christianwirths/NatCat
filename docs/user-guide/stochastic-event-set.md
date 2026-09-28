# Stochastic event set

Fit the empirical Markov track model on the historical archive, generate a synthetic catalog, and
simulate portfolio losses over many years.

## Fit the catalog

```python
from natcat.stochastic import SyntheticTCCatalog

catalog = SyntheticTCCatalog(seed=42).fit("data/raw")   # every b<basin>*.dat, prepared at 3 h
```

`fit` builds four sub-models, exposed as attributes:

*Table: Sub-models `SyntheticTCCatalog.fit` builds; no units.*

| Attribute | Model |
|---|---|
| `catalog.genesis` | `GenesisModel`: KDE over historical first fixes, land rejection, KNN(5) intensity and RMW |
| `catalog.transitions` | `TransitionModel`: empirical Markov transitions per 2°×2° grid cell |
| `catalog.frequency` | `PoissonFrequency`: storms per year at the historical mean |
| `catalog.land_decay` | `LandDecayModel`: inland decay fitted to historical landfalls |

The constructor options (all keyword-only) and their defaults are in the [reference](#reference)
below. `land_decay=None` fits the decay model. Pass
`LandDecayModel(rate_per_h=0.095, floor_kt=26.7)` for a literature value (Kaplan & DeMaria 1995),
or `land_decay=0.92` for the legacy multiplicative rule. See
[inland decay](../methodology/stochastic-track-generator.md#inland-decay).

![Historical genesis points and the fitted KDE](../assets/figures/genesis_points.png#only-light){ width="100%" }
![Historical genesis points and the fitted KDE](../assets/figures/genesis_points_dark.png#only-dark){ width="100%" }
*Figure: historical Atlantic genesis locations (1900–2020) used to fit the genesis KDE.*

`seed` creates one `numpy.random.Generator` that drives genesis, KNN selection, transitions and
Poisson sampling. The stochastic module makes no global `np.random` calls, so a seed reproduces
the catalog exactly.

## Generate storms

```python
events = catalog.generate(n_storms=5000)   # a fixed number of storms
events = catalog.generate(n_years=1000)    # storm count per year drawn from the Poisson rate
```

The result has columns `storm_id`, `year` (with `n_years`), `time`, `latitude`, `longitude`,
`max_wind_speed_kt`, `radius_max_wind_nm`, `translation_speed_kt`, `heading_deg`, `hour`. Zero
storms gives an empty frame with these columns.

![Sample of synthetic tropical cyclone tracks](../assets/figures/synthetic_tracks.png#only-light){ width="100%" }
![Sample of synthetic tropical cyclone tracks](../assets/figures/synthetic_tracks_dark.png#only-dark){ width="100%" }
*Figure: synthetic Atlantic tracks from the empirical Markov walk.*

## Simulate losses

```python
from natcat.exposure import synthetic_portfolio
from natcat.loss import LossSimulator
from natcat.vulnerability import EmanuelVulnerability

portfolio = synthetic_portfolio(n=500, bounds=(28.0, 31.5, -87.5, -83.5), seed=1)
vulnerability = EmanuelVulnerability.calibrated()
simulator = LossSimulator(catalog, portfolio, vulnerability, buffer_deg=5.0, seed=7)
results = simulator.run(n_years=1000, progress=True)
```

*Table: `LossSimulator` options; `buffer_deg` in degrees, `freq` a pandas time step, winds in kt.*

| Option | Default | Effect |
|---|---|---|
| `buffer_deg` | `5.0` | Pads the portfolio bounding box; storms that never enter it are skipped before any hazard is built |
| `freq` | `"5min"` | Step the 3-hourly synthetic tracks are interpolated to. Coarser steps under-sample compact storms and bias loss low ([temporal sampling](../methodology/wind-field.md#temporal-sampling)) |
| `truncate_after_hurricane` | `False` | `True` cuts each track after its last fix ≥ 64 kt; storms that never reach 64 kt run in full |
| `hazard_params` | `None` | Forwarded to every `TropicalCycloneHazard`. `{"decay_exponent": 0.7}` forces one exponent instead of the fitted intensity-dependent relation; `{"land_surface": land}` switches on the [land surface](../methodology/land-surface.md) (pair it with `EmanuelVulnerability.calibrated("land_sustained_1min")`) |
| `apply_terms` | `True` | Apply location deductibles and limits to get gross loss |
| `datacentre`, `uncertainty` | `None` | Data-centre model and secondary uncertainty for the loss engine |
| `sink` | `None` | Destination for per-location, per-coverage rows (see below) |
| `keep_tracks` | `True` | Keep every processed track in `results.tracks` |

*Table: Effect of the track step `freq` on the Florida LitPop portfolio, 50 simulated years, same
seed; losses in billion USD, run time relative to `"1h"`.*

| `freq` | AAL (B USD) | Second-largest annual loss (B USD) | Run time (× `"1h"`) |
|---|---|---|---|
| `"1h"` | 3.8 | 41 | 1 |
| `"15min"` | 4.6 | 56 | 3 |
| `"5min"` (default) | 4.9 | 62 | 8 |

Use `"1h"` for exploration and the default for any number you quote.

`truncate_after_hurricane` defaults to `False`. The calibrated damage function is zero below
50 kt, so the decaying post-landfall phase adds no spurious trace damage, while truncating it
drops real tropical-storm loss. `True` restores the natcat 0.1 behaviour.

## `SimulationResults`

*Table: Attributes of `SimulationResults`; losses in the portfolio currency (USD for the bundled
portfolios).*

| Attribute | Type | Description |
|---|---|---|
| `annual_losses` | `NDArray (n_years,)` | Aggregate gross loss per year |
| `max_event_losses` | `NDArray (n_years,)` | Largest single-event gross loss per year (0 if none) |
| `events` | `pd.DataFrame` | `year`, `storm_id`, `ground_up`, `gross`, `loss`; one row per event that reached the portfolio |
| `tracks` | `dict[(year, storm_id)] -> DataFrame` | Processed track of every such storm (empty with `keep_tracks=False`) |
| `n_years` | `int` | Number of simulated years |
| `ground_up_annual_losses` | `NDArray (n_years,)` | Aggregate ground-up loss per year |
| `aal`, `aal_ground_up` | `float` | Average annual gross and ground-up loss |
| `to_frame()` | `pd.DataFrame` | Per-year table |

```python
print(f"AAL: ${results.aal:,.0f}")
print(f"Years with a loss: {(results.annual_losses > 0).mean():.1%}")
```

![Distribution of simulated annual losses](../assets/figures/annual_loss_distribution.png#only-light){ width="100%" }
![Distribution of simulated annual losses](../assets/figures/annual_loss_distribution_dark.png#only-dark){ width="100%" }
*Figure: histogram of `annual_losses` over 1,000 simulated years.*

## Gross losses and the event loss table

The simulator runs every storm through the loss engine, so it accepts an OED `Portfolio` or a
legacy frame. `events["ground_up"]` is before policy terms and `events["gross"]` after;
`annual_losses`, `max_event_losses` and the EP curves are gross. `events["loss"]` is an alias of
`gross` for natcat < 0.2 code. Without terms the two are identical. See
[Policy terms](financial-terms.md).

Only per-event totals stay in memory. Per-location, per-coverage rows go to an optional `sink`;
`ParquetELTSink` writes one row group per event and needs `pip install "natcat[elt]"`.

```python
from natcat.loss import LossSimulator, ParquetELTSink, read_elt

with ParquetELTSink("elt.parquet") as sink:
    results = LossSimulator(catalog, portfolio, vulnerability, seed=7, sink=sink).run(n_years=1000)

elt = read_elt("elt.parquet")   # year, storm_id, event_id, LocNumber, coverage, ground_up, gross
elt.groupby("coverage")["gross"].sum()
```

Continue to [Financial metrics](financial-metrics.md) for EP curves, return periods and AAL.

## Reference

*Table: Stochastic-catalog and simulator signatures; winds in kt, RMW in nm, times in hours,
`grid_size` in degrees.*

| Signature | Returns |
|---|---|
| `SyntheticTCCatalog(*, basin="al", grid_size=2.0, time_step_h=3.0, max_hours=720, n_neighbors=5, min_wind_kt=15.0, land_decay=None, land_remnant_hours=24.0, remnant_wind_kt=34.0, land_rmw_growth=1.02, max_wind_kt=185.0, max_rmw_nm=150.0, seed=None)` | catalog |
| `catalog.fit(data_dir, *, progress=False, max_files=None)` | `self` |
| `catalog.generate(n_storms=None, n_years=None, *, progress=False)` | catalog DataFrame |
| `catalog.save(path)` / `SyntheticTCCatalog.load(path)` | pickle round trip |
| `LossSimulator(catalog, portfolio, vulnerability, *, buffer_deg=5.0, freq="5min", truncate_after_hurricane=False, seed=None, hazard_params=None, datacentre=None, uncertainty=None, sink=None, apply_terms=True, keep_tracks=True)` | simulator |
| `simulator.run(n_years, *, progress=True)` | `SimulationResults` |
| `ParquetELTSink(path, *, compression="zstd", location_major=False)` | ELT sink |
| `read_elt(path)` | event loss table |

Full signatures: [API reference](../api/stochastic.md).
