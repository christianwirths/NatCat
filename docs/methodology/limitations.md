# Limitations & validation

What NatCat does not model, by component, and what each gap does to results. NatCat is an
educational framework, not a vendor or regulatory model, and it has not been calibrated or
validated against insured claims.

!!! warning "Scope"
    NatCat shows the structure of a catastrophe model and lets you experiment with each component.
    It is not suitable for production pricing, regulatory capital or risk-transfer decisions.

## Hazard

- **Wind only.** Storm surge, rainfall flooding and tornadoes are not modelled; any peril other than
  `WTC` raises `NotImplementedError`. Coastal losses are understated, and for data centres the
  flood- and access-driven outages seen after Sandy and Harvey are missed.
- **First-order asymmetry.** The [wind field](wind-field.md) is an axisymmetric profile plus a
  sinusoidal motion term, with no boundary-layer model. Structure such as eyewall replacement,
  convective bursts and shear-induced tilt is absent.
- **No terrain, roughness or gust conversion.** Winds are 1-minute sustained over an effectively
  marine exposure. Curves defined on 3-second gusts over land see a wind that is too high (see
  [Vulnerability](#vulnerability)).
- **Hazard defaults rest on 19 storms.** `DEFAULT_DECAY_EXPONENT = 0.5` and
  `DEFAULT_ASYMMETRY_FACTOR = 0.3` come from a grid search against NHC economic losses for 19 US
  landfalls ([Calibration](calibration.md)). The grid is flat (1.77×–2.08× typical factor error), so
  the optimum is weakly identified and may not transfer to other basins.
- **Climatological RMW.** `willoughby_rmw` gives every storm of a given intensity and latitude the
  same radius. Unusually compact or broad storms are misrepresented.
- **Footprints are sampled in time.** Peak wind is the maximum over discrete track positions. The
  default 5-minute step is accurate; a 1-hour `freq` under-samples compact, fast storms and lowers
  AAL by about a quarter ([Temporal sampling](wind-field.md#temporal-sampling)).
- **Tracks stop at the last hurricane-strength fix** (`truncate_after_hurricane`). Inland
  tropical-storm-force damage after the downgrade is lost; storms that never reach hurricane
  strength are modelled in full.

## Vulnerability

- **Curves are transferred, not calibrated.** The [curve library](curve-library.md) uses FEMA
  Hazus functions for analogue archetypes. Only the `UNK` fallback is calibrated, on aggregate
  LitPop losses for 19 landfalls; no OED portfolio has been validated.
- **Terrain-exposure convention is unresolved.** Hazus curves assume open-terrain winds; NatCat's
  hazard is effectively marine, about 10–14 % higher. No adjustment is made, so library losses are
  likely biased high. This is the largest open question in the vulnerability module.
- **Coverage 2 uses the building curve.** Fences, yards and canopies are assumed as fragile as the
  building, which they are not.
- **No BI outside data centres.** Coverage 4 is zero for `RES`, `COM`, `IND` and `UNK`, so any
  portfolio BI figure is a lower bound.
- **Code era is one damped factor per class.** Height, roof shape, opening protection, deck quality
  and jurisdiction (Miami-Dade NOA, Florida HVHZ) have no exposure field. The `IND` year-built
  modifier has no year-built signal behind it.
- **No demand surge or impeding delays.** Damage ratios ignore post-event repair-cost inflation, and
  restoration curves ignore permitting and contractor delays, which govern restoration above
  30–70 % damage.
- **Secondary uncertainty is simple and off by default.** One cv per curve, independent of
  intensity (the Hazus spread for RES runs from 1.04 at 80 kt to 0.12 at 140 kt). Coverages within a
  site are perfectly rank-correlated and sites are independent; neither is realistic. Without an
  `UncertaintyConfig` a run says nothing about loss variance
  ([details](curve-library.md#secondary-uncertainty)).
- **The legacy `WindVulnerability` curve is uncalibrated** ([Vulnerability](vulnerability.md)).

## Data centres

Parameter-level confidence is on the [assumptions page](data-centre-assumptions.md). Structural
gaps in the [data-centre model](data-centre.md):

- **Value split is a placeholder.** `value_split` envelope/M&E (0.55 / 0.45) is unsourced and moves
  loss directly between coverage 1 and the M&E curve.
- **Tier modifier is a placeholder.** `wtc.mod.dc.tier` has no evidence behind it; Uptime tier says
  nothing about wind.
- **M&E yard and IT curves are low confidence.** The yard curve rests on six rooftop-HVAC
  observations at hospitals and EOCs and probably over-states damage; the IT relation is judgement.
- **Grid outage is read at the site coordinate.** Residual scatter is about a factor of two; the
  slope \(k\) rests on two anchors; regional utility multipliers have no exposure field; island
  grids are a different regime.
- **No cooling, water, generator-reliability or transfer-switch failure.** Undamaged on-site plant
  is assumed to run, although surveys attribute 27–28 % of power-related outages to generators and
  34–36 % to transfer switches. Tier I/II generator running-hour limits are recorded but not
  modelled.
- **Fuel resupply is a threshold rule**, not a logistics model.

## Stochastic event set

- **Atlantic only**, trained on ATCF best tracks 1900–2020. No basin transfer or climate
  adjustment.
- **Stationary.** No seasonality, ENSO or other climate conditioning, and no trend in frequency or
  intensity; the Poisson rate is the historical mean.
- **Markov tracks.** Propagation depends only on the current grid cell, not on history or
  environment (SST, shear, steering flow), unlike statistical-deterministic approaches (Emanuel et
  al. 2006). See [Stochastic track generator](stochastic-track-generator.md).
- **One inland decay curve.** `LandDecayModel` (rate 0.069/h, background 25.3 kt, RMSE 8.7 kt) has
  no dependence on terrain, size, speed or landfall angle.
- **RMW is an unconstrained random walk.** Synthetic storms drift to large radii (catalog median
  about 60 nm against 15–40 nm observed) and pair them with high intensity. The `max_wind_kt` and
  `max_rmw_nm` caps limit the worst cases, but the loss tail is too heavy.

## Exposure

- **LitPop is a proxy.** Values come from nightlights and population, not insured values, occupancy
  or policy terms.
- **Synthetic portfolios are illustrative.** `synthetic_portfolio` scatters uniform-random TIV in a
  box.
- **Synthetic data-centre values are order-of-magnitude.** `synthetic_datacentre_portfolio` derives
  TIV from IT capacity at 4.0 / 6.0 / 1.5 M USD per MW (building, contents, annual BI). The OSM
  loader adds real geometry but the same synthetic values.
- **Five model classes.** Every OED occupancy pools into `RES`, `COM`, `IND`, `DC` or `UNK`, so a
  school, hospital and shopping centre share one curve. No shipped curve is construction-specific,
  so `ConstructionCode` has no effect.
- **Location-level OED only.** Account and policy files are stored but not applied; `AccDed*`,
  `PolDed*`, layers and shares are ignored.

## Financial metrics

- **Location terms only.** Deductibles and limits apply per coverage and per site (flat and
  percent-of-TIV; percent-of-loss raises). No policy layer or reinsurance; "gross" means gross of
  reinsurance, net of location terms.
- **Site terms are pro-rated to coverages** by share of post-coverage-terms net loss. This keeps
  columns additive but is a reporting convention, not an adjusting rule.
- **No cross-peril or cross-line correlation.** Tropical cyclone is modelled in isolation.
- **Tail extrapolation depends on the GPD fit.** The fit above the 95th percentile is sensitive to
  the number of years and the threshold; very long return periods (1-in-10,000) are indicative
  ([Exceedance probability](exceedance-probability.md)).
- **No parameter uncertainty.** GPD parameters, Poisson \(\lambda\) and KDE bandwidth are point
  estimates.

## References

- Coles, S. (2001). *An Introduction to Statistical Modeling of Extreme Values.* Springer.
- Eberenz, S., Stocker, D., Röösli, T., & Bresch, D. N. (2020). *Asset exposure data for global
  physical risk assessment.* Earth System Science Data, 12(2), 817–833.
- Emanuel, K., Ravela, S., Vivant, E., & Risi, C. (2006). *A Statistical Deterministic Approach to
  Hurricane Risk Assessment.* Bulletin of the American Meteorological Society, 87(3), 299–314.
- Grossi, P., & Kunreuther, H. (Eds.). (2005). *Catastrophe Modeling: A New Approach to Managing
  Risk.* Springer.
- Holland, G. J. (1980). *An Analytic Model of the Wind and Pressure Profiles in Hurricanes.*
  Monthly Weather Review, 108(8), 1212–1218.
- National Hurricane Center. *Automated Tropical Cyclone Forecasting (ATCF) System Documentation.*
  <https://www.nrlmry.navy.mil/atcf_web/docs/database/new/abdeck.txt>
- Vickery, P. J., Skerlj, P. F., & Twisdale, L. A. (2000). *Simulation of Hurricane Risk in the
  U.S. Using Empirical Track Model.* Journal of Structural Engineering, 126(10), 1222–1237.
