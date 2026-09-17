# Limitations & validation

A candid list of what NatCat does not model, so results are interpreted with the right caveats.
This is a personal/educational cat-modelling framework, not a vendor or regulatory model, and has
not been calibrated or validated against observed claims data.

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
  first-order sinusoidal term, not a physically resolved boundary-layer or friction model; the
  wind field is close to axisymmetric plus a single correction rather than the more complex,
  often asymmetric structure of real storms (eyewall replacement cycles, convective bursts, wind
  shear-induced tilt).
- **Hazard defaults rest on 19 storms.** `DEFAULT_DECAY_EXPONENT = 0.5` and
  `DEFAULT_ASYMMETRY_FACTOR = 0.3` were chosen by the hazard-parameter grid in
  [Calibration](calibration.md), which minimises the calibrated total-economic-damage error against
  NHC Tropical Cyclone Report losses for 19 US landfalls (1989&#8211;2020, wind-dominated storms
  only). Nineteen storms, one basin, one exposure model (LitPop) and one loss basis (total economic
  damage, not insured loss) is a narrow evidence base for a global default; the grid itself is also
  fairly flat (1.77x&#8211;2.08x typical factor error across it), so the "best" point is not sharply
  identified.
- **RMW relation is a climatological fit, not storm-specific structure.** `willoughby_rmw` gives the
  same radius to every storm of a given intensity and latitude; it carries no information about a
  particular storm's eyewall replacement cycles, environmental shear, or measured RMW trend, and
  systematically misses storms that are unusually compact or broad for their strength.
- **Footprints are sampled in time, not integrated.** The maximum wind at a location is the
  maximum over the discrete, interpolated track positions. The default 5-minute step keeps the
  sampling error small for any realistic storm, but a coarser `freq` (as used for quick runs)
  under-samples compact, fast-moving storms and biases losses low &#8212; by about a quarter of the
  AAL at 1 hour (see [Wind field](wind-field.md#temporal-sampling)).
- **Post-hurricane decay is cut off.** Tracks are truncated after the last hurricane-strength fix
  (`truncate_after_hurricane`), because the Rankine profile cannot represent the broad, weak
  circulation of a decaying storm (radius of maximum wind of 100 nm and more) and would spread
  trace damage far from the track. The price is that inland tropical-storm-force wind damage
  after the downgrade is not modelled, while storms that never reach hurricane strength are
  modelled in full &#8212; a deliberate asymmetry.
- **No gust factors.** All wind speeds are 1-minute sustained wind; no conversion to 3-second gust
  is applied, which some vulnerability curves in the literature expect as their input basis.

## Vulnerability

- **Curves are transferred analogues, not NatCat calibration.** The [curve library](curve-library.md)
  is derived from FEMA Hazus damage-and-loss functions for archetypes that resemble each model
  class, not fitted against claims. Only the `UNK` fallback curve is calibrated, and it is
  calibrated on aggregate LitPop losses for 19 US landfalls, not on the per-occupancy curves that
  now sit above it. There are no OED-native calibration cases yet.
- **Terrain-exposure convention is unresolved.** Every Hazus-derived curve is defined against the
  open-terrain 3-second gust, converted with \(v_{1\text{min,kt}} = v_{\text{gust3s,mph}} /
  (1.15078 \times 1.23)\). NatCat's hazard returns an unadjusted best-track 1-minute wind with no
  roughness or terrain correction — effectively a *marine* exposure, roughly 10–14 % higher than
  the wind the curves were fitted against. **No adjustment has been made**, so losses are biased
  high if that reading is right. Every \(v_{50}\) in the library would move by about that much;
  this is the single largest open question in the vulnerability module.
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
