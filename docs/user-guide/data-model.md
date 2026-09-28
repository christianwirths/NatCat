# Data model

NatCat passes pandas DataFrames and one exposure container, `Portfolio`, between components. This
page is the column reference.

## Processed track

One row per time step, sorted by `time`. Returned by `load_best_track`, `prepare_track` and every
stochastic-catalog track; expected by `TropicalCycloneHazard`.

*Table: Columns of a processed track; units per row.*

| Column | Dtype | Unit | Notes |
|---|---|---|---|
| `time` | `datetime64[ns]` | | Unique, ascending |
| `latitude` | `float` | deg N | |
| `longitude` | `float` | deg E | |
| `max_wind_speed_kt` | `float` | kt | 1-minute sustained wind |
| `radius_max_wind_nm` | `float` | nm | Filled by `fill_missing_rmw` if missing |
| `min_pressure_mb` | `float`, optional | hPa | |
| `storm_type` | `str`, optional | ATCF `TY` code | e.g. `HU`, `TS`, `EX`; `EX` scales the RMW by 1.5, `HU` drives the opt-in `truncate_after_hurricane` |
| `translation_speed_kt` | `float` | kt | Added by `add_translation_velocity` |
| `heading_deg` | `float` | deg, 0 = N, clockwise | Added by `add_heading` |
| `storm_id` | `str`, optional | | On stochastic-catalog and multi-storm tracks |

The last point's `translation_speed_kt` and `heading_deg` are forward-filled from the previous
point.

## Raw best track

`natcat.data.atcf.read_best_track` returns the B-deck fields before processing: `time`,
`latitude`, `longitude`, `max_wind_speed_kt`, `radius_max_wind_nm`, `min_pressure_mb`,
`storm_type`, `storm_name`, `basin`, `storm_number`.

It keeps the first row per timestamp, since B-deck files repeat each fix once per wind-radius
threshold and duplicate times break interpolation. `radius_max_wind_nm` stays `NaN` (or 0) until
`prepare_track` applies `fill_missing_rmw`.

## Portfolio (OED)

