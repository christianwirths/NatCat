# Changelog

All notable changes to NatCat are documented on this page.

## Unreleased &#8212; 0.2.0: OED exposure, a curve library and data centres

NatCat grows from a single-curve research model into something a small insurer or MGA could point
at a real book: exposure is [OED](https://github.com/OasisLMF/ODS_OpenExposureData)-native,
vulnerability is a versioned YAML curve library with per-entry provenance, losses are per coverage
and net of location policy terms, and **data centres** are the first occupancy to get genuine
modelling effort. The API is backward compatible: a plain DataFrame portfolio still runs through
`LossCalculator` and `LossSimulator` unchanged.

!!! danger "Breaking change in defaults: modelled losses change materially"
    The hazard and vulnerability defaults have been **recalibrated from scratch**, in two
    independent steps: the wind field against observed NHC wind radii, the damage function against
    observed storm losses. `DEFAULT_DECAY_EXPONENT`, `DEFAULT_ASYMMETRY_FACTOR`, the treatment of
    the motion term, the default track truncation and the default damage curve have all changed.
    Every modelled loss, footprint, AAL and EP curve produced by this version differs &#8212; in
    places by a large factor &#8212; from the same call on natcat 0.1. Nothing is bit-for-bit
    comparable across the two versions unless the old defaults are passed explicitly. See
    [Calibration](methodology/calibration.md).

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
  `(peril, model class, coverage, component)`, with five forms (`logistic`, `emanuel`,
  `value_logistic`, `table`, `derived`), multiplicative modifiers keyed on exposure columns, a fallback chain ending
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
- **Land-surface effects on the wind footprint (opt-in).** `natcat.hazards.land_surface` turns a
  surface-roughness length into a **site coefficient** (over-water 1-minute sustained wind &rarr;
  over-land 1-minute sustained wind) and a **gust coefficient** (&rarr; over-land 3-second gust),
  precomputed per location for eight wind-direction sectors from the effective roughness of the
  3 km upwind wedge. The physics is published and nothing in it is fitted to losses: the
  roughness-change relation of Simiu & Scanlan (1996), the turbulence intensities and peak factors
  of Harper, Kepert & Ginger (2010, WMO/TD-1555), the fetch of Powell et al. (2005) and the
  transition length of Vickery et al. (2009) / Hazus 5.1. `SiteCoefficients`
  (`from_roughness`, `uniform`, `mosaic`, `at`, `save`/`load`), `PointCoefficients`,
  `effective_roughness`, `site_coefficient`, `gust_coefficient`, `gust_factor`, `mean_wind_ratio`,
  `wind_sector`, `MARINE_ROUGHNESS_M`. See [Land surface](methodology/land-surface.md).
- **`natcat.hazards.roughness`: land cover to roughness.** `load_roughness` reads ESA WorldCover
  10 m v200 (2021) straight out of the public cloud-optimised GeoTIFFs, aggregates class
  *fractions* to a ~222 m grid and takes the logarithmic mean of \(z_0\), never resampling class
  codes, and caches the result. `LAND_COVER_ROUGHNESS` holds the Hazus 5.1 Table 4-13 crosswalk
  (primary), the Davenport&#8211;Wieringa table of Harper et al. (2010) Table 2.1 (sensitivity) and
  Table 4-13 verbatim for NLCD. `RoughnessGrid`, `roughness_from_land_cover`,
  `substitute_class_roughness`, `ESA_WORLDCOVER_ATTRIBUTION`. Needs `rasterio`:
  `pip install "natcat[land]"`.
- **`land_surface=` and `intensity_measure=` on the hazard.** `max_wind_footprint`,
  `max_wind_history`, `wind_snapshots` and `TropicalCycloneHazard` take a coefficient grid and an
  intensity measure (`"sustained_1min"` or `"gust_3s"`); the footprint is the maximum over time of
  the *product* of wind and per-sector coefficient. `wind_direction` exposes the modelled
  wind-from direction, with the 22.6&deg; inflow angle of Zhang & Uhlhorn (2012)
  (`DEFAULT_INFLOW_ANGLE_DEG`; storm motion is deliberately excluded). **`land_surface=None`
  reproduces the previous arrays bit for bit** and costs no extra time; with a land surface a
  footprint costs about 1.17x and a history about 1.9x.
- **`natcat.calibration.station_winds`: observed station winds for validation.**
  `load_station_peaks(track)` pulls peak sustained wind, gust and `PK WND` remarks from the Iowa
  Environmental Mesonet ASOS/AWOS archive around a storm's passage, with the ASOS averaging
  conventions documented (2-minute mean, 5-second gust, `GUST_5S_TO_3S = 1.048`), an
  outage-suspicion flag and definitional quality control. Disk-cached, offline-testable.
- **Land-surface validation against wind, not loss** (`scripts/build_site_coefficients.py`,
  `scripts/validate_land_wind.py`, `docs/assets/data/land_wind_validation.json`, figure
  `land_wind_validation.png`). Over 3,570 station-storm pairs from 24 US landfalls
  (2004&#8211;2020), the over-land **sustained** wind improves the RMSE for all 24 storms
  (8.33 &rarr; 4.07 m/s, bias +6.71 &rarr; +1.78, share within 10 m/s 76 &rarr; 98 %); the
  over-land **gust** improves the aggregate (6.49 &rarr; 4.96 m/s) but is worse than the marine
  baseline for 8 of the 24 storms and under-predicts strong gusts by 2.25 m/s. The modelled wind
  direction is a median +13&deg; off, against +35&deg; with no inflow angle.
  **What that validates is the *level* of the reduction, not its pattern**: the same script now
  computes the controls (`controls` in the JSON) that say so &#8212; a least-squares flat factor on
  the marine wind (0.596) scores 3.52 m/s and a round unfitted 0.70 scores 4.03 against the
  zero-parameter model's 4.07, one uniform roughness of 0.3 m scores 3.72, and replacing the
  per-sector coefficient by a station mean or a global mean costs 0.02 and 0.06 m/s. Airport
  stations cannot see the spatial pattern; it rests on the published physics and is unvalidated.
- **Land-basis damage-curve parameter sets** (opt-in, the marine set stays the default):
  `EMANUEL_LAND_SUSTAINED_CALIBRATED_PARAMS` (`v_thresh_kt=34`, `v_half_kt=118`; 2.22x in sample,
  2.51x leave-one-out) and `EMANUEL_LAND_GUST_CALIBRATED_PARAMS` (43.5 / 168 kt; 2.18x / 2.46x),
  against 2.43x / 2.83x for the marine set. **At seven storms those differences are not
  significant**, which `scripts/calibrate.py` now quantifies and publishes as `basis_comparison`:
  5 of 7 storms improve (sign test p = 0.23), the paired bootstrap gives P(land better) = 0.80 with
  a 90 % interval of [&#8722;0.64, +0.16] on the factor-error difference, Isaias alone carries the
  whole gain, and at each basis's best a-priori threshold candidate the marine basis fits best. The
  reason to prefer a land basis is the wind validation, not the loss fit. `INTENSITY_BASES`, `EMANUEL_V_THRESH_KT_BY_BASIS` (each
  a-priori and never fitted), `EMANUEL_CALIBRATED_PARAMS_BY_BASIS`,
  `HAZUS_RESIDENTIAL_MDR_BY_GUST_KT`, `hazard_intensity_basis`,
  `EmanuelVulnerability(intensity_basis=...)`, `.calibrated(basis)`, `.for_hazard(hazard)` and
  `.check_intensity_basis(hazard)`. `EmanuelVulnerability.calibrated()` is unchanged.
- `plotting.plot_wind_field_panels` (several footprints on one shared colour scale),
  `plotting.plot_site_coefficient_map` and `plotting.plot_station_validation`; new figures
  `michael_land_surface.png`, `site_coefficient_map.png`, `calibration_land.png` and the animation
  `michael_damage_evolution_land.gif` (the Michael animation on the over-land wind).
  `plotting.plot_damage_comparison` and the figure `michael_land_damage.png` show one storm's damage
  ratio on two wind bases and the tile-by-tile ratio between them, which is where the land surface
  becomes visible.
- **Smooth track interpolation: `method="spline"`** on `load_best_track`, `prepare_track` and
  `interpolate_track`. The position follows a natural cubic spline through the six-hourly fixes
  (continuous heading, antimeridian-safe), while intensity, radius of maximum wind and pressure
  follow a shape-preserving PCHIP interpolant that cannot overshoot the best track. Linear stays the
  default and everything calibrated uses it; for Michael the modelled loss differs by less than half
  a percent. The older `"cubic"` method overshoots intensity and is kept only for compatibility.
- **A product-grade visual system for every figure.** `natcat.plotting` now ships the Inter typeface
  (SIL OFL) and two themes, `"light"` for charts and `"dark"` for maps and animations, switchable
  for everything at once with `plotting.set_theme(...)` or per call with `theme=`. New helpers
  `add_header` (title plus muted subtitle), a source line with the `natcat` wordmark, theme-aware
  `damage_colormap` / `wind_colormap`, and `PALETTE` as the live palette of the active theme.
  `plot_footprint` and `animate_footprint` are laid out as product views: deep navy base map,
  exposure as faint city lights, the track coloured by Saffir&#8211;Simpson category with a halo, an
  inset card with the headline numbers (live cumulative loss, time and storm intensity in the
  animation), a progress timeline with the landfall marked, and slim legends under the map. The
  published figures, both animations and the two SVG diagrams are redrawn in the dark theme.
- **Footprint colour scales fit the data.** `plot_footprint` and `animate_footprint` end the
  damage-ratio colour scale at the 99th percentile of the damaged locations, rounded up to the next
  0.1 (`plotting.maps.damage_ratio_ceiling`), instead of at 1.0, so a storm whose damage ratios stay
  below 0.4 no longer sits in the palest part of the palette. Pass `max_value=1.0` for the old,
  storm-comparable scale. The Michael figures use the spline track, and the animations run hourly
  frames from six hours before the storm centre enters the map until six hours after it leaves.
- **`natcat.calibration.wind_radii`: the wind field is fitted to observed wind radii.**
  `load_wind_radii` reads NHC best-track 34/50/64 kt quadrant radii (5,254 fix-threshold rows from
  131 Atlantic storms, seasons 2004&#8211;2020, hurricane fixes with an observed RMW equatorward of
  45&deg;); `model_wind_radii` evaluates the wind field the way the NHC defines a radius;
  `wind_radii_error` scores it by mean squared log10 ratio; `fit_wind_field` fits the decay-exponent
  relation and the asymmetry factor with k-fold cross-validation over whole storms and returns a
  `WindFieldFit`. Driver script `scripts/calibrate_wind_field.py`; output
  `docs/assets/data/wind_field_calibration.json` and figure `wind_field_fit.png`. See
  [Wind field](methodology/wind-field.md#fitting-the-wind-field-to-observed-wind-radii).
- **`natcat.hazards.wind_field.intensity_decay_exponent`**: the modified-Rankine decay exponent as
  a function of intensity, \(n = 0.55 + 0.27 (v - 100)/100\) clipped to [0.3, 1.0]
  (`DECAY_EXPONENT_INTERCEPT`, `DECAY_EXPONENT_SLOPE`, `DECAY_EXPONENT_BOUNDS`). Observed radii
  imply a median exponent of 0.45 at Category 1 rising to 0.68 at Category 5, which no single value
  can serve.
- **`natcat.hazards.wind_field.symmetric_vmax`**: the maximum wind of the symmetric vortex
  underlying a best-track maximum wind, `vmax - factor * translation_speed` floored at half of
  `vmax`.
- **`natcat.vulnerability.EmanuelVulnerability`**: the cubic sigmoid of Emanuel (2011),
  `MDR = v_n^3 / (1 + v_n^3)` with `v_n = max(v - v_thresh, 0) / (v_half - v_thresh)` &#8212; zero
  and continuous at the threshold, cubic in the wind excess, saturating at 1. `calibrated()` /
  `EMANUEL_CALIBRATED_PARAMS` ship `v_thresh_kt=50`, `v_half_kt=163`, `v_half_slope=0`;
  `LITERATURE_V_HALF_KT` carries the published USA values of Emanuel (2011) and Eberenz et al.
  (2021) for comparison. Exported from `natcat` and `natcat.vulnerability`. See
  [Vulnerability](methodology/vulnerability.md#the-emanuel-damage-function).
- **`natcat.calibration.validation`**: `leave_one_out` (refit with each storm withheld, score the
  withheld storm) and `bootstrap_params` (refit on storm sets resampled with replacement), so a
  calibration can be reported with an out-of-sample error and a parameter interval.
- **Curve form `emanuel`** in the YAML curve library, and `wtc.fallback.UNK` rewritten to use it
  (`v_thresh_kt: 50`, `v_half_kt: 163`, `v_half_slope: 0`, version `2.0`). The Hazus-derived
  per-occupancy curves are unchanged.
- `plotting.plot_wind_field_fit` (implied decay exponent vs. intensity, and modelled/observed wind
  radius per Saffir&#8211;Simpson category, natcat 0.1 against 0.2) and
  `plotting.plot_damage_functions` (the calibrated curve against the published range, with an
  optional fitted interval and a dashed legacy curve). New figure `wind_field_fit.png`.
- Documentation: rewritten [Wind field](methodology/wind-field.md) and
  [Calibration](methodology/calibration.md) methodology pages, the Emanuel curve on
  [Vulnerability](methodology/vulnerability.md),
  [Curve library](methodology/curve-library.md),
  [Data-centre model](methodology/data-centre.md),
  [Data-centre assumptions](methodology/data-centre-assumptions.md),
  [Data-centre portfolios](user-guide/data-centre-portfolio.md),
  [Financial terms](user-guide/financial-terms.md), a rewritten
  [limitations page](methodology/limitations.md), and notebook
  [05 &#8212; Data-centre portfolio](notebooks/05_data_centre_portfolio.ipynb).
- **Instantaneous wind field and an animated wind overlay.** `wind_snapshots` and
  `TropicalCycloneHazard.compute_intensity_snapshots` return the wind field of the storm as it
  stands at each requested time, where `max_wind_history` returns the running maximum.
  `animate_footprint(..., hazard=hazard)` draws it as a see-through overlay of wind-speed bands
  (34/50/64 kt and the category 2&#8211;5 thresholds) that moves with the storm over the accumulating
  damage layer. The GIF writer now quantises every frame to one shared palette without dithering,
  which removes the banded colour bars and drifting legend colours of earlier animations.

### Changed

- **The wind field is calibrated against wind observations, not losses (breaking).**
  `DEFAULT_DECAY_EXPONENT` is now `None`, meaning the intensity-dependent
  `intensity_decay_exponent` relation; passing a float still forces one exponent for every storm.
  `DEFAULT_ASYMMETRY_FACTOR` is `0.35` (was `0.3`). Both are the fit to 5,254 observed NHC wind
  radii: typical factor error 1.54x in sample and 1.55x under 4-fold cross-validation with whole
  storms held out, against 1.62x for natcat 0.1. The gain is in the bias: natcat 0.1 was unbiased at
  Category 1 but 1.24x / 1.35x / 1.53x / 1.92x too wide at Categories 2&#8211;5, worst for exactly
  the storms that drive loss; natcat 0.2 runs 1.00&#8211;1.11 across every category. For Michael at
  landfall, modelled 34/50/64 kt radii fall from 236/109/67 nm to a good match for the observed
  102/60/30 nm.
- **The best-track maximum wind is no longer double-counted with the motion term (breaking).** The
  symmetric vortex is built on `symmetric_vmax(vmax, translation_speed, factor)`, so the peak of the
  total field &#8212; right of track, at the RMW &#8212; equals the best-track `vmax` instead of
  exceeding it (Michael peaked at 143 kt for a 140 kt best track in 0.1). `vmax_includes_motion=False`
  on `max_wind_footprint`, `max_wind_history` and `TropicalCycloneHazard` restores the old behaviour.
- **The default damage curve is `EmanuelVulnerability.calibrated()` (breaking).** Its single fitted
  parameter, `v_half_kt = 163`, was fitted to the **seven wind-driven storms** of the observed-loss
  table (`damage_driver == "wind"`), on the shipped wind field and full tracks, starting from
  Emanuel's 145.2 kt. Typical factor error on those seven storms 2.70x (literature curve, no fit)
  &rarr; 2.43x; leave-one-out 2.83x; jackknife range 157&#8211;174 kt; bootstrap 90 % interval
  139&#8211;188 kt, which contains the published USA range of 145&#8211;173 kt. The 12 mixed-driver
  storms are scored but not fitted, and the wind model explains a median 47 % of their reported
  total &#8212; the remainder being surge, flood and indirect cost the model does not represent.
  **This fits storm totals worse than natcat 0.1 did** (the old logistic, unrefitted, scores 1.90x
  on the same seven storms), and that is accepted knowingly in exchange for one fitted parameter
  instead of seven, a published functional form, and out-of-sample validation. See
  [the trade-off](methodology/calibration.md#the-trade-off-stated-plainly).
- **`truncate_after_hurricane` is opt-in (breaking).** `natcat.tracks.prepare_track`,
  `load_best_track` and `LossSimulator` all default to `False`. It existed because the
  low-threshold curve of natcat 0.1 turned the broad, weak wind field of a decaying storm into trace
  damage; with a 50 kt damage threshold that no longer happens, while cutting the track removed real
  wind loss &#8212; Isaias (2020) did most of its damage as a tropical storm in the Northeast, and
  its modelled/observed ratio rises from 0.14 to 0.50 on the full track. On the calibration set,
  full tracks improved the one-parameter fit on all 19 storms from 3.03x to 2.46x.
- **`calibrate_hazard_grid` is a diagnostic, not a source of defaults.** It still runs, as does
  `implied_decay_exponents`, but no package default is chosen by loss fit any more, and
  `scripts/calibrate.py` no longer produces `calibration_hazard_grid.png` in its default flow.
- **`plot_calibration` draws storms with `in_fit == False` hollow** and gained `initial_label`;
  `plot_wind_profile` shows the default intensity-dependent exponent alongside 0.5/1/2 and uses
  asymmetry 0.35.
- **`LossCalculator.compute` accepts a `Portfolio`** and then delegates to `LossEngine`, returning a
  `LossResult`; a legacy DataFrame follows the old path and returns the old frame, unchanged.
- **`LossSimulator` accepts a `Portfolio` or a legacy frame** and gained keyword-only
  `hazard_params`, `datacentre`, `uncertainty`, `sink`, `apply_terms` and `keep_tracks`. `SimulationResults.events`
  now carries `ground_up` and `gross`; `loss` is kept as an alias of `gross`, and
  `annual_losses`/EP curves are built on gross loss. On a portfolio without terms the two are equal,
  so existing runs are unaffected.
- `natcat.exposure`, `natcat.vulnerability`, `natcat.loss`, `natcat.financial` and the top-level
  `natcat` namespace export the new classes.
- **The loss engine and the loss calculator warn on a hazard/vulnerability wind-basis mismatch.**
  `natcat.loss.engine.warn_on_intensity_basis_mismatch` asks any vulnerability model that exposes
  `check_intensity_basis` whether the hazard it is about to be fed matches the wind it was
  calibrated on, and warns if not &#8212; a marine curve on a land hazard gave Hurricane Michael
  $0.90 B instead of $5.33 B in silence. Duck-typed in both directions; the default marine path
  says nothing.
- **`SiteCoefficients.at` warns when more than 5 % of the requested locations fall outside the
  coefficient grid** (`OUTSIDE_GRID_WARN_FRACTION`), once per coordinate array, and names the
  0&#8211;360 longitude convention when that is what it looks like. Off-grid locations still fall
  back to marine exposure, as documented; they no longer do so silently for a whole portfolio.
- **`cached_cases(..., fingerprint=...)`** rebuilds a footprint cache whose sidecar fingerprint does
  not match, instead of trusting the file name. `scripts/calibrate.py` fingerprints the contents of
  the coefficient grid (`natcat.calibration.file_fingerprint`), so rebuilding a grid under the same
  name can no longer reuse stale footprints.
- `pyproject.toml`: `pyyaml` is a dependency, `elt = ["pyarrow"]` and `land = ["rasterio"]` are new
  extras, and the curve library and OED code tables ship as package data.
- `natcat.hazards` exports the land-surface names listed above and `natcat.SiteCoefficients` is
  available at the top level; `natcat.calibration` exports `load_station_peaks`,
  `load_station_reports` and `station_peaks`.

### Fixed

- **The coefficient-grid halo was too short in longitude** (`scripts/build_site_coefficients.py`).
  Each tile was grown by the fetch length in degrees, the same number on both axes, so at 48&deg;N a
  3 km fetch saw 2.0 km of terrain east-west. The halo is now divided by the cosine of latitude and
  both shipped grids were rebuilt: on the worst tile 1.0 % of cells move by more than 10⁻⁴ (largest
  0.067, at the extreme east-west columns), Michael's modelled loss moves by &#8722;0.0001 % and no
  published number changes.
- **The upwind wedge mean is clipped to the range of the raster it averages**
  (`natcat.hazards.land_surface`). The overlap-add convolution is a pair of float32 FFTs and
  overshot by a few times 10⁻⁷, which left about 0.03 % of the sustained coefficients of a coastal
  mosaic at 1.0000001 instead of exactly 1.
- **`SiteCoefficients` no longer pickles its lookup cache** (`__getstate__`/`__setstate__`), and
  `at()` has an object-identity fast path in front of the content hash, so an event set that
  evaluates thousands of footprints on one portfolio hashes its coordinates once.
- **`TropicalCycloneHazard.__repr__` always shows `intensity_measure`**, not only when a land
  surface is attached.

### Deprecated

- **`ValueDependentVulnerability.calibrated()`** emits a `DeprecationWarning`. `CALIBRATED_PARAMS`
  were fitted against the natcat 0.1 wind field and are inconsistent with the current default
  hazard: the curve's shape (a 34 kt threshold, a 0.53 ceiling, three of five parameters on their
  bounds) was compensating for a wind field that no longer exists. Use
  `ValueDependentVulnerability(**CALIBRATED_PARAMS)` to obtain the old curve deliberately. The
  class itself stays &#8212; it remains a fittable model for anyone with loss data that can
  identify five parameters &#8212; and so does `CALIBRATED_PARAMS`.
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
  quality rather than assumed. Retained in 0.2 as a diagnostic only &#8212; see
  [Calibration methodology](methodology/calibration.md).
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
