# Limitations & validation

What NatCat does not model, by component, and what each gap does to results. NatCat is an
educational framework, not a vendor or regulatory model. Its wind field is fitted to observed wind
radii and its aggregate damage curve to seven US landfall loss totals; neither has been validated
against insured claims.

!!! warning "Scope"
    NatCat shows the structure of a catastrophe model and lets you experiment with each component.
    It is not suitable for production pricing, regulatory capital or risk-transfer decisions.

## Hazard

- **Wind only.** Storm surge, rainfall flooding and tornadoes are not modelled; any peril other than
  `WTC` raises `NotImplementedError`. Coastal losses are understated, and for data centres the
  flood- and access-driven outages seen after Sandy and Harvey are missed.
- **First-order asymmetry.** The [wind field](wind-field.md) is an axisymmetric profile plus a
  constant-factor sinusoidal motion term, with no boundary-layer model. Eyewall replacement,
  convective bursts and shear-induced tilt are absent.
- **Fitted to Atlantic hurricane radii only.** The decay-exponent relation and asymmetry factor come
  from 5,254 NHC quadrant wind radii of 131 Atlantic storms (2004–2020), hurricane-strength fixes
  only. Tropical-storm fixes and other basins are extrapolations.
- **No storm-size predictor.** Intensity and RMW alone leave a typical factor error of 1.54x on the
  quadrant radii. Compact storms stay too wide: Michael's landfall 34 kt radii are about 1.33x the
  observed.
- **Climatological RMW.** `willoughby_rmw` gives every storm of a given intensity and latitude the
  same radius, so unusually compact or broad storms are misrepresented.
- **No duration term.** A footprint keeps only the peak wind at each site, not how long it lasted.
- **Marine wind by default.** Without a [land surface](land-surface.md), every wind is an over-water
  1-minute sustained wind at 10 m: 1/0.839 = 1.19 times the land-surface chain's open-terrain
  wind, and 1/0.71 = 1.4 times the average realised at the validation airports. The calibrated
  \(v_{\text{half}}\) absorbs that reduction implicitly, which holds only for terrain like the US
  coastal average.
