# Limitations & validation

A candid list of what NatCat does not model, so results are interpreted with the right caveats.
This is a personal/educational cat-modelling framework, not a vendor or regulatory model. Its wind
field is fitted to observed wind radii and its aggregate damage curve to seven US landfall loss
totals; neither has been validated against observed claims data.

## Hazard

- **Wind only.** No storm surge, no rainfall/inland flooding, no tornado spawning &#8212; all of
  which are major contributors to total tropical cyclone loss (surge in particular, for coastal
  exposure). The schema and the loss engine are peril-keyed with OED codes so that `WSS` (surge)
  and `ORF` (flood) can slot in, and `LocPerilsCovered` is read and honoured, but any peril other
  than `WTC` raises `NotImplementedError` before a number is computed. For a data centre this is a
  material gap in both directions: basement switchgear, fuel pumps and bulk tanks are a flood
  exposure, and the outages that followed Sandy and Harvey were flood- and access-driven, not
  wind-driven.
- **Simplistic asymmetry, not a full boundary-layer model.** The motion-asymmetry correction is a
  first-order sinusoidal term with a constant factor, not a physically resolved boundary-layer or
  friction model; the wind field is close to axisymmetric plus a single correction rather than the
  more complex, often asymmetric structure of real storms (eyewall replacement cycles, convective
  bursts, wind shear-induced tilt). A radius-decaying (Phadke-type) asymmetry was tested against the
  observed radii and scored marginally worse, so the constant factor is kept on fit, not on physics.
- **No duration term, and no gust by default.** The footprint carries no information about how long
  a location was exposed &#8212; only the maximum. And by default every wind speed is a 1-minute
  sustained wind at 10 m, which is not the 3-second gust that several vulnerability curves in the
  literature (Hazus among them) expect as their input basis. A gust *is* available since 0.2, but
  only through the opt-in [land surface](land-surface.md)
  (`intensity_measure="gust_3s"`), whose gust chain is the weaker of its two halves; the default
  hazard still has none.
