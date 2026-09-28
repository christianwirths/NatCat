# Data-centre model

NatCat models OED occupancy `2306` ("IFM: Data Center") as three physical components plus an
explicit downtime model for business interruption (BI). A purpose-built data centre is a hardened,
near-windowless shell that usually survives the wind; the outdoor mechanical and electrical (M&E)
yard usually does not, and most of the loss is the BI that follows when the utility is out and the
on-site plant cannot carry the site until it returns. In the case record behind the model, every
documented hurricane outage of a purpose-built site was a power, fuel or cooling failure, not a
lost shell.

The implementation is `natcat.vulnerability.datacentre.DataCentreModel`. It runs whenever a
`LossEngine` or `LossSimulator` is given one; without it, data centres are priced as ordinary
buildings with no BI (see [Data-centre portfolios](../user-guide/data-centre-portfolio.md)).

Conventions: times in days, wind as 1-minute sustained speed at 10 m in knots, values in portfolio
currency.

## Components

*Table: the four data-centre components and the OED coverage each is booked to.*

| Component | Coverage | Curve id | What it is |
|---|---|---|---|
| **Envelope** | 1 (Building) | `wtc.building.DC.envelope` | Shell, roof and fit-out |
| **M&E yard** | 2 (Other) | `wtc.me.DC.yard` | Generators, cooling plant, switchgear, transformers, tanks. Carries the tier modifier |
| **IT contents** | 3 (Contents) | `wtc.contents.DC.it` | Servers, storage, network. Derived from the envelope damage ratio, not from the wind |
| **Downtime** | 4 (BI) | — | An availability model, not a damage curve |

```text
wind v ──┬─▶ DR_env, DR_me ─▶ DR_it ─┬─▶ value split ─▶ L1, L2, L3
         │                           └─▶ T_env, T_me, T_it ─┐
         └─▶ T_grid ────────────────────────────────────────┼─▶ A(t) ─▶ BI days ─▶ L4
fuel hours ─▶ T_fuel ───────────────────────────────────────┘
```

The curves live in the [curve library](curve-library.md). The value split, durations, failure
thresholds, on-site power parameters and tier defaults live under the `datacentre` key of
`natcat/vulnerability/library/wtc_datacentre_v1.yaml`, kept verbatim on `CurveLibrary.extra`.

## Value split

A submission reports coverage TIVs, not component values, so the model splits them. `OtherTIV` is
always M&E value and its loss always lands on coverage 2. The `other_is_mande` flag decides how
`BuildingTIV` is read:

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

with \(f_{\text{env}} = 0.55\) and \(f_{\text{me}} = 0.45\). Turning `other_is_mande` off means
"`BuildingTIV` already includes the plant"; `OtherTIV` still contributes. `other_is_mande` is a
NatCat convention; set it to match how your submission reports M&E value.

## Damage

\[
\begin{aligned}
\mathrm{DR}_{\text{env}} &= \text{curve}(\texttt{wtc.building.DC.envelope})(v) \times \text{modifiers} \\
\mathrm{DR}_{\text{me}}  &= \text{curve}(\texttt{wtc.me.DC.yard})(v) \times \text{modifiers (incl. tier)} \\
\mathrm{DR}_{\text{it}}  &= \min\!\big(\text{cap}_{\text{it}},\; a_{\text{it}} \cdot \mathrm{DR}_{\text{env}}^{\,b_{\text{it}}}\big)
\end{aligned}
\]

Both wind curves use the library's logistic form. IT contents follow the envelope
([ADR 0002](../adr/0002-three-component-dc-model.md)):
water enters when the envelope fails, and energised equipment tolerates that far less than Hazus'
generic contents model assumes. At \(\mathrm{DR}_{\text{env}}\) of 0.02 / 0.05 / 0.20 the DC
relation gives 0.026 / 0.069 / 0.295, against 0.009 / 0.026 / 0.130 for the generic commercial
contents curve `wtc.contents.COM`.

