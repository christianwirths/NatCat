# Curve library

NatCat keeps its wind vulnerability in versioned YAML files under `natcat/vulnerability/library/`,
not in Python constants. Every entry carries its own `source`, `version` and `notes`, an
underwriter can substitute their own curves without changing code, and every
[`LossResult`](../user-guide/data-model.md#loss-result) records the `library_version` that
produced it. To explore the curves interactively, run
[Notebook 06: Curve-library playground](../notebooks/06_curve_library_playground.ipynb).

`natcat.vulnerability.curve_library` loads the YAML into four objects:

*Table: the four objects of `natcat.vulnerability.curve_library`.*

| Object | What it is |
|---|---|
| `Curve` | One damage function, in one of five forms |
| `ModifierTable` | A multiplicative factor keyed on one exposure column, applied to curves whose id matches a pattern |
| `CurveLibrary` | The loaded set, with an index, load-time validation and a fallback chain |
| `LibraryVulnerability` | The `VulnerabilityModel` that evaluates a library over a [`Portfolio`](../user-guide/data-model.md#portfolio-oed) |

Two files ship with the package, both at `library_version: 2026.09.2`:

- `wtc_v1.yaml`: eleven curves and four modifiers for tropical-cyclone wind.
- `wtc_datacentre_v1.yaml`: the [data-centre](data-centre.md) parameter block (value split,
  durations, failure thresholds, on-site power, tier defaults). It declares no curves.

## A library entry

A curve is keyed on (peril, model class, coverage, component). Model class is NatCat's pooled
occupancy (`RES`, `COM`, `IND`, `DC`, `UNK`); coverage is the OED code (1 Building, 2 Other,
3 Contents, 4 BI); component is an optional sub-part within a coverage, which lets a data centre
carry three curves where an office carries one. The vocabulary is defined in the
[data model](../user-guide/data-model.md).

The commercial building curve from `wtc_v1.yaml`, annotated:

```yaml
- id: wtc.building.COM        # unique across the library; modifiers match on it
  model_class: COM            # RES | COM | IND | DC | UNK
  coverage: 1                 # OED coverage: 1 building, 2 other, 3 contents, 4 BI
  component: building         # optional sub-part; DC uses envelope / me_yard / it
  form: logistic              # one of the five forms below
  params:                     # form-specific, checked at load
    threshold: 55.0           #   no damage below 55 kt
    v50: 114.6                #   half of `scale` is lost at 114.6 kt
    k: 0.078                  #   steepness, per knot
    scale: 0.767              #   asymptote: at most 76.7 % of value is lost
  uncertainty:                # used only when sampling is switched on
    family: beta
    cv: 0.80                  #   coefficient of variation of the damage ratio
  source: >-                  # required: where the numbers came from, with URL and date
    FEMA Hazus huDamLossFun (Hazus v5.1 input files), DamLossDescID 5,
    sbtName MECBL+CECBL+SECBL at TERRAINID 3 ... (accessed 2026-09-17)
  version: "1.0"              # required: "1.0"+ sourced; "0.5-low-confidence"; "*placeholder*"
  notes: >-                   # required (may be empty): caveats, what would change it
    Confidence high. Low-rise only: mid- and high-rise commercial curves in Hazus
    are materially different and need their own entries.
```

The loader raises a `ValueError` naming the entry and file if `id`, `model_class`, `coverage`,
`form`, `params`, `source`, `version` or `notes` is missing. Two optional keys are not shown:
`construction` (`WOOD | MASONRY | RC | STEEL | UNK`) restricts a curve to one construction class,
and `derived_from` names the parent of a `derived` curve.

Unrecognised top-level keys are kept verbatim on `CurveLibrary.extra`. That is how the
`datacentre:` block reaches `DataCentreParams.from_library` without the curve loader knowing about
data centres.

## Curve forms

*Table: the five curve forms; wind \(v\) in kt (1-min sustained, 10 m), damage ratio dimensionless.*

| Form | Damage ratio | Used for |
|---|---|---|
| `logistic` | \(0\) below `threshold`, else \(\text{scale} \big/ \big(1 + e^{-k(v - v_{50})}\big)\) | Every building and M&E curve |
| `emanuel` | \(v_n^3 / (1 + v_n^3)\) with \(v_n = \max(v - v_{\text{thresh}}, 0) / (v_{\text{half}} - v_{\text{thresh}})\) | The `UNK` fallback |
| `value_logistic` | As `logistic`, with \(v_{50}\) rising with \(\log_{10}\) of location value | The legacy natcat 0.1 fallback; none shipped |
| `table` | Linear interpolation through \((x, y)\), clamped at both ends | Empirical curves; none shipped |
| `derived` | \(\min\big(\text{cap},\; a \cdot \mathrm{MDR}_{\text{parent}}^{\,b}\big)\) | Contents following the building curve |

`emanuel` and `value_logistic` are the aggregate forms (`AGGREGATE_CURVE_FORMS`): curves fitted on
whole-storm losses over gridded exposure, not on one building archetype. They are passed
`BuildingTIV` and no modifier may touch them.

The `emanuel` form is the [calibrated fallback](vulnerability.md#the-emanuel-damage-function), with
\(v_{\text{thresh}}\) fixed at the literature 50 kt and \(v_{\text{half}}\) fitted to 163 kt.
`v_half_slope` would let \(v_{\text{half}}\) rise with location value; it ships at zero, so the
curve does not depend on value. Entry version `2.0` replaces the natcat 0.1 `value_logistic` curve,
whose parameters were fitted against a wind field that is no longer the default.

A `derived` curve is a power law on its parent's damage ratio, not on wind. The loader resolves
every chain at load time and raises on a missing parent or a cycle.

Mean damage ratio of three shipped curves:

*Table: mean damage ratio (dimensionless) of three shipped curves against wind in kt (1-min sustained, 10 m).*

| Wind (kt) | 60 | 80 | 100 | 120 | 140 |
|---|---|---|---|---|---|
| `wtc.building.RES` (logistic, cov 1) | 0.011 | 0.072 | 0.347 | 0.769 | 0.933 |
| `wtc.contents.RES` (derived, cov 3) | 0.004 | 0.040 | 0.286 | 0.777 | 0.989 |
| `wtc.fallback.UNK` (emanuel, any TIV) | 0.001 | 0.018 | 0.080 | 0.192 | 0.336 |

The building curves are steep: residential damage goes from 7 % to 77 % between 80 and 120 kt, so
a 10 kt hazard error matters more than a 10 % TIV error. The derived contents curve starts below
its parent and ends above it, because Hazus admits no contents damage until 20 % of the roof cover
has failed. The fallback is much flatter than either because it is fitted on aggregate losses over
gridded exposure, where each cell mixes stock and most of it is outside the eyewall.

![Building damage curves of the curve library against wind](../assets/figures/curve_library.png#only-light){ width="100%" }
![Building damage curves of the curve library against wind](../assets/figures/curve_library_dark.png#only-dark){ width="100%" }
*Figure: mean damage ratio (dimensionless) of the shipped building curves, the data-centre M&E
yard and the `UNK` fallback against 1-min sustained wind (kt); vertical rules mark the
Saffir–Simpson categories.*

## Modifiers

A modifier is a multiplicative factor driven by one exposure column, applied to every curve whose
id matches one of its `applies_to` [glob patterns](https://docs.python.org/3/library/fnmatch.html).
It is versioned and sourced like a curve. Two kinds:

- `lookup`: exact value to factor, e.g. `{1: 1.15, 2: 1.05, 3: 0.95, 4: 0.85}`.
- `piecewise`: bands with optional `min` and `max`, e.g.
  `[{min: 1, max: 1994, factor: 1.45}, {min: 2002, factor: 0.35}]`.

Rules:

- A value that is missing, non-numeric or in no band gets factor 1.0. A portfolio without the
  column loses the adjustment and nothing else.
- The modified ratio is clipped at the curve's own asymptote (`scale` or `cap`), not at 1.0.
- Keys starting with `NatCat` are read through `Portfolio.ext()`; all others through
  `Portfolio.column()`.
- The loader raises if a modifier matches an aggregate (`emanuel` or `value_logistic`) curve. The
  calibrated fallback already contains an implicit occupancy, construction and vintage mix, so a
  modifier would double-count.

Example: `wtc.mod.year_built.RES` on a residential building at 110 kt, base MDR 0.576.

*Table: year-built modifier applied to `wtc.building.RES` at 110 kt; factor and MDR dimensionless.*

| `YearBuilt` | Band | Factor | MDR |
|---|---|---|---|
| 1980 | pre-1995 | 1.45 | 0.835 |
| 1998 | 1995–2001 | 1.00 | 0.576 |
| 2010 | post-2002 | 0.35 | 0.202 |
| blank or 0 | no band | 1.00 | 0.576 |

At 130 kt the base ratio is 0.881; \(\times 1.45\) would give 1.278, which is clipped to
`scale` 0.967. The derivation of the year-built factors is in
[Vulnerability parameter research](data-centre-assumptions.md#year-built-modifier).

## Resolution order

`CurveLibrary.get(peril, model_class, coverage, component=..., construction=...)` tries each key
in turn and returns the first hit, so every location gets a curve:

1. (class, coverage, component, construction).
2. (class, coverage, component). Example: `(DC, 2, me_yard)` → `wtc.me.DC.yard`.
3. (class, coverage). Example: `(COM, 1)` → `wtc.building.COM`.
4. (`UNK`, coverage). Buildings get `wtc.fallback.UNK`; contents get `wtc.contents.UNK`.
5. `wtc.fallback.UNK`, for coverages 1 and 2 only.

Within a level, the first matching entry in file order wins.

`wtc.contents.UNK` exists so that contents of an unknown occupancy are not charged the calibrated
building curve, which already carries an implicit contents mix. The fallback never stands in for
contents or coverage 4: business interruption comes from the
[data-centre downtime model](data-centre.md), and `get("WTC", "RES", 4)` raises a `KeyError` that
says so.

In the loss engine, coverage 2 (Other) is evaluated with the building curve, and coverage 4 is zero
outside data centres. `LibraryVulnerability.coverage_damage_ratio()` resolves the chain once per
(portfolio, coverage, component), caches a per-location curve index, and evaluates one group per
distinct curve.

## Secondary uncertainty { #secondary-uncertainty }

A curve returns a mean damage ratio (MDR). A single building at that intensity loses nothing, a
roof, or everything. Because deductibles and limits are non-linear, the expected gross loss is not
the gross loss of the expected damage, so the spread matters for gross results.

NatCat draws the damage ratio from a beta distribution scaled to the curve's asymptote \(U\)
(`scale` or `cap`), with mean exactly \(m\) = MDR and the curve's coefficient of variation \(c\).
On the unit scale \(y = m/U\):

\[
\sigma_y = \min\big(c\,y,\; 0.8\sqrt{y(1-y)}\big),
\qquad
\nu = \frac{y(1-y)}{\sigma_y^{2}} - 1,
\qquad
\alpha = y\nu, \quad \beta = (1-y)\nu,
\qquad
\mathrm{DR} = U \cdot F^{-1}_{\alpha,\beta}(u)
\]

- **Cap on the spread.** No distribution on \([0, U]\) can exceed the Bernoulli limit; near it the
  beta degenerates into a coin flip between the ends. The clamp at 0.8 of that limit keeps
  \(\nu \ge 0.5625\). Where the requested cv would breach it, typically near the asymptote, the
  effective cv is lower; the mean is always exact.
- **One uniform per location per event.** The engine draws one \(u\) per location per event and
  feeds it to every coverage and component of that location. Damage within a site is perfectly
  rank-correlated (building, contents and M&E yard land in the tail together); sites are
  independent. There is no correlation parameter.

Example: `wtc.building.RES` at about 98 kt has MDR 0.30 and cv 0.70.

*Table: percentiles of the sampled damage ratio (dimensionless) for `wtc.building.RES` at about 98 kt.*

| Percentile | 10th | 25th | 50th | 75th | 90th | 99th |
|---|---|---|---|---|---|---|
| Damage ratio | 0.052 | 0.126 | 0.263 | 0.443 | 0.610 | 0.829 |

The mean is 0.300 and the median below it. One location in ten loses under 5.2 % of its value, one
in ten over 61 %.

Deterministic is the default: with `uncertainty=None` the engine draws no uniforms and never calls
`beta_draw`. To switch sampling on:

```python
from natcat.loss import LossEngine
from natcat.vulnerability import CurveLibrary, LibraryVulnerability, UncertaintyConfig

engine = LossEngine(
    LibraryVulnerability(CurveLibrary.load()),
    uncertainty=UncertaintyConfig(seed=7),   # enabled=False keeps the seed, runs deterministically
)
```

`UncertaintyConfig(cv_override=...)` replaces every curve's cv, for sensitivity tests.

## Overriding the library

`CurveLibrary.load(path=None)` resolves, in order:

1. an explicit `path`: a YAML file, or a directory whose `*.yaml` and `*.yml` files are merged in
   sorted order;
2. the `NATCAT_CURVES` environment variable, same semantics;
3. the packaged `natcat/vulnerability/library/` directory.

```bash
NATCAT_CURVES=/path/to/my_curves python -c \
  "from natcat.vulnerability import CurveLibrary; print(CurveLibrary.load().version)"
```

An override replaces the packaged library; it does not patch it.

- To drive the data-centre model it must include a `datacentre:` block, otherwise
  `DataCentreParams.from_library` raises.
- Merged files must agree on `schema_version` and the `intensity` block, and no two may declare the
  same top-level extra key. A conflict raises an error naming both files.
- Merged `library_version` strings are joined with `+`, so `LossResult.library_version` records the
  mixture.

## Placeholder policy

The `version` string marks how far an entry can be trusted:

*Table: meaning of the entry `version` string and what the loader does with it.*

| `version` | Meaning | On load |
|---|---|---|
| contains `placeholder` | Not evidence-based; a plausible shape so the engine could be built | One aggregated `WARNING` naming every placeholder in use |
| `0.5-low-confidence` | Sourced, but resting on judgement or a few observations; `notes` says what would change it | Silent |
| `1.0` and up | Sourced and traceable to a named table, fit or filing | Silent |

One placeholder remains in the curve library (`wtc.mod.dc.tier`) and one in the data-centre
parameters (`value_split`, reported by `DataCentreParams.placeholder_groups`). `DataCentreModel`
also warns when it uses a placeholder group. A run that touches either is indicative only: compare
portfolios that share a library version, and do not read absolute numbers off such a run.

To see what a run used:

```python
from natcat.vulnerability import CurveLibrary

library = CurveLibrary.load()
library.version                 # '2026.09.2'
library.placeholder_ids         # ('wtc.mod.dc.tier',)
library.provenance()            # id, kind, model_class, coverage, component, form,
                                # version, source, notes, placeholder
```

`provenance()` has one row per curve and per modifier, distinguished by `kind`. For a modifier,
`component` holds the exposure column it is keyed on and `form` the modifier kind.

## Shipped curves

At `library_version` 2026.09.2. Full derivations, brackets and open questions are in
[Vulnerability parameter research](data-centre-assumptions.md).

*Table: shipped curves, library 2026.09.2; thresholds and \(v_{50}\) in kt (1-min sustained, 10 m), \(k\) in 1/kt, scale, cap, \(a\), \(b\) and cv dimensionless.*

| Curve id | Class | Cov | Component | Form | Parameters | Version | cv | Provenance |
|---|---|---|---|---|---|---|---|---|
| `wtc.building.RES` | RES | 1 | building | logistic | thr 45 kt, \(v_{50}\) 106.0 kt, k 0.097 /kt, scale 0.967 | 1.0 | 0.70 | High. Hazus 5.1 `huDamLossFun` WSF1+WSF2 at \(z_0\) 0.35 m, logistic fit over 35–150 kt |
| `wtc.building.COM` | COM | 1 | building | logistic | thr 55 kt, \(v_{50}\) 114.6 kt, k 0.078 /kt, scale 0.767 | 1.0 | 0.80 | High. Hazus MECBL+CECBL+SECBL (engineered low-rise) at \(z_0\) 0.35 m. Low-rise only |
| `wtc.building.IND` | IND | 1 | building | logistic | thr 50 kt, \(v_{50}\) 102.1 kt, k 0.088 /kt, scale 0.863 | 1.0 | 0.85 | High. Hazus SPMB\* (pre-engineered metal) at \(z_0\) 0.15 m; shift \(v_{50}\) down ~7 kt for masonry warehouse |
| `wtc.contents.RES` | RES | 3 | contents | derived | a 1.080, b 1.254, cap 0.99 | 1.0 | 0.70 | High. Hazus contents-vs-building loss ratio, log-log fit; convex |
| `wtc.contents.COM` | COM | 3 | contents | derived | a 0.845, b 1.163, cap 0.88 | 1.0 | 0.80 | High. Same method; the cap is the observed Hazus plateau |
| `wtc.contents.IND` | IND | 3 | contents | derived | a 0.817, b 1.038, cap 0.94 | 1.0 | 0.85 | High. Same method; near-linear, as a metal building's contents wet as soon as the envelope goes |
| `wtc.building.DC.envelope` | DC | 1 | envelope | logistic | thr 55 kt, \(v_{50}\) 121.9 kt, k 0.082 /kt, scale 0.672 | 1.0 | 0.50 | Medium. Blend of hardened Hazus concrete/steel low-rise archetypes; no Hazus data-centre class. Dominant sensitivity is opening protection (5× at 100 kt) |
| `wtc.me.DC.yard` | DC | 2 | me_yard | logistic | thr 45 kt, \(v_{50}\) 112.0 kt, k 0.075 /kt, scale 0.75 | 0.5-low-confidence | 0.60 | Low; the weakest curve. Judgement between Hazus SPMB and the DC shell, checked against six FEMA MAT rooftop-HVAC observations; probably over-states yard damage |
| `wtc.contents.DC.it` | DC | 3 | it | derived | a 1.60, b 1.05, cap 0.85 | 0.5-low-confidence | 0.60 | Low. Judgement, raised above the Hazus contents relation because an energised IT hall is far less water-tolerant. Most in need of claims data |
| `wtc.fallback.UNK` | UNK | 1 | — | emanuel | \(v_{\text{thresh}}\) 50 kt, \(v_{\text{half}}\) 163 kt, slope 0 | 2.0 | 0.50 | `EMANUEL_CALIBRATED_PARAMS`, fitted 2026-09-18: only \(v_{\text{half}}\), on seven wind-driven US landfalls (marine basis). Building curve for coverages 1 and 2 only; no modifier may apply |
| `wtc.contents.UNK` | UNK | 3 | contents | derived | a 0.845, b 1.163, cap 0.88 | 0.5-low-confidence | 0.80 | Low, by construction. The Hazus commercial contents relation reused for unknown occupancy, parent `wtc.fallback.UNK` |

Derived parents: each `wtc.contents.<CLASS>` derives from `wtc.building.<CLASS>`;
`wtc.contents.DC.it` from `wtc.building.DC.envelope`; `wtc.contents.UNK` from `wtc.fallback.UNK`.

## Shipped modifiers

*Table: shipped modifiers, library 2026.09.2; factors dimensionless, `YearBuilt` in calendar years.*

| Modifier id | Applies to | Key | Kind | Table | Version | Provenance |
|---|---|---|---|---|---|---|
| `wtc.mod.year_built.RES` | `wtc.building.RES` | `YearBuilt` | piecewise | ≤1994: 1.45; 1995–2001: 1.00; ≥2002: 0.35 | 1.0 | Medium. Hazus configuration bundles by code era, damped by about a third |
| `wtc.mod.year_built.COM` | `wtc.building.COM` | `YearBuilt` | piecewise | ≤2001: 1.40; ≥2002: 0.55 | 1.0 | Medium. Hazus shutters attribute as the code-era proxy, damped |
| `wtc.mod.year_built.IND` | `wtc.building.IND` | `YearBuilt` | piecewise | ≤2001: 1.24; ≥2002: 0.91 | 0.5-low-confidence | Low. No year-built signal for metal buildings; deck quality dominates and the era mapping is a NatCat proxy |
| `wtc.mod.dc.tier` | `wtc.me.DC.yard` | `NatCatTier` | lookup | 1: 1.15; 2: 1.05; 3: 0.95; 4: 0.85 | 0.1-placeholder | Unsourced. Nothing ties Uptime tier to outdoor-plant wind capacity; the research recommends a jurisdiction key instead |

The data-centre envelope and yard have no year-built modifier: the envelope curve is already
conditioned on the hardened attribute set a post-2002 code would deliver.

!!! warning "Terrain exposure of the intensity measure is unresolved"
    NatCat's hazard returns an unadjusted best-track 1-minute wind, effectively a marine exposure.
    The Hazus-derived curves are fitted against open-terrain winds, converted with
    \(v_{1\text{min,kt}} = v_{\text{gust3s,mph}} / (1.15078 \times 1.23)\). The land-surface chain
    turns a marine 1-minute wind into an open-terrain 3-second gust of 1.068 times it, so on the
    marine wind every \(v_{50}\) above should rise by about 15 % (1.23 / 1.068 = 1.15; 1.12–1.21
    over the published 1.20–1.29 gust factors). No adjustment has been made. The `intensity`
    block of `wtc_v1.yaml` records the question; see
    [Vulnerability parameter research](data-centre-assumptions.md#intensity-measure-and-gust-conversion).

    The opt-in [land surface](land-surface.md) produces the over-land 3-second gust these curves
    want, but the library has not been re-expressed on it and carries no wind basis of its own:
    `wtc.fallback.UNK` is the marine parameter set, and a library run is not checked for a basis
    mismatch the way `EmanuelVulnerability` is.

## Related pages

- [Data-centre model](data-centre.md): the three components and the downtime model
- [Vulnerability parameter research](data-centre-assumptions.md): parameter-by-parameter sources
- [Data-centre portfolios](../user-guide/data-centre-portfolio.md): building and running one
- [Vulnerability](vulnerability.md): the Emanuel aggregate curve and the original logistic
- [Calibration](calibration.md): how the `UNK` fallback was fitted
