# Calibration

`natcat.calibration` fits the five parameters of `ValueDependentVulnerability` to the NHC damage
totals of 19 US landfalls, and picks the wind-field decay exponent and asymmetry factor with an
outer grid search. The shipped result, `ValueDependentVulnerability.calibrated()`, reproduces the
observed totals with a typical factor error of 1.89x (4.35x before calibration). To run it
yourself, see the [calibration user guide](../user-guide/calibration.md).

## Value-dependent vulnerability

Gridded exposure such as LitPop has no building attributes, but tile value is a proxy for what
stands on it: high-value tiles are dense, engineered stock; low-value tiles are rural light-frame
construction. The model keeps the [logistic damage function](vulnerability.md) of
`WindVulnerability` and lets the half-damage wind speed vary with the decadic logarithm of tile
value:

\[
v_{50}(\text{tiv}) = v_{50,\text{ref}} + v_{50,\text{slope}} \Big(\log_{10}(\text{tiv}) - \log_{10}(\text{tiv}_{\text{ref}})\Big)
\]

\[
\text{MDR}(v) =
\begin{cases}
0, & v < v_{\text{threshold}} \\[4pt]
\dfrac{s}{1 + \exp\big(-k (v - v_{50}(\text{tiv}))\big)}, & v \ge v_{\text{threshold}}
\end{cases}
\]

\(v\) is wind speed (kt) and \(\text{tiv}\) the tile value (USD). The scale \(s\) is the share of
tile value that wind can destroy: gridded exposure mixes buildings with land, infrastructure and
contents that never reach a total loss.

| Parameter | Default | Bounds | Calibrated | Meaning |
|---|---|---|---|---|
| `threshold_kt` | 40 kt | 34-55 | 34.0 | No damage below this wind speed |
| `v50_ref` | 105 kt | 80-180 | 80.0 | \(v_{50}\) of a tile worth `tiv_ref` |
| `v50_slope` | 0 kt/decade | -10 to 30 | 19.7 | Change in \(v_{50}\) per factor of 10 in tile value; positive means higher-value tiles are sturdier |
| `k` | 0.12 /kt | 0.08-0.30 | 0.080 | Logistic steepness |
| `scale` | 1.0 | 0.05-1.0 | 0.53 | Upper limit \(s\) of the damage ratio |

Two settings are fixed, not calibrated. `tiv_ref` (default $10 M) sets the pivot of the slope.
`v50_bounds` (default 90-250 kt) clips \(v_{50}(\text{tiv})\); the 90 kt floor keeps every tile at
least as sturdy as a light-frame residential curve. With `v50_slope = 0` and `scale = 1` the model
reduces to a single `WindVulnerability` curve.

## Objective function

`Calibrator` minimises the weighted mean squared decadic log ratio of modelled to observed loss
over the calibration storms \(s\):

\[
J(\theta) = \frac{\sum_s w_s \,\big[\log_{10} L_s(\theta) - \log_{10} O_s\big]^2}{\sum_s w_s}
\]

\(L_s(\theta)\) is the modelled ground-up loss, \(O_s\) the normalised observed loss and \(w_s\)
the storm's `weight` (default 1). Modelled losses are floored at $1 so the logarithm stays finite.

The log ratio is symmetric (a factor-of-two miss costs the same in either direction) and
scale-fair: observed losses span about $1 B (Hanna, 2020) to $26.5 B (Andrew, 1992) nominal, and a
squared-USD objective would fit only the largest storms. The reported typical factor error is
\(10^{\sqrt{J}}\) (`10 ** CalibrationResult.rmse_log10`).

## Optimiser

`Calibrator.fit(method="global")` runs `scipy.optimize.differential_evolution` within the bounds,
then a bounded Nelder-Mead polish. A global search is needed because \(J\) is not convex:
`threshold_kt`, `v50_ref` and `k` trade off against each other. `method="local"` runs Nelder-Mead
from the current parameters. `fit` never returns parameters worse than the starting model.

## Hazard parameter grid

The Rankine decay exponent and motion-asymmetry factor ([Wind field](wind-field.md)) change every
footprint, so they cannot sit in the inner optimisation, which reuses cached footprints.
`calibrate_hazard_grid` treats them as an outer loop: at each grid point it recomputes all
footprints, runs a full `Calibrator.fit`, and keeps the point with the lowest calibrated
objective. The default grid is exponent ∈ {0.5, 0.75, 1.0, 1.5, 2.0} × asymmetry ∈ {0.3, 0.5, 0.7}.

![Calibrated factor error over the hazard-parameter grid](../assets/figures/calibration_hazard_grid.png){ width="100%" }
*Figure: typical factor error after calibration at every (decay exponent, asymmetry factor) grid
point; the circled cell is the winner.*

Lower exponents fit better across the grid (1.77x-2.08x). Exponent 0.5 with asymmetry 0.3, the
"modified Rankine" shape, wins and is the package default (`DEFAULT_DECAY_EXPONENT`,
`DEFAULT_ASYMMETRY_FACTOR` in `natcat.hazards.wind_field`).

