# Data model

NatCat passes plain pandas DataFrames between components rather than custom container classes;
this page is the authoritative column reference used throughout the package, notebooks and docs.

## Processed track

One row per time step, sorted by `time`. This is the shape returned by `load_best_track`,
`prepare_track`, and every stochastic-catalog track, and the shape `TropicalCycloneHazard`
expects.

| Column | Dtype | Unit | Notes |
|--------|-------|------|-------|
| `time` | `datetime64[ns]` | | Unique, sorted ascending |
| `latitude` | `float` | deg N | |
| `longitude` | `float` | deg E | |
| `max_wind_speed_kt` | `float` | kt | 1-minute sustained wind |
| `radius_max_wind_nm` | `float` | nm | Filled by `fill_missing_rmw` if missing |
| `min_pressure_mb` | `float`, optional | hPa | |
| `storm_type` | `str`, optional | ATCF `TY` code | e.g. `HU`, `TS`, `EX`; `EX` broadens the filled RMW, `HU` drives the opt-in `truncate_after_hurricane` |
| `translation_speed_kt` | `float` | kt | Storm motion speed; added by `add_translation_velocity` |
| `heading_deg` | `float` | deg, 0=N clockwise | Storm motion direction; added by `add_heading` |
| `storm_id` | `str`, optional | | Present on stochastic-catalog and multi-storm tracks |

!!! note "Edge behavior"
    `translation_speed_kt` and `heading_deg` for the last track point are forward-filled from the
    previous point, since motion at the final fix cannot be computed from a following point. This
    is intentional and documented here rather than treated as missing data.

## Raw best track

`natcat.data.atcf.read_best_track` returns the ATCF B-deck fields before track processing:

`time`, `latitude`, `longitude`, `max_wind_speed_kt`, `radius_max_wind_nm`, `min_pressure_mb`,
`storm_type`, `storm_name`, `basin`, `storm_number`.

B-deck files repeat each fix once per reported wind-radius threshold (`RAD` = 34/50/64 kt).
**`read_best_track` de-duplicates on `time`, keeping the first row per timestamp** &#8212; a
correctness fix over naive parsing, which otherwise produces duplicate x-values that break
downstream interpolation. `radius_max_wind_nm` stays `NaN` (or 0) until `fill_missing_rmw` is
applied by `prepare_track`.

## Portfolio (OED)

