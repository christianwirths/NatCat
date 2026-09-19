# Calibration

`natcat.calibration` fits the model in **two independent steps**: the wind field against observed
NHC wind radii, and the damage function against observed storm losses. Both are already done &#8212;
the package ships the fitted wind field as its `TropicalCycloneHazard` defaults and the fitted curve
as `EmanuelVulnerability.calibrated()` &#8212; so most readers can take those and skip this page
entirely.

```python
from natcat.calibration import Calibrator, prepare_inputs, cases_from_inputs, load_observed_losses, normalise_losses
from natcat.vulnerability import EmanuelVulnerability

observed = normalise_losses(load_observed_losses(), reference_year=2018)  # GDP-normalised by default
inputs = prepare_inputs(observed)                  # track + regional exposure per storm, once
cases = cases_from_inputs(inputs)                  # wind footprint at the default (fitted) hazard
result = Calibrator(cases, EmanuelVulnerability(), param_names=["v_half_kt"]).fit(seed=0)
print(result.summary())
```

See [Calibration methodology](../methodology/calibration.md) for why the two steps are separate,
the damage function being fitted, the objective function and, importantly, the caveats around the
bundled observed-loss data.

## Step 1: fitting the wind field to wind radii

The wind field is fitted to the 34/50/64 kt quadrant wind radii the NHC reports in the best track,
not to losses. `scripts/calibrate_wind_field.py` runs the whole thing; the pieces are:

```python
from natcat.calibration import fit_wind_field, load_wind_radii, model_wind_radii, wind_radii_error

radii = load_wind_radii("data/raw", years=(2004, 2020))   # 5,254 rows, 131 Atlantic storms
fit = fit_wind_field(radii, folds=4, seed=0)              # WindFieldFit
print(fit.summary())
```

`load_wind_radii` reads every best track in `data_dir` and keeps hurricane fixes
(`storm_type == "HU"`, at least 64 kt) equatorward of 45&deg; that report an observed radius of
maximum wind, one row per (fix, threshold). `model_wind_radii(radii, *, intercept, slope,
asymmetry_factor)` evaluates the wind field the way the NHC defines a radius &#8212; the largest
radius within a quadrant at which the total wind still reaches the threshold &#8212; and
`wind_radii_error(radii, modelled)` scores it, returning the objective, the typical factor error and
the median modelled/observed ratio broken down by Saffir&#8211;Simpson category and by threshold.

`fit_wind_field` minimises that objective over `(intercept, slope, asymmetry_factor)` and, with
`folds > 0`, repeats the fit with whole storms held out. `WindFieldFit` carries `intercept`,
`slope`, `asymmetry_factor`, the in-sample and cross-validated factor errors, and the per-fold
parameters; the shipped values are the rounded fit (`DECAY_EXPONENT_INTERCEPT = 0.55`,
`DECAY_EXPONENT_SLOPE = 0.27`, `DEFAULT_ASYMMETRY_FACTOR = 0.35`).

```python
from natcat import plotting

plotting.plot_wind_field_fit(radii, fit, title="Wind field fitted to observed radii")
```

![Decay exponent and wind-radius bias, before and after the fit](../assets/figures/wind_field_fit.png){ width="100%" }
*Figure: left, the decay exponent implied by observed radii against intensity, with the fitted
relation and the constant 0.5 of natcat 0.1; right, median modelled/observed wind radius per
category for both wind fields.*

The rest of this page is step 2: the loss fit.

## Observed losses

`load_observed_losses` reads the bundled NHC US-landfall table by default, or a CSV of your own
via `path=`. Every table needs `REQUIRED_COLUMNS`:

`storm_id`, `name`, `year`, `basin`, `storm_number`, `observed_loss_usd`, `loss_year`

and accepts these optional columns:

