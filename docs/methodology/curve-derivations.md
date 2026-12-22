# Curve derivations

Where the residential, commercial and industrial curves in the [curve library](curve-library.md)
come from: the source of each number, how it was derived and how far to trust it. The values live
in `natcat/vulnerability/library/wtc_v1.yaml`. Research date: 17 September 2026; all URLs accessed
on that date. Section numbers (§) refer to the Hazus 7.0 Technical Manual.

!!! warning "Transferred, not calibrated"
    These curves are fits to FEMA Hazus damage functions. They have not been checked against claims.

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
±4–5 kt. Harper, Kepert & Ginger (2010) give about 1.27 at
\(z_0\) = 0.03 m; the curves keep the 1.23 they were extracted with.

Hazus carries roughness as a building attribute (TERRAINID 1–5 = z0 0.03 / 0.15 / 0.35 / 0.70 /
1.00 m). NatCat's default hazard has no roughness correction, so it is built into each curve: z0 = 0.35 m
(Hazus "typical suburban") for RES and COM, 0.15 m (open industrial park) for IND. Going from 0.03 to 0.35 m cuts the 10 m gust by ~18 % and the 1-minute wind by ~25 %
(§4.1.3). Hazus gives higher damage at 0.15 than at 0.03 m for commercial archetypes at high
wind, because rougher terrain raises the gust factor and debris count; this is Hazus behaviour, not
an extraction artefact.

**Exposure mismatch (unresolved).** NatCat's default hazard returns an unadjusted best-track wind,
effectively a marine exposure, while the curves assume open terrain. Published boundary-layer relations
(Simiu & Scanlan 1996; Harper et al. 2010) turn a marine 1-minute wind into an open-terrain 3-second gust of 1.068 times it (sustained coefficient
0.839, gust factor 1.273), so on the marine wind every \(v_{50}\) should rise by about 15 %
(1.23 / 1.068 = 1.15; 1.12–1.21 over the published gust factors). No adjustment has been made. The factor is high confidence; its applicability is
medium.

## Source data and extraction

Two primary sources:

1. **[FEMA Hazus 7.0 Hurricane Model Technical Manual (June 2025)](https://www.fema.gov/sites/default/files/documents/fema_rsl_hazus-7-hutm_06272025_0.pdf)**:
   wind-speed definition (§4.1.2.2), gust factors (§4.1, §5.1), contents loss (§8.1.7.3) and building-code history (§9.4, Table 9-21).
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

Fit against the Hazus mean damage ratio:

*Table: Hazus against fitted mean damage ratio (dimensionless) by wind in kt (1-min sustained, 10 m).*

| Class | 60 kt | 80 kt | 100 kt | 120 kt | 140 kt |
|---|---|---|---|---|---|
| RES Hazus / fitted | 0.005 / 0.011 | 0.057 / 0.072 | 0.360 / 0.347 | 0.750 / 0.770 | 0.939 / 0.933 |
| COM Hazus / fitted | 0.000 / 0.011 | 0.026 / 0.048 | 0.204 / 0.186 | 0.436 / 0.463 | 0.684 / 0.674 |
| IND Hazus / fitted | 0.002 / 0.021 | 0.087 / 0.108 | 0.422 / 0.393 | 0.676 / 0.716 | 0.856 / 0.834 |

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
curves differ materially; a building in a tower should not use this
curve.

### IND: pre-engineered metal building

Hazus SPMB S+M+L, all 24 configurations, z0 = 0.15 m. The alternative, Hazus MLRI (masonry low-rise
industrial), is more vulnerable at the same terrain (\(v_{50}\) ≈ 95 kt, scale 0.91). For a
masonry-warehouse portfolio, shift \(v_{50}\) down about 7 kt.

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

The cv falls steeply with wind for every class. A single scalar loses that; these are the values to use if the beta draw becomes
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

The relations are convex (\(b > 1\)) because Hazus drives contents loss from water
ingress (§8.1.7.3), accrues roof-cover contents losses "at one half the rate associated with losses
to the interior building", and admits none until "a threshold of 20 % of roof cover damage".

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
the damping is editorial judgement.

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

## Limitations

- **Exposure convention:** Hazus curves assume open terrain; NatCat's wind is effectively marine.
  \(v_{50}\) may be about 15 % low.
- **Uncited:** the damping of the RES and COM year-built factors.
- **Single-scalar cv** ignores its strong wind dependence.

## Related pages

- [Curve library](curve-library.md): YAML schema, curve forms, fallback chain, secondary uncertainty
- [Calibration](calibration.md): how the `UNK` fallback curve was fitted
- [Limitations & validation](limitations.md)
