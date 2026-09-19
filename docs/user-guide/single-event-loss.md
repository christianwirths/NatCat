# Single-event loss

Compute the ground-up loss a single historical or forecast track causes on a portfolio, including
its full spatial and temporal evolution.

## Load and prepare a track

```python
from natcat.tracks import load_best_track

track = load_best_track(2018, "al", "14")
```

`load_best_track` downloads (if needed), reads, and runs the full `prepare_track` pipeline:
de-duplicate &rarr; (optional `truncate_after_hurricane`) &rarr; `fill_missing_rmw` &rarr;
`interpolate_track` &rarr; `add_translation_velocity`
&rarr; `add_heading`. The result matches the [processed track](data-model.md#processed-track)
schema. `freq` controls the interpolation step (default `"5min"`). Keep it fine: the footprint is
a maximum over the *discrete* track positions, so a step coarser than the time the storm needs to
travel one radius of maximum wind leaves gaps between successive centres, produces a
"string of pearls" footprint and under-estimates loss. For Hurricane Michael (RMW about 10 nm at
landfall, 13 kt translation) a 1-hour step halves the modelled portfolio loss; see
[Wind field: temporal sampling](../methodology/wind-field.md#temporal-sampling).

`method` chooses how the track is interpolated between its six-hourly fixes. The default
`"linear"` joins the fixes with straight segments, so the path has a kink, and the heading and
translation speed a jump, at every fix. `method="spline"` draws a smooth curve instead: the position
follows a natural cubic spline, so the heading turns continuously, while the maximum wind, the
radius of maximum wind and the pressure follow a shape-preserving (PCHIP) interpolant that never
overshoots the observed values. For Hurricane Michael the largest heading change per 5-minute step
falls from 61&deg; to 1.4&deg;, the path moves by at most 10 nm (4 nm around landfall) and the modelled
loss changes by less than half a percent. Everything calibrated in this package uses the linear
default; the Michael figures and animations on these pages use the spline, because it looks like
a storm track. The older `method="cubic"` splines every column, intensity included, and overshoots
it (Michael's peak comes out at 141 kt against a best-track 140 kt, and its smallest radius at 6 nm
against 10 nm), so prefer `"spline"`.

```python
track = load_best_track(2018, "al", "14", method="spline")
```

`truncate_after_hurricane` (**default `False` since 0.2**) cuts the track after its last fix
classified as a hurricane (ATCF `storm_type == "HU"`, or `max_wind_speed_kt >= 64` when no type is
available). It was on by default in 0.1, because the low-threshold damage curve of the time turned
the broad, weak wind field of a decaying storm into trace damage far from the track. With a damage
function that is exactly zero below 50 kt that no longer happens, and truncation was discarding real
wind loss: Isaias (2020) did most of its damage as a tropical storm in the Northeast, and its
modelled/observed ratio rises from 0.14 to 0.50 on the full track. Pass
`truncate_after_hurricane=True` to restore the old behaviour.

`rmw_method` (default `"willoughby"`) controls how `prepare_track` fills fixes with a missing or
non-positive radius of maximum wind &#8212; the norm for pre-2005 best tracks. The default uses the
Willoughby, Darling & Rahn (2006) intensity/latitude relation; `rmw_method="step"` falls back to the
package's earlier, coarser intensity-class table. See
[Wind field: radius of maximum wind](../methodology/wind-field.md#radius-of-maximum-wind-rmw).

![Hurricane Michael (2018) best track approaching the Florida Panhandle](../assets/figures/michael_track.png){ width="100%" }
*Figure: OFCL best track for Hurricane Michael (2018), colored by Saffir&#8211;Simpson category.*

## Build the hazard

```python
from natcat.hazards import TropicalCycloneHazard

hazard = TropicalCycloneHazard(track)   # intensity-dependent exponent, asymmetry_factor=0.35
```

`compute_intensity(coords)` returns the maximum wind speed (kt) experienced at each coordinate
over the entire track &#8212; the standard footprint used for a single ground-up loss estimate.

```python
import numpy as np

coords = np.column_stack([portfolio["latitude"], portfolio["longitude"]])
footprint = hazard.compute_intensity(coords)   # shape (N,)
```

![Maximum sustained wind footprint over the exposed area](../assets/figures/michael_footprint.png){ width="100%" }
*Figure: gridded maximum wind footprint (kt) from the Rankine vortex wind field.*

!!! tip "The wind-field defaults are fitted to observed wind radii"
    `TropicalCycloneHazard(..., decay_exponent=..., asymmetry_factor=...)` controls how fast wind
    speed decays outside the radius of maximum wind (RMW) and how much of the storm's own motion
    projects onto the wind field. `decay_exponent=None` (the default) uses an intensity-dependent
    relation, \(n = 0.55 + 0.27 (v - 100)/100\), rather than one exponent for every storm; a float
    forces a single value. Both it and `asymmetry_factor=0.35` were fitted to 5,254 observed NHC
    34/50/64 kt wind radii from 131 Atlantic hurricanes, never to losses (see
    [Wind field](../methodology/wind-field.md#fitting-the-wind-field-to-observed-wind-radii)).

    `vmax_includes_motion=True`, also the default, builds the symmetric vortex on
    `vmax - factor * translation_speed`, so the peak of the total field equals the best-track
    maximum wind instead of exceeding it. `False` restores the natcat 0.1 behaviour.

## Apply vulnerability and compute loss

```python
from natcat.vulnerability import EmanuelVulnerability
from natcat.loss import LossCalculator

vulnerability = EmanuelVulnerability.calibrated()   # the calibrated aggregate curve
calculator = LossCalculator(hazard, vulnerability)

result = calculator.compute(portfolio)
print(calculator.total_loss)
```

`result` adds `intensity`, `damage_ratio` and `loss` to the portfolio columns (see
[Data model](data-model.md#loss-result)). `calculator.total_loss` sums `loss` across the
portfolio; it raises `RuntimeError` if `compute` has not been called yet.

## Opt in: the land surface

By default the hazard applies the over-water wind to land tiles unchanged. The optional
[land surface](../methodology/land-surface.md) converts it to an over-land 1-minute sustained wind
(or a 3-second gust) using the land cover of the few kilometres upwind of each site, per
wind-direction sector. It is **off by default** and changes no existing result.

Three steps, and the first one is done once.

**1. Build a coefficient grid for your region.** This reads ESA WorldCover 10 m over HTTPS, so it
needs the `land` extra (`pip install -e ".[land]"`, which brings in `rasterio`) and a few hundred
megabytes of downloads the first time. Everything is cached on disk; a repeat run touches no
network.

```bash
python scripts/build_site_coefficients.py --storms all      # the calibration region, ~8 minutes
python scripts/build_site_coefficients.py --bounds 28.0 33.5 -88.0 -82.0   # or your own box
```

```python
from natcat.config import get_data_dir
from natcat.hazards import SiteCoefficients

land = SiteCoefficients.load(
    get_data_dir() / "processed" / "site_coefficients"
    / "all_esa_worldcover_s8_f3_built_up_r0.002_t150.npz"
)
```

**2. Pass it to the hazard.** Locations outside the grid, and open-water cells, fall back to marine
exposure, so a grid that does not cover the whole portfolio degrades gracefully rather than failing.

```python
hazard = TropicalCycloneHazard(track, land_surface=land)                     # over-land sustained
gust_hazard = TropicalCycloneHazard(track, land_surface=land, intensity_measure="gust_3s")
```

**3. Take the damage curve that matches the wind.** A curve fitted on over-water wind, fed an
over-land wind, under-states the loss by a large factor and raises nothing on its own.
`for_hazard` reads the basis off the hazard and returns the parameter set calibrated on it
(`marine_1min` 50/163 kt, `land_sustained_1min` 34/118 kt, `land_gust_3s` 43.5/168 kt).

```python
vulnerability = EmanuelVulnerability.for_hazard(hazard)     # land_sustained_1min: 34 / 118 kt
result = LossCalculator(hazard, vulnerability).compute(portfolio)
```

`EmanuelVulnerability.calibrated()` still returns the marine set unchanged, and
`vulnerability.check_intensity_basis(hazard)` warns (or, with `strict=True`, raises) when a curve
and a hazard disagree. Since 0.2 you do not have to remember to call it: `LossCalculator` and
`LossEngine` run the same check on every computation and warn once if the bases disagree, so the
mistake that turns Michael into $0.90 B is no longer silent. `LossSimulator(...,
hazard_params={"land_surface": land})` reaches the same arguments for a stochastic run.

`SiteCoefficients.at` also warns if more than 5 % of the portfolio falls outside the grid: off-grid
locations get marine exposure by design, which is right for a few offshore points and wrong for a
portfolio the grid does not cover (the usual cause is longitudes on the 0&#8211;360 convention).

!!! warning "The land-basis numbers are not comparable with the marine ones"
    Every calibration figure changes with the wind basis. \(v_{\text{half}} = 118\) kt on the
    over-land sustained basis is *not* "below the published 145&#8211;173 kt"; those published
    values are on the over-water basis. Modelled losses change too: Michael comes out at $5.3 B on
    the land sustained basis against $6.5 B on the marine basis, and the loss moves towards the
    coast. The land surface costs about 1.17x on a footprint and 1.9x on a history. And note what
    the land basis is *not*: at seven calibration storms its damage curve does not fit measurably
    better than the marine one (sign test p = 0.23, one storm carries the gain). The case for it is
    that its wind is the better validated one.

![Damage evolution of Hurricane Michael on the over-land wind](../assets/animations/michael_damage_evolution_land.gif){ width="100%" }
*Figure: the same animation as below, on the opt-in over-land sustained wind with the curve
calibrated for it. The instantaneous wind overlay now stops at the coastline and thins inland,
which is the land surface at work. Land cover: ESA WorldCover 2021, CC-BY 4.0.*

## Time-evolving loss

To animate or inspect how damage accumulates as the storm passes &#8212; e.g. the Hurricane Michael
example on the [project README](https://github.com/christianwirths/NatCat) &#8212; use
`compute_history` with a series of timestamps:

```python
import pandas as pd

times = pd.date_range(track["time"].min(), track["time"].max(), freq="30min")
history = calculator.compute_history(portfolio, times)
```

`history` is long-format: portfolio columns + `intensity`, `damage_ratio`, `loss`, `time`, with one
block of rows per timestamp. Internally this uses
`TropicalCycloneHazard.compute_intensity_history`, which computes the wind field **once** as a
cumulative running maximum over time (`numpy.maximum.accumulate`) rather than recomputing the
whole footprint at every timestamp &#8212; an important performance fix over the original
implementation, which was quadratic in the number of track points.

```python
from natcat import plotting

extent = (-87.5, -83.5, 28.0, 31.5)  # (lon_min, lon_max, lat_min, lat_max)
plotting.animate_footprint(history, track=track, portfolio=portfolio, hazard=hazard, extent=extent)
```

Passing `hazard=` adds the storm's **instantaneous** wind field
(`TropicalCycloneHazard.compute_intensity_snapshots`) as a see-through overlay that moves with the
storm. The damage layer underneath only ever grows, because it follows the running-maximum wind;
the overlay shows the wind that is blowing at that moment, so the two together show which part of
the field did the damage.

![Damage evolution during Hurricane Michael's landfall](../assets/animations/michael_damage_evolution.gif){ width="100%" }
*Figure: spatial damage-ratio evolution as the best-track wind field sweeps across the portfolio. The blue-violet bands are the wind speed at the frame time.*

## Reference

| Signature | Returns |
|-----------|---------|
| `TropicalCycloneHazard(track, *, vortex="rankine", asymmetry_factor=0.35, decay_exponent=None, vmax_includes_motion=True, land_surface=None, intensity_measure="sustained_1min")` | hazard instance |
| `SiteCoefficients.load(path)` | land-surface coefficient grid (opt-in) |
| `EmanuelVulnerability.for_hazard(hazard)` | the calibrated curve for that hazard's wind basis |
| `hazard.compute_intensity(coords)` | `(N,)` max wind speed (kt) |
| `hazard.compute_intensity_history(coords, times)` | `(T, N)` cumulative running max at each time |
| `LossCalculator(hazard, vulnerability)` | calculator instance |
| `calculator.compute(portfolio)` | loss DataFrame; sets `.results` |
| `calculator.compute_history(portfolio, times)` | long-format loss DataFrame with `time` |
| `calculator.total_loss` | `float`; raises `RuntimeError` before `compute()` |

See the full [API reference](../api/hazards.md) for parameter and type details.
