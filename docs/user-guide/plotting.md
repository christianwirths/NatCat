# Plotting

`natcat.plotting` draws tracks, footprints, curves and animations in one house style.

## House style

Every `natcat.plotting` function, and `save()`, applies the style inside its own call through
`style_context()`, so saved figures are styled without any setup. For inline notebook figures,
call `apply_style()` once; it sets the global `matplotlib.rcParams`.

```python
from natcat.plotting import apply_style, style_context

apply_style()          # global, for the rest of the process

with style_context():  # scoped, for your own matplotlib code
    ...
```

The style: white background, no top/right spines, grid alpha 0.25, fonts Helvetica Neue → Arial →
DejaVu Sans, base size 10, left-aligned bold 12 pt titles, 200 dpi PNGs with tight bounding
boxes, and a default `(7.5, 4.5)` figure size for single-axes plots.

## Maps

```python
from natcat import plotting

extent = (-87.5, -83.5, 28.0, 31.5)  # (lon_min, lon_max, lat_min, lat_max)

plotting.base_map(extent)
plotting.plot_track(track)                                                        # by Saffir–Simpson category
plotting.plot_footprint(result, extent=extent, portfolio=portfolio, track=track)  # min_value hides trace damage
plotting.plot_genesis(historical_genesis, synthetic_genesis)                      # historical vs synthetic genesis
plotting.plot_catalog(events, extent=(-100, -10, 0, 50), max_storms=200)          # events from catalog.generate()
```

!!! warning "Two coordinate orders"
    Map functions take `extent = (lon_min, lon_max, lat_min, lat_max)`, the cartopy order.
    `synthetic_portfolio` and `load_litpop_exposure` take `bounds = (lat_min, lat_max, lon_min, lon_max)`.

Without `figsize`, maps size themselves from the extent's aspect ratio (`map_figsize`). Map
functions import `cartopy` when called, so only calling one needs the `geo` extra.

## Curves

```python
plotting.plot_vulnerability(vulnerability)                     # damage ratio vs wind speed
plotting.plot_wind_profile(vmax=120.0, rmw=25.0)               # radial profile for several decay exponents
plotting.plot_ep_curve(ep, kinds=("aep",))                     # AEP and/or OEP, log-log
plotting.plot_annual_loss_distribution(results.annual_losses)
plotting.plot_land_decay(catalog.land_decay, segments)         # observed vs fitted inland decay
```

`segments` comes from `natcat.stochastic.extract_landfall_segments(tracks)`.

## Animation

```python
plotting.animate_footprint(history, track=track, portfolio=portfolio, extent=extent, path="damage_evolution.gif")
```

Writes one GIF frame per timestamp of a `compute_history` result. See
[Single-event loss](single-event-loss.md#time-evolving-loss).

## Colour conventions

| Use | Palette |
|---|---|
| Saffir–Simpson category (TD, TS, C1–C5) | `#5EBAFF`, `#00FAF4`, `#FFF3A0`, `#FFE775`, `#FFC140`, `#FF8F20`, `#FF6060` (NHC style) |
| Damage ratio | `Reds`, near-white start trimmed (`damage_colormap()`) |
| Loss | `magma_r`, log-normalised |
| Wind intensity | Saffir–Simpson categories on `plot_footprint`, `YlOrRd` in `animate_footprint` |
| TIV (exposure markers) | grey `#B9C0CA`, size log-scaled by TIV |
| Structure | ink `#1F2933`, muted `#6B7280`, land `#F3F4F6`, ocean `#E8F1F8`, coastline `#9CA3AF` |
| Accents | blue `#2563EB`, orange `#F59E0B`, red `#DC2626`, green `#059669`, purple `#7C3AED` |

Figures label axes with units, keep legends outside the data area, and add a small grey source
note where applicable.
