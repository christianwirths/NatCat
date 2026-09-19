# Plotting

`natcat.plotting` provides a consistent house style and a small set of purpose-built figure
functions for tracks, footprints, curves and animations.

## House style

Every figure shares one visual system: the **Inter** typeface (bundled with the package under the
SIL Open Font License, so figures look the same on every machine), a two-level header (a semibold
title that says what the figure shows and a muted subtitle that carries the quantity, unit and data
basis; `add_header`), horizontal rules instead of boxes, thin precise marks, and a faint source line
with the `natcat` wordmark (`add_source_note`).

It comes in two **themes**. Charts default to `"light"`. Maps and animations default to `"dark"`: a
deep navy base map on which exposure reads as faint city lights and hazard and damage as light, with
the headline numbers in an inset card, the storm track coloured by Saffir&#8211;Simpson category and
slim legends under the map. `set_theme("dark")` draws *everything* in one theme, which is how the
figures on these pages are made (`scripts/make_figures.py --theme dark`); `set_theme("light")` suits
print; `set_theme(None)` restores the defaults. Every plotting function also takes `theme=`.

```python
from natcat import plotting

plotting.set_theme("dark")            # charts and maps alike; None restores light charts + dark maps
fig, ax = plotting.plot_footprint(results, extent=extent, portfolio=portfolio, track=track,
                                  title="Hurricane Michael, 10 October 2018",
                                  subtitle="Modelled wind damage on LitPop exposure")
```

`apply_style()` mutates `matplotlib.rcParams` for the remainder of the process (active theme, no
top/right spines, solid hairline grid, 200 dpi for saved PNGs, tight bounding boxes, default figure
size `(7.5, 4.5)` for single-axes plots; maps pass their own). Every `natcat.plotting` function
applies the style internally &#8212; scoped to its own call via `style_context()` &#8212; and so does
`save()`, so you never *need* to call `apply_style()` yourself to get correctly styled output files.
`PALETTE` always holds the colours of the *active* theme, so read it at draw time.

Call it once, though, at the top of a notebook if you want figures that are simply displayed
inline (not saved via `natcat.plotting.save`) to also pick up the house style, since matplotlib's
inline renderer uses the current global `rcParams`:

```python
from natcat.plotting import apply_style

apply_style()
```

For custom, non-`natcat.plotting` figures where you don't want to mutate global state, use the
context-manager form instead:

```python
from natcat.plotting import style_context

with style_context():
    ...  # any matplotlib code
```

## Maps

```python
from natcat import plotting

extent = (-87.5, -83.5, 28.0, 31.5)  # (lon_min, lon_max, lat_min, lat_max)

plotting.base_map(extent)                                          # requires cartopy (geo extra)
plotting.plot_track(track)                                          # colored by Saffir-Simpson category
plotting.plot_footprint(result, extent=extent, portfolio=portfolio, track=track)  # damage on exposure; min_value hides trace damage
plotting.plot_genesis(historical_genesis, synthetic_genesis)        # historical vs. KDE genesis density
plotting.plot_catalog(catalog, extent=(-100, -10, 0, 50), max_storms=200)  # sample of synthetic tracks
```

Map functions take an `extent` in `(lon_min, lon_max, lat_min, lat_max)` order (the cartopy
convention &#8212; note this is *not* the same axis order as the `bounds` used by
`synthetic_portfolio`/`load_litpop_exposure`, which is `(lat_min, lat_max, lon_min, lon_max)`).
When `figsize` is omitted, map functions size the figure automatically from the extent's aspect
ratio (internally via `natcat.plotting.maps.map_figsize`), so you rarely need to pass one
yourself.

!!! note "cartopy is optional"
    Everything in `natcat.plotting.maps` imports `cartopy` lazily inside the function body, so
    `import natcat.plotting` never requires the `geo` extra &#8212; only calling a map function does.

## Curves

```python
plotting.plot_vulnerability(vulnerability)                       # damage ratio vs. wind speed, by construction
plotting.plot_wind_profile(vmax=120.0, rmw=25.0)                  # radial wind profile; `None` is the default intensity-dependent exponent
plotting.plot_ep_curve(ep, kinds=("aep",))                        # AEP and/or OEP, log-log
plotting.plot_annual_loss_distribution(results.annual_losses)     # simulated annual loss distribution
plotting.plot_land_decay(catalog.land_decay, segments)            # observed inland decay vs. the fitted model
```

## Calibration

