# Wind field

The hazard model is a parametric Rankine vortex with a first-order storm-motion asymmetry,
evaluated at every track point and reduced to the maximum wind per location. Its two free
components, an intensity-dependent decay exponent and the asymmetry factor, are fitted to observed
NHC wind radii, never to losses. Defaults: \(n = 0.55 + 0.27\,(v - 100)/100\), asymmetry factor
0.35, radius of maximum wind from Willoughby et al. (2006), track sampled every 5 minutes. An
opt-in [land surface](land-surface.md) adds terrain roughness and gusts.

## Rankine vortex

Tangential wind \(v\) at radius \(r\) grows linearly inside the radius of maximum wind (RMW,
\(R\)) and decays as a power law outside it:

\[
v(r) =
\begin{cases}
v_{\text{sym}} \cdot \dfrac{r}{R}, & r < R \\[4pt]
v_{\text{sym}} \cdot \left(\dfrac{R}{r}\right)^{n}, & r \ge R
\end{cases}
\]

\(v_{\text{sym}}\) is the maximum wind of the symmetric vortex (kt, see
[Motion asymmetry](#motion-asymmetry)) and \(n\) the decay exponent.

### Intensity-dependent decay exponent

Intense hurricanes have compact cores and weak ones are broad (Mallen, Montgomery & Wang 2005;
Willoughby, Darling & Rahn 2006). Median exponent implied by observed wind radii:

*Table: median decay exponent \(n\) implied by observed NHC wind radii, by Saffir–Simpson category; \(n\) dimensionless.*

| Category | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| Implied \(n\) | 0.45 | 0.56 | 0.59 | 0.62 | 0.68 |

The default is a linear relation in the symmetric maximum wind (kt):

\[
n(v) = \operatorname{clip}\Big(0.55 + 0.27 \cdot \frac{v - 100}{100},\; 0.3,\; 1.0\Big)
\]

(`intensity_decay_exponent`; `DECAY_EXPONENT_INTERCEPT = 0.55`, `DECAY_EXPONENT_SLOPE = 0.27`,
`DECAY_EXPONENT_BOUNDS = (0.3, 1.0)`). `DEFAULT_DECAY_EXPONENT = None` selects the relation; a
float forces one exponent for every storm.

*Table: choices of `DEFAULT_DECAY_EXPONENT`; exponent dimensionless, wind in kt (1-min sustained, 10 m).*

| Exponent | Interpretation |
|---|---|
| `None` (default) | The relation above: 0.47 at 70 kt, 0.55 at 100 kt, 0.69 at 150 kt |
| `0.5` | natcat 0.1's single value; unbiased at Category 1, 1.9x too wide at Category 5 |
| `1.0` | Classical Rankine vortex |
| `2.0` | Steeper than observed; the original pre-calibration default |

```python
from natcat.hazards.wind_field import intensity_decay_exponent, rankine_vortex

n = intensity_decay_exponent(135.0)                          # 0.64
v = rankine_vortex(r, vmax=100.0, rmw=25.0, exponent=None)   # None = use the relation
```

`TropicalCycloneHazard(..., decay_exponent=...)` and `max_wind_footprint(..., exponent=...)`
expose the same choice.

![Radial wind profile for varying decay exponents](../assets/figures/wind_profile.png#only-light){ width="100%" }
![Radial wind profile for varying decay exponents](../assets/figures/wind_profile_dark.png#only-dark){ width="100%" }
*Figure: a, 1-min sustained wind (kt) against radius from the storm centre (nm) for the default
intensity-dependent exponent and the fixed values 0.5, 1.0 and 2.0, at \(v_{\max}\) 120 kt and
RMW 20 nm; b, the wind at the RMW (kt) against bearing relative to the storm heading (°) at a
translation speed of 15 kt.*

## Motion asymmetry

On the right of track (Northern Hemisphere) rotation and translation add; on the left they
oppose. NatCat adds a first-order correction:

\[
v_{\text{total}} = v_{\text{sym}}(r) + f \cdot v_{t} \cdot \sin(\Delta\theta)
\]

\[
\Delta\theta = \big[(\theta_{\text{point}} - \theta_{\text{heading}} + 180) \bmod 360\big] - 180
\]

\(v_t\) is the translation speed, \(\theta_{\text{point}}\) the bearing from the storm centre to
the location, \(\theta_{\text{heading}}\) the storm heading and \(f\) the asymmetry factor
(`DEFAULT_ASYMMETRY_FACTOR = 0.35`). \(\Delta\theta\) is wrapped to \((-180^\circ, 180^\circ]\),
positive to the right of track.

A best-track maximum wind already contains the motion term, so the symmetric vortex is built on a
reduced maximum wind,

\[
v_{\text{sym,max}} = \max\big(v_{\max} - f \cdot v_t,\; 0.5\,v_{\max}\big)
\]

(`symmetric_vmax`), so the peak of the total field equals the best-track \(v_{\max}\).
`vmax_includes_motion=False` adds the motion term on top instead, as natcat 0.1 did.

```python
from natcat.hazards.wind_field import motion_asymmetry, symmetric_vmax

v_sym_max = symmetric_vmax(vmax, translation_speed, asymmetry_factor=0.35)
v_total = v_sym + motion_asymmetry(bearing_to_point, heading, translation_speed, factor=0.35)
```

## Fitting the wind field to observed wind radii

`scripts/calibrate_wind_field.py` (module `natcat.calibration.wind_radii`) fits the exponent
relation and the asymmetry factor to the wind radii the NHC reports in the best track.

### Data

ATCF best tracks give, per fix, the radius of 34, 50 and 64 kt winds in each quadrant (NE, SE, SW,
NW). The fit uses seasons 2004–2020 (NHC post-analysed radii), hurricane fixes only
(`storm_type == "HU"`, \(v_{\max} \ge 64\) kt) equatorward of 45° with an observed RMW: 5,254
fix-threshold rows from 131 Atlantic storms.

`model_wind_radii` follows the NHC definition: the largest radius in each quadrant at which the
total wind still reaches the threshold. A quadrant the model does not reach is scored at the RMW,
not dropped.

### Objective

The same log-ratio objective as the [loss calibration](calibration.md#objective-function), on
radii:

\[
J = \operatorname{mean}\Big[\big(\log_{10}(R_{\text{model}} / R_{\text{obs}})\big)^2\Big]
\]

\(10^{\sqrt{J}}\) is the typical factor error of a quadrant radius.

### Result

`fit_wind_field(radii, folds=4)` returns a `WindFieldFit`:

*Table: fitted and shipped wind-field parameters on 5,254 NHC quadrant radii (2004–2020); intercept, slope and \(f\) dimensionless, factor error on quadrant radius.*

| | Intercept | Slope | Asymmetry \(f\) | Typical factor error |
|---|---|---|---|---|
| Fitted | 0.556 | 0.273 | 0.348 | 1.542x |
| Shipped (rounded) | 0.55 | 0.27 | 0.35 | 1.542x |
| 4-fold cross-validation, whole storms held out | 0.554–0.560 | 0.270–0.279 | 0.337–0.352 | 1.545x |
| natcat 0.1 (`exponent=0.5`, `f=0.3`) | - | - | - | 1.624x |

Cross-validated and in-sample error agree and the fold parameters are stable. The main gain over
a single exponent of 0.5 is the bias by intensity:

*Table: median modelled/observed quadrant wind radius by Saffir–Simpson category; ratio dimensionless.*

| Median modelled/observed radius | C1 | C2 | C3 | C4 | C5 |
|---|---|---|---|---|---|
| natcat 0.1 | 1.00 | 1.24 | 1.35 | 1.53 | 1.92 |
| Shipped (0.55 / 0.27 / 0.35) | 1.00 | 1.11 | 1.10 | 1.05 | 1.04 |

All numbers on this page are for the shipped, rounded parameters; the unrounded fit gives
1.00/1.10/1.08/1.04/1.00. By threshold the shipped set gives 1.07 at 34 kt, 0.97 at 50 kt and 1.07
at 64 kt. For Hurricane Michael at landfall (10 Oct 2018, 17:30 UTC, 140 kt, RMW 10 nm), observed
mean 34/50/64 kt radii were about 102/60/30 nm; natcat 0.1 modelled 236/109/67 nm.

![Decay exponent and wind-radius bias, before and after the fit](../assets/figures/wind_field_fit.png#only-light){ width="100%" }
![Decay exponent and wind-radius bias, before and after the fit](../assets/figures/wind_field_fit_dark.png#only-dark){ width="100%" }
*Figure: a, the decay exponent implied by observed radii (dimensionless) against maximum sustained
wind (kt), with the shipped relation and the constant 0.5 of natcat 0.1; b, median
modelled/observed radius (dimensionless) per Saffir–Simpson category for both wind fields.*

The remaining 1.54x is storm-size variability that intensity and RMW cannot predict. NHC quadrant
radii are maximum extents, so a model unbiased against them errs slightly wide.

### Tried and rejected

*Table: alternative wind-field forms scored on the same radii; errors as factor on quadrant radius.*

| Alternative | Result on the 2004–2020 radii |
|---|---|
| Latitude as an extra predictor of \(n\) | No measurable gain |
| Radius-decaying (Phadke-type) asymmetry | 1.552x against 1.542x |
| Willoughby, Darling & Rahn (2006) dual-exponential, unfitted | About 1.3x too wide at every intensity (fitted to flight-level winds) |
| Holland (1980) with the Willoughby & Rahn (2004) \(B\), unfitted | Unbiased overall, but 0.77–0.80 at 34 kt and 1.20–1.27 at 64 kt |

## Radius of maximum wind (RMW)

Best tracks before about 2005 carry no observed RMW, and later tracks have gaps.
`fill_missing_rmw(method="willoughby")` (default) fills them with Willoughby, Darling & Rahn
(2006), eq. 7a:

\[
R_{\max}\ [\text{km}] = 46.4 \cdot \exp\big(-0.0155\, v_{\max}\ [\text{m/s}] + 0.0169\, |\phi|\big)
\]

with \(\phi\) the latitude in degrees. Stronger storms have tighter cores; higher-latitude storms
are broader at the same intensity.

`method="step"` keeps the older intensity-class table (80/60/40/25/15 nm at < 35/64/96/137 kt and
above). It assigns 25 nm to Category 4 storms regardless of size; Michael (2018) had a best-track
landfall RMW of 10 nm, so the step table overstated its core 2.5x. Extratropical fixes
(`storm_type == "EX"`) have their RMW multiplied by 1.5, whether observed or filled.

![RMW relations for missing values](../assets/figures/rmw_heuristic.png#only-light){ width="100%" }
![RMW relations for missing values](../assets/figures/rmw_heuristic_dark.png#only-dark){ width="100%" }
*Figure: radius of maximum wind (nm) against maximum sustained wind (kt): the Willoughby relation
at 15/25/35°N against the step table (dashed).*

## Footprint computation

`max_wind_footprint(track, coords, *, vortex="rankine", asymmetry_factor=DEFAULT_ASYMMETRY_FACTOR, exponent=DEFAULT_DECAY_EXPONENT, vmax_includes_motion=True, land_surface=None, intensity_measure="sustained_1min", chunk_size=200_000)`
evaluates the wind at every (track point, location) pair and keeps the maximum per location:

\[
\text{footprint}_j = \max_{i \in \text{track}} v_{\text{total}}(i, j)
\]

The computation is a vectorised `(T, N)` broadcast in `chunk_size` blocks. `max_wind_history`
returns the running maximum over time (`numpy.maximum.accumulate`), which
`TropicalCycloneHazard.compute_intensity_history` uses for time-evolving loss.

The whole track is evaluated, including the post-landfall decay; `truncate_after_hurricane` is off
by default. With no damage below 50 kt the weak phase adds no spurious loss, and cutting it removes
real loss: on the shipped curve Isaias (2020) goes from a modelled/observed ratio of 0.18 with the
truncated track to 0.24 with the full track.

## Temporal sampling

The footprint is a maximum over discrete track positions, so the eyewall must pass over every
location near the track. With centres \(d\) apart, a point on the track line is up to \(d/2\) from
the nearest centre; for \(d > 2\,R_{\max}\) it never sees \(v_{\max}\) and the swath becomes a string
of discs. The time step must satisfy

\[
\Delta t \ll \frac{R_{\max}}{c}
\]

with \(c\) the translation speed. For a compact hurricane (\(R_{\max} = 10\) nm, \(c = 15\) kt)
that is well under 40 minutes. At a 1-hour step, Michael's modelled loss on the Florida LitPop
portfolio halves. `prepare_track`, `load_best_track` and `LossSimulator(freq=...)` therefore default
to `DEFAULT_TRACK_FREQ = "5min"`.

Between the six-hourly fixes, `prepare_track(method=...)` and `load_best_track(method=...)`
interpolate linearly by default. `method="spline"` gives a smooth path (natural cubic spline in
latitude and longitude, so the heading turns continuously) and a monotone PCHIP interpolant for
intensity, RMW and pressure, which never overshoots the observed values. `method="cubic"` is kept
for backward compatibility; it can overshoot rapidly changing intensities.

## What is not modelled

The default hazard is an over-water parametric wind field. It does not model:

- **Land roughness.** Over open terrain (\(z_0\) = 0.03 m) the land-surface chain gives a
  sustained wind 16 % below the over-water value (site coefficient 0.839); at the validation
  airports the realised coefficient averages 0.71. The damage functions NatCat uses (Emanuel 2011, Eberenz et al. 2021) were calibrated on
  winds without this reduction, so \(v_{\text{half}}\) absorbs it. The opt-in
  [land surface](land-surface.md) models it.
- **Gusts.** The default hazard returns a 1-minute sustained wind at 10 m. Curves on a 3-second
  gust basis (Hazus among them) need a conversion; see
  [Limitations](limitations.md#vulnerability). With a land surface,
  `intensity_measure="gust_3s"` returns an over-land 3-second gust, the less validated half of that
  model.
- **Storm size.** Intensity and RMW do not determine how far the outer winds reach. Michael at
  landfall is still about 1.33x too wide: modelled NE/SE/SW/NW 34 kt radii of 150/155/130/110 nm
  against observed 90/140/100/80 nm.
- **Tropical-storm structure.** The radii fit uses hurricane fixes only; for 40–60 kt storms the
  relation is extrapolated, bounded below at \(n = 0.3\).

## References

- Holland, G. J. (1980). An Analytic Model of the Wind and Pressure Profiles in Hurricanes.
  *Monthly Weather Review*, 108(8), 1212–1218.
- Willoughby, H. E., & Rahn, M. E. (2004). Parametric Representation of the Primary Hurricane
  Vortex. Part I: Observations and Evaluation of the Holland (1980) Model. *Monthly Weather
  Review*, 132(12), 3033–3048.
- Willoughby, H. E., Darling, R. W. R., & Rahn, M. E. (2006). Parametric Representation of the
  Primary Hurricane Vortex. Part II: A New Family of Sectionally Continuous Profiles. *Monthly
  Weather Review*, 134(4), 1102–1120.
- Mallen, K. J., Montgomery, M. T., & Wang, B. (2005). Reexamining the Near-Core Radial Structure
  of the Tropical Cyclone Primary Circulation: Implications for Vortex Resiliency. *Journal of the
  Atmospheric Sciences*, 62(2), 408–425.
- National Hurricane Center. *Best-track (B-deck) wind radii, ATCF format.*
  <https://www.nrlmry.navy.mil/atcf_web/docs/database/new/abdeck.txt>
