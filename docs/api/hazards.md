# natcat.hazards

The parametric wind field &#8212; a modified Rankine vortex with an intensity-dependent decay
exponent and a motion-asymmetry term, both fitted to observed NHC wind radii &#8212; and the
`TropicalCycloneHazard` model built on it. See [Wind field](../methodology/wind-field.md) for the
physics and [Calibration](../methodology/calibration.md) for the fit.

`natcat.hazards.land_surface` and `natcat.hazards.roughness` are the opt-in
[land surface](../methodology/land-surface.md): land cover to roughness, roughness to per-sector
site and gust coefficients, and the `SiteCoefficients` grid the hazard consumes. `roughness` needs
`rasterio` (`pip install "natcat[land]"`) only when it reads land cover; everything else is pure
numpy/scipy.

## natcat.hazards.base

::: natcat.hazards.base

## natcat.hazards.wind_field

::: natcat.hazards.wind_field

## natcat.hazards.tropical_cyclone

::: natcat.hazards.tropical_cyclone

## natcat.hazards.land_surface

::: natcat.hazards.land_surface

## natcat.hazards.roughness

::: natcat.hazards.roughness
