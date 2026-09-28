# Data

NatCat reads tracks in the NHC Automated Tropical Cyclone Forecasting (ATCF) format and,
optionally, exposure from CLIMADA's LitPop dataset and land cover for the land surface.

## ATCF best-track archive

NHC publishes one plain-text file per storm, per basin and season:

```
b al 14 2018 .dat
│  │  │  │
│  │  │  └─ season year
│  │  └──── storm number within the basin/season
│  └─────── basin (al = North Atlantic, ep = East Pacific, ...)
└────────── deck: b = best track, a = forecast/model
```

Hurricane Michael (2018), the 14th Atlantic storm of the season, is `bal142018.dat`.

### A-deck and B-deck

*Table: What the two ATCF decks contain and how NatCat uses them; no units.*

| Deck | Content | Rows | Use |
|---|---|---|---|
| A (forecast) | Forecast techniques (`OFCL`, `AVNO`, `EMXI`, `HWRF`, ...) at lead times `TAU` per synoptic time | One per (tech, tau, wind-radius quadrant) | Operational forecast comparison |
| B (best track) | Post-season reanalysis, `TECH == "BEST"` | One per (fix time, wind-radius threshold) | Calibration, regression tests, `load_best_track` |

Both decks repeat each fix once per wind-radius threshold (`RAD` = 34/50/64 kt).
`natcat.data.atcf.read_best_track` keeps the first row per timestamp. `read_a_deck` keeps every
row; `natcat.tracks.extract_past_trajectory` and `extract_future_trajectory` then filter to one
`tech` and de-duplicate on `time` (or `tau`) before interpolation.

### Downloading

```python
from natcat.data import download_archive, download_best_track

path = download_best_track(2018, "al", "14")                  # one storm
paths = download_archive(range(1900, 2021), basin="al")       # stochastic-model fitting set
```

Files go to `<data dir>/raw/` (or `data_dir=` if given). Cached files are not re-downloaded
unless `overwrite=True`. HTTP errors raise `FileNotFoundError` or `RuntimeError` with the URL.

### Data directory

`natcat.data` and `natcat.tracks` read from `NATCAT_DATA_DIR` if set, otherwise
`<repository root>/data`. Raw ATCF files live in `<data dir>/raw/`.

```bash
export NATCAT_DATA_DIR=/path/to/data
```

`load_best_track(2018, "al", "14")` uses `<data dir>/raw/bal142018.dat` if present and downloads
it otherwise.

## Exposure: LitPop via CLIMADA

[CLIMADA](https://climada-python.readthedocs.io)'s LitPop dataset gives gridded asset value
disaggregated from nightlights and population.

```python
from natcat.exposure import load_litpop_exposure

exposure = load_litpop_exposure(country="USA", bounds=(24.0, 31.5, -88.0, -79.0))
```

This needs the `geo` extra (`pip install -e ".[geo]"`). CLIMADA caches the rasters on first
request, typically under `~/climada/data/exposures/litpop/`.

!!! tip "No CLIMADA? Use a synthetic portfolio"
    `natcat.exposure.synthetic_portfolio` generates a random portfolio in a bounding box with no
    extra dependencies. The quickstart and most of the user guide use it.

## Land cover and station winds

The opt-in [land surface](../methodology/land-surface.md) uses two more open datasets. Both are
downloaded on demand and cached under the data directory; neither is needed unless you opt in.

*Table: Open datasets behind the opt-in land surface, where NatCat caches them and their licence;
no units.*

| Dataset | Source | Cache | Licence / attribution |
|---|---|---|---|
| ESA WorldCover 10 m v200 (2021) | Public AWS bucket, read as cloud-optimised GeoTIFF windows by `natcat.hazards.roughness.load_roughness` (needs the `land` extra) | `<data dir>/raw/worldcover/` | CC-BY 4.0: © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium |
| ASOS/AWOS station winds (METAR/SPECI) | Iowa Environmental Mesonet, Iowa State University, read by `natcat.calibration.load_station_peaks` | `<data dir>/raw/station_winds/` | Open; credit the IEM ASOS archive |

`scripts/build_site_coefficients.py` writes the per-sector coefficient grids to
`<data dir>/processed/site_coefficients/`. The whole US Gulf and East coast takes about 500 MB of
WorldCover reads and 8–12 minutes once. A repeat run touches no network, and loading an existing
`.npz` needs neither the network nor `rasterio`.
