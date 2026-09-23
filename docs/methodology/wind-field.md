# Wind field

The hazard model is a parametric Rankine vortex with a first-order storm-motion asymmetry,
evaluated at every track point and reduced to the maximum wind per location. Defaults: decay
exponent 0.5, asymmetry factor 0.3, radius of maximum wind from Willoughby et al. (2006), track
sampled every 5 minutes.

## Rankine vortex

Tangential wind \(v\) at radius \(r\) grows linearly inside the radius of maximum wind (RMW,
\(R\)) and decays as a power law outside it:

\[
v(r) =
\begin{cases}
v_{\max} \cdot \dfrac{r}{R}, & r < R \\[4pt]
v_{\max} \cdot \left(\dfrac{R}{r}\right)^{n}, & r \ge R
\end{cases}
\]

\(v_{\max}\) is the maximum sustained wind (kt) and \(n\) the decay exponent.

| Exponent \(n\) | Interpretation |
|----------------|-----------------|
| 0.5 (default) | "Modified Rankine", commonly fitted to observed TC profiles (e.g. Holland 1980) |
| 1 | Classical Rankine vortex |
| 2 | Steeper than observed; the pre-calibration default |

```python
from natcat.hazards.wind_field import rankine_vortex

v = rankine_vortex(r, vmax=100.0, rmw=25.0, exponent=0.5)
```

`DEFAULT_DECAY_EXPONENT = 0.5` and `DEFAULT_ASYMMETRY_FACTOR = 0.3` are the winners of the
[hazard parameter grid](calibration.md#hazard-parameter-grid), which refitted the vulnerability at
every exponent/asymmetry pair against 19 US landfalls. Best-track wind radii independently give a
median exponent of 0.53. The exponent is exposed on `rankine_vortex`, `max_wind_footprint` and
`TropicalCycloneHazard(..., decay_exponent=...)`.

![Radial wind profile for varying decay exponents](../assets/figures/wind_profile.png){ width="100%" }
*Figure: tangential wind speed vs. radius for `exponent` ∈ {0.5, 1.0, 2.0}, same \(v_{\max}\), \(R\).*

## Motion asymmetry

On the right of track (Northern Hemisphere) rotation and translation add; on the left they
oppose. NatCat adds a first-order correction:

\[
v_{\text{total}} = v_{\text{sym}} + f \cdot v_{t} \cdot \sin(\Delta\theta)
\]

\[
\Delta\theta = \big[(\theta_{\text{point}} - \theta_{\text{heading}} + 180) \bmod 360\big] - 180
\]

\(v_{\text{sym}}\) is the symmetric Rankine wind, \(v_t\) the translation speed,
\(\theta_{\text{point}}\) the bearing from the storm centre to the location,
\(\theta_{\text{heading}}\) the storm heading and \(f\) the asymmetry factor (default 0.3).
\(\Delta\theta\) is wrapped to \((-180^\circ, 180^\circ]\), positive to the right of track.

```python
from natcat.hazards.wind_field import motion_asymmetry

v_total = v_sym + motion_asymmetry(bearing_to_point, heading, translation_speed, factor=0.3)
```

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
above). It assigns 25 nm to Category 4 storms regardless of size; Michael (2018) had an observed
landfall RMW of 6-10 nm, so the step table overstated its core by 2.5-4x. Extratropical fixes
(`storm_type == "EX"`) have their RMW multiplied by 1.5, whether observed or filled.

![RMW relations for missing values](../assets/figures/rmw_heuristic.png){ width="100%" }
*Figure: RMW (nm) vs. maximum sustained wind (kt): the Willoughby relation at 15/25/35°N against the
step table (dashed).*

## Footprint computation

`max_wind_footprint(track, coords, *, vortex="rankine", asymmetry_factor=DEFAULT_ASYMMETRY_FACTOR, exponent=DEFAULT_DECAY_EXPONENT, chunk_size=200_000)`
evaluates the wind at every (track point, location) pair and keeps the maximum per location:

\[
\text{footprint}_j = \max_{i \in \text{track}} v_{\text{total}}(i, j)
\]

The computation is a vectorised `(T, N)` broadcast in `chunk_size` blocks. `max_wind_history`
returns the running maximum over time (`numpy.maximum.accumulate`), which
`TropicalCycloneHazard.compute_intensity_history` uses for time-evolving loss.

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

## References

- Holland, G. J. (1980). An Analytic Model of the Wind and Pressure Profiles in Hurricanes.
  *Monthly Weather Review*, 108(8), 1212-1218.
- Willoughby, H. E., Darling, R. W. R., & Rahn, M. E. (2006). Parametric Representation of the
  Primary Hurricane Vortex. Part II: A New Family of Sectionally Continuous Profiles. *Monthly
  Weather Review*, 134(4), 1102-1120.
