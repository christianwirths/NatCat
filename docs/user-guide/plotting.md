# Plotting

`natcat.plotting` draws tracks, footprints, curves, calibration and land-surface diagnostics and
animations in one house style, with a light and a dark theme.

## House style

Every figure uses the Inter typeface (bundled under the SIL Open Font License, so figures render
the same everywhere), a two-line header (`add_header`: a semibold title and a muted subtitle with
quantity, unit and data basis), horizontal rules instead of boxes, and a faint source line with
the `natcat` wordmark (`add_source_note`).

### Themes

Charts default to `"light"`. Maps and animations default to `"dark"`: a navy base map where
exposure reads as faint city lights, hazard and damage as light, with the headline numbers in an
inset card and slim legends under the map.

| Call | Effect |
|---|---|
| `set_theme("dark")` | Everything dark; how the figures on this site are made (`scripts/make_figures.py --theme dark`) |
| `set_theme("light")` | Everything light, for print |
| `set_theme(None)` | Restore the defaults (light charts, dark maps) |
| `theme=` on any plotting function | Overrides the active theme for that figure |

`PALETTE` holds the colours of the active theme, so read it at draw time.

```python
from natcat import plotting

plotting.set_theme("dark")
fig, ax = plotting.plot_footprint(result, extent=extent, portfolio=portfolio, track=track,
                                  title="Hurricane Michael, 10 October 2018",
                                  subtitle="Modelled wind damage on LitPop exposure")
```

### Applying the style

Every `natcat.plotting` function, and `save()`, applies the style inside its own call through
`style_context()`, so saved figures are styled without any setup. For inline notebook figures,
call `apply_style()` once; it sets the global `matplotlib.rcParams`.

```python
from natcat.plotting import apply_style, style_context

apply_style()          # global, for the rest of the process

with style_context():  # scoped, for your own matplotlib code
    ...
```

The style also sets: no top/right spines, a hairline grid, 200 dpi PNGs with tight bounding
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

`plot_footprint` and `animate_footprint` end the damage-ratio scale at the 99th percentile of the
damaged locations, rounded up to the next 0.1; higher values saturate and the colour bar shows an
arrow. Pass `max_value=1.0` for a scale comparable across storms. For a smooth storm path, load
the track with `method="spline"`.

## Curves

```python
plotting.plot_vulnerability(vulnerability)                     # damage ratio vs wind speed
plotting.plot_wind_profile(vmax=120.0, rmw=25.0)               # radial profile; None is the intensity-dependent exponent
plotting.plot_ep_curve(ep, kinds=("aep",))                     # AEP and/or OEP, log-log
plotting.plot_annual_loss_distribution(results.annual_losses)
plotting.plot_land_decay(catalog.land_decay, segments)         # observed vs fitted inland decay
```

`segments` comes from `natcat.stochastic.extract_landfall_segments(tracks)`.

## Calibration

```python
plotting.plot_wind_field_fit(radii, fit)                       # implied decay exponent and wind-radius bias
plotting.plot_calibration(result)                              # modelled vs observed storm loss
plotting.plot_damage_functions(result.model, legacy=..., interval=(139.1, 188.4))  # curve vs published range
plotting.plot_value_dependent_curves(model)                    # legacy: damage ratio by tile value
plotting.plot_hazard_grid(grid)                                # diagnostic: error over a hazard grid
```

See [Calibration](calibration.md) for the inputs and what each figure shows.

## Land surface

```python
plotting.plot_wind_field_panels(fields, lat=lat, lon=lon, track=track)   # footprints on one colour scale
plotting.plot_damage_comparison(reference, land, extent=extent)          # damage on two wind bases and their ratio
plotting.plot_site_coefficient_map(coefficients, sector=0)               # one sector of a SiteCoefficients grid
plotting.plot_station_validation(frame)                                  # modelled vs observed station winds
```

| Function | Input |
|---|---|
| `plot_wind_field_panels` | Mapping of panel title to an `(nlat, nlon)` field, e.g. the marine, over-land sustained and over-land gust footprints of one storm |
| `plot_damage_comparison` | Two `LossCalculator.compute` results for the same portfolio; the third panel is their tile ratio on a diverging log scale |
| `plot_site_coefficient_map` | A `SiteCoefficients` grid and a sector index (omitted: mean over sectors); `measure="gust_3s"` maps the gust table |
| `plot_station_validation` | The frame `scripts/validate_land_wind.py` builds |

A figure that shows land cover must carry the ESA WorldCover CC-BY attribution, and one that shows
station winds must name the Iowa Environmental Mesonet ASOS archive; pass both through
`add_source_note`. See [Land surface](../methodology/land-surface.md).

## Animation

```python
plotting.animate_footprint(history, track=track, portfolio=portfolio, extent=extent, path="damage_evolution.gif")
plotting.animate_footprint(history, track=track, portfolio=portfolio, hazard=hazard, extent=extent)  # + wind overlay
```

Writes one GIF frame per timestamp of a `compute_history` result. With `hazard=`, the storm's
instantaneous wind field is drawn on top as see-through bands at `wind_levels` (default 34, 50,
64 kt and the Category 2–5 thresholds). See
[Single-event loss](single-event-loss.md#time-evolving-loss).

## Colour conventions

| Use | Palette |
|---|---|
| Saffir–Simpson category (TD, TS, C1–C5) | `#5EBAFF`, `#00FAF4`, `#FFF3A0`, `#FFE775`, `#FFC140`, `#FF8F20`, `#FF6060` (NHC style), both themes |
| Damage ratio (`damage_colormap()`) | Light: trimmed `Reds`. Dark: ember red through orange to pale yellow, fading into the base map. Monotone lightness in both |
| Loss | `magma_r` on light, `magma` on dark, log-normalised |
| Wind overlay (`wind_colormap()`) | One cool hue per band at 50 % opacity: blue-violet on light, teal to pale cyan on dark |
| TIV (exposure markers) | One muted colour; size and opacity rise with log TIV |
| Structure, light | surface `#FFFFFF`, ink `#0F172A`, muted `#64748B`, rules `#E2E8F0`, land `#F1F4F8`, ocean `#E3ECF5`, coastline `#9AA8BC` |
| Structure, dark | surface `#0A101C`, ink `#E8EEF8`, muted `#93A3BC`, rules `#1D293F`, land `#18233A`, ocean `#0C1424`, coastline `#3C4E6E` |
| Accents, light / dark | blue `#2563EB` / `#38BDF8`, orange `#F59E0B` / `#FBBF24`, red `#DC2626` / `#F87171`, green `#059669` / `#34D399`, purple `#7C3AED` / `#A78BFA` |

Text is set in the ink colours, never a series colour; a colour chip next to the label carries
identity. Figures label axes with units and add a source note where applicable.
