# Calibration

!!! warning "Experimental"
    The calibration is experimental. The damage curve rests on seven US landfalls, typical errors
    are a factor of 2 to 3, and the fitted values may change between versions.

`natcat.calibration` fits the model in two independent steps:

1. The **wind field** is fitted to observed NHC wind radii, never to losses. See
   [Wind field](wind-field.md#fitting-the-wind-field-to-observed-wind-radii).
2. The **damage function** is fitted to observed storm losses on top of that wind field, with one
   free parameter.

This page covers step 2. The shipped result, `EmanuelVulnerability.calibrated()`, has a half-damage
wind speed of 163 kt and reproduces the seven wind-driven US landfalls with a typical factor error
of 2.43x (2.83x leave-one-out). To run it yourself, see the
[calibration user guide](../user-guide/calibration.md).

## Damage function

The default curve is the cubic sigmoid of Emanuel (2011), `EmanuelVulnerability` (formula and
parameters in [Vulnerability](vulnerability.md#the-emanuel-damage-function)). It suits a fit to
storm totals: damage is zero below the threshold and rises continuously from it, grows with the
cube of the wind excess, and saturates at 1, so a tile can be destroyed.

Only \(v_{\text{half}}\) is fitted. \(v_{\text{thresh}}\) is held at the literature value of 50 kt
(25.7 m/s) and the value slope at zero. The [sensitivities](#sensitivities) show what freeing
either does.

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
\(10^{\sqrt{J}}\) (`10 ** CalibrationResult.rmse_log10`). The
[wind-radii fit](wind-field.md#objective) uses the same objective on radii.

## Optimiser

`Calibrator.fit(method="global")` (default) runs `scipy.optimize.differential_evolution` within the
model's bounds, then a bounded Nelder-Mead polish. For a single parameter `method="local"` reaches
the same answer faster. `fit` never returns parameters worse than the starting model.

## Observed-loss data

The bundled table (`natcat/calibration/data/nhc_us_landfall_losses.csv`) holds the total damage
estimate from each storm's NHC Tropical Cyclone Report (TCR), in nominal USD of the loss year. It
is the NHC's economic damage assessment, not an insured loss.

`normalise_losses` scales losses to the exposure reference year (2018 for LitPop):

*Table: loss normalisation methods of `normalise_losses`; all scale nominal USD to reference-year USD.*

| `method` | Scaling |
|---|---|
| `"gdp"` (default) | Ratio of US nominal GDP; a compact proxy for the price × wealth × population normalisation of Pielke et al. (2008) |
| `"cpi"` | Ratio of US CPI-U annual averages (prices only) |
| `"none"` | No scaling |

Each row has a `damage_driver` (`wind`, `mixed`, `surge`, `flood`) and an `include` flag. Storms
whose TCR attributes most damage to surge or rainfall flooding are excluded because the model is
wind-only: Katrina and Rita (2005), Ike (2008), Irene (2011), Sandy (2012), Matthew (2016), Harvey
(2017), Florence (2018) and Dorian (2019). That leaves 19 landfalls from 1989–2020 flagged `wind`
or `mixed`.

The fit uses only the seven `wind` storms: Andrew (1992), Charley (2004), Jeanne (2004), Wilma
(2005), Michael (2018), Isaias (2020) and Zeta (2020). The 12 `mixed` storms are scored but do not
enter the objective, because their TCR totals include surge and flood damage that a wind-only
model would otherwise absorb into \(v_{\text{half}}\).

## Result

`scripts/calibrate.py`, on the shipped wind field, full untruncated tracks, LitPop exposure and GDP
normalisation to 2018:

*Table: shipped damage-function fit on the marine basis; wind in kt (1-min sustained, 10 m, over water), errors as typical factor on storm loss.*

| | Value |
|---|---|
| Fitted parameter | `v_half_kt` only (bounds 100–250 kt) |
| Starting value | 145.2 kt (CLIMADA default; Sealy & Strobl 2017) |
| Fitted value | 162.8 kt, shipped as 163 kt |
| Typical factor error, literature curve | 2.70x |
| Typical factor error, fitted | 2.43x |
| Leave-one-out factor error | 2.83x |
| Jackknife range of \(v_{\text{half}}\) | 157–174 kt |
| Bootstrap 90 % interval | 139–188 kt |

`EMANUEL_CALIBRATED_PARAMS` holds the parameters and `docs/assets/data/calibration_result.json`
the per-storm output.

The fitted value lies inside the published range for the USA, which in turn lies inside the
bootstrap interval:

*Table: published half-damage wind speeds for the USA against NatCat's; wind in kt (1-min sustained, 10 m).*

| Source | \(v_{\text{half}}\) |
|---|---|
| Sealy & Strobl (2017), CLIMADA default | 74.7 m/s = 145.2 kt |
| Eberenz, Lüthi & Bresch (2021), region NA2, RMSF-optimised | 86.0 m/s = 167.2 kt |
| Eberenz, Lüthi & Bresch (2021), region NA2, total-damage-ratio-optimised | 89.2 m/s = 173.4 kt |
| NatCat | 163 kt |

The Eberenz values (`LITERATURE_V_HALF_KT`) use LitPop exposure with CLIMADA's parametric winds,
the closest published setup to NatCat's. The 145.2 kt value in `LITERATURE_V_HALF_KT` is
the CLIMADA default that Eberenz et al. (2021) take from Sealy & Strobl (2017); Emanuel (2011) himself uses 150 kt, with 110 kt as a sensitivity.

![Calibrated damage function against the published range](../assets/figures/calibration_curves.png#only-light){ width="100%" }
![Calibrated damage function against the published range](../assets/figures/calibration_curves_dark.png#only-dark){ width="100%" }
*Figure: mean damage ratio (dimensionless) against 1-min sustained over-water wind (kt): the
calibrated Emanuel curve, the published values (145–173 kt: CLIMADA default after Sealy & Strobl
2017; Eberenz et al. 2021 NA2), the bootstrap 90 % interval (139–188 kt) and the legacy loss-tuned
logistic (dashed); grey rules mark C1–C5.*

### Per storm

Modelled/observed ratio after the fit; the fitted storms are the upper block.

*Table: modelled/observed loss per storm on the shipped curve, GDP-normalised to 2018; ratio dimensionless.*

| Storm | Year | Driver | Modelled / observed |
|---|---|---|---|
| Andrew | 1992 | wind | 1.84 |
| Charley | 2004 | wind | 1.65 |
| Jeanne | 2004 | wind | 1.29 |
| Wilma | 2005 | wind | 2.32 |
| Michael | 2018 | wind | 0.26 |
| Isaias | 2020 | wind | 0.24 |
| Zeta | 2020 | wind | 1.76 |
| Hugo | 1989 | mixed | 0.75 |
| Opal | 1995 | mixed | 0.48 |
| Fran | 1996 | mixed | 0.52 |
| Frances | 2004 | mixed | 0.46 |
| Ivan | 2004 | mixed | 0.20 |
| Dennis | 2005 | mixed | 1.20 |
| Gustav | 2008 | mixed | 0.55 |
| Irma | 2017 | mixed | 0.17 |
| Hanna | 2020 | mixed | 0.11 |
| Laura | 2020 | mixed | 0.47 |
| Sally | 2020 | mixed | 0.62 |
| Delta | 2020 | mixed | 0.12 |

![Modelled vs observed storm loss, before and after calibration](../assets/figures/calibration_scatter.png#only-light){ width="100%" }
![Modelled vs observed storm loss, before and after calibration](../assets/figures/calibration_scatter_dark.png#only-dark){ width="100%" }
*Figure: modelled ground-up against observed loss per storm (2018 USD; observed GDP-normalised),
log-log. Filled markers are the seven fitted wind-driven storms; hollow markers are the `mixed`
storms, scored but not fitted; grey dots and hairlines are the losses before calibration (CLIMADA
default curve). Storms whose name does not fit beside the marker carry a number listed under the
statistics table (1 = Fran, Opal and Sally, whose markers overlap; 2 = Frances; 3 = Laura).*

The `mixed` storms have a median ratio of 0.47: the wind model explains about half the reported
total of a storm whose damage was partly surge and flood.

Michael is the largest miss at 0.26 ($6.5 B modelled against $25 B reported). Much of its reported
damage is not in LitPop: Tyndall Air Force Base alone was about $5 B, and timber and agricultural
losses several billion more. Isaias (0.24) shows the same effect across the Northeast.

## Sensitivities

`scripts/calibrate.py` reports these variants; none is shipped.

*Table: calibration variants; fitted values in kt, errors as typical factor on storm loss.*

| Variant | Result | In-sample | Leave-one-out |
|---|---|---|---|
| Shipped: `v_half` on 7 wind storms | 162.8 kt | 2.43x | 2.83x |
| `v_half` on all 19 storms | 138.7 kt | 2.46x | 2.60x |
| `v_half` + `v_thresh` on 7 storms | 40.6 kt / 194 kt | 2.01x | 2.41x |
| `v_half` + value slope on 7 storms | 100 kt (on its bound) + 27 kt/decade | 2.08x | 2.31x |
| Loss-tuned draft logistic, not refitted, on the new wind field | - | 1.90x | - |

- All 19 storms: \(v_{\text{half}}\) drops 24 kt as the wind model absorbs surge and flood.
- Free \(v_{\text{thresh}}\): a flatter, wider curve. The threshold stays at the literature value.
- Value slope: \(v_{\text{half}}\) hits its lower bound, a sign of overfitting, so the slope stays
  at zero.

### Against the released version 0.1.0

*Table: typical factor error on storm loss (dimensionless, 1 is perfect) of natcat 0.1.0 with its
defaults and of this version, same 19 landfalls, LitPop exposure, losses GDP-normalised to 2018 USD.*

| Storms | natcat 0.1.0 | This version |
|---|---|---|
| 7 wind-driven (fitted) | 5.09x | 2.43x (2.83x leave-one-out) |
| 12 mixed-driver (not fitted) | 6.04x | 3.41x |
| All 19 | 5.68x | 3.05x |

Most of the gain comes from the wind field and track handling: the 0.1.0 damage curve on the new wind
scores 2.10x on the seven storms and 3.34x on all 19. Not every storm improves. Michael's
modelled/observed ratio falls from 0.64 to 0.26.

### The trade-off

An unreleased earlier calibration, called the loss-tuned draft in these docs, took another route.

The loss-tuned draft fitted the wind field and a five-parameter logistic curve to the same 19 loss totals.
The totals matched, but a wind field about twice too wide was offset by a flattened curve capped at
53 % damage.

That old curve, not even refitted, still fits storm totals better than the shipped one: 1.90x
against 2.43x on the same seven storms and the same wind field. The shipped calibration accepts
this in exchange for:

- a wind field that matches observed wind radii;
- a damage function of published form, whose one fitted parameter lands in the published range;
- one fitted parameter instead of seven (five curve and two hazard parameters);
- out-of-sample validation (leave-one-out, bootstrap, and 4-fold cross-validation of the wind
  field);
- a defensible spatial damage pattern: no damage below 50 kt and no ceiling on what a direct hit
  can destroy.

Storm totals likely prefer a flatter curve for three reasons: the default hazard has no
land-roughness reduction (see [Wind field](wind-field.md#what-is-not-modelled)), so intense
landfalls are over-modelled; real low-wind damage (trees, power lines, cleanup) exists below
50 kt; and LitPop misses assets several of these storms destroyed.

## Validation

`natcat.calibration.validation` provides the out-of-sample checks behind the result table:
`leave_one_out` refits with each storm held out and scores it (`table.attrs["factor_error"]`), and
`bootstrap_params` refits on storms resampled with replacement (`table.quantile([0.05, 0.95])`).
The wind field is cross-validated separately by `fit_wind_field(radii, folds=4)`.

## Hazard parameter grid

`calibrate_hazard_grid` refits the damage curve on a grid of fixed decay exponents and asymmetry
factors. It is a sensitivity diagnostic only; no package default is chosen from a loss fit.
`implied_decay_exponents` gives a quick look at the exponent implied by observed radii.

## Legacy: the value-dependent logistic

`ValueDependentVulnerability` and `CALIBRATED_PARAMS` still work. The model is a logistic curve
whose half-damage wind speed varies with the decadic logarithm of tile value:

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

with five calibratable scalars (`threshold_kt`, `v50_ref`, `v50_slope`, `k`, `scale`).
`CALIBRATED_PARAMS` are the loss-tuned draft values, fitted against the loss-tuned draft wind field, and are
inconsistent with the current hazard. `ValueDependentVulnerability.calibrated()` therefore emits a
`DeprecationWarning`; use `ValueDependentVulnerability(**CALIBRATED_PARAMS)` to reproduce a
loss-tuned draft result. The class remains a fittable model if your loss data can identify five
parameters.

## Limitations

- **Economic, not wind-only, loss.** TCR totals include surge, flooding and often indirect costs.
  Fitting only `wind` storms reduces this bias but does not remove it.
- **Small sample.** Seven storms drive one parameter. One storm with unusual damage moves the
  estimate by several knots (jackknife range 157–174 kt).
- **One basin.** Both steps use the Atlantic and the continental US; transfer to another basin is
  not established.
- **National normalisation.** GDP scaling ignores faster coastal growth, so storms from 1989–1992
  are likely under-normalised. CPI scaling ignores exposure growth entirely.
- **LitPop is not insured value.** The curve is fitted against the LitPop value surface and does
  not transfer cleanly to a portfolio valued on another basis (e.g. insured TIV). Michael's 0.26
  ratio is this effect.
- **Wind basis.** The shipped \(v_{\text{half}}\) belongs to the default over-water wind, with no
  land-roughness reduction; it absorbs that reduction rather than modelling it. Winds
  on another basis (gusts, over-land winds) need a curve refitted on them.
- **Unaudited data.** The bundled losses were transcribed from TCR summaries and not independently
  audited. Check them against the reports, or supply your own via `load_observed_losses(path=...)`.

## References

- National Hurricane Center. *Tropical Cyclone Reports.* <https://www.nhc.noaa.gov/data/tcr/>
- Emanuel, K. (2011). Global Warming Effects on U.S. Hurricane Damage. *Weather, Climate, and
  Society*, 3(4), 261–268.
- Eberenz, S., Lüthi, S., & Bresch, D. N. (2021). Regional tropical cyclone impact functions for
  globally consistent risk assessments. *Natural Hazards and Earth System Sciences*, 21, 393–415.
- Eberenz, S., Stocker, D., Röösli, T., & Bresch, D. N. (2020). Asset exposure data for global
  physical risk assessment. *Earth System Science Data*, 12(2), 817–833 (LitPop).
- Pielke, R. A., Gratz, J., Landsea, C. W., Collins, D., Saunders, M. A., & Musulin, R. (2008).
  Normalized Hurricane Damage in the United States: 1900–2005. *Natural Hazards Review*, 9(1),
  29–42.
- Sealy, K. S., & Strobl, E. (2017). A hurricane loss risk assessment of coastal properties in the
  Caribbean: Evidence from the Bahamas. *Ocean & Coastal Management*, 149, 42–51.
- Weinkle, J., Landsea, C., Collins, D., Musulin, R., Crompton, R. P., Klotzbach, P. J., & Pielke,
  R. (2018). Normalized hurricane damage in the continental United States 1900–2017.
  *Nature Sustainability*, 1, 808–813.
- Storn, R., & Price, K. (1997). Differential Evolution: A Simple and Efficient Heuristic for
  Global Optimization over Continuous Spaces. *Journal of Global Optimization*, 11(4), 341–359.
