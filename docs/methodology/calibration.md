# Calibration

`natcat.calibration` fits the model to observations in **two independent steps**:

1. The **wind field** is fitted to observed NHC wind radii, and never to losses. That step lives on
   the [wind field page](wind-field.md#fitting-the-wind-field-to-observed-wind-radii).
2. The **damage function** is fitted to observed storm losses, on top of the wind field from step 1,
   with one free parameter.

This page covers step 2, the objective and optimiser shared by both, the observed-loss data and its
normalisation, the out-of-sample validation, and &#8212; because a small, imperfect observed-loss
table drives the result &#8212; a frank list of caveats to read before trusting a calibrated model
for anything beyond exploration. It also explains why the single-step calibration of natcat 0.1 had
to be replaced.

## What went wrong in natcat 0.1

natcat 0.1 fitted the wind field and the damage curve **against the same 19 storm loss totals**: an
outer grid over the Rankine decay exponent and the motion-asymmetry factor, and an inner fit of a
five-parameter logistic curve at every grid point. The winning combination was `exponent=0.5`,
`asymmetry=0.3` with `threshold_kt=34`, `v50_ref=80`, `v50_slope=19.7`, `k=0.08`, `scale=0.53`, and
a typical factor error of 1.89x &#8212; a good number.

It was good for the wrong reason. A storm total says how much loss there was, not **where** it sat,
so two errors could cancel:

- the wind field was far too wide (for Michael at landfall, 34/50/64 kt radii of 236/109/67 nm
  against 102/60/30 nm observed), which put damaging winds over far too much exposure;
- the damage curve was flattened and capped to compensate: damage began at 34 kt, and `scale=0.53`
  meant **no tile could ever lose more than 53 % of its value**, however hard it was hit.

The totals came out right; the spatial pattern did not. The model produced a broad fringe of
1&#8211;2 % damage wherever tropical-storm-force wind reached &#8212; visible as faint damage over
the whole US Southeast in the README animation of Hurricane Michael &#8212; while Mexico Beach,
which was flattened, was capped at just over half its value. Three of the five curve parameters sat
on their bounds, which is the usual symptom of an optimiser absorbing a bias in another component.

The rule that follows is simple: **fit each component
against observations of that component.** Wind fields are judged against winds. Only what is left
is fitted to losses.

## The damage function

The default aggregate curve is the cubic sigmoid of Emanuel (2011),
`natcat.vulnerability.EmanuelVulnerability` (see
[Vulnerability](vulnerability.md#the-emanuel-damage-function) for the formula and the parameter
table). Three properties make it the right thing to fit against storm totals: damage is exactly
zero below the threshold and rises continuously from it, so there is no tropical-storm fringe; it
grows with the **cube** of the wind excess; and it saturates at 1, so a tile can be destroyed.

Only \(v_{\text{half}}\) is fitted. \(v_{\text{thresh}}\) is held at the literature value of 50 kt
(25.7 m/s) and the optional value slope is held at zero. One free parameter against seven storms is
a deliberate choice: see [the sensitivities](#sensitivities-what-was-not-shipped) for what freeing
the others does.

## Objective function

`Calibrator` minimises the weighted mean squared decadic log ratio of modelled to observed loss
across the calibration set of storms \(s\):

\[
J(\theta) = \frac{\sum_s w_s \,\big[\log_{10} L_s(\theta) - \log_{10} O_s\big]^2}{\sum_s w_s}
\]

where \(L_s(\theta)\) is the modelled ground-up portfolio loss for storm \(s\) under parameters
\(\theta\), \(O_s\) is the (GDP-normalised, by default) observed loss, and \(w_s\) is the storm's
`weight` (default 1 for every storm; set via the observed-loss table's `weight` column). A floor of
$1 keeps \(\log_{10}\) finite for a parameter set that produces zero loss for some storm.

Log ratios rather than absolute or relative errors, for two reasons:

- **Symmetry.** A factor-of-two overestimate and a factor-of-two underestimate contribute the same
  penalty; a plain squared or relative error penalises overestimation and underestimation
  asymmetrically once losses span orders of magnitude.
- **Scale-fairness.** Observed losses in the bundled table range from about $1 B (Hanna, 2020) to
  $26.5 B (Andrew, 1992). A squared-USD objective would be dominated entirely by the handful of
  largest storms; the log-ratio objective keeps a $25 B storm and a $1 B storm on equal footing, so
  the fit is not just a fit to Andrew and Michael.

`CalibrationResult.rmse_log10` is \(\sqrt{J(\theta)}\), and `10 ** rmse_log10` is reported as a
"typical factor error" &#8212; the multiplicative miss a storm at the RMS residual would show. The
[wind-radii fit](wind-field.md#objective) uses the same objective on radii instead of losses.

## Optimiser

`Calibrator.fit(method="global")` (the default) runs `scipy.optimize.differential_evolution`
&#8212; a population-based global optimiser that does not require a gradient or a good starting
point &#8212; over the model's `bounds`, followed by a bounded Nelder-Mead local polish from the
global optimum (`polish=True`). Differential evolution was chosen when the fit had five correlated
parameters and \(J(\theta)\) was not convex in them. With a single parameter the objective is
effectively unimodal and `method="local"` converges to the same answer in a fraction of the time;
the global search is kept as the default because it costs little and because `Calibrator` fits any
model, not only this one. In both cases, `fit` never returns parameters with a worse objective than
the starting model; if the optimiser fails to improve, it keeps the starting values and logs a
warning.

## Observed-loss data

The bundled table (`natcat/calibration/data/nhc_us_landfall_losses.csv`) lists US tropical cyclone
landfalls with the **total damage estimate from the NHC Tropical Cyclone Report (TCR)** of each
storm, in nominal USD of the loss year &#8212; the NHC's own post-storm damage assessment, not an
insurance industry loss estimate. `normalise_losses(method="gdp")` (the default) scales these
nominal figures to the exposure's reference year (2018 for the bundled LitPop default) by the ratio
of US nominal GDP between the loss year and the reference year: nominal GDP grows with prices,
population and real income per head, which makes it a compact stand-in for the price &times; wealth
&times; population normalisation of Pielke et al. (2008) &#8212; the standard approach in the
hurricane-normalisation literature for comparing storms from different decades on a like-for-like
exposure basis. `method="cpi"` is still available and scales by US CPI-U alone (prices only, no
exposure-growth correction); `method="none"` applies no scaling.

Every row carries a `damage_driver` (`wind`, `mixed`, `surge`, `flood`) and an `include` flag.
Storms whose TCR narrative attributes most of the damage to storm surge or rainfall/inland flooding
&#8212; Katrina and Rita (2005, surge), Ike (2008, surge), Irene (2011, inland flooding), Sandy
(2012, surge, and extratropical at landfall), Matthew (2016, flooding), Harvey (2017, rainfall
flooding), Florence (2018, rainfall flooding), and Dorian (2019, Outer Banks surge) &#8212; are
excluded by default (`include=False`), because NatCat is a wind-only model. That leaves 19 storms
between 1989 and 2020, flagged `wind` or `mixed`.

### Only the wind-driven storms are fitted

Since 0.2 the fit goes one step further and uses only the **seven storms whose TCR damage is
wind-driven** (`damage_driver == "wind"`): Andrew (1992), Charley (2004), Jeanne (2004), Wilma
(2005), Michael (2018), Isaias (2020), Zeta (2020). The 12 `mixed` storms are still evaluated and
reported, but they do not enter the objective.

The reason is the same one that excludes Katrina: the TCR figure is *total* damage, and asking a
wind-only model to reproduce a storm whose damage was half flood pushes the wind parameters up to
absorb a peril the model does not represent. `mixed` is a weaker version of the same problem, not a
different one. Fitting on all 19 gives a materially lower \(v_{\text{half}}\) &#8212; see
[the sensitivities](#sensitivities-what-was-not-shipped).

## Calibration result

`scripts/calibrate.py`, on the shipped wind field (fitted to radii, not losses), full untruncated
tracks, LitPop exposure and GDP normalisation to 2018:

| | Value |
|---|---|
| Fitted parameter | `v_half_kt` only |
| Starting value | 145.2 kt (Emanuel 2011, USA) |
| **Fitted value** | **162.8 kt** (shipped rounded to 163) |
| Typical factor error, 7 fitted storms, literature curve | 2.70x |
| Typical factor error, 7 fitted storms, after the fit | **2.43x** |
| Leave-one-out factor error | 2.83x |
| Jackknife range of \(v_{\text{half}}\) | 157&#8211;174 kt |
| Bootstrap 90 % interval | 139&#8211;188 kt |

`EmanuelVulnerability.calibrated()` returns this model; `EMANUEL_CALIBRATED_PARAMS` holds the
numbers, and `docs/assets/data/calibration_result.json` the full per-storm output.

### The fit lands in the published range

Nothing forced it to. \(v_{\text{half}}\) was free between 100 and 250 kt, and the fit came back at
163 kt, between the two published calibrations for the USA:

| Source | \(v_{\text{half}}\) |
|---|---|
| Emanuel (2011), USA | 74.7 m/s = **145.2 kt** |
| Eberenz, Luthi & Bresch (2021), region NA2 (USA/Canada), RMSF-optimised | 86.0 m/s = **167.2 kt** |
| Eberenz, Luthi & Bresch (2021), region NA2, total-damage-ratio-optimised | 89.2 m/s = **173.4 kt** |
| **NatCat 0.2** | **163 kt** |

The Eberenz values are for LitPop exposure with CLIMADA's parametric winds, which is the closest
published setup to NatCat's, and both were verified against CLIMADA's shipped calibration CSVs. The
published range 145&#8211;173 kt sits comfortably inside the bootstrap interval 139&#8211;188 kt.
An independent fit landing on the literature is the strongest evidence available here that the
two-step calibration is measuring something real.

![Calibrated damage function against the published range](../assets/figures/calibration_curves.png){ width="100%" }
*Figure: the calibrated Emanuel curve, the band spanned by the published USA values, the fitted
uncertainty interval, and the legacy natcat 0.1 logistic (dashed).*

### Per storm

Modelled/observed ratio after the fit. Storms in the fit are in the upper block:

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

![Modelled vs observed storm loss, before and after calibration](../assets/figures/calibration_scatter.png){ width="100%" }
*Figure: modelled against observed loss per storm on a log-log scale. Filled markers are the seven
wind-driven storms the curve was fitted on; hollow markers are the `mixed` storms, scored but not
fitted.*

The `mixed` storms have a **median ratio of 0.47**: the wind model explains about half of the
reported total of a storm whose damage was part surge and part flood. That is the right direction
and roughly the right size &#8212; the remainder is exactly the surge, inland flooding and indirect
cost the model does not represent. It is a check, not a fit; none of those storms moved a parameter.

**Michael is the conspicuous miss** at 0.26 ($6.5 B modelled against $25 B reported), and the
reason is exposure rather than hazard or vulnerability. Much of Michael's reported damage is not in
LitPop at all: Tyndall Air Force Base alone was about $5 B, and timber and agricultural losses ran
to several billion more. What remains is rural Florida Panhandle, where LitPop assigns little
value. Isaias (0.24) is a milder version of the same thing, spread over the Northeast.

## Sensitivities: what was not shipped

`scripts/calibrate.py` reports these and ships none of them.

| Variant | Result | In-sample | Leave-one-out |
|---|---|---|---|
| **Shipped**: `v_half` on 7 wind storms | 162.8 kt | 2.43x | 2.83x |
| `v_half` on all 19 storms | 138.7 kt | 2.46x | 2.60x |
| `v_half` + `v_thresh` on 7 storms | 40.6 kt / 194 kt | 2.01x | 2.41x |
| `v_half` + value slope on 7 storms | 100 kt (on its bound) + 27 kt/decade | 2.08x | 2.31x |
| natcat 0.1 logistic, not refitted, on the new wind field | &#8212; | 1.90x | &#8212; |

Reading them:

- Fitting on all 19 storms drags \(v_{\text{half}}\) down by 24 kt, because the wind model is being
  asked to absorb surge and flood. This is the bias that motivates restricting the fit to
  wind-driven storms, and its size (a 15 % shift in the half-damage wind speed) shows the effect is
  not academic.
- Freeing \(v_{\text{thresh}}\) improves the fit, and it does so by moving the threshold down to
  40.6 kt and the half-damage speed up to 194 kt &#8212; a flatter curve reaching further out, the
  same trade natcat 0.1 made. The threshold is a literature constant here precisely so the fit
  cannot make it.
- The value slope lands with \(v_{\text{half}}\) **on its lower bound**. A parameter on its bound
  with seven storms is the overtuning symptom the whole recalibration set out to remove, so the
  slope stays at zero.

### The trade-off, stated plainly

The last row deserves its own sentence. **The old five-parameter logistic, not even refitted, still
fits storm totals better than the new curve** &#8212; 1.90x against 2.43x on the same seven storms
with the same new wind field. The recalibration knowingly accepts a worse fit to storm totals in
exchange for:

- a wind field that matches observed wind radii instead of one tuned to make losses come out right;
- a damage function of a published functional form, whose fitted parameter lands in the published
  range;
- **one** fitted parameter instead of seven (five curve parameters plus two hazard parameters);
- out-of-sample validation (leave-one-out, bootstrap, and 4-fold cross-validation on the wind side)
  rather than in-sample fit alone;
- a spatial damage pattern that is defensible: nothing below 50 kt, and no artificial ceiling on
  what a direct hit can destroy.

Why do totals still prefer a flatter relation? Three likely reasons, none of them an argument for
going back:

- **No land-roughness reduction** (see [Wind field](wind-field.md#what-is-not-modelled)). Winds over
  land are 15&#8211;20 % lower than the over-water best-track value, so intense landfalls are
  over-modelled, and a flatter curve hides that.
- **Real low-wind damage exists**: downed trees and power lines, minor envelope damage, cleanup
  costs. A hard 50 kt threshold on the mean damage ratio understates it.
- **Exposure mismatch**: LitPop does not carry the assets several of these storms actually
  destroyed, and the resulting shortfall is easier for a broad, flat curve to make up.

## Validation

`natcat.calibration.validation` provides the two helpers used above:

- `leave_one_out(cases, model, *, param_names=None, bounds=None, method="global", maxiter=100, seed=0)`
  refits the model with each storm held out in turn and scores the held-out storm, giving an honest
  out-of-sample factor error in `table.attrs["factor_error"]`. 2.83x against 2.43x in sample, on
  seven storms, is a modest and expected gap.
- `bootstrap_params(cases, model, *, n_resamples=200, param_names=None, bounds=None, method="global", maxiter=60, seed=0)`
  resamples the storms with replacement and refits, one row per resample; `table.quantile([0.05, 0.95])`
  gives the interval quoted above.

On the wind side, `fit_wind_field(radii, folds=4)` performs the same job with 4-fold
cross-validation over whole storms.

## Legacy: the value-dependent logistic

`ValueDependentVulnerability` and `CALIBRATED_PARAMS` still exist, and still work. The model is a
logistic damage curve whose half-damage wind speed varies with the decadic logarithm of tile value:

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

`CALIBRATED_PARAMS` are the natcat 0.1 values, **fitted against the natcat 0.1 wind field**, and
are therefore inconsistent with the current default hazard: the curve was shaped to compensate for
a wind field that no longer exists. `ValueDependentVulnerability.calibrated()` emits a
`DeprecationWarning`; use `ValueDependentVulnerability(**CALIBRATED_PARAMS)` if you want the old
curve deliberately, for instance to reproduce a natcat 0.1 result.

One claim in the 0.1 documentation should also be retired: `scale = 0.53` was described as the
share of a tile's value that is not land. LitPop distributes **produced capital**, which excludes
land, so that reading does not hold. `scale` was an unconstrained absorber for the over-wide wind
field, nothing more.

The class remains useful as a *fittable* model &#8212; `Calibrator` optimises any
`VulnerabilityModel` that exposes `params`/`with_params` &#8212; if you have loss data with spatial
resolution that can identify five parameters.

## Caveats

Read this before using a calibrated model for anything beyond exploring how the pipeline responds
to a different vulnerability curve.

- **Total economic damage, not wind-only ground-up loss.** The NHC TCR figure is total estimated
  damage &#8212; wind, surge, inland flooding, and often indirect costs &#8212; not an insured,
  wind-only, ground-up loss. Restricting the fit to `wind`-flagged storms reduces this bias but
  does not remove it: even a wind-driven storm's TCR total carries some non-wind damage, and the
  fit still asks the model to absorb it.
- **Seven storms.** One parameter against seven storms is a far better ratio than five against 19,
  but seven is still a small sample, and the bootstrap interval (139&#8211;188 kt) is honest about
  it. A single storm with an unusual damage narrative moves the estimate by several knots; the
  jackknife range 157&#8211;174 kt shows exactly how much.
- **The wind and the vulnerability are fitted on different data, but the same basin.** Both steps
  use the Atlantic and the continental US. Nothing here establishes that either transfers to
  another basin or another exposure basis.
- **GDP normalisation is a national, not a coastal, proxy.** `normalise_losses(method="gdp")`
  captures national growth in prices, wealth and population, but coastal counties have grown faster
  than the nation as a whole; a storm from 1989 or 1992 is likely still under-normalised relative to
  today's coastal building stock. `method="cpi"` is available for a prices-only comparison but
  ignores exposure growth entirely, which is worse on this dimension.
- **LitPop value is not insured value.** LitPop disaggregates a proxy for asset value from
  nightlight intensity and population; it is not an actual insured-value or replacement-cost
  dataset. The calibration is fitting a wind-speed-vs-loss relationship against *this* value
  surface, so a curve calibrated here does not transfer cleanly to a portfolio valued on a different
  basis (e.g. actual insured TIV). Michael's 0.26 ratio is what that looks like when it bites.
- **No land-roughness correction is modelled, so \(v_{\text{half}}\) absorbs it.** The fitted value
  is conditional on NatCat's unadjusted over-water winds. Introduce a roughness reduction and
  \(v_{\text{half}}\) must be refitted; the two are not independently interpretable.
- **The bundled numbers are a curated starting point, not an authoritative loss database.** They
  were transcribed from NHC TCR summaries for this project and have not been independently audited;
  check them against the cited reports, and prefer your own (e.g. insured) losses via
  `load_observed_losses(path=...)`, before using a calibration built on them for anything beyond
  exploration.

## References

- National Hurricane Center. *Tropical Cyclone Reports.* <https://www.nhc.noaa.gov/data/tcr/>
- Emanuel, K. (2011). Global Warming Effects on U.S. Hurricane Damage. *Weather, Climate, and
  Society*, 3(4), 261&#8211;268.
- Eberenz, S., L&uuml;thi, S., & Bresch, D. N. (2021). Regional tropical cyclone impact functions
  for globally consistent risk assessments. *Natural Hazards and Earth System Sciences*, 21,
  393&#8211;415.
- Pielke, R. A., Gratz, J., Landsea, C. W., Collins, D., Saunders, M. A., & Musulin, R. (2008).
  Normalized Hurricane Damage in the United States: 1900&#8211;2005. *Natural Hazards Review*, 9(1),
  29&#8211;42.
- Weinkle, J., Landsea, C., Collins, D., Musulin, R., Crompton, R. P., Klotzbach, P. J., & Pielke,
  R. (2018). Normalized hurricane damage in the continental United States 1900&#8211;2017.
  *Nature Sustainability*, 1, 808&#8211;813.
- Storn, R., & Price, K. (1997). Differential Evolution &#8211; A Simple and Efficient Heuristic for
  Global Optimization over Continuous Spaces. *Journal of Global Optimization*, 11(4), 341&#8211;359.
- Eberenz, S., Stocker, D., R&ouml;&ouml;sli, T., & Bresch, D. N. (2020). Asset exposure data for
  global physical risk assessment. *Earth System Science Data*, 12(2), 817&#8211;833 (LitPop).