| Column | Meaning |
|---|---|
| `damage_driver` | `wind` / `mixed` / `surge` / `flood`. Carried onto every `CaseInput`/`StormCase` as `meta["damage_driver"]`; `scripts/calibrate.py` fits on the `wind` rows only |
| `include` | Drop the row when `included_only=True` (the default). Storms whose damage is dominated by surge or rainfall flooding are marked `False` in the bundled table because the model is wind-only. |
| `normalisation_factor` | Overrides the factor `normalise_losses` would otherwise compute |
| `weight` | Objective weight for this storm (default 1); see [the objective](../methodology/calibration.md#objective-function) |
| `source`, `notes` | Free text, carried through unused |

```python
from natcat.calibration import load_observed_losses, normalise_losses

observed = load_observed_losses()                    # bundled NHC US-landfall table
observed = normalise_losses(observed, reference_year=2018)   # + normalisation_factor, observed_loss_ref_usd
```

`normalise_losses` brings every storm's `observed_loss_usd` (nominal USD of `loss_year`) to the
year `reference_year` refers to &#8212; the year LitPop's exposure values refer to &#8212; by scaling
with the ratio of US nominal GDP between the loss year and the reference year (`method="gdp"`, the
default: a Pielke-style price &times; wealth &times; population proxy, see
[Calibration methodology](../methodology/calibration.md)), the ratio of US CPI-U annual averages
(`method="cpi"`, prices only), or leaving the loss unchanged (`method="none"`). It adds
`normalisation_factor` and `observed_loss_ref_usd`, and never mutates its input. Passing your own
`path` to `load_observed_losses` lets you calibrate against insured losses, a different country, or
a different storm set, as long as the CSV carries the required columns.

!!! warning "The bundled table is a starting point, not an authoritative loss database"
    Check the cited NHC Tropical Cyclone Reports before using a calibration built on it for
    anything beyond exploration, and prefer your own (e.g. insured) losses where available.

## Preparing inputs and building cases

A storm's wind footprint depends on the hazard parameters (decay-exponent relation, asymmetry
factor) but its track and regional exposure do not, and those are the slow part &#8212; downloading best tracks and
building LitPop exposure. `prepare_inputs` does that slow, hazard-independent work once per storm
and returns a `CaseInput` per row of the observed table; `cases_from_inputs` then evaluates a wind
footprint against a chosen hazard to produce the `StormCase`s the calibrator actually fits against:

```python
inputs = prepare_inputs(observed)
cases = cases_from_inputs(inputs)          # default hazard: TropicalCycloneHazard defaults
```

For each row, `prepare_inputs`:

1. Loads the best track (`natcat.tracks.load_best_track`).
2. Derives an exposure box around the part of the track over land (`storm_region`, `margin_deg=2.0`
   padding, clipped to `CONUS_BOUNDS` by default).
3. Loads the regional exposure for that box &#8212; LitPop USA by default (`load_litpop_exposure`),
   overridable via `exposure_loader=lambda bounds: ...` for a different country or your own
   portfolio.

Storms whose track never reaches the land bounds, or whose exposure box is empty, are skipped with
a logged warning rather than raising. `cases_from_inputs(inputs, hazard_factory=TropicalCycloneHazard)`
then evaluates the wind footprint on the exposure locations and stores `intensity`, `tiv`,
`construction` (if present) and the storm's `observed_loss_ref_usd` on each `StormCase`; pass a
`functools.partial(TropicalCycloneHazard, decay_exponent=..., asymmetry_factor=...)` to evaluate a
different hazard without reloading anything &#8212; useful for a sensitivity test, though the
shipped hazard is the one the damage curve was fitted against. `StormCase.loss(vulnerability)` re-evaluates the
portfolio loss for any `VulnerabilityModel` in one vectorised pass, which is what makes an optimiser
with hundreds of evaluations run in seconds once the footprint is fixed.

Cache the prepared inputs so repeated calibration runs (including different hazard parameters) skip
the download/exposure step entirely:

```python
from pathlib import Path
from natcat.calibration import load_inputs, save_inputs

inputs_path = Path(".cache/calibration_inputs.pkl")
if inputs_path.exists():
    inputs = load_inputs(inputs_path)
else:
    inputs = prepare_inputs(observed)
    save_inputs(inputs, inputs_path)
```

`save_inputs`/`load_inputs` are a plain pickle round-trip; delete the file to force a rebuild (e.g.
after changing `margin_deg`, the exposure loader, or the observed-loss table). `build_cases(observed,
*, hazard_factory=TropicalCycloneHazard, inputs=None, **kwargs)` is a shorthand for
`cases_from_inputs(prepare_inputs(observed, **kwargs), hazard_factory)` when you don't need to reuse
the inputs across hazard parameters; `save_cases`/`load_cases` similarly pickle the finished
`StormCase`s if you only ever calibrate at one hazard setting.

