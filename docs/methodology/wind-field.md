# Wind field

NatCat's hazard model is a parametric modified-Rankine vortex with a storm-motion asymmetry
correction, evaluated over the full track to produce a maximum-wind footprint. Since natcat 0.2 its
two free parameters &#8212; the radial decay of the vortex and the size of the motion term &#8212;
are fitted to **observed NHC wind radii**, never to losses. Why that separation matters is the
subject of [Calibration](calibration.md); this page is the
wind field itself.

## Rankine vortex

The classical Rankine vortex (Rankine, in the fluid-dynamics literature; applied to tropical
cyclones since at least the mid-20th century) models the tangential wind speed \(v\) at radius
\(r\) from the storm centre as solid-body rotation inside the radius of maximum wind (RMW,
\(R\)) and a power-law decay outside it:

\[
v(r) =
\begin{cases}
v_{\text{sym}} \cdot \dfrac{r}{R}, & r < R \\[4pt]
v_{\text{sym}} \cdot \left(\dfrac{R}{r}\right)^{n}, & r \ge R
\end{cases}
\]

where \(v_{\text{sym}}\) is the maximum wind of the symmetric vortex (kt, see
[Motion asymmetry](#motion-asymmetry)) and \(n\) is the **decay exponent**.

### The exponent depends on intensity

A single exponent cannot describe every storm. Inverting the profile against observed wind radii
(the [fit](#fitting-the-wind-field-to-observed-wind-radii) below) gives a decay that steepens
steadily with intensity:

| Saffir&#8211;Simpson category | Median implied exponent |
|---|---|
| Category 1 | 0.45 |
| Category 2 | 0.56 |
| Category 3 | 0.59 |
| Category 4 | 0.62 |
| Category 5 | 0.68 |

Intense hurricanes have compact cores whose wind falls away quickly outside the eyewall; weak ones
are broad and flat. This is the structure Mallen, Montgomery & Wang (2005) describe from
flight-level composites, and it is why Willoughby, Darling & Rahn (2006) let their profile's outer
exponent vary with intensity rather than fixing it.

NatCat's default is therefore a linear relation in the symmetric maximum wind, in knots:

\[
n(v) = \operatorname{clip}\Big(0.55 + 0.27 \cdot \frac{v - 100}{100},\; 0.3,\; 1.0\Big)
\]

(`intensity_decay_exponent`, with `DECAY_EXPONENT_INTERCEPT = 0.55`, `DECAY_EXPONENT_SLOPE = 0.27`
and `DECAY_EXPONENT_BOUNDS = (0.3, 1.0)`). `DEFAULT_DECAY_EXPONENT` is now `None`, which means
"use the relation"; passing a float still forces one exponent for every storm.

| Exponent | Interpretation |
|---|---|
| `exponent=None` (**NatCat default**) | The intensity-dependent relation above: 0.47 at 70 kt, 0.55 at 100 kt, 0.69 at 150 kt |
| `exponent=0.5` | The single loss-tuned value of natcat 0.1. Unbiased for Category 1, but a factor 1.9 too wide at Category 5 |
| `exponent=1.0` | Classical Rankine vortex |
| `exponent=2.0` | Steeper-than-physical decay; the package's original, pre-calibration default |

```python
from natcat.hazards.wind_field import intensity_decay_exponent, rankine_vortex

n = intensity_decay_exponent(135.0)          # 0.64 at Hurricane Michael's landfall intensity
v = rankine_vortex(r, vmax=100.0, rmw=25.0, exponent=None)   # None = use the relation
```

![Radial wind profile for varying decay exponents](../assets/figures/wind_profile.png){ width="100%" }
*Figure: tangential wind speed vs. radius for the default intensity-dependent exponent and for the
fixed values 0.5, 1.0 and 2.0, at the same \(v_{\max}\) and \(R\).*

## Motion asymmetry

A moving storm is not azimuthally symmetric: the side where the vortex rotation and the storm's
translation add constructively ("right of track" in the Northern Hemisphere, for a
cyclonic/counterclockwise vortex) is stronger than the side where they oppose. NatCat adds a
first-order correction:

\[
v_{\text{total}} = v_{\text{sym}}(r) + f \cdot v_{t} \cdot \sin(\Delta\theta)
\]

\[
\Delta\theta = \big[(\theta_{\text{point}} - \theta_{\text{heading}} + 180) \bmod 360\big] - 180
\]

where \(v_t\) is the translation speed, \(\theta_{\text{point}}\) is the bearing from the storm
centre to the location of interest, \(\theta_{\text{heading}}\) is the storm's heading, and \(f\)
is the **asymmetry factor** (`DEFAULT_ASYMMETRY_FACTOR = 0.35`, fitted jointly with the exponent
relation to the same wind radii; it was 0.3 in natcat 0.1 and 0.5 before that).
\(\Delta\theta\) is wrapped to \((-180^\circ, 180^\circ]\) so that positive values are to the right
of the track and negative values to the left.

### The best-track wind already contains the motion

A best-track maximum wind is the strongest wind found anywhere in the storm, and that point sits to
the right of the track, where the motion term is largest. Adding \(f \cdot v_t\) on top of it
therefore double-counts the storm's own motion. natcat 0.1 did exactly that: Hurricane Michael, a
140 kt best track moving at about 12 kt, peaked at 143 kt in the model.

Since 0.2 the symmetric vortex is built on a reduced maximum wind,

\[
v_{\text{sym,max}} = \max\big(v_{\max} - f \cdot v_t,\; 0.5\,v_{\max}\big)
\]

(`symmetric_vmax`; the floor keeps a slow, weak storm from losing its whole vortex to a fast
translation). The peak of the *total* field, right of track at the RMW, is then exactly the
best-track \(v_{\max}\), and the left-of-track side is correspondingly weaker. Pass
`vmax_includes_motion=False` to `max_wind_footprint`, `max_wind_history` or
`TropicalCycloneHazard` to restore the natcat 0.1 behaviour.

```python
from natcat.hazards.wind_field import motion_asymmetry, symmetric_vmax

v_sym_max = symmetric_vmax(vmax, translation_speed, asymmetry_factor=0.35)
v_total = v_sym + motion_asymmetry(bearing_to_point, heading, translation_speed, factor=0.35)
```

## Fitting the wind field to observed wind radii

The exponent relation and the asymmetry factor are fitted by
`scripts/calibrate_wind_field.py` (module `natcat.calibration.wind_radii`) against the wind radii
the NHC itself reports in the best track &#8212; not against loss. A wind field should be judged on
whether it reproduces observed winds; using storm losses to choose it is what produced the
compensating errors described in [Calibration](calibration.md#what-went-wrong-in-natcat-01).

### Data

ATCF best-track records carry, for each fix, the radius to which 34, 50 and 64 kt winds extend in
each of four quadrants (NE, SE, SW, NW). The fit uses seasons **2004&#8211;2020** &#8212; the NHC
has post-analysed wind radii from 2004 onwards &#8212; restricted to hurricane fixes
(`storm_type == "HU"`, \(v_{\max} \ge 64\) kt) equatorward of 45&deg; that also report an observed
RMW. That is **5,254 fix-threshold rows from 131 Atlantic storms**.

`load_wind_radii(data_dir)` assembles the table; `model_wind_radii` evaluates the wind field the
way the NHC defines the radii &#8212; the *largest* radius within each quadrant at which the total
wind (symmetric vortex plus motion asymmetry) still reaches the threshold, not the first crossing.
A quadrant the model fails to reach at all is scored at the RMW rather than dropped, so a wind
field cannot improve its score by shrinking out of the comparison.

### Objective

The same log-ratio objective as the loss calibration, on radii instead of losses:

\[
J = \operatorname{mean}\Big[\log_{10}\big(R_{\text{model}} / R_{\text{obs}}\big)\Big]^2
\]

and \(10^{\sqrt{J}}\) is again reported as a **typical factor error**: the multiplicative miss of a
quadrant radius at the RMS residual.

### Result

`fit_wind_field(radii, folds=4)` returns a `WindFieldFit`:

| | Intercept | Slope | Asymmetry \(f\) | Typical factor error |
|---|---|---|---|---|
| Fitted | 0.556 | 0.273 | 0.348 | **1.542x** |
| Shipped (rounded) | 0.55 | 0.27 | 0.35 | 1.542x |
| 4-fold cross-validation, whole storms held out | 0.554&#8211;0.560 | 0.270&#8211;0.279 | 0.337&#8211;0.352 | **1.545x** |
| natcat 0.1 (`exponent=0.5`, `f=0.3`) | &#8212; | &#8212; | &#8212; | 1.624x |

Cross-validated error equal to in-sample error, and fold parameters stable to the third decimal,
mean there is nothing here to overfit: three parameters against 5,254 observations from 131 storms.

The gain over natcat 0.1 is not in the headline number &#8212; 1.62x to 1.54x &#8212; but in where
the error sits. A single exponent of 0.5 is unbiased for Category 1 and then widens the wind field
progressively as the storm intensifies, which is precisely backwards, and worst for exactly the
storms that drive loss:

| Median modelled/observed radius | C1 | C2 | C3 | C4 | C5 |
|---|---|---|---|---|---|
| natcat 0.1 | 1.00 | 1.24 | 1.35 | 1.53 | **1.92** |
| natcat 0.2 | 1.00 | 1.11 | 1.10 | 1.05 | **1.04** |

and by threshold, natcat 0.2 gives 1.07 at 34 kt, 0.97 at 50 kt and 1.07 at 64 kt &#8212; no
systematic tilt between the core and the outer field.

Hurricane Michael at landfall (135 kt, RMW 15 nm, 2018-10-10 18Z) makes the difference concrete.
Observed mean 34/50/64 kt radii were about **102/60/30 nm**; natcat 0.1 modelled **236/109/67 nm**,
better than a factor of two too wide at every threshold. That over-wide footprint is the direct
cause of the faint damage the README animation used to show across the whole US Southeast.

![Decay exponent and wind-radius bias, before and after the fit](../assets/figures/wind_field_fit.png){ width="100%" }
*Figure: left, the decay exponent implied by observed wind radii as a function of intensity, with
the fitted relation and the constant 0.5 of natcat 0.1; right, the median ratio of modelled to
observed wind radius per Saffir&#8211;Simpson category for both wind fields.*

### What was tried and rejected

- **Latitude as an extra predictor** of the decay exponent added nothing measurable and was dropped.
- **A radius-decaying (Phadke-type) asymmetry**, in which the motion contribution falls off away
  from the core rather than staying constant, scored slightly *worse* on these radii (1.552x
  against 1.542x). The constant factor is kept because it is simpler and fits marginally better,
  not because the physics is settled.
- **Two literature profiles**, scored on the same data with no fitting at all:

    | Profile | Behaviour on the 2004&#8211;2020 radii |
    |---|---|
    | Willoughby, Darling & Rahn (2006), dual-exponential | About 1.3x too wide at every intensity. It is fitted to *flight-level* winds, which decay more slowly with radius than surface winds. |
    | Holland (1980) with the Willoughby & Rahn (2004) \(B\) | Unbiased overall, but too narrow at 34 kt (0.77&#8211;0.80) and too wide at 64 kt (1.2&#8211;1.27) &#8212; the wrong outer shape. |

    Neither is usable off the shelf for surface winds, which is why NatCat fits an empirical
    surface-wind profile rather than adopting one.

### What the residual scatter is

1.54x is not measurement noise; it is **storm-to-storm size variability that intensity and RMW alone
cannot predict**. Two Category 3 hurricanes with the same RMW can have 34 kt radii differing by a
factor of two, and nothing in a best-track fix distinguishes them. Closing that gap needs a size
predictor the model does not have.

One bias is worth stating explicitly in the other direction: NHC quadrant radii are *maximum*
extents within a quadrant, so a model tuned to be unbiased against them is, if anything, slightly
wide &#8212; the conservative side of the error.

## Radius of maximum wind (RMW)

Best tracks before about 2005 carry no observed RMW at all, and even later fixes have frequent
gaps, so `fill_missing_rmw` has to substitute *something* for a large share of every track. The
default, `method="willoughby"`, uses the empirical fit of Willoughby, Darling & Rahn (2006), eq. 7a:

\[
R_{\max}\ [\text{km}] = 46.4 \cdot \exp\big(-0.0155\, v_{\max}\ [\text{m/s}] + 0.0169\, |\phi|\big)
\]

with \(v_{\max}\) the maximum sustained wind and \(\phi\) the latitude in degrees: stronger storms
have tighter cores, and storms at higher latitude are broader for the same intensity. It replaces
the coarse intensity-class step table this package used previously (`method="step"`, still
available), which assigned every Category 4+ storm a flat 25 nm RMW regardless of how compact it
actually was &#8212; Hurricane Michael's observed RMW at landfall was 6&#8211;10 nm, so the step table
overstated it by roughly 2.5&#8211;4x and, because the Rankine core scales the whole footprint,
concentrated far too little wind (and far too much loss) near the eyewall. If `storm_type == "EX"`
(extratropical), the resulting RMW &#8212; from either method &#8212; is multiplied by 1.5, since
extratropical transition broadens the wind field even as peak winds weaken.

![RMW relations for missing values](../assets/figures/rmw_heuristic.png){ width="100%" }
*Figure: RMW (nm) vs. maximum sustained wind speed (kt) &#8212; the Willoughby relation at 15/25/35&deg;N
against the legacy step table (dashed).*

## Footprint computation

`max_wind_footprint(track, coords, *, vortex="rankine", asymmetry_factor=DEFAULT_ASYMMETRY_FACTOR, exponent=DEFAULT_DECAY_EXPONENT, vmax_includes_motion=True, chunk_size=200_000)`
evaluates the wind field at every combination of track point and target coordinate and reduces to
the running maximum per location:

\[
\text{footprint}_j = \max_{i \in \text{track}} v_{\text{total}}(i, j)
\]

This is computed as a single vectorised `(T, N)` broadcast in `chunk_size`-bounded blocks (never a
Python loop over track points), and `max_wind_history` extends this to a full `(T, N)` array of
cumulative running maxima via `numpy.maximum.accumulate` &#8212; one pass over the track regardless
of how many timestamps are later sampled from it. `TropicalCycloneHazard.compute_intensity_history`
uses exactly this to support time-evolving loss without recomputing the footprint at every step.

The whole track is evaluated, including the post-landfall decay phase.
`truncate_after_hurricane` &#8212; which cut the track after its last hurricane-strength fix &#8212;
is **off by default** since 0.2. It existed to stop the broad, weak circulation of a decaying storm
from generating trace damage through the old low-threshold damage curve; with a damage function
that is exactly zero below 50 kt that no longer happens, and truncation threw away real wind loss.
Isaias (2020) did most of its damage as a tropical storm in the Northeast: its modelled/observed
ratio rises from 0.14 to 0.50 when the full track is used.

## Temporal sampling

Because the footprint is a maximum over discrete track positions, the track has to be sampled
finely enough that every location near the track is visited by the eyewall. Between two centres a
distance \(d\) apart, a point on the track line is at best \(d/2\) from the nearest centre;
with \(d > 2\,R_{\max}\) it never sees \(V_{\max}\) and the swath degenerates into a string of
discs. The step must therefore satisfy

\[
\Delta t \ll \frac{R_{\max}}{c}
\]

with \(c\) the translation speed. For a compact hurricane (\(R_{\max} = 10\) nm, \(c = 15\) kt)
that is well under 40 minutes; at a 1-hour step Hurricane Michael's modelled loss on the Florida
LitPop portfolio drops by half. `prepare_track`/`load_best_track` therefore default to
`DEFAULT_TRACK_FREQ = "5min"`. The stochastic `LossSimulator` interpolates synthetic tracks at its
own `freq`; its default trades some of this accuracy for run time on thousands of storms.

## What is not modelled

The fit above buys an unbiased *over-water parametric* wind field. Four things it deliberately does
not do, all of which matter for loss:

- **No land-roughness reduction, by default.** A best-track \(v_{\max}\) is an over-water value.
  Surface winds over land are roughly 15&#8211;20 % lower, and with a damage function cubic in the
  wind excess that is a large effect on intense landfalls. No reduction is applied on the default
  hazard. The published damage functions NatCat uses (Emanuel 2011, Eberenz et al. 2021) were
  themselves calibrated on parametric winds with no roughness correction, so the half-damage wind
  speed absorbs it consistently &#8212; but it is absorbed, not modelled, and the two would separate
  on any portfolio whose terrain differs from the US coastal average. The opt-in
  [land surface](land-surface.md) models it explicitly, from land cover and wind direction.
- **No gust conversion, by default.** Every wind speed the default hazard returns is a 1-minute
  sustained wind at 10 m. Some vulnerability curves in the literature (Hazus among them) expect a
  3-second gust basis; see [Limitations](limitations.md#vulnerability). With a land surface,
  `intensity_measure="gust_3s"` produces an over-land 3-second gust, though it is the weaker half
  of that model &#8212; see [Land surface](land-surface.md#validation-against-station-winds).
- **No storm-size predictor.** Intensity and RMW do not determine how far a storm's outer winds
  reach, so a compact storm stays too wide. Michael at landfall is still about 1.4x too wide:
  modelled NE/SE/SW/NW 34 kt radii of 150/155/130/110 nm against observed 90/140/100/80 nm.
- **Tropical-storm-strength fixes were not part of the fit.** The radii fit uses hurricane fixes
  only, so the profile's behaviour for a 40&#8211;60 kt storm is an extrapolation of the relation,
  bounded below at \(n = 0.3\).

`calibrate_hazard_grid` and `implied_decay_exponents` still exist as diagnostics, but no package
default is chosen by them any more.

## References

- Rankine vortex &#8212; classical fluid-dynamics idealization, applied to tropical cyclone wind
  fields throughout the parametric-model literature.
- Holland, G. J. (1980). *An Analytic Model of the Wind and Pressure Profiles in Hurricanes.*
  Monthly Weather Review, 108(8), 1212&#8211;1218.
- Willoughby, H. E., & Rahn, M. E. (2004). *Parametric Representation of the Primary Hurricane
  Vortex. Part I: Observations and Evaluation of the Holland (1980) Model.* Monthly Weather Review,
  132(12), 3033&#8211;3048.
- Willoughby, H. E., Darling, R. W. R., & Rahn, M. E. (2006). *Parametric Representation of the
  Primary Hurricane Vortex. Part II: A New Family of Sectionally Continuous Profiles.* Monthly
  Weather Review, 134(4), 1102&#8211;1120.
- Mallen, K. J., Montgomery, M. T., & Wang, B. (2005). *Reexamining the Near-Core Radial Structure
  of the Tropical Cyclone Primary Circulation: Implications for Vortex Resiliency.* Journal of the
  Atmospheric Sciences, 62(2), 408&#8211;425.
- National Hurricane Center. *Best-track (B-deck) wind radii, ATCF format.*
  <https://www.nrlmry.navy.mil/atcf_web/docs/database/new/abdeck.txt>
