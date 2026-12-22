# Stochastic track generator

`SyntheticTCCatalog` generates synthetic tropical cyclone tracks with an empirical Markov model
fitted to the historical ATCF archive, in the spirit of Vickery et al. (2000). Genesis points come
from a kernel density estimate, each step resamples a historical transition from the current grid
cell, and over land the wind decays towards a fitted background value.

## State space

Historical fixes are binned onto a 2° × 2° grid (`grid_size`):

\[
\text{state}(lat, lon) = \left(\left\lfloor \frac{lat}{g} \right\rfloor \cdot g,\ \left\lfloor \frac{lon}{g} \right\rfloor \cdot g\right), \quad g = \texttt{grid\_size}
\]

For every fix except a storm's first, the transition to the next fix is recorded as

\[
(\text{speed}, \text{heading}, \Delta v_{\max}, \Delta \text{RMW})
\]

and grouped by the originating cell. `build_state_table` builds this lookup once.

## Track propagation

`step_track` advances a storm in steps of `time_step_h` (default 3 h):

1. Look up the current grid cell.
2. Draw one historical transition for that cell uniformly at random.
3. Move the storm with the sampled speed and heading (great-circle kinematics).
4. Update intensity and size:
   - **Water:** \(v_{\max} \leftarrow v_{\max} + \Delta v_{\max}\),
     \(\text{RMW} \leftarrow \text{RMW} + \Delta \text{RMW}\).
   - **Land:** \(v_{\max}\) follows the fitted `LandDecayModel` ([Inland decay](#inland-decay));
     RMW grows by a factor of 1.02 per hour over land (`land_rmw_growth`).
   - **Coast crossing:** the land fraction of the step is \(f \in \{0, 0.5, 1\}\) (0.5 when one
     endpoint is on land). The land rule acts on \(f \cdot \Delta t\) hours and the water deltas
     are scaled by \(1 - f\).
   - **Clipping:** \(0 \le v_{\max} \le 185\) kt (`max_wind_kt`) and
     \(5 \le \text{RMW} \le 150\) nm (`max_rmw_nm`; the 5 nm floor is `step_track`'s
     `min_rmw_nm` and not a catalog argument) at every step. This stops the
     random walk from drifting past the strongest storm on record. Genesis values are copied from
     the record and not clipped.

### Inland decay

Over land a cyclone loses its energy source and its wind decays towards a background value.
Following Kaplan & DeMaria (1995), `LandDecayModel` fits

\[
v(t) = v_b + (v_0 - v_b)\, e^{-\alpha t}
\]

by least squares to every over-land fix within `max_hours` (default 48 h) of a landfall at or
above `min_landfall_wind_kt` (default 34 kt). \(v_0\) is the landfall wind, \(v_b\) the
background wind (`floor_kt`) and \(\alpha\) the decay rate (`rate_per_h`).

*Table: accepted values of the `land_decay` argument; rates per hour.*

| `SyntheticTCCatalog(land_decay=...)` | Behaviour |
|---|---|
| `None` (default) | Fit the model in `fit()`; exposed as `catalog.land_decay` |
| `LandDecayModel(...)` | Use as given |
| float, e.g. `0.92` | Legacy multiplicative per-hour rule with no background wind (`LandDecayModel.from_rate`) |

Fitted on the 1900–2020 record: 808 storms make landfall, and the 709 with a landfall at 34 kt or
more give 6,762 over-land fixes within 48 h. Decay rate 0.069/h (e-folding time 14.4 h),
background wind 25.3 kt, RMSE 8.7 kt.

*Table: inland decay models scored on the 6,762 historical over-land fixes; RMSE and bias of maximum sustained wind in kt.*

| Decay model | RMSE | Note |
|---|---|---|
| Fitted (default) | 8.7 kt | |
| Kaplan & DeMaria (1995) Atlantic values (0.095/h, 26.7 kt) | 9.5 kt | |
| Legacy 0.92/h, no background, stop at 15 kt | 21 kt | +19 kt bias; storms lose hurricane strength 3–4x too fast |

![Observed inland decay vs. the fitted model](../assets/figures/land_decay.png#only-light){ width="100%" }
![Observed inland decay vs. the fitted model](../assets/figures/land_decay_dark.png#only-dark){ width="100%" }
*Figure: median observed maximum sustained wind (kt, with inter-quartile band) against time after
landfall (h) for three landfall-intensity classes (1,185 landfall segments of 709 storms; a storm
with several landfalls counts once per landfall), the fitted `LandDecayModel` curve and the legacy
0.92/h rule; grey rules mark 34 kt (TS) and 64 kt (C1).*

Validation over the contiguous US, per storm touching land:

*Table: time spent over the contiguous US at tropical-storm and hurricane force, historical against synthetic; hours per landfalling storm, shares in %.*

| Metric | Historical | Legacy synthetic (0.92/h) | Fitted synthetic |
|---|---|---|---|
| Mean hours over land ≥ 64 kt | 2.8 | 0.8 | 2.1 |
| Mean hours over land ≥ 34 kt | 17.0 | 3.9 | 13.0 |
| Share of landfalling storms > 6 h inland at hurricane force | 14 % | 3 % | 12 % |

### Termination rules

A track stops when any of these holds:

- \(v_{\max} < 15\) kt (`min_wind_kt`);
- the current cell has no historical transitions;
- elapsed time exceeds `max_hours` (default 720 h);
- the storm has spent `land_remnant_hours` (default 24 h) over land below `remnant_wind_kt`
  (default 34 kt). Such a remnant causes no modelled damage.

## Genesis model

`GenesisModel` fits a Gaussian KDE to the first fix of every historical storm. Genesis points are
drawn by:

1. Resampling candidates from the KDE.
2. Rejecting candidates over land (`global_land_mask`).
3. Taking initial intensity and RMW from one of the 5 nearest historical genesis points
   (`n_neighbors`, standardised lat/lon), chosen uniformly at random. Copying rather than
   averaging preserves the discrete historical values.

![Historical genesis points and fitted KDE density](../assets/figures/genesis_points.png#only-light){ width="100%" }
![Historical genesis points and fitted KDE density](../assets/figures/genesis_points_dark.png#only-dark){ width="100%" }
*Figure: first best-track fix of each historical Atlantic storm (1,495), 300 points sampled from
the fitted KDE, and the KDE density, on a latitude/longitude map (scale bar in km).*

## Annual frequency

`PoissonFrequency` sets \(\lambda\) to the mean number of storms per season in the fitted
record (seasons with at least one storm). On the 1,495 Atlantic storms of 1900–2020,
\(\lambda\) = 12.36 storms/yr; the shipped 1,000-year event set holds 12,318 storms. Each
synthetic year draws its storm count from \(\text{Poisson}(\lambda)\). A partial season in
`data_dir` counts as a full one: a single extra file for each of 2021 and 2022 lowers
\(\lambda\) to 12.17.

![Sample of generated synthetic tracks over the Atlantic basin](../assets/figures/synthetic_tracks.png#only-light){ width="100%" }
![Sample of generated synthetic tracks over the Atlantic basin](../assets/figures/synthetic_tracks_dark.png#only-dark){ width="100%" }
*Figure: 150 random historical best tracks (a) and 150 of the 12,318 synthetic storms of the
1,000-year event set (b), coloured by Saffir–Simpson category along the track; scale bar in km.*

## Validation and known biases

Validated: the inland decay ([above](#inland-decay)) and the hours over land at tropical-storm and
hurricane force. Not validated: landfall rates by coast segment, landfall intensity, or losses at
return periods against any external reference.

A cheap comparison of the fitted catalog (seed 42, 200 synthetic years) with the historical tracks
it was fitted on, both at 3-hourly fixes. Historical RMW before 2004 is mostly filled with the
Willoughby relation, not observed.

*Table: synthetic against historical storm statistics; shares in %, RMW in nm, wind in kt (1-min sustained, 10 m).*

| Quantity | Historical | Synthetic |
|---|---|---|
| Storms reaching 64 kt | 47 % | 36 % |
| Storms reaching 96 kt | 18 % | 12 % |
| Median RMW of hurricane fixes | 20 nm | 25 nm |
| RMW at ≥ 96 kt, median / 90th percentile | 16 / 20 nm | 23 / 75 nm |
| Fixes with RMW ≥ 100 nm | 1.7 % | 8.5 % |
| ≥ 96 kt fixes at or north of 40°N | 0.6 % | 15 % |
| Highest peak wind | 165 kt | 185 kt (the cap) |

- **Too few hurricanes.** About a quarter fewer storms reach hurricane strength and a third fewer
  major-hurricane strength.
- **Major hurricanes survive too far north.** The Markov walk resamples transitions by grid cell,
  with no dependence on ocean temperature, so Category 3–4 storms persist at 40–45°N (panel b
  above).
- **RMW drifts wide.** At major-hurricane intensity the 90th-percentile RMW is almost four times
  the historical one; the 150 nm cap limits the worst cases. Wide intense storms spread damage,
  so the loss tail is likely too heavy.
- **The wind cap binds.** Some synthetic storms reach the 185 kt `max_wind_kt` cap, 20 kt above the
  strongest storm in the record.

## Determinism

One `numpy.random.Generator` (`np.random.default_rng(seed)`) drives every draw: KDE resampling,
land rejection, neighbour choice, transitions and Poisson counts. A catalog with a fixed `seed` is
reproducible and does not touch global `numpy.random` state.

## References

- Vickery, P. J., Skerlj, P. F., & Twisdale, L. A. (2000). Simulation of Hurricane Risk in the
  U.S. Using Empirical Track Model. *Journal of Structural Engineering*, 126(10), 1222–1237.
- Emanuel, K., Ravela, S., Vivant, E., & Risi, C. (2006). A Statistical Deterministic Approach to
  Hurricane Risk Assessment. *Bulletin of the American Meteorological Society*, 87(3), 299–314.
- Kaplan, J., & DeMaria, M. (1995). A Simple Empirical Model for Predicting the Decay of Tropical
  Cyclone Winds after Landfall. *Journal of Applied Meteorology*, 34(11), 2499–2512.
