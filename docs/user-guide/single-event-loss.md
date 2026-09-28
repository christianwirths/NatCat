# Single-event loss

Compute the ground-up loss one historical or forecast track causes on a portfolio, as a final
footprint or as a time series.

## Load a track

```python
from natcat.tracks import load_best_track

track = load_best_track(2018, "al", "14")
```

`load_best_track` downloads the file if needed, reads it and runs `prepare_track`: de-duplicate →
optional `truncate_after_hurricane` → `fill_missing_rmw` → `interpolate_track` →
`add_translation_velocity` → `add_heading`. The result follows the
[processed track](data-model.md#processed-track) schema.

*Table: Track-preparation options of `load_best_track`; `freq` is a pandas time step, winds in kt.*

| Option | Default | Effect |
|---|---|---|
| `freq` | `"5min"` | Interpolation step. The footprint is a maximum over discrete positions, so a coarse step leaves gaps and under-estimates loss: a 1-hour step halves Michael's portfolio loss. See [temporal sampling](../methodology/wind-field.md#temporal-sampling). |
| `method` | `"linear"` | Interpolation between six-hourly fixes. `"spline"` gives a smooth path (natural cubic spline on position, shape-preserving PCHIP on wind, RMW and pressure, so no overshoot). For Michael it cuts the largest heading change per step from 61° to 1.4° and changes the loss by under 0.5 %. All calibration uses `"linear"`; the Michael figures use `"spline"`. Avoid `"cubic"`, which overshoots intensity. |
| `truncate_after_hurricane` | `False` | Cuts the track after its last hurricane fix (`storm_type == "HU"`, or `max_wind_speed_kt >= 64` without a type). Off by default because tropical-storm winds cause real loss: on the shipped marine curve, Isaias (2020) goes from a modelled/observed loss ratio of 0.18 truncated to 0.24 on the full track. |
| `rmw_method` (on `prepare_track`) | `"willoughby"` | Fills missing or non-positive RMW, the norm before 2005, with the Willoughby, Darling & Rahn (2006) relation; `"step"` uses the older intensity-class table. See [radius of maximum wind](../methodology/wind-field.md#radius-of-maximum-wind-rmw). |

```python
track = load_best_track(2018, "al", "14", method="spline")
```

![Hurricane Michael (2018) best track approaching the Florida Panhandle](../assets/figures/michael_track.png#only-light){ width="100%" }
![Hurricane Michael (2018) best track approaching the Florida Panhandle](../assets/figures/michael_track_dark.png#only-dark){ width="100%" }
*Figure: best track of Hurricane Michael (2018), coloured by Saffir–Simpson category.*

## Build the hazard

```python
import numpy as np
from natcat.hazards import TropicalCycloneHazard

hazard = TropicalCycloneHazard(track)          # intensity-dependent decay, asymmetry_factor=0.35
coords = np.column_stack([portfolio["latitude"], portfolio["longitude"]])
footprint = hazard.compute_intensity(coords)   # (N,) max wind over the track, kt
```

*Table: Wind-field options of `TropicalCycloneHazard`; winds and translation speed in kt, the
decay exponent and asymmetry factor dimensionless.*

| Option | Default | Effect |
|---|---|---|
| `decay_exponent` | `None` | How fast wind decays outside the RMW. `None` uses \(n = 0.55 + 0.27 (v - 100)/100\), with \(v\) the symmetric maximum wind in kt, clipped to 0.3–1.0; a float forces one exponent for every storm. |
| `asymmetry_factor` | `0.35` | Share of the translation speed added on the right of the track and removed on the left. |
| `vmax_includes_motion` | `True` | Builds the symmetric vortex on `vmax - asymmetry_factor * translation_speed`, so the peak of the total field equals the best-track maximum wind. |

The decay relation and asymmetry factor are fitted to 5,254 observed NHC 34/50/64 kt wind radii
from 131 Atlantic hurricanes, not to losses. See
[Wind field](../methodology/wind-field.md#fitting-the-wind-field-to-observed-wind-radii).

![Modelled damage ratio of Hurricane Michael on LitPop tiles](../assets/figures/michael_footprint.png#only-light){ width="100%" }
![Modelled damage ratio of Hurricane Michael on LitPop tiles](../assets/figures/michael_footprint_dark.png#only-dark){ width="100%" }
*Figure: modelled damage ratio (loss / TIV) of Hurricane Michael on LitPop tiles, calibrated marine
curve. The map uses the spline track, which gives $6.39 B; the loss figures in the text use the
linear track of the calibration, $6.46 B. Gaps at the St Andrew Bay shore are grid cells without a
LitPop tile (open water the 50 m coastline does not resolve).*

## Compute loss

```python
from natcat.loss import LossCalculator
from natcat.vulnerability import EmanuelVulnerability

calculator = LossCalculator(hazard, EmanuelVulnerability.calibrated())
result = calculator.compute(portfolio)
print(calculator.total_loss)
```

`EmanuelVulnerability.calibrated()` is the calibrated aggregate damage curve on the over-water
wind. `result` adds `intensity`, `damage_ratio` and `loss` to the portfolio columns
([loss result](data-model.md#loss-result)). `total_loss` raises `RuntimeError` before `compute`
is called.

## Opt in: the land surface

By default the hazard applies the over-water wind to land unchanged. The optional
[land surface](../methodology/land-surface.md) converts it to an over-land 1-minute sustained wind
or 3-second gust, from the land cover upwind of each site, per wind-direction sector. It is off by
default and changes no existing result.

**1. Build a coefficient grid once.** This reads ESA WorldCover 10 m over HTTPS and needs the
`land` extra (`pip install -e ".[land]"`, which adds `rasterio`). The first run downloads a few
hundred megabytes; everything is cached.

```bash
python scripts/build_site_coefficients.py --storms all                    # the calibration region
python scripts/build_site_coefficients.py --bounds 28.0 33.5 -88.0 -82.0  # or your own box (lat, lat, lon, lon)
```

```python
from natcat.config import get_data_dir
from natcat.hazards import SiteCoefficients

land = SiteCoefficients.load(
    get_data_dir() / "processed" / "site_coefficients"
    / "all_esa_worldcover_s8_f3_built_up_r0.002_t150.npz"
)
```

**2. Pass it to the hazard.** Open-water cells and locations outside the grid keep the marine wind.

```python
hazard = TropicalCycloneHazard(track, land_surface=land)                      # over-land sustained
gust_hazard = TropicalCycloneHazard(track, land_surface=land, intensity_measure="gust_3s")
```

**3. Use the damage curve for that wind.** `for_hazard` reads the wind basis off the hazard and
returns the curve calibrated on it.

```python
vulnerability = EmanuelVulnerability.for_hazard(hazard)
result = LossCalculator(hazard, vulnerability).compute(portfolio)
```

*Table: Calibrated damage curve per wind basis; \(v_{\text{thresh}}\) and \(v_{\text{half}}\) in
kt on that basis's own wind.*

| Basis | Hazard | \(v_{\text{thresh}}\) / \(v_{\text{half}}\) (kt) |
|---|---|---|
| `marine_1min` | `TropicalCycloneHazard(track)` | 50 / 163 |
| `land_sustained_1min` | `land_surface=land` | 34 / 118 |
| `land_gust_3s` | `land_surface=land, intensity_measure="gust_3s"` | 43.5 / 168 |

`LossCalculator` and `LossEngine` warn once when the curve and the hazard are on different bases
(`vulnerability.check_intensity_basis(hazard, strict=True)` raises instead). An over-water curve
fed an over-land wind under-states Michael's loss to $0.90 B. `SiteCoefficients.at` warns when more
than 5 % of locations fall outside the grid; the usual cause is longitudes on the 0–360 convention.
For a stochastic run, pass `hazard_params={"land_surface": land}` to `LossSimulator`.

!!! warning "Land-basis numbers are not comparable with marine ones"
    \(v_{\text{half}} = 118\) kt on the land sustained basis is not "below the published
    145–173 kt": those values are on the over-water basis. Michael comes out at $5.3 B on the land
    sustained basis against $6.5 B on the marine basis, with the loss shifted towards the coast. At
    seven calibration storms the land curve does not fit measurably better than the marine one; the
    case for it is the station-wind validation. The land surface multiplies run time by about 1.17
    on a footprint and 1.9 on a history.

![Damage evolution of Hurricane Michael on the over-land wind](../assets/animations/michael_damage_evolution_land.gif#only-light){ width="100%" }
![Damage evolution of Hurricane Michael on the over-land wind](../assets/animations/michael_damage_evolution_land_dark.gif#only-dark){ width="100%" }
*Figure: damage ratio of Hurricane Michael as it builds up on the over-land 1-min sustained wind,
with the curve calibrated on that wind; the marine-wind version is under
[Time-evolving loss](#time-evolving-loss). The wind overlay stops at the coastline and thins
inland. Land cover: ESA WorldCover 2021, CC-BY 4.0.*

## Time-evolving loss

`compute_history` returns the loss at each requested timestamp:

```python
import pandas as pd
from natcat import plotting

times = pd.date_range(track["time"].min(), track["time"].max(), freq="30min")
history = calculator.compute_history(portfolio, times)

extent = (-87.5, -83.5, 28.0, 31.5)  # (lon_min, lon_max, lat_min, lat_max)
plotting.animate_footprint(history, track=track, portfolio=portfolio, hazard=hazard, extent=extent)
```

`history` is long format: portfolio columns plus `intensity`, `damage_ratio`, `loss` and `time`,
one block per timestamp. It uses `TropicalCycloneHazard.compute_intensity_history`, which
computes the wind field once and takes a running maximum over time.

Passing `hazard=` overlays the instantaneous wind field (`compute_intensity_snapshots`). The damage
layer only grows, following the running maximum; the overlay shows the wind blowing at that moment.

![Damage evolution during Hurricane Michael's landfall](../assets/animations/michael_damage_evolution.gif#only-light){ width="100%" }
![Damage evolution during Hurricane Michael's landfall](../assets/animations/michael_damage_evolution_dark.gif#only-dark){ width="100%" }
*Figure: damage ratio (loss / TIV) of Hurricane Michael on the over-water wind as the wind field
sweeps across the portfolio. The teal bands are the 1-min sustained wind (kt) at the frame time;
the strip under the map is the time line (UTC) with landfall marked.*

## Reference

*Table: Single-event signatures and what they return; winds in kt, losses in the portfolio
currency (USD for the legacy frame).*

| Signature | Returns |
|---|---|
| `TropicalCycloneHazard(track, *, vortex="rankine", asymmetry_factor=0.35, decay_exponent=None, vmax_includes_motion=True, land_surface=None, intensity_measure="sustained_1min", inflow_angle_deg=22.6, chunk_size=200_000)` | hazard; `chunk_size` caps the (track point × location) elements evaluated per chunk, to bound memory |
| `hazard.compute_intensity(coords)` | `(N,)` max wind speed (kt) |
| `hazard.compute_intensity_history(coords, times)` | `(T, N)` running maximum at each time |
| `hazard.compute_intensity_snapshots(coords, times)` | `(T, N)` instantaneous wind at each time |
| `SiteCoefficients.load(path)` | land-surface coefficient grid (opt-in) |
| `EmanuelVulnerability.calibrated(basis="marine_1min")` | calibrated curve for a basis |
| `EmanuelVulnerability.for_hazard(hazard)` | calibrated curve for the hazard's wind basis |
| `LossCalculator(hazard, vulnerability)` | calculator |
| `calculator.compute(portfolio)` | loss DataFrame (legacy frame) or `LossResult` (`Portfolio`); sets `.results` |
| `calculator.compute_history(portfolio, times)` | long-format loss DataFrame with `time` |
| `calculator.total_loss` | `float`; `RuntimeError` before `compute()` |

Full signatures: [API reference](../api/hazards.md).