## Fitting with `Calibrator`

```python
from natcat.calibration import Calibrator
from natcat.vulnerability import EmanuelVulnerability

wind_cases = [c for c in cases if c.meta["damage_driver"] == "wind"]   # the seven wind-driven storms
calibrator = Calibrator(wind_cases, EmanuelVulnerability(), param_names=["v_half_kt"])
result = calibrator.fit(method="global", maxiter=200, seed=0)
```

`Calibrator(cases, model, *, param_names=None, bounds=None)` optimises `model.params` &#8212; any
`VulnerabilityModel` that implements `params` (a flat `dict[str, float]`) and `with_params(**updates)`
works, so `EmanuelVulnerability`, `ValueDependentVulnerability`, `WindVulnerability` and a model of
your own all fit the same way. `param_names` restricts the fit to a subset of `model.params`,
keeping the rest fixed at their starting value &#8212; this is how the shipped calibration fits
`v_half_kt` alone and leaves `v_thresh_kt` at its literature value. `bounds` overrides the
per-parameter `(lo, hi)` range, which otherwise defaults to the model's `DEFAULT_BOUNDS` where
available or `(0.1x, 10x)` of the starting value.

`fit(*, method="global", maxiter=200, seed=None, polish=True)`:

- `method="global"` runs `scipy.optimize.differential_evolution` within `bounds`, then (if
  `polish=True`) a bounded Nelder-Mead polish from the global result &#8212; the default, and the
  right choice whenever several correlated parameters are free.
- `method="local"` runs bounded Nelder-Mead directly from the model's current parameter values;
  faster, and sufficient for a single well-behaved parameter such as `v_half_kt`.

The optimiser never returns a result worse than the starting model: if it fails to improve on the
initial objective, `fit` keeps the starting parameters and logs a warning.

## `CalibrationResult`

| Attribute | Type | Description |
|---|---|---|
| `model` | `VulnerabilityModel` | Calibrated model |
| `initial_model` | `VulnerabilityModel` | Model the calibration started from |
| `params` / `initial_params` | `dict[str, float]` | Parameter values after / before |
| `objective` / `initial_objective` | `float` | Weighted mean squared log10 ratio after / before |
| `table` | `pd.DataFrame` | Per-storm `observed`, `modelled_initial`, `modelled` (USD) and `log_ratio_initial` / `log_ratio`; an optional boolean `in_fit` marks the storms the objective used |
| `n_evaluations` | `int` | Objective evaluations used by the optimiser |
| `method`, `message` | `str` | Optimiser used, optimiser status message |
| `rmse_log10` | `float` (property) | `sqrt(objective)`; typical factor error is `10 ** rmse_log10` |

```python
print(result.summary())
result.table
print(f"typical factor error: {10 ** result.rmse_log10:.2f}x")
```

`summary()` prints a multi-line before/after report of every calibrated parameter plus the
objective and its implied "typical factor error" (`10 ** sqrt(objective)`) &#8212; a $25 B storm
modelled at $50 B and a $1 B storm modelled at $2 B both contribute a factor of 2 to this number.

## Validating out of sample

Two helpers in `natcat.calibration.validation` say whether a fit survives contact with a storm it
has not seen:

```python
from natcat.calibration import bootstrap_params, leave_one_out

loo = leave_one_out(wind_cases, EmanuelVulnerability(), param_names=["v_half_kt"], seed=0)
print(f"leave-one-out factor error: {loo.attrs['factor_error']:.2f}x")

draws = bootstrap_params(wind_cases, EmanuelVulnerability(), param_names=["v_half_kt"], n_resamples=200, seed=0)
print(draws["v_half_kt"].quantile([0.05, 0.95]))
```

`leave_one_out(cases, model, *, param_names=None, bounds=None, method="global", maxiter=100, seed=0)`
refits with each storm withheld and scores the withheld storm with that fit, returning one row per
storm plus `attrs["factor_error"]`. `bootstrap_params(cases, model, *, n_resamples=200, param_names=None, bounds=None, method="global", maxiter=60, seed=0)`
resamples the storms with replacement and returns one row of parameters per resample.

