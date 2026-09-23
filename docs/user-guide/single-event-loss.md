# Single-event loss

Compute the ground-up loss one historical or forecast track causes on a portfolio, as a final
footprint or as a time series.

## Load a track

```python
from natcat.tracks import load_best_track

track = load_best_track(2018, "al", "14")
```

`load_best_track` downloads the file if needed, reads it and runs `prepare_track`: de-duplicate →
`truncate_after_hurricane` → `fill_missing_rmw` → `interpolate_track` →
`add_translation_velocity` → `add_heading`. The result follows the
[processed track](data-model.md#processed-track) schema.

| Option | Default | Effect |
|---|---|---|
| `freq` | `"5min"` | Interpolation step. The footprint is a maximum over discrete positions, so a coarse step leaves gaps and under-estimates loss: a 1-hour step halves Michael's portfolio loss. See [temporal sampling](../methodology/wind-field.md#temporal-sampling). |
| `truncate_after_hurricane` | `True` | Cuts the track after its last hurricane fix (`storm_type == "HU"`, or `max_wind_speed_kt >= 64` without a type). Decaying storms carry very large RMW (Michael: 120–180 nm over the Carolinas), which the Rankine vortex turns into trace damage far from the track. Set `False` for tropical-storm-only events. |
| `rmw_method` (on `prepare_track`) | `"willoughby"` | Fills missing or non-positive RMW, the norm before 2005, with the Willoughby, Darling & Rahn (2006) relation; `"step"` uses the older intensity-class table. See [radius of maximum wind](../methodology/wind-field.md#radius-of-maximum-wind-rmw). |

![Hurricane Michael (2018) best track approaching the Florida Panhandle](../assets/figures/michael_track.png){ width="100%" }
*Figure: best track of Hurricane Michael (2018), coloured by Saffir–Simpson category.*

## Build the hazard

```python
import numpy as np
from natcat.hazards import TropicalCycloneHazard

hazard = TropicalCycloneHazard(track)          # decay_exponent=0.5, asymmetry_factor=0.3
coords = np.column_stack([portfolio["latitude"], portfolio["longitude"]])
footprint = hazard.compute_intensity(coords)   # (N,) max wind over the track, kt
```

`decay_exponent` sets how fast wind decays outside the RMW; `asymmetry_factor` sets how much of
the storm's motion adds to the wind field. The defaults are the best point of the
[calibration hazard grid](../methodology/calibration.md#hazard-parameter-grid). See
[Wind field](../methodology/wind-field.md) for the physics.

![Maximum sustained wind footprint over the exposed area](../assets/figures/michael_footprint.png){ width="100%" }
*Figure: maximum wind footprint (kt) from the Rankine wind field.*

## Compute loss

```python
from natcat.loss import LossCalculator
from natcat.vulnerability import WindVulnerability

calculator = LossCalculator(hazard, WindVulnerability("Frame"))
result = calculator.compute(portfolio)
print(calculator.total_loss)
```

`result` adds `intensity`, `damage_ratio` and `loss` to the portfolio columns
([loss result](data-model.md#loss-result)). `total_loss` raises `RuntimeError` before `compute`
is called.

## Time-evolving loss

`compute_history` returns the loss at each requested timestamp:

```python
import pandas as pd
from natcat import plotting

times = pd.date_range(track["time"].min(), track["time"].max(), freq="30min")
history = calculator.compute_history(portfolio, times)

extent = (-87.5, -83.5, 28.0, 31.5)  # (lon_min, lon_max, lat_min, lat_max)
plotting.animate_footprint(history, track=track, portfolio=portfolio, extent=extent)
```

`history` is long format: portfolio columns plus `intensity`, `damage_ratio`, `loss` and `time`,
one block per timestamp. It uses `TropicalCycloneHazard.compute_intensity_history`, which
computes the wind field once and takes a running maximum over time.

![Damage evolution during Hurricane Michael's landfall](../assets/animations/michael_damage_evolution.gif){ width="100%" }
*Figure: damage ratio as the wind field sweeps across the portfolio.*

## Reference

| Signature | Returns |
|---|---|
| `TropicalCycloneHazard(track, *, vortex="rankine", asymmetry_factor=0.3, decay_exponent=0.5)` | hazard |
| `hazard.compute_intensity(coords)` | `(N,)` max wind speed (kt) |
| `hazard.compute_intensity_history(coords, times)` | `(T, N)` running maximum at each time |
| `LossCalculator(hazard, vulnerability)` | calculator |
| `calculator.compute(portfolio)` | loss DataFrame (legacy frame) or `LossResult` (`Portfolio`); sets `.results` |
| `calculator.compute_history(portfolio, times)` | long-format loss DataFrame with `time` |
| `calculator.total_loss` | `float`; `RuntimeError` before `compute()` |

Full signatures: [API reference](../api/hazards.md).
