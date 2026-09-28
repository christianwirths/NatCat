# Calibration

This page shows how to refit the wind field to observed wind radii and the damage function to
observed storm losses with `natcat.calibration`. Both fits ship as defaults: `TropicalCycloneHazard`
uses the fitted wind field and `EmanuelVulnerability.calibrated()` the fitted curve, so if you only
need those, skip to [Using the calibrated model](#using-the-calibrated-model). The method and
results are in [Calibration methodology](../methodology/calibration.md).

```python
from natcat.calibration import (
    Calibrator, cases_from_inputs, load_observed_losses, normalise_losses, prepare_inputs,
)
from natcat.vulnerability import EmanuelVulnerability

observed = normalise_losses(load_observed_losses(), reference_year=2018)  # GDP-normalised
inputs = prepare_inputs(observed)       # best track + LitPop exposure per storm (slow, once)
cases = cases_from_inputs(inputs)       # wind footprint at the default hazard
wind_cases = [c for c in cases if c.meta["damage_driver"] == "wind"]      # the seven fitted storms
result = Calibrator(wind_cases, EmanuelVulnerability(), param_names=["v_half_kt"]).fit(seed=0)
print(result.summary())
```

## Step 1: wind field from wind radii

`scripts/calibrate_wind_field.py` runs this end to end:

```python
from natcat.calibration import fit_wind_field, load_wind_radii

radii = load_wind_radii("data/raw", years=(2004, 2020))   # 5,254 rows, 131 Atlantic storms
fit = fit_wind_field(radii, folds=4, seed=0)              # WindFieldFit
print(fit.summary())
```

`load_wind_radii` keeps hurricane fixes equatorward of 45° with an observed RMW, one row per fix
and threshold. `model_wind_radii(radii, *, intercept, slope, asymmetry_factor)` evaluates the
modelled quadrant radii and `wind_radii_error(radii, modelled)` scores them (objective, factor
error, bias by category and threshold). `fit_wind_field` fits `(intercept, slope,
asymmetry_factor)` and, with `folds > 0`, cross-validates over whole storms. The shipped values
are the rounded fit: `DECAY_EXPONENT_INTERCEPT = 0.55`, `DECAY_EXPONENT_SLOPE = 0.27`,
`DEFAULT_ASYMMETRY_FACTOR = 0.35`. See
[Wind field](../methodology/wind-field.md#fitting-the-wind-field-to-observed-wind-radii).

## Observed losses

`load_observed_losses()` reads the bundled NHC US-landfall table; `load_observed_losses(path=...)`
reads your own CSV (insured losses, another country, another storm set). Required columns
(`REQUIRED_COLUMNS`): `storm_id`, `name`, `year`, `basin`, `storm_number`, `observed_loss_usd`,
`loss_year`. Optional columns:

*Table: Optional columns of the observed-loss table; `weight` dimensionless, losses in USD.*

| Column | Meaning |
|---|---|
| `damage_driver` | `wind` / `mixed` / `surge` / `flood`; copied to each case's `meta["damage_driver"]`. `scripts/calibrate.py` fits the `wind` rows only |
| `include` | Rows with `False` are dropped when `included_only=True` (default) |
| `normalisation_factor` | Overrides the factor `normalise_losses` would compute |
| `weight` | Objective weight (default 1); see [the objective](../methodology/calibration.md#objective-function) |
| `source`, `notes` | Free text, carried through |

`normalise_losses(df, reference_year=2018, method="gdp")` scales nominal losses to the exposure
reference year by US nominal GDP (`"gdp"`), US CPI-U (`"cpi"`) or not at all (`"none"`). It adds
`normalisation_factor` and `observed_loss_ref_usd` and does not mutate its input.

!!! warning "The bundled table is a starting point, not an authoritative loss database"
    Check it against the cited NHC Tropical Cyclone Reports, and prefer your own (e.g. insured)
    losses where available.

## Inputs and cases

Loading tracks and exposure is slow and independent of the hazard, so it is split from the
footprint step:

- `prepare_inputs(observed)` returns one `CaseInput` per storm. It loads the best track
  (`load_best_track`), boxes the over-land part of the track (`storm_region`, `margin_deg=2.0`,
  clipped to `CONUS_BOUNDS`) and loads LitPop USA for that box. Pass
  `exposure_loader=lambda bounds: ...` to use other exposure. Storms that never reach land, or
  whose box holds no exposure, are skipped with a warning.
- `cases_from_inputs(inputs, hazard_factory=TropicalCycloneHazard)` evaluates each footprint and
  returns `StormCase`s. Pass a `functools.partial(TropicalCycloneHazard, ...)` for a different
  hazard. The shipped curve was fitted on the default hazard, so any other hazard needs a refit.

Cache the inputs so repeated runs skip the download:

```python
from pathlib import Path
from natcat.calibration import load_inputs, save_inputs

path = Path(".cache/calibration_inputs.pkl")
if path.exists():
    inputs = load_inputs(path)
else:
    inputs = prepare_inputs(observed)
    save_inputs(inputs, path)
```

These are plain pickles; delete the file after changing `margin_deg`, the exposure loader or the
loss table. `build_cases(observed, hazard_factory=...)` combines both steps,
`save_cases`/`load_cases` pickle finished cases, and `cached_cases(inputs, hazard_factory,
path=...)` caches footprints per hazard configuration.

## Fitting

```python
calibrator = Calibrator(wind_cases, EmanuelVulnerability(), param_names=["v_half_kt"])
result = calibrator.fit(method="global", maxiter=200, seed=0)
```

`Calibrator(cases, model, *, param_names=None, bounds=None)` accepts any `VulnerabilityModel`
with `params` and `with_params`, including `EmanuelVulnerability`, `ValueDependentVulnerability`
and `WindVulnerability`.

*Table: `Calibrator` options; bounds in the parameter's own unit (kt for `v_half_kt`).*

| Option | Effect |
|---|---|
| `param_names` | Fit only these parameters; the rest stay at their starting values. The shipped fit uses `["v_half_kt"]` |
| `bounds` | `{name: (lo, hi)}`; defaults to the model's `DEFAULT_BOUNDS`, else `(0.1x, 10x)` of the start |
| `method="global"` | Differential evolution, then a Nelder-Mead polish (`polish=True`). Default |
| `method="local"` | Bounded Nelder-Mead from the current parameters; sufficient for one parameter |

If the optimiser does not improve on the start, `fit` keeps the starting parameters and logs a
warning.

`CalibrationResult` holds:

*Table: Attributes of `CalibrationResult`; the objective is in squared \(\log_{10}\) units, losses
in USD.*

| Attribute | Content |
|---|---|
| `model`, `initial_model` | Calibrated and starting model |
| `params`, `initial_params` | Parameter dicts after and before |
| `objective`, `initial_objective` | Weighted mean squared log10 ratio |
| `rmse_log10` | `sqrt(objective)`; typical factor error is `10 ** rmse_log10` |
| `table` | Per storm: `observed`, `modelled_initial`, `modelled`, `log_ratio_initial`, `log_ratio`, `weight` |
| `n_evaluations`, `method`, `message` | Optimiser diagnostics |

## Validating out of sample

```python
from natcat.calibration import bootstrap_params, leave_one_out

loo = leave_one_out(wind_cases, EmanuelVulnerability(), param_names=["v_half_kt"], seed=0)
print(f"leave-one-out factor error: {loo.attrs['factor_error']:.2f}x")

draws = bootstrap_params(wind_cases, EmanuelVulnerability(), param_names=["v_half_kt"], n_resamples=200, seed=0)
print(draws["v_half_kt"].quantile([0.05, 0.95]))
```

`leave_one_out` refits with each storm withheld and scores it, one row per storm.
`bootstrap_params` resamples storms with replacement and returns one row of parameters per
resample.

## Hazard grid (diagnostic)

`calibrate_hazard_grid(inputs, model, decay_exponents=..., asymmetry_factors=...)` refits the
damage curve at each fixed `(decay_exponent, asymmetry_factor)` pair and returns a
`HazardGridResult` (`table`, `results`, `best`, `best_hazard`, `hazard_factory()`). It is a
sensitivity study of how much the loss fit depends on the wind field; it does not choose any
package default ([methodology](../methodology/calibration.md#hazard-parameter-grid)).

## Plotting

```python
from natcat import plotting
from natcat.vulnerability import CALIBRATED_PARAMS, ValueDependentVulnerability

plotting.plot_calibration(result)
plotting.plot_damage_functions(
    result.model,
    legacy=ValueDependentVulnerability(**CALIBRATED_PARAMS),
    interval=(139.1, 188.4),
)
plotting.plot_wind_field_fit(radii, fit)
```

*Table: Calibration plotting functions and what each draws; no units.*

| Function | Draws |
|---|---|
| `plot_calibration` | Modelled vs observed loss, log-log, with the 1:1 line, a `band_factor` band (default 2), pre-calibration points and storm labels. Storms with `in_fit == False` in the table are hollow |
| `plot_damage_functions` | The curve against the published `literature` band (default `LITERATURE_V_HALF_KT`), an optional `interval` band and dashed `legacy` curve |
| `plot_wind_field_fit` | Implied decay exponent against intensity, and radius bias per category |
| `plot_value_dependent_curves`, `plot_hazard_grid` | Legacy value-dependent curves; factor error over a hazard grid |

Each returns `(fig, ax)` (`plot_wind_field_fit` returns `(fig, axes)`) and takes `theme=`; see
[Plotting](plotting.md).

![Modelled vs observed storm loss, before and after calibration](../assets/figures/calibration_scatter.png#only-light){ width="100%" }
![Modelled vs observed storm loss, before and after calibration](../assets/figures/calibration_scatter_dark.png#only-dark){ width="100%" }
*Figure: modelled against observed loss (2018 USD); filled markers are the seven fitted wind-driven
storms, hollow markers the mixed storms that were scored only; numbered markers are named under the
statistics table.*

## Using the calibrated model

```python
from natcat.exposure import load_litpop_exposure
from natcat.hazards import TropicalCycloneHazard
from natcat.loss import LossCalculator, LossSimulator
from natcat.tracks import load_best_track
from natcat.vulnerability import EmanuelVulnerability

track = load_best_track(2018, "al", "14")
portfolio = load_litpop_exposure("USA", bounds=(24.5, 32.0, -87.6, -80.0))

model = EmanuelVulnerability.calibrated()   # or result.model
calc = LossCalculator(TropicalCycloneHazard(track), model)
calc.compute(portfolio)
print(f"Ground-up loss: ${calc.total_loss:,.0f}")

results = LossSimulator(catalog, portfolio, model, seed=42).run(n_years=1000)  # fitted SyntheticTCCatalog
```

`TropicalCycloneHazard`'s defaults are the wind field the curve was fitted on. Overriding
`decay_exponent` or `asymmetry_factor` invalidates the damage-curve fit.

!!! warning "`ValueDependentVulnerability.calibrated()` is deprecated"
    Its parameters were fitted against the natcat 0.1 wind field and emit a `DeprecationWarning`.
    Use `ValueDependentVulnerability(**CALIBRATED_PARAMS)` to reproduce a natcat 0.1 result.

### Calibrating on another wind basis

A hazard with a [land surface](../methodology/land-surface.md) produces a different wind, so the
curve needs its own fit. Pass the hazard to `cases_from_inputs`:

```python
from functools import partial

from natcat.calibration import cases_from_inputs
from natcat.hazards import SiteCoefficients, TropicalCycloneHazard

land = SiteCoefficients.load("data/processed/site_coefficients/all_esa_worldcover_s8_f3_built_up_r0.002_t150.npz")
cases = cases_from_inputs(
    inputs, partial(TropicalCycloneHazard, land_surface=land, intensity_measure="sustained_1min"),
)
```

`scripts/calibrate.py --bases marine,land_sustained,land_gust --land-surface PATH` fits all three
and writes them to `docs/assets/data/calibration_result.json` under `bases`:

*Table: Shipped half-damage wind and loss-fit error per wind basis, seven wind-driven storms;
\(v_{\text{half}}\) in kt on that basis's own wind, factor errors dimensionless (modelled /
observed).*

| Basis | \(v_{\text{half}}\) (kt) | In-sample factor error (×) | Leave-one-out factor error (×) |
|---|---|---|---|
| `marine_1min` (default) | 163 | 2.43 | 2.83 |
| `land_sustained_1min` | 118 | 2.22 | 2.51 |
| `land_gust_3s` | 168 | 2.18 | 2.46 |

Each basis has its own a-priori \(v_{\text{thresh}}\), which is never fitted.
`EmanuelVulnerability.calibrated(basis)` returns a set and `EmanuelVulnerability.for_hazard(hazard)`
picks the one matching a hazard. The values are parameters of different wind speeds and are not
comparable with each other. At seven storms the loss fit does not distinguish the bases (the paired
comparison is in the JSON as `basis_comparison`); see
[Land surface](../methodology/land-surface.md).

## Reference

*Table: Calibration signatures; winds in kt, radii in nm, `margin_deg` in degrees, losses in USD.*

| Signature | Returns |
|-----------|---------|
| `load_observed_losses(path=None, *, included_only=True)` | `pd.DataFrame` |
| `normalise_losses(df, *, reference_year=2018, method="gdp")` | `pd.DataFrame` |
| `prepare_inputs(observed, *, exposure_loader=None, margin_deg=2.0, loss_column="observed_loss_ref_usd", data_dir=None, download=True, progress=True)` | `list[CaseInput]` |
| `cases_from_inputs(inputs, hazard_factory=TropicalCycloneHazard)` | `list[StormCase]` |
| `build_cases(observed, *, hazard_factory=TropicalCycloneHazard, inputs=None, **kwargs)` | `list[StormCase]` |
| `save_inputs` / `load_inputs`, `save_cases` / `load_cases` | pickle round-trips |
| `storm_region(track, *, margin_deg=2.0, land_bounds=CONUS_BOUNDS)` | `(lat_min, lat_max, lon_min, lon_max)` |
| `Calibrator(cases, model, *, param_names=None, bounds=None)` | calibrator |
| `Calibrator.fit(*, method="global", maxiter=200, seed=None, polish=True)` | `CalibrationResult` |
| `leave_one_out(cases, model, *, param_names=None, bounds=None, method="global", maxiter=100, seed=0)` | `pd.DataFrame`, `attrs["factor_error"]` |
| `bootstrap_params(cases, model, *, n_resamples=200, param_names=None, bounds=None, method="global", maxiter=60, seed=0)` | `pd.DataFrame`, one row per resample |
| `load_wind_radii(source, *, years=(2004, 2020), min_wind_kt=64.0, max_latitude=45.0)` | `pd.DataFrame` |
| `model_wind_radii(radii, *, intercept=..., slope=..., asymmetry_factor=..., exponent=None, vmax_includes_motion=True)` | modelled quadrant radii (nm) |
| `wind_radii_error(radii, modelled)` | `dict` |
| `fit_wind_field(radii, *, folds=4, seed=0)` | `WindFieldFit` |
| `calibrate_hazard_grid(inputs, model, *, decay_exponents=(0.5, 0.75, 1.0, 1.5, 2.0), asymmetry_factors=(0.3, 0.5, 0.7), param_names=None, bounds=None, method="global", maxiter=200, seed=None, progress=True)` | `HazardGridResult` |
| `EmanuelVulnerability(*, v_thresh_kt=50.0, v_half_kt=145.2, v_half_slope=0.0, tiv_ref=1e7, v_half_bounds=(100.0, 300.0), intensity_basis="marine_1min")` | model |
| `EmanuelVulnerability.calibrated(basis="marine_1min", **overrides)` | model |
| `ValueDependentVulnerability(*, threshold_kt=40.0, v50_ref=105.0, v50_slope=0.0, k=0.12, scale=1.0, tiv_ref=1e7, v50_bounds=(90.0, 250.0))` | model (legacy) |

See the [API reference](../api/calibration.md) for details.