On the shipped calibration these give 2.83x leave-one-out against 2.43x in sample, and a 90 %
interval of 139&#8211;188 kt on `v_half_kt`.

## The hazard grid, as a diagnostic

`calibrate_hazard_grid` recomputes the footprint of every input at each `(decay_exponent,
asymmetry_factor)` combination and refits the vulnerability there, reporting the point with the
lowest calibrated objective. **It no longer chooses any package default.** Choosing the wind field
by loss fit is exactly what produced the compensating errors of natcat 0.1 (see
[Calibration methodology](../methodology/calibration.md#what-went-wrong-in-natcat-01)); the wind
field is now fitted to wind radii in [step 1](#step-1-fitting-the-wind-field-to-wind-radii). The
grid remains useful for a sensitivity study &#8212; how much does the loss fit care about the wind
field? &#8212; and nothing more.

```python
from natcat.calibration import calibrate_hazard_grid

grid = calibrate_hazard_grid(
    inputs, EmanuelVulnerability(), param_names=["v_half_kt"],
    decay_exponents=(0.5, 0.75, 1.0), asymmetry_factors=(0.3, 0.5),
    maxiter=200, seed=0,
)
print(grid.summary())
```

`HazardGridResult.table` holds one row per grid point (`decay_exponent`, `asymmetry_factor`,
`objective`, `factor_error`, calibrated parameters); `results` maps each `(exponent, asymmetry)`
pair to its full `CalibrationResult`; `best_hazard` is the lowest-objective hazard parameters as a
`dict`, and `hazard_factory()` turns them into a `functools.partial(TropicalCycloneHazard, ...)`.
`implied_decay_exponents(data_dir)` similarly survives as a quick look at the exponent that observed
radii imply, without the full fit.

## Plotting

```python
from natcat import plotting
from natcat.vulnerability import CALIBRATED_PARAMS, ValueDependentVulnerability

plotting.apply_style()
fig, ax = plotting.plot_calibration(result, title="Modelled vs observed storm loss")
fig, ax = plotting.plot_damage_functions(
    result.model,
    legacy=ValueDependentVulnerability(**CALIBRATED_PARAMS),
    interval=(139.1, 188.4),
    title="Calibrated damage function against the published range",
)
```

`plot_calibration` draws modelled versus observed loss per storm on a log-log scatter, with the 1:1
line, a shaded `band_factor`-wide band around it, the starting model's points in grey
(`show_initial=True`, labelled by `initial_label`) and per-storm name labels (`label_storms=True`).
If the result's table carries a boolean `in_fit` column, storms that were scored but not fitted are
drawn hollow.

![Modelled vs observed storm loss, before and after calibration](../assets/figures/calibration_scatter.png){ width="100%" }
*Figure: modelled against observed loss on a log-log scale; filled markers are the seven fitted
wind-driven storms, hollow markers the mixed storms that were scored only.*

`plot_damage_functions` draws the calibrated curve against the band spanned by `literature`
(default `LITERATURE_V_HALF_KT`), optionally a lighter band for the fitted `interval` and a dashed
`legacy` curve.

![Calibrated damage function against the published range](../assets/figures/calibration_curves.png){ width="100%" }
*Figure: the calibrated Emanuel curve, the published USA range, the bootstrap interval and the
legacy natcat 0.1 logistic (dashed).*

`plot_value_dependent_curves` still draws the damage-ratio curve of a `ValueDependentVulnerability`
for several tile values (`tivs`, default `1e5` to `1e9`), and `plot_hazard_grid` still draws the
calibrated factor error as a heat map over a hazard grid; both go with the legacy model and the
diagnostic grid above.

## Using the calibrated model

`result.model` is a plain `VulnerabilityModel`, so it drops into `LossCalculator` and
`LossSimulator` exactly like `WindVulnerability`. If you don't need to re-run the calibration at
all, `EmanuelVulnerability.calibrated()` gives you the shipped result directly, using the
parameters in `EMANUEL_CALIBRATED_PARAMS`:

```python
from natcat.exposure import load_litpop_exposure
from natcat.hazards import TropicalCycloneHazard
from natcat.loss import LossCalculator
from natcat.tracks import load_best_track
from natcat.vulnerability import EmanuelVulnerability

track = load_best_track(2018, "al", "14")
portfolio = load_litpop_exposure("USA", bounds=(24.5, 32.0, -87.6, -80.0))

model = EmanuelVulnerability.calibrated()   # or result.model from a fresh calibration
calc = LossCalculator(TropicalCycloneHazard(track), model)   # fitted hazard defaults too
calc.compute(portfolio)
print(f"Calibrated ground-up loss: ${calc.total_loss:,.0f}")
```

```python
from natcat.loss import LossSimulator

simulator = LossSimulator(catalog, portfolio, model, seed=42)
results = simulator.run(n_years=1000)
```

`TropicalCycloneHazard`'s own defaults &#8212; the intensity-dependent decay exponent and
`asymmetry_factor=0.35` &#8212; are the wind field `.calibrated()` was fitted on top of, so passing
the track alone is enough. Overriding them invalidates the damage-curve fit: the two steps are
independent in *how* they are fitted, not in what they mean together.

### Calibrating on another wind basis

The curve is a function of *a* wind, so a hazard with a [land surface](../methodology/land-surface.md)
needs its own fit. `cases_from_inputs` takes any hazard factory, so the same protocol runs on the
over-land wind:

```python
from functools import partial

from natcat.calibration import cases_from_inputs, load_inputs
from natcat.hazards import SiteCoefficients, TropicalCycloneHazard

land = SiteCoefficients.load("data/processed/site_coefficients/all_esa_worldcover_s8_f3_built_up_r0.002_t150.npz")
cases = cases_from_inputs(
    load_inputs(".cache/calibration_inputs_v2.pkl"),
    partial(TropicalCycloneHazard, land_surface=land, intensity_measure="sustained_1min"),
)
```

`scripts/calibrate.py --bases marine,land_sustained,land_gust --land-surface PATH` does this end to
end and writes the results into `docs/assets/data/calibration_result.json` under `bases`. The
shipped answers are \(v_{\text{half}} = 118\) kt on the over-land sustained basis (2.22x in sample,
2.51x leave-one-out) and 168 kt on the over-land 3-second gust basis (2.18x / 2.46x), against
163 kt and 2.43x / 2.83x for the marine default; each basis has its own a-priori
\(v_{\text{thresh}}\), which is never fitted. `EmanuelVulnerability.calibrated(basis)` and
`EmanuelVulnerability.for_hazard(hazard)` return them. **The marine set remains the package
default**, and the three fitted values are not comparable with each other or with the published
range &#8212; they are parameters of three different wind speeds.

Do not read 2.22x against 2.43x as "the land basis fits better". The same seven storms are scored on
every basis, so the comparison is paired, and the script writes that comparison to the JSON as
`basis_comparison`: 5 of 7 storms improve (one-sided sign test p = 0.23), the paired bootstrap puts
P(land better) at 0.80 with a 90 % interval of [&#8722;0.64, +0.16] on the factor-error difference,
Isaias alone accounts for the whole gain, and at each basis's best a-priori threshold the marine
basis fits best. **At seven storms the bases are not distinguishable by the loss fit**; the argument
for the land basis is the station-wind validation. See
[Land surface](../methodology/land-surface.md#are-the-land-bases-actually-better-at-n-7-no).

!!! warning "`ValueDependentVulnerability.calibrated()` is deprecated"
    Its parameters were fitted against the natcat 0.1 wind field and are inconsistent with the
    current default hazard; calling it emits a `DeprecationWarning`. Use
    `ValueDependentVulnerability(**CALIBRATED_PARAMS)` if you want that curve deliberately, for
    instance to reproduce a natcat 0.1 result. The class itself is not deprecated &#8212; it is
    still a perfectly good model to fit if you have data that can identify five parameters.

## Reference

| Signature | Returns |
|-----------|---------|
| `load_observed_losses(path=None, *, included_only=True)` | `pd.DataFrame` |
| `normalise_losses(df, *, reference_year=2018, method="gdp")` | `pd.DataFrame` (`method` also takes `"cpi"` or `"none"`) |
| `prepare_inputs(observed, *, exposure_loader=None, margin_deg=2.0, loss_column="observed_loss_ref_usd", data_dir=None, download=True, progress=True)` | `list[CaseInput]` |
| `cases_from_inputs(inputs, hazard_factory=TropicalCycloneHazard)` | `list[StormCase]` |
| `save_inputs(inputs, path)` / `load_inputs(path)` | `None` / `list[CaseInput]` (pickle round-trip) |
| `build_cases(observed, *, hazard_factory=TropicalCycloneHazard, inputs=None, **kwargs)` | `list[StormCase]` (shorthand for `prepare_inputs` + `cases_from_inputs`) |
| `save_cases(cases, path)` / `load_cases(path)` | `None` / `list[StormCase]` (pickle round-trip) |
| `storm_region(track, *, margin_deg=2.0, land_bounds=CONUS_BOUNDS)` | `(lat_min, lat_max, lon_min, lon_max)` |
| `Calibrator(cases, model, *, param_names=None, bounds=None)` | calibrator instance |
| `calibrator.fit(*, method="global", maxiter=200, seed=None, polish=True)` | `CalibrationResult` |
| `calibrator.modelled_losses(model=None)` | `NDArray`, per-case USD |
| `calibrator.table(model)` | `pd.DataFrame` |
| `leave_one_out(cases, model, *, param_names=None, bounds=None, method="global", maxiter=100, seed=0)` | `pd.DataFrame`, `attrs["factor_error"]` |
| `bootstrap_params(cases, model, *, n_resamples=200, param_names=None, bounds=None, method="global", maxiter=60, seed=0)` | `pd.DataFrame`, one row per resample |
| `load_wind_radii(source, *, years=(2004, 2020), min_wind_kt=64.0, max_latitude=45.0)` | `pd.DataFrame`, one row per fix and threshold |
| `model_wind_radii(radii, *, intercept=..., slope=..., asymmetry_factor=..., exponent=None, vmax_includes_motion=True)` | `NDArray`, modelled quadrant radii (nm) |
| `wind_radii_error(radii, modelled)` | `dict`: `objective`, `factor_error`, `bias`, `by_category`, `by_threshold` |
| `fit_wind_field(radii, *, folds=4, seed=0)` | `WindFieldFit` |
| `calibrate_hazard_grid(inputs, model, *, decay_exponents=(0.5,0.75,1.0,1.5,2.0), asymmetry_factors=(0.3,0.5,0.7), param_names=None, bounds=None, method="global", maxiter=200, seed=None, progress=True)` | `HazardGridResult` (diagnostic only) |
| `hazard_grid_result.hazard_factory()` / `.summary()` | `partial(TropicalCycloneHazard, ...)` / `str` |
| `EmanuelVulnerability(*, v_thresh_kt=50.0, v_half_kt=145.2, v_half_slope=0.0, tiv_ref=1e7, v_half_bounds=(100.0, 300.0))` | model instance |
| `EmanuelVulnerability.calibrated(**overrides)` | model instance with `EMANUEL_CALIBRATED_PARAMS` |
| `ValueDependentVulnerability(*, threshold_kt=40.0, v50_ref=105.0, v50_slope=0.0, k=0.12, scale=1.0, tiv_ref=1e7, v50_bounds=(50.0, 250.0))` | model instance (legacy) |
| `ValueDependentVulnerability.calibrated(**overrides)` | model instance with `CALIBRATED_PARAMS`; **deprecated** |
| `plotting.plot_calibration(result, *, ax=None, show_initial=True, label_storms=True, band_factor=2.0, initial_label="Before calibration", title=None, subtitle=None, theme=None)` | `(fig, ax)` |
| `plotting.plot_damage_functions(model, *, literature=None, legacy=None, interval=None, ax=None, title=None, subtitle=None, theme=None)` | `(fig, ax)` |
| `plotting.plot_wind_field_fit(radii, fit, *, title=None, subtitle=None, theme=None)` | `(fig, axes)` |
| `plotting.plot_value_dependent_curves(model, *, tivs=(1e5,...,1e9), reference=None, ax=None, title=None, subtitle=None, theme=None)` | `(fig, ax)` |
| `plotting.plot_hazard_grid(result, *, ax=None, title=None, subtitle=None, theme=None)` | `(fig, ax)` |

`theme=None` draws a chart in the package's default chart theme; see [Plotting](plotting.md#house-style).

See the full [API reference](../api/calibration.md) for parameter and type details.
