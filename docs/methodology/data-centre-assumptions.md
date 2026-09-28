# Vulnerability parameter research

This page is the research record behind every parameter in the data-centre
[curve library](curve-library.md) and [data-centre model](data-centre.md): the source of each
number, how it was derived, how far to trust it and what evidence would change it. Those two
pages describe what the model does; this one explains why.

The shipped values live in `natcat/vulnerability/library/wtc_v1.yaml` (curves and modifiers) and
`wtc_datacentre_v1.yaml` (everything else). Research date: 17 September 2026; all URLs accessed
on that date. Section numbers (§) refer to the Hazus 7.0 Technical Manual; the
[land-surface page](land-surface.md) cites Hazus 5.1, whose numbering may differ.

!!! warning "Research values, not calibrated parameters"
    No OED-native data-centre calibration cases exist. Treat data-centre losses from this parameter
    set as indicative: compare data-centre portfolios with each other rather than reading absolute
    numbers off them.

## Parameter summary

Wind speeds are 1-minute sustained at 10 m in knots; times in days.

*Table: every shipped parameter with its source and confidence; thresholds and \(v_{50}\) in kt, \(k\) in 1/kt, times in days.*

| Parameter | Value | Source | Confidence |
|---|---|---|---|
| RES building curve | threshold 45, \(v_{50}\) 106.0, \(k\) 0.097, scale 0.967, cv 0.70 | Hazus WSF1+WSF2 | high |
| COM building curve | 55, 114.6, 0.078, 0.767, cv 0.80 | Hazus MECBL+CECBL+SECBL | high |
| IND building curve | 50, 102.1, 0.088, 0.863, cv 0.85 | Hazus SPMB | high |
| RES / COM / IND contents | see [contents](#contents-from-building-damage) | Hazus `DamLossDescID` 6 vs 5 | high |
| `DC_envelope` curve | 55, 121.9, 0.082, 0.672, cv 0.50 | Hazus CECBL/SECBL hardened blend | medium |
| `DC_me_yard` curve | 45, 112.0, 0.075, 0.750, cv 0.60 | judgement, bounded by Hazus SPMB and Miami-Dade NOAs | low |
| `DC_IT` contents | \(a\) 1.60, \(b\) 1.05, cap 0.85, cv 0.60 | mechanism argument on Hazus §8.1.7.3 | low |
| Value split | envelope 0.55, M&E 0.45, `other_is_mande` true | none found | placeholder |
| Grid outage `T_max`, `v50`, threshold | 30 d, 105 kt, 34 kt | Entergy, FPL, LCEC, Florida PSC; outage literature | medium |
| Grid outage `k` | 0.047 /kt | two Ida anchors | low |
| Envelope restoration | base 2, span 200, gamma 0.80 | Hazus loss of use, rescaled | medium |
| M&E restoration | 3, 270, 0.70 | equipment lead times, discounted | low |
| IT restoration | 7, 180, 0.70 | judgement | low |
| `switch_days` | 0.17 (4 h) | Uptime TUI3026F | medium |
| `resupply_days` | 3.0 | DOE Sandy fuel data, Jones Act waivers | medium |
| `v_noresupply` | 64 kt | judgement | low |
| `d_env_fail` | 0.30 | Hazus §8.1.8.2 | medium |
| `d_me_fail`, `d_it_fail` | 0.45, 0.70 | judgement | low |
| Tier defaults | see [tier defaults](#tier-defaults) | Uptime Tier Standard, TIA-942-B, SEC filings | medium |
| Year-built modifier RES / COM | see [year built](#year-built-modifier) | Hazus configuration bundles; damping uncited | medium |
| Year-built modifier IND | 1.24 / 0.91 | Hazus deck quality; era mapping is a NatCat proxy | low |
| Tier modifier on `DC_me_yard` | 1.15 / 1.05 / 0.95 / 0.85 (Tier I–IV) | none found | placeholder |
| Generator reliability | recommended, not in the model | NRC/INL, IEEE 493 | low |
| Mobile gas turbines | recommended, not in the model | no published wind rating exists | low |

The three numbers most likely to be wrong, ranked by uncertainty times loss sensitivity:

1. **`DC_IT` contents, \(a = 1.60\).** No claims data exists for wind damage to IT equipment; the
   value could be wrong by a factor of two either way. It drives coverage 3, usually the largest
   property loss on a data-centre site.
2. **`DC_me_yard`, \(v_{50} = 112\) kt.** Its anchoring observations are rooftop HVAC at hospitals
   and EOCs, not yards of anchored generators and switchgear, so it probably overstates yard
   damage. It drives coverage 2 and, through \(S_{\text{me}}\), the on-site power chain.
3. **Grid-outage slope \(k = 0.047\).** Solved from two points; Laura (Calcasieu) and Ian (Lee
   County) sit on opposite sides of the curve by a factor of two. It shapes the largest BI driver.

Every value is also available at runtime with its `source` and `notes`:
`CurveLibrary.load().provenance()` for curves and modifiers, `DataCentreModel().describe()` for
the downtime parameters.

## Intensity measure and gust conversion

The model intensity is the 1-minute sustained wind at 10 m in knots. Hazus tabulates damage against
the peak 3-second gust at 10 m in open terrain, z0 = 0.03 m (Technical Manual §4.1.2.2, §4.1.3). The
conversion is

```
v_1min_kt = v_gust3s_mph / (1.15078 × 1.23) = v_gust3s_mph / 1.4155
```

1.15078 is mph per knot; 1.23 is the open-terrain 3-second / 1-minute ratio at 10 m. Hazus uses the
ESDU gust model, validated for hurricanes by
[Vickery & Skerlj (2005), J. Struct. Eng. 131(5):825–832](https://ascelibrary.org/doi/10.1061/%28ASCE%290733-9445%282005%29131%3A5%28825%29):
the hourly-to-3-second factor is 1.57 at 4 m (§5.1) and ≈1.52 at 10 m, the 1-minute/hourly ratio
≈1.24, so 1.52 / 1.24 = 1.23. The published TC range is 1.20–1.29; ±4 % moves every \(v_{50}\) by
±4–5 kt. NatCat's [land surface](land-surface.md), built on Harper, Kepert & Ginger (2010), gives
1.273 at \(z_0\) = 0.03 m; the curves keep the 1.23 they were extracted with.

Hazus carries roughness as a building attribute (TERRAINID 1–5 = z0 0.03 / 0.15 / 0.35 / 0.70 /
1.00 m). NatCat's default hazard has no roughness correction, so it is built into each curve: z0 = 0.35 m
(Hazus "typical suburban") for RES and COM, 0.15 m (open industrial park) for IND, DC_envelope and
DC_me_yard. Going from 0.03 to 0.35 m cuts the 10 m gust by ~18 % and the 1-minute wind by ~25 %
(§4.1.3). Hazus gives higher damage at 0.15 than at 0.03 m for commercial and DC archetypes at high
wind, because rougher terrain raises the gust factor and debris count; this is Hazus behaviour, not
an extraction artefact.

**Exposure mismatch (unresolved).** NatCat's default hazard returns an unadjusted best-track wind,
effectively a marine exposure, while the curves assume open terrain. The land-surface chain turns a
marine 1-minute wind into an open-terrain 3-second gust of 1.068 times it (sustained coefficient
0.839, gust factor 1.273), so on the marine wind every \(v_{50}\) should rise by about 15 %
(1.23 / 1.068 = 1.15; 1.12–1.21 over the published gust factors). No adjustment has been made. The factor is high confidence; its applicability is
medium. The opt-in [land surface](land-surface.md) produces an over-land 3-second gust, the basis
Hazus uses, but these curves have not been re-expressed on it.

## Source data and extraction

Two primary sources:

1. **[FEMA Hazus 7.0 Hurricane Model Technical Manual (June 2025)](https://www.fema.gov/sites/default/files/documents/fema_rsl_hazus-7-hutm_06272025_0.pdf)**:
   wind-speed definition (§4.1.2.2), gust factors (§4.1, §5.1), contents loss (§8.1.7.3), loss of
   use and BI (§8.1.4.3, §8.1.8) and building-code history (§9.4, Table 9-21).
2. **Hazus table `huDamLossFun`**, via
   [NHERI-SimCenter's Damage and Loss Model Library](https://github.com/NHERI-SimCenter/DamageAndLossModelLibrary/tree/main/data_sources/hurricane/building/portfolio/Hazus%20v5.1%20coupled/input_files):
   228,420 rows × 41 wind speeds, giving every function for every wind building type (`wbID`),
   terrain (`TERRAINID`) and function index (`DamLossDescID`) at 3-second gusts of 50–250 mph in
   5 mph steps. `DamLossDescID` 1–4 are damage-state probabilities, 5 the building loss ratio, 6 the
   contents loss ratio, 7 loss of use in days, 8–9 debris.

ID 5 was verified digit-for-digit against the independently published
[`Hazus v5.1 original/loss_repair.csv`](https://github.com/NHERI-SimCenter/DamageAndLossModelLibrary/tree/main/src/dlml/data/hurricane/building/portfolio/Hazus%20v5.1%20original).
ID 7 is confirmed as days by §8.1.4.3, which builds loss of use from the Hazus Earthquake Model
recovery times (0, 5, 120, 360, 720 days) mapped onto building loss ratios of 0, 2, 10, 50 and
100 %. The extract is Hazus v5.1; releases 6.1 (added US Caribbean territories) and 7.0 (reissued
manual) did not revise the CONUS wind damage functions.

**Method.** For each class, the mean building loss ratio across the relevant Hazus configurations
at the chosen terrain was converted to 1-minute knots and fitted with
`scale / (1 + exp(-k(v − v50)))` by least squares over 35–150 kt. The threshold is the wind where
the Hazus loss ratio first exceeds 0.1 %, rounded down.

## Building curves

*Table: fitted logistic building curves; threshold and \(v_{50}\) in kt, \(k\) in 1/kt, scale and cv dimensionless.*

| Class | threshold | \(v_{50}\) | \(k\) | scale | cv | Confidence |
|---|---|---|---|---|---|---|
| RES | 45 kt | 106.0 | 0.097 | 0.967 | 0.70 | high |
| COM | 55 kt | 114.6 | 0.078 | 0.767 | 0.80 | high |
| IND | 50 kt | 102.1 | 0.088 | 0.863 | 0.85 | high |
| DC_envelope | 55 kt | 121.9 | 0.082 | 0.672 | 0.50 | medium |
| DC_me_yard | 45 kt | 112.0 | 0.075 | 0.750 | 0.60 | low |

Fit against the Hazus mean damage ratio:

*Table: Hazus against fitted mean damage ratio (dimensionless) by wind in kt (1-min sustained, 10 m).*

| Class | 60 kt | 80 kt | 100 kt | 120 kt | 140 kt |
|---|---|---|---|---|---|
| RES Hazus / fitted | 0.005 / 0.011 | 0.057 / 0.072 | 0.360 / 0.347 | 0.750 / 0.770 | 0.939 / 0.933 |
| COM Hazus / fitted | 0.000 / 0.011 | 0.026 / 0.048 | 0.204 / 0.186 | 0.436 / 0.463 | 0.684 / 0.674 |
| IND Hazus / fitted | 0.002 / 0.021 | 0.087 / 0.108 | 0.422 / 0.393 | 0.676 / 0.716 | 0.856 / 0.834 |
| DC_envelope Hazus / fitted | 0.001 / 0.004 | 0.016 / 0.021 | 0.104 / 0.096 | 0.286 / 0.310 | 0.562 / 0.548 |

RMSE is 0.009–0.022 over 35–150 kt. The logistic overstates the low tail (Hazus is flatter below
~70 kt), which the threshold corrects.

### RES: light-frame residential

Hazus WSF1 + WSF2 (wood single-family, one and two-plus storeys), mean over all 560
configurations, z0 = 0.35 m, all vintages. WSF is Hazus's best-validated class (claims from Erin,
Opal, Bertha and Fran; mean prediction error ratio 0.83, §8.1.5). Hazus 6/7 regional configuration
weights would change it; vintage is handled by the year-built modifier.

### COM: engineered commercial, low-rise

Hazus MECBL + CECBL + SECBL (masonry, concrete and steel engineered commercial, 1–2 storeys), mean
over all 240 configurations, z0 = 0.35 m. Only low-rise is included. Hazus's mid- and high-rise
curves differ materially; an urban colocation site in a multi-tenant tower should not use this
curve.

### IND: pre-engineered metal building

Hazus SPMB S+M+L, all 24 configurations, z0 = 0.15 m. The alternative, Hazus MLRI (masonry low-rise
industrial), is more vulnerable at the same terrain (\(v_{50}\) ≈ 95 kt, scale 0.91). For a
masonry-warehouse portfolio, shift \(v_{50}\) down about 7 kt.

### DC_envelope: the data-centre shell

Hazus has no data-centre class. The analogue is a 50/50 blend, both at z0 = 0.15 m, of:

- Hazus CECBL (concrete engineered commercial, low-rise) restricted to low window area (`walow`)
  and opening protection (`shtys`);
- Hazus SECBL (steel engineered commercial, low-rise) restricted to `walow`, `shtys` and the
  strongest roof deck (`rd110`).

Purpose-built data centres are precast, tilt-up or heavy steel, essentially windowless, with heavy
decks, designed to Risk Category III/IV. Concrete-only is too optimistic (many shells have steel
decks); all-configuration CECBL includes unprotected glazed buildings. Opening protection dominates:

*Table: mean damage ratio (dimensionless) of DC shell variants at 100, 120 and 140 kt (1-min sustained, 10 m).*

| Variant | MDR 100 kt | MDR 120 kt | MDR 140 kt |
|---|---|---|---|
| CECBL `walow` `shtys` (all concrete) | 0.062 | 0.198 | 0.459 |
| **50/50 blend (adopted)** | 0.104 | 0.286 | 0.562 |
| SECBL `walow` `shtys` `rd110` (all steel) | 0.145 | 0.375 | 0.665 |
| CECBL, all configurations | 0.242 | — | — |
| CECBL `walow` `shtno` (no opening protection) | 0.327 | 0.532 | 0.746 |

Dropping opening protection multiplies the 100 kt damage ratio by 5. The Hazus essential-facility
classes were rejected: they land near generic COM (HUEF.EO: scale 0.84, \(k\) 0.078, \(v_{50}\)
109 kt at z0 = 0.15 m) because they include weak variants. Confidence is medium: solid Hazus data,
judgement in the mapping, corroborated by the absence of any documented data-centre shell failure
([case evidence](#case-evidence)). A real shell's wind design basis or a post-storm assessment
would change it.

### DC_me_yard: the outdoor M&E yard

Generators, cooling plant, outdoor switchgear, fuel tanks and packaged generation. No fragility
curve for a data-centre yard was found, so the curve is interpolated:

- **Lower bound:** Hazus SPMB as a proxy for light-gauge enclosures (\(v_{50}\) 102 kt, scale 0.86).
- **Upper bound:** critical-facility equipment anchored to ASCE 7 Risk Category III/IV and, in the
  Florida HVHZ, Miami-Dade NOAs:
  [Rolls-Royce mtu enclosures at 195 mph](https://www.mtu-solutions.com/na/en/pressreleases/2023/Rolls-Royce-receives-Miami-Dade-Acceptance-for-mtu-Generator-Set-Enclosures.html),
  [Phoenix Products at 165 mph sustained / 177 mph gust](https://blog.ringpower.com/blog/phoenix-products-hvhz-generator-enclosures-receive-miami-dade-notice-of-acceptance-october-2011/).
- **Asymptote 0.75:** pads, conduit, tank shells and engine blocks survive total-loss events.
- **Threshold 45 kt:** cowlings, louvres, screens and coils fail early; FEMA notes rooftop equipment
  "is typically torn off in high winds because equipment anchorage to the roof is inadequate"
  ([FEMA](https://www.fema.gov/node/are-there-any-wind-related-building-code-requirements-or-design-standards-pertaining)).

It was checked against six FEMA MAT observations of rooftop equipment over 49–109 kt. The assumed
yard value mix (generators 35–45 %, cooling 25–35 %, switchgear and transformers 15–25 %, fuel
5–10 %) is judgement and feeds `d_me_fail`. A cooling-tower NOA (none found for BAC, SPX/Marley or
Evapco) or the paywalled fragility coefficients of Ouyang & Dueñas-Osorio (2014, *Structural
Safety*) would improve it.

The yard also carries a tier modifier, `wtc.mod.dc.tier` (Tier I 1.15, II 1.05, III 0.95, IV 0.85).
It is a placeholder: the Uptime Tier Standard is a topology standard and says nothing about wind,
and no evidence links tier to outdoor-plant wind capacity. The research recommends keying
outdoor-plant capability on jurisdiction (Florida HVHZ) instead.

### Secondary uncertainty (cv)

`cv` is the across-configuration coefficient of variation of the Hazus loss ratio within each
class, the right quantity when building attributes are unknown, as in an OED portfolio without
secondary modifiers.

*Table: across-configuration coefficient of variation (dimensionless) of the Hazus loss ratio by wind in kt, and the adopted value.*

| Class | 80 kt | 100 kt | 120 kt | 140 kt | adopted |
|---|---|---|---|---|---|
| RES | 1.04 | 0.64 | 0.31 | 0.12 | 0.70 |
| COM | 1.08 | 0.86 | 0.53 | 0.35 | 0.80 |
| IND | 1.29 | 0.77 | 0.52 | 0.24 | 0.85 |
| DC_envelope | 0.50 | 0.50 | 0.46 | 0.44 | 0.50 |

The cv falls steeply with wind for conventional classes and is nearly flat for the hardened DC
archetype. A single scalar loses that; these are the values to use if the beta draw becomes
wind-dependent.

## Contents from building damage

`DR_contents = min(cap, a · DR_building^b)`, fitted by log-log least squares of Hazus
`DamLossDescID` 6 on 5 over building damage ratios 0.01–0.60.

*Table: contents-from-building relations; \(a\), \(b\), cap and fit error dimensionless.*

| Class | \(a\) | \(b\) | cap | Max fit error | Confidence |
|---|---|---|---|---|---|
| RES | 1.080 | 1.254 | 0.99 | 0.039 | high |
| COM | 0.845 | 1.163 | 0.88 | 0.029 | high |
| IND | 0.817 | 1.038 | 0.94 | 0.004 | high |
| DC_IT | 1.60 | 1.05 | 0.85 | — | low |

The conventional relations are convex (\(b > 1\)) because Hazus drives contents loss from water
ingress (§8.1.7.3), accrues roof-cover contents losses "at one half the rate associated with losses
to the interior building", and admits none until "a threshold of 20 % of roof cover damage".

Neither assumption holds for a data hall:

- Wetted energised IT is a total loss, and the hall must be de-energised, dried and re-certified,
  so the collateral scope exceeds the wetted footprint. Rate taken as 1.0–1.5× rather than 0.5×.
- The roof-cover threshold is effectively zero: one membrane breach over a hot aisle reaches live
  equipment, and raised-floor plenums collect water and short power whips and busway.

Offsetting this, a local breach affects only part of a large hall, so \(b\) stays near 1.0, and
cabling, busway, containment and some racks survive, so cap is 0.85. The Hazus relation fitted to
the same archetype is \(a\) 0.965, \(b\) 1.612, cap 0.72. Evaluated:

*Table: IT contents damage ratio against envelope damage ratio, Hazus relation and DC_IT; all dimensionless.*

| DR_envelope | Hazus relation, DC archetype | DC_IT |
|---|---|---|
| 0.02 | 0.002 | 0.026 |
| 0.05 | 0.008 | 0.069 |
| 0.20 | 0.072 | 0.295 |

DC_IT is 4× the Hazus relation at 20 % envelope damage and more at low damage. No claims data for
wind damage to data-centre IT was found. A single real claim, or a documented water-ingress
incident with rack count and replacement cost, would change it.

## Value split between shell and M&E

A single `BuildingTIV` is split between shell and M&E plant as `envelope` 0.55, `mande` 0.45
(`other_is_mande` true). No public source splits data-centre capex this way (Turner & Townsend's
*Data Centre Construction Cost Index 2025–2026* has none); near-even is judgement, since a data
centre is a plant with a building around it. Confidence: placeholder.
`DataCentreParams.placeholder_groups` names this group and `DataCentreModel` logs a warning when it
is in use.

`other_is_mande` decides only how `BuildingTIV` is read. When true and `OtherTIV > 0`, the yard is
`OtherTIV` and `BuildingTIV` is the envelope alone. When false, `BuildingTIV` includes the plant
and is split by the fractions. Either way `OtherTIV` is outdoor plant booked to coverage 2 at the
yard damage ratio. `other_is_mande` is a NatCat convention; set it to match how your submission
reports M&E value.

The split matters less than the label suggests. On the [worked example](data-centre.md#worked-example)
(`BuildingTIV` 40 M, no `OtherTIV`, 120 kt), sweeping from 40/60 to 85/15 moves the coverage 1 loss
from 15,998,778 to 13,296,047 USD against 15,097,867 shipped, +6.0 % and −11.9 %. It has no effect on coverages
2–4, nor on any submission with `OtherTIV` and `other_is_mande` on. One real capex breakdown of a
US hyperscale or colocation build would retire both fractions.

## Grid outage duration

\[
T_{\text{grid}}(v) = \begin{cases} 0 & v < 34 \text{ kt} \\ T_{\max} / (1 + e^{-k(v - v_{50})}) & \text{otherwise} \end{cases}
\]

with \(T_{\max}\) = 30 d and \(v_{50}\) = 105 kt (medium), \(k\) = 0.047 /kt (low), threshold 34 kt
(medium). The fitted metric is the customer-weighted mean outage at a site with peak 1-minute wind
\(v\), for a mainland-US investor-owned or co-operative grid under normal mutual aid. Time to last
customer runs 1.5–3× longer.

**`v50` and `k`** come from Hurricane Ida 2021 parish anchors in Entergy Louisiana's daily releases
([9 Sep](https://www.entergy.com/stormcenter/entergy-louisiana-hurricane-ida-update-9-8-21-noon),
[20 Sep](https://www.entergy.com/stormcenter/entergy-louisiana-ida-update-9-20-2021)), which hold
utility response roughly constant:

*Table: Hurricane Ida parish anchors of the grid-outage curve; wind in kt (1-min sustained), outage in days.*

| Parish | Local wind | Evidence | Implied mean |
|---|---|---|---|
| Orleans | ~80 kt | 100 % out at t=0 (transmission collapse), 13 % at day 10 | ~7.5 d |
| St. Charles, Terrebonne | ~100–105 kt | 95 % out at day 10, 3–12 % at day 21 | ~13–14 d |
| Lafourche | ~115–125 kt | 98 % at day 10, 36 % at day 21, ~90 % ETR day 31 | ~19–22 d |

Solving \(T(80) = 7.0\), \(T(120) = 20.0\) with \(T_{\max} = 30\) gives \(k = 0.0471\),
\(v_{50} = 105.3\); the unused 100 kt point lands within 5 %.

**`T_max`**: four mainland events reach essentially complete local restoration in 28–35 days at
130–155 kt landfall: Michael 2018 (zero outages to the Florida PSC on day 28), Ida 2021 (98 % at day
24, worst ETR day 31), Ian 2022 (LCEC Sanibel majority ~day 35), Laura 2020 (~2,200 customers left
at day 28).

**Threshold**: the bare logistic gives 0.21 d at 0 kt and 0.54 d at 20 kt, spurious outages that
would dominate BI for large weak storms. 34 kt matches the outage literature: Han, Guikema & Quiring
use [duration of winds above 20 m/s](https://onlinelibrary.wiley.com/doi/10.1111/j.1539-6924.2009.01280.x)
as a covariate, and [NHESS 23:1665 (2023)](https://nhess.copernicus.org/articles/23/1665/2023/)
states poles "are designed to sustain wind speeds of around 20 m s⁻¹".

*Table: modelled grid outage against wind with the observed evidence; wind in kt, outage in days.*

| \(v\) (kt) | \(T_{\text{grid}}\) (d) | Evidence |
|---|---|---|
| 34 | 1.0 | onset, 20 m/s pole design wind |
| 50 | 2.1 | Beryl 2024 Houston ~4.5 d (poor performer; PUCT investigated CenterPoint) |
| 60 | 3.2 | Irma 2017 FPL system-wide 2.5–3.0 d |
| 80 | 7.1 | Ida Orleans 7.5 d (anchor) |
| 90 | 9.9 | Laura Calcasieu 16–17 d (all seven transmission corridors into Lake Charles severed) |
| 100 | 13.2 | Ida St. Charles / Terrebonne 13–14 d |
| 110 | 16.8 | Ian Lee County 8–10 d (hardened FPL) vs Ida Lafourche ~20 d |
| 120 | 20.1 | Ida Lafourche 19–22 d (anchor) |
| 130 | 22.9 | Ian Sanibel/Captiva 27–32 d |
| 140 | 25.1 | Michael Bay County 28 d to zero outages; customer mean nearer 10 d |

Scatter is a factor of ~2 either way, driven by transmission topology, hardening, access and crew
supply. Recommended multipliers (not implemented; no exposure field carries them): hardened IOU
(post-2006 Florida) ×0.6, typical IOU ×1.0, rural co-op or municipal ×1.5, barrier island or
water-access-only ×2.5, isolated load pocket ×1.7.

Island grids are a separate regime: use \(T_{\max}\) = 150 d with the same \(k\) and \(v_{50}\),
giving \(T(135) \approx 126\) d. Basis:
[PLOS ONE 10.1371/journal.pone.0218883](https://journals.plos.org/plosone/article?id=10.1371%2Fjournal.pone.0218883)
(VIIRS after Maria): districts under 95 mph gust averaged under 88 days without power, above 95 mph
over 105 days; last customer ~day 328. Flood- and access-driven outages (Helene 2024: 14 days at
~45–60 kt; Harvey 2017 Houston) are outside a wind curve.

The highest-value open item is a direct fit on [ORNL EAGLE-I](https://smc-datachallenge.ornl.gov/eagle/)
county outage data (2014–2022+): ~2,000 county-storm pairs in place of nine hand-assembled points.

## Restoration times

`T_x = base_x + span_x · DR_x^gamma_x` days (0 when undamaged): return-to-operation, not full
reinstatement.

*Table: restoration parameters; base and span in days, gamma dimensionless.*

| Component | base | span | gamma | Confidence |
|---|---|---|---|---|
| envelope | 2 | 200 | 0.80 | medium |
| M&E | 3 | 270 | 0.70 | low |
| IT | 7 | 180 | 0.70 | low |

**Envelope.** Hazus loss of use (`DamLossDescID` 7) for the DC_envelope archetype is 14 / 38 / 76 /
177 / 298 days at DR 0.02 / 0.05 / 0.10 / 0.25 / 0.50; a power law with base 0, span 499 and gamma
0.78 gives 23.6 / 48.2 / 82.8 / 169 / 291 days. That is time to full repair. A data centre is gated
by making the shell weathertight enough to re-energise (temporary roofing, boarding, dry-out),
which the operator controls, so the shipped curve gives 10.7 / 20.2 / 33.7 / 68 / 117 days: 40–46 %
of the power law, and 38–44 % of the tabulated Hazus values at DR ≥ 0.10 (53 % and 77 % at 0.05
and 0.02). Hazus's own evidence agrees: among 50+ Houston fire stations
after Ike 2008, one with over 10 % building loss and active water ingress did not close, and only
one closed at all (§8.1.8.2). For property reinstatement, use the full Hazus span.

Demand surge is not modelled.
[Wei et al. (2024), *Frontiers in Built Environment*, doi:10.3389/fbuil.2023.1295619](https://www.frontiersin.org/journals/built-environment/articles/10.3389/fbuil.2023.1295619/full)
give maximum mean impeding delays above 30–70 % damage of: inspection 20 d, permitting 91,
engineering 161, financing 259, contractor mobilisation 315. The governing delay dominates:
"recovery time = repair time + max(delay time, utility downtime)".

**M&E.** From 2023–2026 lead times
([SourceBlue MEP cost index](https://sourceblue.com/news-insights/q1-2026-cost-index-report),
Q1 2026, with Q1 2024 peak): cooling towers 6–19 wk (16–32), air-cooled chillers 7–52 (25–65),
water-cooled chillers 12–60, AHU 7–78 (16–50), UPS 16–42 (16–34), LV switchgear 26–58 (32–80), MV
switchgear 30–44, diesel gensets 40–66 (50–130). Substation transformers take 128–160 weeks (Wood
Mackenzie 2025–26), with tails to 60 months
([DOE, July 2024](https://www.energy.gov/sites/default/files/2024-10/EXEC-2022-001242%20-%20Large%20Power%20Transformer%20Resilience%20Report%20signed%20by%20Secretary%20Granholm%20on%207-10-24.pdf);
[NIAC/CISA, June 2024](https://www.cisa.gov/sites/default/files/2024-06/DRAFT_NIAC_Addressing%20the%20Critical%20Shortage%20of%20Power%20Transformers%20to%20Ensure%20Reliability%20of%20the%20U.S.%20Grid_Report_06052024_508c.pdf):
80–210 weeks).

The curve is far shorter because damaged yards are bridged with rental plant: a
[GE Vernova TM2500](https://www.gevernova.com/gas-power/products/gas-turbines/tm2500) gives "power
on grid within 30 days of contract signature",
[Aggreko](https://www.aggreko.com/en-us/solutions/disaster-recovery/hurricane-solutions) runs a
hurricane rental line, and installing a transformer takes 3–4 weeks once it exists (DOE). The long
tail is for total yard loss with a new transformer or genset on the critical path. \(S_{\text{me}}\)
steps back to 1 at `T_me`, so repair restores on-site power when fuel and grid outage outlast it
(see [functional state](data-centre.md#functional-state)); when the grid
returns first, `T_me` has no effect.

**IT.** No source publishes a server replacement lead time. Base covers drying, inspection and
re-certification; span covers procurement in an allocation-constrained market. The only sourced
statements are Dell's
[FY2026 10-K](https://www.sec.gov/Archives/edgar/data/1571996/000157199626000008/dell-20260130.htm)
(server demand "outpaced supply") and its COO on memory-constrained supply and three- to five-year
customer agreements
([Supply Chain Dive, June 2026](https://www.supplychaindive.com/news/dell-hpe-server-supply-upended-by-memory-crunch/822273/)).
Circulating GPU lead times trace only to broker marketing and are not used; an AI-training site
that loses its fleet should be assumed slower than this curve.

## On-site power

*Table: on-site power and failure-threshold parameters; times in days, wind in kt, thresholds as damage ratios.*

| Parameter | Value | Source | Confidence |
|---|---|---|---|
| `switch_days` | 0.17 d (4 h) | Uptime TUI3026F | medium |
| `resupply_days` | 3.0 d | DOE Sandy/Maria fuel logistics | medium |
| `v_noresupply_kt` | 64 kt | judgement | low |
| `d_env_fail` | 0.30 | Hazus §8.1.8.2 | medium |
| `d_me_fail` | 0.45 | judgement | low |
| `d_it_fail` | 0.70 | judgement | low |

**`switch_days`** is IT service recovery after a power event, not electrical transfer, which takes
seconds (Equinix's [FY2000 10-K405](https://www.sec.gov/Archives/edgar/data/1101239/000101287001001327/0001012870-01-001327.txt):
15 minutes of UPS, generators online "in less than eight seconds"). Uptime white paper TUI3026F
(2008, 16 sites over up to 10 years): "the time for IT to recover from a typical outage such as
momentary power loss is 4 hours at sites of any Tier". For pure transfer use 0.0001 d.

**`resupply_days`** is extra running time a diesel site gains from deliveries, granted only below
`v_noresupply_kt`. Government fallback routes opened on day 3 after Sandy and day 8 after Maria
([DOE](https://www.energy.gov/sites/prod/files/2013/04/f0/Northeast%20Storm%20Comparison_FINAL_041513c.pdf);
see [fuel](#fuel-what-binds)). **`v_noresupply_kt`** = hurricane force, where debris, road
closures and terminal shutdowns reliably stop a tanker; no source reports days to resupply after
landfall. Barrier-island sites need 10–14 days; post-Maria Puerto Rico took months. DOE CESER
situation reports are the most tractable source to improve this. Pipeline gas (`gas_turbine`,
`mixed`) has unlimited autonomy.

**Failure thresholds** (functional loss is linear in damage up to the threshold):

- `d_env_fail = 0.30`: Hazus puts ~1 day of lost function at 6 % building loss (the roof-cover
  value). With `Q_env = 1 − min(1, DR_env / d_env_fail)`, 6 % gives `Q_env = 0.80`, consistent with
  roof-cover loss wetting part of one hall. The Ike fire-station survey argues for higher.
- `d_me_fail = 0.45`: the model has no cooling term, so M&E carries cooling failure too, and losing
  the cooling plant alone (25–35 % of yard value) stops the site. With a separate cooling component
  it should rise to ~0.6.
- `d_it_fail = 0.70`: network, storage and control-plane dependencies mean a site loses more
  service than servers.

### Tier defaults { #tier-defaults }

Fill blank `NatCatOnsitePowerType`, `NatCatOnsiteCapacityFrac` and `NatCatFuelHours` by
`NatCatTier`.

*Table: tier defaults; \(c_0\) as a share of IT load, fuel in hours.*

| Tier | Power type | \(c_0\) | Fuel hours | Runtime limited |
|---|---|---|---|---|
| I | diesel | 0.70 | 12 | yes |
| II | diesel | 1.00 | 24 | yes |
| III | diesel | 1.00 | 48 | no |
| IV | diesel | 1.00 | 72 | no |
| unknown | diesel | 0.90 | 36 | no |

Source: Uptime Institute, [*Tier Standard: Topology*](https://uptimeinstitute.com/resources/asset/tier-standard-topology).
Points from the primary standard:

- 12 hours of on-site fuel is required at every Tier (§2.1.1(b), §2.2.1(b), §2.3.1(c), §2.4.1(e),
  from 1 May 2010); at Tier III/IV it must hold with a fuel component out of service
  ([Uptime Journal](https://journal.uptimeinstitute.com/fuel-system-design-reliability/)). "72
  hours for Tier III" is ANSI/TIA-942-B Annex F (Rated-1 belly tank at 80 %, Rated-2 24 h, Rated-3
  72 h, Rated-4 96 h; paywalled, well-corroborated secondary), not Uptime. No US federal fuel
  requirement exists.
- Uptime never says "2N": Table 1 gives N, N+1, N+1 and "N after any failure".
- The 99.671–99.995 % availabilities come from TUI 705 (Turner & Brill, 2001), a top-decile
  benchmark, and were removed from the standard in 2009
  ([Uptime Journal](https://journal.uptimeinstitute.com/explaining-uptime-institutes-tier-classification-system/)).

Fuel hours reflect market practice above the 12-hour minimum:

*Table: stated fuel autonomy in public filings and trade press; hours as quoted.*

| Source | Fuel autonomy |
|---|---|
| Equinix 10-K405 FY2000 | "a minimum of 48 hours" |
| [Digi Power X 8-K ex. 10.1 (2026)](https://www.sec.gov/Archives/edgar/data/1854368/000121390026053566/ea028958501ex10-1.htm) | "not less than forty-eight (48) hours" |
| [Endurance International 10-Q ex. 10.11 (2016)](https://www.sec.gov/Archives/edgar/data/1237746/000119312516583991/d164126dex1011.htm) | "at least 24 hours" (2N UPS, N+1 generator) |
| [Constant Contact 10-K ex. 10.41 (2011)](https://www.sec.gov/Archives/edgar/data/1405277/000095012311023683/b84112exv10w41.htm) | "at least 24 hours" |
| AWS Manassas VA (trade press) | "up to 96 hours" |
| Digital Realty Erskine Park | 80,000 L, "minimum of 24 hours at full load" |

Tier I is \(c_0\) = 0.70 because the current standard makes a generator mandatory at every Tier; an
enterprise server room with no standby plant should use power type `none`. Uptime's derating to
90 % of N at Tier III/IV is a redundancy margin, so \(c_0\) stays 1.00 for Tiers II–IV. `unknown`
sits between II and III, where most colocation stock is. `Runtime limited` records §2.5.2
("Engine generators that have a limit on consecutive hours of operation at 'N' demand are
appropriate for Tier I or II"); it is documentation only and the model does not use it.

## Mobile and temporary gas turbines

Sites bridging to grid capacity with trailer-mounted turbines should not use `DC_me_yard`
unmodified. Recommended (not shipped): \(v_{50}\) 97 kt, scale 0.90, threshold 40 kt, \(k\) 0.075.
Fuel is unlimited (pipeline gas) but gated on the pipeline.

No manufacturer publishes a wind rating, tie-down specification or anchorage requirement for
trailer-mounted turbines: the [GE Vernova TM2500](https://www.gevernova.com/gas-power/products/gas-turbines/tm2500)
(34.5 MW, two trailers, ~14 days install) and
[PROENERGY PE6000](https://www.proenergyservices.com/solutions/manufactured-equipment/pe6000/)
(50.2 MW, CF6-80C2 aero cores) pages carry none,
[IEEE C37.121](https://standards.ieee.org/ieee/C37.121/10133/) excludes mobile unit substations, and
no Aggreko or APR Energy rating was found. Permanent enclosures at the same sites carry Miami-Dade
ratings of 165–195 mph. Mobile packages are more exposed (flat-sided trailers, containerised
balance of plant, exposed inlets and stacks, temporary cabling), can be displaced whole (higher
asymptote) and have unanchored ancillaries that fail first (lower onset).

The reference case is xAI Colossus, Memphis: 15 permitted Solar SMT-130 units (247.2 MW), up to 35
observed on site in April 2025, on pipeline gas; Colossus 2 at Southaven MS had a temporary fleet of
up to 69 units in 2026 (sources:
[Global Energy Monitor](https://www.gem.wiki/Colossus_1_power_station),
[SELC](https://www.selc.org/news/inside-memphis-fight-against-xai/),
[SemiAnalysis](https://semianalysis.com/2025/09/16/xais-colossus-2-first-gigawatt-datacenter/);
confidence medium). Similar bridge fleets serve Crusoe/Lancium at Abilene TX (~360.5 MW) and
[Solaris Energy Infrastructure](https://www.sec.gov/Archives/edgar/data/1697500/000119312525110725/d806977d424b5.htm)
(~600 MW). Large-frame behind-the-meter plants (Chevron/GE Vernova West Texas, Homer City PA) are
permanent and should use a permanent-plant curve. None of these sites sees first-order hurricane
wind, so the class matters as a template rather than a current loss driver.

**Outdoor-equipment wind design.** ASCE 7-22 Chapter 29 sets rooftop equipment lateral
\(GC_r = 1.9\) and uplift 1.5 (reducing to 1.0 with area), requires both at any building height
since 7-16, and gives screens no shielding credit. The Florida HVHZ (FBC §1620.6) uses lateral
\(GC_f = 3.1\), 63 % higher, with a 175 mph Risk Category II design gust and a Notice of Acceptance
for every exterior component. This is the strongest case for a jurisdiction modifier on
`DC_me_yard`. [FEMA's Hurricane Michael advisory FL-RA1](https://www.fema.gov/sites/default/files/2020-07/retrofitting-buildings-wind-resistance_hurricane-michael_florida.pdf)
records blown-off screens and ductwork and notes that modest rooftop damage leads to costly water
infiltration. Fuel tanks are a flood issue:
[ASCE 24 requires resistance to 1.5 × the flood load on an empty tank](https://basc.pnnl.gov/resource-guides/fuel-tanks-anchored-disaster-resistance).

## Year-built modifier

Multiplicative factors on the base (all-vintage mean) damage ratio, from Hazus `huDamLossFun`:
the mean building loss ratio over the configurations matching each code era, divided by the
all-configuration mean. Code eras follow Technical Manual §9.4 and Table 9-21: Florida is SBC before
1995 (SFBC in Miami-Dade and Broward), FBC 2001 from 2002, and FBC(R) 2004 onward maps to ASCE 7-02
and IBC/IRC 2003. `YearBuilt` 0 or missing gets 1.0.

### RES

*Table: RES year-built factors (dimensionless) by code era.*

| Era | Factor (vs base) | vs post-2002 | Raw Hazus, vs post-2002 |
|---|---|---|---|
| pre-1995 | 1.45 | 4.1 | 6.4 |
| 1995–2001 | 1.00 | 2.9 | 4.3 |
| post-2002 | 0.35 | 1.0 | 1.0 |

Bundles: pre-1995 = 6d deck nails, toe-nailed roof-to-wall, no secondary water resistance, no
opening protection; 1995–2001 = 8d nails, straps, no SWR, no shutters; post-2002 = 8d nails,
straps, SWR, shutters. Ratios at 80, 90, 100 and 110 kt, combined as a geometric mean.

The raw Hazus era effect is 6.4, peaking at 8.5× near 100 kt, because opening protection dominates
Hazus and the bundles switch it cleanly. The shipped values damp it by about a third: real cohorts
are mixtures; the base curve is already the all-configuration mean; and claims-based Florida
Building Code studies report factors of 2–4 rather than 6–8. The last reason is uncited: the
intended sources (Simmons, Czajkowski & Done (2018), *Economic effectiveness of implementing a
statewide building code: the case of Florida*; Czajkowski & Simmons (2014)) were not retrieved, so
the damping is editorial judgement. The raw values are preserved in the research YAML under
`hazus_raw_relative_to_post_2002`.

A scalar cannot carry the wind dependence: the pre-1995 factor is 1.37 at 80 kt, 1.58 at 90, 1.57 at
100 and 1.40 at 110.

### COM

*Table: COM year-built factors (dimensionless) by code era.*

| Era | Factor (vs base) | vs post-2002 |
|---|---|---|
| pre-2002 | 1.40 | 2.5 |
| post-2002 | 0.55 | 1.0 |

Split on the Hazus shutters attribute (raw 1.56 / 0.44, damped as for RES). The pre-2000 legacy
codes (SBC, BOCA, UBC, CABO) have no wind-borne-debris region and so no opening-protection
requirement; the I-Codes require shutters throughout it (§9.4). A check on the roof-deck
attribute alone gives a pre/post ratio of 3.8 at 80 kt falling to 2.1 at 120 kt, bracketing 2.5.

### IND

*Table: IND year-built factors (dimensionless) by deck-quality proxy.*

| Era (NatCat proxy) | Hazus attribute | Factor (vs base) |
|---|---|---|
| 1–2001 | poor metal roof deck quality | 1.24 |
| 2002 onward | good metal roof deck quality | 0.91 |

Raw Hazus, undamped. Deck design pressure (rd100 vs rd110) makes almost no difference for SPMB
(0.91 vs 0.92); deck quality dominates. Metal buildings follow a manufacturer's standard rather
than the local code era, so there is no real year-built signal; mapping deck quality onto 2002 is
a NatCat proxy (version `0.5-low-confidence`). Key it on an inspected deck-quality field once one
exists.

### DC

No year-built modifier applies to `DC_envelope` or `DC_me_yard`. The envelope curve already assumes
the hardened attributes a post-2002 code would deliver, so an era factor would double-count. The
meaningful vintage signal is the ASCE 7 edition and Risk Category the M&E was designed to, and
whether the site is in the Florida HVHZ: a jurisdiction key, not a year key.

## Case evidence

What happened to data centres, colocation sites, telecom central offices (COs) and large server
rooms in past US and Caribbean hurricanes.

### Case table

*Table: documented hurricane outcomes at data centres, COs and server rooms; winds as reported (kt or mph, sustained or gust as stated), durations as reported.*

| Event | Facility | Documented local wind | Outcome | Duration | Source |
|---|---|---|---|---|---|
| Katrina 2005 | Intercosmos / DirectNIC, 650 Poydras St, New Orleans (floors 9–10) | KNEW 60 kt sust / 75 kt gust (power failed before peak) | **Stayed up.** Generator + 1,500 gal tank upstairs; broken windows and water ingress on floor 10; 2 of 3 carriers failed. Staff pushed 18 × 55-gal diesel drums up a garage ramp | Weeks on generator | [Linux Journal](https://www.linuxjournal.com/article/8606) · [NWS](https://www.weather.gov/lix/psh_katrina) |
| Katrina 2005 | BellSouth COs, LA/MS | as above | 131 affected, 19 destroyed or heavily damaged (187,000 lines), all surge/flood sites; 112 on generators on 1 Sep | Hours to weeks; ~$400–600M | [thecentraloffice.com](https://www.thecentraloffice.com/katrina/katrina.htm) · [Network World](https://www.networkworld.com/article/2305754/rewiring-new-orleans.html) |
| Katrina 2005 | Gulf Coast networks | — | >60 % still down 3 weeks after landfall | 3+ weeks | [PMC1550804](https://pmc.ncbi.nlm.nih.gov/articles/PMC1550804/) |
| Wilma 2005 | Terremark NAP of the Americas, Miami | 5.9M customers out regionally | **No interruption.** 32 ft ASL, 7-inch reinforced concrete panels, stated Cat 5 design | None | [DCK](https://www.datacenterknowledge.com/build-design/terremark-nap-weathers-wilma) |
| Sandy 2012 | Peer 1, 75 Broad St, Manhattan | JFK gust 79 mph; Battery storm tide 13.7 ft (a surge event) | **Stayed up.** Basements flooded, fuel pumps and 20,000-gal bulk tank lost; generator on a gravity-fed day tank fed by a bucket brigade up 17 flights at ~40 gal/h | >54 h of carrying fuel; zero downtime | [TechCrunch](https://techcrunch.com/2012/11/01/squarespace-fog-creek-peer1-kept-ny-data-center-alive-by-carrying-fuel-buckets-to-the-17th-floor-in-the-dark/) · [Computerworld](https://www.computerworld.com/article/1412124/huge-customer-effort-keeps-flooded-nyc-data-center-running.html) |
| Sandy 2012 | Internap, 75 Broad St | as above | **Down.** Fuel pumps and generator tank compromised | ≈11.5 h | [DCK](https://www.datacenterknowledge.com/business/new-york-data-centers-battle-back-from-storm-damage) |
| Sandy 2012 | Datagram, 33 Whitehall St | as above | **Down, worst of the storm.** ~5 ft of water in both basements (tanks, pumps, switchgear); salt water forced full electrical inspection | ~4–5 days; restored on a 2 MW truck-mounted generator | [DCK](https://www.datacenterknowledge.com/security-and-risk-management/after-sandy-datagram-recovers-from-apocalyptic-flood) |
| Sandy 2012 | Atlantic Metro, 121 Varick St / 325 Hudson St | as above | **Down.** Generator room flooded, genset unsalvageable, ATS damaged / fuel pump then generator failed | Day 4 temp. generator / ~2–3 days | as above |
| Sandy 2012 | Equinix / Internap / Zayo, 111 8th Ave | as above | **Partial.** Rooftop fuel pumps failed to deliver; Equinix generator failed; Zayo cooling above 100 °F | Equinix 1 h 15 min | [DCK](https://www.datacenterknowledge.com/business/in-sandy-s-aftermath-epic-challenges-for-data-centers) |
| Sandy 2012 | Verizon, 140 West St | as above | Cable vault flooded (~1M gal salt water); generators, fuel pumps, copper destroyed | Days, up to 2 weeks | [DCK](https://www.datacenterknowledge.com/cables/after-sandy-verizon-confronts-catastrophic-failure-at-ny-cable-vault) |
| Sandy 2012 | Con Edison 14th St substation | as above | Flooded and exploded ~21:00 on 29 Oct; 200,000–230,000 customers dark, forcing Manhattan DCs onto generators | 2–4 days, up to a week | [Utility Dive](https://www.utilitydive.com/news/con-ed-substation-experiences-explosion-manhattan-power-restoration-could/68159/) |
| Sandy 2012 | Telehouse, CoreSite, Telx, DuPont Fabros NJ1, Sabey | as above | **Stayed up**, clean transfer to generator | 3–7 days on generator | [DCK](https://www.datacenterknowledge.com/business/massive-flooding-damages-several-nyc-data-centers) |
| Sandy 2012 | SunGard, Carlstadt NJ | Levee break, 11 ft above flood stage | **No power loss.** Re-routed 7,500-gal trucks to hold 40,000 gal | None | [InformationWeek](https://www.informationweek.com/cyber-resilience/hurricane-sandy-disaster-recovery-improv-tales) |
| Harvey 2017 | Houston colos (Equinix, CyrusOne, Data Foundry, Digital Realty, Skybox, Stream, Netrality) | TS-force; rainfall/flood peril | **No outages**; utility power held throughout; no water intrusion. Failure mode was road access. Netrality held 70,000 gal ≈ 7 days | Multi-day shelter-in-place | [Data Center Frontier](https://datacenterfrontier.com/how-houstons-data-centers-weathered-the-storm/) · [DCK](https://www.datacenterknowledge.com/uptime/four-providers-houston-data-centers-online-but-access-roads-flooded) |
| Irma 2017 | Equinix MI1, Miami | Opa Locka 56 kt sust / 74 kt gust; Government Cut 65 kt sust | **No downtime.** N+1 DRUPS and generators | None | [DCK](https://www.datacenterknowledge.com/manage/irma-heads-florida-one-miami-data-center-especially-critical) · [NHC TCR](https://www.nhc.noaa.gov/data/tcr/AL112017_Irma.pdf) |
| Irma 2017 | CoreSite Miami | as above | **100 % uptime on generator**; pre-positioned fuel trucks arrived; rooftop A/C mounts secured pre-storm | 5 days on generator | [CoreSite](https://www.coresite.com/blog/hurricane-irma-a-case-study-in-readiness) (its 185 mph wind claim is false) |
| Maria 2017 | Puerto Rico telecom | Landfall 135 kt; Yabucoa Harbour 70.8 kt sust / 98 kt gust | **Systemic collapse.** 95.2 % of cell sites out, 88.3 % at day 12, from power, fuel and backhaul loss, not towers. Generators ran up to 3 weeks; a 9-1-1 PSAP ran dry; diesel stolen | ~6 months; 4 % still out | [FCC](https://docs.fcc.gov/public/attachments/doc-353805a1.pdf) · [Wireless Estimator](https://wirelessestimator.com/articles/2017/puerto-ricos-horrendous-cell-site-outages-complicated-by-generatorfuel-theft-concerns/) |
| Maria 2017 | Claro COs, PR | as above | All 24 main COs structurally intact, on generator; constraints were fuel, theft, outside plant | Weeks | FCC hearing statement (medium) |
| Michael 2018 | Tyndall AFB, FL | NHC 121 kt peak gust | 276 buildings demolished, including the Network Control Center; damage mechanism undocumented, so not a DC shell failure | Multi-year rebuild to ≥165 mph | [NHC TCR](https://www.nhc.noaa.gov/data/tcr/AL142018_Michael.pdf) · [ENR](https://www.enr.com/articles/57199-five-years-after-cat-5-hurricane-hit-florida-afbs-5b-rebuild-focuses-on-resilience) |
| Michael 2018 | Panama City Police / EOC (best DC-shell proxy) | Est. 127 mph, Exp B; design 146 mph (RC IV) | **M&E destroyed below design wind.** Several of 13 rooftop HVAC units blew off their curbs, rupturing conductors and gas lines; water entry. Generator ran; air conditioning never restored | Temporary building Nov 2018 – Jun 2019; $1.8M | [FEMA P-2077](https://www.fema.gov/sites/default/files/documents/fema_mat-report_hurricane-michael_florida.pdf) §5.1.1 |
| Michael 2018 | Bay County EOC | No shell damage | "One transfer switch failed, and one generator failed causing about half the building to momentarily lose power." Lost municipal water and fibre | Momentary; comms out days | FEMA P-2077 §5.2.2.1 |
| Michael 2018 | Bay Medical tower (2010, RC IV) | Est. 130 mph; design 147 mph | Over half the single-ply membrane lost, plus rooftop equipment | — | FEMA P-2077 §5.2.5.1 |
| Michael 2018 | Jackson Hospital, Marianna | Est. 115 mph | Minor rooftop damage; evacuated because municipal water failed | — | FEMA P-2077 §5.2.5.3 |
| Michael 2018 | Panhandle telecom | as above | 1,357 cell sites out; root cause backhaul (Uniti ≥33 fibre cuts). FCC report never mentions "data center", "roof" or "structural" | >1 week | [FCC DOC-357387A1](https://docs.fcc.gov/public/attachments/DOC-357387A1.pdf) |
| Laura 2020 | Calcasieu Parish LA | 130 kt landfall; Lake Charles 101 mph sust / 137 mph gust | 140 of 185 cell sites out: 71 transport, 53 power, 8 (4.3 %) physical. Statewide day 1: 20 of 707 (2.8 %) physical | State 5.5 % out by day 4 | [Wireless Estimator](https://wirelessestimator.com/articles/2020/laura-thrashes-louisianas-broadcasters-and-mobile-networks/) |
| Ida 2021 | New Orleans grid | KNEW 57 kt sust / 75 kt gust (Cat 1 equivalent) | All 8 transmission lines into the city failed; 216 substations, 2,438 poles damaged | No ETR for 3 days | [NWS](https://www.weather.gov/lix/pshhurricaneida) · [Utility Dive](https://www.utilitydive.com/news/transmission-tower-destroyed-by-ida-likely-to-complicate-power-restoration/605826/) |
| Ida 2021 | Venyu Baton Rouge; EdgeConneX Slidell | — | **Stayed up on generator**; Venyu had a dedicated out-of-state fuel truck | >48 h; ~2 days | [Data Center Frontier](https://www.datacenterfrontier.com/colocation/article/11427982/louisiana-data-centers-rely-on-generators-in-wake-of-hurricane-ida) |
| Ida 2021 | New Orleans City Hall data centre | — | Caught fire; city email and websites down | Short | as above |
| Ian 2022 | SW Florida | Cape Coral 108 mph sust / 140 mph gust; 135 kt landfall | 50 % of Florida cell sites down at peak; one physical tower failure in Lee County; power outages outnumbered transport | 50 % → 28 % in 4 days | [Wireless Estimator](https://wirelessestimator.com/articles/2022/ians-florida-cell-site-outages-still-critical-in-some-counties-with-a-28-average-as-deaths-continue-to-mount/) |
| Ian 2022 | Florida colos (Lumen, Flexential, Cyxtera, Cologix, Skylink, DataSite) | as above | No post-event outage report found (a negative) | — | [Data Center Frontier](https://www.datacenterfrontier.com/featured/article/11436945/florida-data-centers-brace-for-powerful-hurricane-ian) |
| Beryl 2024 | Lumen, Houston | not verified | Partial disruption on generators; >1,335 cell sites down, mostly power | — | DCD (medium) |
| Helene 2024 | NOAA NCEI, Asheville NC | Rainfall/flood | Lost cooling when municipal water failed; "We will have some data loss" | No ingest as of day 15 | [WUNC](https://www.wunc.org/environment/2024-10-11/climate-data-center-asheville-helene-damage) · [Kentik](https://www.kentik.com/blog/hurricane-helene-devastates-network-connectivity-in-parts-of-the-south/) |
| Helene 2024 | Asheville ERC data centre | as above | Hall at 100 °F, ~4 h from shutdown; fire trucks delivered water every 8 hours | 3 weeks | [Asheville Watchdog](https://avlwatchdog.org/helene-created-an-unprecedented-communications-blackout-a-year-later-vulnerabilities-remain/) |
| Helene 2024 | Western NC networks | as above | >1,700 miles of fibre destroyed; ~$100M damage | Cell sites ~day 21 | as above |
| Milton 2024 | Flexential Tampa, Jacksonville, Fort Lauderdale | Cat 3 landfall; 3.4M out | **Fully operational** | None | [TechTarget](https://www.techtarget.com/searchDataCenter/news/366613474/Data-center-providers-design-for-severe-weather-surge) |

### What the evidence establishes

- **No purpose-built data centre is documented as losing its shell to hurricane wind** in twenty
  years and a dozen storms. FEMA P-2077 (the 314-page Michael MAT) never mentions "data center";
  Katrina's lost COs were all surge/flood sites. This is a negative within reachable sources
  (Dorian, the Laura building stock and the Ian MAT were not reviewed), and the strongest support
  for the low `DC_envelope` curve.
- **Physical damage is a small share of outages** even at Cat 4: 2.8 % statewide and 4.3 % in the
  eyewall parish for Laura's cell sites.
- **Failure modes, by frequency:** (1) surge reaching basement fuel pumps, tanks and switchgear
  (every Manhattan Sandy casualty); (2) multi-day utility loss forcing long generator runs (Irma
  5 days, Sandy 3–7, Maria weeks), the dominant BI driver; (3) fuel resupply; (4) loss of municipal
  cooling water; (5) rooftop plant leaving its curbs at 120–130 mph, below design wind, seen at
  hospitals and EOCs but not yet at a data centre.

The resulting position: the shell is very strong; rooftop condensers and dry coolers are the weak
element (onset ~105–110 mph gust, clear failures by 127 mph); and the loss is driven by a
duration-and-logistics chain (grid, generator mission reliability, usable fuel, resupply access)
more than by a wind damage ratio.

### Generator reliability

Not in the model. Recommended: multiply \(S_{\text{me}}\) by
\(P_{\text{run}}(t) = p_{\text{start}} \, e^{-\lambda \cdot 24t}\) (\(t\) in days),
\(p_{\text{start}} = 0.97\), \(\lambda = 2.5 \times 10^{-3}\) /h, between the two published rate sets:

*Table: generator survival \(p_{\text{start}} e^{-\lambda t}\) including fail-to-start, at 24, 72 and 168 h; fail to start per demand, fail to run per hour, survival in %.*

| Rate set | Fail to start | Fail to run | 24 h | 72 h | 168 h |
|---|---|---|---|---|---|
| NRC/INL nuclear EDGs ([INL/RPT-23-73954](https://nrcoe.inl.gov/publicdocs/CompPerf/edg-2022.pdf), 242 units) | 2.22e-3 | 1.18e-3 /h | 97.0 % | 91.7 % | 81.8 % |
| IEEE 493-2007 Table 10-6 (commercial standby) | 1.35e-2 | 5.36e-3 /h | 86.7 % | 67.1 % | 40.1 % |
| Adopted | 0.03 | 2.5e-3 /h | 91.4 % | 81.0 % | 63.7 % |

Field evidence is worse: 28 of 69 hospitals (≈41 %) that lost utility power in Sandy found backup
generators "not a reliable power source"
([HHS OIG OEI-06-13-00260](https://oig.hhs.gov/oei/reports/oei-06-13-00260.pdf)), a system-level
upper bound. Transfer switches fail nearly as often and are also not modelled: Uptime's operator
surveys (2023–2026) attribute power-related outages to UPS 39–42 %, transfer switch 34–36 %,
generator 27–28 %.

### Fuel: what binds { #fuel-what-binds }

Nameplate is not usable fuel: Uptime's example turns "48 hours" in two 24-hour tanks into 24 hours
of concurrently maintainable fuel, and in a flood autonomy falls to the day tank (about five hours
at 75 Broad Street). After Sandy, 40 of 53 New York Harbor terminals were in flooded areas and
diesel outflow was 55 % of normal nine days on; the Heating Oil Reserve release and Jones Act waiver
came on day 3 (Maria: day 8; Irma: before landfall).

The binding constraint is usually the last hundred metres, not regional supply (CoreSite, Venyu,
75 Broad Street). Documented mechanisms: submerged basement transfer pumps (the most common), fuel
pumps not on backup power, water and biodiesel contamination
([Uptime](https://journal.uptimeinstitute.com/reconsider-your-diesel-supply/): B100 absorbs 15–25×
more water than low-sulphur diesel), day-tank overheating, theft, and one vendor contracted to many
sites.

### Cooling water

Losing municipal water stops a water-cooled or evaporative site with power and shell intact
(Asheville ERC, NCEI, Jackson Hospital). ANSI/TIA-942-B sets make-up water storage equal to fuel
duration (24 / 72 / 96 h for Rated-2/3/4); a water term should key on it. Today the mode is absorbed
into `d_me_fail`.

### Uptime outage statistics

Uptime's root-cause taxonomy has no weather category; weather appears only under network outages
(7 % in 2023, 5 % in 2026), and grid failure that defeats a generator is booked as power. Power was
the root cause of 45 % of the latest impactful outages in 2025. No mean duration is published; in the
2025 public tracker, 28 of 122 incidents exceeded 48 h. In the 2020 climate survey, 45 % of
respondents had an extreme-weather threat and 8.8 % an outage from one
([Uptime](https://journal.uptimeinstitute.com/extreme-weather-affects-nearly-half-of-data-centers/);
[2026 Annual Outage Analysis](https://datacenter.uptimeinstitute.com/rs/711-RIA-145/images/2026.AnnualOutageAnalysis.pdf)).
Uptime's 2001 paper puts "95 % of all site infrastructure failures" between the UPS and the load:
this peril model covers a small slice of real downtime.

### Operator design-wind claims

Vendor-stated and unverified: Data Foundry Houston 185 mph; TRG Houston "over 185 mph"; Skybox
Houston roof 190 mph; Equinix MI1 "Category 5" with no mph. CoreSite's claim of 185 mph sustained
winds in Miami during Irma is contradicted by the NHC. No operator states an ASCE 7 Risk Category;
assume II, not III/IV.

## Limitations

- **Not modelled:** storm surge and flood (every Manhattan casualty in Sandy), generator start and
  run reliability, transfer-switch failure, municipal make-up water for cooling, and the Tier I/II
  generator runtime limit.
- **Exposure convention:** Hazus curves assume open terrain; NatCat's wind is effectively marine.
  \(v_{50}\) may be about 15 % low.
- **Placeholders:** the shell/M&E value split and the `DC_me_yard` tier modifier have no source.
- **Uncited:** the damping of the RES and COM year-built factors.
- **Grid:** site wind stands in for the regional network outage; recommended utility-type
  multipliers are not applied.
- **Single-scalar cv** ignores its strong wind dependence for RES, COM and IND.

## Related pages

- [Curve library](curve-library.md): YAML schema, curve forms, fallback chain, secondary uncertainty
- [Data-centre model](data-centre.md): components, downtime model, worked site
- [Data-centre portfolios](../user-guide/data-centre-portfolio.md): building and running one
- [Calibration](calibration.md): how the `UNK` fallback curve was fitted (it does not touch these
  parameters)
- [Limitations & validation](limitations.md)
- [Notebook 06: curve-library playground](../notebooks/06_curve_library_playground.ipynb)