`natcat.exposure.Portfolio` is the exposure container the model uses. It holds a DataFrame with
[OED](https://github.com/OasisLMF/ODS_OpenExposureData) column names **verbatim** and exposes typed
numpy arrays, so no component downstream reads a DataFrame column by name. The code tables live in
`natcat/exposure/data/oed_codes.yaml`.

| Column | Dtype | Unit | Notes |
|--------|-------|------|-------|
| `PortNumber`, `AccNumber`, `LocNumber` | `str` | | Together unique; the portfolio key |
| `Latitude` | `float` | deg N | Required, `[-90, 90]`, no NaN |
| `Longitude` | `float` | deg E | Required, `[-180, 180]`, no NaN |
| `OccupancyCode` | `int` | OED | Pooled into a model class. Exact codes win (1050 `RES`, 1100 `COM`, 1150 `IND`, 2306 `DC`, 1000 `UNK`); otherwise by range: 1050&#8211;1099 `RES`, 1100&#8211;1149 and 1200&#8211;1299 `COM`, 1150&#8211;1199 and 2000&#8211;2999 `IND`; anything else `UNK` |
| `ConstructionCode` | `int` | OED | Pooled into `WOOD` (5050), `MASONRY` (5100), `RC` (5150), `STEEL` (5200), `UNK` |
| `BuildingTIV`, `OtherTIV`, `ContentsTIV`, `BITIV` | `float` | currency | Coverages 1, 2, 3, 4. At least one must be present; NaN becomes 0 |
| `LocDed{1,2,3,4,6}*`, `LocDedType{...}*` | `float`, `int` | | Deductible amount and type; type 0 = flat, 2 = % of TIV (type 1, % of loss, is rejected when terms are applied) |
| `LocLimit{1,2,3,4,6}*`, `LocLimitType{...}*` | `float`, `int` | | Limit amount and type; **`0` means unlimited** |
| `BIPOI` | `float` | days | Business-interruption period of indemnity |
| `BIWaitingPeriod` | `float` | days | |
| `LocPerilsCovered` | `str` | OED | Semicolon-separated peril and/or group codes (`WTC;WSS`, `WW1`, `AA1`); groups are expanded by `covers()` |
| `YearBuilt`, `LocCurrency`, ... | | | Any other OED column is carried through and read with `column()` |

Missing optional columns are filled on construction: occupancy `1000`, construction `5000`,
`BIPOI` 365, `BIWaitingPeriod` 0, `LocPerilsCovered` `WTC`, `PortNumber`/`AccNumber` `"1"`,
`LocCurrency` `USD`, and every deductible/limit amount and type `0`.

### Extension columns

OED has no field for data-centre resilience, so natcat adds four, validated like OED columns and
allowed to be blank (the data-centre model then falls back to tier defaults):

| Column | Dtype | Allowed |
|--------|-------|---------|
| `NatCatTier` | `float` | 1, 2, 3, 4 (Uptime Institute) |
| `NatCatOnsitePowerType` | `str` | `none`, `diesel`, `gas_turbine`, `mixed` |
| `NatCatOnsiteCapacityFrac` | `float` | 0&#8211;1 |
| `NatCatFuelHours` | `float` | &#8805; 0 |

### Accessors

`coords` `(N, 2)`, `tiv(coverage)` (`Coverage.ALL` sums coverages 1&#8211;4), `total_tiv`,
`model_class`, `construction_class`, `is_datacentre`, `deductible(coverage)` and `limit(coverage)`
(each returning `(amount, type_code)`), `covers(peril)`, `ext(name, default)`,
`column(name, default)`, `loc_numbers`, `bounds`, `subset(mask)`, `len()`.

### Constructors and the legacy adapter

```python
from natcat.exposure import Portfolio, synthetic_portfolio

Portfolio(oed_frame)                       # an OED frame
Portfolio.from_oed("loc.csv")              # OED CSV, optional account_path
Portfolio.from_records(LocNumber=..., Latitude=...)
Portfolio.from_dataframe(synthetic_portfolio(50))   # legacy frame -> OED
```

`from_dataframe` is the backward-compatibility bridge: a frame that already has `BuildingTIV` is
passed through untouched, otherwise `location_id`/`latitude`/`longitude`/`tiv` are renamed to their
OED equivalents, the free-text `construction` strings are mapped to OED codes
(`Frame`&#8594;5050, `Masonry`&#8594;5100, ...), `OccupancyCode` is set from the `occupancy_code`
argument (default 1000 = Unknown, which routes to the calibrated aggregate fallback curve), and all other
columns are carried through. `to_legacy_frame()` returns the five legacy columns: `tiv` is `BuildingTIV` only,
construction names are canonicalised per class (`Wood`&#8594;`Frame`, `Concrete`&#8594;`RC`, `UNK`&#8594;NaN), and
non-legacy columns are dropped.

## Legacy exposure frame

The plain DataFrame schema used by natcat &lt; 0.2 and still accepted by `LossCalculator`,
`LossSimulator` and the calibration cases.

| Column | Dtype | Unit | Notes |
|--------|-------|------|-------|
| `location_id` | `str`/`int` | | Unique per row |
| `latitude` | `float` | deg N | |
| `longitude` | `float` | deg E | |
| `tiv` | `float` | USD | Total insured value |
| `construction` | `str`, optional | | e.g. `Frame`, `Masonry`; required if no default is set on `WindVulnerability` |

Produced by `natcat.exposure.synthetic_portfolio` or `natcat.exposure.load_litpop_exposure`.

## Loss result

Portfolio columns plus the per-location hazard/vulnerability/loss outputs, produced by
`LossCalculator.compute`:

| Column | Dtype | Unit |
|--------|-------|------|
| *(all portfolio columns)* | | |
| `intensity` | `float` | kt |
| `damage_ratio` | `float` | 0&#8211;1 |
| `loss` | `float` | USD |

`LossCalculator.compute_history` returns the same shape in long format with an added `time`
column, one block of rows per requested timestamp (used for time-evolution figures like the
Hurricane Michael damage-evolution animation).

## Coordinates array

Functions that operate purely on geometry (`max_wind_footprint`, `rankine_vortex`,
`motion_asymmetry`) take/return a coordinates array of shape `(N, 2)`, `float64`, ordered
`[latitude, longitude]` &#8212; not `[longitude, latitude]` as some GIS conventions use.

```python
import numpy as np

coords = np.column_stack([portfolio["latitude"], portfolio["longitude"]])  # (N, 2)
```
