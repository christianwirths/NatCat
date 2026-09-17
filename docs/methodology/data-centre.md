# Data-centre model

## What this is

Vendor catastrophe models treat a data centre as a commercial building with expensive contents.
That misses what actually drives the loss.

The shell of a purpose-built site is a hardened, essentially windowless concrete or heavy-steel
box, and it usually survives the wind. The outdoor mechanical and electrical yard — standby
generators, chillers, switchgear, transformers, fuel tanks — usually does not. And the money is in
the **business interruption** that follows when the utility is out and the on-site plant cannot
carry the site until it comes back. In the case record behind this model, no purpose-built data
centre is documented as having lost its shell to hurricane wind; every documented outage was a
power, fuel or cooling failure.

NatCat therefore models OED occupancy `2306` ("IFM: Data Center") as **three interlinked physical
components** plus an explicit **downtime model** for business interruption. The implementation is
`natcat.vulnerability.datacentre.DataCentreModel`.

!!! tip "How to read this page"
    Section 1 names the three components. **Section 2 is a complete worked example** — one site,
    one wind speed, every number from the wind to the final loss, with a table per step. If you
    read nothing else, read that. Sections 3–5 then take each stage on its own and explain the
    parameters in words before the symbols. Section 6 covers the tier defaults and the NatCat
    extension columns; section 7 says what the model deliberately does not do, and what each
    omission is worth in your numbers. The **[Reference](#reference)** at the end is the parameter
    table with confidences.

    Conventions throughout: **all times are in days**, all wind speeds are **1-minute sustained at
    10 m in knots**, all values are in portfolio currency.

## 1. The three components

| Component | Coverage | Curve id | What it physically is |
|---|---|---|---|
| **Envelope** | 1 (Building) | `wtc.building.DC.envelope` | Shell, roof and fit-out |
| **M&E yard** | 2 (Other) | `wtc.me.DC.yard` | Everything outdoors: generators, cooling plant, switchgear, transformers, tanks. Carries the tier modifier |
| **IT contents** | 3 (Contents) | `wtc.contents.DC.it` | Servers, storage, network. **Derived** from the envelope damage ratio, not from the wind |
| **Downtime** | 4 (BI) | — | Not a damage curve at all: an availability model |

The chain from a wind speed to a loss runs like this:

```text
                        ┌──────────────┐
   wind v (kt) ────────▶│ DR_envelope  │────────────────────────────┐
        │               └──────┬───────┘                            │
        │                      │ (contents follow the envelope)     │
        │               ┌──────▼───────┐                            │
        │               │   DR_IT      │──────────────┐             │
        │               └──────────────┘              │             │
        │               ┌──────────────┐              │             │
        ├──────────────▶│   DR_M&E     │──────┐       │             │
        │               └──────────────┘      │       │             │
        │                                     ▼       ▼             ▼
        │                           ╔═══════════════════════════════════╗
        │                           ║ value split → losses L1, L2, L3   ║
        │                           ╚═══════════════════════════════════╝
        │
        │               ┌──────────────┐   ┌──────────────────┐
        └──────────────▶│   T_grid     │──▶│                  │
                        └──────────────┘   │   availability   │   ┌──────────┐
   NatCatFuelHours ────▶   T_fuel      ──▶ │      A(t)        │──▶│ BI days  │──▶ L4
                        ┌──────────────┐   │ = min(P,Q_it,    │   └──────────┘
   DR_x ───────────────▶│ T_env, T_me, │──▶│        Q_env)    │
                        │ T_it         │   └──────────────────┘
                        └──────────────┘
```

The curves themselves live in the [curve library](curve-library.md). Everything else — the value
split, the durations, the failure thresholds, the on-site power parameters and the tier defaults —
lives under the top-level `datacentre` key of
`natcat/vulnerability/library/wtc_datacentre_v1.yaml`, which the loader keeps verbatim on
`CurveLibrary.extra`.

## 2. One site, end to end

Everything below is computed with the shipped library `2026.09.2`. You can reproduce it line for
line.

**The site.** A single-location portfolio, taken from the example file in the
[data-centre portfolio guide](../user-guide/data-centre-portfolio.md#building-one):

| Field | Value | Meaning |
|---|---|---|
| `OccupancyCode` | 2306 | IFM: Data Center — the only thing that marks it |
| `BuildingTIV` | 40,000,000 | one building value; no separate `OtherTIV` |
| `OtherTIV` | 0 | — |
| `ContentsTIV` | 60,000,000 | the IT fleet |
| `BITIV` | 15,000,000 | **annualised** BI value |
| `BIPOI` | 365 | period of indemnity, days |
| `BIWaitingPeriod` | 0 | days before cover starts |
| `NatCatTier` | 3 | Uptime Tier III |
| `NatCatOnsitePowerType` | `diesel` | standby generation |
| `NatCatOnsiteCapacityFrac` | 1.00 | the plant can carry the whole IT load |
| `NatCatFuelHours` | 48 | fuel autonomy |

**The event.** The footprint puts **120 kt** at the site — a strong Category 3 at landfall.

### Step 1 — three damage ratios

The envelope and the yard are read straight off their logistic curves. The IT contents follow the
envelope, not the wind.

| Component | Curve | Evaluation | DR |
|---|---|---|---|
| Envelope | logistic, `threshold` 55, \(v_{50}\) 121.9, \(k\) 0.082, `scale` 0.672 | \(0.672 / (1 + e^{-0.082(120-121.9)})\) | **0.3099** |
| M&E yard | logistic, `threshold` 45, \(v_{50}\) 112.0, \(k\) 0.075, `scale` 0.75 | \(0.75 / (1 + e^{-0.075(120-112)}) = 0.4842\), then × 0.95 (tier III modifier) | **0.4600** |
| IT contents | derived, \(a\) 1.60, \(b\) 1.05, `cap` 0.85 | \(\min(0.85,\; 1.60 \times 0.3099^{1.05})\) | **0.4676** |

The yard is the most damaged component and the shell the least, which is the whole point of
splitting them.

### Step 2 — split the value

The submission reports one `BuildingTIV`, not a shell value and a plant value, so the model splits
it 55 / 45.

| Component | Value | From |
|---|---|---|
| Envelope | 22,000,000 | 0.55 × `BuildingTIV` |
| M&E yard | 18,000,000 | 0.45 × `BuildingTIV` (plus `OtherTIV`, here zero) |
| IT contents | 60,000,000 | `ContentsTIV` |

**Those two fractions are the one remaining placeholder in the data-centre parameter set.** See
[§7](#value-split-placeholder) for what that is worth in this number.

### Step 3 — property loss per coverage

| Coverage | Calculation | Ground-up loss |
|---|---|---|
| 1 Building | 22,000,000 × 0.3099 + 18,000,000 × 0.4600 | **15,097,867** |
| 2 Other | `OtherTIV` is zero here | **0** |
| 3 Contents | 60,000,000 × 0.4676 | **28,055,766** |

The yard loss is booked to the coverage its **value** came from. Here the yard value was carved out
of `BuildingTIV`, so its loss lands on coverage 1 and the coverage columns stay additive against
the submitted TIVs. Had the submission stated `OtherTIV` = 18,000,000 and `BuildingTIV` =
22,000,000, the same total would appear as L1 6,817,325 and L2 8,280,542.

### Step 4 — how long is each thing out?

Four independent clocks start at landfall.

| Duration | Formula | At this site | What it means |
|---|---|---|---|
| \(T_{\text{grid}}\) | \(30 / (1 + e^{-0.047(120-105)})\) | **20.08 d** | The utility is out for twenty days |
| \(T_{\text{fuel}}\) | \(48\,\text{h} / 24 = 2.0\); no resupply because 120 kt ≥ 64 kt | **2.00 d** | The generators run for two days, then stop |
| \(T_{\text{env}}\) | \(2 + 200 \times 0.3099^{0.80}\) | **80.34 d** | Eighty days to make the shell weathertight again |
| \(T_{\text{me}}\) | \(3 + 270 \times 0.4600^{0.70}\) | **159.79 d** | Five months to rebuild the yard |
| \(T_{\text{it}}\) | \(7 + 180 \times 0.4676^{0.70}\) | **112.73 d** | Nearly four months to replace the fleet |

Read the first two together: **48 hours of fuel against a 20-day outage.** That gap is the single
most important thing this model says about data centres, and no amount of tier upgrade closes it.

### Step 5 — how much of each thing still works?

Damage and *loss of function* are not the same. Each component has a damage ratio at which it is
taken to be completely out of service, and below it the loss of function is linear.

| Component | Threshold | Calculation | Functional fraction |
|---|---|---|---|
| M&E yard | \(d_{\text{me,fail}}\) = 0.45 | \(1 - \min(1,\; 0.4600/0.45)\) | \(S_{\text{me}}\) = **0.000** |
| IT hall | \(d_{\text{it,fail}}\) = 0.70 | \(1 - \min(1,\; 0.4676/0.70)\) | \(Q_{\text{it}}\) = **0.332** |
| Envelope | \(d_{\text{env,fail}}\) = 0.30 | \(1 - \min(1,\; 0.3099/0.30)\) | \(Q_{\text{env}}\) = **0.000** |

At 120 kt this site is past two of its three thresholds. The yard carries no load at all until it
is repaired, and the envelope is not habitable for IT until it is weathertight. At 115 kt it would
not be: \(\mathrm{DR}_{\text{env}}\) 0.2434 gives \(Q_{\text{env}}\) 0.189, so the site would still
run at 19 % of capacity once the grid returned.

### Step 6 — the availability timeline

\(A(t)\) is the fraction of normal operation possible at day \(t\). It is the minimum of three
things: power, the working share of the IT hall, and the working share of the envelope. It changes
only at the breakpoints above, so it is a step function with at most nine steps.

```text
  A(t)
   1.0 ┤                                          ┌────────────────────────
       │                                          │
       │                                          │
   0.5 ┤                                          │
       │                          ┌───────────────┘
       │                          │
   0.0 ┼──────────────────────────┘
       └──┬───┬─────────┬─────────┬───────────────┬───────────────▶ t (days)
          0  2.0      20.08     80.34          112.73
         τ_sw │         │         │                │
         fuel ┘   grid ─┘  envelope ┘      IT hall ─┘
              out        back      back            back
```

Interval by interval, with \(\tau_{\text{sw}}\) = 0.17 d (4 h) the expected IT service recovery
after a power event:

| Interval (days) | \(P(t)\) | \(Q_{\text{it}}\) | \(Q_{\text{env}}\) | \(A(t)\) | Days lost | Why |
|---|---|---|---|---|---|---|
| 0 → 0.17 | 0.000 | 0.332 | 0.000 | **0.000** | 0.170 | Grid down, IT not yet back after the transfer |
| 0.17 → 2.00 | 0.000 | 0.332 | 0.000 | **0.000** | 1.830 | On generator, but \(c_0 \cdot S_{\text{me}} = 1.00 \times 0 = 0\): the yard is wrecked |
| 2.00 → 20.08 | 0.000 | 0.332 | 0.000 | **0.000** | 18.079 | Fuel exhausted, grid still out |
| 20.08 → 80.34 | 1.000 | 0.332 | 0.000 | **0.000** | 60.261 | Grid back — but the envelope is still open |
| 80.34 → 112.73 | 1.000 | 0.332 | 1.000 | **0.332** | 21.634 | Shell weathertight; a third of the hall is running |
| 112.73 → 159.79 | 1.000 | 1.000 | 1.000 | **1.000** | 0.000 | IT replaced. Full service |
| 159.79 → 365 | 1.000 | 1.000 | 1.000 | **1.000** | 0.000 | Yard repair completes; nothing left to recover |

Note the last row. \(T_{\text{me}}\) is 160 days, well past the point where the site is fully back,
because the grid returned long before the yard did. The yard repair only matters to availability
when the site is still relying on its own generation — see
[Amendment 2](#52-functional-state-of-each-component).

### Step 7 — BI days and BI loss

\[
\text{BI days} = \int_{W}^{W+\text{BIPOI}} \big(1 - A(t)\big)\,\mathrm{d}t
= 0.170 + 1.830 + 18.079 + 60.261 + 21.634 = \mathbf{101.974}
\]

\[
L_4 = \frac{\text{BITIV}}{365} \times \text{BI days}
= \frac{15{,}000{,}000}{365} \times 101.974 = \mathbf{4{,}190{,}700}
\]

`BIWaitingPeriod` and `BIPOI` clip the window. This site has a waiting period of zero; the example
file in the user guide uses 2 days, which would remove the first two days of a total outage and
give 99.974 BI days and a loss of 4,108,508.

### The result

| Coverage | TIV | Ground-up loss | Loss ratio |
|---|---|---|---|
| 1 Building | 40,000,000 | 15,097,867 | 37.7 % |
| 2 Other | 0 | 0 | — |
| 3 Contents | 60,000,000 | 28,055,766 | 46.8 % |
| 4 BI | 15,000,000 (annual) | 4,190,700 | 102.0 days |
| **Total** | | **47,344,333** | |

### The same site at other wind speeds

The whole point of a downtime model is that BI is far more non-linear in the wind than property
damage is. Property loss roughly triples between 100 and 120 kt; BI loss quadruples.

| Wind | \(\mathrm{DR}_{\text{env}}\) | \(\mathrm{DR}_{\text{me}}\) | \(\mathrm{DR}_{\text{it}}\) | \(T_{\text{grid}}\) | \(T_{\text{fuel}}\) | BI days | \(L_4\) |
|---|---|---|---|---|---|---|---|
| 60 kt | 0.0042 | 0.0141 | 0.0051 | 3.23 d | 5.00 d | 0.33 | 13,734 |
| 80 kt | 0.0210 | 0.0593 | 0.0276 | 7.08 d | 2.00 d | 6.19 | 254,171 |
| 100 kt | 0.0957 | 0.2059 | 0.1361 | 13.25 d | 2.00 d | 22.11 | 908,747 |
| 120 kt | 0.3099 | 0.4600 | 0.4676 | 20.08 d | 2.00 d | 101.97 | 4,190,700 |
| 140 kt | 0.5478 | 0.6348 | 0.8500 | 25.15 d | 2.00 d | 167.64 | 6,889,498 |

Two things to notice. \(T_{\text{fuel}}\) is **5 days at 60 kt and 2 days at 80 kt**: below 64 kt
the site is granted 3 days of resupply, above it nothing arrives. And at 140 kt the IT contents hit
their cap of 0.85, because cabling, busway and containment survive even a destroyed hall.

??? note "The 100 kt timeline, where the power chain is visible"
    At 120 kt the envelope threshold dominates and the power chain is invisible. At 100 kt it is
    not: \(S_{\text{me}}\) = 0.542, \(Q_{\text{it}}\) = 0.806, \(Q_{\text{env}}\) = 0.681, with
    \(T_{\text{grid}}\) 13.25 d, \(T_{\text{fuel}}\) 2.00 d, \(T_{\text{env}}\) 32.59 d,
    \(T_{\text{it}}\) 51.57 d.

    | Interval (days) | \(P(t)\) | \(A(t)\) | Days lost | Why |
    |---|---|---|---|---|
    | 0 → 0.17 | 0.000 | 0.000 | 0.170 | IT has not recovered from the transfer |
    | 0.17 → 2.00 | 0.542 | **0.542** | 0.838 | Running on a half-wrecked yard |
    | 2.00 → 13.25 | 0.000 | 0.000 | 11.246 | **Fuel exhausted. The site is dark for eleven days** |
    | 13.25 → 32.59 | 1.000 | 0.681 | 6.170 | Grid back; envelope still limits |
    | 32.59 → 51.57 | 1.000 | 0.806 | 3.689 | Envelope repaired; IT still limits |
    | 51.57 → 365 | 1.000 | 1.000 | 0.000 | Full service |

    **BI days 22.113, \(L_4\) 908,747.** Half of the downtime is the eleven dark days between the
    tank running dry and the utility coming back. That interval is what fuel autonomy buys, and
    what the fuel-resupply assumption is really about.

## 3. Value split, in words

The submission reports coverage TIVs, not component values, so the model has to split them.

`OtherTIV` is outdoor plant whatever the settings say. It is *always* M&E value and its loss always
lands on coverage 2. What the `other_is_mande` flag decides is how **`BuildingTIV`** is read:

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

with \(f_{\text{env}} = 0.55\) and \(f_{\text{me}} = 0.45\).

Turning `other_is_mande` off says "`BuildingTIV` already includes the M&E plant", **not** "the other
structures are worth nothing". `OtherTIV` never silently drops out of the loss. The flag itself is
a convention still to be confirmed with an industry reader.

## 4. Damage, in words

\[
\begin{aligned}
\mathrm{DR}_{\text{env}} &= \text{curve}(\texttt{wtc.building.DC.envelope})(v) \times \text{modifiers} \\
\mathrm{DR}_{\text{me}}  &= \text{curve}(\texttt{wtc.me.DC.yard})(v) \times \text{modifiers (incl. tier)} \\
\mathrm{DR}_{\text{it}}  &= \min\!\big(\text{cap}_{\text{it}},\; a_{\text{it}} \cdot \mathrm{DR}_{\text{env}}^{\,b_{\text{it}}}\big)
\end{aligned}
\]

Both wind curves are the library's logistic form. The IT contents follow the **envelope** rather
than the wind directly (decision Q14): water gets in when the envelope goes, and a hall of
energised equipment is far less tolerant of that than Hazus' generic contents model assumes. At
\(\mathrm{DR}_{\text{env}}\) of 0.02 / 0.05 / 0.20 the DC relation gives 0.030 / 0.076 / 0.31
against the Hazus-generic 0.001 / 0.007 / 0.094 — three to four times as much.

Ground-up loss per OED coverage:

\[
\begin{aligned}
L_1 &= V_{\text{env}} \mathrm{DR}_{\text{env}} + V_{\text{me}}^{\text{bldg}} \mathrm{DR}_{\text{me}} \\
L_2 &= V_{\text{me}}^{\text{other}} \mathrm{DR}_{\text{me}} \\
L_3 &= V_{\text{it}} \mathrm{DR}_{\text{it}} \\
L_4 &= \frac{\text{BITIV}}{365} \cdot \text{BI days}
\end{aligned}
\]

## 5. Downtime and availability, in words

Business interruption here is an explicit availability model, not a damage curve (decision Q4). A
damage curve would say "at 120 kt you lose 40 % of a year's BI value"; an availability model says
"the utility is out for twenty days, the tank holds two, the shell takes eighty days to close, and
here is what that adds up to". The second is auditable; the first is not.

### 5.1 Durations

#### The grid outage

**What it is.** The number of days the utility supply is unavailable at the site, as a
*customer-weighted mean*, not a time to last customer restored (which runs 1.5–3× larger). The grid
goes down because of damage over a wide area, not at the data centre itself, but the model reads it
off the wind at the single site point (decision Q23).

**What moves it.** Landfall intensity mostly. Beyond that: transmission topology, how hardened the
utility is, whether the site is on an island, and mutual-aid crew supply. The residual scatter
around the curve is about a factor of two either way.

\[
T_{\text{grid}}(v) =
\begin{cases}
0, & v < v_{\text{threshold}} \\[4pt]
\dfrac{T_{\max}}{1 + \exp\!\big(-k_{\text{grid}} (v - v_{50,\text{grid}})\big)}, & v \ge v_{\text{threshold}}
\end{cases}
\]

with \(T_{\max}\) 30 d, \(k_{\text{grid}}\) 0.047 /kt, \(v_{50,\text{grid}}\) 105 kt and
\(v_{\text{threshold}}\) 34 kt. Values: 1.0 d at 34 kt, 3.8 d at 64 kt, 7.1 d at 80 kt, 13.2 d at
100 kt, 20.1 d at 120 kt, 25.1 d at 140 kt.

!!! note "Amendment 1: the grid curve is cut off below tropical-storm force"
    \(T_{\text{grid}}\) is exactly zero below `grid.threshold_kt` (34 kt). This is a **required
    change of model form**, not a fitted parameter. The bare logistic has a non-zero floor — 0.21 d
    at no wind at all and 0.54 d at 20 kt — so without the cut-off every location inside the
    footprint of every storm books a few spurious hours of outage, and those hours dominate the BI
    of a large, low-intensity event. The onset sits at tropical-storm force, which is roughly the
    design wind of a distribution pole.

#### Restoration of the three components

**What it is.** Days to bring each component back to **service** — not to full reinstatement. The
envelope clock is time to make the shell weathertight enough to re-energise, which is emergency
membrane repair and dry-out, not a permit and a new roof.

**What moves it.** `base` is the irreducible mobilisation and assessment time once any damage has
occurred; `span` is the additional time at total damage; `gamma` is the curvature. A damaged yard
is bridged with rental plant, which is why the M&E clock is far shorter than the 40–66 week genset
lead times behind it.

\[
T_x =
\begin{cases}
0, & \mathrm{DR}_x = 0 \\
\text{base}_x + \text{span}_x \cdot \mathrm{DR}_x^{\,\gamma_x}, & \text{otherwise}
\end{cases}
\qquad x \in \{\text{env}, \text{me}, \text{it}\}
\]

| \(x\) | base | span | \(\gamma\) |
|---|---|---|---|
| envelope | 2 d | 200 d | 0.80 |
| M&E yard | 3 d | 270 d | 0.70 |
| IT | 7 d | 180 d | 0.70 |

#### On-site running time

**What it is.** How long the site can run without the utility. For a diesel site that is fuel
autonomy plus whatever resupply gets through; for a pipeline-fed turbine it is unlimited; for a
site with no standby plant it is zero.

**What moves it.** `NatCatFuelHours` (or the tier default), and whether the site wind stayed below
`v_noresupply_kt` = 64 kt, in which case `resupply_days` = 3 is added.

\[
F = \frac{\text{NatCatFuelHours}}{24}
\qquad
T_{\text{fuel}} =
\begin{cases}
0, & \text{power type } \texttt{none} \\
F + r_{\text{resupply}} \cdot \mathbb{1}[F > 0] \cdot \mathbb{1}[v < v_{\text{noresupply}}], & \texttt{diesel} \\
\infty, & \texttt{gas\_turbine},\ \texttt{mixed}
\end{cases}
\]

### 5.2 Functional state of each component

**What it is.** The share of a component still doing its job. A component is taken to be completely
out of service at a damage ratio of \(d_{x,\text{fail}}\), and below that the loss of function is
linear in the damage ratio. The thresholds are below 1.0 because a site loses more service than it
loses hardware: losing a third of the cooling plant stops the hall, not a third of it.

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

for \(x \in \{\text{it}, \text{env}\}\), with \(d_{\text{me,fail}}\) 0.45, \(d_{\text{it,fail}}\)
0.70 and \(d_{\text{env,fail}}\) 0.30.

!!! note "Amendment 2: repairing the yard brings the on-site plant back"
    \(S_{\text{me}}\) is **time-dependent**: a damaged yard carries only its surviving share of the
    load until it is repaired at \(T_{\text{me}}\), and the full load afterwards. A site whose
    generators are wrecked but whose fuel and grid outage both outlast the repair therefore gets
    its on-site power back at \(T_{\text{me}}\) instead of staying derated for the whole outage.
    \(T_{\text{me}}\) is already one of the breakpoints, so the piecewise-constant integral picks
    the step up for free.

### 5.3 Power and availability

**What it is.** Power is 1 once the grid is back. Before that, the site runs on its own plant, but
only in the window between the transfer and the fuel running out, and only at the share of the load
the plant can actually carry.

\(c_0\) is `NatCatOnsiteCapacityFrac`, the share of the IT load the on-site plant can carry.
\(\tau_{\text{sw}}\) is `onsite.switch_days` = 0.17 d — **not** the electrical transfer time, which
is seconds, but the expected recovery of *IT service* after a power event, measured by Uptime at
4 hours across all tiers.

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

Availability is the **minimum** of the three, not their product: any one of them alone stops the
site, and they are not independent failures to be multiplied.

### 5.4 The BI integral

\[
\text{BI days} = \int_{W}^{W + \text{BIPOI}} \big(1 - A(t)\big)\, \mathrm{d}t ,
\qquad W = \text{BIWaitingPeriod},
\qquad
L_4 = \frac{\text{BITIV}}{365} \cdot \text{BI days}
\]

\(A(t)\) is piecewise constant with at most **nine breakpoints** per location — \(0\),
\(\tau_{\text{sw}}\), \(T_{\text{fuel}}\), \(T_{\text{grid}}\), \(T_{\text{env}}\),
\(T_{\text{me}}\), \(T_{\text{it}}\) and the two ends of the indemnity window — so the integral is
evaluated **exactly**. The breakpoints are clipped to \([W, W + \text{BIPOI}]\), sorted, and \(A\)
is evaluated at the interval midpoints, vectorised across the whole portfolio with no Python loop
over locations.

## 6. Tier defaults and the extension columns { #tier-defaults }

### The four extension columns

OED has no fields for standby power, so NatCat adds four
[extension columns](../user-guide/data-model.md#extension-columns):

| Column | Type | What it is | If blank |
|---|---|---|---|
| `NatCatTier` | 1–4 | Uptime Institute tier | Uses the `unknown` row below |
| `NatCatOnsitePowerType` | `none` \| `diesel` \| `gas_turbine` \| `mixed` | What the site can run on | Filled from the tier |
| `NatCatOnsiteCapacityFrac` | 0–1 | \(c_0\): the share of the IT load the plant can carry | Filled from the tier |
| `NatCatFuelHours` | hours | Fuel autonomy at full load | Filled from the tier |

### The defaults

Real submissions leave these half empty, so **each column is filled independently** from the tier:
a location may state its fuel autonomy and say nothing about capacity, and it keeps the number it
gave. A blank `NatCatTier` uses the `unknown` row, which sits between Tiers II and III — what most
colocation stock is.

| `NatCatTier` | Power type | \(c_0\) | Fuel hours | Runtime-limited |
|---|---|---|---|---|
| 1 | `diesel` | 0.70 | 12 | yes |
| 2 | `diesel` | 1.00 | 24 | yes |
| 3 | `diesel` | 1.00 | 48 | no |
| 4 | `diesel` | 1.00 | 72 | no |
| blank | `diesel` | 0.90 | 36 | no |

Three things a reviewer usually asks about this table:

- **Why is Tier I diesel and not "no generator"?** The Uptime Topology standard makes an engine
  generator mandatory even at Tier I, which is why Tier I is diesel at \(c_0 = 0.70\). An
  enterprise server room with genuinely no standby plant is written as
  `NatCatOnsitePowerType = none`, which sets \(T_{\text{fuel}} = 0\).
- **Why does \(c_0\) stay at 1.00 above Tier I?** Uptime derates useable critical load to 90 % of N
  at Tiers III/IV, but that is a redundancy margin, not a shortfall in backed load.
- **What does `runtime_limited` do?** Nothing. It is documentation only: the model does not yet
  represent the Tier I/II limit on consecutive running hours, which is a first-order distinction in
  a 20-day outage.

### What the tier is actually worth

Tier moves two things: the fuel hours, and the yard damage ratio through the (placeholder)
`wtc.mod.dc.tier` modifier. Same site as §2, at **100 kt**, with only `NatCatTier` stated:

| Tier | \(c_0\) | Fuel | \(\mathrm{DR}_{\text{me}}\) | \(T_{\text{fuel}}\) | BI days | \(L_4\) |
|---|---|---|---|---|---|---|
| I | 0.70 | 12 h | 0.2493 | 0.50 d | 23.00 | 945,299 |
| II | 1.00 | 24 h | 0.2276 | 1.00 d | 22.70 | 932,678 |
| III | 1.00 | 48 h | 0.2059 | 2.00 d | 22.11 | 908,747 |
| IV | 1.00 | 72 h | 0.1843 | 3.00 d | 21.43 | 880,856 |
| blank | 0.90 | 36 h | 0.2168 | 1.50 d | 22.49 | 924,040 |

**Tier I to Tier IV is a 7 % difference in BI loss.** That is the honest answer, and it is small
because the thing that would matter — running for thirteen days rather than three — is not
something any tier delivers. Power type matters far more: the same site with
`NatCatOnsitePowerType = gas_turbine` (pipeline-fed, unlimited autonomy) books 16.01 BI days and
658,107 instead of 22.11 and 908,747, a 28 % reduction.

## 7. What is deliberately simple

The model is a first pass at an occupancy no public model covers. These are the simplifications it
makes on purpose, each with the evidence behind it in
[Data-centre assumptions](data-centre-assumptions.md) — and, for each, **what it is worth in your
numbers**.

### Site wind is a proxy for the regional grid outage

The grid goes down because of damage over a wide area, not at the data centre itself, but the model
reads \(T_{\text{grid}}\) off the wind at the single site point (decision Q23). The residual
scatter around the researched curve is about a factor of two either way, driven by transmission
topology, utility hardening and water access, and there is no exposure field to key a regional
multiplier on.

**In practice.** The research recommends multipliers of ×0.6 for a hardened post-2006 Florida IOU,
×1.0 for a typical IOU, ×1.5 for a rural co-operative and ×2.5 for a barrier island. Applying them
to the §2 site at 100 kt moves BI days from 22.11 to **18.50 (×0.6)**, **26.62 (×1.5)** and
**35.71 (×2.5)** — roughly −16 % to +62 % on the BI loss. If you know the utility, that is the
first adjustment to make by hand. At 120 kt it changes nothing, because the envelope keeps the site
down for eighty days regardless of the grid.

### Fuel resupply is a fixed grant, not a logistics model

A diesel site that carries fuel of its own (`NatCatFuelHours` > 0) and whose site wind stayed below
`v_noresupply_kt` = 64 kt runs `resupply_days` = 3 longer; a site with an empty tank gets nothing to
top up and behaves like `power type = none`. Above the wind threshold nothing arrives and the site
runs on what is in the tank. Real post-storm fuel
logistics is bimodal — contracted sites with pre-positioned trucks do far better, water-access-only
sites far worse — and the binding constraint is usually the last hundred metres (flooded basement
pumps, bulk tanks), not regional supply.

**In practice.** This is a hard step at 64 kt and it is the sharpest discontinuity in the model.
The §2 site books **0.40 BI days at 63 kt and 2.34 at 65 kt** — a six-fold jump for a 2 kt change
in the hazard. Treat any location whose modelled wind sits within a few knots of 64 as uncertain by
that factor. Note also that more fuel has diminishing returns: at 100 kt, going from 12 h to 336 h
of autonomy only moves BI days from 22.93 to 16.01, because the grid outage is 13 days and the
envelope and IT clocks run on regardless.

### No cooling or make-up-water term

Loss of the cooling plant with power intact stops a site outright, and loss of municipal make-up
water stops a water-cooled one. Both are smuggled into `d_me_fail` rather than modelled. That is
why `d_me_fail` sits at 0.45 rather than at the ~0.6 that generators, switchgear and tanks alone
would justify.

**In practice.** The smuggling barely shows in the arithmetic — raising `d_me_fail` to 0.60 moves
the §2 site at 100 kt from 22.11 to 21.90 BI days — which means the model is *not* really capturing
cooling loss, only gesturing at it. The documented cases are severe and the model cannot reach
them: NOAA's Asheville centre was offline for over fifteen days because the municipal water supply
was destroyed, at wind speeds this model would score as harmless.

### No generator reliability term

The on-site plant is assumed to work if it is undamaged. Operator surveys put generator failure at
27–28 % and **transfer-switch failure at 34–36 %** of power-related outages, and 41 % of
Sandy-affected hospitals that lost utility power found their backup generators unreliable. None of
that is represented: the transfer is instantaneous at \(\tau_{\text{sw}}\) and always succeeds.

**In practice.** This is a one-sided bias: every omission here makes losses *lower*. The research
sketches the missing term as \(P_{\text{run}}(t) = p_{\text{start}} \cdot e^{-\lambda \cdot 24t}\)
with \(p_{\text{start}}\) 0.97 and \(\lambda\) 2.5 × 10⁻³ /hour, implying a mission survival of
91 % at 24 hours and 64 % at a week. Any site whose BI number is dominated by a long generator run
is optimistic by something in that range.

### Value split placeholder

\(f_{\text{env}}\) = 0.55 and \(f_{\text{me}}\) = 0.45 are the one remaining placeholder in the
data-centre parameter set. No public source splits data-centre capex between shell and M&E plant.

**In practice.** It matters less than it looks. On the §2 site at 120 kt, sweeping the split from
40/60 to 85/15 moves coverage 1 from 15,998,778 to 13,296,047, a range of ±9 % around the shipped
15,097,867. It has no effect at all on coverages 2, 3 or 4, and none on the value split when the
submission states `OtherTIV` and `other_is_mande` is on — which is the case this placeholder should
be designed out of.

### One occupancy, one peril

Coverage 4 is zero for every non-data-centre location, because NatCat has no downtime model for
ordinary property. Storm surge and flood — which take out basement switchgear and fuel systems, as
Sandy showed — are not modelled at all. That last omission is the largest one on this page: every
documented Manhattan data-centre casualty in Sandy was a surge loss, not a wind loss.

---

## Reference

### Parameters in use

The live values are those in `natcat/vulnerability/library/wtc_datacentre_v1.yaml`
(`library_version: 2026.09.2`, `datacentre.version: 1.0`) and, for the three curves,
`natcat/vulnerability/library/wtc_v1.yaml`. The tables below are a static rendering;
`DataCentreModel().describe()` prints the set actually in use, with each parameter's `source` and
`notes`. Every number is written up parameter by parameter — analogue, source, derivation, number
used, confidence, and what would change it — in
**[Data-centre assumptions](data-centre-assumptions.md)**.

#### Damage curves

| Curve | Form | Parameters | cv | Version | Confidence |
|---|---|---|---|---|---|
| `wtc.building.DC.envelope` | logistic | threshold 55 kt, \(v_{50}\) 121.9 kt, \(k\) 0.082, scale 0.672 | 0.50 | 1.0 | medium — Hazus blend of hardened low-rise concrete/steel archetypes; no Hazus data-centre class exists |
| `wtc.me.DC.yard` | logistic | threshold 45 kt, \(v_{50}\) 112.0 kt, \(k\) 0.075, scale 0.75 | 0.60 | 0.5-low-confidence | **low** — the weakest curve in the library; anchored on six FEMA MAT observations of *rooftop HVAC*, so it probably over-states yard damage |
| `wtc.contents.DC.it` | derived from the envelope | \(a\) 1.60, \(b\) 1.05, cap 0.85 | 0.60 | 0.5-low-confidence | **low** — the parameter most in need of real claims data |

#### Downtime parameters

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
| `tier_defaults` | see the [table above](#the-defaults) | | medium — Uptime Tier Standard: Topology, corroborated by ANSI/TIA-942-B and filings |

!!! warning "These are research values, not calibrated parameters"
    The library loader logs one aggregated warning naming every entry whose `version` contains
    `placeholder`, and `DataCentreModel` warns when any of its parameter groups is one —
    `DataCentreParams.placeholder_groups` names them, and for the shipped set that is
    `('value_split',)`. Entries tagged `0.5-low-confidence` *are* sourced but rest on judgement or
    a handful of observations. Losses from them are indicative: compare data-centre portfolios with
    each other rather than reading absolute numbers off them. There are no OED-native calibration
    cases yet — the [calibration](calibration.md) fit behind the `UNK` fallback curve is on gridded
    LitPop exposure and does not touch these.

## Related pages

- [Curve library](curve-library.md) — the YAML schema, the fallback chain and secondary uncertainty
- [Data-centre assumptions](data-centre-assumptions.md) — the full parameter-by-parameter research write-up
- [Data-centre portfolios](../user-guide/data-centre-portfolio.md) — how to build one and run it
- [Financial terms](../user-guide/financial-terms.md) — ground-up to gross
- [Limitations & validation](limitations.md)
- [Notebook 05 — Data-centre portfolio](../notebooks/05_data_centre_portfolio.ipynb) ·
  [Notebook 06 — Curve-library playground](../notebooks/06_curve_library_playground.ipynb)
