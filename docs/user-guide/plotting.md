# Plotting

`natcat.plotting` draws tracks, footprints, curves, calibration and land-surface diagnostics and
animations in one house style, with a light and a dark theme.

## House style

Figures follow journal conventions:

- Inter typeface (bundled, SIL Open Font License), so figures render the same everywhere.
- A descriptive two-line header (`add_header`): a title that says what is plotted, and a muted
  subtitle with data basis, n and units. Multi-panel figures use panel letters (`add_panel_label`).
- Journal axes (`style.journal_axes`): thin spines, outward ticks, minor ticks on log axes (`style.log_ticks`),
  labelled units, light horizontal rules only where values are read.
- Uncertainty is shown where the data has it (intervals, interquartile ranges, n per bin); headline
  numbers go in a small inset table.
- A small source line (`add_source_note`) carries the data attribution.

### Themes

Two themes share this system. `"light"` is tuned for white pages, `"dark"` for GitHub dark
(`#0D1117`) and MkDocs slate. Every text colour (ink, muted, faint) reaches at least 4.5:1 contrast
on both grounds. Charts default to light, maps and animations to dark.

*Table: Theme and export calls; no units.*

| Call | Effect |
|---|---|
| `set_theme("light")` / `set_theme("dark")` | Draw every figure in one theme |
| `set_theme(None)` | Restore the defaults (light charts, dark maps) |
| `theme=` on any plotting function | Override the active theme for that figure |
| `save(fig, path)` | Transparent PNG: the figure sits on the host page without a box |
| `save_themes(draw, path)` | Draw once per theme and write `name.png` (light) and `name_dark.png` (dark) |

`PALETTE` holds the colours of the active theme, so read it at draw time.

The published figures are made with `scripts/make_figures.py` (default `--theme both`), and the
diagrams with `scripts/make_diagrams.py`. The README embeds both variants with a `<picture>`
element; the docs use Material's `#only-light` / `#only-dark` image suffixes.

```python
from natcat import plotting

fig, ax = plotting.plot_footprint(result, extent=extent, portfolio=portfolio, track=track,
                                  theme="dark")
plotting.save(fig, "michael_footprint_dark.png")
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

*Table: Land-surface plotting functions and their input; winds in kt unless the input says
otherwise.*

| Function | Input |
|---|---|
| `plot_wind_field_panels` | Mapping of panel title to an `(nlat, nlon)` field, e.g. the marine, over-land sustained and over-land gust footprints of one storm |
| `plot_damage_comparison` | Two `LossCalculator.compute` results for the same portfolio; the third panel is their tile ratio on a diverging log scale |
| `plot_site_coefficient_map` | A `SiteCoefficients` grid and a sector index (omitted: mean over sectors); `measure="gust_3s"` maps the gust table |
| `plot_station_validation` | The frame `scripts/validate_land_wind.py` builds |

A figure that shows land cover must carry the ESA WorldCover CC-BY attribution, and one that shows
station winds must name the Iowa Environmental Mesonet ASOS archive; pass both through
`add_source_note`. See [Land surface](../methodology/land-surface.md).

## Data centres and the curve library

```python
plotting.plot_datacentre_components(model)                     # component damage ratios; IT vs envelope
plotting.plot_datacentre_timeline(model, winds=(100.0, 120.0)) # P, Q_env, Q_it and A(t) after a storm
plotting.plot_datacentre_wind_response(model)                  # durations, BI days, loss by coverage
plotting.plot_datacentre_tiers(model, reference_wind=100.0)    # BI days by tier and power type
plotting.plot_datacentre_event(result, portfolio)              # one LossEngine event: BI days per site, loss by coverage
plotting.plot_site_wind_reduction(marine, over_land, gust)     # over-land vs marine peak wind per site
plotting.plot_curve_library(library)                           # building curves of a CurveLibrary
```

The first four draw the [worked-example site](../methodology/data-centre.md#worked-example) and
default `model` to `DataCentreModel()`. The first three take `site={"NatCatTier": 1}` to override
any of its columns; `plot_datacentre_tiers` takes `variants=`.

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

*Table: Colour conventions of the house style; hex sRGB colours, light / dark theme.*

| Use | Palette |
|---|---|
| Saffir–Simpson category (TD, TS, C1–C5) | `#5EBAFF`, `#00FAF4`, `#FFF3A0`, `#FFD84D`, `#FFB03A`, `#FF8420`, `#FF5A5A` (NHC style, neighbours ≥ 20 CIELAB units apart), both themes; tracks get a casing so pale categories stay visible |
| Damage ratio (`damage_colormap()`) | One violet hue with monotonic lightness (pale lavender to deep violet on light, dim violet to pale lilac on dark); low damage sits closest to the page in both themes |
| Loss | `magma_r` on light, `magma` on dark, log-normalised |
| Wind overlay (`wind_colormap()`) | One teal hue per band in both themes; damage violet, wind teal and the warm track colours never share a hue |
| Saffir–Simpson thresholds on wind axes | Thin grid-colour rule at each category's lower bound, category name at the top (`mark_saffir_simpson`) |
| Series | Okabe–Ito hues tuned per theme: blue `#0072B2` / `#56B4E9`, orange `#C77C00` / `#E8A93A`, vermillion `#C95418` / `#F0845A`, green `#008A68` / `#3CC29A`, purple `#B4508A` / `#DA8FBE` |
| Text, light / dark | ink `#1F2328` / `#E6EDF3`, muted `#59636E` / `#9EA7B3`, faint `#6A737D` / `#868F9A` |

Text is set in the ink colours, never in a series colour; a colour chip or key carries identity.
