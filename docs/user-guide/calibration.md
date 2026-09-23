# Calibration

This page shows how to fit a vulnerability model to observed storm losses with
`natcat.calibration`. If you only need the shipped fit, use
`ValueDependentVulnerability.calibrated()` and skip to
[Using the calibrated model](#using-the-calibrated-model). The model, objective and results are
described in [Calibration methodology](../methodology/calibration.md).

```python
from natcat.calibration import (
    Calibrator, cases_from_inputs, load_observed_losses, normalise_losses, prepare_inputs,
)
from natcat.vulnerability import ValueDependentVulnerability

observed = normalise_losses(load_observed_losses(), reference_year=2018)  # GDP-normalised
inputs = prepare_inputs(observed)       # best track + LitPop exposure per storm (slow, once)
cases = cases_from_inputs(inputs)       # wind footprint at the default hazard
result = Calibrator(cases, ValueDependentVulnerability()).fit(seed=0)
print(result.summary())
```

`result.model` is a calibrated `VulnerabilityModel` that drops into `LossCalculator` or
`LossSimulator`.

## Observed losses

`load_observed_losses()` reads the bundled NHC US-landfall table; `load_observed_losses(path=...)`
reads your own CSV (insured losses, another country, another storm set). Required columns
(`REQUIRED_COLUMNS`): `storm_id`, `name`, `year`, `basin`, `storm_number`, `observed_loss_usd`,
`loss_year`. Optional columns:

| Column | Meaning |
|---|---|
| `damage_driver` | `wind` / `mixed` / `surge` / `flood`; informational |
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

Loading tracks and exposure is slow and independent of the hazard parameters, so it is split from
the footprint step:

- `prepare_inputs(observed)` returns one `CaseInput` per storm. It loads the best track
  (`load_best_track`), boxes the over-land part of the track (`storm_region`, `margin_deg=2.0`,
  clipped to `CONUS_BOUNDS`) and loads LitPop USA for that box. Pass
  `exposure_loader=lambda bounds: ...` to use other exposure. Storms that never reach land, or
  whose box holds no exposure, are skipped with a warning.
- `cases_from_inputs(inputs, hazard_factory=TropicalCycloneHazard)` evaluates each footprint and
  returns `StormCase`s. Pass `functools.partial(TropicalCycloneHazard, decay_exponent=...,
  asymmetry_factor=...)` for a different hazard.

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
loss table. `build_cases(observed, hazard_factory=...)` combines both steps, and
`save_cases`/`load_cases` pickle finished cases for a single hazard setting.

## Fitting

```python
calibrator = Calibrator(cases, ValueDependentVulnerability())
result = calibrator.fit(method="global", maxiter=200, seed=0)
```

`Calibrator(cases, model, *, param_names=None, bounds=None)` accepts any `VulnerabilityModel`
with `params` and `with_params`.

| Option | Effect |
|---|---|
| `param_names` | Fit only these parameters; the rest stay at their starting values |
| `bounds` | `{name: (lo, hi)}`; defaults to the model's `DEFAULT_BOUNDS`, else `(0.1x, 10x)` of the start |
| `method="global"` | Differential evolution, then a Nelder-Mead polish (`polish=True`). Default |
| `method="local"` | Bounded Nelder-Mead from the current parameters; for quick re-fits |

If the optimiser does not improve on the start, `fit` keeps the starting parameters and logs a
warning.

`CalibrationResult` holds:

| Attribute | Content |
|---|---|
| `model`, `initial_model` | Calibrated and starting model |
| `params`, `initial_params` | Parameter dicts after and before |
| `objective`, `initial_objective` | Weighted mean squared log10 ratio |
| `rmse_log10` | `sqrt(objective)`; typical factor error is `10 ** rmse_log10` |
| `table` | Per storm: `observed`, `modelled_initial`, `modelled`, `log_ratio_initial`, `log_ratio`, `weight` |
| `n_evaluations`, `method`, `message` | Optimiser diagnostics |

## Hazard parameter grid

To refit the wind-field decay exponent and asymmetry factor as well, run the outer grid
([methodology](../methodology/calibration.md#hazard-parameter-grid)):

```python
from natcat.calibration import calibrate_hazard_grid

grid = calibrate_hazard_grid(
    inputs, ValueDependentVulnerability(),
    decay_exponents=(0.5, 0.75, 1.0, 1.5, 2.0), asymmetry_factors=(0.3, 0.5, 0.7),
    maxiter=200, seed=0,
)
print(grid.summary())
result = grid.best                       # CalibrationResult at the winning hazard
hazard_factory = grid.hazard_factory()   # partial(TropicalCycloneHazard, **grid.best_hazard)
```

`grid.table` has one row per grid point (`decay_exponent`, `asymmetry_factor`, `objective`,
`factor_error`, fitted parameters) and `grid.results` maps each `(exponent, asymmetry)` pair to its
`CalibrationResult`. On the bundled data the winner is the package default (0.5, 0.3).

## Plotting

```python
from natcat import plotting
from natcat.vulnerability import WindVulnerability

plotting.apply_style()
plotting.plot_calibration(result)                                       # modelled vs observed
plotting.plot_value_dependent_curves(result.model, reference=WindVulnerability("Frame"))
plotting.plot_hazard_grid(grid)                                         # factor-error heat map
```

Each returns `(fig, ax)`. `plot_calibration` draws a log-log scatter with the 1:1 line, a
`band_factor` band (default 2), the pre-calibration points (`show_initial`) and storm labels
(`label_storms`). `plot_value_dependent_curves` draws one curve per tile value in `tivs` (default
1e5-1e9).

![Modelled vs observed storm loss, before and after calibration](../assets/figures/calibration_scatter.png){ width="100%" }
*Figure: modelled against observed loss for the calibration set.*

![Calibrated damage-ratio curves by tile value](../assets/figures/calibration_curves.png){ width="100%" }
*Figure: calibrated damage ratio by LitPop tile value; uncalibrated `WindVulnerability("Frame")`
dashed.*

## Using the calibrated model

```python
from natcat.exposure import load_litpop_exposure
from natcat.hazards import TropicalCycloneHazard
from natcat.loss import LossCalculator, LossSimulator
from natcat.tracks import load_best_track
from natcat.vulnerability import ValueDependentVulnerability

track = load_best_track(2018, "al", "14")
portfolio = load_litpop_exposure("USA", bounds=(24.5, 32.0, -87.6, -80.0))

model = ValueDependentVulnerability.calibrated()   # or result.model
calc = LossCalculator(TropicalCycloneHazard(track), model)
calc.compute(portfolio)
print(f"Ground-up loss: ${calc.total_loss:,.0f}")

results = LossSimulator(catalog, portfolio, model, seed=42).run(n_years=1000)  # fitted SyntheticTCCatalog
```

`LossCalculator` and `LossSimulator` pass `tiv=` to the vulnerability, so the damage ratio varies
by tile value with no further setup. `TropicalCycloneHazard()` already uses the calibrated hazard
(`decay_exponent=0.5`, `asymmetry_factor=0.3`); override it only if your own grid run picks
different values.

## Reference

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
| `Calibrator.modelled_losses(model=None)`, `Calibrator.table(model)` | per-case USD array, `pd.DataFrame` |
| `calibrate_hazard_grid(inputs, model, *, decay_exponents=..., asymmetry_factors=..., param_names=None, bounds=None, method="global", maxiter=200, seed=None, progress=True)` | `HazardGridResult` |
| `implied_decay_exponents(source, *, min_wind_kt=64.0)` | `pd.DataFrame` |
| `ValueDependentVulnerability(*, threshold_kt=40.0, v50_ref=105.0, v50_slope=0.0, k=0.12, scale=1.0, tiv_ref=1e7, v50_bounds=(90.0, 250.0))` | model |
| `ValueDependentVulnerability.calibrated(**overrides)` | model with `CALIBRATED_PARAMS` |
| `plotting.plot_calibration(result, *, ax=None, show_initial=True, label_storms=True, band_factor=2.0, title=None)` | `(fig, ax)` |
| `plotting.plot_value_dependent_curves(model, *, tivs=(1e5, 1e6, 1e7, 1e8, 1e9), reference=None, ax=None, title=None)` | `(fig, ax)` |
| `plotting.plot_hazard_grid(result, *, ax=None, title=None)` | `(fig, ax)` |

See the [API reference](../api/calibration.md) for details.