`implied_decay_exponents` gives an independent check. It inverts the Rankine profile at every
hurricane-strength best-track fix that reports both an RMW and a 34/50/64 kt wind radius (5,153
fixes, 143 storms, 2000-2020). The median implied exponent is 0.53 (IQR 0.41-0.68; 0.48 for
Category 1-2, 0.62 for Category 3+), in line with the loss-calibrated 0.5.

## Observed-loss data

The bundled table (`natcat/calibration/data/nhc_us_landfall_losses.csv`) holds the total damage
estimate from each storm's NHC Tropical Cyclone Report (TCR), in nominal USD of the loss year. It
is the NHC's economic damage assessment, not an insured loss.

`normalise_losses` scales losses to the exposure reference year (2018 for LitPop):

| `method` | Scaling |
|---|---|
| `"gdp"` (default) | Ratio of US nominal GDP; a compact proxy for the price × wealth × population normalisation of Pielke et al. (2008) |
| `"cpi"` | Ratio of US CPI-U annual averages (prices only) |
| `"none"` | No scaling |

Each row has a `damage_driver` (`wind`, `mixed`, `surge`, `flood`) and an `include` flag. Storms
whose TCR attributes most damage to surge or rainfall flooding are excluded because the model is
wind-only: Katrina and Rita (2005), Ike (2008), Irene (2011), Sandy (2012), Matthew (2016), Harvey
(2017), Florence (2018) and Dorian (2019). The default set is 19 landfalls from 1989-2020 flagged
`wind` or `mixed`.

## Result

`scripts/calibrate.py` on the 19-storm set, GDP-normalised to 2018:

| | Before | After |
|---|---|---|
| Hazard | exponent 2.0, asymmetry 0.5 | exponent 0.5, asymmetry 0.3 |
| Vulnerability | constructor defaults | `CALIBRATED_PARAMS` (table above) |
| Typical factor error | 4.35x | 1.89x |

Seventeen of 19 storms land within a factor of two. The per-storm table is in
`docs/assets/data/calibration_result.json`.

Three parameters sit on a bound by design. Storm totals cannot distinguish a flat curve on a
fully damageable tile (`k=0.054, scale=1.0`, 1.77x) from a steeper curve on a partly damageable one
(`k=0.08, scale=0.53`, 1.89x). The flat solution puts about 20 % damage on low-value tiles at
tropical-storm force, which post-event surveys do not support. The lower bound on `k` (a 20-80 %
transition no wider than 35 kt) resolves this on the plausible side at a small cost in fit. Relax
`bounds=` in `Calibrator` if your loss data can discriminate the shape.

## Limitations

- **Economic, not wind-only, loss.** TCR totals include surge, flooding and often indirect costs.
  Even `wind`/`mixed` storms carry some non-wind damage, which biases the fit towards higher wind
  vulnerability.
- **National normalisation.** GDP scaling ignores faster coastal growth, so storms from 1989-1992
  are likely under-normalised. CPI scaling ignores exposure growth entirely.
- **LitPop is not insured value.** The curve is fitted against the LitPop value surface and does
  not transfer cleanly to a portfolio valued on another basis (e.g. insured TIV).
- **Small sample.** Nineteen storms drive five parameters; a few storms with unusual damage can
  move the fit.
- **Identifiability.** `v50_slope` is only identified if the storms hit different mixes of tile
  value; otherwise it trades off against `v50_ref`. The `k`-`scale` ridge above is resolved by a
  bound, not by data. Spatial (county or claims) losses would resolve both.
- **Unaudited data.** The bundled losses were transcribed from TCR summaries and not independently
  audited. Check them against the reports, or supply your own via `load_observed_losses(path=...)`.

## References

- National Hurricane Center. *Tropical Cyclone Reports.* <https://www.nhc.noaa.gov/data/tcr/>
- Pielke, R. A., Gratz, J., Landsea, C. W., Collins, D., Saunders, M. A., & Musulin, R. (2008).
  Normalized Hurricane Damage in the United States: 1900-2005. *Natural Hazards Review*, 9(1),
  29-42.
- Weinkle, J., Landsea, C., Collins, D., Musulin, R., Crompton, R. P., Klotzbach, P. J., & Pielke,
  R. (2018). Normalized hurricane damage in the continental United States 1900-2017.
  *Nature Sustainability*, 1, 808-813.
- Storn, R., & Price, K. (1997). Differential Evolution: A Simple and Efficient Heuristic for
  Global Optimization over Continuous Spaces. *Journal of Global Optimization*, 11(4), 341-359.
- Willoughby, H. E., Darling, R. W. R., & Rahn, M. E. (2006). Parametric Representation of the
  Primary Hurricane Vortex. Part II: A New Family of Sectionally Continuous Profiles. *Monthly
  Weather Review*, 134(4), 1102-1120.