```python
plotting.plot_wind_field_fit(radii, fit)                          # implied decay exponent and wind-radius bias, 0.1 vs 0.2
plotting.plot_calibration(result)                                 # modelled vs observed storm loss; unfitted storms hollow
plotting.plot_damage_functions(result.model, legacy=..., interval=(139.1, 188.4))   # curve vs the published range
plotting.plot_value_dependent_curves(model)                       # legacy: damage ratio by tile value
plotting.plot_hazard_grid(grid)                                   # diagnostic: calibrated error over a hazard grid
```

See [Calibration](calibration.md#plotting) for what each one draws.

## Land surface

```python
plotting.plot_wind_field_panels(fields, lat=lat, lon=lon, track=track)   # several footprints, shared colour scale
plotting.plot_damage_comparison(reference, land, extent=extent)          # damage ratio on two wind bases, and their ratio
plotting.plot_site_coefficient_map(coefficients, sector=0)               # one sector of a SiteCoefficients grid
plotting.plot_station_validation(frame)                                  # modelled vs observed station winds
```

`plot_wind_field_panels` takes a mapping of panel title to `(nlat, nlon)` field and draws them side
by side on one colour scale &#8212; the marine, over-land sustained and over-land gust footprints of
the same storm, for instance. `plot_damage_comparison` takes two `LossCalculator.compute` results for
the same portfolio and adds a third panel with their tile-by-tile ratio on a diverging logarithmic
scale, which is where a land surface shows once each basis has its own calibrated curve.
`plot_station_validation` expects the frame
`scripts/validate_land_wind.py` builds. Any figure that shows land cover must carry the ESA
WorldCover CC-BY attribution, and any figure that shows station winds must name the Iowa
Environmental Mesonet ASOS archive; pass both through `add_source_note`. See
[Land surface](../methodology/land-surface.md).

## Animation

```python
plotting.animate_footprint(history, track=track, portfolio=portfolio, extent=extent, path="damage_evolution.gif")
plotting.animate_footprint(history, track=track, portfolio=portfolio, hazard=hazard, extent=extent)  # + wind overlay
```

Renders one frame per timestamp in a `compute_history` result and writes an animated GIF of the
damage ratio sweeping across the portfolio as the storm makes landfall. With `hazard=` the storm's
instantaneous wind field is drawn on top as see-through wind-speed bands (edges `wind_levels`,
by default 34/50/64 kt and the category 2&#8211;5 thresholds) &#8212; see
[Single-event loss](single-event-loss.md#time-evolving-loss) for the Hurricane Michael example.

`plot_footprint` and `animate_footprint` end the damage-ratio colour scale at the 99th percentile of
the damaged locations, rounded up to the next 0.1, so the spatial pattern uses the whole palette;
values above it saturate and the colour bar shows an arrow. Pass `max_value=1.0` for a scale that is
comparable across storms. For a smooth storm path in a map or animation, load the track with
`method="spline"` (see [Single-event loss](single-event-loss.md)).

## Color conventions

| Use | Palette |
|-----|---------|
| Saffir&#8211;Simpson category (TD, TS, C1&#8211;C5) | `#5EBAFF`, `#00FAF4`, `#FFF3A0`, `#FFE775`, `#FFC140`, `#FF8F20`, `#FF6060` (NHC-style), both themes |
| Damage ratio (sequential, `damage_colormap`) | light theme: trimmed `Reds`, pale rose to deep red; dark theme: ember red through orange to pale yellow, fading into the base map at the faint fringe. One ramp of monotone lightness in each |
| Loss (sequential, log-normalised) | `magma_r` on light, `magma` on dark |
| Instantaneous wind overlay (`wind_colormap`) | one cool hue per wind band at 50 % opacity, no edge lines: blue-violet on light, teal to pale cyan on dark, always cool against the warm damage ramp |
| TIV (exposure markers) | one muted colour; size and opacity rise with log TIV, so cities read as faint lights |
| Structural elements, light | surface `#FFFFFF`, ink `#0F172A`, muted `#64748B`, rules `#E2E8F0`, land `#F1F4F8`, ocean `#E3ECF5`, coastline `#9AA8BC` |
| Structural elements, dark | surface `#0A101C`, ink `#E8EEF8`, muted `#93A3BC`, rules `#1D293F`, land `#18233A`, ocean `#0C1424`, coastline `#3C4E6E` |
| Accents, light / dark | blue `#2563EB` / `#38BDF8`, orange `#F59E0B` / `#FBBF24`, red `#DC2626` / `#F87171`, green `#059669` / `#34D399`, purple `#7C3AED` / `#A78BFA` |

Text is always set in the ink colours, never in a series colour; a colour chip next to the label
carries identity. Every figure labels its quantities with units and adds a source note (e.g.
"Source: NHC ATCF best track; LitPop exposure") where applicable.