- **The wind field is fitted to Atlantic hurricane radii only.** The decay-exponent relation and
  the asymmetry factor come from 5,254 NHC 34/50/64 kt quadrant wind radii of 131 Atlantic storms,
  2004&#8211;2020, at hurricane-strength fixes equatorward of 45&deg; that report an observed RMW
  (see [Wind field](wind-field.md#fitting-the-wind-field-to-observed-wind-radii)). One basin, one
  agency's analysis convention, and hurricane fixes only: the profile's behaviour for a
  tropical-storm-strength fix is an extrapolation, and nothing establishes that the relation
  transfers to another basin. NHC quadrant radii are also *maximum* extents, so a fit that is
  unbiased against them is, if anything, slightly wide.
- **No storm-size predictor, so the residual scatter is large.** Intensity and RMW alone leave a
  typical factor error of 1.54x on the quadrant radii &#8212; storm-to-storm size variability that
  no best-track field distinguishes. Compact storms stay too wide: Michael at landfall is still
  about 1.4x too wide (modelled NE/SE/SW/NW 34 kt radii of 150/155/130/110 nm against observed
  90/140/100/80 nm).
- **The default wind is still an over-water wind, with no land-roughness reduction.** The
  best-track \(v_{\max}\) is an over-water value; real surface winds over land are roughly
  15&#8211;20 % lower, and with a damage function cubic in the wind excess that matters for intense
  landfalls. A [land surface](land-surface.md) now exists, but it is **opt-in** and off by default,
  so on the default hazard the published damage functions NatCat borrows from still absorb the
  reduction in the fitted \(v_{\text{half}}\) &#8212; consistently, but implicitly. The two are not
  independently interpretable, and a portfolio whose terrain differs from the US coastal average is
  not covered by the compensation.
- **The land surface's *level* is validated; its *pattern* is not.** The 3,570 station-storm
  comparison establishes that the published physics puts the over-land reduction at about the right
  magnitude with no fitted parameter: the realised coefficient averages 0.713, a least-squares flat
  factor on the same observations is 0.596 (RMSE 3.52 m/s against the model's 4.07), and a round,
  unfitted 0.70 gives 4.03. It does **not** establish the spatial or directional pattern, which is
  the only reason to build the layer rather than multiply by a constant. ASOS/AWOS stations all sit
  at airports, i.e. in a narrow band of roughness, so the data set has almost no power to test the
  pattern: removing the direction dependence costs 0.02 m/s of RMSE and removing the site-to-site
  pattern a further 0.06 m/s, and a single uniform roughness of 0.3 m run through the same chain
  fits these stations *better* than the land-cover map does (3.72 m/s). The pattern therefore rests
  on the published physics and is unvalidated. Non-airport mesonets, the WeatherFlow coastal
  hurricane network, FCMP portable towers and post-storm damage footprints are the data that would
  test it; see [Land surface](land-surface.md#what-would-actually-test-the-pattern).
- **The land-surface gust chain is weaker than the sustained chain, and sometimes worse than no
  land model at all.** Against 24 US landfalls, the over-land *sustained* wind improves the RMSE
  for every one of them (8.33 &rarr; 4.07 m/s overall). The over-land *gust* improves the aggregate
  (6.49 &rarr; 4.96 m/s) but is **worse than the marine baseline for 8 of the 24 storms** (Ike,
  Irma, Gustav, Frances, Ivan, Jeanne, Katrina, Rita), and at stations that saw 30 kt or more it
  under-predicts by 2.25 m/s. Those eight are not storms whose marine wind was unbiased &#8212;
  their marine sustained bias runs from +2.0 to +5.5 m/s, like everyone else's. What distinguishes
  them is that the marine over-prediction of the *mean* happened to sit close to the observed
  *gust*, so removing it turns a lucky baseline into a 1.4&#8211;4.0 m/s gust under-prediction. The
  suspected cause of the under-prediction is documented: Harper's tropical-cyclone turbulence
  intensities make the gust factor grow faster with roughness than Hazus's extra-tropical ESDU
  values do, so going from open (0.03 m) to suburban (0.35 m) terrain this model reduces the 3-s
  gust by only 14 % where Hazus reduces it by 18 %. The sustained wind is the primary land basis for
  that reason.
- **The over-land inflow angle is about 13&deg; too small.** The modelled wind direction at the
  time of the observed peak is a median +13&deg; clockwise of the observed one over 3,258 station-storm pairs
  (median absolute error 24&deg;, 77 % within 45&deg;). The 22.6&deg; of Zhang & Uhlhorn (2012) is
  an over-*water* storm mean, and the literature puts the over-land value nearer 35&deg;. It was
  not changed, because changing it would be tuning against the validation set and because it moves
  the sector, not the wind speed. Storm motion is also left out of the wind direction entirely.
- **The land-cover map postdates the storms it is applied to.** ESA WorldCover v200 is the 2021 map
  (v100 is 2020); every historical landfall modelled here happened earlier. Hurricane Michael
  (2018) damaged roughly **1.13 million hectares** (2.8 million acres) of Florida Panhandle timber
  land, so inside his own damage swath the map under-states the roughness he actually met. No
  time-varying land cover is used.
- **The built-up roughness probably over-roughens US suburbia.** WorldCover class 50 covers
  everything from a village to a city centre and is mapped to the logarithmic mean of the three
  NLCD *developed* classes (22 low, 23 medium, 24 high intensity), \(z_0\) = 0.394 m. It leaves
  out NLCD 21, developed open space &#8212; parks, golf courses, large lots, the open fabric of
  American suburbia &#8212; whose Hazus roughness is much lower. The bias is towards too much
  roughness, i.e. too little wind, exactly where the exposure is. The table has not been changed,
  because changing it after seeing the validation would be tuning; the Davenport&#8211;Wieringa
  sensitivity (built-up 0.50 m) brackets it in the other direction.
- **Every gust factor is referred to an hourly observation period.** Harper's Table 1.1 is indexed
  by gust duration *and* by the reference period the gust is a maximum within; the whole chain uses
  the \(T_o\) = 3600 s block, i.e. it reads the best-track 1-minute wind as the strongest minute of
  an hour. Reading it as the strongest minute of ten minutes instead would lower every coefficient
  by 2&#8211;8 % (about 6 % at exposure-typical roughness). The choice is defensible and documented
  but it is a choice, and it is larger than the difference between the two roughness tables.
- **No topography, and no non-neutral stability.** The land-surface model is a roughness model
  only: hills, escarpments, valley channelling and terrain speed-up factors are not represented,
  and the boundary layer is assumed neutral and in equilibrium with the surface within the 3 km
  fetch.
- **The station validation itself is biased low at the top end.** ASOS stations fail in the core of
  major hurricanes &#8212; 21 % of the station-storm rows carry a suspect-outage flag and are
  excluded, almost all of them the small Panhandle and Georgia AWOS inside the damage swath &#8212;
  and a peak read from hourly reports plus specials can miss the true peak. Airport anemometers are
  also not necessarily at 10 m (real masts are 33 ft or 27 ft) and IEM does not publish the height,
  so no height correction is applied. The validation therefore compares against observations that,
  where the wind was strongest, are more likely to be too low than too high.
- **The coefficient-grid halo was wrong in longitude, and the grids were rebuilt.** The pipeline
  grew each 3-degree tile by a halo of the fetch length expressed in degrees, the same number on
  both axes, which is a shorter distance east-west: at 48&deg;N a 3 km fetch saw only 2.0 km of real
  terrain in those directions. Fixed (the halo is now divided by \(\cos\) latitude) and both
  shipped grids rebuilt. On the worst tile in the region it changes 1.0 % of cells by more than
  10⁻⁴, at most 0.067 in the sustained coefficient and at the extreme east-west columns; on the
  Michael region every published aggregate is unchanged to three decimals and his modelled loss
  moves by &#8722;0.0001 %, so the loss calibration was not re-run.
- **A land-surface footprint costs more.** `max_wind_footprint` is about 1.17x and
  `max_wind_history` about 1.9x the marine run time, because the running maximum is taken over the
  product of wind and per-sector coefficient. The coefficient grid itself has to be built once
  (about 500 MB of ESA WorldCover downloads for the US Gulf and East coasts, 8&#8211;12 minutes).
- **RMW relation is a climatological fit, not storm-specific structure.** `willoughby_rmw` gives the
  same radius to every storm of a given intensity and latitude; it carries no information about a
  particular storm's eyewall replacement cycles, environmental shear, or measured RMW trend, and
  systematically misses storms that are unusually compact or broad for their strength.
- **Footprints are sampled in time, not integrated.** The maximum wind at a location is the
  maximum over the discrete, interpolated track positions. The default 5-minute step keeps the
  sampling error small for any realistic storm, but a coarser `freq` (as used for quick runs)
  under-samples compact, fast-moving storms and biases losses low &#8212; by about a quarter of the
  AAL at 1 hour (see [Wind field](wind-field.md#temporal-sampling)).
- **The decaying post-hurricane phase is modelled with a profile that does not fit it.** Tracks are
  now evaluated in full (`truncate_after_hurricane` is off by default since 0.2), because cutting
  them threw away real wind loss &#8212; Isaias (2020) did most of its damage as a tropical storm in
  the Northeast, and its modelled/observed ratio rises from 0.14 to 0.50 on the full track. But a
  decaying storm is recorded with a radius of maximum wind of 100 nm and more and a broad, flat
  circulation, which a Rankine profile with an extrapolated exponent represents poorly. The 50 kt
  damage threshold keeps that error out of the loss for most storms; it is still an error in the
  wind field.

## Vulnerability

- **Curves are transferred analogues, not NatCat calibration.** The [curve library](curve-library.md)
  is derived from FEMA Hazus damage-and-loss functions for archetypes that resemble each model
  class, not fitted against claims. Only the `UNK` fallback curve is calibrated, and it is
  calibrated on aggregate LitPop losses for seven wind-driven US landfalls, not on the
  per-occupancy curves that now sit above it. There are no OED-native calibration cases yet.
- **One parameter, seven storms.** The aggregate curve fixes its threshold at the literature 50 kt
  and fits only the half-damage wind speed, on the seven storms of the observed-loss table whose
  NHC-reported damage is wind-driven. That is a deliberately small fit &#8212; see
  [Calibration](calibration.md#the-trade-off-stated-plainly) &#8212; but seven storms is still
  seven storms: the bootstrap 90 % interval on \(v_{\text{half}}\) runs from 139 to 188 kt.
- **The physically constrained curve fits storm totals worse than the overtuned one it replaced.**
  The natcat 0.1 five-parameter logistic, not refitted, scores 1.90x on the seven wind storms with
  the current wind field against 2.43x for the shipped curve. That gap is accepted knowingly, and
  its likely causes &#8212; no land-roughness reduction, real low-wind damage from trees and power
  lines, exposure mismatch &#8212; are open modelling gaps, not settled questions.
- **Damage below 50 kt is zero, and that is not literally true.** The threshold is Emanuel's
  literature constant. Real tropical-storm-force wind brings down trees and power lines and strips
  some envelopes; the mean damage ratio for it here is exactly zero. This is the deliberate opposite
  error to natcat 0.1's 34 kt threshold, which spread a fringe of trace damage across whole regions.
- **Emanuel's 50 kt is asserted, not derived.** Read in the paper, the only argument given for the
  damage-onset wind is that "it is highly unlikely, for example, that a wind of 20 kt would do any
  damage at all"; 25.7 m/s is then the value the figures are drawn with. No averaging period,
  height or surface type is stated, and Eberenz et al. (2021) inherit the same number on the same
  unreduced basis. Holding it fixed keeps the fit honest, but the constant itself has thin
  provenance, and the calibration's sensitivity to it is real: on the marine basis a threshold of
  40 kt fits the seven storms better (2.01x against 2.43x) by flattening the curve.
- **The fitted curve is far below Hazus at high wind, and that is unexplained.** On the
  [over-land gust basis](land-surface.md#the-hazus-cross-check), where a direct comparison is
  possible, the calibrated curve agrees with the Hazus 5.1 open-terrain wood-frame residential
  building loss ratio to within 10 % between 70 and 90 mph gusts and is then a **factor of
  2.5&#8211;3 lower at 120&#8211;150 mph**. An aggregate portfolio curve should, if anything, sit
  above a single-class building curve there. Hurricane Michael stays the visible symptom: about
  $5.3 B modelled against $25 B reported on the land basis ($6.5 B on the marine basis). A
  one-parameter cubic sigmoid cannot be both steep in the middle and high at the top; the
  suspicion is that the *shape* of the curve, not the wind and not the exposure alone, is what is
  wrong, and a two-parameter or piecewise form is the natural next piece of work.
- **The land-basis parameter sets are calibrated but not defaulted, and they are not measurably
  better.** `land_sustained_1min` (\(v_{\text{thresh}}\) 34 kt, \(v_{\text{half}}\) 118 kt) and
  `land_gust_3s` (43.5 / 168 kt) score 2.22x and 2.18x in sample against the marine set's 2.43x, but
  at seven storms that difference is not a result: the paired sign test gives p = 0.23, the paired
  bootstrap puts P(land better) at 0.80 with a 90 % interval of [&#8722;0.64, +0.16] on the
  factor-error difference, and Isaias alone accounts for the whole gain &#8212; without it the
  marine basis wins (2.16x against 2.17x). The ordering also depends on the a-priori threshold: at
  each basis's best candidate the marine basis is best (2.008x / 2.233x leave-one-out at 40 kt,
  against 2.101x for land sustained at 30.1 kt and 2.067x for land gust at 39.1 kt). The reason to
  prefer the land basis is the station-wind validation, not the loss fit. The marine set stays the
  default in this release, so the shipped model is still the one whose \(v_{\text{half}}\)
  silently absorbs the land-roughness reduction. Mixing a curve and a hazard from different bases is wrong by a large
  factor and raises nothing on its own; `EmanuelVulnerability.for_hazard(hazard)` and
  `check_intensity_basis` exist for that reason.
- **The default aggregate curve does not vary with tile value.** `v_half_slope` is held at zero
  because freeing it drove `v_half` onto its lower bound. So a $100 k rural tile and a $1 bn urban
  tile get the same relation, although the stock behind them differs.
- **Terrain-exposure convention is unresolved.** Every Hazus-derived curve is defined against the
  open-terrain 3-second gust, converted with \(v_{1\text{min,kt}} = v_{\text{gust3s,mph}} /
  (1.15078 \times 1.23)\). NatCat's hazard returns an unadjusted best-track 1-minute wind with no
  roughness or terrain correction — effectively a *marine* exposure, roughly 10–14 % higher than
  the wind the curves were fitted against. **No adjustment has been made**, so losses are biased
  high if that reading is right. Every \(v_{50}\) in the library would move by about that much;
  this is the single largest open question in the vulnerability module. The aggregate Emanuel curve
  is not exposed to it in the same way — it was fitted on this wind basis — but it inherits the
  underlying problem as an unmodelled land-roughness reduction instead. The
  [land surface](land-surface.md) is the beginning of a real answer: it produces both an over-land
  sustained wind and an over-land 3-second gust, which is the basis the Hazus-derived curves want.
  The curve library has not been re-expressed on that basis, so the convention is still unresolved
  for every curve except the aggregate one.
- **Coverage 2 (Other) reuses the building curve.** Appurtenant structures are assumed to fail like
  the envelope they stand next to, because the library keys damage functions on the physical
  component rather than the accounting split. Fences, yards, canopies and car parks do not in fact
  share a building's fragility.
- **Business interruption exists for data centres only.** Coverage 4 is zero for every RES, COM,
  IND and UNK location: NatCat has no downtime model for ordinary property. That is a modelling
  gap, not a zero result, and it makes any portfolio-level BI figure a lower bound.
- **Building-code era is one damped scalar per class; nothing else is modelled.** The year-built
  modifiers proxy the code era through Hazus configuration bundles and are deliberately damped;
  height, roof shape, opening protection, deck quality and jurisdiction (Miami-Dade NOA, Florida
  HVHZ) materially change wind vulnerability and have no exposure field to key on. The `IND`
  modifier in particular has *no* year-built signal behind it — deck quality dominates — and is
  tagged low confidence.
- **No demand surge.** Repair costs typically increase after a major landfall due to labor/material
  scarcity; NatCat's damage ratio is a fixed function of intensity regardless of event size or
  concurrent regional demand. The research finds impeding delays (permitting, contractor
  mobilisation) that *govern* rather than add to restoration above 30–70 % damage; the restoration
  curves do not represent them.
- **Secondary uncertainty is one cv per curve, and off by default.** The beta parameterisation is
  mean-preserving with a single coefficient of variation per curve, independent of intensity
  (the underlying Hazus spread is strongly intensity-dependent: for RES it runs 1.04 at 80 kt to
  0.12 at 140 kt). One uniform per location per event means damage is perfectly rank-correlated
  across the coverages of a site and fully independent between sites — neither extreme is right.
  Deterministic remains the default, so a run says nothing about loss variance unless an
  `UncertaintyConfig` is passed.

## Data centres

The [data-centre model](data-centre.md) is the first occupancy to get real modelling effort, and
it is a first pass. Its full parameter-by-parameter confidence assessment is on the
[assumptions page](data-centre-assumptions.md); the structural limitations are:

- **The value split between shell and M&E plant is a placeholder.** `value_split.envelope` /
  `mande` (0.55 / 0.45) is the one remaining unsourced number in the data-centre parameter set: no
  public source splits data-centre capex that way. It moves loss between coverage 1 and the M&E
  curve directly.
- **The tier modifier is a placeholder.** `wtc.mod.dc.tier` is the one remaining unsourced curve
  entry. The Uptime Tier Standard is a topology and redundancy standard and says nothing about
  wind; the research recommends keying outdoor-plant capability on jurisdiction instead.
- **The M&E yard and IT contents curves are low confidence.** The yard curve is anchored on six
  FEMA MAT observations of *rooftop HVAC at hospitals and EOCs*, not of a data-centre yard, and
  probably over-states yard damage; the IT contents relation is judgement, and is the parameter
  most in need of real claims data.
- **Grid outage is read off the wind at a single point.** The utility outage is regional, but the
  model evaluates its duration at the site coordinate (a documented proxy, decision Q23). Residual
  scatter about the fitted curve is a factor of about two either way; the slope \(k\) is
  constrained by only two anchors; regional multipliers (hardened IOU, rural co-operative, barrier
  island) are documented but have no exposure field to key on; and island grids (Puerto Rico after
  Maria) are a different regime entirely.
- **No cooling, water, generator-reliability or transfer-switch term.** Loss of the cooling plant
  or of municipal make-up water stops a site and is smuggled into `d_me_fail`; undamaged on-site
  plant is assumed to start and run, although operator surveys put generator failure at 27–28 %
  and transfer-switch failure at 34–36 % of power-related outages. The Tier I/II limit on
  consecutive generator running hours is recorded in the YAML but not modelled.
- **Fuel resupply is a single threshold rule**, not a logistics model, and flood- or
  access-driven outages — the mechanism that actually took data centres down in Sandy and Harvey —
  are outside a pure wind model.

## Stochastic event set

- **Atlantic basin only**, calibrated on ATCF best-track data from 1900&#8211;2020. Genesis rates,
  transition statistics and climatological structure are all specific to this record and this
  basin; no basin transfer or climate-change adjustment is applied.
- **No explicit seasonal or interannual structure.** Genesis and transition sampling do not
  condition on day-of-year, ENSO phase, or any other climate driver &#8212; every synthetic year is
  drawn from the same stationary empirical distribution.
- **Markov, not physically dynamical.** Track propagation depends only on the storm's current grid
  cell, not on its history, environment (SST, wind shear, steering flow) or the physical state of
  the atmosphere &#8212; a deliberate simplification, in contrast to more physically forced
  statistical-deterministic approaches (e.g. Emanuel et al. 2006).
- **No storm-count or intensity trend.** The Poisson frequency model uses the full historical mean
  rate; it does not represent any long-term trend in frequency or intensity (e.g. due to
  sea-surface temperature warming).
- **Inland decay is a single fitted curve, not terrain- or size-aware.** `LandDecayModel` fits one
  exponential decay-to-background-wind relation (rate 0.069/h, background wind 25.3 kt) to every
  historical landfall pooled together; the residual RMSE is 8.7 kt, but the model carries no
  dependence on terrain, storm size, translation speed, or track angle at the coast &#8212; factors
  known to modulate real inland decay rates.

- **Radius of maximum wind is an unconstrained random walk.** Most historical fixes carry no
  observed RMW, so the transition deltas are dominated by heuristic class-to-class jumps. Synthetic
  storms therefore drift to large radii (the catalog median is about 60 nm against 15&#8211;40 nm
  for real hurricanes) and combine them with high intensity far more often than observed. The
  `max_wind_kt`/`max_rmw_nm` caps bound the worst cases but do not remove the bias, which makes the
  extreme tail of the loss distribution too heavy. An intensity-conditioned RMW relation is the
  first item on the roadmap.

## Exposure

- **LitPop is a proxy, not an actual insured-value dataset.** LitPop disaggregates asset value from
  nightlight intensity and population, which correlates with but does not equal actual insured
  property values, occupancy mix, or policy terms/limits.
- **Synthetic portfolios are illustrative.** `synthetic_portfolio` scatters uniform-random TIV
  across a bounding box; it is useful for demonstrating the pipeline, not for representing any
  real book of business.
- **Synthetic data-centre values are placeholders.** `synthetic_datacentre_portfolio` derives every
  TIV from one driver, the site's IT capacity in MW, through rates (4.0 / 6.0 / 1.5 M USD per MW
  for building, contents and annualised BI) that are order-of-magnitude figures, not researched
  market values. The OSM loader adds real geometry but the same synthetic values, because
  OpenStreetMap carries no insured values.
- **The model class is a five-way pooling of the OED occupancy table.** Every occupancy collapses
  into `RES`, `COM`, `IND`, `DC` or `UNK`; a school, a hospital and a shopping centre are all
  `COM`, and `UNK` silently routes to the calibrated LitPop fallback curve for buildings and to a
  borrowed commercial contents relation for contents. Construction is pooled
  the same way into five classes, and no curve in the shipped library is construction-specific, so
  `ConstructionCode` currently changes nothing.
- **Only location-level OED fields are read.** Account and policy files are stored but not merged;
  `AccDed*`, `PolDed*`, layer attachment and share are ignored.

## Financial metrics

- **Location terms only; no treaty layer.** Deductibles and limits are applied per coverage and per
  site, with flat and percent-of-TIV types (percent-of-loss raises). There is no account or policy
  layer, no facultative or treaty reinsurance, no quota share and no excess-of-loss structure: the
  event loss table is the intended attachment point for all of that, and it is a follow-up. Every
  reported "gross" figure is therefore gross of reinsurance and net of location terms only.
- **Site terms are pro-rated back to coverages.** The coverage-6 result is allocated by each
  coverage's share of the post-own-terms net so that the gross columns stay additive. That is a
  reporting convention, not a claims-adjustment rule, and a real adjuster's allocation may differ.
- **No correlation across perils or lines.** The event set and loss simulation model tropical
  cyclone in isolation; no correlation with other perils, other regions, or a broader
  multi-peril/multi-line portfolio is represented.
- **Tail extrapolation depends on GPD fit stability.** The generalized Pareto tail fit above the
  95th percentile is sensitive to the number of simulated years and the threshold choice; very
  extreme return periods (e.g. 1-in-10,000-year) extrapolate well beyond the empirical range and
  should be treated as indicative, not precise.
- **No parameter uncertainty propagation.** Point estimates (fitted GPD parameters, Poisson
  \(\lambda\), KDE bandwidth) are used as given; no ensemble or Bayesian treatment of calibration
  uncertainty feeds into the reported metrics.

## What this means in practice

NatCat is well suited to illustrating the *shape* of a catastrophe-modelling pipeline &#8212;
hazard, vulnerability, exposure, event set, financial metrics &#8212; and to experimenting with each
component's methodology. It is **not** suited to production pricing, regulatory capital, or
real-world risk transfer decisions without substantially more validation, calibration against
observed losses, and the additional perils/uncertainty sources listed above.

## References

- Holland, G. J. (1980). *An Analytic Model of the Wind and Pressure Profiles in Hurricanes.*
  Monthly Weather Review, 108(8), 1212&#8211;1218.
- Emanuel, K. (2011). *Global Warming Effects on U.S. Hurricane Damage.* Weather, Climate, and
  Society, 3(4), 261&#8211;268.
- Eberenz, S., L&uuml;thi, S., & Bresch, D. N. (2021). *Regional tropical cyclone impact functions
  for globally consistent risk assessments.* Natural Hazards and Earth System Sciences, 21,
  393&#8211;415.
- Emanuel, K., Ravela, S., Vivant, E., & Risi, C. (2006). *A Statistical Deterministic Approach to
  Hurricane Risk Assessment.* Bulletin of the American Meteorological Society, 87(3), 299&#8211;314.
- Vickery, P. J., Skerlj, P. F., & Twisdale, L. A. (2000). *Simulation of Hurricane Risk in the
  U.S. Using Empirical Track Model.* Journal of Structural Engineering, 126(10), 1222&#8211;1237.
- Coles, S. (2001). *An Introduction to Statistical Modeling of Extreme Values.* Springer Series in
  Statistics.
- Grossi, P., & Kunreuther, H. (Eds.). (2005). *Catastrophe Modeling: A New Approach to Managing
  Risk.* Springer.
- National Hurricane Center. *Automated Tropical Cyclone Forecasting (ATCF) System Documentation.*
  <https://www.nrlmry.navy.mil/atcf_web/docs/database/new/abdeck.txt>
- Eberenz, S., Stocker, D., Röösli, T., & Bresch, D. N. (2020). *Asset exposure data for global
  physical risk assessment.* Earth System Science Data, 12(2), 817&#8211;833 (LitPop).
