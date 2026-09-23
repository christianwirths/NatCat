# Changelog

## Unreleased: 0.2.0, OED exposure, curve library and data centres

Exposure is [OED](https://github.com/OasisLMF/ODS_OpenExposureData)-native, vulnerability is a
versioned YAML curve library, losses are per coverage and net of location terms, and data centres
have their own model. Legacy DataFrame portfolios still run through `LossCalculator` and
`LossSimulator`; legacy ground-up numbers are regression-tested to be bit-for-bit identical.

### Added

- `natcat.exposure.Portfolio`: OED columns verbatim, typed numpy accessors, defaults and
  validation (coordinates, TIVs, key uniqueness, extension columns). Pools occupancy and
  construction codes into `RES`, `COM`, `IND`, `DC`, `UNK` via `oed_codes.yaml`. Constructors
  `Portfolio(frame)`, `from_oed`, `from_records`, `from_dataframe`; inverse `to_legacy_frame()`.
  See [Data model](user-guide/data-model.md#portfolio-oed).
- Extension columns `NatCatTier`, `NatCatOnsitePowerType`, `NatCatOnsiteCapacityFrac`,
  `NatCatFuelHours`; blanks filled from Uptime Institute tier defaults.
- Data-centre exposure: `synthetic_datacentre_portfolio` (placeholder value model driven by IT
  capacity in MW); `osm_datacentre_portfolio` / `load_osm_datacentres` (Overpass API geometry,
  disk-cached, ODbL-attributed, synthetic values).
- `natcat.vulnerability.curve_library`: `Curve`, `ModifierTable`, `CurveLibrary`,
  `LibraryVulnerability`, keyed by `(peril, model class, coverage, component)`. Forms `logistic`,
  `value_logistic`, `table`, `derived`; multiplicative modifiers on exposure columns; fallback
  chain ending at the calibrated `UNK` curve; `NATCAT_CURVES` override; `provenance()`. Every
  entry requires `source`, `version` and `notes`; `placeholder` entries raise one aggregated
  warning. See [Curve library](methodology/curve-library.md).
- Wind curves `wtc_v1.yaml` (`library_version 2026.09.2`): `RES`, `COM`, `IND` building and
  contents curves fitted to FEMA Hazus 5.1; three data-centre component curves; per-class
  year-built modifiers; the calibrated value-dependent curve as `UNK` building fallback; a
  commercial contents relation for `UNK` contents.
- `natcat.vulnerability.datacentre`: envelope (coverage 1), outdoor M&E yard (2), IT contents
  derived from the envelope (3), and a downtime model for BI (grid outage from site wind, on-site
  generation with fuel autonomy and resupply, per-component restoration and failure thresholds,
  integrated over the indemnity window to `bi_days`). `DataCentreParams`,
  `DataCentreModel.components()/downtime()/coverage_losses()/describe()`. See
  [Data-centre model](methodology/data-centre.md) and
  [assumptions](methodology/data-centre-assumptions.md).
- `natcat.vulnerability.uncertainty`: mean-preserving beta secondary uncertainty, one `cv` per
  curve, one uniform per location per event shared across coverages and components.
  `UncertaintyConfig(enabled, seed, cv_override)`; off by default.
- `natcat.financial.terms`: `apply_location_terms`, `has_terms`, `terms_waterfall`,
  `check_type_codes`. Per-coverage and site (coverage 6) deductibles and limits, flat and % of
  TIV; site result pro-rated back to coverages. % of loss raises `NotImplementedError` naming the
  `LocNumber`s. See [Financial terms](user-guide/financial-terms.md).
- `natcat.loss.LossEngine` / `LossResult`: per-location ground-up and gross loss per coverage
  plus `bi_days`; data centres routed to their model; terms and `LocPerilsCovered` applied.
  `by_coverage()`, `by_model_class()`, `to_legacy_frame()`, `to_elt_rows()`,
  `library_version`. Perils other than `WTC` raise `NotImplementedError`.
- `natcat.loss.sink`: `ParquetELTSink` (one row group per event, constant memory), `NullSink`,
  the `ELTSink` protocol, `read_elt`. Needs `pip install "natcat[elt]"`.
- Docs: [Curve library](methodology/curve-library.md),
  [Data-centre model](methodology/data-centre.md),
  [Data-centre assumptions](methodology/data-centre-assumptions.md),
  [Data-centre portfolios](user-guide/data-centre-portfolio.md),
  [Financial terms](user-guide/financial-terms.md), rewritten
  [limitations](methodology/limitations.md), notebook
  [05](notebooks/05_data_centre_portfolio.ipynb).

### Changed

- `LossCalculator.compute` accepts a `Portfolio` and returns a `LossResult`; a legacy frame
  returns the old frame.
- `LossSimulator` accepts a `Portfolio` or legacy frame; new keyword-only `hazard_params`,
  `datacentre`, `uncertainty`, `sink`, `apply_terms`, `keep_tracks`. `SimulationResults.events`
  has `ground_up` and `gross` (`loss` aliases `gross`); `annual_losses` and EP curves are gross.
  Without terms the two are equal.
- `natcat.exposure`, `natcat.vulnerability`, `natcat.loss`, `natcat.financial` and `natcat`
  export the new classes.
- `pyproject.toml`: `pyyaml` dependency, `elt = ["pyarrow"]` extra, curve library and OED code
  tables shipped as package data.

### Deprecated

- `natcat.financial.EventResult` and `YearResult` warn and will be removed in 0.3. Use
  `SimulationResults.events`, `LossResult` and `SimulationResults.annual_losses`. A treaty layer
  on the event loss table will replace their ceded/retained split.

## 0.1.0: first packaged release

The `src/` notebook collection became the installable `natcat` package with a public API,
documentation site and test suite.

### Added

- `natcat.calibration`: `load_observed_losses` / `normalise_losses` (bundled NHC US-landfall
  CSV, GDP-normalised by default); `prepare_inputs`, `cases_from_inputs`, `save_inputs`,
  `load_inputs` (`CaseInput`); `build_cases`, `save_cases`, `load_cases` (`StormCase`);
  `Calibrator` / `CalibrationResult` (differential evolution plus local polish). See
  `scripts/calibrate.py`, [Calibration](user-guide/calibration.md) and
  [methodology](methodology/calibration.md).
- `calibrate_hazard_grid` / `HazardGridResult`: grid over Rankine decay exponent and asymmetry
  factor, refitting vulnerability at each point. See
  [hazard grid](methodology/calibration.md#hazard-parameter-grid).
- `ValueDependentVulnerability`: logistic curve whose half-damage wind varies with log tile value;
  `calibrated()` / `CALIBRATED_PARAMS` ship the 19-storm fit (typical factor error 1.89x).
- `VulnerabilityModel.damage_ratio(tiv=...)`; `params` / `with_params` on `WindVulnerability` and
  `ValueDependentVulnerability`.
- `natcat.tracks.processing.willoughby_rmw` (Willoughby, Darling & Rahn 2006), default for
  `fill_missing_rmw` / `prepare_track`; the step table remains as `method="step"`.
- `plotting.plot_calibration`, `plot_value_dependent_curves`, `plot_hazard_grid`.
- `natcat.stochastic.decay.LandDecayModel` (exponential decay to a background wind, after Kaplan &
  DeMaria 1995) fitted to historical landfalls; `extract_landfall_segments`;
  `LandDecayModel.from_rate` for the legacy rule. See
  [inland decay](methodology/stochastic-track-generator.md#inland-decay).
- `plotting.plot_land_decay` and figure `land_decay.png`.
- Package layout `natcat/{data, tracks, hazards, vulnerability, exposure, loss, stochastic,
  financial, plotting, utils}`, each with a docstring and `__all__`.
- Top-level exports: `TropicalCycloneHazard`, `WindVulnerability`, `LossCalculator`,
  `LossSimulator`, `SyntheticTCCatalog`, `ExceedanceProbability`, `load_best_track`,
  `synthetic_portfolio`.
- Offline-safe test suite; MkDocs Material site with API reference and notebooks;
  `NATCAT_DATA_DIR`.

### Changed

- Hazard defaults calibrated on 19 US landfalls: `DEFAULT_DECAY_EXPONENT` 2.0 → 0.5,
  `DEFAULT_ASYMMETRY_FACTOR` 0.5 → 0.3 (typical factor error 4.35x → 1.89x).
- RMW fill defaults to Willoughby. The step table gave every Category 4+ storm 25 nm (Michael
  observed 6–10 nm), which mattered for pre-2005 tracks without observed RMW.
- `SyntheticTCCatalog` fits on full historical life cycles; `LossSimulator` still truncates.
- Inland decay fitted from data (`land_decay=None`) instead of a fixed 0.92/h multiplier. Coast
  crossings split the step between land rule and water delta (`step_track`); storms over land
  for `land_remnant_hours` (24 h) below `remnant_wind_kt` (34 kt) terminate. RMSE against
  historical landfalls 21 kt (bias +19 kt) → 8.7 kt. Hours over the contiguous US at hurricane
  force per landfalling storm: 0.8 → 2.1 (observed 2.8). Legacy rule via `land_decay=0.92`.
- `ValueDependentVulnerability.DEFAULT_BOUNDS` physical: `threshold_kt` 34–55, `v50_ref`
  80–180, `v50_slope` −10 to 30, `k` 0.05–0.30, `scale` 0.05–1.
- `truncate_after_hurricane` (default on in `prepare_track`, `load_best_track`,
  `LossSimulator`) cuts tracks after the last hurricane fix; post-landfall RMW of 100+ nm caused
  distant trace damage (Michael: coastal Georgia from a 45 kt storm over South Carolina).
- Track interpolation defaults to 5 minutes (`DEFAULT_TRACK_FREQ`); the refactor's 1-hour step
  halved Michael's loss.
- `plot_footprint` / `animate_footprint`: markers sized to the exposure grid
  (`tiling_marker_size`), weak locations drawn first, damage ≤ 0.1 % hidden (`min_value`),
  pale-to-red scale.
- `max_wind_footprint` / `max_wind_history`: `(T, N)` broadcasting in chunks replaces
  `iterrows()`.
- `compute_intensity_history`: one wind-field pass with `numpy.maximum.accumulate`, previously
  \(O(T^2 N)\).
- `ExceedanceProbability` replaces `ExceedenceProbabilityCalculator`: duplicate method removed,
  vectorised `aep`/`oep`, GPD excess bug fixed, no access to private `_results`.
- `SyntheticTCCatalog` threads one seeded `numpy.random.Generator` through all sampling; seeds
  were previously ignored.
- `read_best_track` de-duplicates per timestamp.
- `interpolate_track` and related functions no longer mutate input.
- Renamed: `velocity_kt` → `translation_speed_kt`, `bearing_deg` → `heading_deg`,
  `check_a_deck_quality` → `validate_track`; "exceedence"/"emperical" → "exceedance"/"empirical".
- `LossCalculator.total_loss` raises `RuntimeError` before `compute()`.
- `WindVulnerability` raises `ValueError` for unknown construction types.
- One LitPop loader (`natcat.exposure.litpop`), `climada` imported lazily.
- OEP clipped to AEP in `oep` and `loss_at_return_period(kind="oep")`, with a warning when it
  binds.
- `max_hours` is in hours (default 720), previously days.
- `max_wind_kt=185.0` and `max_rmw_nm=150.0` caps on each Markov step; genesis values unaffected.
- All figures regenerated in the `natcat.plotting` house style.

### Fixed

- Zero genesis points, zero-storm years and empty event concatenation no longer raise.
- Downloads set a `timeout`, call `raise_for_status()`, and raise `FileNotFoundError` /
  `RuntimeError` with the URL instead of returning `None`.
- Bare `except:` removed from track preparation.
- `np.float_` → `np.float64` (NumPy 2).
- `spatial_loss`'s hard-coded `tiv > 1e8` filter is now `min_tiv`.
- `storm_per_year` no longer mutates its input.

### Removed

- `src/` import path; old modules kept under `legacy/`.
- Unused imports and the `DateTime` export from `hazards.base`.
- `TropicalCycloneHazard.compute_intensity_over_time`, superseded by
  `compute_intensity_history`.