`natcat.exposure.Portfolio` holds a DataFrame with
[OED](https://github.com/OasisLMF/ODS_OpenExposureData) column names verbatim and exposes typed
numpy arrays, so no downstream component reads a column by name. Code tables live in
`natcat/exposure/data/oed_codes.yaml`.

*Table: OED location columns NatCat reads; units per row, amounts in the location currency.*

| Column | Dtype | Unit | Notes |
|---|---|---|---|
| `PortNumber`, `AccNumber`, `LocNumber` | `str` | | Together unique; the portfolio key |
| `Latitude` | `float` | deg N | Required, `[-90, 90]`, no NaN |
| `Longitude` | `float` | deg E | Required, `[-180, 180]`, no NaN |
| `OccupancyCode` | `int` | OED | Pooled into a model class. Exact codes first (1050 `RES`, 1100 `COM`, 1150 `IND`, 2306 `DC`, 1000 `UNK`), then ranges: 1050–1099 `RES`; 1100–1149 and 1200–1299 `COM`; 1150–1199 and 2000–2999 `IND`; else `UNK` |
| `ConstructionCode` | `int` | OED | Pooled into `WOOD` (5050), `MASONRY` (5100), `RC` (5150), `STEEL` (5200), `UNK` |
| `BuildingTIV`, `OtherTIV`, `ContentsTIV`, `BITIV` | `float` | currency | Coverages 1–4. At least one required; NaN becomes 0 |
| `LocDed{1,2,3,4,6}*`, `LocDedType{...}*` | `float`, `int` | | Deductible amount and type: 0 = flat, 2 = % of TIV (1, % of loss, is rejected when terms are applied) |
| `LocLimit{1,2,3,4,6}*`, `LocLimitType{...}*` | `float`, `int` | | Limit amount and type; `0` means unlimited |
| `BIPOI` | `float` | days | BI period of indemnity |
| `BIWaitingPeriod` | `float` | days | |
| `LocPerilsCovered` | `str` | OED | Semicolon-separated peril or group codes (`WTC;WSS`, `WW1`, `AA1`); `covers()` expands groups |
| `YearBuilt`, `LocCurrency`, ... | | | Any other OED column is carried through; read it with `column()` |

Defaults for missing optional columns: occupancy `1000`, construction `5000`, `BIPOI` 365,
`BIWaitingPeriod` 0, `LocPerilsCovered` `WTC`, `PortNumber`/`AccNumber` `"1"`, `LocCurrency`
`USD`, all deductible and limit amounts and types `0`.

### Extension columns

OED has no data-centre resilience fields, so NatCat adds four. They are validated like OED
columns and may be blank, in which case the data-centre model uses tier defaults.

*Table: NatCat extension columns for data centres; units per row.*

| Column | Dtype | Unit | Allowed |
|---|---|---|---|
| `NatCatTier` | `float` | | 1, 2, 3, 4 (Uptime Institute) |
| `NatCatOnsitePowerType` | `str` | | `none`, `diesel`, `gas_turbine`, `mixed` |
| `NatCatOnsiteCapacityFrac` | `float` | fraction of IT load | 0–1 |
| `NatCatFuelHours` | `float` | h | ≥ 0 |

### Accessors

`data`, `coords` `(N, 2)`, `tiv(coverage)` (`Coverage.ALL` sums coverages 1–4), `total_tiv`,
`model_class`, `construction_class`, `is_datacentre`, `deductible(coverage)` and
`limit(coverage)` (each `(amount, type_code)`), `covers(peril)`, `ext(name, default)`,
`column(name, default)`, `loc_numbers`, `bounds`, `subset(mask)`, `to_frame()`, `len()`.

### Constructors and the legacy adapter

```python
from natcat.exposure import Portfolio, synthetic_portfolio

Portfolio(oed_frame)                                   # an OED frame
Portfolio.from_oed("loc.csv")                          # OED CSV, optional account_path
Portfolio.from_records(LocNumber=..., Latitude=...)
Portfolio.from_dataframe(synthetic_portfolio(50))      # legacy frame -> OED
```

`from_dataframe` bridges the legacy schema:

- a frame that already has `BuildingTIV` passes through unchanged;
- otherwise `location_id`, `latitude`, `longitude`, `tiv` are renamed to their OED equivalents
  and `construction` strings map to OED codes (`Frame` → 5050, `Masonry` → 5100, ...);
- `OccupancyCode` comes from the `occupancy_code` argument (default 1000, Unknown, which routes
  to the calibrated aggregate fallback curve, `wtc.fallback.UNK`);
- other columns are carried through.

`to_legacy_frame()` returns the five legacy columns: `tiv` is `BuildingTIV` only, construction
names are canonicalised per class (`Wood` → `Frame`, `Concrete` → `RC`, `UNK` → NaN), and other
columns are dropped.

## Legacy exposure frame

The plain DataFrame schema of natcat < 0.2, still accepted by `LossCalculator`, `LossSimulator`
and the calibration cases. Produced by `synthetic_portfolio` and `load_litpop_exposure`.

*Table: Columns of the legacy exposure frame; units per row.*

| Column | Dtype | Unit | Notes |
|---|---|---|---|
| `location_id` | `str`/`int` | | Unique per row |
| `latitude` | `float` | deg N | |
| `longitude` | `float` | deg E | |
| `tiv` | `float` | USD | Total insured value |
| `construction` | `str`, optional | | e.g. `Frame`, `Masonry`; required unless `WindVulnerability` has a default type |

## Loss result

`LossCalculator.compute` on a legacy frame returns the portfolio columns plus:

*Table: Columns `LossCalculator.compute` adds to a legacy frame; units per row.*

| Column | Dtype | Unit |
|---|---|---|
| `intensity` | `float` | kt |
| `damage_ratio` | `float` | 0–1 |
| `loss` | `float` | USD |

`LossCalculator.compute_history` returns the same columns in long format with an added `time`
column, one block per timestamp. On a `Portfolio`, `compute` returns a per-coverage `LossResult`
instead; see [Data-centre portfolios](data-centre-portfolio.md) and the
[API reference](../api/loss.md).

## Coordinates array

Geometry functions (`max_wind_footprint`, `rankine_vortex`, `motion_asymmetry`) take a `(N, 2)`
`float64` array ordered `[latitude, longitude]`, not the GIS `[longitude, latitude]`.

```python
import numpy as np

coords = np.column_stack([portfolio["latitude"], portfolio["longitude"]])  # (N, 2)
```
