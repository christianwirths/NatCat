# Data-centre vulnerability assumptions

This page documents where every number in the tropical-cyclone wind curve library for data
centres comes from, how it was derived, how much it should be trusted, and what evidence would
change it. It is the audit trail behind the [curve library](curve-library.md) and the
[data-centre model](data-centre.md); if you want to know what the model *does*, read those. This
page is why it does it.

The machine-readable form of the same content is `.scratch/research/curve_params.yaml`; unresolved
items are listed in `.scratch/research/open-questions.md`.

Research date: **17 September 2026**. All URLs accessed on that date.

---

## Executive summary

**What was used for what.** Everything that could be sourced was sourced from one of four
families, and the family tells you most of what you need to know about how much to trust it.

| Source family | What it produced | Confidence |
|---|---|---|
| **FEMA Hazus `huDamLossFun`**, read directly from the published table | All five wind curves, all four contents relations, the envelope restoration shape, `d_env_fail`, the year-built modifiers | **High** where the archetype is Hazus's own (RES, COM, IND); **medium** where a data-centre archetype had to be assembled from Hazus attributes |
| **Utility restoration releases and post-storm reports** (Entergy, FPL, LCEC, Florida PSC) | The grid-outage curve `T_grid` | **Medium** for `T_max` and `v50`, **low** for the slope `k` |
| **Primary standards and SEC filings** (Uptime Tier Standard, ANSI/TIA-942-B, operator 10-Ks and leases) | The tier defaults, `switch_days` | **Medium** |
| **Judgement, declared as such** | `DC_me_yard`, `DC_IT`, M&E and IT restoration, `d_me_fail`, `d_it_fail`, `v_noresupply`, the value split | **Low** to **placeholder** |

**Confidence by group, in one table.**

| Group | Confidence | One-line reason |
|---|---|---|
| RES / COM / IND building and contents curves | **High** | Direct least-squares fit to a FEMA-published table, cross-verified against a second published copy |
| `DC_envelope` curve | **Medium** | Hazus data is solid; the mapping from "data centre" to a Hazus attribute bundle is judgement |
| Grid outage `T_max`, `v50`, `threshold_kt` | **Medium** | Four-event convergence; two clean Hurricane Ida parish anchors; literature consensus on the 34 kt onset |
| Envelope restoration, `d_env_fail`, `switch_days`, tier defaults | **Medium** | Each traceable to one explicit statement in a primary source |
| Year-built modifiers | **Medium** | Hazus configuration bundles, but the damping factor applied to them is **uncited** |
| `DC_me_yard` curve, `DC_IT` relation | **Low** | Judgement anchored on a handful of observations of adjacent equipment |
| M&E and IT restoration, `d_me_fail`, `d_it_fail`, `v_noresupply`, grid `k` | **Low** | Judgement, or two data points |
| **Value split (shell vs M&E)** | **Placeholder** | No public source splits data-centre capex; the only unsourced group in the set |

**The three numbers most likely to be wrong.** Ranked by uncertainty **times** how much the loss
moves when they change — which is not the same as ranking by confidence alone.

