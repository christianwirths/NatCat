# Curve library

A catastrophe model is only as credible as the provenance of its damage functions, and hard-coded
Python constants make that provenance invisible. NatCat's wind vulnerability therefore lives in
versioned YAML files under `natcat/vulnerability/library/`, where **every entry carries its own
`source`, `version` and `notes`**, keyed by `(peril, model class, coverage, component)`.

`natcat.vulnerability.curve_library` loads them into three objects:

| Object | What it is |
|---|---|
| `Curve` | One damage function, in one of four forms |
| `ModifierTable` | A multiplicative adjustment keyed on an exposure column, applied to the curves whose id matches a glob pattern |
| `CurveLibrary` | The loaded set, with an index, validation and a fallback chain |
| `LibraryVulnerability` | The `VulnerabilityModel` that evaluates a library over a [`Portfolio`](../user-guide/data-model.md#portfolio-oed) |

The packaged library is `wtc_v1.yaml` (the curves) plus `wtc_datacentre_v1.yaml` (the
[data-centre](data-centre.md) parameters); both are at `library_version: 2026.09.2`.

## File schema

```yaml
schema_version: 1
library_version: "2026.09.2"
peril: WTC
intensity: {measure: wind_speed_1min_10m, unit: kt}

curves:
  - id: wtc.building.COM        # unique across the whole library
    model_class: COM            # RES | COM | IND | DC | UNK
    coverage: 1                 # OED coverage code: 1 building, 2 other, 3 contents, 4 BI
    component: building         # optional sub-component, e.g. envelope / me_yard / it
    construction: STEEL         # optional: WOOD | MASONRY | RC | STEEL | UNK
    form: logistic
    params: {threshold: 55.0, v50: 114.6, k: 0.078, scale: 0.767}
    uncertainty: {family: beta, cv: 0.80}
    source: "FEMA Hazus huDamLossFun ... (accessed 2026-09-17)"
    version: "1.0"
    notes: "Confidence high. Caveat: ..."

modifiers:
  - id: wtc.mod.dc.tier
    applies_to: ["wtc.me.DC.yard"]   # fnmatch globs against curve ids
    key: NatCatTier                  # an OED column or a NatCat* extension column
    kind: lookup                     # lookup | piecewise
    table: {1: 1.15, 2: 1.05, 3: 0.95, 4: 0.85}
    source: "..."
    version: "0.1-placeholder"
    notes: "..."
```

`id`, `model_class`, `coverage`, `form`, `params`, `source`, `version` and `notes` are **required
on every curve** (`notes` may be empty, but the key must be there); `id`, `applies_to`, `key`,
`kind`, `table`, `source`, `version` and `notes` are required on every modifier. A missing key is a
load-time `ValueError` naming the entry and the file — provenance cannot be forgotten by accident.

Any top-level key the loader does not recognise is kept verbatim on `CurveLibrary.extra`. That is
how the whole `datacentre:` parameter block of `wtc_datacentre_v1.yaml` reaches
`DataCentreParams.from_library` without the curve loader knowing anything about data centres.

## Curve forms

| Form | Damage ratio | Used for |
|---|---|---|
| `logistic` | \(0\) below `threshold`, else \(\text{scale} \big/ \big(1 + e^{-k(v - v_{50})}\big)\) | Every building and M&E curve |
| `value_logistic` | The [calibrated value-dependent curve](calibration.md): \(v_{50}\) rises with \(\log\) of location value | The `UNK` fallback only |
| `table` | Linear interpolation through \((x, y)\), clamped at both ends | Empirical curves; none shipped |
| `derived` | \(\min\big(\text{cap},\, a \cdot \mathrm{MDR}_{\text{parent}}^{\,b}\big)\) | Contents following the building envelope |

`derived` curves name their parent in `derived_from`. The loader walks the chain at load time and
raises on a parent that is not in the library or on a cycle, so a broken chain is never discovered
mid-run.

## Modifiers

A modifier multiplies the damage ratio of every curve whose id matches one of its `applies_to`
[glob patterns](https://docs.python.org/3/library/fnmatch.html), and the product is clipped to
\([0, 1]\). Two kinds:

- `lookup` — exact value to factor, e.g. `{1: 1.15, 2: 1.05, 3: 0.95, 4: 0.85}`;
- `piecewise` — bands with optional `min`/`max`, e.g.
  `[{min: 1, max: 1994, factor: 1.45}, {min: 2002, factor: 0.35}]`.

A value that is missing, non-numeric or matches no entry gets a factor of `1.0`, so an absent
column is simply a no-op — a portfolio without `YearBuilt` loses nothing but the adjustment.
Modifier keys starting with `NatCat` are read through `Portfolio.ext()`, everything else through
`Portfolio.column()`.

!!! warning "No modifier may touch the calibrated fallback"
    The loader raises if a modifier's patterns match a `value_logistic` curve. That curve is
    fitted on aggregate losses over gridded LitPop exposure, so it already contains an implicit
    occupancy, construction and vintage mix; adjusting it would double-count, and legacy losses
    would drift away from the [calibration](calibration.md) result.

## Resolution and fallback chain

`CurveLibrary.get(peril, model_class, coverage, component=..., construction=...)` walks from the
most specific key to the most general, so a portfolio always gets a curve:

```text
(class, coverage, component, construction)
  → (class, coverage, component)
  → (class, coverage)
  → (UNK, coverage)
  → wtc.fallback.UNK
```

Within each level the **first** matching entry in file order wins. The `(UNK, coverage)` step is
where an unrecognised occupancy lands: its building damage comes from the calibrated
value-dependent curve and its contents from `wtc.contents.UNK`, a derived curve that exists
precisely so that contents are *not* charged the calibrated building curve, which already carries
an implicit contents mix inside it. The last step is the safety net of last resort: a coverage no
curve covers at all lands on `wtc.fallback.UNK` rather than raising.

`LibraryVulnerability.coverage_damage_ratio()` resolves this once per
`(portfolio, coverage, component)` and caches a per-location curve index, then evaluates one
`np.unique` group per distinct curve — resolving the chain per location would dominate the run time
of an event set, and a portfolio's classes never change.

Two things the [loss engine](../user-guide/data-centre-portfolio.md) does on top of the library:
coverage 2 (Other) is evaluated with the **building** curve, because the library keys damage on the
physical component rather than the accounting split — appurtenant structures fail like the envelope
they stand next to — and coverage 4 (BI) stays zero outside data centres.

## Overriding the library

`CurveLibrary.load(path=None)` resolves, in order:

1. an explicit `path` (a YAML file, or a directory whose `*.yaml` files are merged in sorted order);
2. the `NATCAT_CURVES` environment variable, same semantics;
3. the packaged `natcat/vulnerability/library/` directory.

```bash
NATCAT_CURVES=/path/to/my_curves python -c \
  "from natcat.vulnerability import CurveLibrary; print(CurveLibrary.load().version)"
```

An override is a complete replacement, not a patch: if it is to drive the data-centre model it must
carry a `datacentre:` block too, otherwise `DataCentreParams.from_library` raises and says so. When
several files are merged, their `library_version` strings are joined with `+`, so a result always
records which mixture produced it (`LossResult.library_version`).

## Secondary uncertainty

A damage function returns a **mean** damage ratio: the average share of value lost by a large
collection of similar risks at that intensity. A single building at 120 kt does not lose the mean —
it loses nothing, or a roof, or everything. That spread matters because insurance terms are
non-linear: a deductible eats a small loss whole and a limit caps a large one, so the expected
*gross* loss is not the gross loss of the expected damage.

NatCat samples the spread from a **beta distribution whose mean is exactly the MDR** and whose
coefficient of variation is the `uncertainty.cv` of the curve. With \(m\) the MDR and \(c\) the cv:

\[
\sigma = \min\big(c\,m,\; \sqrt{m(1-m)}\big),
\qquad
\nu = \frac{m(1-m)}{\sigma^{2}} - 1,
\qquad
\alpha = m\nu, \quad \beta = (1-m)\nu,
\qquad
\mathrm{DR} = F^{-1}_{\alpha,\beta}(u)
\]

The standard deviation is capped just below the Bernoulli limit \(\sqrt{m(1-m)}\), beyond which no
distribution on \([0,1]\) with that mean can go. Degenerate cases — \(m\) of 0 or 1, a non-positive
cv, a non-finite \(u\) — return the mean unchanged.

Sampling is by inverse transform, which is what makes the draw shareable: **the engine draws one
uniform \(u\) per location per event** and feeds it to every coverage and component of that
location (decision Q16). A site whose building is in the tail of its damage distribution therefore
has its contents and its M&E yard in the tail too, while different sites stay independent. Because
\(F^{-1}\) is monotone in \(u\), that correlation is perfect rank correlation rather than an
assumed copula.

```python
from natcat.loss import LossEngine
from natcat.vulnerability import CurveLibrary, LibraryVulnerability, UncertaintyConfig

library = CurveLibrary.load()
engine = LossEngine(
    LibraryVulnerability(library),
    uncertainty=UncertaintyConfig(seed=7),          # enabled=False keeps the seed, runs deterministically
)
```

**Deterministic is the default.** With `uncertainty=None` the engine draws no uniforms and never
calls `beta_draw` at all, so results are reproducible without a seed and cost nothing extra;
`UncertaintyConfig(cv_override=...)` replaces every curve's cv for sensitivity tests.

## Provenance

```python
from natcat.vulnerability import CurveLibrary

library = CurveLibrary.load()
library.version                 # '2026.09.2'
library.provenance()            # id, kind, model_class, coverage, component, form, version, source, notes, placeholder
```

`provenance()` has one row per curve **and** per modifier — a year-built factor is as much a model
assumption as the curve it scales — told apart by the `kind` column; a modifier's `component`
carries the exposure column it is keyed on and its `form` the modifier kind.

The packaged library as of `2026.09.2`:

| Curve id | Class | Cov | Component | Form | Version | cv | Provenance in one line |
|---|---|---|---|---|---|---|---|
| `wtc.building.RES` | RES | 1 | building | logistic | 1.0 | 0.70 | **High.** Hazus 5.1 `huDamLossFun` WSF1+WSF2 at \(z_0\) 0.35 m, logistic fit over 35–150 kt |
| `wtc.building.COM` | COM | 1 | building | logistic | 1.0 | 0.80 | **High.** Hazus MECBL+CECBL+SECBL (engineered low-rise) at \(z_0\) 0.35 m. Low-rise only |
| `wtc.building.IND` | IND | 1 | building | logistic | 1.0 | 0.85 | **High.** Hazus SPMB* (pre-engineered metal) at \(z_0\) 0.15 m; shift \(v_{50}\) down ~7 kt for masonry warehouse |
| `wtc.contents.RES` | RES | 3 | contents | derived | 1.0 | 0.70 | **High.** Hazus contents-vs-building loss ratio, log-log fit; convex by construction |
| `wtc.contents.COM` | COM | 3 | contents | derived | 1.0 | 0.80 | **High.** Same method; the cap is the observed Hazus plateau |
| `wtc.contents.IND` | IND | 3 | contents | derived | 1.0 | 0.85 | **High.** Same method; near-linear — a metal building's contents wet as soon as the envelope goes |
| `wtc.building.DC.envelope` | DC | 1 | envelope | logistic | 1.0 | 0.50 | **Medium.** Hazus blend of hardened concrete/steel low-rise archetypes; no Hazus data-centre class exists. Dominant sensitivity is opening protection (5× at 100 kt) |
| `wtc.me.DC.yard` | DC | 2 | me_yard | logistic | 0.5-low-confidence | 0.60 | **Low** — the weakest curve in the library. Judgement between Hazus SPMB and the DC shell, checked against six FEMA MAT rooftop-HVAC observations; probably over-states yard damage |
| `wtc.contents.DC.it` | DC | 3 | it | derived | 0.5-low-confidence | 0.60 | **Low.** Judgement, raised above the Hazus contents relation because an energised IT hall is far less water-tolerant. The parameter most in need of claims data |
| `wtc.fallback.UNK` | UNK | 1 | — | value_logistic | 1.0 | 0.50 | `CALIBRATED_PARAMS`, fitted 2026-09-09 against 19 US landfalls. A **building** curve: it stands in for coverages 1 and 2 only, never contents or BI. No modifier may apply |
| `wtc.contents.UNK` | UNK | 3 | contents | derived | 0.5-low-confidence | 0.80 | **Low, by construction.** The Hazus commercial contents relation reused for an unknown occupancy, so that contents of an unknown risk are not charged the calibrated *building* curve — which already carries an implicit contents mix and would double-count |

| Modifier id | Applies to | Key | Kind | Version | Provenance in one line |
|---|---|---|---|---|---|
| `wtc.mod.year_built.RES` | `wtc.building.RES` | `YearBuilt` | piecewise | 1.0 | **Medium.** Hazus configuration bundles by code era (pre-1995 / 1995–2001 / post-2002), damped by about a third |
| `wtc.mod.year_built.COM` | `wtc.building.COM` | `YearBuilt` | piecewise | 1.0 | **Medium.** Hazus shutters attribute as the code-era proxy, damped |
| `wtc.mod.year_built.IND` | `wtc.building.IND` | `YearBuilt` | piecewise | 0.5-low-confidence | **Low.** No year-built signal exists for metal buildings; deck *quality* dominates and the era mapping is a NatCat proxy |
| `wtc.mod.dc.tier` | `wtc.me.DC.yard` | `NatCatTier` | lookup | **0.1-placeholder** | **Unsourced.** The research found nothing tying Uptime tier to the wind capacity of outdoor plant and recommends a jurisdiction key instead |

Full derivations, brackets and open questions: [Data-centre assumptions](data-centre-assumptions.md).
The intensity block of `wtc_v1.yaml` also records an open question that affects every Hazus-derived
curve above — NatCat's hazard returns an unadjusted best-track wind (effectively marine exposure)
while the curves are fitted against open-terrain winds, so if that reading is right every \(v_{50}\)
should rise by 10–14 %. No adjustment has been made.

## Placeholder policy

Three states, distinguished by the `version` string:

| `version` | Meaning | On load |
|---|---|---|
| contains `placeholder` | **Not evidence-based.** A plausible shape put in place so the engine could be built | One aggregated `WARNING` naming every placeholder entry in use |
| `0.5-low-confidence` | Sourced, but resting on judgement or a handful of observations; `notes` says what would change it | Silent |
| `1.0` and up | Sourced and traceable to a named table, fit or filing | Silent |

Exactly one placeholder remains in the curve library (`wtc.mod.dc.tier`) and one in the data-centre
parameters (`value_split`, named by `DataCentreParams.placeholder_groups`). A run that touches
either is indicative only, which is why the loader warns, `DataCentreModel` warns whenever one of
its parameter groups is a placeholder, and `LossResult` carries `library_version` so a stored
result can always be traced back to the curves that produced it.

## Related pages

- [Data-centre model](data-centre.md) — the three components and the downtime model
- [Data-centre assumptions](data-centre-assumptions.md) — parameter-by-parameter research
- [Vulnerability](vulnerability.md) — the original two-class sigmoid, still available
- [Calibration](calibration.md) — how the `UNK` fallback curve was fitted