- **Footprints are sampled in time.** The default 5-minute step is accurate; a 1-hour `freq`
  under-samples compact, fast storms and lowers AAL by about a quarter
  ([Temporal sampling](wind-field.md#temporal-sampling)).
- **Decaying storms fit the profile poorly.** Tracks run in full by default, but a post-hurricane
  storm with an RMW of 100 nm or more and a flat circulation is poorly represented by a Rankine
  profile. The 50 kt damage threshold keeps most of that error out of the loss.

## Land surface

The [land surface](land-surface.md) is opt-in. Its gaps:

- **The level is validated, the pattern is not.** Against 3,570 station-storm pairs the over-land
  reduction has the right magnitude with no fitted parameter, but airport stations sample a narrow
  band of roughness. A single uniform \(z_0\) of 0.3 m fits them better than the land-cover map
  does (RMSE 3.72 against 4.07 m/s), so the spatial and directional pattern rests on published
  physics alone.
- **The gust chain is weaker than the sustained chain.** Over-land sustained wind improves all 24
  validation storms; the 3-second gust is worse than the marine baseline for 8 of them and
  under-predicts by 2.25 m/s at stations that saw 30 kt or more. The sustained wind is the primary
  land basis.
- **Inflow angle about 13° too small over land.** The modelled wind direction at peak is a median
  13° clockwise of the observed one. This moves the upwind sector, not the wind speed; storm motion
  is also left out of the direction.
- **Land cover postdates the storms.** ESA WorldCover is the 2021 map. Michael flattened about
  1.13 million ha of timber, so inside its swath the map overstates the roughness the storm met.
- **Built-up roughness probably too high for US suburbia.** WorldCover class 50 maps to the NLCD
  developed-intensity classes (\(z_0\) 0.394 m) and ignores developed open space, so winds are
  likely too low exactly where exposure sits.
- **Gust factors assume an hourly reference period.** Reading the best-track wind as the strongest
  minute of ten minutes instead would lower every coefficient by 2–8 %.
- **Roughness only.** No topographic speed-up, valley channelling or non-neutral stability.
- **Validation data are biased low at the top.** 21 % of station-storm rows, mostly inside the
  damage swath, are excluded as suspected outages.
- **Cost.** Run time ×1.17 for a footprint and ×1.9 for a history against the marine run, and the coefficient grid needs about
  500 MB of downloads to build once.

## Vulnerability

- **Library curves are transferred, not calibrated.** The [curve library](curve-library.md) uses
  FEMA Hazus functions for analogue archetypes. Only the `UNK` fallback is calibrated; no OED
  portfolio has been validated.
- **One parameter, seven storms.** The [aggregate curve](vulnerability.md#the-emanuel-damage-function)
  fits only \(v_{\text{half}}\), on seven wind-driven landfalls (bootstrap 90 % interval
  139–188 kt). It scores 2.43x, worse than the 1.90x of the overtuned natcat 0.1 logistic
  ([Calibration](calibration.md)).
- **No damage below the threshold.** MDR is exactly zero below 50 kt, although tropical-storm-force
  wind fells trees and power lines. The 50 kt itself is asserted by Emanuel (2011), not derived; a
  40 kt threshold fits the seven storms better (2.01x).
- **Far below Hazus at high wind.** On the gust basis the curve matches the Hazus wood-frame
  residential building loss ratio between 70 and 90 mph, then falls a factor of 2.5–3 below it at
  120–150 mph. Michael is modelled at about 6.5 B USD (marine) or 5.3 B USD (land) against 25 B
  reported. A one-parameter cubic sigmoid is the likely cause.
- **Land-basis curves are not measurably better.** `land_sustained_1min` and `land_gust_3s` score
  2.22x and 2.18x against 2.43x, but the paired sign test gives p = 0.23 and Isaias alone carries
  the gain. The marine set stays the default ([Land surface](land-surface.md)).
- **Basis mismatch is silent in the library.** `EmanuelVulnerability` warns when fed another wind
  basis; `LibraryVulnerability` has no basis and does not.
- **No value dependence.** `v_half_slope` is zero, so a 100 k USD rural tile and a 1 bn USD urban
  tile share one curve.
- **Terrain-exposure convention unresolved.** Hazus curves assume open-terrain winds; NatCat's
  default hazard is effectively marine, so on it the library \(v_{50}\) values are about 15 % too
  low ([curve library](curve-library.md#shipped-modifiers)). Library losses are likely biased high,
  and the library has not been re-expressed on the land-surface gust.
- **Coverage 2 uses the building curve.** Fences, yards and canopies are assumed as fragile as the
  building.
- **No BI outside data centres.** Coverage 4 is zero for `RES`, `COM`, `IND` and `UNK`, so a
  portfolio BI figure is a lower bound.
- **Code era is one damped factor per class.** Height, roof shape, opening protection, deck quality
  and jurisdiction have no exposure field; the `IND` year-built modifier has no year-built signal
  behind it.
- **No demand surge or impeding delays.** Damage ratios ignore post-event cost inflation;
  restoration curves ignore permitting and contractor delays, which govern above 30–70 % damage.
- **Secondary uncertainty is simple and off by default.** One cv per curve, independent of
  intensity; coverages within a site are perfectly rank-correlated and sites independent. Without
  an `UncertaintyConfig` a run says nothing about loss variance
  ([details](curve-library.md#secondary-uncertainty)).
- **`WindVulnerability` is uncalibrated** ([Vulnerability](vulnerability.md)).

## Data centres

Parameter-level confidence is on the
[vulnerability parameter research](data-centre-assumptions.md) page. Structural
gaps in the [data-centre model](data-centre.md):

- **Value split is a placeholder.** `value_split` envelope/M&E (0.55 / 0.45) is unsourced and moves
  loss directly between coverage 1 and the M&E curve.
- **Tier modifier is a placeholder.** `wtc.mod.dc.tier` has no evidence behind it; Uptime tier says
  nothing about wind.
- **M&E yard and IT curves are low confidence.** The yard curve rests on six rooftop-HVAC
  observations and probably overstates damage; the IT relation is judgement.
- **Grid outage is read at the site coordinate.** Residual scatter is about a factor of two, the
  slope \(k\) rests on two anchors, regional utility multipliers have no exposure field, and island
  grids are a different regime.
- **No cooling, water, generator-reliability or transfer-switch failure.** Undamaged plant is
  assumed to run, although surveys attribute 27–28 % of power-related outages to generators and
  34–36 % to transfer switches.
- **Fuel resupply is a threshold rule**, not a logistics model.

## Stochastic event set

- **Atlantic only**, trained on ATCF best tracks 1900–2020 (\(\lambda\) = 12.36 storms/yr),
  with no basin transfer or climate adjustment.
- **Stationary.** No seasonality, ENSO conditioning or trend; the Poisson rate is the historical
  mean.
- **Markov tracks.** Propagation depends only on the current grid cell, not on history or
  environment (Emanuel et al. 2006 for the alternative). See
  [Stochastic track generator](stochastic-track-generator.md).
- **One inland decay curve.** `LandDecayModel` (rate 0.069/h, background 25.3 kt, RMSE 8.7 kt) has
  no dependence on terrain, size, speed or landfall angle.
- **RMW is an unconstrained random walk.** At major-hurricane intensity the synthetic 90th-percentile
  RMW is 75 nm against 20 nm historical, and 8.5 % of synthetic fixes exceed 100 nm (1.7 %
  historical). The `max_wind_kt` and `max_rmw_nm` caps limit the worst cases, but the loss tail is
  likely too heavy.
- **Too few hurricanes, too far north.** A quarter fewer synthetic storms reach hurricane strength,
  and 15 % of major-hurricane fixes lie at or north of 40°N (0.6 % historical). See
  [Validation and known biases](stochastic-track-generator.md#validation-and-known-biases).

## Exposure

- **LitPop is a proxy.** Values come from nightlights and population, not insured values, occupancy
  or policy terms.
- **Synthetic portfolios are illustrative.** `synthetic_portfolio` scatters uniform-random TIV in a
  box.
- **Synthetic data-centre values are order-of-magnitude.** `synthetic_datacentre_portfolio` derives
  TIV from IT capacity at 4.0 / 6.0 / 1.5 M USD per MW (building, contents, annual BI).
- **Five model classes.** Every OED occupancy pools into `RES`, `COM`, `IND`, `DC` or `UNK`. No
  shipped curve is construction-specific, so `ConstructionCode` has no effect.
- **Location-level OED only.** Account and policy terms (`AccDed*`, `PolDed*`, layers, shares) are
  ignored.

## Financial metrics

- **Location terms only.** No policy layer or reinsurance; "gross" means gross of reinsurance, net
  of location terms ([Policy terms](../user-guide/financial-terms.md)).
- **Site terms are pro-rated to coverages** by share of net loss, a reporting convention rather
  than an adjusting rule.
- **No cross-peril or cross-line correlation.**
- **Tail extrapolation depends on the GPD fit.** Very long return periods (1-in-10,000) are
  indicative ([Exceedance probability](exceedance-probability.md)).
- **No parameter uncertainty.** GPD parameters, Poisson \(\lambda\) and KDE bandwidth are point
  estimates.

## References

- Emanuel, K. (2011). Global warming effects on U.S. hurricane damage. *Weather, Climate, and
  Society*, 3(4), 261–268.
- Emanuel, K., Ravela, S., Vivant, E., & Risi, C. (2006). A statistical deterministic approach to
  hurricane risk assessment. *Bulletin of the American Meteorological Society*, 87(3), 299–314.

Other references are on the methodology page of each component.
