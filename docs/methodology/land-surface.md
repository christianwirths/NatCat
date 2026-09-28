# Land surface

The wind field produces an over-water 1-minute sustained wind at 10 m and, by default, applies it
to land unchanged. The optional land-surface layer converts it into an over-land 1-minute sustained
wind and an over-land 3-second gust. It multiplies the over-water wind by two coefficients, a
site coefficient and a gust coefficient, precomputed per location for eight wind-direction
sectors from the land cover of the last few kilometres upwind.

The layer is opt-in: `TropicalCycloneHazard(track)` still returns the over-water wind, and the
marine basis remains the package default. [Using it](../user-guide/single-event-loss.md#opt-in-the-land-surface)
takes one argument and a coefficient grid built once. It has zero fitted parameters: every
constant comes from the literature, and the layer is validated against wind observations, not
losses.

The structure follows Reask Metryc (Mani et al. 2026), which learns the same two coefficients per
sector from WRF simulations. Here they come from published boundary-layer relations instead.

!!! warning "The level is validated, the pattern is not"
    Against 3,570 airport station observations the unfitted physics gets the average over-land
    reduction right: its sustained-wind RMSE is within 0.04 m/s of a round 0.70 factor and within
    0.55 m/s of the best fitted factor. The spatial and directional pattern (coast, forest, city,
    wind direction) is not tested by these data: airports all sit in similar open terrain, and a
    flat factor or a uniform roughness scores as well as the map or better.
    Because all exposure is on land, a flat factor is degenerate with the damage curve's
    \(v_{\text{half}}\) and adds nothing to a loss model. The layer therefore earns its place only
    through its pattern, which rests on published physics and is unvalidated. See
    [Validation](#validation-against-station-winds).

## Physics chain

All quantities are evaluated at \(z = 10\) m (`natcat.hazards.land_surface`).

**1. Over-water 1-minute sustained to over-water mean.** A 1-minute sustained wind is the highest
1-minute average within a longer period, i.e. a 60 s gust. It exceeds the mean wind by the at-sea
gust factor \(G_{60}\) (Harper et al. 2010, §1.3–1.4). The reference period is the hourly block,
\(T_o = 3600\) s, for input and output alike.

**2. Over-water mean to over-land mean.** The wind aloft is unchanged, so a roughness change alters
the friction velocity and the log profile together (Simiu & Scanlan 1996, Eqs. 2.2.18, 2.2.32):

\[
\frac{V_2(z)}{V_1(z)} = \left(\frac{z_{0,2}}{z_{0,1}}\right)^{0.0706}
\frac{\ln(z / z_{0,2})}{\ln(z / z_{0,1})}
\]

Vickery et al. (2009, Fig. 12) show this agrees with their tropical-cyclone sea-to-land transition
model; the Florida Public Hurricane Loss Model (FPHLM) uses the same relation (Powell et al. 2005).

**3. Over-land mean to sustained and gust.** Harper et al. (2010) write each gust factor as
\(G_\tau = 1 + g(\tau)\, I_u\) (Eq. 14), with turbulence intensity \(I_u(z_0) = 1/\ln(z/z_0)\)
(Eq. 11). The two coefficients are

\[
C_{\text{sust}}(z_0) = \frac{V_{\text{land}}}{V_{\text{water}}}
\cdot \frac{1 + g_{60} I_u(z_0)}{1 + g_{60} I_u(z_{0,\text{sea}})},
\qquad
C_{\text{gust}}(z_0) = \frac{V_{\text{land}}}{V_{\text{water}}}
\cdot \frac{1 + g_{3} I_u(z_0)}{1 + g_{60} I_u(z_{0,\text{sea}})}
\]

*Table: constants of the land-surface physics chain, with units and sources.*

| Constant | Value | Source |
|---|---|---|
| Reference height `REFERENCE_HEIGHT_M` | 10 m | standard |
| Marine roughness `MARINE_ROUGHNESS_M` | \(5\times10^{-4}\) m | Harper et al. (2010) at-sea class, consistent with Powell et al. (2003) dropsondes |
| Roughness-change exponent | 0.0706 | Simiu & Scanlan (1996) |
| Reference period `REFERENCE_PERIOD_S` | 3600 s | Harper et al. (2010) Table 1.1 |
| Peak factors \(g\) at 3 / 60 / 120 / 180 / 600 s | 3.000 / 1.113 / 0.736 / 0.600 / 0.313 | Harper Table 1.1 (hourly block) ÷ Table 4.1 \(I_u\) |
| Upwind fetch `DEFAULT_FETCH_KM` | 3 km | Powell et al. (2005) |
| Distance decay length `FETCH_DECAY_KM` | 1.091 km | 60 % of the transition within 1 km (Vickery et al. 2009; Hazus 5.1 Fig. 4-13) |
| Sectors `DEFAULT_N_SECTORS` | 8 | Reask Metryc |
| Inflow angle `DEFAULT_INFLOW_ANGLE_DEG` | 22.6° | Zhang & Uhlhorn (2012) |

Each peak factor is the mean of \((G-1)/I_u\) over Harper's four exposure classes; it reproduces
19 of his 20 published cells within their ±0.005 rounding (max error 0.0068). The 10-minute block
(\(T_o = 600\) s) is less self-consistent (47 % spread across classes at 60 s, against 3 %) and
would lower every coefficient by 2–8 %.

*Table: site and gust coefficients (dimensionless multipliers on the over-water 1-min sustained wind at 10 m) against roughness length \(z_0\) in m.*

| \(z_0\) (m) | 0.0005 | 0.003 | 0.03 | 0.1 | 0.3 | 0.5 | 1.0 |
|---|---|---|---|---|---|---|---|
| Sustained coefficient | 1.000 | 0.950 | 0.839 | 0.755 | 0.659 | 0.607 | 0.530 |
| Gust coefficient | 1.171 | 1.145 | 1.068 | 1.004 | 0.928 | 0.886 | 0.823 |

Open terrain (\(z_0 = 0.03\) m) loses 16 % of the sustained wind, within the 15–20 % Hazus states
for the same transition. Its 3-second gust is 7 % above the over-water 1-minute wind, because the
gain in gustiness nearly cancels the loss in mean wind.

### Cross-checks against published numbers

*Table: land-surface chain against published values; \(I_u\) and gust factors dimensionless, changes in %.*

| Quantity | NatCat | Published |
|---|---|---|
| \(I_u\) at Harper's four exposure classes | 0.101 / 0.150 / 0.202 / 0.249 | 0.100 / 0.150 / 0.200 / 0.250 (Harper Table 4.1) |
| \(G_{3,3600}\), open terrain | 1.516 | 1.52 (Durst / ASCE 7) |
| Mean wind, \(z_0\) 0.03 → 0.35 m | −31.4 % | about −32 % (Hazus 5.1 §4.4.7) |
| 1-minute wind, \(z_0\) 0.03 → 0.35 m | −23.3 % | about −25 % (Hazus 5.1 §4.4.7) |
| 3-second gust, \(z_0\) 0.03 → 0.35 m | −14.2 % | about −18 % (Hazus 5.1 §4.4.7) |
| Mean wind, \(z_0\) 0.0013 → 0.03 m | 0.810 | about 0.81 (Vickery et al. 2009 Fig. 12) |

The gust row is the one disagreement: Hazus uses extra-tropical ESDU turbulence intensities, and
Harper's higher tropical-cyclone values make the gust factor grow faster with roughness. The chain
follows Harper.

## Upwind roughness per sector

For each site and each of \(S = 8\) sectors, `effective_roughness` averages \(\ln z_0\) over a
wedge of \(\pm 180/S\) degrees pointing upwind, out to `fetch_km` (3 km), weighted by
\(\exp(-r/L)\). Averaging is logarithmic because \(z_0\) enters the profile only through its
logarithm (Wieringa 1986; the FPHLM uses the Schmid & Oke 1990 source-area model for the same
purpose). Sector \(s\) is centred on the wind-*from* direction \(360 s / S\), so sector 0 is wind
from the north.

The decay length \(L = 1.091\) km is a one-dimensional reading of the statement that about 60 % of
the sea-to-land transition of the 10 m wind is complete after 1 km of new fetch:
\(1 - e^{-1/L} = 0.60\). Spread over a widening 2-D wedge, only 33 % of the kernel weight lies
within 1 km (weighted-mean fetch 1.45 km, median 1.39 km, at 0.002° resolution and 30°N).

Water cells carry the marine roughness. A coastal site in onshore flow therefore averages mostly
sea and stays close to marine exposure, while the same site in offshore flow sees the land behind
it. The sea-to-land transition emerges from this averaging; there is no separate coastal model.

![Site coefficient for wind from the north, Florida Panhandle and Georgia](../assets/figures/site_coefficient_map.png#only-light){ width="100%" }
![Site coefficient for wind from the north, Florida Panhandle and Georgia](../assets/figures/site_coefficient_map_dark.png#only-dark){ width="100%" }
*Figure: sustained-wind site coefficient (dimensionless) for wind from the north (sector 0) on the
exposure grid. Open water is 1.0; forest runs down to about 0.55. Land cover: ESA WorldCover 2021, CC-BY 4.0.*

## Vortex wind direction

The sector at a site is set by the wind direction the vortex produces there. With \(\beta\) the
bearing from the storm centre to the site, the near-surface flow in the Northern Hemisphere heads
towards \(\beta - 90^\circ - \alpha\) (mirrored in the Southern Hemisphere). The inflow angle
\(\alpha = 22.6^\circ\) is the storm-mean value of Zhang & Uhlhorn (2012), from more than 1,600
GPS dropwindsondes in 18 hurricanes. The wind-from direction is that plus 180°. The storm's
translation vector is not added to the direction. `inflow_angle_deg` on `TropicalCycloneHazard`
overrides \(\alpha\).

## Land cover and roughness crosswalk

`natcat.hazards.roughness` builds the roughness raster from ESA WorldCover 10 m v200 (2021), read
over HTTPS from the public cloud-optimised GeoTIFFs with no login.

Roughness lengths come from Hazus 5.1 Table 4-13 (Florida Panhandle column), reached through each
WorldCover class's NLCD analogue. This is the primary table, `dataset="esa_worldcover"`:

*Table: ESA WorldCover class to roughness length crosswalk; \(z_0\) in m.*

| WorldCover class | NLCD analogue | \(z_0\) (m) |
|---|---|---|
| Tree cover | 41/42/43 forest | 0.900 |
| Mangroves | 90 woody wetlands | 0.900 |
| Built-up | log mean of 22/23/24 (0.33/0.53/0.35) | 0.394 |
| Shrubland | 52 shrub/scrub | 0.120 |
| Bare / sparse, herbaceous wetland | 31 barren, 95 emergent wetland | 0.090 |
| Cropland | 82 cultivated crops | 0.050 |
| Grassland | 71 grassland | 0.040 |
| Snow and ice | 12 perennial ice/snow | 0.012 |
| Moss and lichen | none (Harper Table 2.1 open) | 0.030 |
| Permanent water, no data | 11 open water | 0.003 in the table, overridden to \(5\times10^{-4}\) |

`LAND_COVER_ROUGHNESS["esa_worldcover"]` holds the Hazus open-water value, 0.003 m, for water and
no-data. The pipeline overrides it with `marine_z0 = MARINE_ROUGHNESS_M`, so the coefficient is
exactly 1 on open water.

Two alternatives ship for sensitivity tests, not tuning. `dataset="esa_worldcover_davenport"` uses
the Davenport–Wieringa classes of Harper et al. (2010) Table 2.1 (forest and built-up 0.50, shrub
and crop 0.10, grass and wetland 0.03, bare 0.005); published tables disagree by about a factor of
two on forest. `nlcd_hazus` holds Table 4-13 verbatim so the crosswalk stays auditable.

Class codes are never resampled: the reader accumulates class fractions over each 0.002° (about
222 m) cell and takes the log mean of their \(z_0\). Over the Michael region the median land
\(z_0\) is 0.64 m.

LitPop exposure tiles (150 arcseconds, about 4.6 km) span many roughness cells.
`SiteCoefficients.from_roughness(aggregate=...)` reduces them by centre sample (the method
default), cell mean, or mean weighted by built-up fraction. The build script defaults to
`"built_up"`, because a tile's buildings stand in its built-up cells. On Michael's 5,184 tiles the
three differ by a median 0.01–0.02 (90th percentile up to 0.066).

## Building a coefficient grid

`scripts/build_site_coefficients.py` runs the chain:

```
bounds -> load_roughness (ESA WorldCover, log-mean z0 at ~222 m)
       -> SiteCoefficients.from_roughness (upwind wedge average, 8 sectors)
       -> one cached .npz on the exposure grid (150 arcsec)
```

Regions are processed in aligned 3° tiles, each grown by a halo of the fetch length (widened in
longitude by \(1/\cos\) latitude) so edge cells see real terrain upwind. Tiles are cached
separately, so runs are resumable. `--storms wind` (7 storms, 90 tiles) produces a 14.9 MB grid in
715 s from cold; `--storms all` (19 storms, 24–50°N, 102.3–66°W, 117 tiles) a 22.0 MB grid. The
Gulf and East coast land cover is about 500 MB downloaded once; repeat runs need no network.

## Validation against station winds

`scripts/validate_land_wind.py` compares modelled winds with 3,570 station-storm pairs at 1,078
stations from 24 US landfalls, 2004–2020. Results are stored in
`docs/assets/data/land_wind_validation.json`.

Observations come from the Iowa Environmental Mesonet ASOS/AWOS archive (METAR/SPECI, including
the `PK WND` remark). Conventions:

- Sustained: the ASOS 2-minute mean, compared 1:1 with the modelled 1-minute mean (Harper et al.
  2010 §1.4).
- Gust: the greatest 5-second average, × 1.048 (Harper Table 1.1) to match a 3-second gust.
- Screening: outage-flagged stations, stations above 500 m, and values more than 15 % (sustained)
  or 50 % (gust) above the best-track maximum within 12 hours are dropped. Tightening the sustained
  ceiling to 0.85 moves the land RMSE from 4.07 to 4.08 m/s.
- The observed peak is the largest 2-minute mean, strictly a 120 s gust, which would need a factor
  of 1.058 at airport terrain to match a 60 s gust. It is not applied, since it would favour the
  model (land RMSE 3.92 instead of 4.07).

All stations. "Marine" is the default hazard; its gust is the over-water wind times the at-sea
3-second gust factor. The flat factors and uniform roughnesses are controls, not shipped options.

*Table: modelled against observed peak winds at 3,570 station-storm pairs; bias and RMSE in m/s, share within 10 m/s in %.*

| Model | Fitted params | Sust. bias (m/s) | Sust. RMSE (m/s) | Gust bias (m/s) | Gust RMSE (m/s) | Within 10 m/s (sust. / gust) |
|---|---|---|---|---|---|---|
| Marine, unreduced | 0 | +6.71 | 8.33 | +3.13 | 6.49 | 76 % / 88 % |
| Flat factor, least squares (0.596 sust., 0.819 gust) | 1 | −0.27 | **3.52** | −0.64 | 5.06 | 99 % / 95 % |
| Flat factor, round (0.70 sust.; marine sust. × 1.00 for gust) | 0 | +1.53 | 4.03 | +0.09 | 5.12 | 98 % / 94 % |
| Uniform \(z_0\) = 0.03 m (open terrain) through the chain | 0 | +3.93 | 5.75 | +1.29 | 5.47 | 92 % / 93 % |
| Uniform \(z_0\) = 0.30 m | 0 | +0.82 | 3.72 | −1.20 | 5.09 | 99 % / 95 % |
| **Land surface** | **0** | **+1.78** | **4.07** | **−0.46** | **4.96** | **98 % / 95 %** |

- **Sustained wind.** The land surface cuts RMSE from 8.33 to 4.07 m/s and lowers it for all 24
  storms. Its realised coefficient averages 0.713 (SD 0.071). The fitted flat factor and a uniform
  0.3 m roughness still score better.
- **Gust.** The land surface beats every flat control, but its gust RMSE exceeds the marine
  baseline for 8 of 24 storms (Ike, Irma, Gustav, Frances, Ivan, Jeanne, Katrina, Rita). For those,
  the marine over-prediction of the mean happened to sit near the observed gust, and removing it
  leaves a 1.4–4.0 m/s under-prediction.
- **Subsets.** At stations with observed winds ≥ 30 kt (n = 545), land vs marine RMSE is 5.17 vs
  9.98 (sustained) and 6.82 vs 7.79 (gust, land bias −2.25). For Michael (n = 206) it is 4.32 vs
  10.87 and 4.98 vs 8.17.
- **Residual bias.** The +1.78 m/s sustained bias comes from the wind field: it is largest for
  wide, decaying storms (Sandy +7.7, Florence +5.3 m/s) and negative for compact Florida storms
  (Katrina −1.3, Rita −1.4 m/s).

For scale, Reask Metryc reports all-station gust RMSE 6.66 m/s, MAE 5.01 m/s and 89 % within
10 m/s over its ten US case studies (here: 4.96 / 3.77 / 95 %), on different storms and screening.

![Modelled over-land peak winds against airport observations](../assets/figures/land_wind_validation.png#only-light){ width="100%" }
![Modelled over-land peak winds against airport observations](../assets/figures/land_wind_validation_dark.png#only-dark){ width="100%" }
*Figure: a–b, modelled against observed peak 1-min sustained wind and 3-s gust (m/s); c, bias, MAE
and RMSE (m/s) with the round flat-factor control (purple); d, wind-direction error at the peak (°). Observations: IEM ASOS/AWOS. The Reask Metryc US value
(6.66 m/s) is a gust RMSE and is drawn only over the gust RMSE bars; n = 3,570 sustained and 3,276
gust pairs. Land cover: ESA WorldCover 2021, CC-BY 4.0.*

### Level versus pattern

Replacing each realised coefficient by its station mean (no direction dependence) raises the
sustained RMSE from 4.07 to 4.09 m/s; replacing it by one global mean, 0.713 (level only), raises
it to 4.15. Of the 4.26 m/s improvement over the marine wind, 4.18 m/s is the level, 0.06 m/s the
site-to-site pattern and 0.02 m/s the direction dependence. Within a station the coefficient varies
by 0.027 (SD) across sectors, against 0.071 across stations.

### Wind direction

Over 3,258 station-storm pairs the modelled wind direction at the time of the observed peak has a
median signed error of +13°, a median absolute error of 24°, and 77 % of pairs within 45° (88 % for
gusts of 40 kt or more). With zero inflow angle the median absolute error rises to 38° and the
signed error to +35°. The residual +13° suggests an over-land inflow nearer 35°, as reported for
rough land; the angle was left at 22.6°.

### Sensitivities

All-station sustained wind. Nothing here was tuned.

*Table: sensitivity of the sustained-wind validation to land-surface choices; bias and RMSE in m/s.*

| Variant | Bias (m/s) | RMSE (m/s) |
|---|---|---|
| **Shipped**: Hazus table, 3 km fetch, marine \(z_0\) 0.0005, station roughness from the grid | **+1.78** | **4.07** |
| Davenport–Wieringa table | +2.12 | 4.32 |
| Forest \(z_0\) 0.50 m instead of 0.90 m | +2.11 | 4.28 |
| Marine \(z_0\) 0.003 m instead of 0.0005 m | +2.32 | 4.38 |
| Fetch 1 km | +2.16 | 4.27 |
| Fetch 10 km | +1.74 | 4.07 |
| Inflow angle 0° | +1.79 | 4.10 |

Land-cover choices move the RMSE by less than 0.6 m/s and fetch length by 0.4 m/s. Treating
airports as open terrain (the uniform 0.03 m row above, RMSE 5.75) is clearly worse than reading
their upwind wedge off the map, so stations use the grid roughness.

## Effect on footprints and the damage curve

![Hurricane Michael on three wind bases](../assets/figures/michael_land_surface.png#only-light){ width="100%" }
![Hurricane Michael on three wind bases](../assets/figures/michael_land_surface_dark.png#only-dark){ width="100%" }
*Figure: Michael's peak wind (kt) as the marine 1-minute wind (default), the over-land 1-minute
sustained wind and the over-land 3-second gust, on one colour scale. Land cover: ESA WorldCover
2021, CC-BY 4.0.*

Over Michael's exposure the TIV-weighted mean peak wind falls from 31.6 kt (marine) to 20.6 kt
(land sustained) and 29.1 kt (land gust); the regional maximum is 139.2, 134.7 and 159.6 kt.

A damage curve is a function of one wind basis, so the curve was refitted on each land basis with
the marine protocol: one free parameter \(v_{\text{half}}\), the seven wind-driven storms,
leave-one-out and bootstrap ([Calibration](calibration.md)). \(v_{\text{thresh}}\) is fixed a
priori and never fitted (`EMANUEL_V_THRESH_KT_BY_BASIS`):

- `marine_1min`, 50 kt: Emanuel's constant.
- `land_gust_3s`, 43.5 kt (50 mph): the Hazus damage floor. Hazus computes no loss below a 50 mph
  peak gust, and its wind speeds are 3-second gusts.
- `land_sustained_1min`, 34 kt: 43.5 kt divided by this model's open-terrain gust factor (1.273),
  matching Hazus's open-terrain basis. Rougher terrain would give 28–33 kt. The value is not moved
  to the best-fitting sweep candidate (30.1 kt), which would fit the threshold indirectly.

*Table: damage curve refitted per wind basis on the seven wind-driven storms; wind in kt, errors as typical factor on storm loss, Michael loss in USD (linear track, LitPop).*

| Basis | \(v_{\text{thresh}}\) (kt) | \(v_{\text{half}}\) fitted (shipped) (kt) | In sample | Leave-one-out | Bootstrap 90 % (kt) | Jackknife (kt) | Michael loss (USD) |
|---|---|---|---|---|---|---|---|
| Marine 1-minute (**default**) | 50.0 kt | 162.8 kt (163) | 2.43x | 2.83x | 139–188 | 157–174 | $6.46 B |
| Over-land 1-minute sustained | 34.0 kt | 117.8 kt (118) | 2.22x | 2.51x | 102–134 | 114–125 | $5.33 B |
| Over-land 3-second gust | 43.5 kt | 167.8 kt (168) | 2.18x | 2.46x | 144–190 | 162–179 | $5.20 B |

The land \(v_{\text{half}}\) values are not comparable with the published USA values (CLIMADA
default after Sealy & Strobl 2017: 145 kt; Eberenz et al. 2021: 167–173 kt), which are on the
over-water basis.

### The land bases do not fit better at n = 7

A paired comparison of the same seven storms (`basis_comparison` in
`docs/assets/data/calibration_result.json`) finds no significant difference: the land sustained
basis improves 5 of 7 storms (one-sided sign test p = 0.23; bootstrap 90 % interval of the
factor-error difference −0.64 to +0.16), and Isaias alone carries the gain (without it, 2.17x
land vs 2.16x marine). At each basis's best candidate threshold the marine basis fits best
(2.01x in sample), so the storm totals do not discriminate between bases.

Per storm, the land bases lower the four over-modelled Florida storms and lift Isaias
(0.24 → 0.40); Michael (0.26 → 0.21) and Zeta move the wrong way. The 12 unfitted mixed-peril
storms go from a median 47 % of reported loss explained to 38 % (land sustained).

The primary land basis is the over-land sustained wind, chosen on the station validation: it
improves all 24 storms, while the gust chain fails for 8. The gust set ships as the alternative.
The marine set remains the default.

![What the land surface does to Michael's damage](../assets/figures/michael_land_damage.png#only-light){ width="100%" }
![What the land surface does to Michael's damage](../assets/figures/michael_land_damage_dark.png#only-dark){ width="100%" }
*Figure: Michael's damage ratio (loss / TIV, dimensionless) on the marine and over-land sustained
bases, each with its own calibrated curve, and their tile-by-tile ratio
(`plotting.plot_damage_comparison`). Land cover:
ESA WorldCover 2021, CC-BY 4.0.*

The refit absorbs the overall level, so the two damage maps look alike; the land surface changes
the pattern. In Michael's core the land damage ratio is 0.26 to 1.46 times the marine one (5th–95th
percentile, tiles above 5 % damage): coastal and open tiles go up, the forest east of the track
drops to about a quarter. The share of loss within 25 km of open water rises from 75 % to 83 %.
Total loss stays far below the $25 B reported.

![The damage curve on three wind bases](../assets/figures/calibration_land.png#only-light){ width="100%" }
![The damage curve on three wind bases](../assets/figures/calibration_land_dark.png#only-dark){ width="100%" }
*Figure: the three calibrated curves (mean damage ratio, dimensionless, against wind in kt on
each basis) against the Hazus open-terrain wood-frame loss ratio, per-storm modelled/observed
ratios, the \(v_{\text{thresh}}\) sweep (kt), and the share of Michael's modelled loss (%) by distance to open water (km).*

### Hazus cross-check

Hazus damage functions also use the 3-second gust, so the gust-basis curve can be compared with the
Hazus 5.1 wood-frame single-family building loss ratio in open terrain
(`HAZUS_RESIDENTIAL_MDR_BY_GUST_KT`). The fitted curve agrees within 10 % at 70–90 mph, is a factor
of 1.6 lower at 100 mph and 2.5–3 lower at 120–150 mph. A portfolio curve including contents should
sit above a single building class at high wind, not below. A one-parameter cubic sigmoid cannot be
steep in the middle and high at the top, and this shape limit is the most likely reason Michael
stays under-modelled.

## Cost

With a land surface, `max_wind_footprint` takes run time ×1.17 and `max_wind_history` run time
×1.9 relative to the marine run (Michael, 5-minute track, 200,000 sites). The history path takes the running maximum of
wind times coefficient, with one sector lookup per fix and site. Without a land surface the code
path is unchanged and reproduces the marine arrays bit for bit.

## Limitations

- Only the level of the over-land reduction is validated. The spatial and directional pattern is
  untested, because airport stations sit in a narrow roughness band.
- The gust chain is weaker than the sustained chain and worse than the marine baseline for 8 of 24
  storms.
- The modelled over-land inflow angle is about 13° short of the observed direction.
- The built-up crosswalk omits NLCD 21 (developed open space), so US suburbia is probably
  over-roughened, biasing the wind down where exposure is. The table was not changed after
  validation.
- The distance-weighted log-mean roughness is a heuristic substitute for an internal-boundary-layer
  model; it has no memory of the adjusted layer's height. Hazus limits fetch at 20 km and the FPHLM
  adds a separate coastal-transition model; neither is implemented.
- WorldCover 2021 postdates the storms it is applied to, and Michael felled much of the forest the
  map shows.
- No topography.
- Station peaks are biased low by outages and hourly sampling.

See also the [limitations page](limitations.md#hazard).

### What would test the pattern

- **Non-airport mesonets.** State networks (Oklahoma, West Texas, Florida FAWN, New Jersey,
  Delaware DEOS) site anemometers in farmland, woodland edge and suburb.
- **The WeatherFlow coastal hurricane network**, with exposed coastal and built-up sites.
- **FCMP and other portable towers** deployed before landfall, at known heights with documented
  upwind terrain; the only data in which fetch dependence is directly observable.
- **Post-storm damage surveys and remote-sensing damage footprints**, which test the spatial pattern
  at the scale the loss model uses it.

## References

- Harper, B. A., Kepert, J. D., & Ginger, J. D. (2010). *Guidelines for converting between various
  wind averaging periods in tropical cyclone conditions.* WMO/TD-No. 1555, World Meteorological
  Organization.
- FEMA (2022). *Hazus 5.1 Hurricane Model Technical Manual*, section 4.4 and Table 4-13. Section
  numbers on this page are Hazus 5.1's; the [assumptions page](data-centre-assumptions.md) cites
  the Hazus 7.0 manual (2025), whose numbering may differ.
- Mani, B., et al. (2026). Reask Metryc: A Probabilistic Wind Gust Model for Tropical Cyclone Event
  Response with Global Coverage. *Journal of Catastrophe Risk and Resilience*, 4:05,
  [doi:10.63024/wnbk-07j1](https://doi.org/10.63024/wnbk-07j1).
- Powell, M. D., Vickery, P. J., & Reinhold, T. A. (2003). Reduced drag coefficient for high wind
  speeds in tropical cyclones. *Nature*, 422, 279–283.
- Powell, M. D., et al. (2005). State of Florida hurricane loss projection model: atmospheric science
  component. *Journal of Wind Engineering and Industrial Aerodynamics*, 93, 651–674.
- Schmid, H. P., & Oke, T. R. (1990). A model to estimate the source area contributing to turbulent
  exchange in the surface layer over patchy terrain. *Quarterly Journal of the Royal Meteorological
  Society*, 116, 965–988.
- Simiu, E., & Scanlan, R. H. (1996). *Wind Effects on Structures: Fundamentals and Applications to
  Design*, 3rd ed. Wiley.
- Vickery, P. J., Wadhera, D., Powell, M. D., & Chen, Y. (2009). A hurricane boundary layer and wind
  field model for use in engineering applications. *Journal of Applied Meteorology and Climatology*,
  48, 381–405.
- Zhang, J. A., & Uhlhorn, E. W. (2012). Hurricane sea surface inflow angle and an observation-based
  parametric model. *Monthly Weather Review*, 140(11), 3587–3605.
- Zanaga, D., et al. (2022). *ESA WorldCover 10 m 2021 v200.*
  [doi:10.5281/zenodo.7254221](https://doi.org/10.5281/zenodo.7254221).
- Iowa Environmental Mesonet, Iowa State University. *ASOS/AWOS/METAR archive.*
  <https://mesonet.agron.iastate.edu/request/download.phtml>
- NOAA (2017). *Federal Meteorological Handbook No. 1: Surface Weather Observations and Reports*,
  and the *ASOS User's Guide* (1998), for the 2-minute mean and 5-second gust conventions.

## Data attribution

- **Land cover:** © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021)
  processed by the ESA WorldCover consortium, CC-BY 4.0. Cite Zanaga et al. (2022).
- **Station observations:** Iowa Environmental Mesonet ASOS/AWOS archive, Iowa State University.
