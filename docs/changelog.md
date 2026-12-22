# Changelog

## Unreleased: 0.2.0, calibration, OED exposure and data centres

Exposure is [OED](https://github.com/OasisLMF/ODS_OpenExposureData)-native, vulnerability is a
versioned YAML curve library, losses are per coverage and net of location terms, and data centres
have their own model. The model is recalibrated in two steps: the wind field against observed
wind radii, the damage function against storm losses. Typical storm-loss error on 19 US landfalls falls from
5.7x to 3.1x ([comparison](methodology/calibration.md#against-the-released-version-010)). Legacy DataFrame portfolios still run through `LossCalculator`
and `LossSimulator`.

!!! danger "Breaking change in defaults"
    `DEFAULT_DECAY_EXPONENT`, `DEFAULT_ASYMMETRY_FACTOR`, the motion term, the default track
    truncation and the default damage curve all changed. Every loss, footprint, AAL and EP curve
    differs from natcat 0.1, in places by a large factor, unless the old defaults are passed
    explicitly. See [Calibration](methodology/calibration.md).

### Added

**Exposure, vulnerability and loss**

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
  `emanuel`, `value_logistic`, `table`, `derived`; multiplicative modifiers on exposure columns;
  fallback chain ending at the calibrated `UNK` curve; `NATCAT_CURVES` override; `provenance()`.
  Every entry requires `source`, `version` and `notes`; `placeholder` entries raise one
  aggregated warning. See [Curve library](methodology/curve-library.md).
- Wind curves `wtc_v1.yaml` (`library_version 2026.09.2`): `RES`, `COM`, `IND` building and
  contents curves fitted to FEMA Hazus 5.1; three data-centre component curves; per-class
  year-built modifiers; `wtc.fallback.UNK` as the calibrated Emanuel curve (`v_thresh_kt: 50`,
  `v_half_kt: 163`, `v_half_slope: 0`, version `2.0`); a commercial contents relation for `UNK`
  contents.
- `natcat.vulnerability.datacentre`: envelope (coverage 1), outdoor M&E yard (2), IT contents
  derived from the envelope (3), and a downtime model for BI (grid outage from site wind, on-site
  generation with fuel autonomy and resupply, per-component restoration and failure thresholds,
  integrated over the indemnity window to `bi_days`). `DataCentreParams`,
  `DataCentreModel.components()/downtime()/availability_timeline()/coverage_losses()/describe()`
  (`availability_timeline` returns the piecewise-constant `P`, `Q_env`, `Q_it` and `A` that
  `downtime` integrates, as an `AvailabilityTimeline`). See
  [Data-centre model](methodology/data-centre.md) and
  [assumptions](methodology/data-centre-assumptions.md).
- `natcat.vulnerability.uncertainty`: mean-preserving beta secondary uncertainty, one `cv` per
  curve, one uniform per location per event shared across coverages and components.
  `UncertaintyConfig(enabled, seed, cv_override)`; off by default.
- `natcat.financial.terms`: `apply_location_terms`, `has_terms`, `terms_waterfall`,
  `check_type_codes`. Per-coverage and site (coverage 6) deductibles and limits, flat and % of
  TIV; site result pro-rated back to coverages. % of loss raises `NotImplementedError` naming the
  `LocNumber`s. See [Policy terms](user-guide/financial-terms.md).
- `natcat.loss.LossEngine` / `LossResult`: per-location ground-up and gross loss per coverage
  plus `bi_days`; data centres routed to their model; terms and `LocPerilsCovered` applied.
  `by_coverage()`, `by_model_class()`, `to_legacy_frame()`, `to_elt_rows()`,
  `library_version`. Perils other than `WTC` raise `NotImplementedError`.
- `natcat.loss.sink`: `ParquetELTSink` (one row group per event, constant memory), `NullSink`,
  the `ELTSink` protocol, `read_elt`. Needs `pip install "natcat[elt]"`.

**Calibration**

- `natcat.calibration`: `load_observed_losses` / `normalise_losses` (bundled NHC US-landfall
  CSV, GDP-normalised by default); `prepare_inputs`, `cases_from_inputs`, `save_inputs`,
  `load_inputs` (`CaseInput`); `build_cases`, `save_cases`, `load_cases` (`StormCase`);
  `Calibrator` / `CalibrationResult` (differential evolution plus local polish). See
  `scripts/calibrate.py`, [Calibration](user-guide/calibration.md) and
  [methodology](methodology/calibration.md).
- `calibrate_hazard_grid` / `HazardGridResult`: grid over Rankine decay exponent and asymmetry
  factor, refitting vulnerability at each point (diagnostic only).
- `ValueDependentVulnerability`: logistic curve whose half-damage wind varies with log tile value;
  `CALIBRATED_PARAMS` are the loss-tuned draft, kept for reference and deprecated.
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
- `natcat.calibration.wind_radii`: `load_wind_radii` (5,254 NHC 34/50/64 kt quadrant radii from
  131 Atlantic storms, 2004–2020, hurricane fixes with observed RMW equatorward of 45°),
  `model_wind_radii`, `wind_radii_error` (mean squared log10 ratio), `fit_wind_field` (k-fold
  cross-validation over whole storms) returning `WindFieldFit`. Script
  `scripts/calibrate_wind_field.py`, output `docs/assets/data/wind_field_calibration.json`. See
  [Wind field](methodology/wind-field.md).
- `natcat.hazards.wind_field.intensity_decay_exponent`: \(n = 0.55 + 0.27 (v - 100)/100\) clipped
  to [0.3, 1.0] (`DECAY_EXPONENT_INTERCEPT`, `DECAY_EXPONENT_SLOPE`, `DECAY_EXPONENT_BOUNDS`).
  Observed radii imply a median exponent of 0.45 at Category 1 and 0.68 at Category 5.
- `natcat.hazards.wind_field.symmetric_vmax`: `vmax - factor * translation_speed`, floored at
  half of `vmax`.
- `natcat.vulnerability.EmanuelVulnerability`: the Emanuel (2011) cubic sigmoid,
  `MDR = v_n^3 / (1 + v_n^3)` with `v_n = max(v - v_thresh, 0) / (v_half - v_thresh)`.
  `calibrated()` / `EMANUEL_CALIBRATED_PARAMS` ship `v_thresh_kt=50`, `v_half_kt=163`,
  `v_half_slope=0`; `LITERATURE_V_HALF_KT` holds the published USA values (CLIMADA default after
  Sealy & Strobl 2017, key renamed from "Emanuel 2011 (USA)" to "CLIMADA default (Sealy & Strobl
  2017)"; Eberenz et al. 2021). See [Vulnerability](methodology/vulnerability.md).
- `natcat.calibration.validation`: `leave_one_out` and `bootstrap_params`.

**Tracks and plotting**

- `method="spline"` on `load_best_track`, `prepare_track`, `interpolate_track`: natural cubic
  spline for position (antimeridian-safe), PCHIP for intensity, RMW and pressure. Linear stays the
  default; Michael's loss differs by under 0.5 %. `"cubic"` overshoots and is kept for
  compatibility.
- `wind_snapshots` and `TropicalCycloneHazard.compute_intensity_snapshots`: the instantaneous wind
  field. `animate_footprint(..., hazard=hazard)` overlays it as see-through bands (34/50/64 kt and
  Category 2–5 thresholds); GIF frames share one palette without dithering.
- Figure system: bundled Inter typeface (SIL OFL), `"light"` and `"dark"` themes
  (`set_theme`, `theme=`), live `PALETTE`, journal-style axes (`style.journal_axes`, `log_ticks`,
  `add_panel_label`), descriptive headers (`add_header`), small inset tables instead of KPI cards,
  perceptually uniform `damage_colormap`. All text reaches 4.5:1 contrast in both themes.
- Every published figure ships as `name.png` (light) and `name_dark.png` (dark) with a transparent
  background (`save`, `save_themes`, `make_figures.py --theme both`); GIFs on `#FFFFFF` /
  `#0D1117`. README and docs switch variants with the reader's colour scheme. Diagrams come from
  `scripts/make_diagrams.py`.
- `ep_curves` gains a 90 % sampling interval on the AEP curve; `wind_field_fit` shows
  interquartile ranges and n per bin; `annual_loss_distribution` a 95 % interval on the AAL.
- Damage-ratio scales end at the 99th percentile of damaged locations, rounded up to 0.1
  (`damage_ratio_ceiling`); `max_value=1.0` restores the storm-comparable scale.
- New plots: `plot_wind_field_fit`, `plot_damage_functions`. New figure
  `wind_field_fit.png`.
- Data-centre and curve-library plots: `plot_datacentre_components`, `plot_datacentre_timeline`,
  `plot_datacentre_wind_response`, `plot_datacentre_tiers`, `plot_datacentre_event`,
  `plot_curve_library`. New figures `dc_components.png`,
  `dc_timeline.png`, `dc_wind_response.png`, `dc_tier.png`, `dc_michael.png`,
  `curve_library.png`.

**Docs**: [Curve library](methodology/curve-library.md),
[Data-centre model](methodology/data-centre.md),
[Vulnerability parameter research](methodology/data-centre-assumptions.md),
[Data-centre portfolios](user-guide/data-centre-portfolio.md),
[Policy terms](user-guide/financial-terms.md), rewritten wind-field, calibration and
[limitations](methodology/limitations.md) pages, notebook
[05](notebooks/05_data_centre_portfolio.ipynb).

### Changed

- RMW fill defaults to Willoughby. The step table gave every Category 4+ storm 25 nm (Michael
  10 nm at landfall in the best track), which mattered for pre-2005 tracks without observed RMW.
- `SyntheticTCCatalog` fits on full historical life cycles.
- Inland decay fitted from data (`land_decay=None`) instead of a fixed 0.92/h multiplier. Coast
  crossings split the step between land rule and water delta (`step_track`); storms over land
  for `land_remnant_hours` (24 h) below `remnant_wind_kt` (34 kt) terminate. RMSE against
  historical landfalls 21 kt (bias +19 kt) → 8.7 kt. Hours over the contiguous US at hurricane
  force per landfalling storm: 0.8 → 2.1 (observed 2.8). Legacy rule via `land_decay=0.92`.
- `ValueDependentVulnerability.DEFAULT_BOUNDS` physical: `threshold_kt` 34–55, `v50_ref`
  80–180, `v50_slope` −10 to 30, `k` 0.05–0.30, `scale` 0.05–1.
- Wind field fitted to wind observations, not losses (breaking). `DEFAULT_DECAY_EXPONENT` 2.0 → `None`
  (the intensity relation; a float forces one exponent), asymmetry factor 0.5 → 0.35.
  Typical factor error on wind radii 1.54x in sample, 1.55x 4-fold CV, against 1.62x for
  an unreleased loss-tuned draft, which was 1.24x / 1.35x / 1.53x / 1.92x too wide at Categories
  2–5; 0.2 is 1.00–1.11x.
  Michael's mean 34/50/64 kt radii at landfall (10 Oct 2018, 17:30 UTC, 140 kt, RMW 10 nm):
  236/109/67 nm → close to the observed 102/60/30 nm.
- Motion no longer double-counted (breaking): the vortex uses `symmetric_vmax`, so the field peak
  equals the best-track `vmax` (Michael: 143 kt for a 140 kt best track in 0.1).
  `vmax_includes_motion=False` restores the old behaviour.
- Default damage curve is `EmanuelVulnerability.calibrated()` (breaking). One parameter,
  `v_half_kt = 163`, fitted to the seven wind-driven storms (`damage_driver == "wind"`) from
  145.2 kt (the CLIMADA default after Sealy & Strobl 2017). Factor error 2.70x (literature curve) → 2.43x; leave-one-out 2.83x; jackknife
  157–174 kt; bootstrap 90 % interval 139–188 kt (contains the published 145–173 kt). The 12
  mixed-driver storms are scored, not fitted; the wind model explains a median 47 % of their
  total. The loss-tuned draft's logistic scores 1.90x on the same seven storms; see
  [Calibration](methodology/calibration.md).
- `truncate_after_hurricane` defaults to `False` in `prepare_track`, `load_best_track` and
  `LossSimulator` (breaking). With a 50 kt threshold, decaying storms no longer add trace damage,
  and truncation removed real loss: on the shipped curve Isaias (2020) modelled/observed
  0.18 → 0.24; one-parameter fit on all 19 storms 2.50x → 2.46x.
- `calibrate_hazard_grid` and `implied_decay_exponents` are diagnostics only;
  `scripts/calibrate.py` no longer draws `calibration_hazard_grid.png` by default.
- `plot_calibration` draws `in_fit == False` storms hollow and gained `initial_label`;
  `plot_wind_profile` shows the default exponent alongside 0.5/1/2 at asymmetry 0.35.
- `LossCalculator.compute` accepts a `Portfolio` and returns a `LossResult`; a legacy frame
  returns the old frame.
- `LossSimulator` accepts a `Portfolio` or legacy frame; new keyword-only `hazard_params`,
  `datacentre`, `uncertainty`, `sink`, `apply_terms`, `keep_tracks`. `SimulationResults.events`
  has `ground_up` and `gross` (`loss` aliases `gross`); `annual_losses` and EP curves are gross.
  Without terms the two are equal.
- `cached_cases(..., fingerprint=...)` rebuilds a cache whose fingerprint does not match.
- `natcat.exposure`, `natcat.vulnerability`, `natcat.loss`, `natcat.financial`, `natcat.hazards`
  and `natcat` export the new classes.
- `pyproject.toml`: `pyyaml` dependency, `elt = ["pyarrow"]` extra,
  curve library, OED code tables and fonts shipped as package data.

### Deprecated

- `ValueDependentVulnerability.calibrated()` warns: `CALIBRATED_PARAMS` were fitted on the loss-tuned
  draft's wind field (34 kt threshold, 0.53 ceiling, three of five parameters on bounds). Use
  `ValueDependentVulnerability(**CALIBRATED_PARAMS)` for the old curve deliberately.
- `natcat.financial.EventResult` and `YearResult` warn and will be removed in 0.3. Use
  `SimulationResults.events`, `LossResult` and `SimulationResults.annual_losses`. A treaty layer
  on the event loss table will replace their ceded/retained split.

## 0.1.0: first packaged release

The flat, notebook-oriented `src/` collection (imported via `sys.path.append('../src')`) has been
refactored into an installable package, `natcat` (`pip install -e .`), with a clean, stable public
API, a documentation site, and a test suite.

### Added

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
