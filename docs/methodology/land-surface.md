# Land surface

NatCat's wind field paints an **over-water** 1-minute sustained wind at 10 m &#8212; a modified
Rankine vortex fitted to NHC wind radii &#8212; and, by default, applies it to land tiles unchanged.
Real surface winds over land are slower, because the land is rougher than the sea, and gustier, for
the same reason; how much slower depends on what the wind crossed in the last few kilometres
upwind, and therefore on the wind direction.

This page describes the optional land-surface layer that models that: a per-location, per-sector
pair of multipliers that turns the over-water wind into an over-land 1-minute sustained wind and an
over-land 3-second gust. **It is opt-in.** `TropicalCycloneHazard(track)` behaves exactly as it did
before, the marine basis remains the package default in this release, and no number on any other
page of this documentation changes. [Using it](../user-guide/single-event-loss.md#opt-in-the-land-surface)
is one extra argument, plus a coefficient grid you have to build once.

Nothing in this layer is fitted to losses. Every constant comes from the literature, and the layer
is validated against **wind observations**, not against claims.

## Why not a single land factor

All the exposure is on land. A flat multiplier applied everywhere is therefore exactly degenerate
with the half-damage wind speed of the damage curve: reduce every wind by 20 % and refit, and the
fitted \(v_{\text{half}}\) moves by 20 % with nothing else changing. **For loss purposes** a flat
factor is not a model at all, and a land model can only earn its complexity through its **spatial
and directional pattern** &#8212; the coast, the city, the forest, and which way the wind is blowing
when the eyewall arrives.

Against *wind observations* a flat factor is not degenerate: it can be measured, and it has to be,
because it is the honest baseline. It was, and the answer is uncomfortable and worth stating at the
top of this page rather than the bottom. On the 3,570 station-storm pairs below, one number times
the marine wind &#8212; **0.596, fitted by least squares on those very observations** &#8212; gives
a sustained-wind RMSE of **3.52 m/s**, and a round, unfitted **0.70** gives **4.03 m/s**. The
land-surface model, with no fitted parameter at all, gives **4.07 m/s**. A single constant roughness
of 0.3 m run through the same physics gives 3.72 m/s.

Read that carefully, because it says two things at once.

- The **level** of the over-land reduction that the physics produces is right: the model's realised
  coefficient averages 0.713 over these stations, which is what a one-parameter fit to the
  observations would have chosen, and the zero-parameter model lands within 0.04 m/s of the
  round-number flat factor and within 0.55 m/s of the best possible flat factor. That is a real
  result &#8212; the chain was not fitted to anything &#8212; and it is the part of this model the
  station data supports.
- The **pattern** is *not* established by these data. Airport ASOS/AWOS stations sit, by
  construction, in a narrow band of roughness: mown grass and runway, with whatever lies in the
  3 km upwind. The data set therefore has very little power to test whether the coefficient varies
  correctly from place to place and from direction to direction, which is exactly the part that
  matters for loss. The [decomposition](#controls-what-the-level-is-worth-and-what-the-pattern-is-worth) below measures what
  little power it has: removing the direction dependence costs 0.02 m/s and removing the
  site-to-site pattern a further 0.06 m/s, out of a 4.26 m/s improvement over the unreduced marine
  wind.

The pattern rests on the published physics, and it is **unvalidated**. What would test it is named
[at the end of the validation section](#what-would-actually-test-the-pattern).

## Template: Reask Metryc, with published physics instead of machine learning

The structure is taken from Reask's Metryc product (Mani, B., et al. 2026, "Reask Metryc: A
Probabilistic Wind Gust Model for Tropical Cyclone Event Response with Global Coverage", *Journal of
Catastrophe Risk and Resilience* 4:05): an over-water 1-minute wind multiplied by a **site
coefficient** (giving the over-land sustained wind) and a **gust coefficient** (giving the 3-second
gust), both precomputed per location for eight wind-direction sectors. Reask learns those
coefficients from WRF simulations.
Here they are computed from published boundary-layer relations &#8212; a roughness-change law,
tabulated turbulence intensities and peak factors, and a published upwind fetch length &#8212; so
that every number can be traced to a source and nothing has been trained on anything.

## The physics chain

Everything is evaluated at the standard reference height \(z = 10\) m
(`natcat.hazards.land_surface`).

**1. Over-water 1-minute sustained to over-water mean.** A "1-minute sustained" wind is the highest
1-minute average inside a longer observation period, i.e. a gust of 60 s duration, so it exceeds the
true mean wind by the at-sea gust factor \(G_{60}\) (Harper, Kepert & Ginger 2010, WMO/TD-1555,
sections 1.3&#8211;1.4).

"Inside a longer observation period" has to be made concrete, and the choice matters. Harper's
Table 1.1 is indexed by the gust duration *and* by the reference period \(T_o\) the gust is the
maximum within. **Everything here uses the hourly block, \(T_o = 3600\) s**: the best-track
1-minute wind is read as the strongest 1-minute average within an hour, and the over-land sustained
wind and gust come out on the same reference. Reading the input on a 10-minute reference instead
(\(T_o = 600\) s, the next block of the same table) would *lower* every coefficient &#8212; by 2.2 %
at open terrain, 5.7 % at \(z_0\) = 0.4 m and 7.9 % over forest for the sustained coefficient, and
2&#8211;5.5 % for the gust. The hourly block is used because WMO practice and the NHC's own
definition put the 1-minute sustained wind in a longer observing context than ten minutes, and
because the 600 s block is far less self-consistent: the peak factors implied by its four exposure
classes spread by 47 % at 60 s, against 3 % for the hourly block, since its entries are two-decimal
numbers close to 1.

**2. Over-water mean to over-land mean.** The wind aloft is unchanged by the surface, so a change of
roughness changes the friction velocity and the logarithmic profile together (Simiu & Scanlan 1996,
Eqs. 2.2.18 and 2.2.32):

\[
\frac{u_{*,2}}{u_{*,1}} = \left(\frac{z_{0,2}}{z_{0,1}}\right)^{0.0706},
\qquad
\frac{V_2(z)}{V_1(z)} = \left(\frac{z_{0,2}}{z_{0,1}}\right)^{0.0706}
\frac{\ln(z / z_{0,2})}{\ln(z / z_{0,1})}
\]

Vickery et al. (2009, their Fig. 12) show that this relation agrees with their own sea-to-land
transition model for the shallow tropical-cyclone boundary layer; it is also the relation the
Florida Public Hurricane Loss Model uses (Powell et al. 2005).

**3. Over-land mean to sustained and gust.** Harper et al. (2010) write every gust factor as
\(G = 1 + g\,I_u\) (their Eq. 14) with the longitudinal turbulence intensity tied to roughness by
their Eq. 11:

\[
I_u(z_0) = \frac{1}{\ln(z / z_0)}, \qquad G_{\tau}(z_0) = 1 + g(\tau)\, I_u(z_0)
\]

The peak factors \(g\) are taken from the hourly-reference block of their Table 1.1 by dividing
\(G - 1\) by the turbulence intensity of their Table 4.1: \(g(3\,\text{s}) = 3.000\),
\(g(60\,\text{s}) = 1.113\), \(g(120\,\text{s}) = 0.736\), \(g(180\,\text{s}) = 0.600\),
\(g(600\,\text{s}) = 0.313\). That all four of Harper's exposure classes (at-sea, off-sea, off-land,
in-land) give the same \(g\) is the check that \(1 + g I_u\) is the form Harper used &#8212; but
"the same" is exact only at 3 s and 180 s, where all four give 3.000 and 0.600 to three decimals.
Elsewhere they spread: 3 % at 60 s, 8 % at 120 s, 11 % at 600 s. That spread is what the rounding of
a two-decimal \(G\) produces, and taking the mean \(g\) reproduces 19 of the 20 published cells
inside their own \(\pm 0.005\) rounding (the exception, in-land at 120 s, misses by 0.001). The two
durations this chain actually uses are the exact one and the tightest inexact one. The spectral
derivation of Harper's Appendix D was not re-implemented; the calibrated table is its end product.

The two coefficients are then

\[
C_{\text{sust}}(z_0) = \frac{V_{\text{land}}}{V_{\text{water}}}
\cdot \frac{1 + g_{60} I_u(z_0)}{1 + g_{60} I_u(z_{0,\text{sea}})},
\qquad
C_{\text{gust}}(z_0) = \frac{V_{\text{land}}}{V_{\text{water}}}
\cdot \frac{1 + g_{3} I_u(z_0)}{1 + g_{60} I_u(z_{0,\text{sea}})}
\]

with `MARINE_ROUGHNESS_M` \(= z_{0,\text{sea}} = 5\times10^{-4}\) m, Harper's at-sea class, chosen
there to be consistent with the GPS-dropsonde roughness of Powell et al. (2003).

| \(z_0\) (m) | 0.0005 | 0.003 | 0.03 | 0.1 | 0.3 | 0.5 | 1.0 |
|---|---|---|---|---|---|---|---|
| Sustained coefficient | 1.000 | 0.950 | 0.839 | 0.755 | 0.659 | 0.607 | 0.530 |
| Gust coefficient | 1.171 | 1.145 | 1.068 | 1.004 | 0.928 | 0.886 | 0.823 |

Open terrain (\(z_0 = 0.03\) m) therefore loses 16 % of the sustained wind, which is the
15&#8211;20 % reduction Hazus states for the same transition, and a 3-second gust over open terrain
is 7 % *above* the over-water 1-minute wind, because the gain in gustiness nearly cancels the loss
in mean wind.

### Cross-checks against published numbers

| Quantity | NatCat | Published |
|---|---|---|
| \(I_u\) at Harper's four exposure classes (Eq. 11) | 0.101 / 0.150 / 0.202 / 0.249 | 0.100 / 0.150 / 0.200 / 0.250 (Harper Table 4.1) |
| Harper Table 1.1, hourly reference, 20 cells | max error 0.0068, rms 0.0030 (19 of 20 inside \(\pm\)0.005) | &#8212; |
| \(G_{3,3600}\), open terrain | 1.516 | 1.52 (Durst / ASCE 7) |
| Mean wind, \(z_0\) 0.03 &rarr; 0.35 m | &#8722;31.4 % | about &#8722;32 % (Hazus 5.1 &sect;4.4.7) |
| 1-minute wind, \(z_0\) 0.03 &rarr; 0.35 m | &#8722;23.3 % | about &#8722;25 % (Hazus 5.1 &sect;4.4.7) |
| 3-second gust, \(z_0\) 0.03 &rarr; 0.35 m | &#8722;14.2 % | about &#8722;18 % (Hazus 5.1 &sect;4.4.7) |
| Mean wind, \(z_0\) 0.0013 &rarr; 0.03 m | 0.810 | about 0.81 (Vickery et al. 2009 Fig. 12) |

The last of the Hazus rows is the one visible disagreement: Hazus works from extra-tropical ESDU
turbulence intensities, Harper's are the higher tropical-cyclone values, and a higher \(I_u\) makes
the gust factor grow faster with roughness, which cancels more of the mean-wind loss. The chain here
is tropical-cyclone specific throughout, so Harper is followed and the discrepancy recorded rather
than tuned away. It is also the first suspect for the weaker performance of the gust chain in the
[validation](#validation-against-station-winds) below.

## Effective upwind roughness, per sector

For each site and each of \(S = 8\) sectors, `effective_roughness` averages \(\ln z_0\) over a wedge
of \(\pm 180/S\) degrees pointing **upwind**, out to `fetch_km` (default 3 km, the distance Powell
et al. (2005) identify as most influential for the FPHLM), with the distance weight
\(\exp(-r / L)\). The decay length \(L = 1.091\) km comes from a **one-dimensional** reading of the
statement in Vickery et al. (2009) and Hazus 5.1 Fig. 4-13 that about 60 % of the sea-to-land
transition of the 10 m wind is complete after 1 km of new fetch: \(1 - e^{-1/L} = 0.60\).

Two things about that constant have to be said plainly.

- **The 2-D kernel does not put 60 % of its weight inside 1 km.** Spreading the same weight over a
  widening wedge pushes it outwards: in the shipped configuration (0.002&deg; raster, 3 km fetch,
  eight sectors, at 30&deg;N) **33 %** of the kernel weight lies within 1 km, the weighted-mean fetch
  is 1.45 km and the median 1.39 km. Reading the published 60 % onto the 1-D decay rather than onto
  the 2-D kernel is a choice, and not the only defensible one.
- **The whole construction is a heuristic substitute for an internal-boundary-layer model.** An
  equilibrium roughness-change relation evaluated on a distance-weighted log mean has no memory of
  the height of the layer that has adjusted to the new surface, which is what actually carries the
  influence of terrain further upwind. Hazus 5.1 limits its fetch at 20 km; the FPHLM runs a
  separate coastal-transition model on top of its terrain reduction. Neither is implemented here.

The constant is left where the literature reading put it rather than re-derived or fitted, because
the measured sensitivity is small: the station validation moves by 0.4 m/s of RMSE between a 1 km
and a 10 km fetch, which is less than the spread between roughness tables.

Averaging is logarithmic &#8212; the mean of \(\ln z_0\), never of \(z_0\) &#8212; because \(z_0\)
enters the profile only through its logarithm (Wieringa 1986; the FPHLM uses the Schmid & Oke 1990
source-area model for the same purpose).

Water cells carry the marine roughness, so a coastal site in onshore flow averages mostly sea and
comes out close to marine exposure, while the same site in offshore flow sees the land behind it.
**The sea-to-land transition is an emergent property of that averaging, not a separate model.**

Sector \(s\) is centred on the meteorological wind direction \(360 s / S\) &#8212; the direction the
wind blows *from* &#8212; so sector 0 is wind from the north and its fetch lies to the north.

![Site coefficient for wind from the north, Florida Panhandle and Georgia](../assets/figures/site_coefficient_map.png){ width="100%" }
*Figure: the sustained-wind site coefficient for sector 0 (wind from the north) on the 150-arcsecond
exposure grid. Open water is exactly 1.0 by construction; the forested Panhandle and south Georgia
run down to about 0.55, and the brighter inland pixels are cells whose upwind wedge is mostly
water or open ground. Land cover: ESA WorldCover 2021, CC-BY 4.0.*

## Wind direction of the vortex

The sector at a site is set by the wind direction the vortex produces there. With \(\beta\) the
bearing from the storm centre to the site, the near-surface flow in the Northern Hemisphere heads
towards \(\beta - 90^\circ - \alpha\) (mirrored in the Southern Hemisphere), where
\(\alpha = 22.6^\circ\) is the storm-mean inflow angle of Zhang & Uhlhorn (2012), measured from more
than 1,600 GPS dropwindsondes in 18 hurricanes. The wind-*from* direction is that plus 180&deg;.

The storm's own motion vector is **not** added to the direction in this version. That is a
documented simplification; the [validation](#wind-direction) shows the convention is right and the
inflow angle real, with a residual that points the same way as the literature.

## Land-cover data and the roughness crosswalk

`natcat.hazards.roughness` builds the roughness raster from **ESA WorldCover 10 m v200 (2021)**,
read straight out of the public cloud-optimised GeoTIFFs over HTTPS, with no login. It was chosen by
testing access: the Copernicus Global Land Cover 100 m paths returned 403/404 and the MRLC/NLCD S3
bucket 403, and WorldCover is global, open and window-readable.

!!! info "Required attribution"
    &copy; ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed
    by the ESA WorldCover consortium, CC-BY 4.0. Cite Zanaga et al. (2022),
    [doi:10.5281/zenodo.7254221](https://doi.org/10.5281/zenodo.7254221).

Roughness lengths come from **Hazus 5.1 Hurricane Model Technical Manual Table 4-13** (Florida
Panhandle column), reached through each WorldCover class's NLCD analogue. That is the primary table,
`dataset="esa_worldcover"`:

| WorldCover class | NLCD analogue | \(z_0\) (m) |
|---|---|---|
| Tree cover | 41/42/43 forest | 0.900 |
| Mangroves | 90 woody wetlands | 0.900 |
| Built-up | log mean of 22/23/24 (0.33/0.53/0.35) | 0.394 |
| Shrubland | 52 shrub/scrub | 0.120 |
| Bare / sparse, herbaceous wetland | 31 barren, 95 emergent wetland | 0.090 |
| Cropland | 82 cultivated crops | 0.050 |
| Grassland | 71 grassland | 0.040 |
| Snow and ice | &#8212; | 0.012 |
| Permanent water, no data | 11 open water | 0.003 in the table, overridden to \(5\times10^{-4}\) |

The water row needs the footnote. `LAND_COVER_ROUGHNESS["esa_worldcover"]` holds **0.003 m** for
permanent water and no-data, which is the Hazus open-water value; the pipeline overrides it with
`marine_z0`, and every grid shipped or used here was built with
`marine_z0 = MARINE_ROUGHNESS_M = 5`&times;`10⁻⁴` m, Harper's at-sea class, so that the coefficient
is exactly 1 on open water by construction. Running the chain with the table value instead is one of
the [sensitivities](#sensitivities) (it costs 0.3 m/s of RMSE).

A second caveat belongs to the built-up row. WorldCover class 50 covers everything from a village to
a city centre, and the log mean of the three NLCD developed classes it is mapped to (22 low, 23
medium, 24 high intensity) leaves out **NLCD 21, developed open space** &#8212; parks, golf courses,
large lots, the open fabric of American suburbia, whose Hazus \(z_0\) is far lower. US suburbia is
therefore probably over-roughened by this crosswalk, which biases the coefficient *down* (less wind)
exactly where the exposure is. The table is left as it is, because changing it after seeing the
validation would be tuning; it is recorded in the
[limitations](limitations.md#hazard) instead.

`dataset="esa_worldcover_davenport"` is the published alternative, the Davenport&#8211;Wieringa
classes of Harper et al. (2010) Table 2.1 (forest and built-up 0.50, shrub and crop 0.10, grass and
wetland 0.03, bare 0.005). Published tables disagree by roughly a factor of two on forest, so the
alternative is shipped as a **sensitivity, not as a tuning knob**; `nlcd_hazus` holds Table 4-13
verbatim so the crosswalk stays auditable.

Aggregation from the 10 m source to the 0.002&deg; (about 222 m) working grid never resamples class
codes. The reader accumulates class **fractions** over each target cell, then takes the logarithmic
mean of the corresponding \(z_0\) values. For the Hurricane Michael box
(24.3&#8211;33.2&deg;N, 89&#8211;79&deg;W) that is a 4,450 &times; 5,000 grid built from 14 source
tiles, about 35 MB downloaded, in 25 s; 62 % of the cells are water, 14 % pure forest, and the median
\(z_0\) over land is 0.64 m.

### From the 222 m grid to an exposure tile

LitPop exposure tiles (150 arcseconds, about 4.6 km) are much coarser than the roughness grid, so
the coefficient a tile's assets see is an average over many roughness cells. Three reductions were
compared on the Michael tile block (5,184 exposure cells):

| Pair | Median absolute difference | 90th percentile |
|---|---|---|
| Centre sample vs cell mean | 0.018 | 0.051 |
| Centre sample vs built-up-weighted mean | 0.022 | 0.066 |
| Cell mean vs built-up-weighted mean | 0.011 | 0.040 |

The three means are 0.653 / 0.653 / 0.657, so the choice cannot be made on a number &#8212; it is
made on the argument. **The default is the built-up-weighted mean**: the exposure in a LitPop tile is
buildings, buildings stand in built-up cells, and the wind that matters to them is the wind in those
cells, not the wind in the forest next door. Centre sampling adds a 5 % coin-flip (90th percentile)
with no information in it.

## Building a coefficient grid

`scripts/build_site_coefficients.py` runs the whole chain:

```
bounds -> load_roughness (ESA WorldCover, log-mean z0 at ~222 m)
       -> SiteCoefficients.from_roughness (upwind wedge average, 8 sectors)
       -> one cached .npz on the exposure grid (150 arcsec)
```

The Gulf and East coasts do not fit in memory at 222 m, so the region is processed in aligned
3-degree tiles, each grown by a halo of the fetch length so that a cell at a tile edge still sees
real terrain upwind. Each tile is written to its own file, so the script is resumable and tiles are
shared between regions.

| Run | Region | Tiles | Output grid | Size | Wall time |
|---|---|---|---|---|---|
| `--storms wind` (7 wind-driven storms) | 24.0&#8211;48.7&deg;N, 93.7&#8211;66.0&deg;W | 90 | 648 &times; 720 | 14.9 MB | 715 s cold |
| `--storms all` (19 calibration storms) | 24.0&#8211;50.0&deg;N, 102.3&#8211;66.0&deg;W | 117 | 648 &times; 936 | 22.0 MB | 495 s, rasters cached |

The land-cover reads for the whole US Gulf and East coast are about **500 MB downloaded once**
(200 window reads at 1/4 decimation), cached as 755 MB of npz. A repeat run touches no network.

The halo is a distance, so it is widened in longitude by \(1/\cos(\text{latitude})\): a degree of
longitude is shorter than a degree of latitude, and the first version of the pipeline used the same
number of degrees on both axes, which left a 3 km fetch only 2.0 km of real terrain to look at in
the east-west directions at 48&deg;N. Both shipped grids were rebuilt after the fix. On the worst
tile in the region (48&#8211;51&deg;N) it changes 1.0 % of the cells by more than 10⁻⁴, with a
largest single change of 0.067 in the sustained coefficient at the extreme east and west columns and
a mean absolute change of 6&times;10⁻⁵; on the Michael tile every published aggregate is unchanged to
three decimals, and Hurricane Michael's modelled loss on the land-sustained basis moves by
&#8722;0.0001 % ($5.3340 B either way). The loss calibration was therefore **not** re-run, which is
recorded here so that nobody has to wonder whether it should have been.

## Validation against station winds

The layer is validated against **observed winds, never against losses**
(`scripts/validate_land_wind.py`).

Observations come from the **Iowa Environmental Mesonet ASOS/AWOS archive** (Iowa State University),
which decodes METAR and SPECI reports including the `PK WND` remark &#8212; the greatest 5-second
average since the previous hourly report, and so the best column for a peak. ASOS conventions are
honoured rather than assumed: the reported sustained wind is a **2-minute mean**, which compares 1:1
with a modelled 1-minute mean (Harper et al. 2010 &sect;1.4), and the reported gust is the greatest
**5-second** average, multiplied by 1.048 (log-duration interpolation of Harper's Table 1.1) before
it is compared with a modelled 3-second gust. Stations flagged as suspect outages, stations above
500 m and physically impossible decoded values are dropped &#8212; the last screen keeps an observed
sustained wind that exceeds the best-track maximum in a 12-hour window by more than 15 %, or a gust
that exceeds it by more than 50 %, out of the comparison. Those two ceilings are the only numbers in
the quality control that could have been chosen to flatter the result, so they are swept: tightening
the sustained ceiling from 1.15 to 0.85, which throws away 89 of the 3,570 rows, moves the land
surface's RMSE from 4.07 to 4.08 m/s and its bias from +1.78 to +1.89. The screen is inert.

One convention deserves more care than it was given in the first version of this page. The observed
`peak_sustained_kt` is not *a* 2-minute mean but the **largest** 2-minute mean of the whole passage,
which in Harper's terms is a gust of 120 s duration, just as the modelled "1-minute sustained" wind
is a gust of 60 s duration. Comparing two gusts of different duration strictly carries
\(G(60\,|\,T_o) / G(120\,|\,T_o)\), which is 1.035 at sea, **1.058 at the open terrain of an
airport** and 1.079 in-land &#8212; not the 1.00 that applies between two *mean* estimates. The
factor is **reported and not applied**: it scales the observations up, towards the model, so
applying it would improve every headline number on the strength of a table interpolation. For the
record, with 1.058 the all-station sustained bias falls from +6.71 to +6.10 m/s for the marine wind
and from +1.78 to +1.17 m/s for the land surface, with RMSE 8.33 &rarr; 7.84 and 4.07 &rarr; 3.92.
The headline numbers below are the unconverted ones.

The comparison covers **3,570 station-storm pairs at 1,078 stations from 24 US landfalls,
2004&#8211;2020**. Errors are in m/s; "marine" is today's hazard, whose gust column is the
over-water wind times the at-sea 3-second gust factor &#8212; the only honest baseline when the
default model has no gust at all.

| Set | Measure | Model | Bias | MAE | RMSE | Within 10 m/s |
|---|---|---|---|---|---|---|
| All, n = 3,570 / 3,276 | sustained | marine | +6.71 | 6.92 | 8.33 | 76 % |
| | sustained | **land** | **+1.78** | **3.10** | **4.07** | **98 %** |
| | gust | marine | +3.13 | 4.92 | 6.49 | 88 % |
| | gust | **land** | **&#8722;0.46** | **3.77** | **4.96** | **95 %** |
| Observed &ge; 30 kt, n = 545 | sustained | marine | +7.56 | 8.30 | 9.98 | 66 % |
| | sustained | **land** | **+0.87** | **3.94** | **5.17** | **94 %** |
| | gust | marine | +2.48 | 5.92 | 7.79 | 85 % |
| | gust | **land** | **&#8722;2.25** | **5.16** | **6.82** | **87 %** |
| Michael, n = 206 | sustained | marine | +10.11 | 10.22 | 10.87 | 48 % |
| | sustained | **land** | **+2.98** | **3.49** | **4.32** | **99 %** |
| | gust | marine | +5.93 | 6.35 | 8.17 | 86 % |
| | gust | **land** | **+0.83** | **3.24** | **4.98** | **97 %** |

For the **sustained wind** this is a large and uniform improvement: the RMSE falls for **all 24
storms**, the bias from +6.71 to +1.78 m/s, the share within 10 m/s from 76 % to 98 %. The residual
positive bias belongs to the wind field, not to the land surface &#8212; it is largest where the
vortex is widest and the storm was decaying or extratropical (Sandy +7.7, Florence +5.3, Isaias
+4.7 m/s) and negative for the compact Florida storms (Jeanne &#8722;1.0, Katrina &#8722;1.3, Rita
&#8722;1.4 m/s).

For the **gust** the aggregate gain is real (RMSE 6.49 &rarr; 4.96) but **not universal**. The
marine wind's over-prediction of the mean happens to sit close to a gust, so the naive baseline
starts at 88 % within 10 m/s, and for **8 of the 24 storms the land-surface gust has a higher RMSE
than the marine baseline** (Ike, Irma, Gustav, Frances, Ivan, Jeanne, Katrina, Rita). Those eight
are *not* storms whose marine sustained wind was unbiased &#8212; that claim was in an earlier
version of this page and it is wrong. Their marine sustained bias runs from +2.0 (Rita) to +5.5 m/s
(Ike), which is the same over-prediction every other storm shows; what distinguishes them is that
the over-prediction happened to sit close to the observed *gust*, so the land surface, which removes
it, turns a lucky baseline into a 1.4&#8211;4.0 m/s under-prediction of the gust. At the strongest
stations the land gust under-predicts by 2.25 m/s overall. The gust chain is the weaker half of this
model.

Reask Metryc reports RMSE 6.66 m/s, MAE 5.01 m/s and 89 % within 10 m/s for peak gusts **over all
the stations of its ten US case studies**, not over a strong-wind subset. The number quoted here
beside it &#8212; the strong-wind gust subset, 6.82 / 5.16 / 87 % &#8212; is therefore *not* the
like-for-like slice; the like-for-like comparison is the all-station gust row, 4.96 / 3.77 / 95 %.
Neither comparison means much: the storm sets, the years, the station screening and the definition
of a case differ, and Metryc is scored on its own event-response footprints. The two are quoted to
show an order of magnitude, nothing more.

![Modelled over-land peak winds against airport observations](../assets/figures/land_wind_validation.png){ width="100%" }
*Figure: modelled against observed peak sustained wind and peak gust at 3,570 station-storm pairs,
the error summary for both wind bases with the round flat-factor control beside them (purple), and
the wind-direction check. Observations: Iowa Environmental Mesonet ASOS/AWOS archive. Land cover:
ESA WorldCover 2021, CC-BY 4.0.*

### Controls: what the level is worth, and what the pattern is worth

The error table above compares the land surface with the *unreduced* marine wind, which is not the
bar it has to clear. Three controls, all computed by `scripts/validate_land_wind.py` and stored
under `controls` in `docs/assets/data/land_wind_validation.json`, say what is really established.

**1. A flat factor on the marine wind.** All stations, sustained wind first:

| Model | Fitted parameters | Bias | MAE | RMSE | Within 10 m/s |
|---|---|---|---|---|---|
| Marine wind, unreduced | 0 | +6.71 | 6.92 | 8.33 | 76 % |
| Marine \(\times\) 0.596, least squares on these observations | **1** | &#8722;0.27 | 2.68 | **3.52** | 99 % |
| Marine \(\times\) 0.70, round and unfitted | 0 | +1.53 | 3.10 | **4.03** | 98 % |
| **Land surface** | **0** | +1.78 | 3.10 | **4.07** | 98 % |

and the gust, where the round unfitted control is the equally conventional "the over-land 3-second
gust is about the over-water 1-minute sustained wind", i.e. the marine sustained column unchanged:

| Model | Fitted parameters | Bias | MAE | RMSE | Within 10 m/s |
|---|---|---|---|---|---|
| Marine gust baseline | 0 | +3.13 | 4.92 | 6.49 | 88 % |
| Marine gust \(\times\) 0.819, least squares | 1 | &#8722;0.64 | 3.85 | 5.06 | 95 % |
| Marine sustained \(\times\) 1.00, round and unfitted | 0 | +0.09 | 3.88 | 5.12 | 94 % |
| **Land surface** | **0** | &#8722;0.46 | 3.77 | **4.96** | 95 % |

So: on the sustained wind a single fitted number beats the physics by 0.55 m/s and a single round
number by 0.04 m/s; on the gust the physics wins, by 0.10 m/s over the fitted flat factor. The
model's realised coefficient over these stations averages **0.713** with a standard deviation of
0.071, and the least-squares flat factor is 0.596: the physics puts the *level* almost exactly where
one free parameter would, without having been told.

**2. One uniform roughness through the real chain.** `SiteCoefficients.uniform(z0)` replaces the
land-cover map by a single constant and keeps everything else &#8212; sectors, gust factors,
footprint &#8212; identical. Three round values, all reported, none chosen after the fact:

| Uniform \(z_0\) | Sustained bias | Sustained RMSE | Gust RMSE |
|---|---|---|---|
| 0.03 m (open terrain, the classic airport assumption) | +3.93 | 5.75 | 5.47 |
| 0.10 m | +2.47 | 4.61 | 5.13 |
| 0.30 m | +0.82 | **3.72** | 5.09 |
| **The land-cover map** | +1.78 | 4.07 | **4.96** |

A constant 0.3 m fits these stations **better** than the map does on the sustained wind (3.72
against 4.07 m/s) and worse on the gust. That is the clearest single statement of what this data set
can and cannot see: it prefers a level near \(z_0\) = 0.3 m, and it cannot tell that the map is a
better description of the world than a constant.

**3. Take the pattern out of the model, one layer at a time.** The realised coefficient of every row
is the modelled land wind divided by the modelled marine wind. Replacing it by the mean over the
storms that hit *that station* removes the direction dependence but keeps the site-to-site pattern;
replacing it by one global mean removes both and leaves only the level. Sustained wind, all
stations:

| Coefficient used | Bias | MAE | RMSE |
|---|---|---|---|
| Full, per station and per sector | +1.78 | 3.10 | **4.07** |
| Station mean (no direction dependence) | +1.79 | 3.11 | 4.09 |
| One global mean, 0.713 (level only) | +1.76 | 3.20 | 4.15 |

Of the 4.26 m/s improvement over the unreduced marine wind, **4.18 m/s is the level, 0.06 m/s is the
site-to-site pattern and 0.02 m/s is the direction dependence.** Within a station the coefficient
varies by only 0.027 (standard deviation) across sectors, against 0.071 across stations, which is
the mathematical form of the point made at the top of this page: these are all airports.

#### What this establishes, and what it does not

- **Established.** The level of the over-land reduction produced by the published physics is right
  to within what a one-parameter fit could achieve, with **zero fitted parameters**. The gust chain,
  on the same test, beats every flat alternative.
- **Not established.** The spatial and directional pattern &#8212; the coast, the forest edge, the
  city, the sector dependence &#8212; which is the whole reason for building this layer rather than
  multiplying by 0.70. The data set has no power to test it, because ASOS/AWOS stations all sit at
  airports, in a narrow band of roughness, and almost never behind a forest or inside a city. **The
  pattern rests on the published physics and is, as of this release, unvalidated.**

#### What would actually test the pattern

Named here so that the gap is a work item and not a shrug:

- **Non-airport mesonets.** State networks (Oklahoma, West Texas, Florida FAWN, New Jersey, the
  Delaware Environmental Observing System) put anemometers in farmland, woodland edge and suburb,
  which is precisely the roughness range airports exclude.
- **The WeatherFlow coastal hurricane network**, whose stations are deliberately sited to catch
  landfalling winds and include exposed coastal and built-up sites.
- **FCMP / other portable towers** deployed ahead of landfall, which measure at known heights with
  documented upwind terrain and are the only data in which the fetch dependence is directly
  observable.
- **Post-storm damage surveys and remote-sensing damage footprints**, where the spatial pattern of
  damage tests the spatial pattern of wind at the scale the loss model uses it.

Until one of those is in, the honest statement is the one made above: the level is validated, the
pattern is physics.

### Wind direction

The direction of the modelled wind at the time of the observed peak is an independent check that no
wind-speed statistic makes, because the sector &#8212; and therefore the coefficient &#8212; depends
on it. Over 3,258 station-storm pairs (not stations; the same airport appears in several storms) the
median signed error is **+13&deg;**, the median absolute error
24&deg;, and 77 % are within 45&deg; (88 % for gusts of 40 kt or more). With the inflow angle set to
zero the median absolute error rises to 38&deg; and the signed error to +35&deg;.

So the convention is right and the inflow angle is real. The residual +13&deg; says the true
over-land inflow is nearer 35&deg; than the 22.6&deg; over-water storm mean, which is what the
literature reports for rough land. It was not changed: it moves the sector, not the speed, and
changing it would be tuning against the validation set.

### Sensitivities

All-station sustained-wind bias and RMSE in m/s. Nothing here was tuned; these are reported so the
reader can see how much of the result is a choice.

| Variant | Bias | RMSE |
|---|---|---|
| **Shipped**: Hazus table, 3 km fetch, marine \(z_0\) 0.0005, station roughness read off the grid | **+1.78** | **4.07** |
| Davenport&#8211;Wieringa table instead of Hazus | +2.12 | 4.32 |
| Forest \(z_0\) 0.50 m instead of 0.90 m | +2.11 | 4.28 |
| Marine \(z_0\) 0.003 m instead of 0.0005 m | +2.32 | 4.38 |
| Fetch 1 km | +2.16 | 4.27 |
| Fetch 10 km | +1.74 | 4.07 |
| Inflow angle 0&deg; | +1.79 | 4.10 |
| Station forced to open terrain (\(z_0\) = 0.03 m) | +3.93 | 5.75 |

The last row is the same run as the 0.03 m line of the
[uniform-roughness control](#controls-what-the-level-is-worth-and-what-the-pattern-is-worth): both
replace the station's own upwind terrain by open terrain everywhere.

Every land-cover choice moves the answer by less than 0.6 m/s and the fetch length by 0.4 m/s, which
is the useful result: the model is not sensitive to the table it is built from &#8212; though read
with the controls, that insensitivity is also a sign of how little of the answer the land cover is
carrying. The one row that matters is the last. Airports are conventionally treated as open terrain, and doing that here is
**clearly worse** than reading the 3 km upwind wedge off the map, so the grid roughness is kept for
stations as well as for exposure.

## What it does to a footprint

![Hurricane Michael on three wind bases](../assets/figures/michael_land_surface.png){ width="100%" }
*Figure: Hurricane Michael's peak wind on the exposure grid, as the marine 1-minute sustained wind
(the package default), the over-land 1-minute sustained wind and the over-land 3-second gust, on a
shared colour scale. Land cover: ESA WorldCover 2021, CC-BY 4.0.*

The marine panel is a smooth vortex swath that does not know where the coastline is. The land panels
have a coastline, a forest and a city in them: the wind drops at the shore, the swath narrows
inland, and the gust panel recovers most (not all) of the sustained wind's loss. Over Michael's
exposure the TIV-weighted mean peak wind falls from **31.6 kt to 20.6 kt** on the sustained land
basis and to 29.1 kt on the gust basis, while the maximum over the region goes from 139.2 kt
(marine) to 134.7 kt (land sustained) and 159.6 kt (land gust).

![What the land surface does to Michael's damage](../assets/figures/michael_land_damage.png){ width="100%" }
*Figure: Hurricane Michael's damage ratio on the default over-water wind and on the over-land
sustained wind, each with the curve calibrated for it, and the ratio of the two tile by tile
(`plotting.plot_damage_comparison`). Land cover: ESA WorldCover 2021, CC-BY 4.0.*

The two damage maps look alike at first sight, and that is expected: each basis carries its own
calibrated curve, and the refit absorbs the overall *level* of the land reduction. What the land
surface adds is the third panel. Tile by tile the land damage ratio is between about a quarter and
one and a half times the default one in Michael's core (5th to 95th percentile 0.26 to 1.46 over the
tiles with more than 5 % default damage): coastal and open tiles go up, and the forest east of the
track drops to about a quarter. This pattern follows from the published physics and the land-cover
map; as the validation section says, the airport station data cannot confirm or refute it.

## Recalibrating the damage curve

A damage curve is a function of *a* wind, and these are three different winds. Feeding an over-land
wind to a curve fitted on over-water wind under-states the loss by a large factor, so the curve was
refitted on each land basis with the same protocol as the marine fit &#8212; one free parameter
\(v_{\text{half}}\), the seven wind-driven storms, leave-one-out and bootstrap (see
[Calibration](calibration.md)).

\(v_{\text{thresh}}\) is fixed a priori on every basis and **never fitted**:

- `marine_1min`, 50 kt: Emanuel's own constant, kept unchanged.
- `land_gust_3s`, 43.5 kt = 50 mph: the damage floor of the Hazus hurricane model. FEMA computes no
  loss at all below a 50 mph peak gust and its loss tables start at `WS50`; the loss ratio at that
  first point is not identically zero but negligible, 1.3&times;10⁻⁴ for the open-terrain wood-frame
  single-family class, i.e. 13 USD on a 100,000 USD house (the table has no 55 mph entry at all).
  Hazus wind speeds are 3-second gusts, so this is the matching basis.
- `land_sustained_1min`, 34 kt: the same floor carried onto the sustained wind. Dividing 43.5 kt by
  this model's *own* gust-to-sustained factor gives a range, not a number, because that factor grows
  with roughness: **34.2 kt** at open terrain (\(z_0\) = 0.03 m, \(G\) = 1.273), 32.7 kt at
  0.1 m, 30.6 kt at suburban 0.35 m, 28.3 kt over forest. The open-terrain end is taken, for two
  reasons and against one: Hazus's own wind speeds are open-terrain gusts, so that is the
  like-for-like conversion, and 34 kt is tropical-storm force; against it, the exposure this curve
  is fitted on does not stand in open terrain, and the 30&#8211;31 kt end is defensible too. It is
  deliberately **not** moved there, because 30.1 kt is also the best-fitting candidate in the sweep
  below and choosing it after seeing that would be fitting the threshold through the back door.
  Choosing the two land thresholds as one pair keeps them mutually consistent, so the two fitted
  \(v_{\text{half}}\) differ because the winds differ and not because the thresholds were picked
  independently.

| Basis | \(v_{\text{thresh}}\) | \(v_{\text{half}}\) fitted | In sample | Leave-one-out | Bootstrap 90 % | Jackknife |
|---|---|---|---|---|---|---|
| Marine 1-minute (**shipped default**) | 50.0 kt | 162.8 kt (ships 163) | 2.43x | 2.83x | 139&#8211;188 | 157&#8211;174 |
| Over-land 1-minute sustained | 34.0 kt | 117.8 kt (ships 118) | 2.22x | 2.51x | 102&#8211;134 | 114&#8211;125 |
| Over-land 3-second gust | 43.5 kt | 167.8 kt (ships 168) | 2.18x | 2.46x | 144&#8211;190 | 162&#8211;179 |

### Are the land bases actually better? At n = 7, no

The column that matters is the first, and reading 2.22x against 2.43x as "the land basis fits
better" is exactly the mistake seven storms invite. The same seven storms are scored on every basis,
so the comparison has to be **paired**, and `scripts/calibrate.py` now computes it
(`basis_comparison` in `docs/assets/data/calibration_result.json`). For the over-land sustained
basis against the marine basis:

| Test | Result |
|---|---|
| Storms whose \(\lvert\log_{10}\) ratio\(\rvert\) improves | 5 of 7 (Michael and Zeta get worse) |
| One-sided sign test on that count | **p = 0.23** |
| Paired bootstrap, P(land basis has the lower factor error) | **0.80** |
| Bootstrap 90 % interval of the factor-error difference | **[&#8722;0.64, +0.16]**, mean &#8722;0.22 |
| Share of the objective gain contributed by Isaias alone | **107 %** (67 % of the mean \(\lvert\log\) ratio\(\rvert\) difference) |
| Factor error without Isaias, land sustained vs marine | **2.17x vs 2.16x** &#8212; the marine basis wins |

The gust basis gives the same picture: 5 of 7, p = 0.23, P(better) = 0.80, 90 % interval
[&#8722;0.75, +0.18], and 2.18x against 2.16x once Isaias is removed.

**So the land bases are not distinguishable from the marine basis by this loss fit.** The interval
crosses zero on both bases, the sign test cannot reject a coin at seven storms (it could not go
below p = 0.008 even if all seven improved), and essentially the whole nominal gain is one storm:
Isaias, a decaying tropical storm in the Northeast that the marine wind over-predicted so badly that
almost any reduction helps it. Remove Isaias and the ordering reverses.

The ordering is not robust to the a-priori threshold either. At each basis's own *best* candidate
threshold &#8212; none of which is shipped, and all of which are in
`EMANUEL_V_THRESH_CANDIDATES_KT` &#8212; the ranking flips:

| Basis | Shipped \(v_{\text{thresh}}\) | Best candidate | \(v_{\text{half}}\) there | In sample | Leave-one-out |
|---|---|---|---|---|---|
| Marine 1-minute | 50.0 kt | **40.0 kt** | 196.6 kt | **2.008x** | **2.233x** |
| Over-land 1-minute sustained | 34.0 kt | **30.1 kt** | 128.6 kt | 2.101x | 2.342x |
| Over-land 3-second gust | 43.5 kt | **39.1 kt** | 182.1 kt | 2.067x | 2.304x |

On its own best threshold the *marine* basis fits best, in and out of sample. Which is to say: the
seven storm totals are not measuring the wind basis, they are measuring how much low-wind fringe
each threshold lets into the sum. Nothing here is a reason to prefer one basis over another, and
nothing here was used to choose one.

The two land bases are likewise indistinguishable from each other: 0.05x apart against a bootstrap
spread of about &plusmn;15 %.

!!! warning "Do not compare the land \(v_{\text{half}}\) with the published values"
    The published USA half-damage speeds (Emanuel 2011: 145 kt; Eberenz et al. 2021: 167&#8211;173
    kt) are all on an unreduced over-water wind, the same basis as NatCat's marine default. They say
    nothing about a curve fitted on an over-land wind, and 118 kt is not "below the literature".

The **primary land basis is the over-land 1-minute sustained wind**, and the reason is the station
validation, not the loss fit: the loss fit separates nothing, while the station winds show the
sustained chain improving every one of the 24 storms and the gust chain failing for 8 of them. The
gust set ships as the documented alternative. The marine set remains the package default, and
nothing in this section is an argument for changing that.

### Per storm

Modelled/observed ratio for the seven fitted storms:

| Storm | Marine | Land sustained | Land gust |
|---|---|---|---|
| Andrew (1992) | 1.84 | 1.52 | 1.48 |
| Charley (2004) | 1.65 | 1.53 | 1.47 |
| Jeanne (2004) | 1.29 | 1.22 | 1.22 |
| Wilma (2005) | 2.32 | 1.99 | 2.02 |
| Michael (2018) | 0.26 | 0.21 | 0.21 |
| Isaias (2020) | 0.24 | 0.40 | 0.46 |
| Zeta (2020) | 1.76 | 1.83 | 1.78 |

The land bases pull the four over-modelled Florida storms down and lift Isaias, which is the shape
of an improvement rather than a shift &#8212; but see the
[paired comparison](#are-the-land-bases-actually-better-at-n-7-no): Michael and Zeta move the wrong
way, and Isaias carries the whole aggregate gain. The 12 `mixed` storms, scored but never fitted, go from a
median 47 % of the reported total explained (marine) to 38 % (land sustained) and 40 % (land gust):
a wind-only model explains less of a part-surge, part-flood total once its winds over land are
lower, which is the right direction.

### Where Michael's loss moves

![The damage curve on three wind bases](../assets/figures/calibration_land.png){ width="100%" }
*Figure: the three calibrated curves on their own wind axes against the Hazus open-terrain
wood-frame residential loss ratio, the per-storm ratios, the \(v_{\text{thresh}}\) sweep (nothing on
it is fitted), and where Michael's modelled loss sits relative to open water.*

Michael's modelled loss is **$6.46 B on the marine basis, $5.33 B on the land sustained basis** and
$5.20 B on the land gust basis, against $25 B reported. The land surface therefore does not fix
Michael &#8212; it makes him slightly smaller &#8212; but it moves the loss to where the physics puts
it: the share of Michael's loss within 25 km of open water rises from 75 % to 83 %, and the
loss-weighted mean distance to open water falls from 33.9 km to 27.4 km. Inland exposure, where the
roughness is highest, loses the most wind.

### The Hazus cross-check

The gust-basis curve can be compared directly with a published one, because Hazus damage functions
are also driven by the 3-second gust. Against the Hazus 5.1 wood-frame single-family building loss
ratio in open terrain (`HAZUS_RESIDENTIAL_MDR_BY_GUST_KT`), the fitted curve agrees to within 10 %
between 70 and 90 mph gusts, is a factor of **1.6** below at 100 mph, and then settles at **a factor
of 2.5&#8211;3 below** between 120 and 150 mph (ratios 0.40, 0.35, 0.35).
The comparison is not apples to apples &#8212; one building class and a building loss ratio against
a portfolio mean damage ratio including contents &#8212; but the direction is the wrong one: the
aggregate curve should if anything sit *above* a single-class building curve at high wind, and it
does not. A one-parameter cubic sigmoid cannot be steep in the middle and high at the top at the
same time, and that curve shape, rather than the wind, is the most likely reason Michael stays
under-modelled. It is the natural next piece of work.

## Cost

With a land surface, `max_wind_footprint` costs about **1.17x** and `max_wind_history` about
**1.9x** what the marine path costs (Michael's 5-minute track, 200,000 sites). The extra work in the
history path is that the running maximum is taken over the *product* of wind and coefficient, one
sector lookup per fix and site. Without a land surface the code path is unchanged and reproduces
today's arrays bit for bit.

## Limitations

Collected on the [limitations page](limitations.md#hazard), and the first of them is the one this
page has already made: **only the level of the over-land reduction is validated, not its spatial or
directional pattern**, because airport stations cannot see the pattern. Then: the gust chain is
weaker than the sustained chain and worse than the marine baseline for 8 of 24 storms; the over-land
inflow angle is about 13&deg; short; the built-up roughness crosswalk probably over-roughens US
suburbia; WorldCover 2021 postdates the storms it is applied to, and Michael himself felled much of
the forest the map shows; there is no topography; and the station peaks are biased low by outages
and hourly sampling.

## References

- Harper, B. A., Kepert, J. D., & Ginger, J. D. (2010). *Guidelines for converting between various
  wind averaging periods in tropical cyclone conditions.* WMO/TD-No. 1555, World Meteorological
  Organization.
- FEMA (2022). *Hazus 5.1 Hurricane Model Technical Manual*, section 4.4 and Table 4-13.
- Mani, B., et al. (2026). Reask Metryc: A Probabilistic Wind Gust Model for Tropical Cyclone Event
  Response with Global Coverage. *Journal of Catastrophe Risk and Resilience*, 4:05,
  [doi:10.63024/wnbk-07j1](https://doi.org/10.63024/wnbk-07j1).
- Powell, M. D., Vickery, P. J., & Reinhold, T. A. (2003). Reduced drag coefficient for high wind
  speeds in tropical cyclones. *Nature*, 422, 279&#8211;283.
- Powell, M. D., et al. (2005). State of Florida hurricane loss projection model: atmospheric science
  component. *Journal of Wind Engineering and Industrial Aerodynamics*, 93, 651&#8211;674.
- Schmid, H. P., & Oke, T. R. (1990). A model to estimate the source area contributing to turbulent
  exchange in the surface layer over patchy terrain. *Quarterly Journal of the Royal Meteorological
  Society*, 116, 965&#8211;988.
- Simiu, E., & Scanlan, R. H. (1996). *Wind Effects on Structures: Fundamentals and Applications to
  Design*, 3rd ed. Wiley.
- Vickery, P. J., Wadhera, D., Powell, M. D., & Chen, Y. (2009). A hurricane boundary layer and wind
  field model for use in engineering applications. *Journal of Applied Meteorology and Climatology*,
  48, 381&#8211;405.
- Zhang, J. A., & Uhlhorn, E. W. (2012). Hurricane sea surface inflow angle and an observation-based
  parametric model. *Monthly Weather Review*, 140(11), 3587&#8211;3605.
- Zanaga, D., et al. (2022). *ESA WorldCover 10 m 2021 v200.*
  [doi:10.5281/zenodo.7254221](https://doi.org/10.5281/zenodo.7254221).
- Iowa Environmental Mesonet, Iowa State University. *ASOS/AWOS/METAR archive.*
  <https://mesonet.agron.iastate.edu/request/download.phtml>
- NOAA (2017). *Federal Meteorological Handbook No. 1: Surface Weather Observations and Reports*,
  and the *ASOS User's Guide* (1998), for the 2-minute mean and 5-second gust conventions.
