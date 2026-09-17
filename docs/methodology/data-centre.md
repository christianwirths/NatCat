# Data-centre model

Vendor catastrophe models treat a data centre as a commercial building with expensive contents.
That misses what actually drives the loss. The shell of a purpose-built site is a hardened,
essentially windowless concrete or heavy-steel box and usually survives the wind; the outdoor
mechanical and electrical yard — standby generators, chillers, switchgear, transformers, fuel
tanks — usually does not; and the money is in the business interruption that follows when the
utility is out and the on-site plant cannot carry the site until it comes back.

NatCat therefore models OED occupancy `2306` ("IFM: Data Center") as **three interlinked
components** plus an explicit **downtime model** for business interruption, implemented in
`natcat.vulnerability.datacentre.DataCentreModel`. All times below are in days and all wind speeds
are 1-minute sustained at 10 m in knots.

| Component | Coverage | Curve id | What it is |
|---|---|---|---|
| Envelope | 1 (Building) | `wtc.building.DC.envelope` | Shell, roof and fit-out |
| M&E yard | 2 (Other) | `wtc.me.DC.yard` | Everything outdoors: generators, cooling plant, switchgear, tanks. Carries the tier modifier |
| IT contents | 3 (Contents) | `wtc.contents.DC.it` | Servers, storage, network; **derived** from the envelope damage ratio |
| Downtime | 4 (BI) | — | Not a damage curve: an availability model (below) |

The curves themselves live in the [curve library](curve-library.md); everything else — the value
split, the durations, the failure thresholds, the on-site power parameters and the tier defaults —
lives under the top-level `datacentre` key of
`natcat/vulnerability/library/wtc_datacentre_v1.yaml`, which the loader keeps verbatim on
`CurveLibrary.extra`.

## Value split

The submission reports coverage TIVs, not component values, so the model splits them. `OtherTIV`
is outdoor plant whatever the settings say, so it is *always* M&E value and its loss always lands
on coverage 2; what the `other_is_mande` flag decides is how `BuildingTIV` is read:

\[
(V_{\text{env}},\; V_{\text{me}}^{\text{bldg}}) =
\begin{cases}
(\text{BuildingTIV},\; 0), & \text{OtherTIV} > 0 \text{ and } \texttt{other\_is\_mande} \\[4pt]
(f_{\text{env}} \cdot \text{BuildingTIV},\; f_{\text{me}} \cdot \text{BuildingTIV}), & \text{otherwise}
\end{cases}
\]

\[
V_{\text{me}}^{\text{other}} = \text{OtherTIV},
\qquad V_{\text{it}} = \text{ContentsTIV}
\]