![Damage ratio of the envelope, M&E yard and IT contents against wind](../assets/figures/dc_components.png#only-light){ width="100%" }
![Damage ratio of the envelope, M&E yard and IT contents against wind](../assets/figures/dc_components_dark.png#only-dark){ width="100%" }
*Figure: a, damage ratio (dimensionless) of the three components of the Tier III worked-example site
against 1-min sustained wind (kt); b, IT contents damage ratio against envelope damage ratio,
with the generic commercial contents curve and the 1:1 line.*

Ground-up loss per OED coverage. The yard loss is booked to the coverage its value came from, so
the coverage columns stay additive against the submitted TIVs:

\[
\begin{aligned}
L_1 &= V_{\text{env}} \mathrm{DR}_{\text{env}} + V_{\text{me}}^{\text{bldg}} \mathrm{DR}_{\text{me}} \\
L_2 &= V_{\text{me}}^{\text{other}} \mathrm{DR}_{\text{me}} \\
L_3 &= V_{\text{it}} \mathrm{DR}_{\text{it}} \\
L_4 &= \frac{\text{BITIV}}{365} \cdot \text{BI days}
\end{aligned}
\]

## Downtime and availability

BI is an explicit availability model
([ADR 0002](../adr/0002-three-component-dc-model.md)): the utility outage, fuel autonomy and component
repair times are stated separately and combined, so each BI number can be traced back to its
inputs.

### Durations

**Grid outage.** Days the utility supply is unavailable, as a customer-weighted mean (time to last
customer restored runs 1.5–3× longer). The outage is caused by regional damage but is read off the
site wind:

\[
T_{\text{grid}}(v) =
\begin{cases}
0, & v < v_{\text{threshold}} \\[4pt]
\dfrac{T_{\max}}{1 + \exp\!\big(-k_{\text{grid}} (v - v_{50,\text{grid}})\big)}, & v \ge v_{\text{threshold}}
\end{cases}
\]

with \(T_{\max}\) 30 d, \(k_{\text{grid}}\) 0.047 /kt, \(v_{50,\text{grid}}\) 105 kt and
\(v_{\text{threshold}}\) 34 kt. Values: 1.0 d at 34 kt, 3.8 d at 64 kt, 7.1 d at 80 kt, 13.2 d at
100 kt, 20.1 d at 120 kt, 25.1 d at 140 kt. The cut-off at tropical-storm force (roughly the design
wind of a distribution pole) is part of the model form: the bare logistic gives 0.21 d at zero
wind, which would add spurious outage hours to every location in every footprint.

**Component restoration.** Days to bring each component back to service, not to full
reinstatement. For the envelope that means weathertight enough to re-energise; a damaged yard is
bridged with rental plant, which is why \(T_{\text{me}}\) is far shorter than new-genset lead
times.

\[
T_x =
\begin{cases}
0, & \mathrm{DR}_x = 0 \\
\text{base}_x + \text{span}_x \cdot \mathrm{DR}_x^{\,\gamma_x}, & \text{otherwise}
\end{cases}
\qquad x \in \{\text{env}, \text{me}, \text{it}\}
\]

*Table: restoration parameters; base and span in days, \(\gamma\) dimensionless.*

| \(x\) | base | span | \(\gamma\) |
|---|---|---|---|
| envelope | 2 d | 200 d | 0.80 |
| M&E yard | 3 d | 270 d | 0.70 |
| IT | 7 d | 180 d | 0.70 |

**On-site running time.** How long the site runs without the utility. A diesel site with fuel
(\(F > 0\)) whose wind stayed below `v_noresupply_kt` = 64 kt gets `resupply_days` = 3 extra days:

\[
F = \frac{\text{NatCatFuelHours}}{24}
\qquad
T_{\text{fuel}} =
\begin{cases}
0, & \texttt{none} \\
F + r_{\text{resupply}} \cdot \mathbb{1}[F > 0] \cdot \mathbb{1}[v < v_{\text{noresupply}}], & \texttt{diesel} \\
\infty, & \texttt{gas\_turbine},\ \texttt{mixed}
\end{cases}
\]

### Functional state

A component is fully out of service at damage ratio \(d_{x,\text{fail}}\) and loses function
linearly below it. The thresholds sit below 1.0 because a site loses more service than hardware:
losing a third of the cooling plant stops the hall.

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
0.70 and \(d_{\text{env,fail}}\) 0.30. \(S_{\text{me}}\) is time-dependent: a repaired yard carries
the full load again, so a site whose fuel and grid outage both outlast \(T_{\text{me}}\) regains
on-site power at \(T_{\text{me}}\).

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

\(c_0\) is `NatCatOnsiteCapacityFrac`, the share of IT load the on-site plant can carry.
\(\tau_{\text{sw}}\) is `onsite.switch_days` = 0.17 d (4 h): the expected recovery of IT service
after a power event as measured by Uptime, not the electrical transfer time. Availability is the
minimum, not the product, because any one constraint alone stops the site.

### BI integral

\[
\text{BI days} = \int_{W}^{W + \text{BIPOI}} \big(1 - A(t)\big)\, \mathrm{d}t ,
\qquad W = \text{BIWaitingPeriod},
\qquad
L_4 = \frac{\text{BITIV}}{365} \cdot \text{BI days}
\]

\(A(t)\) is piecewise constant with at most nine breakpoints per location (\(0\),
\(\tau_{\text{sw}}\), \(T_{\text{fuel}}\), \(T_{\text{grid}}\), \(T_{\text{env}}\),
\(T_{\text{me}}\), \(T_{\text{it}}\) and the two window ends), so the integral is exact. Breakpoints
are clipped to \([W, W + \text{BIPOI}]\), sorted, and \(A\) is evaluated at interval midpoints,
vectorised across the portfolio.

## Tier defaults { #tier-defaults }

OED has no fields for standby power, so NatCat adds four
[extension columns](../user-guide/data-model.md#extension-columns). Each blank column is filled
independently from the tier, so a location that states only its fuel hours keeps them. A blank
`NatCatTier` uses the `unknown` row, which sits between Tiers II and III (typical colocation
stock).

*Table: tier defaults for blank standby-power columns; \(c_0\) as a share of IT load, fuel in hours.*

| `NatCatTier` | `NatCatOnsitePowerType` | `NatCatOnsiteCapacityFrac` (\(c_0\)) | `NatCatFuelHours` | Runtime-limited |
|---|---|---|---|---|
| 1 | `diesel` | 0.70 | 12 | yes |
| 2 | `diesel` | 1.00 | 24 | yes |
| 3 | `diesel` | 1.00 | 48 | no |
| 4 | `diesel` | 1.00 | 72 | no |
| blank | `diesel` | 0.90 | 36 | no |

- The Uptime Topology standard requires an engine generator even at Tier I. A server room with no
  standby plant is written as `NatCatOnsitePowerType = none`, which sets \(T_{\text{fuel}} = 0\).
- \(c_0\) stays at 1.00 above Tier I: Uptime's derating to 90 % of N at Tiers III/IV is a
  redundancy margin, not a shortfall in backed load.
- `runtime_limited` is documentation only; the Tier I/II limit on consecutive running hours is not
  modelled.

Tier moves the fuel hours and the yard damage through the placeholder `wtc.mod.dc.tier` modifier.
For the worked-example site at 100 kt, with only `NatCatTier` stated:

*Table: tier effect on the worked-example site at 100 kt (1-min sustained, 10 m); \(L_4\) in portfolio currency (USD in the example).*

| Tier | \(c_0\) | Fuel | \(\mathrm{DR}_{\text{me}}\) | \(T_{\text{fuel}}\) | BI days (d) | \(L_4\) (USD) |
|---|---|---|---|---|---|---|
| I | 0.70 | 12 h | 0.2493 | 0.50 d | 23.00 | 945,299 |
| II | 1.00 | 24 h | 0.2276 | 1.00 d | 22.70 | 932,678 |
| III | 1.00 | 48 h | 0.2059 | 2.00 d | 22.11 | 908,747 |
| IV | 1.00 | 72 h | 0.1843 | 3.00 d | 21.43 | 880,856 |
| blank | 0.90 | 36 h | 0.2168 | 1.50 d | 22.49 | 924,040 |

Tier I to Tier IV changes BI loss by 7 %, because no tier covers a 13-day grid outage. Power type
matters more: `gas_turbine` (pipeline-fed, unlimited autonomy) gives 16.01 BI days and 658,107 USD, a
28 % reduction.

![BI days by Uptime tier and power type](../assets/figures/dc_tier.png#only-light){ width="100%" }
![BI days by Uptime tier and power type](../assets/figures/dc_tier_dark.png#only-dark){ width="100%" }
*Figure: a, BI days of the worked-example site against 1-min sustained wind (kt) for Tiers I–IV
with tier-default fuel and capacity, and Tier III on a pipeline gas turbine; b, the same at
100 kt (days).*

## Worked example

One Tier III site from the [portfolio guide](../user-guide/data-centre-portfolio.md#building-one),
library `2026.09.2`: `BuildingTIV` 40 M, `OtherTIV` 0, `ContentsTIV` 60 M, `BITIV` 15 M (annual),
`BIPOI` 365, `BIWaitingPeriod` 0, diesel, \(c_0\) 1.00, 48 fuel hours. Site wind 120 kt. Values
are in USD.

*Table: worked-example calculation at 120 kt; damage ratios dimensionless, values and losses in USD, durations in days.*

| Quantity | Calculation | Value |
|---|---|---|
| \(\mathrm{DR}_{\text{env}}\) | \(0.672 / (1 + e^{-0.082(120-121.9)})\) | 0.3099 |
| \(\mathrm{DR}_{\text{me}}\) | \(0.75 / (1 + e^{-0.075(120-112)}) \times 0.95\) (tier III) | 0.4600 |
| \(\mathrm{DR}_{\text{it}}\) | \(\min(0.85,\; 1.60 \times 0.3099^{1.05})\) | 0.4676 |
| \(V_{\text{env}}, V_{\text{me}}^{\text{bldg}}\) | 0.55 / 0.45 × 40 M | 22 M, 18 M |
| \(L_1\) | 22 M × 0.3099 + 18 M × 0.4600 | 15,097,867 |
| \(L_3\) | 60 M × 0.4676 | 28,055,766 |
| \(T_{\text{grid}}\) | \(30 / (1 + e^{-0.047(120-105)})\) | 20.08 d |
| \(T_{\text{fuel}}\) | 48 h / 24; no resupply at ≥ 64 kt | 2.00 d |
| \(T_{\text{env}}, T_{\text{me}}, T_{\text{it}}\) | base + span · DR^γ | 80.34, 159.79, 112.73 d |
| \(S_{\text{me}}, Q_{\text{it}}, Q_{\text{env}}\) | \(1 - \min(1, \mathrm{DR}/d_{\text{fail}})\) | 0.000, 0.332, 0.000 |

The resulting availability timeline:

*Table: availability timeline of the worked example at 120 kt; intervals and days lost in days, \(P\), \(Q\) and \(A\) as shares of IT load.*

| Interval (days) | \(P\) | \(Q_{\text{it}}\) | \(Q_{\text{env}}\) | \(A\) | Days lost |
|---|---|---|---|---|---|
| 0 → 2.00 | 0 | 0.332 | 0 | 0 | 2.000 |
| 2.00 → 20.08 | 0 (fuel out) | 0.332 | 0 | 0 | 18.079 |
| 20.08 → 80.34 | 1 | 0.332 | 0 | 0 | 60.261 |
| 80.34 → 112.73 | 1 | 0.332 | 1 | 0.332 | 21.634 |
| 112.73 → 365 | 1 | 1 | 1 | 1 | 0 |

BI days = 101.974, so \(L_4\) = 15 M / 365 × 101.974 = 4,190,700 USD. Total ground-up loss is
47,344,333 USD (31.9 % on coverage 1, 59.3 % on coverage 3, 8.9 % on coverage 4). A 2-day waiting
period would give 99.974 BI days and 4,108,508 USD. Had the submission stated `OtherTIV` 18 M and `BuildingTIV` 22 M, the same
property loss would appear as \(L_1\) 6,817,325 and \(L_2\) 8,280,542.

![Availability timeline of the worked-example site at 100 and 120 kt](../assets/figures/dc_timeline.png#only-light){ width="100%" }
![Availability timeline of the worked-example site at 100 and 120 kt](../assets/figures/dc_timeline_dark.png#only-dark){ width="100%" }
*Figure: power available \(P\), envelope and IT in service \(Q_\mathrm{env}\) and \(Q_\mathrm{IT}\), and site availability \(A\)
(share of IT load, dimensionless) against days after the storm (d), at 100 kt (a) and 120 kt (b); the
shaded area is the BI days (22.1 d and 102.0 d).*

At 120 kt the envelope threshold dominates. At 100 kt the power chain shows: the site runs at
\(S_{\text{me}}\) 0.542 on its generators until day 2, then is dark for 11.2 days until the grid
returns at 13.25 d, which is half of its 22.11 BI days. BI is far more non-linear in wind than
property damage:

*Table: worked-example site against wind in kt (1-min sustained, 10 m); damage ratios dimensionless, durations in days, \(L_4\) in USD.*

| Wind | \(\mathrm{DR}_{\text{env}}\) | \(\mathrm{DR}_{\text{me}}\) | \(\mathrm{DR}_{\text{it}}\) | \(T_{\text{grid}}\) | \(T_{\text{fuel}}\) | BI days (d) | \(L_4\) (USD) |
|---|---|---|---|---|---|---|---|
| 60 kt | 0.0042 | 0.0141 | 0.0051 | 3.23 d | 5.00 d | 0.33 | 13,734 |
| 80 kt | 0.0210 | 0.0593 | 0.0276 | 7.08 d | 2.00 d | 6.19 | 254,171 |
| 100 kt | 0.0957 | 0.2059 | 0.1361 | 13.25 d | 2.00 d | 22.11 | 908,747 |
| 120 kt | 0.3099 | 0.4600 | 0.4676 | 20.08 d | 2.00 d | 101.97 | 4,190,700 |
| 140 kt | 0.5478 | 0.6348 | 0.8500 | 25.15 d | 2.00 d | 167.64 | 6,889,498 |

\(T_{\text{fuel}}\) is 5 days at 60 kt (resupply granted) and 2 days above 64 kt. At 140 kt IT
damage reaches its cap of 0.85, since cabling, busway and containment survive a destroyed hall.

![Outage and repair durations and loss by coverage against wind](../assets/figures/dc_wind_response.png#only-light){ width="100%" }
![Outage and repair durations and loss by coverage against wind](../assets/figures/dc_wind_response_dark.png#only-dark){ width="100%" }
*Figure: a, grid outage, component repair times and BI days (days) of the worked-example site
against 1-min sustained wind (kt); b, its ground-up loss per OED coverage as a percentage of the
115 M total insured value.*

## Parameters

The live values are in `wtc_datacentre_v1.yaml` (`library_version` 2026.09.2, `datacentre.version`
1.0) and, for the curves, `wtc_v1.yaml`. `DataCentreModel().describe()` prints the set in use with
each parameter's source and notes. Sources, derivations and what would change each value are in
[Vulnerability parameter research](data-centre-assumptions.md).

*Table: shipped data-centre parameters, library 2026.09.2; wind in kt (1-min sustained, 10 m), times in days, ratios dimensionless.*

| Parameter | Value | Confidence |
|---|---|---|
| `wtc.building.DC.envelope` | logistic: threshold 55 kt, \(v_{50}\) 121.9 kt, \(k\) 0.082, scale 0.672; cv 0.50 | medium |
| `wtc.me.DC.yard` | logistic: threshold 45 kt, \(v_{50}\) 112.0 kt, \(k\) 0.075, scale 0.75; cv 0.60 | low (anchored on rooftop HVAC; probably overstates yard damage) |
| `wtc.contents.DC.it` / `it_contents` | \(a\) 1.60, \(b\) 1.05, cap 0.85; cv 0.60 | low |
| `value_split` | envelope 0.55 / mande 0.45 | placeholder |
| `other_is_mande` | `true` | convention |
| `grid` | `T_max` 30 d, `v50` 105 kt, `k` 0.047 /kt, `threshold_kt` 34 kt | medium (`k` low) |
| `restoration` | see the table above | envelope medium; M&E and IT low |
| `failure_thresholds` | `d_me_fail` 0.45, `d_it_fail` 0.70, `d_env_fail` 0.30 | low; `d_env_fail` medium |
| `onsite` | `switch_days` 0.17, `resupply_days` 3, `v_noresupply_kt` 64 | medium; `v_noresupply_kt` low |
| `tier_defaults` | see [Tier defaults](#tier-defaults) | medium |

!!! warning "Research values, not calibrated parameters"
    There are no OED-native calibration cases for data centres. The loader logs one warning naming
    every `placeholder` entry, and `DataCentreModel` warns when a parameter group is one
    (`DataCentreParams.placeholder_groups`, which for the shipped set is `('value_split',)`).
    Entries tagged `0.5-low-confidence` are sourced but rest on judgement or few observations.
    Compare data-centre portfolios with each other rather than reading absolute numbers off them.

## Limitations

Each item below is quantified on the worked-example site.

- **Site wind proxies the regional grid outage.** Residual scatter is about a factor of two. The
  research suggests multipliers of ×0.6 (hardened post-2006 Florida IOU), ×1.5 (rural co-op) and
  ×2.5 (barrier island); at 100 kt these move BI days from 22.11 to 18.50, 26.62 and 35.71. There is
  no exposure field to key them on, so apply them by hand if you know the utility. At 120 kt they
  change nothing, because the envelope keeps the site down for 80 days.
- **Fuel resupply is a fixed grant at a 64 kt step.** The site books 0.40 BI days at 63 kt and 2.34
  at 65 kt. Treat locations within a few knots of 64 kt as uncertain by that factor. Real fuel
  logistics are bimodal and usually limited on site (flooded pumps, bulk tanks). More fuel has
  diminishing returns: 12 h to 336 h moves BI days at 100 kt only from 22.93 to 16.01.
- **No cooling or make-up-water term.** Cooling loss is folded into `d_me_fail` = 0.45 (rather than
  the ~0.6 that power plant alone would justify), and raising it to 0.60 barely moves the result
  (22.11 to 21.90 BI days). Outages such as NOAA Asheville's (over 15 days offline after the
  municipal water supply failed, at winds the model scores as harmless) are out of reach.
- **No generator or transfer-switch reliability.** Transfer always succeeds at
  \(\tau_{\text{sw}}\). Surveys attribute 27–28 % of power-related outages to generators and 34–36 %
  to transfer switches. A sketched term \(p_{\text{start}} e^{-\lambda \cdot 24t}\) with
  \(p_{\text{start}}\) 0.97 and \(\lambda\) 2.5 × 10⁻³ /h implies 91 % survival at 24 h and 64 % at
  a week. This bias only lowers losses.
- **Value split is a placeholder.** Sweeping it from 40/60 to 85/15 moves coverage 1 at 120 kt
  from 15,998,778 to 13,296,047 USD (+6.0 % and −11.9 % against the shipped 15,097,867), with no effect on coverages 2–4 or on submissions that state
  `OtherTIV` with `other_is_mande` on.
- **One occupancy, one peril.** Coverage 4 is zero for non-data-centre locations. Storm surge and
  flood are not modelled, although every documented Manhattan data-centre loss in Sandy was surge.
- **Marine wind basis.** The curves and \(T_{\text{grid}}\) are evaluated on the package-default
  marine 1-min wind. On the opt-in [land surface](land-surface.md), Michael's sustained wind at the
  40 synthetic sites of the [portfolio guide](../user-guide/data-centre-portfolio.md) is a median
  0.62 of the marine value (0.55–0.98). The data-centre parameters have not been re-expressed on
  that basis, and a library run is not checked for the mismatch (see the
  [curve library](curve-library.md) warning).

![Over-land against marine peak wind at the data-centre sites during Hurricane Michael](../assets/figures/dc_land.png#only-light){ width="100%" }
![Over-land against marine peak wind at the data-centre sites during Hurricane Michael](../assets/figures/dc_land_dark.png#only-dark){ width="100%" }
*Figure: a, peak over-land 1-min sustained wind and 3-s gust (kt) against peak marine 1-min
sustained wind (kt) at 40 synthetic data-centre sites during Hurricane Michael (2018); b,
over-land / marine sustained ratio (dimensionless) across the sites. Land cover: ESA WorldCover
2021, CC-BY 4.0.*

## Related pages

- [Curve library](curve-library.md): YAML schema, fallback chain, secondary uncertainty
- [Vulnerability parameter research](data-centre-assumptions.md): parameter-by-parameter sources
- [Data-centre portfolios](../user-guide/data-centre-portfolio.md) and
  [Policy terms](../user-guide/financial-terms.md)
- [Limitations & validation](limitations.md)
- [Notebook 05](../notebooks/05_data_centre_portfolio.ipynb) ·
  [Notebook 06](../notebooks/06_curve_library_playground.ipynb)
