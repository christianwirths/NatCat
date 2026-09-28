# Changelog

## Unreleased: 0.2.0, physics-first calibration, OED exposure, land surface and data centres

Exposure is [OED](https://github.com/OasisLMF/ODS_OpenExposureData)-native, vulnerability is a
versioned YAML curve library, losses are per coverage and net of location terms, and data centres
have their own model. The model is recalibrated in two steps: the wind field against observed
wind radii, the damage function against storm losses. An opt-in land surface converts the
over-water wind to over-land wind. Legacy DataFrame portfolios still run through `LossCalculator`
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

**Land surface (opt-in)**

- `natcat.hazards.land_surface`: per-location site coefficient (over-water → over-land 1-minute
  sustained) and gust coefficient (→ 3-second gust) for eight wind sectors, from the effective
  roughness of the 3 km upwind wedge. Published physics, nothing fitted to losses: Simiu &
  Scanlan (1996), Harper, Kepert & Ginger (2010, WMO/TD-1555), fetch of Powell et al. (2005),
  transition length of Vickery et al. (2009) / Hazus 5.1. `SiteCoefficients` (`from_roughness`,
  `uniform`, `mosaic`, `at`, `save`/`load`), `PointCoefficients`, `effective_roughness`,
  `site_coefficient`, `gust_coefficient`, `gust_factor`, `mean_wind_ratio`, `wind_sector`,
  `MARINE_ROUGHNESS_M`. See [Land surface](methodology/land-surface.md).
- `natcat.hazards.roughness`: `load_roughness` reads ESA WorldCover 10 m v200 (2021) from the
  public cloud-optimised GeoTIFFs, aggregates class fractions to a ~222 m grid, takes the log mean
  of \(z_0\) and caches the result. `LAND_COVER_ROUGHNESS`: Hazus 5.1 Table 4-13 crosswalk
  (primary), Davenport–Wieringa (Harper et al. 2010 Table 2.1, sensitivity), Table 4-13 for NLCD.
  `RoughnessGrid`, `roughness_from_land_cover`, `substitute_class_roughness`,
  `ESA_WORLDCOVER_ATTRIBUTION`. Needs `pip install "natcat[land]"`.
- `land_surface=` and `intensity_measure=` (`"sustained_1min"`, `"gust_3s"`) on
  `TropicalCycloneHazard`, `max_wind_footprint`, `max_wind_history`, `wind_snapshots`; the
  footprint is the time maximum of wind × sector coefficient. `wind_direction` uses the 22.6°
  inflow angle of Zhang & Uhlhorn (2012) (`DEFAULT_INFLOW_ANGLE_DEG`; storm motion excluded).
  `land_surface=None` reproduces the previous arrays bit for bit; with a land surface a footprint
  costs run time ×1.17 and a history run time ×1.9.
- `natcat.calibration.station_winds`: `load_station_peaks(track)` pulls peak sustained wind, gust
  and `PK WND` remarks from the Iowa Environmental Mesonet ASOS/AWOS archive (2-minute mean,
  5-second gust, `GUST_5S_TO_3S = 1.048`), with an outage flag and quality control. Disk-cached.
- Wind validation against station observations: `scripts/build_site_coefficients.py`,
  `scripts/validate_land_wind.py`, `docs/assets/data/land_wind_validation.json` (table below).
- Land-basis damage parameters (opt-in; marine stays default):
  `EMANUEL_LAND_SUSTAINED_CALIBRATED_PARAMS` (34 / 118 kt; 2.22x in sample, 2.51x leave-one-out),
  `EMANUEL_LAND_GUST_CALIBRATED_PARAMS` (43.5 / 168 kt; 2.18x / 2.46x), against 2.43x / 2.83x for
  marine. Not significant at seven storms (`basis_comparison` in `scripts/calibrate.py`): 5 of 7
  improve, sign test p = 0.23, paired bootstrap P(land better) = 0.80 with 90 % interval
  [−0.64, +0.16], Isaias carries the gain. `INTENSITY_BASES`, `EMANUEL_V_THRESH_KT_BY_BASIS`
  (a priori, never fitted), `EMANUEL_CALIBRATED_PARAMS_BY_BASIS`,
  `HAZUS_RESIDENTIAL_MDR_BY_GUST_KT`, `hazard_intensity_basis`,
  `EmanuelVulnerability(intensity_basis=...)`, `.calibrated(basis)`, `.for_hazard(hazard)`,
  `.check_intensity_basis(hazard)`.

Wind validation, 3,570 station-storm pairs from 24 US landfalls (2004–2020):

*Table: land-surface against marine wind at airport stations; errors in m/s, shares in %, direction error in degrees.*

| Measure | Marine | Land surface |
|---|---|---|
| Sustained RMSE (m/s) | 8.33 | 4.07 (better for all 24 storms) |
| Sustained bias (m/s) | +6.71 | +1.78 |
| Sustained within 10 m/s | 76 % | 98 % |
| Gust RMSE (m/s) | 6.49 | 4.96 (worse for 8 of 24 storms; strong gusts 2.25 m/s low) |
| Wind direction, median error | +35° (no inflow angle) | +13° |

Controls: a least-squares flat factor (0.596) scores 3.52 m/s, an unfitted 0.70 scores 4.03, one
uniform roughness of 0.3 m scores 3.72; removing the direction or site pattern costs 0.02 and
0.06 m/s. The level is validated, the spatial pattern is not.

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
- New plots: `plot_wind_field_fit`, `plot_damage_functions`, `plot_wind_field_panels`,
  `plot_site_coefficient_map`, `plot_station_validation`, `plot_damage_comparison`. New figures
  `wind_field_fit.png`, `land_wind_validation.png`, `michael_land_surface.png`,
  `michael_land_damage.png`, `site_coefficient_map.png`, `calibration_land.png`,
  `michael_damage_evolution_land.gif`.
- Data-centre and curve-library plots: `plot_datacentre_components`, `plot_datacentre_timeline`,
  `plot_datacentre_wind_response`, `plot_datacentre_tiers`, `plot_datacentre_event`,
  `plot_site_wind_reduction`, `plot_curve_library`. New figures `dc_components.png`,
  `dc_timeline.png`, `dc_wind_response.png`, `dc_tier.png`, `dc_michael.png`, `dc_land.png`,
  `curve_library.png`.

**Docs**: [Curve library](methodology/curve-library.md),
[Data-centre model](methodology/data-centre.md),
[Vulnerability parameter research](methodology/data-centre-assumptions.md),
[Land surface](methodology/land-surface.md),
[Data-centre portfolios](user-guide/data-centre-portfolio.md),
[Policy terms](user-guide/financial-terms.md), rewritten wind-field, calibration and
[limitations](methodology/limitations.md) pages, notebook
[05](notebooks/05_data_centre_portfolio.ipynb).

### Changed

- Wind field fitted to wind observations, not losses (breaking). `DEFAULT_DECAY_EXPONENT = None`
  (the intensity relation; a float forces one exponent), `DEFAULT_ASYMMETRY_FACTOR` 0.3 → 0.35.
  Typical factor error on wind radii 1.54x in sample, 1.55x 4-fold CV, against 1.62x for 0.1.
  natcat 0.1 was 1.24x / 1.35x / 1.53x / 1.92x too wide at Categories 2–5; 0.2 is 1.00–1.11x.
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
  total. The 0.1 logistic scores 1.90x on the same seven storms; see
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
- `LossEngine` and `LossCalculator` warn on a hazard/curve wind-basis mismatch
  (`warn_on_intensity_basis_mismatch`); a marine curve on a land hazard gave Michael $0.90 B
  instead of $5.33 B.
- `SiteCoefficients.at` warns when more than 5 % of locations fall off the grid
  (`OUTSIDE_GRID_WARN_FRACTION`), naming the 0–360 longitude convention when it applies.
- `cached_cases(..., fingerprint=...)` rebuilds a cache whose fingerprint does not match;
  `scripts/calibrate.py` fingerprints the coefficient grid (`file_fingerprint`).
- `natcat.exposure`, `natcat.vulnerability`, `natcat.loss`, `natcat.financial`, `natcat.hazards`
  and `natcat` export the new classes; `natcat.SiteCoefficients` is top level;
  `natcat.calibration` exports `load_station_peaks`, `load_station_reports`, `station_peaks`.
- `pyproject.toml`: `pyyaml` dependency, `elt = ["pyarrow"]` and `land = ["rasterio"]` extras,
  curve library, OED code tables and fonts shipped as package data.

### Fixed

- Coefficient-grid halo divided by cos(latitude) in `scripts/build_site_coefficients.py` (at 48°N
  a 3 km fetch saw 2.0 km east-west). Grids rebuilt; Michael's loss moves by −0.0001 %.
- Upwind wedge mean clipped to the raster range; float32 FFT overshoot left ~0.03 % of coastal
  sustained coefficients at 1.0000001.
- `SiteCoefficients` no longer pickles its lookup cache; `at()` has an identity fast path.
- `TropicalCycloneHazard.__repr__` always shows `intensity_measure`.

### Deprecated

- `ValueDependentVulnerability.calibrated()` warns: `CALIBRATED_PARAMS` were fitted on the 0.1
  wind field (34 kt threshold, 0.53 ceiling, three of five parameters on bounds). Use
  `ValueDependentVulnerability(**CALIBRATED_PARAMS)` for the old curve deliberately.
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
  factor, refitting vulnerability at each point (a diagnostic only from 0.2).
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
  10 nm at landfall in the best track), which mattered for pre-2005 tracks without observed RMW.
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