with \(f_{\text{env}} = 0.55\) and \(f_{\text{me}} = 0.45\). **Those two fractions are the one
remaining placeholder in the data-centre parameter set**: no public source splits data-centre
capex between shell and M&E plant (see [Parameters and provenance](#parameters-and-provenance)).
Turning `other_is_mande` off says "`BuildingTIV` already includes the M&E plant", not "the other
structures are worth nothing" — the flag itself is a convention still to be confirmed with an
industry reader.

## Damage

\[
\begin{aligned}
\mathrm{DR}_{\text{env}} &= \text{curve}(\texttt{wtc.building.DC.envelope})(v) \times \text{modifiers} \\
\mathrm{DR}_{\text{me}}  &= \text{curve}(\texttt{wtc.me.DC.yard})(v) \times \text{modifiers (incl. tier)} \\
\mathrm{DR}_{\text{it}}  &= \min\!\big(\text{cap}_{\text{it}},\; a_{\text{it}} \cdot \mathrm{DR}_{\text{env}}^{\,b_{\text{it}}}\big)
\end{aligned}
\]

Both wind curves are the library's logistic form, \( \text{MDR}(v) = 0\) below the threshold and
\(\text{scale} / (1 + e^{-k(v - v_{50})})\) above it. The IT contents follow the envelope rather
than the wind directly (decision Q14): water gets in when the envelope goes, and a hall of
energised equipment is far less tolerant of that than Hazus' generic contents model assumes.

Ground-up loss per OED coverage:

\[
\begin{aligned}
L_1 &= V_{\text{env}} \mathrm{DR}_{\text{env}} + V_{\text{me}}^{\text{bldg}} \mathrm{DR}_{\text{me}} \\
L_2 &= V_{\text{me}}^{\text{other}} \mathrm{DR}_{\text{me}} \\
L_3 &= V_{\text{it}} \mathrm{DR}_{\text{it}} \\
L_4 &= \frac{\text{BITIV}}{365} \cdot \text{BI days}
\end{aligned}
\]

so the M&E loss is reported under the coverage its value came from and the coverage columns stay
additive against the submitted TIVs.

## Downtime and availability

Business interruption is an explicit availability model, not a damage curve (decision Q4).

### Durations

\[
T_{\text{grid}}(v) =
\begin{cases}
0, & v < v_{\text{threshold}} \\[4pt]
\dfrac{T_{\max}}{1 + \exp\!\big(-k_{\text{grid}} (v - v_{50,\text{grid}})\big)}, & v \ge v_{\text{threshold}}
\end{cases}
\]

\[
T_x =
\begin{cases}
0, & \mathrm{DR}_x = 0 \\
\text{base}_x + \text{span}_x \cdot \mathrm{DR}_x^{\,\gamma_x}, & \text{otherwise}
\end{cases}
\qquad x \in \{\text{env}, \text{me}, \text{it}\}
\]

\[
F = \frac{\text{NatCatFuelHours}}{24}
\qquad
T_{\text{fuel}} =
\begin{cases}
0, & \text{power type } \texttt{none} \\
F + r_{\text{resupply}} \cdot \mathbb{1}[v < v_{\text{noresupply}}], & \texttt{diesel} \\
\infty, & \texttt{gas\_turbine},\ \texttt{mixed}
\end{cases}
\]

!!! note "Amendment 1: the grid curve is cut off below tropical-storm force"
    \(T_{\text{grid}}\) is zero below `grid.threshold_kt` (34 kt). This is a **required change of
    model form**, not a fitted parameter: the bare logistic has a non-zero floor — 0.21 d at no
    wind at all and 0.54 d at 20 kt — so without the cut-off every location inside the footprint
    of every storm books a few spurious hours of outage, and those hours dominate the BI of a
    large, low-intensity event. The onset sits at tropical-storm force, which is roughly the
    design wind of a distribution pole.

### Functional state of each component

\[
S_{\text{me}}(t) =
\begin{cases}
1 - \min\!\left(1, \dfrac{\mathrm{DR}_{\text{me}}}{d_{\text{me,fail}}}\right), & t < T_{\text{me}} \\[8pt]
1, & t \ge T_{\text{me}}
\end{cases}
\qquad
Q_x(t) =
\begin{cases}
1 - \min\!\left(1, \dfrac{\mathrm{DR}_x}{d_{x,\text{fail}}}\right), & t < T_x \\[8pt]
1, & t \ge T_x
\end{cases}
\]

for \(x \in \{\text{it}, \text{env}\}\).

!!! note "Amendment 2: repairing the yard brings the on-site plant back"
    \(S_{\text{me}}\) is **time-dependent**: a damaged yard carries only its surviving share of
    the load until it is repaired at \(T_{\text{me}}\), and the full load afterwards. A site whose
    generators are wrecked but whose fuel and grid outage both outlast the repair therefore gets
    its on-site power back at \(T_{\text{me}}\) instead of staying derated for the whole outage.
    \(T_{\text{me}}\) is already one of the breakpoints, so the piecewise-constant integral picks
    the step up for free.

### Power and availability

\[
P(t) =
\begin{cases}
1, & t \ge T_{\text{grid}} \\
c_0 \cdot S_{\text{me}}(t), & \tau_{\text{sw}} \le t \le T_{\text{fuel}} \\
0, & \text{otherwise}
\end{cases}
\qquad
A(t) = \min\big(P(t),\, Q_{\text{it}}(t),\, Q_{\text{env}}(t)\big)
\]

where \(c_0\) is `NatCatOnsiteCapacityFrac`, the share of the IT load the on-site plant can carry,
and \(\tau_{\text{sw}}\) is `onsite.switch_days` — not the electrical transfer time (seconds) but
the expected recovery of IT service after a power event.

### The BI integral

\[
\text{BI days} = \int_{W}^{W + \text{BIPOI}} \big(1 - A(t)\big)\, \mathrm{d}t ,
\qquad W = \text{BIWaitingPeriod},
\qquad
L_4 = \frac{\text{BITIV}}{365} \cdot \text{BI days}
\]

\(A(t)\) is piecewise constant with at most **nine breakpoints** per location — \(0\),
\(\tau_{\text{sw}}\), \(T_{\text{fuel}}\), \(T_{\text{grid}}\), \(T_{\text{env}}\),
\(T_{\text{me}}\), \(T_{\text{it}}\) and the two ends of the indemnity window — so the integral is
evaluated *exactly*: the breakpoints are clipped to \([W, W + \text{BIPOI}]\), sorted, and \(A\) is
evaluated at the interval midpoints, vectorised across the whole portfolio with no Python loop over
locations.

## Tier defaults

Real submissions leave the [natcat extension columns](../user-guide/data-model.md#extension-columns)
half empty, so each column is filled independently from the Uptime-Institute tier: a location may
state its fuel autonomy and say nothing about capacity. A blank `NatCatTier` uses the `unknown`
row, which sits between Tiers II and III — what most colocation stock is.

| `NatCatTier` | `NatCatOnsitePowerType` | `NatCatOnsiteCapacityFrac` | `NatCatFuelHours` | Runtime-limited |
|---|---|---|---|---|
| 1 | `diesel` | 0.70 | 12 | yes |
| 2 | `diesel` | 1.00 | 24 | yes |
| 3 | `diesel` | 1.00 | 48 | no |
| 4 | `diesel` | 1.00 | 72 | no |
| blank | `diesel` | 0.90 | 36 | no |

The Uptime Topology standard makes an engine generator mandatory even at Tier I, which is why
Tier I is diesel at \(c_0 = 0.70\) rather than no standby plant at all; an enterprise server room
with no generator is written as `NatCatOnsitePowerType = none`. `runtime_limited` is documentation
only — the model does not yet represent the Tier I/II limit on consecutive running hours, which is
a first-order distinction in a 20-day outage.

## What is deliberately simple

The model is a first pass at an occupancy no public model covers; these are the simplifications it
makes on purpose, each with the evidence behind it in
[Data-centre assumptions](data-centre-assumptions.md).

- **Site wind is a proxy for the regional grid outage.** The grid goes down because of damage over
  a wide area, not at the data centre itself, but the model reads \(T_{\text{grid}}\) off the wind
  at the single site point (decision Q23). A ring-of-points estimate is a follow-up ticket. The
  residual scatter around the researched curve is about a factor of two either way, driven by
  transmission topology, utility hardening and water access, and there is no exposure field to key
  a regional multiplier on.
- **Fuel resupply is a fixed grant, not a logistics model.** A diesel site whose site wind stayed
  below `v_noresupply_kt` simply runs `resupply_days` longer; above it, nothing arrives and the
  site runs on what is in the tank. Real post-storm fuel logistics is bimodal — contracted sites
  with pre-positioned trucks do far better, water-access-only sites far worse — and the binding
  constraint is usually the last hundred metres (flooded basement pumps, bulk tanks), not regional
  supply.
- **No cooling or make-up-water term.** Loss of the cooling plant with power intact stops a site
  outright, and loss of municipal make-up water stops a water-cooled one; both are smuggled into
  `d_me_fail` rather than modelled. That is why `d_me_fail` sits at 0.45 rather than at the ~0.6
  that generators, switchgear and tanks alone would justify.
- **No generator reliability term.** The on-site plant is assumed to work if it is undamaged.
  Operator surveys put generator failure at 27–28 % and **transfer-switch failure at 34–36 %** of
  power-related outages, and 41 % of Sandy-affected hospitals that lost utility power found their
  backup generators unreliable. None of that is represented: the transfer is instantaneous at
  \(\tau_{\text{sw}}\) and always succeeds.
- **One occupancy, one peril.** Coverage 4 is zero for every non-data-centre location, because
  NatCat has no downtime model for ordinary property. Storm surge and flood — which take out
  basement switchgear and fuel systems, as Sandy showed — are not modelled at all.

## Parameters and provenance

Every number below comes from the WP6 research package (17 September 2026) and is written up
parameter by parameter — analogue, source, derivation, confidence, and what would change it — in
**[Data-centre assumptions](data-centre-assumptions.md)**. The live values are those in
`natcat/vulnerability/library/wtc_datacentre_v1.yaml` (`library_version: 2026.09.2`,
`datacentre.version: 1.0`) and, for the three curves,
`natcat/vulnerability/library/wtc_v1.yaml` (same library version). The table below is a static
rendering of that file; `DataCentreModel().describe()` prints the set actually in use, with each
parameter's `source` and `notes`.

### Damage curves

| Curve | Form | Parameters | cv | Version | Confidence |
|---|---|---|---|---|---|
| `wtc.building.DC.envelope` | logistic | threshold 55 kt, \(v_{50}\) 121.9 kt, \(k\) 0.082, scale 0.672 | 0.50 | 1.0 | medium — Hazus blend of hardened low-rise concrete/steel archetypes; no Hazus data-centre class exists |
| `wtc.me.DC.yard` | logistic | threshold 45 kt, \(v_{50}\) 112.0 kt, \(k\) 0.075, scale 0.75 | 0.60 | 0.5-low-confidence | **low** — the weakest curve in the library; anchored on six FEMA MAT observations of *rooftop HVAC*, so it probably over-states yard damage |
| `wtc.contents.DC.it` | derived from the envelope | \(a\) 1.60, \(b\) 1.05, cap 0.85 | 0.60 | 0.5-low-confidence | **low** — the parameter most in need of real claims data |

### Downtime parameters

| Group | Parameter | Value | Confidence |
|---|---|---|---|
| `value_split` | `envelope` / `mande` | 0.55 / 0.45 | **placeholder** — no public capex split was found |
| | `other_is_mande` | `true` | convention, to be confirmed |
| `it_contents` | `a` / `b` / `cap` | 1.60 / 1.05 / 0.85 | low (informational copy of the curve above) |
| `grid` | `T_max` | 30 d | medium — four mainland events converge on 28–35 d to near-complete restoration |
| | `v50` | 105 kt | medium — solved from two Hurricane Ida parish anchors |
| | `k` | 0.047 /kt | **low** — constrained by only two points |
| | `threshold_kt` | 34 kt | medium — outage-prediction literature puts onset at tropical-storm force |
| `restoration` | `envelope` base / span / γ | 2 d / 200 d / 0.80 | medium — shape from Hazus loss-of-use, span cut to ~40 % (weathertight, not reinstated) |
| | `mande` base / span / γ | 3 d / 270 d / 0.70 | low — published equipment lead times, discounted for rental plant |
| | `it` base / span / γ | 7 d / 180 d / 0.70 | **low** — judgement; no source publishes a server replacement lead time |
| `failure_thresholds` | `d_me_fail` | 0.45 | low — carries cooling failure as well as power failure |
| | `d_it_fail` | 0.70 | low — a site loses more service than it loses servers |
| | `d_env_fail` | 0.30 | medium — anchored on the Hazus 6 %-building-loss loss-of-function statement |
| `onsite` | `switch_days` | 0.17 d (4 h) | medium — Uptime TUI3026F measured IT recovery, *not* the electrical transfer time |
| | `resupply_days` | 3 d | medium — bounded by post-Sandy fuel logistics |
| | `v_noresupply_kt` | 64 kt | **low** — judgement: hurricane-force wind at the site |
| `tier_defaults` | see the [table above](#tier-defaults) | | medium — Uptime Tier Standard: Topology, corroborated by ANSI/TIA-942-B and filings |

!!! warning "These are research values, not calibrated parameters"
    The library loader logs one aggregated warning naming every entry whose `version` contains
    `placeholder`, and `DataCentreModel` warns when any of its parameter groups is one —
    `DataCentreParams.placeholder_groups` names them, and for the shipped set that is
    `('value_split',)`. Entries tagged `0.5-low-confidence` *are* sourced but rest on judgement or a handful of
    observations. Losses from them are indicative: compare data-centre portfolios with each other
    rather than reading absolute numbers off them. There are no OED-native calibration cases yet
    — the [calibration](calibration.md) fit behind the `UNK` fallback curve is on gridded LitPop
    exposure and does not touch these.

## Related pages

- [Curve library](curve-library.md) — the YAML schema, the fallback chain and secondary uncertainty
- [Data-centre assumptions](data-centre-assumptions.md) — the full parameter-by-parameter research write-up
- [Data-centre portfolios](../user-guide/data-centre-portfolio.md) — how to build one and run it
- [Financial terms](../user-guide/financial-terms.md) — ground-up to gross
- [Limitations & validation](limitations.md)