1. **`DC_IT` contents relation, `a = 1.60` ([§4](#4-contents-from-building-damage)).** No claims
   data for wind damage to IT equipment exists in any source reached; this rests entirely on a
   mechanism argument and could be wrong by a factor of two in either direction. It drives
   coverage 3, which is usually the largest single property loss on a data-centre site.
2. **`DC_me_yard` wind curve, \(v_{50} = 112\) kt ([§3](#3-building-curves)).** The weakest curve
   in the library. Its six anchoring observations are of *rooftop HVAC at hospitals and EOCs*, not
   of a yard dominated by anchored, massive generators and switchgear, so it probably **over-states**
   yard damage. It drives coverage 2 and, through \(S_{\text{me}}\), the whole on-site power chain.
3. **Grid-outage slope `k = 0.047` /kt ([§6](#6-grid-outage-duration)).** Solved from exactly two
   points, and two other events (Laura at Calcasieu, Ian at Lee County) sit on opposite sides of
   the curve by a factor of two. It sets the shape of the single largest BI driver.

**And one that affects everything.** NatCat's hazard returns an unadjusted best-track wind —
effectively a *marine* exposure — while every Hazus-derived curve here is fitted against
*open-terrain* wind. If that reading is right, every \(v_{50}\) on this page should rise by
**10–14 %**. No adjustment has been made. See [§1](#1-intensity-measure-and-the-gust-conversion).

**What is not here at all.** Storm surge and flood (every documented Manhattan data-centre casualty
in Sandy), generator start and run reliability, transfer-switch failure, loss of municipal make-up
water for cooling, and the Tier I/II limit on consecutive generator running hours. Each is
evidenced in [§11](#11-case-evidence) and none of it is in the model.

!!! warning "Scope and status"
    These are research values, not calibrated model parameters. There are no OED-native
    data-centre calibration cases. Read losses from this parameter set as **indicative**: compare
    data-centre portfolios with each other rather than reading absolute numbers off them.

---

## Contents

| § | Section | What it settles |
|---|---|---|
| 1 | [Intensity measure and the gust conversion](#1-intensity-measure-and-the-gust-conversion) | What "120 kt" means, and the unresolved terrain question |
| 2 | [Data source and how the numbers were extracted](#2-data-source-and-how-the-numbers-were-extracted) | Which Hazus table, and how it was verified |
| 3 | [Building curves](#3-building-curves) | The five wind curves and their cv values |
| 4 | [Contents from building damage](#4-contents-from-building-damage) | The four contents relations, including `DC_IT` |
| 5 | [Value split between shell and M&E plant](#5-value-split-between-shell-and-me-plant) | The one remaining placeholder |
| 6 | [Grid outage duration](#6-grid-outage-duration) | `T_grid`: the dominant BI driver |
| 7 | [Restoration times](#7-restoration-times) | How long each component takes to come back |
| 8 | [On-site power](#8-on-site-power) | Transfer, fuel, resupply, failure thresholds, tier defaults |
| 9 | [Mobile and temporary gas turbines](#9-mobile-and-temporary-gas-turbines) | A class with no published wind rating at all |
| 10 | [Year-built modifier](#10-year-built-modifier) | Code-era factors, and why data centres get none |
| 11 | [Case evidence](#11-case-evidence) | What actually happened, storm by storm |
| 12 | [Summary of confidence](#12-summary-of-confidence) | The full confidence table |

!!! tip "How to read a section"
    Each parameter is written up in the same order: **analogue** (what real thing stands in for the
    one being modelled), **source** (where the numbers came from), **derivation** (how they were
    got out of the source), **number used**, **confidence**, and **what would change it**. Long
    derivations, evidence tables and cross-checks are folded into collapsible blocks so the page
    scans — click any `Derivation` or `Evidence` heading to open it. Nothing has been cut.

---

## 1. Intensity measure and the gust conversion

**Model intensity:** 1-minute sustained wind at 10 m, in knots.

**Hazus intensity:** peak 3-second gust at 10 m in **open terrain** (z0 = 0.03 m). The Hazus 7.0
Hurricane Model Technical Manual states this explicitly in §4.1.2.2: "All measured gust wind
speeds have been adjusted to be representative of 3-second gust speeds at the height of 10
meters, in either open terrain (z0 = 0.03 meters) or marine conditions", and in §4.1.3: "In
Hazus, all damage and loss functions are given as a function of peak gust wind speed, not the
one-minute wind speed."

**Conversion used:**

```
v_1min_kt = v_gust3s_mph / (1.15078 × 1.23) = v_gust3s_mph / 1.4155
```

??? note "Derivation: where the 1.23 gust factor comes from"

    - 1.15078 mph per knot.
    - **1.23** is the 3-second-gust / 1-minute-sustained ratio at 10 m in open terrain. Hazus derives
      both gust and 1-minute winds from the hourly mean using the ESDU gust-factor model, and cites
      [Vickery & Skerlj (2005), *Hurricane gust factors revisited*, J. Struct. Eng.
      131(5):825–832](https://ascelibrary.org/doi/10.1061/%28ASCE%290733-9445%282005%29131%3A5%28825%29)
      as the validation of that model in hurricanes. Hazus itself quotes an ESDU hourly-mean →
      3-second-gust factor of **1.57 at 4 m** in open terrain (§5.1); at 10 m the ESDU/Durst value is
      ≈1.52, and the 1-minute/hourly ratio is ≈1.24, giving 1.52 / 1.24 = **1.23**.

**Confidence:** high for the factor itself, **medium** for its applicability, because the
exposure convention of NatCat's own hazard is unresolved (see `.scratch/research/open-questions.md`
§1). If the model wind is a *marine*-exposure 1-minute wind rather than an over-land open-terrain
one, every `v50` below should rise by roughly 10–14 %.

**What would change it:** retrieving **Harper, Kepert & Ginger (2010), WMO/TD-No. 1555,
*Guidelines for Converting Between Various Wind Averaging Periods in Tropical Cyclone
Conditions*** and quoting its recommended table verbatim. The published TC literature bracket for
this factor is 1.20–1.29; a ±4 % error moves every `v50` by ±4–5 kt.

??? note "Terrain: why z0 differs by model class"

    Hazus tabulates its damage functions against the **open-terrain** gust while carrying the site
    roughness as a separate *building attribute* (TERRAINID 1–5 = z0 of 0.03 / 0.15 / 0.35 / 0.70 /
    1.00 m). NatCat's hazard has no roughness correction, so the roughness must live inside the
    curve. Chosen:

    | Class | z0 | Rationale |
    |---|---|---|
    | RES, COM | 0.35 m | Hazus's own "typical suburban terrain" |
    | IND, DC_envelope, DC_me_yard | 0.15 m | light suburban / open industrial park |

    Hazus notes (§4.1.3) that moving from z0 = 0.03 to 0.35 m at 10 m reduces the peak gust by ~18 %
    and the 1-minute wind by ~25 %, so this is a material choice. Counter-intuitively Hazus gives
    *higher* damage at z0 = 0.15 than at z0 = 0.03 for the commercial and DC archetypes at high wind,
    because rougher terrain raises the gust factor and the wind-borne-debris missile count even as it
    lowers the mean speed. That is real Hazus behaviour, not an extraction artefact.

---

## 2. Data source and how the numbers were extracted

Two primary sources, used together:

1. **[FEMA Hazus 7.0 Hurricane Model Technical Manual (June
   2025)](https://www.fema.gov/sites/default/files/documents/fema_rsl_hazus-7-hutm_06272025_0.pdf)**
   — 700 pages, read in full text. Supplies the wind-speed definition (§4.1.2.2), the gust
   factors (§4.1, §5.1), the contents loss model (§8.1.7.3), the loss-of-use and
   business-interruption model (§8.1.4.3, §8.1.8), and the building-code history (§9.4,
   Table 9-21).
2. **The Hazus hurricane damage-and-loss database table `huDamLossFun`**, obtained as a
   machine-readable copy from
   [NHERI-SimCenter's Damage and Loss Model
   Library](https://github.com/NHERI-SimCenter/DamageAndLossModelLibrary/tree/main/data_sources/hurricane/building/portfolio/Hazus%20v5.1%20coupled/input_files).
   228,420 rows × 41 wind speeds: for every Hazus wind building type (`wbID`), every terrain
   roughness (`TERRAINID`), and every function index (`DamLossDescID`), the value of that
   function at 3-second peak gusts of 50–250 mph in 5 mph steps.

??? note "Derivation: how huDamLossFun was read and verified"

    `DamLossDescID` semantics were established from the technical manual and from the SimCenter
    generator script that consumes the table:

    | ID | Meaning |
    |---|---|
    | 1–4 | P(damage state ≥ DS1…DS4) |
    | **5** | **building loss ratio** |
    | **6** | **contents loss ratio** |
    | **7** | **loss of use / recovery time, in days** |
    | 8, 9 | debris tonnage (brick/wood/other; concrete/steel) |

    ID 5 was verified digit-for-digit against the independently published
    [`Hazus v5.1 original/loss_repair.csv`](https://github.com/NHERI-SimCenter/DamageAndLossModelLibrary/tree/main/src/dlml/data/hurricane/building/portfolio/Hazus%20v5.1%20original)
    `-Cost` loss functions. ID 7 is confirmed as days by §8.1.4.3, which states that the loss-of-use
    ladder is built from the Hazus Earthquake Model recovery times of **0, 5, 120, 360 and 720 days**
    mapped onto building loss ratios of 0, 2, 10, 50 and 100 %.

    **Version note.** The numeric extract is the Hazus v5.1 hurricane database. FEMA's 6.1 and 7.0
    releases did not revise the CONUS hurricane wind damage functions — 6.1 added the US Caribbean
    territories and 7.0 re-issued the manual — so the extract is treated as current for CONUS.

**Method.** For each model class, the mean building loss ratio was taken across the relevant
Hazus wind building configurations at the chosen terrain, converted to 1-minute knots, and a
logistic `scale / (1 + exp(-k(v − v50)))` fitted by least squares over 35–150 kt. The threshold
was read off at the wind where the Hazus loss ratio first exceeds 0.1 %, rounded down.

---

## 3. Building curves

| Class | threshold | v50 | k | scale | cv | confidence |
|---|---|---|---|---|---|---|
| RES | 45 kt | 106.0 | 0.097 | 0.967 | 0.70 | high |
| COM | 55 kt | 114.6 | 0.078 | 0.767 | 0.80 | high |
| IND | 50 kt | 102.1 | 0.088 | 0.863 | 0.85 | high |
| DC_envelope | 55 kt | 121.9 | 0.082 | 0.672 | 0.50 | medium |
| DC_me_yard | 45 kt | 112.0 | 0.075 | 0.750 | 0.60 | **low** |

??? note "Fit quality against the Hazus tables"

    Fit quality against the Hazus tables (mean damage ratio):

    | Class | 60 kt | 80 kt | 100 kt | 120 kt | 140 kt |
    |---|---|---|---|---|---|
    | RES — Hazus | 0.005 | 0.057 | 0.360 | 0.750 | 0.939 |
    | RES — fitted | 0.011 | 0.072 | 0.347 | 0.770 | 0.933 |
    | COM — Hazus | 0.000 | 0.026 | 0.204 | 0.436 | 0.684 |
    | COM — fitted | 0.011 | 0.048 | 0.186 | 0.463 | 0.674 |
    | IND — Hazus | 0.002 | 0.087 | 0.422 | 0.676 | 0.856 |
    | IND — fitted | 0.021 | 0.108 | 0.393 | 0.716 | 0.834 |
    | DC_envelope — Hazus | 0.001 | 0.016 | 0.104 | 0.286 | 0.562 |
    | DC_envelope — fitted | 0.004 | 0.021 | 0.096 | 0.310 | 0.548 |

    RMSE is 0.009–0.022 over 35–150 kt. The logistic form systematically over-states the low tail
    (the Hazus curves are flatter than a logistic below ~70 kt), which is what the `threshold`
    parameter is for.

### RES — light-frame residential

**Analogue:** Hazus **WSF1 + WSF2** (wood single-family, one storey and two-or-more storeys),
mean over all 560 Hazus wind building configurations, z0 = 0.35 m. All vintages.

**Why:** WSF is Hazus's most heavily validated hurricane class — the residential damage-to-loss
model was validated against claim folders from Erin, Opal, Bertha and Fran, with a mean prediction
error ratio of 0.83 (Technical Manual §8.1.5).

**Number used:** threshold 45 kt, \(v_{50}\) 106.0 kt, \(k\) 0.097, scale 0.967, cv 0.70.

**Confidence: high.** Direct read of a FEMA-published table, verified against a second published
copy.

**What would change it:** a different vintage mix (use the `year_built_modifier` instead), or
regional WBC weights — Hazus's own configuration weights vary by region and were substantially
revised for Hazus 6/7 using NSI year-built data and street-view review.

### COM — engineered commercial, low-rise

**Analogue:** Hazus **MECBL + CECBL + SECBL** (masonry / concrete / steel engineered commercial
building, low-rise 1–2 storeys), mean over all 240 configurations, z0 = 0.35 m.

**Why:** matches the plan's "engineered commercial, masonry/RC/steel mix".

**Number used:** threshold 55 kt, \(v_{50}\) 114.6 kt, \(k\) 0.078, scale 0.767, cv 0.80.

**Confidence: high** for what it is, but note that **only low-rise is included**. Hazus's mid-
and high-rise commercial curves are materially different and an urban colocation site in a
multi-tenant tower should not use this curve.

### IND — pre-engineered metal building / warehouse

**Analogue:** Hazus **SPMB S+M+L** (steel pre-engineered metal building), all 24 configurations,
z0 = 0.15 m.

**Alternative:** Hazus **MLRI** (masonry low-rise industrial / warehouse / factory) is somewhat
more vulnerable at the same terrain — v50 ≈ 95 kt, scale 0.91. If the portfolio is masonry
warehouse rather than metal building, shift `v50` down about 7 kt.

**Number used:** threshold 50 kt, \(v_{50}\) 102.1 kt, \(k\) 0.088, scale 0.863, cv 0.85.

**Confidence: high.**

### DC_envelope — the data-centre shell

**Hazus has no data-centre class.** The analogue chosen is a **50/50 blend** of:

- Hazus **CECBL** (concrete engineered commercial, low-rise) restricted to *low window area*
  (`walow`) and *opening protection* (`shtys`), and
- Hazus **SECBL** (steel engineered commercial, low-rise) restricted to `walow`, `shtys` and the
  **strongest roof deck** (`rd110`),

both at z0 = 0.15 m.

**Why this analogue.** Purpose-built US data centres are tilt-up or precast concrete, or heavy
steel frame; essentially windowless; with a concrete or heavy steel deck, a fully adhered or
mechanically attached membrane; and designed to Risk Category III/IV wind loads. In Hazus's
attribute vocabulary that is *low window area* + *opening protection* + *strongest available roof
deck*. Concrete-only is probably too optimistic, because many real shells have steel-deck roofs;
the all-configuration CECBL average is far too pessimistic, because it averages in unprotected
glazed buildings. Hence the blend.

**Sensitivity — this is the important part.** The single dominant attribute is opening
protection:

| Variant | MDR at 100 kt | MDR at 120 kt | MDR at 140 kt |
|---|---|---|---|
| CECBL `walow` `shtys` (all concrete) | 0.062 | 0.198 | 0.459 |
| **50/50 blend (adopted)** | **0.104** | **0.286** | **0.562** |
| SECBL `walow` `shtys` `rd110` (all steel) | 0.145 | 0.375 | 0.665 |
| CECBL, all configurations | 0.242 | — | — |
| CECBL `walow` **`shtno`** (no opening protection) | **0.327** | 0.532 | 0.746 |

Dropping opening protection multiplies the 100 kt damage ratio by **5**.

??? note "Cross-check against the Hazus essential-facility classes"

    **Cross-check against Hazus essential facilities.** Hazus's HUEF classes (hospital, school,
    police station, fire station, emergency operations centre) were fitted for comparison. They land
    close to the generic COM curve — HUEF.EO gives scale 0.84, k 0.078, v50 109 kt at z0 = 0.15 m —
    because the Hazus HUEF configuration sets include weak variants. They are *not* a better hardened
    analogue than the filtered CECBL/SECBL set, so they were not used.

**Number used:** threshold 55 kt, \(v_{50}\) 121.9 kt, \(k\) 0.082, scale 0.672, cv 0.50.

**Confidence: medium.** The Hazus data underneath is solid; the mapping from "data centre" to a
Hazus attribute bundle is an engineering judgement.

**What would change it:** a documented wind design basis for a real hyperscale or colocation
shell (ASCE 7 edition, Risk Category, roof deck uplift rating, membrane attachment), or a
post-storm structural assessment of an actual data centre. Neither was found.

### DC_me_yard — the outdoor M&E yard

Generators and enclosures, chillers and cooling towers, dry coolers, outdoor switchgear, fuel
tanks, and any packaged or trailer-mounted generation.

**This is the weakest curve in the library.** No fragility curve for a data-centre M&E yard exists
in any source reached. The value is interpolated:

??? note "Derivation: bounding the yard curve from below and above"

    - **Lower bound on capability:** Hazus **SPMB** (steel pre-engineered metal building) is the
      closest Hazus proxy for light-gauge metal enclosures and cowlings — v50 102 kt, scale 0.86.
    - **Upper bound on capability:** critical-facility outdoor equipment in the US is anchored to
      ASCE 7 Risk Category III/IV wind loads, and in the Florida HVHZ to Miami-Dade Notices of
      Acceptance. Permanent generator enclosures carry explicit ratings —
      [Rolls-Royce mtu 30–600 kW standby enclosures at **195
      mph**](https://www.mtu-solutions.com/na/en/pressreleases/2023/Rolls-Royce-receives-Miami-Dade-Acceptance-for-mtu-Generator-Set-Enclosures.html),
      tested to Level E missile impact (9 lb 2×4 at 80 ft/s), ±153 psf static and ±126 psf cyclical
      over 670 cycles; [Phoenix Products HVHZ enclosures at **165 mph sustained / 177 mph
      gust**](https://blog.ringpower.com/blog/phoenix-products-hvhz-generator-enclosures-receive-miami-dade-notice-of-acceptance-october-2011/),
      Miami-Dade NOA 09-1216.04.
    - **Why the asymptote is 0.75, not 1.0:** concrete pads, buried conduit, tank shells and the
      generator blocks themselves survive total-loss events.
    - **Why the threshold is low (45 kt):** fan cowlings, louvres, equipment screens, condenser coils
      and cable management fail well before the heavy plant does. FEMA's own diagnosis is blunt:
      *"Rooftop equipment is typically torn off in high winds because equipment anchorage to the roof
      is inadequate, the strength of the equipment is inadequate, or the equipment is
      corroded."*
      ([FEMA](https://www.fema.gov/node/are-there-any-wind-related-building-code-requirements-or-design-standards-pertaining))

**Assumed value composition of the yard** — generators + enclosures 35–45 %, cooling plant
25–35 %, switchgear + transformers 15–25 %, fuel storage 5–10 % — is **pure judgement** and feeds
directly into `d_me_fail`.

**Number used:** threshold 45 kt, \(v_{50}\) 112.0 kt, \(k\) 0.075, scale 0.750, cv 0.60.

**Confidence: low.**

**What would change it:** (a) a cooling-tower or evaporative-condenser wind rating, ideally a
Miami-Dade NOA — none was found for BAC, SPX/Marley or Evapco; (b) the fragility coefficients in
Ouyang & Dueñas-Osorio (2014, *Structural Safety*, Harris County / Hurricane Ike), which publishes
exponential `P(failure | wind speed)` curves for distribution components but is paywalled; (c) a
real capex breakdown of a data-centre M&E yard from a cost consultancy — Turner & Townsend's
*Data Centre Construction Cost Index 2025–2026* was fetched and publishes none.

### Secondary uncertainty (CV)

The `cv` values are the **across-configuration coefficient of variation** of the Hazus loss ratio
within each model class, at the wind speed where most of the expected loss sits. This is the
right quantity for a portfolio where the building attributes are unknown — which, in an OED
portfolio without secondary modifiers, they are.

| Class | CV at 80 kt | 100 kt | 120 kt | 140 kt | adopted |
|---|---|---|---|---|---|
| RES | 1.04 | 0.64 | 0.31 | 0.12 | 0.70 |
| COM | 1.08 | 0.86 | 0.53 | 0.35 | 0.80 |
| IND | 1.29 | 0.77 | 0.52 | 0.24 | 0.85 |
| DC_envelope | 0.50 | 0.50 | 0.46 | 0.44 | 0.50 |

The CV is strongly wind-dependent for the conventional classes and nearly flat for the hardened
DC archetype. A single scalar per curve loses that; if the beta draw ever becomes wind-dependent,
these are the numbers to use.

---

## 4. Contents from building damage

`DR_contents = min(cap, a · DR_building^b)`, fitted by log-log least squares of Hazus
`DamLossDescID 6` against `DamLossDescID 5` over building damage ratios of 0.01–0.60.

| Class | a | b | cap | max fit error | confidence |
|---|---|---|---|---|---|
| RES | 1.080 | 1.254 | 0.99 | 0.039 | high |
| COM | 0.845 | 1.163 | 0.88 | 0.029 | high |
| IND | 0.817 | 1.038 | 0.94 | 0.004 | high |
| **DC_IT** | **1.60** | **1.05** | **0.85** | — | **low** |

??? note "Derivation: why the conventional contents curves are convex, and why DC_IT is not"

    **Why the conventional curves are convex (b > 1).** Hazus's contents model (§8.1.7.3) drives
    contents loss from water ingress, taken as the maximum of the losses caused by fenestration
    damage, roof-cover damage and roof-sheathing damage. Two assumptions produce the convexity:
    contents losses from roof-cover damage "are assumed to be accrued at **one half the rate**
    associated with losses to the interior building", and "**no contents are damaged until a
    threshold of 20 % of roof cover damage** has occurred".

    **Why DC_IT departs from it.** Both of those assumptions fail for a data hall:

    1. *Half-rate accrual.* Energised IT equipment that is wetted is a total loss of that unit, and
       the collateral scope exceeds the wetted footprint, because a hall must be de-energised, dried
       and re-certified before it can carry load again. Rate taken at roughly 1.0–1.5× rather than
       0.5×.
    2. *20 % roof-cover threshold.* For IT that threshold is effectively zero. A single membrane
       breach over a hot aisle reaches live equipment, and raised-floor plenums collect water and
       short out power whips and busway.

    Offsetting these, IT is **not** uniformly exposed: containment, overhead trays and the sheer
    floor area mean a localised breach affects only part of the hall. That is why `b` is held near
    1.0 rather than pushed below 1, and why `cap` is 0.85 rather than 1.0 — structured cabling,
    busway, containment and a fraction of the racks survive.

Net effect against the Hazus relation fitted to the same archetype (`a = 0.965, b = 1.612,
cap 0.72`):

| DR_envelope | Hazus-generic contents | DC_IT |
|---|---|---|
| 0.02 | 0.001 | 0.030 |
| 0.05 | 0.007 | 0.076 |
| 0.20 | 0.094 | 0.31 |

i.e. 3–4× the generic contents damage at low envelope damage.

**Confidence: low.** **No claims data for wind damage to IT equipment in a data centre was found
from any source.** This parameter rests entirely on a mechanism argument and is the one most
likely to be wrong by a factor of two in either direction.

**What would change it:** a single real claim, or a documented water-ingress incident with a
rack-count and a replacement cost. The industry contact who will test the model is the best
available source.

---

## 5. Value split between shell and M&E plant

The submission reports coverage TIVs, not component values. When it reports a single
`BuildingTIV`, the model has to decide how much of it is shell and fit-out and how much is
mechanical and electrical plant. **This is the one remaining placeholder in the data-centre
parameter set.**

**Analogue:** none. There is no published analogue, which is the problem.

**Source:** searched for and **not found**. Turner & Townsend's *Data Centre Construction Cost
Index 2025–2026* was retrieved and publishes no capex breakdown. No cost consultancy, filing or
trade publication reached in this work package splits data-centre capital cost between the shell
and the M&E plant.

**Derivation:** judgement. The split has to be near even, because a purpose-built data centre is
a plant with a building around it rather than a building with plant in it, and because the yard's
own internal value mix — generators and enclosures 35–45 %, cooling plant 25–35 %, switchgear and
transformers 15–25 %, fuel storage 5–10 % — is itself judgement (see §3, `DC_me_yard`).

**Numbers used:** `envelope` 0.55, `mande` 0.45, `other_is_mande` `true`.

**What `other_is_mande` decides.** Only how `BuildingTIV` is read. When it is true and
`OtherTIV > 0`, the M&E yard **is** `OtherTIV` and `BuildingTIV` is the envelope alone; when it is
false, `BuildingTIV` is taken to include the plant and is split by the fractions above. Either way
`OtherTIV` is outdoor plant and its loss is always booked to coverage 2 at the yard damage ratio.
Turning the flag off says "`BuildingTIV` includes M&E", **not** "the other structures are worth
nothing". The flag itself is a convention still to be confirmed with the industry contact.

**Confidence: PLACEHOLDER.** `DataCentreParams.placeholder_groups` names this group, and
`DataCentreModel` logs a warning on construction whenever it is in use.

**How much it matters.** Less than the placeholder label suggests. On the worked example in the
[model page](data-centre.md#2-one-site-end-to-end) — `BuildingTIV` 40 M, no `OtherTIV`, 120 kt —
sweeping the split from 40/60 to 85/15 moves the coverage 1 loss from 15,998,778 to 13,296,047
against a shipped value of 15,097,867, a range of about ±9 %. It has no effect at all on coverages
2, 3 or 4, and none on any submission that states `OtherTIV` with `other_is_mande` on.

**What would change it:** a single real capex breakdown of a US hyperscale or colocation build
from a cost consultancy, separating shell and core from mechanical and electrical. That one
document would retire both fractions.

---

## 6. Grid outage duration

`T_grid(v) = T_max / (1 + exp(-k_grid (v − v50_grid)))` days, **with `T_grid = 0` below a
threshold**.

| Parameter | Value | Confidence |
|---|---|---|
| `T_max` | 30 days | medium |
| `v50_grid` | 105 kt | medium |
| `k_grid` | 0.047 /kt | **low** |
| `threshold` | 34 kt | medium |

**Metric fitted.** The **customer-weighted mean outage duration in days** at a location whose
peak 1-minute sustained wind is *v*, for a mainland-US investor-owned or co-operative grid under
normal mutual-aid mobilisation. It is explicitly **not** "time to last customer restored", which
runs 1.5–3× larger.

??? note "Derivation: how v50, k and T_max were pinned"

    **How `v50` and `k` were pinned.** Two anchors from Hurricane Ida 2021, both taken from Entergy
    Louisiana's own parish-level daily restoration releases, which holds the utility's response
    capability roughly constant:

    | Parish | local wind | evidence | implied mean |
    |---|---|---|---|
    | Orleans | ~80 kt | 100 % out at t=0 (transmission collapse), 13 % out at day 10, ETR day 10 | ~7.5 d |
    | St. Charles, Terrebonne | ~100–105 kt | 95 % out at day 10, 3–12 % out at day 21 | ~13–14 d |
    | Lafourche | ~115–125 kt | 98 % out at day 10, 36 % out at day 21, ~90 % ETR day 31 | ~19–22 d |

    Solving `T(80) = 7.0` and `T(120) = 20.0` with `T_max = 30` gives `k = 0.0471`, `v50 = 105.3`.
    The 100 kt point then lands within 5 % of the curve without being used in the fit.

    **How `T_max` was pinned.** Four independent mainland events converge on 28–35 days to
    essentially complete local restoration at 130–155 kt landfall intensity: Michael 2018 (zero
    outages reported to the Florida PSC on 7 Nov, day 28), Ida 2021 (98 % at day 24; worst parishes'
    ETR day 31), Ian 2022 (LCEC Sanibel essential services day 22, majority ~day 35), Laura 2020
    (~2,200 customers remaining at day 28).

??? note "The curve against ten historical events"

    **Curve against the evidence:**

    | v (kt) | T_grid (d) | Evidence |
    |---|---|---|
    | 34 | 1.0 | onset, consistent with the 20 m/s pole design wind |
    | 50 | 2.1 | Beryl 2024 Houston actual ~4.5 d — model under-predicts a poor performer (PUCT investigated CenterPoint) |
    | 60 | 3.2 | Irma 2017 FPL system-wide 2.5–3.0 d ✓ |
    | 80 | 7.1 | Ida Orleans 7.5 d ✓ *(anchor)* |
    | 90 | 9.9 | Laura Calcasieu 16–17 d — under by 1.7× (all seven transmission corridors into Lake Charles severed) |
    | 100 | 13.3 | Ida St. Charles / Terrebonne 13–14 d ✓ |
    | 110 | 16.8 | Ian Lee County 8–10 d (hardened FPL) vs Ida Lafourche ~20 d; median ~13 d |
    | 120 | 20.1 | Ida Lafourche 19–22 d ✓ *(anchor)* |
    | 130 | 22.9 | Ian Sanibel/Captiva 27–32 d |
    | 140 | 25.1 | Michael Bay County 28 d to zero outages ✓ (tail); customer-mean nearer 10 d |

**Residual spread is a factor of ~2 either way at any wind speed**, and it is real: it is driven
by transmission topology, utility hardening, island or water access, and mutual-aid crew supply,
not by wind. Recommended multipliers on `T_grid`: hardened IOU (post-2006 Florida) ×0.6; typical
IOU ×1.0; rural co-op or municipal ×1.5; barrier island or water-access-only ×2.5; isolated load
pocket where all transmission in-feeds fail ×1.7.

**The threshold is not optional.** The bare logistic has a non-zero floor: `T_grid(0 kt) = 0.21 d`
and `T_grid(20 kt) = 0.54 d`. Without the cut-off the model generates spurious five-hour outages
across the entire footprint of every event, which will dominate the BI number for large
low-intensity storms. 34 kt is supported by convergence in the outage-prediction literature: the
canonical Han/Guikema/Quiring GAM uses "duration of winds above 20 m/s" (38.9 kt) as an explicit
covariate, and
[NHESS 23:1665 (2023)](https://nhess.copernicus.org/articles/23/1665/2023/) states that
distribution poles "are designed to sustain wind speeds of around 20 m s⁻¹" and that "wind speeds
above 40 m s⁻¹ [77.8 kt] can significantly damage electric poles".

??? note "Puerto Rico and island grids are a separate regime"

    Not the tail of the CONUS curve. Use `T_max = 150 d` with the same `k` and `v50`. Source:
    [PLOS ONE 10.1371/journal.pone.0218883](https://journals.plos.org/plosone/article?id=10.1371%2Fjournal.pone.0218883),
    a VIIRS satellite assessment of PREPA restoration after Maria 2017, which gives the only explicit
    gust-bin → duration split found anywhere: districts with peak gusts **< 95 mph** averaged **< 88
    days** without electricity; districts **> 95 mph** averaged **> 105 days**; rural municipalities
    131 days mean against urban 115 days. Total loss 3.9 bn customer-hours over six months;
    [Rhodium Group](https://rhg.com/research/puerto-rico-hurricane-maria-worlds-second-largest-blackout/)
    put it at 3.4 bn to April 2018. `T_max = 150` returns `T(135 kt) ≈ 126 d`, consistent with those
    district means and with the ~328-day last-customer date.

### What is *not* captured

- **Flood- and landslide-driven outages.** Helene 2024 produced 14-day restorations in western
  North Carolina at only ~45–60 kt because the outages were access-driven. A pure wind curve
  misses that class entirely.
- **Harvey 2017 Houston** outages were flood-driven — substations had to dry before
  re-energising — and must not be used as a wind data point.

**Confidence: `v50` and `T_max` medium, `k_grid` low.** `k` is solved from two points, and Laura
(88–90 kt → 16–17 d) and Ian/Lee (110 kt → 8–10 d) sit on opposite sides of the curve by a factor
of ~2.

**What would change it — highest-value open item in the whole work package.** Fit directly on
[ORNL EAGLE-I](https://smc-datachallenge.ornl.gov/eagle/): 15-minute county-level customers-out
for the whole US, 2014–2022+, public and free. Join each county-storm to a peak 1-minute
sustained wind from the NHC best-track wind-radii swath, compute the customer-weighted mean
duration per county, regress. That yields ~2,000 county-storm pairs in place of nine hand-
assembled points.

---

## 7. Restoration times

`T_x = base_x + span_x · DR_x^gamma_x` days. These are **return-to-operation** times, not full
reinstatement.

| Component | base | span | gamma | confidence |
|---|---|---|---|---|
| envelope | 2 | 200 | 0.80 | medium |
| M&E | 3 | 270 | 0.70 | low |
| IT | 7 | 180 | 0.70 | low |

### Envelope

??? note "Derivation: the Hazus loss-of-use ladder behind the envelope shape"

    **Shape** comes from Hazus loss-of-use (`DamLossDescID 7`) for the DC_envelope archetype, which
    fits `base 0, span 499, gamma 0.78` and gives 14 / 38 / 76 / 177 / 298 days at building damage
    ratios of 0.02 / 0.05 / 0.10 / 0.25 / 0.50. Hazus builds that ladder from the Earthquake Model
    recovery times (0, 5, 120, 360, 720 days across the five damage states) mapped onto building loss
    ratios of 0, 2, 10, 50, 100 % (§8.1.4.3).

**The span is deliberately set to ~40 % of the Hazus value.** Hazus loss of use is time to full
repair and re-occupancy. What gates a data centre's availability is time to make the envelope
weathertight enough to re-energise — emergency membrane repair, temporary roofing, boarding,
dry-out — which is days to weeks, because the operator controls the spend and does not wait on a
permit to tarp a roof. Hazus's own fire-station validation supports this asymmetry: it assumes
"loss of function around one day starts to occur when the building experiences roughly 6 %
building loss (the replacement value of the roof cover)", yet reports that among 50+ Houston fire
stations surveyed after Ike 2008, one station with >10 % building loss and active water ingress
**did not close**, and only one of the whole sample closed at all (§8.1.8.2).

Resulting values: 10.7 / 20.2 / 33.7 / 68 / 117 days at DR 0.02 / 0.05 / 0.10 / 0.25 / 0.50.

**Use the full Hazus span (`base 0, span 499, gamma 0.78`) if the intent is property
reinstatement rather than operational recovery.**

??? note "Demand surge: the published impeding-factor delays"

    **Demand-surge tail.** The only defensible published quantification of post-hurricane commercial
    repair delay found is
    [Wei, Pinelli, Gurley, Hamid & Flannery (2024), *Frontiers in Built Environment*,
    doi:10.3389/fbuil.2023.1295619](https://www.frontiersin.org/journals/built-environment/articles/10.3389/fbuil.2023.1295619/full).
    Maximum mean impeding-factor delays, triggered when the physical damage ratio exceeds 30–70 %:

    | Impeding factor | days |
    |---|---|
    | Inspection | 20 |
    | Permitting | 91 |
    | Engineering mobilisation and review | 161 |
    | Financing | 259 |
    | **Contractor mobilisation** | **315** |

    Their combination rule is *"recovery time = repair time + max(delay time, utility downtime)"* —
    the delays are **not** additive; the governing one dominates. Contractor mobilisation at up to
    315 days is the regional-scarcity effect. **No published mean or median time-to-repair for
    commercial roofs after a hurricane appears to exist.**

### M&E

Built from published 2023–2026 equipment lead times, **discounted for the availability of rental
and temporary plant**. Using procurement lead times directly would be badly wrong.

??? note "Published 2023-2026 equipment lead times"

    Lead times ([SourceBlue quarterly MEP cost index](https://sourceblue.com/news-insights/q1-2026-cost-index-report),
    the procurement arm of Turner Construction; Q1 2026 unless stated):

    | Item | Q1 2026 | Peak (Q1 2024) |
    |---|---|---|
    | Cooling towers | 6–19 wk | 16–32 wk |
    | Air-cooled chillers | 7–52 wk | 25–65 wk |
    | Water-cooled chillers | 12–60 wk | — |
    | AHU | 7–78 wk | 16–50 wk |
    | UPS | 16–42 wk | 16–34 wk |
    | LV switchgear | 26–58 wk | 32–80 wk |
    | MV switchgear | 30–44 wk | — |
    | Diesel gensets | 40–66 wk | 50–130 wk |

    Substation transformers are the outlier: **128–160 weeks** (Wood Mackenzie Q2 2025 survey and
    2026 update), with a 210-week / 60-month tail — the
    [DOE Large Power Transformer Resilience Report (July
    2024)](https://www.energy.gov/sites/default/files/2024-10/EXEC-2022-001242%20-%20Large%20Power%20Transformer%20Resilience%20Report%20signed%20by%20Secretary%20Granholm%20on%207-10-24.pdf)
    states "36-month lead times being commonly quoted and maximum lead times reaching as much as 60
    months", and
    [NIAC/CISA (June 2024)](https://www.cisa.gov/sites/default/files/2024-06/DRAFT_NIAC_Addressing%20the%20Critical%20Shortage%20of%20Power%20Transformers%20to%20Ensure%20Reliability%20of%20the%20U.S.%20Grid_Report_06052024_508c.pdf)
    gives "80 to 210 weeks" for large transformers and traces the rise from ~50 weeks in 2021 to 120
    weeks on average in 2024.

**Why the curve is far shorter than those numbers.** A damaged yard is bridged with rental plant.
[GE Vernova's trailer-mounted TM2500](https://www.gevernova.com/gas-power/products/gas-turbines/tm2500)
takes ~14 days to install and can be "power on grid within 30 days of contract signature";
[Aggreko](https://www.aggreko.com/en-us/solutions/disaster-recovery/hurricane-solutions) runs a
dedicated hurricane and disaster-recovery rental line. The DOE report also notes that field
installation and commissioning of a large power transformer is only **3–4 weeks** once the unit
exists — the multi-year figure is queue plus manufacture. So the curve is anchored on
weeks-to-months for partial restoration, with the long tail reserved for total yard loss where a
new transformer or genset order is on the critical path.

!!! success "Resolved: `T_me` now feeds back into power"
    An earlier draft of this page noted that `T_me` affected nothing, because `S_me` was
    time-invariant and `A(t) = min(P, Q_it, Q_env)` therefore never saw the yard repair. That is
    no longer true. `S_me` is now a step function: the yard carries only its surviving share of
    the load until `T_me`, and the full load afterwards, so a site whose generators are wrecked
    but whose fuel and grid outage both outlast the repair gets its on-site power back at `T_me`.
    See [Amendment 2](data-centre.md#52-functional-state-of-each-component).
    `T_me` still does nothing when the grid returns before the yard is repaired, which is the
    common case.

### IT

**Explicitly an assumption.** No manufacturer or trade source publishes a server replacement lead
time.

??? note "What is actually sourced about IT lead times"

    What *is* sourced: [Dell's Form 10-K for FY2026](https://www.sec.gov/Archives/edgar/data/1571996/000157199626000008/dell-20260130.htm)
    states that "demand for our traditional servers and networking offerings outpaced supply,
    resulting in incremental backlog growth" without quantifying it; Dell's Vice Chairman and COO
    Jeffrey Clarke states that "demand continues to exceed supply with memory as the primary
    constraint" and that large customers are signing three- to five-year supply agreements
    ([Supply Chain Dive, 11 Jun 2026](https://www.supplychaindive.com/news/dell-hpe-server-supply-upended-by-memory-crunch/822273/)).

The `base` of 7 days covers drying, inspection, re-energisation and re-certification of surviving
equipment; the `span` covers procurement and rebuild of destroyed racks in an allocation-
constrained market.

!!! danger "Do not cite GPU lead times"
    Every circulating Nvidia GPU allocation lead time — H200/B200 at 36–52 weeks, CoWoS allocated
    through mid-2027, Blackwell consumed through 2027 — traces exclusively to GPU-broker
    marketing sites. None of it is citable and none of it is in the library. An AI-training site
    that loses its fleet should be assumed materially slower than this curve, but there is no
    published basis for a number.

---

## 8. On-site power

| Parameter | Value | Confidence |
|---|---|---|
| `switch_days` | 0.17 d (4 h) | medium |
| `resupply_days` | 3.0 d | medium |
| `v_noresupply` | 64 kt | low |
| `d_me_fail` | 0.45 | low |
| `d_it_fail` | 0.70 | low |
| `d_env_fail` | 0.30 | medium |

### `switch_days`

??? note "Evidence: transfer itself is seconds, not hours"

    **This is not the electrical transfer time.** Transfer itself is seconds: Equinix's
    [Form 10-K405 for FY2000](https://www.sec.gov/Archives/edgar/data/1101239/000101287001001327/0001012870-01-001327.txt)
    states that its AC UPS and DC battery systems "are configured to operate a fully occupied IBX
    center for a minimum of fifteen minutes" and that generators come online "in less than eight
    seconds"; a 2016 colocation lease
    ([Endurance International 10-Q exhibit 10.11](https://www.sec.gov/Archives/edgar/data/1237746/000119312516583991/d164126dex1011.htm))
    specifies "at least 6 minutes of UPS power under full load".

The **4-hour** value is Uptime Institute's measured constant for IT service recovery after a power
event: white paper TUI3026F (2008), based on the measured performance of 16 data centres over up
to 10 years, states that "the time for IT to recover from a typical outage such as momentary power
loss is 4 hours at sites of any Tier". That is the quantity the availability model needs. If a
pure electrical-transfer parameter is wanted instead, use 0.0001 d (~8 s).

### `resupply_days` and `v_noresupply`

Both judgement. **No source was found that reports how many days after a hurricane landfall
diesel resupply convoys could reach a given site.** The nearest evidence is the road-clearance and
crew-access timeline implicit in the utility restoration data — 3–7 days in the worst-hit parishes
and counties after Ida, Laura, Michael and Ian. `v_noresupply = 64 kt` (hurricane force at the
site) is the point at which regional debris, downed lines, road closures and terminal shutdowns
reliably prevent a tanker arriving on schedule.

Barrier-island or water-access-only sites need 10–14 days. The Puerto Rico regime after Maria was
months, because the island's fuel distribution itself collapsed.

**What would change it:** DOE CESER situation reports carry daily fuel-terminal and
petroleum-infrastructure status by region. They are published PDFs and were unreadable in this
environment only for want of `pdftotext`. **This is the most tractable open item on the list.**

### Failure thresholds

- **`d_env_fail = 0.30`** is the best-supported. Hazus §8.1.8.2: "it has been assumed that loss of
  function around one day starts to occur when the building experiences roughly 6 % building loss
  (the replacement value of the roof cover)". With the linear `Q_env = 1 − min(1, DR_env /
  d_env_fail)`, `d_env_fail = 0.30` puts that 6 % point at `Q_env = 0.80` — a fifth of capacity
  impaired, consistent with a roof-cover loss that wets part of one hall. Counter-evidence for a
  higher value: the Ike fire-station survey above.
- **`d_me_fail = 0.45`** is judgement, informed by the assumed yard value composition. Because the
  availability model has **no cooling term**, the M&E component has to carry cooling failure as
  well as power failure, and loss of the cooling plant alone — roughly 25–35 % of yard value —
  stops the site. If a separate cooling component is ever added, this should rise to ~0.6, because
  generators, switchgear and tanks are the anchored, massive, hardest-to-destroy items in the yard.
- **`d_it_fail = 0.70`** is judgement. `d_it_fail = 1.0` would make service loss exactly
  proportional to equipment loss; 0.70 recognises that network, storage and control-plane
  dependencies mean a site loses more service than it loses servers.

### Tier defaults

| Tier | power type | capacity fraction c0 | fuel hours | generator runtime limited? |
|---|---|---|---|---|
| I | diesel | 0.70 | 12 | yes |
| II | diesel | 1.00 | 24 | yes |
| III | diesel | 1.00 | 48 | no |
| IV | diesel | 1.00 | 72 | no |
| unknown | diesel | 0.90 | 36 | no |

Source: **Uptime Institute, *Data Center Site Infrastructure Tier Standard: Topology***
([official page](https://uptimeinstitute.com/resources/asset/tier-standard-topology)).

??? note "Three corrections to widely held beliefs about the Uptime tiers"

    **Three corrections to widely held beliefs, all from the primary standard:**

    1. **The 12-hour on-site fuel minimum applies to all four Tiers, not just III/IV.** §2.1.1(b),
       §2.2.1(b), §2.3.1(c) and §2.4.1(e) each require "twelve hours of on-site fuel storage" — Tier I
       for the engine generator(s), Tiers II–IV for "N" capacity — effective 1 May 2010. For Tier
       III/IV the 12 hours must be available **with a fuel-system component out of service**, so
       nameplate storage over-states it
       ([Uptime Journal](https://journal.uptimeinstitute.com/fuel-system-design-reliability/)). The
       "72 hours for Tier III" figure repeated in trade press is **not Uptime's** — it is ANSI/TIA-942,
       whose Rated levels are Rated-1 belly tank at 80 %, **Rated-2 24 h, Rated-3 72 h, Rated-4 96 h**.
       (TIA-942 itself is paywalled and TIA's public brochure carries no fuel hours; treat as
       well-corroborated secondary.)
    2. **Uptime nowhere says "2N" or "2N+1".** Table 1 gives active capacity components of N (I),
       N+1 (II), N+1 (III), and "N after any failure" (IV), with distribution paths 1 / 1 / 1 active +
       1 alternate / 2 simultaneously active. Uptime states that Tier IV can be reached with only N+1
       components depending on configuration.
    3. **The 99.671 / 99.741 / 99.982 / 99.995 % availabilities are not design figures.** They come
       from Uptime white paper TUI 705 (Turner & Brill, 2001) and were drawn from the **top decile** of
       benchmarked sites. Uptime removed all "expected downtime per year" references from the Tier
       Standard in 2009, stating they "were never a part of the Tier definitions"
       ([Uptime Journal](https://journal.uptimeinstitute.com/explaining-uptime-institutes-tier-classification-system/)).

??? note "Evidence: fuel autonomy stated in operator filings and leases"

    **Fuel hours above are market practice, not the Uptime minimum.** Evidence:

    | Source | Fuel autonomy | Configuration |
    |---|---|---|
    | Equinix Form 10-K405 FY2000 | "a minimum of 48 hours" | UPS ≥15 min; generators <8 s |
    | [Digi Power X 8-K ex. 10.1 (2026)](https://www.sec.gov/Archives/edgar/data/1854368/000121390026053566/ea028958501ex10-1.htm) | "not less than forty-eight (48) hours" | diesel N+1; UPS "minimum of Tier III redundancy" |
    | Endurance International 10-Q ex. 10.11 (2016) | "at least 24 hours" | 2N UPS, N+1 generator, camlok tap box |
    | [Constant Contact 10-K ex. 10.41 (2011)](https://www.sec.gov/Archives/edgar/data/1405277/000095012311023683/b84112exv10w41.htm) | "at least 24 hours" | — |
    | AWS Manassas VA (trade press) | "up to 96 hours" | 93 × 2.5 MW |
    | Digital Realty Erskine Park | 80,000 L, "minimum of 24 hours at full load" | 6 × Cummins C2250D5, 9.6 MW, N+1 |

**Capacity fraction.** Tier I is set to 0.70 rather than 0 because the current Topology standard
makes an engine generator mandatory even at Tier I — but Uptime's 2001 paper notes a Tier I site
"may or may not have a raised floor, a UPS, or an engine generator", so an explicit `c0 = 0`
variant should be available for enterprise server rooms with no standby plant. Uptime's field
table gives "useable for critical load" of 100 % N at Tier I/II and 90 % N at Tier III/IV, which
is a derating of installed capacity to preserve redundancy margin, not a shortfall in backed load;
`c0` therefore stays at 1.00 for Tiers II–IV.

**Generator runtime limitation is a real Tier I/II differentiator** in a multi-day post-hurricane
outage and is not currently represented in the model. §2.5.2: "Engine generators for Tier III and
IV sites shall not have a limitation on consecutive hours of operation when loaded to 'N' demand.
Engine generators that have a limit on consecutive hours of operation at 'N' demand are
appropriate for Tier I or II."

Also worth noting for context — and as a reminder that this model covers a small slice of real
data-centre downtime — Uptime's 2001 paper states that **"95 % of all site infrastructure failures
occur between the UPS and the computer load"**.

---

## 9. Mobile and temporary gas turbines

Sites bridging to grid capacity with temporary or trailer-mounted turbines should **not** inherit
the `DC_me_yard` curve unmodified. Recommended: `v50` shifted down 15 kt to **97 kt**, `scale`
raised to **0.90**, `threshold` lowered to **40 kt**, `k` unchanged at 0.075. Fuel treated as
unlimited (pipeline natural gas), but gated on the pipeline itself.

??? note "The key finding is a negative one: no published wind rating exists"

    ### The key finding is a negative one

    **No manufacturer publishes a wind speed rating, tie-down specification, or anchorage requirement
    for trailer-mounted gas turbines.** GE Vernova's TM2500 page and PROENERGY's PE6000 page were both
    fetched directly and carry no wind, seismic, weight or anchorage specification.
    [IEEE C37.121](https://standards.ieee.org/ieee/C37.121/10133/) (*Guide for Switchgear — Unit
    Substation*) explicitly **excludes** mobile unit substations. No published Aggreko or APR Energy
    wind rating or tie-down spec was found.

    This is in sharp contrast to **permanent** generator enclosures at the same kind of site, which
    carry explicit Miami-Dade ratings of 165–195 mph (§3 above). Hundreds of megawatts of
    trailer-mounted bridge power are being deployed at US data centres — including at
    inland-hurricane-exposed sites in Tennessee and Mississippi — with no published wind qualification
    at all. They should be modelled as a distinct, essentially unqualified vulnerability class: more
    exposed than an enclosed permanent genset (large flat-sided trailer packages, containerised
    balance of plant, exposed inlet filtration and exhaust stacks, temporary cabling and fuel
    headers), a higher asymptote because the whole package can be displaced rather than merely
    damaged, and a lower onset because unanchored ancillaries go first.

??? note "Form factor of the three common mobile turbine packages"

    ### Form factor

    | Unit | Rating | Form | Notes |
    |---|---|---|---|
    | [GE Vernova TM2500](https://www.gevernova.com/gas-power/products/gas-turbines/tm2500) | 34.5 MW net | **trailer-mounted**, two-trailer system, containerised BoP; package 27.9 × 3.04 × 8.2 m | 5-min start, ~14 days install, >350 units installed |
    | [APR Energy TM2500 GEN8](https://www.aprenergy.com/wp-content/uploads/2017/10/TM2500TM-GEN8-Mobile-Gas-Turbine_APR-Energy.pdf) | 34.5 MW | 24 × 6.5 m footprint | ~14 days install |
    | [PROENERGY PE6000](https://www.proenergyservices.com/solutions/manufactured-equipment/pe6000/) | 50.2 MW gross | skid/trailer | overhauled GE CF6-80C2 aero cores; 5-min start; 99 % demonstrated start reliability |

??? note "xAI Colossus, Memphis - the reference case"

    ### xAI Colossus, Memphis — the reference case

    | | |
    |---|---|
    | Site | Former Electrolux plant, Paul R. Lowry Rd, South Memphis, TN |
    | Operating from | ~July 2024 |
    | Permanent fleet | **15 × Solar Turbines SMT-130 (Titan 130 class), ~16.5 MW each, 247.2 MW permitted** |
    | Peak observed | **35 units (~420 MW)** in aerial imagery 9 Apr 2025; thermal imagery 24 Apr 2025 showed >30 operating; 24 still on site later in 2025 despite a 15-unit permit |
    | Fuel | **pipeline natural gas** |
    | Permit | Shelby County Health Department minor-source permit approved 2 Jul 2025, valid to 2 Jan 2027; BACT required by 1 Sep 2025 |
    | Colossus 2, Southaven MS | Solar Titan 350 (SMT-360, 35–38 MW). MDEQ PSD permit 0680-00119 approved 10–11 Mar 2026 for 41 turbines (17 × Titan PGM-130, 16 × Titan 350, 8 × ProEnergy PE6000). A **temporary bridge fleet of up to 69 units** was on site, 58 running as of 31 Aug 2026, removal beginning Aug 2026 with a Jul 2027 deadline |

    **Regulatory hook.** xAI asserted that trailer-mounted turbines not kept in one place for more
    than **364 days** are temporary mobile sources exempt from Clean Air Act permitting. EPA revised
    its NSPS on 9 January 2026 so that all turbines, including portable and temporary units, require
    permits. (There is no "351-day rule"; that number is a misquote.)

    Sources: [Global Energy Monitor, Colossus 1](https://www.gem.wiki/Colossus_1_power_station) and
    [Colossus 2](https://www.gem.wiki/Colossus_2_power_station);
    [SELC](https://www.selc.org/news/inside-memphis-fight-against-xai/);
    [Inside Climate News, 17 Jul 2025](https://insideclimatenews.org/news/17072025/elon-musk-xai-data-center-gas-turbines-memphis/);
    [SemiAnalysis, 16 Sep 2025](https://semianalysis.com/2025/09/16/xais-colossus-2-first-gigawatt-datacenter/).
    Turbine counts and models rest largely on curated aggregators (gem.wiki, compute-atlas.com)
    cross-checked against SELC's litigation record — **confidence medium**.

    Memphis is not coastal, but it is exposed to decayed inland tropical-cyclone wind and to severe
    convective wind; Southaven MS more so. Neither is a first-order US hurricane-wind location, which
    is why this class matters more as a **template** than as a current loss driver.

??? note "Other bridge-power deployments"

    ### Other bridge-power deployments

    - **Crusoe / Lancium, Abilene TX (Stargate Site 1)** — ~360.5 MW across 10 simple-cycle turbines
      (5 × Solar Titan 350, 5 × GE LM2500); TCEQ approved Jan 2025, live Sep 2025.
    - **ProEnergy PE6000 fleet** — 21 turbines across two data-centre projects, >1 GW total, both
      bridging for 5–7 years; Crusoe contract 13 × PE6000 = 650 MW.
    - **[Solaris Energy Infrastructure](https://www.sec.gov/Archives/edgar/data/1697500/000119312525110725/d806977d424b5.htm)**
      — ~600 MW mobile turbine fleet with ~400 MW serving xAI; pro-forma ~3,200 MW by mid-2026.
    - **Chevron / Engine No. 1 / GE Vernova "power foundries"** — up to 4 GW behind-the-meter, 7 ×
      GE 7HA, West Texas "Project Kilby" ~2.5–2.67 GW, in service from end-2027. **Permanent
      large-frame plant, not mobile** — should use a permanent-plant curve.
    - **Homer City, PA** — up to 4.5 GW, 7 × GE 7HA.02 delivered 2026, first power 2027. Permanent
      combined-cycle.

??? note "Wind design of outdoor mechanical equipment: ASCE 7, the Florida HVHZ and FEMA guidance"

    ### Wind design of outdoor mechanical equipment

    **ASCE 7-22 Chapter 29:**

    - Rooftop equipment, lateral: `F_h = q_h · GC_r · A_f`, with **GC_r = 1.9** for `A_f < 0.1Bh`,
      reducing linearly 1.9 → 1.0 as `A_f` grows to `Bh`.
    - Rooftop equipment, simultaneous uplift: `F_v = q_h · GC_r · A_r`, with **GC_r = 1.5** for
      `A_f < 0.1BL`, reducing linearly 1.5 → 1.0.
    - ASCE 7-10 applied uplift only to buildings with mean roof height ≤ 60 ft; **7-16 and 7-22
      require both lateral and uplift for buildings of any height**.
    - `K_d = 0.85` for rooftop equipment.
    - **Equipment screens get no shielding credit** — screens and the equipment behind them must both
      be designed for the full §29.4.1 load unless wind-tunnel tested.
    - Other structures (chimneys, tanks, cooling towers): `F = q_z · G · C_f · A_f` (Eq. 29.4-1),
      `C_f` from Figure 29.4-1 by cross-section and `h/D`; natural frequency < 1 Hz means flexible;
      minimum design load not less than 16 lb/ft² (0.77 kN/m²) × `A_f`.

    **Florida HVHZ is materially stricter.** Florida Building Code §1620.6 uses a lateral `GC_f` of
    **3.1** against ASCE 7's 1.9 — a 63 % higher coefficient — reducible linearly 3.1 → 1.1 with area,
    applying to buildings of all heights; uplift `GC_f` 1.5. Miami-Dade design wind speed is
    **175 mph** 3-second gust at Risk Category II, and every exterior component needs a Notice of
    Acceptance. **This is the strongest argument for a regional modifier on `DC_me_yard`:** Florida
    HVHZ equipment is qualified to a materially higher load than the same equipment elsewhere on the
    Gulf or Atlantic coast.

    **FEMA guidance.** For rooftop equipment exceeding 30 inches above the curb, attachment design
    must follow calculated ASCE 7 loads. Within 3,000 ft of saltwater, use nonferrous metals,
    stainless steel or G-90 hot-dip galvanized for equipment, stands and anchors.
    [FEMA Hurricane Michael Recovery Advisory FL-RA1 (June
    2019)](https://www.fema.gov/sites/default/files/2020-07/retrofitting-buildings-wind-resistance_hurricane-michael_florida.pdf)
    observed rooftop ductwork damage, equipment screens blown away and collapsed antennas and dishes,
    and notes that even modest envelope and rooftop-equipment damage leads to costly water
    infiltration.

    **Fuel tanks (flood, not wind).**
    [ASCE 24 requires tanks to resist 1.5 × the flood loads acting on an *empty*
    tank](https://basc.pnnl.gov/resource-guides/fuel-tanks-anchored-disaster-resistance), covering
    buoyant uplift and compressive crushing. This matters because fuel-tank flotation and flooded fuel
    systems are the mechanism by which a site with nominally adequate fuel hours loses them — see the
    Sandy 2012 rows in the case table.

---

## 10. Year-built modifier

Multiplicative factors applied to the **base (all-vintage-mean) damage ratio**. Derived from Hazus
`huDamLossFun` by averaging the building loss ratio over the configuration subsets that correspond
to each code era and dividing by the all-configuration mean the base curve was fitted to.

Code eras follow Hazus Technical Manual §9.4 and Table 9-21: Florida modelled as SBC before 1995
(SFBC in Miami-Dade and Broward); FBC 2001 effective from 2002; FBC(R) 2004 onward maps to
ASCE 7-02 and IBC/IRC 2003.

### RES

| Era | relative to base curve | relative to post-2002 | raw Hazus, relative to post-2002 |
|---|---|---|---|
| pre-1995 | **1.45** | 4.1 | 6.4 |
| 1995–2001 | **1.00** | 2.9 | 4.3 |
| post-2002 | **0.35** | 1.0 | 1.0 |

Configuration bundles: pre-1995 = 6d roof-deck nails + toe-nailed roof-to-wall + no secondary
water resistance + no opening protection; 1995–2001 = 8d nails + straps + no SWR + no shutters;
post-2002 = 8d nails + straps + SWR + shutters. Ratios evaluated at 80, 90, 100 and 110 kt and
combined as a geometric mean.

**Why the recommended values damp the raw Hazus numbers.** The raw Hazus era effect is a factor of
**6.4**, peaking at **8.5×** around 100 kt, because opening protection is the single dominant
attribute in Hazus and these bundles switch it cleanly on and off. The recommended values damp
that by roughly a third for three reasons: real vintage cohorts are mixtures, not clean bundles;
the base curve is already the all-configuration mean, so the modifier only carries the residual;
and claims-based studies of the Florida Building Code report loss reductions in the range of a
factor of 2–4 rather than 6–8.

!!! warning "The third reason is currently uncited"
    The intended sources — Simmons, Czajkowski & Done (2018), *Economic effectiveness of
    implementing a statewide building code: the case of Florida*, and Czajkowski & Simmons (2014)
    — were not retrieved (the session's web-search budget was exhausted). **Until one is cited,
    the damping factor is an editorial judgement and should be described as such.** The
    pure-Hazus numbers are preserved in the YAML under `hazus_raw_relative_to_post_2002`.

A single scalar also cannot carry the wind dependence: the pre-1995 factor relative to the base
curve is 1.37 at 80 kt, 1.58 at 90 kt, 1.57 at 100 kt and 1.40 at 110 kt.

### COM

| Era | relative to base curve | relative to post-2002 |
|---|---|---|
| pre-2002 | **1.40** | 2.5 |
| post-2002 | **0.55** | 1.0 |

Raw Hazus (split on the shutters attribute): 1.56 / 0.44. The shutters split is used as the
code-era proxy because, per §9.4, the pre-2000 legacy codes (SBC, BOCA, UBC, CABO) contain no
wind-borne-debris region and therefore require no opening protection, whereas the I-Codes require
shutters for all buildings in the WBDR. A secondary check on the roof-deck attribute alone gives a
pre/post ratio of 3.8 at 80 kt falling to 2.1 at 120 kt, bracketing the recommended 2.5.

### IND

| Attribute | relative to base curve |
|---|---|
| poor metal roof deck quality | 1.24 |
| good metal roof deck quality | 0.91 |

**Number used:** the shipped modifier `wtc.mod.year_built.IND` maps poor deck quality onto
`YearBuilt` 1–2001 (factor **1.24**) and good deck quality onto 2002 and later (factor **0.91**).
That mapping is the NatCat proxy, not a research result.

Raw Hazus, undamped — the spread is small enough that damping is unnecessary. The roof-deck
*design pressure* attribute (rd100 vs rd110) makes almost no difference for SPMB (0.91 vs 0.92);
deck **quality** dominates. Pre-engineered metal buildings therefore carry a much weaker
year-built signal than either residential or engineered commercial, consistent with metal building
systems having been designed to a manufacturer's standard rather than to the local code era.

### DC

**Do not apply a year-built modifier to `DC_envelope` or `DC_me_yard`.** The envelope curve is
already conditioned on the hardened attribute set that a post-2002 code era would deliver;
applying an era modifier on top would double-count. The meaningful vintage signal for data centres
is the **ASCE 7 edition and Risk Category the M&E was designed to**, and whether the site is in the
Florida HVHZ. If a modifier is wanted, key it on jurisdiction, not on year built.

---

## 11. Case evidence

What actually happened to data centres, colocation facilities, telecom central offices and large
server rooms in past US and Caribbean hurricanes. This is the evidence base behind the downtime
model, and it is the section that most constrains the parameters above.

### 11.1 Case table

| Event | Facility / region | Peak local wind (documented) | Outcome | Duration | Source |
|---|---|---|---|---|---|
| **Katrina 2005** | Intercosmos / DirectNIC, 650 Poydras St, New Orleans (floors 9–10) | New Orleans Lakefront KNEW 60 kt sust / 75 kt gust; ASOS data incomplete — power failed *before* the peak | **Stayed up throughout.** Generator + 1,500 gal tank on floor 9/10. Broken windows and water ingress on the 10th floor; 2 of 3 upstream carriers failed, ≥1 OC-3 kept alive. Staff manually pushed **18 × 55-gal drums** of diesel up a parking-garage incline to the 9th floor; National Guard escorted a fuel truck | Continuous uptime; on generator for weeks | [Linux Journal](https://www.linuxjournal.com/article/8606) · [NWS LIX PSH](https://www.weather.gov/lix/psh_katrina) |
| **Katrina 2005** | BellSouth central offices, LA/MS | as above | **131 COs affected; 19 destroyed or heavily damaged** (187,000 lines). On 1 Sep, **112 COs on emergency generators**, 17 fully out. **All 19 losses were surge/flood sites, not wind.** Mid-City CO: basement flooded to within a few feet of the ceiling, battery plant destroyed | Hours to weeks; Mid-City cosmetic repairs still under way 10 months later. ~$400–600M repair | [thecentraloffice.com](https://www.thecentraloffice.com/katrina/katrina.htm) · [Network World](https://www.networkworld.com/article/2305754/rewiring-new-orleans.html) |
| **Katrina 2005** | Gulf Coast networks generally | — | **>60 % of networks still down 3 weeks after landfall** | 3+ weeks | [PMC1550804](https://pmc.ncbi.nlm.nih.gov/articles/PMC1550804/) |
| **Wilma 2005** | Terremark NAP of the Americas, Miami | Miami region: 5.9M customers out | **No interruption.** 32 ft ASL, 7-inch steel-reinforced concrete exterior panels, stated Cat-5 design | No outage | [Data Center Knowledge](https://www.datacenterknowledge.com/build-design/terremark-nap-weathers-wilma) |
| **Sandy 2012** | Peer 1 Hosting, 75 Broad St, Manhattan (generator on 17th/18th floor) | JFK gust 79 mph; Islip gust 90 mph; Battery storm tide 13.7 ft — **a surge event, not a wind event** | **Stayed up.** ~4 ft water in the lobby, both basement levels flooded; shared basement fuel pumps and the 20,000-gal bulk tank lost. Generator ran off a gravity-fed day tank; staff plus Squarespace and Fog Creek volunteers ran a **bucket brigade up 17 flights**. Burn ~**40 gal/h** | Bucket brigade Tue 14:07 → Thu 18:25 (**>54 h**); other accounts say 48–72 h. Zero customer downtime | [TechCrunch](https://techcrunch.com/2012/11/01/squarespace-fog-creek-peer1-kept-ny-data-center-alive-by-carrying-fuel-buckets-to-the-17th-floor-in-the-dark/) · [Computerworld](https://www.computerworld.com/article/1412124/huge-customer-effort-keeps-flooded-nyc-data-center-running.html) |
| **Sandy 2012** | Internap, 75 Broad St | as above | **Went down.** Both redundant fuel pumps and the generator fuel tank compromised; ran until secondary feeder tanks exhausted | Lost power Tue 11:45, restored Tue 23:20 — **≈11.5 h** | [DCK](https://www.datacenterknowledge.com/business/new-york-data-centers-battle-back-from-storm-damage) |
| **Sandy 2012** | Datagram, 33 Whitehall St | as above | **Went down — worst DC outage of the storm.** Both basement levels (fuel tanks, pumps, switchgear) flooded, ~5 ft water. Took Gawker, Gizmodo, BuzzFeed, Huffington Post offline. 36 h before staff could reach the lobby; 2–3 days of pumping; salt water forced a full electrical inspection before re-energising | Offline Mon evening → Fri/Sat (**~4–5 days**), restored on a 2 MW truck-mounted Caterpillar | [DCK](https://www.datacenterknowledge.com/security-and-risk-management/after-sandy-datagram-recovers-from-apocalyptic-flood) |
| **Sandy 2012** | Atlantic Metro LGA4, 121 Varick St | as above | **Went down.** Generator-room flooding; genset **unsalvageable**; ATS damaged | Temporary generator arriving day 4 | as above |
| **Sandy 2012** | Atlantic Metro LGA1, 325 Hudson St | as above | Fuel pump failed → generator failure | Restored early Thu (**~2–3 days**) | as above |
| **Sandy 2012** | Equinix / Internap / Zayo at 111 8th Ave | as above | **Partial.** Building rooftop fuel pumps could not deliver diesel to the generators; Equinix had a **failed generator**; Zayo had generator problems and **cooling exceeded 100 °F** | Equinix restored in **1 h 15 min** | [DCK](https://www.datacenterknowledge.com/business/in-sandy-s-aftermath-epic-challenges-for-data-centers) |
| **Sandy 2012** | Verizon HQ, 140 West St | as above | **Catastrophic cable-vault failure.** ~1 million gallons of salt water, 3.5 basement levels submerged; backup power equipment, generators and fuel pumps damaged; copper destroyed | Days for most; hardest-hit up to **2 weeks** | [DCK](https://www.datacenterknowledge.com/cables/after-sandy-verizon-confronts-catastrophic-failure-at-ny-cable-vault) |
| **Sandy 2012** | Con Edison 14th St substation | as above | Salt water entered the control room; **substation explosion ~21:00 on 29 Oct**; 200,000–230,000 customers dark — this is what forced the Manhattan data centres onto generators | Lower Manhattan 2–4 days, parts up to a week | [Utility Dive](https://www.utilitydive.com/news/con-ed-substation-experiences-explosion-manhattan-power-restoration-could/68159/) |
| **Sandy 2012** | **Stayed up:** Telehouse (25 Broadway, Chelsea, Staten Island Teleport); CoreSite 32 Ave of the Americas; Telx 60 Hudson St; DuPont Fabros NJ1 Piscataway; Sabey 375 Pearl St | as above | All transitioned to generator cleanly; Telehouse switched pre-emptively before Con Ed shut down | **3–7 days on generator** across Manhattan | [DCK](https://www.datacenterknowledge.com/business/massive-flooding-damages-several-nyc-data-centers) |
| **Sandy 2012** | SunGard, Carlstadt NJ (3 facilities) | Levee break, water 11 ft above flood stage | **No power loss.** Re-routed fuel trucks around flooded intersections; two **7,500-gal** trucks in shifts to hold **40,000-gal** reserves | No outage | [InformationWeek](https://www.informationweek.com/cyber-resilience/hurricane-sandy-disaster-recovery-improv-tales) |
| **Harvey 2017** | Houston colo cluster: Equinix HO1, CyrusOne (4), Data Foundry (2), Digital Realty, Skybox, Stream, Netrality 1301 Fannin | Houston saw TS-force winds; the peril was **rainfall/flood** | **Zero reported data-centre outages.** All four majors kept **utility power throughout** — Data Foundry never transferred to generator. No water intrusion anywhere. The failure mode was **access**: surrounding streets flooded. Skybox roof rated 190 mph; Data Foundry states 185 mph and outside the 500-yr floodplain; Netrality held **70,000 gal ≈ 7 days** | Multi-day shelter-in-place; roads impassable for several days | [Data Center Frontier](https://datacenterfrontier.com/how-houstons-data-centers-weathered-the-storm/) · [DCK](https://www.datacenterknowledge.com/uptime/four-providers-houston-data-centers-online-but-access-roads-flooded) |
| **Irma 2017** | Equinix MI1 / NAP of the Americas, Miami | NHC TCR: Opa Locka 56 kt sust / 74 kt gust; Government Cut 65 kt sust — **strong TS-force**, not Cat 5 | **No downtime.** 32 ft ASL, 7-inch reinforced concrete panels, N+1 DRUPS and generators | No outage | [DCK](https://www.datacenterknowledge.com/manage/irma-heads-florida-one-miami-data-center-especially-critical) · [NHC TCR AL112017](https://www.nhc.noaa.gov/data/tcr/AL112017_Irma.pdf) |
| **Irma 2017** | CoreSite Miami | as above | **Ran on generator for 5 days, 100 % uptime.** Two fuel trucks pre-positioned by a national vendor reached the site post-storm. Pre-storm prep included **securing rooftop A/C unit mounts**. Relief technicians flown in from New York mid-week | **5 days on generator** | [CoreSite](https://www.coresite.com/blog/hurricane-irma-a-case-study-in-readiness) — ⚠️ this post claims "sustained winds exceeding 185 mph", which the NHC TCR flatly contradicts for Miami |
| **Maria 2017** | Puerto Rico telecom, island-wide | Landfall Yabucoa 135 kt; Yabucoa Harbour measured 70.8 kt sust / 98 kt gust | **Systemic collapse. 95.2 % of cell sites out**; 48 of 78 municipios at 100 % out; 88.3 % still out at day 12. Root cause was **loss of commercial power + fuel delivery + backhaul**, not tower destruction. Radio stations ran on generators **up to 3 consecutive weeks**; one 9-1-1 PSAP generator **ran out of diesel**; diesel **stolen** from cell-site generators | Wireless restored over **~6 months**; 4 % of sites still out at 6 months | [FCC 2017 season report](https://docs.fcc.gov/public/attachments/doc-353805a1.pdf) · [Wireless Estimator](https://wirelessestimator.com/articles/2017/puerto-ricos-horrendous-cell-site-outages-complicated-by-generatorfuel-theft-concerns/) |
| **Maria 2017** | Claro central offices, PR | as above | **COs survived structurally intact and ran on generators** — all 24 main COs on generator. Binding constraints were fuel supply, theft and outside-plant damage | Weeks | FCC PR hearing statement (medium confidence) |
| **Michael 2018** | Tyndall AFB, FL | Base station 86 mph sust / 129 mph gust at 30 m before it stopped reporting; NHC TCR **121 kt** peak gust; FCMP tower 112 kt then destroyed | **276 buildings demolished**, including the Communications Squadron Network Control Center Building. ⚠️ **No source states the extent or mechanism of that building's damage — do not cite it as a documented DC shell failure** | Multi-year rebuild; new facilities designed to **≥165 mph** | [NHC TCR AL142018](https://www.nhc.noaa.gov/data/tcr/AL142018_Michael.pdf) · [ENR](https://www.enr.com/articles/57199-five-years-after-cat-5-hurricane-hit-florida-afbs-5b-rebuild-focuses-on-resilience) |
| **Michael 2018** | Panama City Police Dept / City EOC — **the best proxy for a DC shell in the record** | FEMA MAT estimate **127 mph, Exposure B**; ASCE 7-16 basic **146 mph (Risk Cat IV)** | **Mechanical-plant destruction at a hardened critical facility below design wind.** Of 13 rooftop HVAC units, several **blew off their curbs**, rupturing electrical conductors and gas lines, causing extensive water entry; membrane punctured by the resulting debris. **Generator started and carried emergency loads, but air conditioning was never restored** | Temporary office building used **Nov 2018 – Jun 2019**; $1.8M building + contents | [FEMA P-2077](https://www.fema.gov/sites/default/files/documents/fema_mat-report_hurricane-michael_florida.pdf) §5.1.1 |
| **Michael 2018** | Bay County EOC, Southport FL | Hardened facility, no wind damage to the shell | **Documented generator + transfer-switch failure in a Cat 5.** *"One transfer switch failed, and one generator failed causing about half the building to momentarily lose power."* Also lost municipal water and all fibre | Momentary power loss; comms out for days | FEMA P-2077 §5.2.2.1 |
| **Michael 2018** | Bay Medical Sacred Heart Patient Care Tower (built 2010) | Est. **130 mph, Exp B**; basic 147 mph (RC IV) | **More than half the single-ply roof membrane blew off** a 2010 Risk-Category-IV building, plus rooftop equipment and ductwork-insulation loss. Concrete topping over the steel deck limited interior water damage | — | FEMA P-2077 §5.2.5.1 |
| **Michael 2018** | Jackson Hospital, Marianna FL | Est. **115 mph, Exp B** | Only minor rooftop-equipment damage — but the hospital **had to be evacuated because municipal water failed**, leaving fire sprinklers unserviceable with no well or storage tank | — | FEMA P-2077 §5.2.5.3 |
| **Michael 2018** | Panama City / Panhandle telecom | as above | **1,357 cell sites out.** Bay and Gulf Counties without wireless **>1 week**. FCC root cause: *"insufficiently resilient backhaul connectivity, inadequate reciprocal roaming arrangements, and lack of coordination"* — Uniti alone reported **≥33 fibre cuts**. The FCC report contains **zero** mentions of "central office", "data center", "roof" or "structural" | >1 week | [FCC DOC-357387A1](https://docs.fcc.gov/public/attachments/DOC-357387A1.pdf) |
| **Laura 2020** | Lake Charles / Calcasieu Parish LA — **the cleanest cause decomposition available** | **130 kt at landfall.** Downtown Lake Charles measured 101 mph sust / 137 mph gust | Calcasieu: 140 of 185 cell sites out (76 %) — **71 transport, 53 power, only 8 (4.3 %) from physical damage.** Louisiana-wide day 1: 707 of 4,640 out — **339 power, 263 transport, only 20 (2.8 %) damage** | Statewide down to 5.5 % out by day 4; Cameron Parish still 72 % out | [Wireless Estimator](https://wirelessestimator.com/articles/2020/laura-thrashes-louisianas-broadcasters-and-mobile-networks/) |
| **Ida 2021** | New Orleans grid | KNEW **57 kt sust / 75 kt gust**; KMSY 54 kt sust / 78 kt gust — **New Orleans itself saw only Cat-1-equivalent wind yet lost everything** | **All 8 transmission lines into New Orleans failed**; a 400 ft Avondale tower that survived Katrina collapsed. 208 damaged transmission lines, 216 substations, 550 transformers, 2,438 poles | Entergy could not estimate restoration for 3 days | [NWS LIX](https://www.weather.gov/lix/pshhurricaneida) · [Utility Dive](https://www.utilitydive.com/news/transmission-tower-destroyed-by-ida-likely-to-complicate-power-restoration/605826/) |
| **Ida 2021** | Venyu, Baton Rouge | — | **Stayed up on generator.** Had an on-site fuel provider with a **dedicated driver and truck from an out-of-state company** | >48 h and continuing | [Data Center Frontier](https://www.datacenterfrontier.com/colocation/article/11427982/louisiana-data-centers-rely-on-generators-in-wake-of-hurricane-ida) |
| **Ida 2021** | EdgeConneX, Slidell LA | — | **Stayed up on generator**, facility stayed dry | ~2 days | as above |
| **Ida 2021** | New Orleans City Hall data centre (3rd floor) | — | **Caught fire**, taking down city email, nola.gov and ready.nola.gov | Fire quickly extinguished; sites down while officials fell back to SMS | as above |
| **Ian 2022** | SW Florida / Fort Myers | Cape Coral Yacht Club gust 140 mph, sust 108 mph; landfall **135 kt** | **50 % of all Florida cell sites down** at peak; >60 % out in Charlotte, Hardee, Hendry, Lee. **Only one physical tower failure documented in Lee County.** DeSoto Co. on Sunday: 7 sites out on power vs 3 on transport | 50 % → 28 % over Thu–Sun | [Wireless Estimator](https://wirelessestimator.com/articles/2022/ians-florida-cell-site-outages-still-critical-in-some-counties-with-a-28-average-as-deaths-continue-to-mount/) |
| **Ian 2022** | Florida colos (Lumen Ft Myers; Flexential ×2 and Cyxtera Tampa; Cologix Lakeland; Skylink Naples; DataSite Orlando) | as above | Pre-storm preparation documented (topping fuel, testing generators, priority diesel contracts, mobile response teams). **No post-event outage report found for any named Florida data centre.** Recorded as a negative | — | [Data Center Frontier](https://www.datacenterfrontier.com/featured/article/11436945/florida-data-centers-brace-for-powerful-hurricane-ian) |
| **Beryl 2024** | Lumen data centre, Houston | not verified | **Partial service disruption**; running on backup generators. ~2.3M Houston customers out; **>1,335 cell sites down** across six counties, majority from loss of commercial power | Not documented | DCD (403 on direct fetch — medium confidence) |
| **Helene 2024** | NOAA NCEI, Asheville NC — **the best documented cooling-loss case in the set** | No wind figure; a rainfall/flood event | **Lost cooling because the municipal water supply was destroyed.** Offline from 27 Sep 14:43 UTC. Director: *"We will have some data loss."* Archive 65+ PB, ingesting ~270 TB/month | Network reachable again after **4 days**, but systems still down and no new data ingested as of **11 Oct (day 15)** | [WUNC](https://www.wunc.org/environment/2024-10-11/climate-data-center-asheville-helene-damage) · [Kentik](https://www.kentik.com/blog/hurricane-helene-devastates-network-connectivity-in-parts-of-the-south/) |
| **Helene 2024** | Asheville ERC data centre | as above | **Kept alive by fire trucks.** With the municipal water system destroyed, the hall reached **100 °F with ~4 hours before forced shutdown**; the fire department shuttled water trucks **every 8 hours for 3 weeks** | 3 weeks of manual water resupply | [Asheville Watchdog](https://avlwatchdog.org/helene-created-an-unprecedented-communications-blackout-a-year-later-vulnerabilities-remain/) |
| **Helene 2024** | Western NC networks | as above | **>1,700 miles of fibre destroyed**; ~$100M comms damage. Morris Broadband completely offline for almost 5 days | Most cell sites restored by day ~21 | as above |
| **Milton 2024** | Flexential Tampa (×2), Jacksonville, Fort Lauderdale | Landfall Siesta Key Cat 3; 3.4M FL customers out | **Fully operational, no disruption.** T-Mobile ran ~400 fixed generators across the impacted area | No outage | [TechTarget](https://www.techtarget.com/searchDataCenter/news/366613474/Data-center-providers-design-for-severe-weather-surge) |

### 11.2 What the case evidence establishes

**No purpose-built data centre is documented as having lost its shell to hurricane wind.** Not one,
across twenty years and a dozen storms. Full-text searches of FEMA P-2077 (314 pp., the Hurricane
Michael MAT) return **zero** occurrences of "data center"; the FCC's Hurricane Michael report
returns **zero** occurrences of "central office", "data center", "roof" or "structural". Katrina's
19 destroyed or heavily damaged BellSouth central offices were all **surge/flood** sites; Claro's
Puerto Rico central offices survived Maria structurally intact. Tyndall AFB's Communications
Squadron building was demolished, but no source states the extent or mechanism of its damage.

This is a *not-found-in-reachable-sources* negative, not an exhaustive one — Dorian/Bahamas, the
Laura/Lake Charles building stock and the Hurricane Ian MAT were not worked through. But it is
consistent with the very low `DC_envelope` curve adopted above, and it is the strongest single
justification for it.

**Physical damage is a small minority of even telecom outages at Cat 4 landfall.** Laura 2020 gives
the cleanest decomposition available: **2.8 %** of Louisiana cell-site outages statewide and
**4.3 %** in the eyewall parish were attributed to physical damage. The rest were transport and
commercial power.

**The failure modes that actually occurred, in order of frequency:**

1. **Storm surge reaching basement fuel pumps, tanks and switchgear.** Every Manhattan casualty in
   Sandy. The generator is usually fine; the fuel path is not. One inch of water into a building
   has been enough to compromise a hospital generator.
2. **Loss of the utility for days to weeks, driving multi-day generator runs.** Irma 5 days, Ida
   2+ days, Sandy 3–7 days, Maria weeks. **This is the dominant BI driver and it is what
   `grid_outage` and the fuel model exist to capture.**
3. **Fuel resupply logistics.** Diesel outflow from New York Harbor terminals was still at 55 % of
   normal nine days after Sandy; the Jones Act waiver came on day 3 (Sandy) and day 8 (Maria).
4. **Loss of municipal water for cooling.** Asheville ERC on fire-truck water for three weeks; NCEI
   offline; Jackson Hospital evacuated. **The model cannot express this at all.**
5. **Rooftop mechanical plant blowing off curbs at 120–130 mph — below code design wind.** Well
   documented at hospitals and police/EOC buildings, never yet at a data centre.

**The defensible modelling position** that follows: the data-centre shell is very strong; the
rooftop condensers and dry-coolers are the weak envelope element, with an empirical onset around
105–110 mph gust and clear failures by 127 mph; and the dominant loss driver is a
**duration-and-logistics chain** — grid out, generator mission reliability over 24/72/168 hours,
*usable* (not nameplate) fuel, and resupply access — rather than a direct wind damage ratio.

### 11.3 Generator reliability

**Not currently in the model.** The availability calculation assumes on-site plant works if it is
undamaged; the evidence says otherwise. Recommended form: multiply `S_me` by
`P_run(t) = p_start · exp(-λ · 24t)` with `t` in days, `p_start = 0.97`, `λ = 2.5e-3 /hour`.

??? note "Derivation: the two published generator-reliability rate sets"

    The two published rate sets bracket the answer, and the gap between them is the whole uncertainty:

    | | Fail to start | Fail to run |
    |---|---|---|
    | **NRC/INL nuclear EDGs** ([INL/RPT-23-73954](https://nrcoe.inl.gov/publicdocs/CompPerf/edg-2022.pdf), 242 units, 1998–2022) | 2.22e-3 /demand | 1.18e-3 /run-hour |
    | **IEEE Std 493-2007 "Gold Book"** Table 10-6 (commercial standby, 1980 survey) | 1.35e-2 /start | 5.36e-3 /run-hour |

    Implied mission survival:

    | Run length | NRC rate | IEEE rate | adopted |
    |---|---|---|---|
    | 24 h | 97.2 % | 88.0 % | 91.4 % |
    | 72 h | 91.9 % | 68.0 % | 81.0 % |
    | 168 h | 82.0 % | 40.7 % | 63.7 % |

    The ~4.5× gap is the nuclear-versus-commercial maintenance gap. NRC caveats that **over 95 % of
    its demands are test demands**, and that its dominant fail-to-run subcomponents are **cooling,
    engine and fuel oil**. IEEE 493 flags its own start-failure figure as a small sample (<8 failures)
    and warns in §6.2.3 that "some emergency or standby type generation may not be suitable for long
    periods of run time without extra maintenance and supervision".

    **Real-demand field evidence is worse than either.** Of 172 hospitals in Sandy's declared disaster
    areas, 69 lost utility power, and for **28 of those 69 (≈41 %)** backup generators "were not a
    reliable power source" ([HHS OIG OEI-06-13-00260](https://oig.hhs.gov/oei/reports/oei-06-13-00260.pdf)).
    That bundles start failures, flooded pumps, capacity shortfalls and run failures, so it is a
    system-level upper bound rather than a clean rate — at NYU Langone only 1 of 8 generators actually
    failed, yet 300+ patients were evacuated because the *enabling* systems failed.

**The transfer switch is nearly as common a culprit as the generator and is not in the model at
all.** Uptime Institute's operator survey, consistent across its 2023, 2025 and 2026 editions,
finds that among operators with a power-related outage in the prior three years: **UPS failure
39–42 %, transfer-switch failure 34–36 %, generator failure 27–28 %**. Michael 2018 provides the
matching case: at the Bay County EOC, "one transfer switch failed, and one generator failed
causing about half the building to momentarily lose power".

### 11.4 Fuel: what actually binds

**Nameplate is not usable.** Uptime's worked example: an owner claiming "48 hours" from two 24-hour
tanks has 24 hours of Concurrently Maintainable fuel. In a flood the effective autonomy collapses
to the **day tank** — at 75 Broad Street during Sandy that was roughly five hours at a 40 gal/h
burn, which is why the bucket brigade existed.

**Resupply evidence.** Sandy 2012 is the best-quantified: **40 of 53 (76 %)** New York Harbor
petroleum terminals were in flooded areas; more than nine days after landfall, terminal outflows
were still at 61 % of pre-storm with **diesel at 55 %**; only a third of NYC-metro retail stations
were operational on day 3. The first-ever release from the Northeast Home Heating Oil Reserve and
the Jones Act waiver both came on **day 3**. After Maria the Jones Act waiver came on **day 8**;
before Irma it came **before landfall**. Government fallback routes therefore open somewhere
between day 3 and day 8, which is what bounds `resupply_days = 3.0`.

**But the binding constraint is usually the last hundred metres, not regional supply.** CoreSite
Miami ran five days on generator after Irma with pre-positioned trucks that reached the site;
Venyu kept running through Ida with a dedicated out-of-state driver. At 75 Broad Street the fuel
contract was never the problem. And no verified survey exists of what fraction of data centres hold
priority fuel contracts, nor any documented case of one being breached.

**Hurricane-specific generator failure mechanisms**, all documented:

- **Submerged basement transfer pumps** — the single most repeated mode (75 Broad St, 33 Whitehall,
  121 Varick, 325 Hudson, Verizon 140 West).
- **Fuel pump not on backup power** — FEMA lists this as a recurring untested-design failure.
- **Water and biodiesel contamination** — Uptime: warranty limits are 200 ppm emulsified water
  (500 ppm Caterpillar); 100 % biodiesel absorbs **15–25× more water** than low-sulphur diesel;
  suppliers need not disclose biodiesel content at ≤5 %; modern common-rail injection at 30,000+
  psi is far less tolerant of water and particulates than older engines.
  ([Uptime](https://journal.uptimeinstitute.com/reconsider-your-diesel-supply/))
- **Day-tank overheating** on extended runs or high ambient.
- **Fuel theft** — documented at Puerto Rico cell sites after Maria.
- **Vendor contention** — the same fuel vendor is typically contracted to many sites in one
  footprint.

### 11.5 Cooling and the municipal water dependency — a model gap

Loss of the municipal water supply stops a water-cooled or evaporative-cooled data centre even
with power and shell intact. Three documented cases, all in §11.1: the Asheville ERC (100 °F with
~4 hours to forced shutdown; fire trucks every 8 hours for three weeks), NOAA NCEI (offline, no
data ingested for at least 15 days), and Jackson Hospital Marianna (evacuated because fire
sprinklers became unserviceable).

**ANSI/TIA-942-B pins make-up water storage to the same duration as the fuel supply** for Rated-2,
-3 and -4 — 24, 72 and 96 hours. That is the parameter a water term should key on. Currently this
failure mode is smuggled into `d_me_fail`. Note also that Helene was a rainfall and flood event at
sub-hurricane wind, so a wind-only model cannot reach it at all.

### 11.6 Uptime Institute outage statistics — and how not to misuse them

??? note "The Uptime outage statistics in detail, and how not to misuse them"

    - **Uptime's root-cause taxonomy has no "weather" or "natural disaster" category** in any headline
      chart from 2023 to 2026. Anyone quoting a "weather % of DC outages" from Uptime is
      misattributing something. Weather appears only as a sub-cause of *network* outages: 7 % (2023
      edition) and 5 % (2026 edition).
    - **Uptime books weather-driven grid failure that defeats a generator as a POWER outage, not a
      weather outage** (2026 edition, p.7): "grid failures can still affect the availability of on-site
      power. This may occur due to a failed power switchover or disruptions to diesel supply triggered
      by a grid failure." That matters for mapping cat-model output onto their statistics.
    - **Power as root cause** of the most recent impactful outage: 37 % (2020) → 52 % (2023) → 54 %
      (2024) → 45 % (2025). The 2025 breakdown (n=96): Power 45 %, Cooling 14 %, Network 11 %, IT
      systems 9 %, Fire suppression 6 %, third-party 5 %.
    - **Duration.** Uptime publishes **no median or mean outage duration in any edition**. Durations
      exist only for its publicly-reported outage tracker, which is biased toward large
      consumer-visible and often non-DC events. 2025 counts (n=122): 0–4 h: 36; 4–12 h: 30; 12–24 h:
      21; 24–48 h: 6; **>48 h: 28**. Uptime notes that "a majority of publicly reported incidents are
      still resolved within 12 hours (55 %), [but] the share lasting more than 48 hours has increased
      for the second consecutive year". These are **time to service recovery, not full business
      recovery**.
    - **Cost:** 57 % of 2025 respondents' most recent major outage cost >$100k; **one in five >$1m**.
      Uptime refuses to publish an average because outliers distort it.
    - **Extreme weather** (2020 climate survey): **45 %** of data-centre respondents had experienced an
      extreme weather event that threatened continuous operation; **8.8 %** actually suffered an outage
      or significant disruption from one.
      ([Uptime](https://journal.uptimeinstitute.com/extreme-weather-affects-nearly-half-of-data-centers/))
    - **Human error** is a contributing factor in two-thirds to four-fifths of major outages across 25
      years of Uptime data — a reminder that this peril model covers a small slice of real data-centre
      downtime.

    Full public PDFs:
    [2026 Annual Outage Analysis](https://datacenter.uptimeinstitute.com/rs/711-RIA-145/images/2026.AnnualOutageAnalysis.pdf) ·
    [2023](https://uptimeinstitute.com/uptime_assets/5f40588be8d57272f91e4526dc8f821521950b7bec7148f815b6612651d5a9b3-annual-outages-analysis-2023.pdf).

### 11.7 Design-wind claims by operators — treat with caution

| Operator / site | Claim | Verified? |
|---|---|---|
| Data Foundry, Houston | 185 mph; outside the 500-yr floodplain | vendor-stated |
| TRG, Houston | "over 185 mph" | vendor-stated |
| Skybox, Houston | roof 190 mph | vendor-stated |
| Equinix MI1 / Terremark NAP, Miami | "Category 5", 7-inch reinforced concrete panels, 32 ft ASL | vendor-stated, no mph published |
| CoreSite Miami | "sustained winds exceeding 185 mph" during Irma | **false** — contradicted by the NHC TCR for Miami |

**No operator states an ASCE 7 Risk Category.** Risk Category II is the likely default unless
specifically designated, and should not be assumed to be III/IV. TIA-942's structural clause was
not retrievable and remains the key open question here.

---

## 12. Summary of confidence

| Parameter group | Confidence | Basis |
|---|---|---|
| RES / COM / IND building curves | **high** | direct fit to a FEMA-published table, cross-verified |
| Contents relations for RES / COM / IND | **high** | same table, `DamLossDescID 6` vs `5` |
| `d_env_fail` | medium | explicit Hazus statement (6 % building loss → ~1 day loss of function) |
| Envelope restoration shape | medium | Hazus loss-of-use ladder, rescaled with a stated argument |
| `grid_outage` `T_max`, `v50_grid`, threshold | medium | four-event convergence; two clean Ida anchors; literature consensus on onset |
| `switch_days` | medium | Uptime measured 4-hour IT recovery constant |
| `resupply_days` | medium | DOE Sandy terminal-outflow data and Jones Act waiver timing |
| Tier defaults (fuel hours, capacity) | medium | Uptime Tier Standard + TIA-942-B + six SEC-filed operator specifications |
| `year_built_modifier` RES / COM | medium | Hazus configuration bundles; **damping factor uncited** |
| `year_built_modifier` IND | **low** | shipped at `0.5-low-confidence`: no year-built signal exists for metal buildings; deck *quality* dominates and the era mapping is a NatCat proxy |
| DC_envelope curve | medium | Hazus attribute bundle; corroborated by the absence of any documented DC shell failure |
| `DC_me_yard` curve | **low** | judgement, checked against six FEMA MAT observations over 49–109 kt |
| `contents_from_building.DC_IT` | **low** | mechanism argument only; no claims data exists |
| `restoration.me`, `restoration.it` | **low** | lead-time data discounted by judgement; no published restoration curve |
| `d_me_fail`, `d_it_fail`, `v_noresupply` | **low** | judgement, no external support |
| `grid_outage.k_grid` | **low** | two points; two other events disagree by 2× in opposite directions |
| `generator_reliability` | **low** | NRC and IEEE rates differ by 4.5×; not currently in the model |
| `mobile_gas_turbines` | **low** | no wind rating exists in the public record for any trailer-mounted turbine |
| **`value_split` (shell vs M&E)** | **placeholder** | no public data-centre capex split was found; the only unsourced group in the parameter set |

Everything in the table above is also machine-readable: `CurveLibrary.load().provenance()` for the
curves and modifiers, `DataCentreModel().describe()` for the downtime parameters. Both carry the
`source` and `notes` strings the YAML holds, so a stored `LossResult` can always be traced back to
the evidence behind it.

## Related pages

- [Curve library](curve-library.md) — the YAML schema, the four curve forms, the fallback chain and
  secondary uncertainty
- [Data-centre model](data-centre.md) — the three components, the downtime model and a worked site
- [Data-centre portfolios](../user-guide/data-centre-portfolio.md) — building one and running it
- [Calibration](calibration.md) — how the `UNK` fallback curve was fitted (it does *not* touch
  these parameters)
- [Limitations & validation](limitations.md)
- [Notebook 06 — Curve-library playground](../notebooks/06_curve_library_playground.ipynb)
