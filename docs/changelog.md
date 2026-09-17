# Changelog

All notable changes to NatCat are documented on this page.

## Unreleased &#8212; 0.2.0: OED exposure, a curve library and data centres

NatCat grows from a single-curve research model into something a small insurer or MGA could point
at a real book: exposure is [OED](https://github.com/OasisLMF/ODS_OpenExposureData)-native,
vulnerability is a versioned YAML curve library with per-entry provenance, losses are per coverage
and net of location policy terms, and **data centres** are the first occupancy to get genuine
modelling effort. Everything written for natcat &lt; 0.2 keeps working: a plain DataFrame portfolio
still runs through `LossCalculator` and `LossSimulator` unchanged, and the legacy ground-up numbers
are regression-tested to be bit-for-bit identical.

### Added

- **`natcat.exposure.Portfolio`: OED-native exposure.** Holds OED column names verbatim
  (`LocNumber`, `Latitude`, `BuildingTIV`, `LocDed1Building`, ...) and exposes typed numpy arrays,
  so nothing downstream reads a DataFrame column by name. Fills defaults, validates coordinates,
  TIVs, key uniqueness and the extension columns, and pools OED occupancy / construction codes into
  the model classes `RES`, `COM`, `IND`, `DC`, `UNK` via `natcat/exposure/data/oed_codes.yaml`.
  Constructors: `Portfolio(frame)`, `from_oed(csv)`, `from_records(...)`, `from_dataframe(legacy)`
  and the exact inverse `to_legacy_frame()`. See [Data model](user-guide/data-model.md#portfolio-oed).
- **Four natcat extension columns** for data-centre resilience, which OED has no field for:
  `NatCatTier`, `NatCatOnsitePowerType`, `NatCatOnsiteCapacityFrac`, `NatCatFuelHours`. Blanks are
  filled per column from the Uptime-Institute tier defaults.
- **Data-centre exposure**: `synthetic_datacentre_portfolio` (documented placeholder value model
  driven by IT capacity in MW) and `osm_datacentre_portfolio`/`load_osm_datacentres` (real
  geometry from the Overpass API, disk-cached, ODbL-attributed, synthetic values on top).
- **`natcat.vulnerability.curve_library`: a versioned YAML curve library.** `Curve`,
  `ModifierTable`, `CurveLibrary` and `LibraryVulnerability`, keyed by
  `(peril, model class, coverage, component)`, with four forms (`logistic`, `value_logistic`,
  `table`, `derived`), multiplicative modifiers keyed on exposure columns, a fallback chain ending
  at the calibrated `UNK` curve, a `NATCAT_CURVES` override and `provenance()`. **Every entry
  carries its own `source`, `version` and `notes`**; a missing one is a load error, and entries
  tagged `placeholder` trigger one aggregated warning. See
  [Curve library](methodology/curve-library.md).
- **Evidence-based wind curves** (`wtc_v1.yaml`, `library_version 2026.09.2`): building and
  contents curves for `RES`, `COM` and `IND` fitted to FEMA Hazus 5.1 damage-and-loss functions,
  three data-centre component curves, per-class year-built modifiers, the calibrated
  value-dependent curve as the `UNK` building fallback, and a borrowed commercial contents relation
  for `UNK` contents so that the calibrated *building* curve is never charged to `ContentsTIV`.
- **`natcat.vulnerability.datacentre`: the three-component data-centre model.** Envelope (coverage
  1), outdoor M&E yard (coverage 2) and IT contents derived from the envelope (coverage 3), plus an
  explicit **downtime model** for business interruption: grid outage from site wind, on-site
  generation with fuel autonomy and resupply, per-component restoration and failure thresholds,
  integrated exactly over each location's indemnity window to give `bi_days`. `DataCentreParams`,
  `DataCentreModel.components()/downtime()/coverage_losses()/describe()`. See
  [Data-centre model](methodology/data-centre.md) and the
  [assumptions page](methodology/data-centre-assumptions.md).
- **`natcat.vulnerability.uncertainty`: secondary uncertainty.** A mean-preserving beta
  distribution around the MDR with one `cv` per curve, sampled by inverse transform from **one
  uniform per location per event** shared across every coverage and component of that location.
  `UncertaintyConfig(enabled, seed, cv_override)`; deterministic remains the default and skips the
  sampling entirely.
- **`natcat.financial.terms`: OED location policy terms.** `apply_location_terms`, `has_terms` and
  `terms_waterfall` apply per-coverage and site (coverage 6) deductibles and limits — flat and
  percent-of-TIV — pro-rating the site result back to the coverages so the gross columns stay
  additive. Percent-of-loss raises `NotImplementedError` naming the offending `LocNumber` values,
  and `check_type_codes` runs that portfolio-constant validation once for a caller applying terms
  event after event. See [Financial terms](user-guide/financial-terms.md).
- **`natcat.loss.LossEngine` / `LossResult`: the per-coverage loss engine.** Computes a footprint
  over the portfolio, routes `is_datacentre` rows to the data-centre model and the rest to the
  curve library, applies the terms and the `LocPerilsCovered` mask, and returns per-location
  ground-up and gross loss per coverage plus `bi_days`. `by_coverage()`, `by_model_class()`,
  `to_legacy_frame()`, `to_elt_rows()` and `library_version`. The peril loop is OED-keyed;
  anything but `WTC` raises `NotImplementedError` before a number is computed.
- **`natcat.loss.sink`: event loss tables.** `ParquetELTSink` streams per-location, per-coverage
  rows one row group per event, so memory does not grow with the number of events; `NullSink` and
  the tiny `ELTSink` protocol for custom destinations; `read_elt` to read one back. Needs
  `pyarrow`: `pip install "natcat[elt]"`.
- Documentation: [Curve library](methodology/curve-library.md),
  [Data-centre model](methodology/data-centre.md),
  [Data-centre assumptions](methodology/data-centre-assumptions.md),
  [Data-centre portfolios](user-guide/data-centre-portfolio.md),
  [Financial terms](user-guide/financial-terms.md), a rewritten
  [limitations page](methodology/limitations.md), and notebook
  [05 &#8212; Data-centre portfolio](notebooks/05_data_centre_portfolio.ipynb).

### Changed

- **`LossCalculator.compute` accepts a `Portfolio`** and then delegates to `LossEngine`, returning a
  `LossResult`; a legacy DataFrame follows the old path and returns the old frame, unchanged.
- **`LossSimulator` accepts a `Portfolio` or a legacy frame** and gained keyword-only
  `hazard_params`, `datacentre`, `uncertainty`, `sink`, `apply_terms` and `keep_tracks`. `SimulationResults.events`
  now carries `ground_up` and `gross`; `loss` is kept as an alias of `gross`, and
  `annual_losses`/EP curves are built on gross loss. On a portfolio without terms the two are equal,
  so existing runs are unaffected.
- `natcat.exposure`, `natcat.vulnerability`, `natcat.loss`, `natcat.financial` and the top-level
  `natcat` namespace export the new classes.
- `pyproject.toml`: `pyyaml` is a dependency, `elt = ["pyarrow"]` a new extra, and the curve library
  and OED code tables ship as package data.

### Deprecated

- **`natcat.financial.EventResult` and `YearResult`** emit a `DeprecationWarning` and will be
  **removed in 0.3**. They predate the loss engine and were never wired into the pipeline; their
  gross/ceded split describes a reinsurance structure NatCat does not model yet. Use
  `SimulationResults.events` for per-event losses, `LossResult` for the per-location, per-coverage
  detail behind one event, and `SimulationResults.annual_losses` for per-year aggregates. A treaty
  layer on the event loss table will take over the ceded/retained question.

## 0.1.0 &#8212; first packaged release

The flat, notebook-oriented `src/` collection (imported via `sys.path.append('../src')`) has been
refactored into an installable package, `natcat` (`pip install -e .`), with a clean, stable public
API, a documentation site, and a test suite.

### Added

- `natcat.calibration`: `load_observed_losses`/`normalise_losses` for observed storm-loss tables
  (the bundled NHC US-landfall CSV, GDP-normalised to an exposure reference year by default),
  `prepare_inputs`/`cases_from_inputs`/`save_inputs`/`load_inputs` for cacheable, hazard-independent
  per-storm inputs (`CaseInput`: track + regional exposure), `build_cases`/`save_cases`/`load_cases`
  as a footprint-included shorthand (`StormCase`), and `Calibrator`/`CalibrationResult` to fit a
  vulnerability model's parameters against them with `scipy.optimize.differential_evolution` plus a
  local polish. See `scripts/calibrate.py`, [Calibration](user-guide/calibration.md) and
  [Calibration methodology](methodology/calibration.md).
- `natcat.calibration.calibrate_hazard_grid`/`HazardGridResult`: an outer loop over the Rankine
  decay exponent and motion-asymmetry factor that recomputes every storm's footprint and refits the
  vulnerability at each grid point, so the hazard shape itself can be chosen by calibrated fit
  quality rather than assumed. See [Calibration methodology](methodology/calibration.md#hazard-parameter-grid).
- `ValueDependentVulnerability`: a logistic wind vulnerability curve whose half-damage wind speed
  varies with the log of exposure tile value, the model `natcat.calibration` is designed to fit.
  `ValueDependentVulnerability.calibrated()`/`CALIBRATED_PARAMS` ship the parameters fitted against
  the bundled 19-storm set (typical factor error 1.89x) as a ready-to-use model, no calibration run
  required.
- `VulnerabilityModel.damage_ratio` gained a `tiv` keyword (ignored by `WindVulnerability`, used by
  `ValueDependentVulnerability`); `WindVulnerability`/`ValueDependentVulnerability` gained
  `params`/`with_params` to expose and update their calibratable scalars, the interface
  `Calibrator` optimises over.
- `natcat.tracks.processing.willoughby_rmw`: the Willoughby, Darling & Rahn (2006) radius-of-
  maximum-wind relation (intensity + latitude), now the default for `fill_missing_rmw`/
  `prepare_track` (`rmw_method="willoughby"`); the previous intensity-class step table survives as
  `method="step"`.
- `plotting.plot_calibration` (modelled vs. observed loss, before/after),
  `plotting.plot_value_dependent_curves` (calibrated damage-ratio curves by tile value), and
  `plotting.plot_hazard_grid` (calibrated factor error heat map over the hazard-parameter grid).
- `natcat.stochastic.decay.LandDecayModel`: an exponential inland-decay model (wind relaxing to a
  background value rather than to zero, after Kaplan & DeMaria 1995), fitted by least squares to
  the historical landfalls; `extract_landfall_segments` collects the over-land fixes it is fitted
  on. `LandDecayModel.from_rate` reconstructs the legacy multiplicative rule with no background
  wind. See [Stochastic track generator: Inland decay](methodology/stochastic-track-generator.md#inland-decay).
- `plotting.plot_land_decay`: observed inland decay by landfall-intensity class against the fitted
  `LandDecayModel` curve (and, dashed, the legacy rule). New figure `land_decay.png`
  (`scripts/make_figures.py`), used on the stochastic track generator methodology page.
- Installable package layout: `natcat/{data, tracks, hazards, vulnerability, exposure, loss,
  stochastic, financial, plotting, utils}`, each module with a docstring and explicit `__all__`.
- Top-level re-exports from `natcat/__init__.py`: `TropicalCycloneHazard`, `WindVulnerability`,
  `LossCalculator`, `LossSimulator`, `SyntheticTCCatalog`, `ExceedanceProbability`,
  `load_best_track`, `synthetic_portfolio`.
- Test suite (`tests/`) covering geo/unit utilities, ATCF parsing, track processing, the wind
  field, hazard/vulnerability models, loss calculation, the stochastic model, and financial
  metrics; offline-safe via `pytest.skip` when historical fixture data is absent.
- This documentation site (MkDocs Material, `mkdocstrings` API reference, worked example
  notebooks).
- `NATCAT_DATA_DIR` environment variable for explicit data-directory configuration.

### Changed

- **Calibrated hazard defaults.** `DEFAULT_DECAY_EXPONENT` (2.0 &rarr; 0.5) and
  `DEFAULT_ASYMMETRY_FACTOR` (0.5 &rarr; 0.3) in `natcat.hazards.wind_field` are now the winning
  point of the hazard-parameter grid, calibrated against 19 US landfalls (typical factor error
  improved from 4.35x to 1.89x). The pre-calibration values remain available by passing them
  explicitly.
- **RMW fill defaults to the Willoughby relation.** `fill_missing_rmw`/`prepare_track` default to
  `method`/`rmw_method="willoughby"` instead of the intensity-class step table, which gave every
  Category 4+ storm a flat 25 nm RMW when observed values (e.g. Hurricane Michael, 6&#8211;10 nm)
  were often far smaller &#8212; a real problem for the many pre-2005 best tracks that carry no
  observed RMW at all.
- **Catalog fitting no longer truncates historical tracks.** `SyntheticTCCatalog` fits its genesis
  and transition models on each historical track's full life cycle, including the post-landfall
  decay phase; `truncate_after_hurricane` truncation is still applied by `LossSimulator` when
  losses are evaluated. The transition model needs the full life cycle to learn realistic
  state-to-state transitions.
- **Inland decay fitted from data instead of a fixed 0.92/h multiplier.** `SyntheticTCCatalog`
  now defaults to `land_decay=None`, which fits a `LandDecayModel` (decay rate and background
  wind) to the historical landfalls during `fit()`; a step that crosses the coast is split between
  the land rule and the sampled water delta rather than applying either one in full
  (`stochastic.transitions.step_track`); a storm that has spent `land_remnant_hours` (default 24 h)
  over land below `remnant_wind_kt` (default 34 kt) is now terminated as a spent remnant. The old
  rule (multiply by 0.92 per hour, no background wind, terminate at 15 kt) had an RMSE of 21 kt and
  a +19 kt bias against the historical landfalls, versus 8.7 kt for the fitted model; over the
  contiguous US, mean hours over land at hurricane force per landfalling storm rose from 0.8
  (old synthetic) to 2.1 (new), against 2.8 observed. The pre-fit legacy rule is still available
  via `land_decay=0.92` (or any `LandDecayModel.from_rate` factor).
- **`ValueDependentVulnerability.DEFAULT_BOUNDS` are now physical**, not merely wide: `threshold_kt`
  34&#8211;55 kt, `v50_ref` 80&#8211;180, `v50_slope` &#8722;10..30, `k` 0.05&#8211;0.30, `scale`
  0.05&#8211;1, so the optimiser cannot compensate a biased hazard footprint with an implausible
  damage curve.
- **Tracks are truncated after the last hurricane-strength fix** (`truncate_after_hurricane`,
  default on in `prepare_track`, `load_best_track` and `LossSimulator`). The decaying
  post-landfall phase carries observed radii of maximum wind of 100 nm and more, which the
  Rankine vortex turned into trace damage far from the track (for Michael: coastal Georgia from a
  45 kt tropical storm over South Carolina).
- **Track interpolation defaults to 5 minutes** (`DEFAULT_TRACK_FREQ`), restoring the pre-refactor
  behaviour of the single-event pipeline. The hazard footprint is a maximum over discrete track
  positions, so the 1-hour default introduced during the refactor under-sampled compact,
  fast-moving storms (Hurricane Michael's loss halved and the footprint broke up into rings).
- **Footprint maps redrawn.** `plot_footprint` and `animate_footprint` size markers to the
  exposure grid (`tiling_marker_size`), draw weak locations first, hide damage ratios at or below
  0.1 % (`min_value`) and use a pale-to-red colour scale, so trace damage in the tropical-storm
  fringe no longer appears as a solid yellow field.
- **Vectorised wind field.** `max_wind_footprint`/`max_wind_history` replace a Python
  `DataFrame.iterrows()` loop with `(T, N)` broadcasting in bounded chunks; footprint computation
  no longer scales with a per-timestamp Python loop.
- **Fixed time-evolution complexity.** `TropicalCycloneHazard.compute_intensity_history` computes
  the wind field once as a cumulative running maximum (`numpy.maximum.accumulate`) instead of
  recomputing the full footprint at every timestamp (previously \(O(T^2 N)\)).
- **Rewritten exceedance-probability engine.** `ExceedanceProbability` replaces
  `ExceedenceProbabilityCalculator`: fixes a duplicate method definition, vectorises `aep`/`oep`
  over an array of thresholds, removes a list-minus-numpy-scalar bug in the GPD excess
  calculation, and no longer reads a simulation object's private `_results`.
- **Seeded, reproducible stochastic model.** `SyntheticTCCatalog` threads a single
  `numpy.random.Generator` through genesis sampling, KNN neighbor choice, transition draws and
  Poisson sampling; a fixed `seed` now actually reproduces a run (previously silently ignored in
  favor of global `numpy.random` calls).
- **De-duplicated best-track parsing.** `read_best_track` drops duplicate rows per timestamp
  (B-deck repeats each fix once per wind-radius threshold), fixing interpolation failures on
  duplicate x-values.
- **Pure track processing.** `interpolate_track` and related functions no longer mutate the input
  DataFrame or rely on `SettingWithCopy`-prone assignment.
- Renamed for clarity: `velocity_kt` &rarr; `translation_speed_kt`, `bearing_deg` &rarr;
  `heading_deg`, `check_a_deck_quality` &rarr; `validate_track`, "exceedence"/"emperical" spelling
  fixed to "exceedance"/"empirical" throughout.
- `LossCalculator.total_loss` raises `RuntimeError` (not `AttributeError`) when accessed before
  `compute()`.
- `WindVulnerability` raises `ValueError` (listing known construction types) for an unknown
  construction type, instead of silently falling back to default parameters.
- Single implementation of LitPop exposure loading (`natcat.exposure.litpop`), removing the
  duplicate previously split across `portfolio/generate.py` and
  `preprocessing/tropical_cyclone/exposure.py`; `climada` is imported lazily.
- **OEP clipped to AEP.** `ExceedanceProbability.oep`/`loss_at_return_period(kind="oep")` clip the
  occurrence curve to the annual curve (never returning an OEP loss greater than the AEP loss at
  the same return period) for consistency between the two, logging a warning whenever the clip
  binds &#8212; an artefact of fitting independent GPD tails to each.
- **`max_hours` is now in hours**, not days; `SyntheticTCCatalog(..., max_hours=720)` is the new
  default (previously a day-count parameter with an implicit unit mismatch).
- `SyntheticTCCatalog`/`step_track` gained `max_wind_kt=185.0` and `max_rmw_nm=150.0`, physical
  caps applied at every Markov step so the unbounded random walk cannot drift past the strongest
  recorded storm or grow an implausible radius of maximum wind; genesis values are copied directly
  from the historical record and are not affected by these caps.
- All documentation and README figures regenerated with the `natcat.plotting` house style.

### Fixed

- Empty-input handling: zero synthetic genesis points, zero storms in a Poisson-sampled year, and
  empty per-year event concatenation no longer raise.
- Network requests (`download_best_track`, `download_a_deck`, `download_archive`) now set an
  explicit `timeout`, call `raise_for_status()`, and raise `FileNotFoundError`/`RuntimeError` with
  the failing URL instead of silently returning `None`.
- Removed a bare `except:` in track preparation.
- `np.float_` (removed in NumPy 2) replaced with `np.float64` throughout.
- `spatial_loss`'s hard-coded `tiv > 1e8` filter is now a `min_tiv` parameter.
- `storm_per_year` no longer mutates the DataFrame passed to it.

### Removed

- `src/` as an import path; superseded modules preserved verbatim under `legacy/` for reference.
- Unused imports and the unused `DateTime` export from `hazards.base`.
- `TropicalCycloneHazard.compute_intensity_over_time` (incorrect docstring, unused, superseded by
  `compute_intensity_history`).
