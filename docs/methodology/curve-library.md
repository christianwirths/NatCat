# Curve library

## What this is

A catastrophe model turns a wind speed into a damage ratio through a **damage function**, and the
credibility of the model rests almost entirely on where those functions came from. If they are
hard-coded Python constants, nobody can see the provenance, nobody without a Python editor can
change them, and a stored loss cannot be traced back to the evidence behind it.

NatCat therefore keeps its wind vulnerability in **versioned YAML files** under
`natcat/vulnerability/library/`. Every entry carries its own `source`, `version` and `notes`, and
the loader refuses to load an entry that does not. A reviewer can read the library without reading
the code; an underwriter can swap in their own view without a pull request; and every
[`LossResult`](../user-guide/data-centre-portfolio.md) records the `library_version` that produced
it.

This page explains the file format, the four curve shapes, how a location is matched to a curve,
and how the damage ratio is spread around its mean.

!!! tip "How to read this page"
    Sections 1–3 are the concepts: why a library, what is in one entry, what the four curve shapes
    do. Sections 4–6 are the mechanics you need when a number looks wrong: modifiers, the fallback
    chain, secondary uncertainty. Section 7 is how to substitute your own curves. The
    **[Reference](#reference)** at the end is the provenance table — one line per shipped curve and
    modifier, with its confidence. Every formula is followed by a worked number computed from the
    shipped parameters, so you can check the arithmetic against your own.

    To poke at the curves interactively, run
    [Notebook 06 — Curve-library playground](../notebooks/06_curve_library_playground.ipynb).

## 1. What a library holds

`natcat.vulnerability.curve_library` loads the YAML into four objects.

| Object | What it is |
|---|---|
| `Curve` | One damage function, in one of five forms |
| `ModifierTable` | A multiplicative adjustment keyed on an exposure column, applied to the curves whose id matches a pattern |
| `CurveLibrary` | The loaded set, with an index, load-time validation and a fallback chain |
| `LibraryVulnerability` | The `VulnerabilityModel` that evaluates a library over a [`Portfolio`](../user-guide/data-model.md#portfolio-oed) |

Two files ship with the package, both at `library_version: 2026.09.2`:

- **`wtc_v1.yaml`** — eleven curves and four modifiers for tropical-cyclone wind;
- **`wtc_datacentre_v1.yaml`** — the [data-centre](data-centre.md) parameter block (value split,
  durations, failure thresholds, on-site power, tier defaults). It declares no curves of its own.

A curve is keyed on **(peril, model class, coverage, component)** — the vocabulary is in
[CONTEXT.md](https://github.com/christianwirths/NatCat/blob/main/CONTEXT.md) and in the
[data model](../user-guide/data-model.md). Model class is NatCat's pooled occupancy: `RES`, `COM`,
`IND`, `DC`, `UNK`. Coverage is the OED code: 1 Building, 2 Other, 3 Contents, 4 BI. Component is
an optional sub-part within a coverage — `envelope`, `me_yard`, `it` — which is what lets a data
centre carry three curves where an office carries one.

## 2. One entry, annotated

This is the commercial building curve exactly as it appears in `wtc_v1.yaml`, with every key
explained. Nothing here is optional decoration: the loader raises a `ValueError` naming the entry
and the file if `id`, `model_class`, `coverage`, `form`, `params`, `source`, `version` or `notes`
is missing.

```yaml
- id: wtc.building.COM        # unique across the whole library; modifiers match on it
  model_class: COM            # RES | COM | IND | DC | UNK -- which occupancies land here
  coverage: 1                 # OED coverage: 1 building, 2 other, 3 contents, 4 BI
  component: building         # optional sub-part; DC uses envelope / me_yard / it
  form: logistic              # which of the four shapes below to evaluate
  params:                     # the shape's parameters -- form-specific, checked at load
    threshold: 55.0           #   no damage at all below 55 kt
    v50: 114.6                #   half of `scale` is lost at 114.6 kt
    k: 0.078                  #   steepness, per knot
    scale: 0.767              #   asymptote: wind never destroys more than 76.7 % of the value
  uncertainty:                # spread around the mean, used only when sampling is switched on
    family: beta
    cv: 0.80                  #   coefficient of variation of the damage ratio
  source: >-                  # REQUIRED. Where the numbers came from, with a URL and a date
    FEMA Hazus huDamLossFun (Hazus v5.1 input files), DamLossDescID 5,
    sbtName MECBL+CECBL+SECBL at TERRAINID 3 ... (accessed 2026-09-17)
  version: "1.0"              # REQUIRED. "1.0"+ sourced; "0.5-low-confidence"; "*placeholder*"
  notes: >-                   # REQUIRED (may be empty). Caveats and what would change it
    Confidence high. Low-rise only: mid- and high-rise commercial curves in Hazus
    are materially different and need their own entries.
```

Two optional keys do not appear above. `construction` (`WOOD | MASONRY | RC | STEEL | UNK`) makes a
curve specific to one construction class; `derived_from` names the parent of a `derived` curve.

!!! note "Unknown top-level keys are kept, not dropped"
    Any top-level YAML key the loader does not recognise is kept verbatim on `CurveLibrary.extra`.
    That is how the whole `datacentre:` block of `wtc_datacentre_v1.yaml` reaches
    `DataCentreParams.from_library` without the curve loader knowing anything about data centres.
    It is also how a future work package can add a block without touching the loader.

## 3. The curve forms

### The idea

A damage function has to do three jobs: stay at zero in weather that does nothing, rise steeply
through the range where buildings actually fail, and flatten out below a total loss, because wind
cannot destroy a concrete slab or a buried conduit. A **logistic** curve with a threshold and an
asymptote does all three with four numbers. The other forms exist for cases the logistic cannot
cover: the calibrated aggregate curve, a curve whose midpoint depends on the value at risk, a curve
read off a table of observations, and a curve that follows another curve rather than the wind.

| Form | Damage ratio | Used for |
|---|---|---|
| `logistic` | \(0\) below `threshold`, else \(\text{scale} \big/ \big(1 + e^{-k(v - v_{50})}\big)\) | Every building and M&E curve |
| `emanuel` | \(v_n^3 / (1 + v_n^3)\) with \(v_n = \max(v - v_{\text{thresh}}, 0) / (v_{\text{half}} - v_{\text{thresh}})\) | The `UNK` fallback |
| `value_logistic` | The `logistic` shape, with \(v_{50}\) rising with the \(\log_{10}\) of location value | The legacy natcat 0.1 fallback; none shipped |
| `table` | Linear interpolation through \((x, y)\), clamped at both ends | Empirical curves; none shipped |
| `derived` | \(\min\big(\text{cap},\; a \cdot \mathrm{MDR}_{\text{parent}}^{\,b}\big)\) | Contents following the building envelope |

`emanuel` and `value_logistic` are the **aggregate** forms (`AGGREGATE_CURVE_FORMS`): curves fitted
on whole-storm losses over gridded exposure rather than on one building archetype. The library
treats them specially &#8212; no modifier may touch them, and they may only be fed `BuildingTIV`.

### Worked: the residential building curve

`wtc.building.RES` is `threshold` 45 kt, \(v_{50}\) 106.0 kt, \(k\) 0.097, `scale` 0.967. At 110 kt:

\[
\mathrm{MDR} = \frac{0.967}{1 + e^{-0.097\,(110 - 106)}} = \frac{0.967}{1 + e^{-0.388}} = 0.576
\]

A pooled collection of US single-family homes exposed to 110 kt loses, on average, **57.6 %** of
its building value. Across the range that matters:

| Wind (kt) | 60 | 80 | 100 | 120 | 140 |
|---|---|---|---|---|---|
| `wtc.building.RES` (logistic, cov 1) | 0.011 | 0.072 | 0.347 | 0.769 | 0.933 |
| `wtc.contents.RES` (derived, cov 3) | 0.004 | 0.040 | 0.286 | 0.777 | 0.989 |
| `wtc.fallback.UNK` (emanuel, any TIV) | 0.001 | 0.018 | 0.080 | 0.192 | 0.336 |

Three things to read off that table. The logistic is **steep**: residential damage goes from 7 % to
77 % between 80 and 120 kt, which is why a 10 kt error in the hazard matters more than a 10 % error
in the TIV. The derived contents curve **starts below and ends above** its parent, because the
Hazus contents model admits no contents damage until 20 % of the roof cover has gone, then catches
up fast once water is inside. And the calibrated fallback is **much flatter** than either, because
it is fitted on aggregate landfall losses over gridded exposure, where a single grid cell holds a
mixture of stock, most of which is not in the eyewall.

### `emanuel`: the calibrated aggregate fallback

The [calibrated fallback curve](calibration.md) is the cubic sigmoid of Emanuel (2011):

\[
v_n = \frac{\max(v - v_{\text{thresh}},\, 0)}{v_{\text{half}} - v_{\text{thresh}}},
\qquad
\mathrm{MDR}(v) = \frac{v_n^{3}}{1 + v_n^{3}}
\]

with \(v_{\text{thresh}}\) fixed at the literature 50 kt and \(v_{\text{half}}\) fitted to
163 kt. It is zero and continuous at the threshold, cubic in the wind excess, and saturates at 1.
The optional `v_half_slope` would let \(v_{\text{half}}\) rise with the \(\log_{10}\) of
location value, as `value_logistic` does; it is shipped at zero, so the curve does not depend on
tile value. Version `2.0` of this entry replaces the natcat 0.1 `value_logistic` curve, whose
parameters were fitted against a wind field that no longer exists; see
[Calibration](calibration.md#legacy-the-value-dependent-logistic).

### `derived`: contents that follow the building

A derived curve is a power law on its parent's damage ratio, not on the wind:

\[
\mathrm{MDR}_{\text{child}} = \min\big(\text{cap},\; a \cdot \mathrm{MDR}_{\text{parent}}^{\,b}\big)
\]

`wtc.contents.RES` has \(a\) 1.080, \(b\) 1.254, `cap` 0.99 and a parent of `wtc.building.RES`. At
110 kt the parent gives 0.576, so the contents ratio is
\(1.080 \times 0.576^{1.254} = 0.541\). The loader walks the whole chain at load time and raises on
a parent that is not in the library, or on a cycle, so a broken chain is never discovered in the
middle of an event set.

## 4. Modifiers

### The idea

A curve is fitted to a *pooled* stock. Two locations in that pool can still differ in a way the
portfolio knows about — a 1970s house and a 2015 house are not the same risk — and a modifier is
how that known difference is applied on top. It is a single multiplicative factor driven by one
exposure column, and it is versioned and sourced exactly like a curve, because a factor of 1.45 is
as much a model assumption as the curve it scales.

A modifier applies to every curve whose id matches one of its `applies_to`
[glob patterns](https://docs.python.org/3/library/fnmatch.html). There are two kinds:

- **`lookup`** — exact value to factor, e.g. `{1: 1.15, 2: 1.05, 3: 0.95, 4: 0.85}`;
- **`piecewise`** — bands with optional `min` and `max`, e.g.
  `[{min: 1, max: 1994, factor: 1.45}, {min: 2002, factor: 0.35}]`.

### Worked: year built on a residential building

`wtc.mod.year_built.RES` is a three-band piecewise table keyed on `YearBuilt`. Taking the same
residential location at 110 kt, where the base curve gives 0.576:

| `YearBuilt` | Band | Factor | Damage ratio |
|---|---|---|---|
| 1980 | pre-1995: 6d deck nails, toe-nailed roof-to-wall, no shutters | 1.45 | 0.835 |
| 1998 | 1995–2001: 8d nails and straps, still no shutters | 1.00 | 0.576 |
| 2010 | post-2002: I-Codes, secondary water resistance, shutters | 0.35 | 0.202 |
| blank or 0 | matches no band | 1.00 | 0.576 |

A post-2002 house takes **a quarter** of the damage a pre-1995 house does. That is the Hazus
opening-protection effect, already damped by about a third — see
[the derivation](data-centre-assumptions.md#10-year-built-modifier) for why.

Two behaviours worth knowing:

- **A missing column is a no-op, never an error.** A value that is absent, non-numeric or matches
  no band gets a factor of 1.0. A portfolio without `YearBuilt` loses the adjustment and nothing
  else.
- **The product is clipped at the curve's own asymptote**, not at 1.0. At 130 kt the base RES ratio
  is 0.881; \(\times 1.45\) would give 1.278, and the result is clipped to `scale` = 0.967. The
  asymptote is a statement about how much of the value wind can destroy at all, and no vintage
  changes that.

Modifier keys starting with `NatCat` are read through `Portfolio.ext()`; everything else through
`Portfolio.column()`.

!!! warning "No modifier may touch the calibrated fallback"
    The loader raises if a modifier's patterns match an aggregate curve (`emanuel` or
    `value_logistic`). That curve is fitted
    on aggregate losses over gridded LitPop exposure, so it already contains an implicit occupancy,
    construction and vintage mix. Adjusting it would double-count, and legacy losses would drift
    away from the [calibration](calibration.md) result.

## 5. Resolution: how a location finds its curve

### The idea

An OED portfolio is always partly unknown. Occupancy may be blank, construction usually is, and a
model that raised an exception on the first such row would be unusable. So the library resolves
from the **most specific key it has to the most general one that still means something**, and stops
at the first hit. A portfolio always gets a curve.

`CurveLibrary.get(peril, model_class, coverage, component=..., construction=...)` tries, in order:

1. **(class, coverage, component, construction)** — the fully specified key. A steel data-centre
   envelope, if such a curve existed.
2. **(class, coverage, component)** — drop construction. This is where the three data-centre
   components resolve: `(DC, 2, me_yard)` → `wtc.me.DC.yard`.
3. **(class, coverage)** — drop the component. `(COM, 1)` → `wtc.building.COM`.
4. **(UNK, coverage)** — the occupancy is unrecognised. Building damage comes from the calibrated
   `wtc.fallback.UNK`; contents from `wtc.contents.UNK`.
5. **`wtc.fallback.UNK`** — the safety net, and **only for coverages 1 and 2**.

Within each level the **first** matching entry in file order wins, so the order of the `curves:`
list is meaningful.

Step 4 deserves a note. `wtc.contents.UNK` exists precisely so that the contents of an unknown risk
are *not* charged the calibrated building curve. That curve is fitted on aggregate landfall losses
and already carries an implicit contents mix inside it; applying it to `ContentsTIV` as well would
count contents twice.

Step 5 is deliberately narrow. The fallback is a **building** curve, so it may stand in for
coverage 1 and — on the reading that appurtenant structures fail like the envelope they stand next
to — coverage 2. It may not stand in for contents, which have their own unknown-occupancy curve,
and it may not stand in for coverage 4. Business interruption is a
[downtime model](data-centre.md#5-downtime-and-availability-in-words), not a damage ratio; asking for
`(RES, 4)` raises a `KeyError` that says so rather than returning a plausible-looking number.

Two things the loss engine does on top of the library:

- **Coverage 2 (Other) is evaluated with the building curve**, because the library keys damage on
  the physical component rather than the accounting split.
- **Coverage 4 stays zero outside data centres**, because NatCat has no downtime model for ordinary
  property.

!!! note "Resolution happens once, not per location"
    `LibraryVulnerability.coverage_damage_ratio()` resolves the chain once per
    `(portfolio, coverage, component)`, caches a per-location curve index, and then evaluates one
    `np.unique` group per distinct curve. Walking the chain per location would dominate the run
    time of a 10,000-year event set, and a portfolio's classes never change.

## 6. Secondary uncertainty { #secondary-uncertainty }

### The idea

A damage function returns a **mean** damage ratio: the average share of value lost by a large
collection of similar risks at that intensity. A single building at 120 kt does not lose the mean.
It loses nothing, or a roof, or everything.

That spread has a name — *secondary uncertainty* — and it matters for one concrete reason:
insurance terms are non-linear. A deductible eats a small loss whole; a limit caps a large one. The
expected **gross** loss is therefore not the gross loss of the expected damage, and a model that
only ever books the mean will price a deductible wrong in one direction and a limit wrong in the
other.

### The distribution

NatCat draws the damage ratio from a **beta distribution whose mean is exactly the MDR** and whose
coefficient of variation is the `cv` the curve carries. With \(m\) the MDR and \(c\) the cv:

\[
\sigma = \min\big(c\,m,\; 0.8\sqrt{m(1-m)}\big),
\qquad
\nu = \frac{m(1-m)}{\sigma^{2}} - 1,
\qquad
\alpha = m\nu, \quad \beta = (1-m)\nu,
\qquad
\mathrm{DR} = F^{-1}_{\alpha,\beta}(u)
\]

### Worked: what a cv of 0.70 means

Take a residential location whose MDR is **0.30** and whose curve carries **cv 0.70** — that is
`wtc.building.RES` at roughly 97 kt. The standard deviation asked for is
\(0.70 \times 0.30 = 0.21\), comfortably under the cap of
\(0.8\sqrt{0.30 \times 0.70} = 0.367\). So \(\nu = 3.762\), \(\alpha = 1.129\),
\(\beta = 2.633\), and the damage ratio at that one location is distributed like this:

| Percentile | 10th | 25th | **50th** | 75th | 90th | 99th |
|---|---|---|---|---|---|---|
| Damage ratio | 0.053 | 0.127 | **0.262** | 0.440 | 0.609 | 0.839 |

The mean is still 0.300 — the median sits below it, as it does for any right-skewed loss
distribution. Read practically: at a mean damage ratio of 30 %, one location in ten loses under
5.3 % of its value and one in ten loses over 61 %. If that location carries a 10 % deductible, the
mean tells you nothing useful about how often the deductible is exhausted; the distribution does.

!!! note "Why the standard deviation is capped"
    No distribution on \([0, 1]\) with mean \(m\) can have a standard deviation above the Bernoulli
    limit \(\sqrt{m(1-m)}\), and approaching it makes the beta degenerate into a coin flip between
    the two ends. NatCat clamps at **0.8** of that limit, which keeps \(\nu \ge 0.5625\) and the
    draw a recognisable beta. The price is that where the requested cv would breach the limit —
    typically as the MDR approaches its asymptote — the *effective* cv is lower than asked. At
    MDR 0.6 with cv 0.70 the effective cv is 0.653. The mean is exact in every case.

    The same applies to the ceiling. A curve that saturates at `scale` 0.767 must not be pushed past
    0.767 by a random draw, so `beta_draw` samples `upper * Beta` with the beta's mean rescaled to
    `mdr / upper`.

### One uniform per location per event

The draw is done by **inverse transform**: \(\mathrm{DR} = F^{-1}(u)\) for a uniform \(u\). That
choice is what makes the draw shareable. The engine draws **one uniform per location per event**
and feeds the same \(u\) to every coverage and every component of that location (decision Q16).

A site whose building lands in the tail of its damage distribution therefore has its contents and
its M&E yard in the tail too, while different sites stay independent. This is the right shape:
within one building, the envelope, the contents and the outdoor plant all see the same gust, the
same debris field and the same water. Drawing them independently would let a site book a destroyed
roof and dry contents in the same event, and would quietly diversify away the within-site
correlation that drives large single-site losses.

Because \(F^{-1}\) is monotone in \(u\), the correlation this produces is **perfect rank
correlation** rather than an assumed copula. There is no correlation parameter to fit, and none to
get wrong.

### Switching it on

```python
from natcat.loss import LossEngine
from natcat.vulnerability import CurveLibrary, LibraryVulnerability, UncertaintyConfig

library = CurveLibrary.load()
engine = LossEngine(
    LibraryVulnerability(library),
    uncertainty=UncertaintyConfig(seed=7),   # enabled=False keeps the seed, runs deterministically
)
```

**Deterministic is the default.** With `uncertainty=None` the engine draws no uniforms and never
calls `beta_draw` at all, so results are reproducible without a seed and cost nothing extra.
`UncertaintyConfig(cv_override=...)` replaces every curve's cv for sensitivity tests.

## 7. Overriding the library

`CurveLibrary.load(path=None)` resolves, in order:

1. an explicit `path` (a YAML file, or a directory whose `*.yaml` and `*.yml` files are merged in
   sorted order);
2. the `NATCAT_CURVES` environment variable, same semantics;
3. the packaged `natcat/vulnerability/library/` directory.

```bash
NATCAT_CURVES=/path/to/my_curves python -c \
  "from natcat.vulnerability import CurveLibrary; print(CurveLibrary.load().version)"
```

An override is a **complete replacement, not a patch**. Three consequences:

- If it is to drive the data-centre model it must carry a `datacentre:` block too, otherwise
  `DataCentreParams.from_library` raises and says so.
- Merged files must agree about `schema_version` and the `intensity` block, and no two may declare
  the same top-level extra key. A disagreement is an error naming both files, not a silent
  last-one-wins.
- When several files are merged their `library_version` strings are joined with `+`, so a result
  always records which mixture produced it (`LossResult.library_version`).

## 8. Placeholder policy

Not every number in a new model is evidence-based, and pretending otherwise is the failure mode
this policy exists to prevent. Three states, distinguished by the `version` string:

| `version` | Meaning | On load |
|---|---|---|
| contains `placeholder` | **Not evidence-based.** A plausible shape put in place so the engine could be built | One aggregated `WARNING` naming every placeholder entry in use |
| `0.5-low-confidence` | Sourced, but resting on judgement or a handful of observations; `notes` says what would change it | Silent |
| `1.0` and up | Sourced and traceable to a named table, fit or filing | Silent |

Exactly **one placeholder remains in the curve library** — `wtc.mod.dc.tier`, the Uptime-tier
factor on the M&E yard — and one in the data-centre parameters — `value_split`, named by
`DataCentreParams.placeholder_groups`. A run that touches either is indicative only. That is why
the loader warns, why `DataCentreModel` warns whenever one of its parameter groups is a
placeholder, and why `LossResult` carries `library_version` so a stored result can always be traced
back to the curves that produced it.

In practice: compare portfolios that share a library version with each other, and do not read an
absolute number off a placeholder-tainted run.

---

## Reference

### Inspecting what a run used

```python
from natcat.vulnerability import CurveLibrary

library = CurveLibrary.load()
library.version                 # '2026.09.2'
library.placeholder_ids         # ('wtc.mod.dc.tier',)
library.provenance()            # id, kind, model_class, coverage, component, form,
                                # version, source, notes, placeholder
```

`provenance()` has one row per curve **and** per modifier, told apart by the `kind` column. A
modifier's `component` carries the exposure column it is keyed on, and its `form` the modifier
kind.

### Curves shipped at `2026.09.2`

| Curve id | Class | Cov | Component | Form | Version | cv | Provenance in one line |
|---|---|---|---|---|---|---|---|
| `wtc.building.RES` | RES | 1 | building | logistic | 1.0 | 0.70 | **High.** Hazus 5.1 `huDamLossFun` WSF1+WSF2 at \(z_0\) 0.35 m, logistic fit over 35–150 kt |
| `wtc.building.COM` | COM | 1 | building | logistic | 1.0 | 0.80 | **High.** Hazus MECBL+CECBL+SECBL (engineered low-rise) at \(z_0\) 0.35 m. Low-rise only |
| `wtc.building.IND` | IND | 1 | building | logistic | 1.0 | 0.85 | **High.** Hazus SPMB\* (pre-engineered metal) at \(z_0\) 0.15 m; shift \(v_{50}\) down ~7 kt for masonry warehouse |
| `wtc.contents.RES` | RES | 3 | contents | derived | 1.0 | 0.70 | **High.** Hazus contents-vs-building loss ratio, log-log fit; convex by construction |
| `wtc.contents.COM` | COM | 3 | contents | derived | 1.0 | 0.80 | **High.** Same method; the cap is the observed Hazus plateau |
| `wtc.contents.IND` | IND | 3 | contents | derived | 1.0 | 0.85 | **High.** Same method; near-linear — a metal building's contents wet as soon as the envelope goes |
| `wtc.building.DC.envelope` | DC | 1 | envelope | logistic | 1.0 | 0.50 | **Medium.** Hazus blend of hardened concrete/steel low-rise archetypes; no Hazus data-centre class exists. Dominant sensitivity is opening protection (5× at 100 kt) |
| `wtc.me.DC.yard` | DC | 2 | me_yard | logistic | 0.5-low-confidence | 0.60 | **Low** — the weakest curve in the library. Judgement between Hazus SPMB and the DC shell, checked against six FEMA MAT rooftop-HVAC observations; probably over-states yard damage |
| `wtc.contents.DC.it` | DC | 3 | it | derived | 0.5-low-confidence | 0.60 | **Low.** Judgement, raised above the Hazus contents relation because an energised IT hall is far less water-tolerant. The parameter most in need of claims data |
| `wtc.fallback.UNK` | UNK | 1 | — | emanuel | 2.0 | 0.50 | `EMANUEL_CALIBRATED_PARAMS`, fitted 2026-09-18: Emanuel (2011) cubic sigmoid, `v_thresh` fixed at 50 kt and `v_half` fitted to 163 kt on the seven wind-driven US landfalls. A **building** curve: it stands in for coverages 1 and 2 only, never contents or BI. No modifier may apply |
| `wtc.contents.UNK` | UNK | 3 | contents | derived | 0.5-low-confidence | 0.80 | **Low, by construction.** The Hazus commercial contents relation reused for an unknown occupancy, so that contents of an unknown risk are not charged the calibrated *building* curve |

### Modifiers shipped at `2026.09.2`

| Modifier id | Applies to | Key | Kind | Version | Provenance in one line |
|---|---|---|---|---|---|
| `wtc.mod.year_built.RES` | `wtc.building.RES` | `YearBuilt` | piecewise | 1.0 | **Medium.** Hazus configuration bundles by code era (pre-1995 / 1995–2001 / post-2002), damped by about a third |
| `wtc.mod.year_built.COM` | `wtc.building.COM` | `YearBuilt` | piecewise | 1.0 | **Medium.** Hazus shutters attribute as the code-era proxy, damped |
| `wtc.mod.year_built.IND` | `wtc.building.IND` | `YearBuilt` | piecewise | 0.5-low-confidence | **Low.** No year-built signal exists for metal buildings; deck *quality* dominates and the era mapping is a NatCat proxy |
| `wtc.mod.dc.tier` | `wtc.me.DC.yard` | `NatCatTier` | lookup | **0.1-placeholder** | **Unsourced.** The research found nothing tying Uptime tier to the wind capacity of outdoor plant and recommends a jurisdiction key instead |

Full derivations, brackets and open questions:
[Data-centre assumptions](data-centre-assumptions.md).

!!! warning "One open question affects every Hazus-derived curve above"
    The `intensity` block of `wtc_v1.yaml` records it. NatCat's hazard returns an unadjusted
    best-track wind — effectively a marine exposure — while the Hazus curves are fitted against
    open-terrain winds. If that reading is right, every \(v_{50}\) above should rise by 10–14 %.
    **No adjustment has been made.** See
    [assumptions §1](data-centre-assumptions.md#1-intensity-measure-and-the-gust-conversion).

## Related pages

- [Data-centre model](data-centre.md) — the three components and the downtime model
- [Data-centre assumptions](data-centre-assumptions.md) — parameter-by-parameter research
- [Data-centre portfolios](../user-guide/data-centre-portfolio.md) — building one and running it
- [Vulnerability](vulnerability.md) — the original two-class sigmoid, still available
- [Calibration](calibration.md) — how the `UNK` fallback curve was fitted
- [Notebook 06 — Curve-library playground](../notebooks/06_curve_library_playground.ipynb)
