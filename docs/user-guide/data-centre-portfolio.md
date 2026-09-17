# Data-centre portfolios

How to build a data-centre portfolio, run a storm over it, read the per-coverage and downtime
results, apply policy terms and take it through the stochastic simulator. The modelling behind the
numbers is on the [data-centre methodology page](../methodology/data-centre.md); this page is the
mechanics.

A data centre is simply a [`Portfolio`](data-model.md#portfolio-oed) location with OED occupancy
code **2306** ("IFM: Data Center"). Nothing else marks it: `portfolio.is_datacentre` is
`model_class == "DC"`, and the [loss engine](#single-event-loss) routes exactly those rows to
`DataCentreModel`.

## Building one

=== "Synthetic"

    ```python
    from natcat.exposure import synthetic_datacentre_portfolio

    portfolio = synthetic_datacentre_portfolio(
        40, seed=7, bounds=(29.3, 31.2, -87.0, -84.0)     # lat_min, lat_max, lon_min, lon_max
    )
    portfolio.to_frame().head()
    ```

    Sites are rejection-sampled onto land inside `bounds`. Every TIV derives from one driver, the
    site's IT capacity in MW (log-normal, median 10 MW), through **placeholder** rates: 4.0 M
    USD/MW building, 6.0 M USD/MW contents, 1.5 M USD/MW annualised BI. Half of the
    `NatCatOnsiteCapacityFrac` / `NatCatFuelHours` values are deliberately left blank, as a real
    submission would be, so the tier-default path is exercised.

=== "OpenStreetMap"

    ```python
    from natcat.exposure import osm_datacentre_portfolio

    portfolio = osm_datacentre_portfolio(bounds=(29.3, 31.2, -87.0, -84.0), seed=7)
    ```

    Real geometry (`telecommunication=data_center`) from the Overpass API, cached under
    `<data dir>/raw/osm/`, with the same synthetic value model on top — OSM carries no insured
    values. Location data © OpenStreetMap contributors, ODbL. `load_osm_datacentres()` returns the
    raw frame if you want to attach your own values.

=== "OED CSV"

    ```python
    from natcat.exposure import Portfolio

    portfolio = Portfolio.from_oed("locations.csv")      # optional account_path=...
    ```

    An ordinary OED location file. Set `OccupancyCode = 2306` on the data-centre rows, give them
    `BuildingTIV`, `ContentsTIV` and `BITIV` (annualised), and add whichever of the four NatCat
    extension columns you have:

    ```csv
    PortNumber,AccNumber,LocNumber,Latitude,Longitude,OccupancyCode,ConstructionCode,BuildingTIV,OtherTIV,ContentsTIV,BITIV,BIPOI,BIWaitingPeriod,NatCatTier,NatCatOnsitePowerType,NatCatOnsiteCapacityFrac,NatCatFuelHours
    1,1,DC0001,30.15,-85.66,2306,5150,40000000,0,60000000,15000000,365,2,3,diesel,1.0,48
    1,1,DC0002,30.44,-86.60,2306,5200,24000000,9000000,36000000,9000000,180,0,,,,
    ```

    Blank extension columns are filled from the
    [tier defaults](../methodology/data-centre.md#tier-defaults), per column and per location —
    `DC0002` above gets the `unknown` row (diesel, \(c_0\) 0.90, 36 h) because its tier is blank
    too. `OtherTIV` is always read as **M&E yard** value and its loss always lands on coverage 2;
    with the `other_is_mande` convention on (the default), a non-zero `OtherTIV` also means
    `DC0002`'s `BuildingTIV` is the shell alone rather than shell plus plant.

## Single-event loss

```python
from natcat.hazards import TropicalCycloneHazard
from natcat.loss import LossEngine
from natcat.tracks import load_best_track
from natcat.vulnerability import CurveLibrary, DataCentreModel, LibraryVulnerability

track = load_best_track(2018, "al", "14")                      # Hurricane Michael
library = CurveLibrary.load()
engine = LossEngine(
    LibraryVulnerability(library),
    datacentre=DataCentreModel(library),                       # omit and DCs run as ordinary buildings
)
result = engine.compute(TropicalCycloneHazard(track), portfolio, event_id="AL142018")
```

`LossEngine` asks the hazard for a footprint over `portfolio.coords`, routes `is_datacentre` rows
to `DataCentreModel` and the rest to the curve library, applies the location terms and returns a
`LossResult`. Pass `datacentre=None` and data centres still get building and contents damage from
the library curves — but no business interruption at all, because BI is the data-centre model's
job.

### Reading the result

```python
result.by_coverage()
#    coverage      name           tiv     ground_up         gross
# 0         1  Building  2.194320e+09  3.287711e+08  3.287711e+08
# 1         2     Other  0.000000e+00  0.000000e+00  0.000000e+00
# 2         3  Contents  3.291480e+09  5.871634e+08  5.871634e+08
# 3         4        BI  8.228700e+08  7.940432e+07  7.940432e+07

result.ground_up, result.gross            # portfolio totals
result.by_model_class()                   # one row per RES/COM/IND/DC/UNK
result.library_version                    # '2026.09.2' -- which curves produced this
```

Coverage 2 is zero above because the synthetic generator reports a single `BuildingTIV`: with no
`OtherTIV` the M&E yard is split *out of* the building value and its loss is reported under
coverage 1. Feed a portfolio that states `OtherTIV` and the yard loss appears on coverage 2
instead.

`result.locations` is the per-location frame — `LocNumber`, `intensity_WTC`, `gu_1..gu_4`,
`gross_1..gross_4` — plus **`bi_days`**, the modelled downtime, whenever a data-centre model is configured (NaN on non-data-centre rows)
(`NaN` on non-data-centre rows):

```python
result.locations.nlargest(5, "bi_days")[["LocNumber", "intensity_WTC", "bi_days", "gu_4"]]
```

`bi_days` is the integral of lost availability over each location's indemnity window, so it is
capped by `BIPOI` and reduced by `BIWaitingPeriod`. For the detail behind it — grid outage, fuel
autonomy, the three restoration times — call the model directly:

```python
model = DataCentreModel(library)
damage = model.components(intensity_kt, portfolio, portfolio.is_datacentre)
model.downtime(damage, intensity_kt, portfolio, portfolio.is_datacentre).to_frame()
#    t_grid  t_fuel  t_env  t_me  t_it  s_me  bi_days
model.describe()          # every parameter in use, with source and notes
```

## Policy terms

Ground-up becomes gross through the OED location terms; see
[Financial terms](financial-terms.md) for the full waterfall.

```python
import numpy as np
from natcat.financial import terms_waterfall

frame = portfolio.to_frame()
frame["LocDed1Building"] = 0.02          # 2 % of the building TIV
frame["LocDedType1Building"] = 2         # OED type 2 = percent of TIV
frame["LocLimit6All"] = 25_000_000.0     # site limit, all coverages
insured = Portfolio(frame)

result = engine.compute(TropicalCycloneHazard(track), insured, event_id="AL142018")
result.by_coverage()[["coverage", "ground_up", "gross"]]

ground_up = {c: result.locations[f"gu_{c}"].to_numpy() for c in (1, 2, 3, 4)}
terms_waterfall(ground_up, insured)      # ground_up -> after_deductible -> after_limit -> gross
```

The engine applies terms automatically when the portfolio carries any (`has_terms`); build it with
`LossEngine(..., apply_terms=False)` to keep gross equal to ground-up.

## Secondary uncertainty

```python
from natcat.vulnerability import UncertaintyConfig

engine = LossEngine(
    LibraryVulnerability(library),
    datacentre=DataCentreModel(library),
    uncertainty=UncertaintyConfig(seed=11),
)
result = engine.compute(TropicalCycloneHazard(track), portfolio)   # one draw
```

One uniform per location per event is drawn and shared across every coverage and component of that
location, so a site's building, contents and M&E yard move together while sites stay independent
([details](../methodology/curve-library.md#secondary-uncertainty)). Repeat calls advance the
engine's generator, so a loop over `engine.compute(...)` gives a distribution of portfolio losses;
pass `rng=` to control it yourself. The default, `uncertainty=None`, is deterministic.

## Stochastic run with an event loss table

```python
from natcat.loss import LossSimulator, ParquetELTSink, read_elt
from natcat.stochastic import SyntheticTCCatalog

catalog = SyntheticTCCatalog(seed=42).fit("data/raw")

with ParquetELTSink("elt.parquet") as sink:
    results = LossSimulator(
        catalog, portfolio, LibraryVulnerability(library),
        datacentre=DataCentreModel(library),
        uncertainty=UncertaintyConfig(seed=11),
        sink=sink,
        seed=42,
    ).run(n_years=500)

results.aal, results.aal_ground_up
results.events.head()            # year, storm_id, ground_up, gross, loss (alias of gross)

elt = read_elt("elt.parquet")    # year, storm_id, event_id, LocNumber, coverage, ground_up, gross
elt.groupby("coverage")["gross"].sum()
```

`SimulationResults` keeps per-event **totals** only; the per-location, per-coverage detail is
streamed to the sink one Parquet row group per event, so memory does not grow with the number of
events. The sink is optional (`sink=None`, the default, keeps nothing) and needs `pyarrow`:
`pip install "natcat[elt]"`. Feed the annual losses to
[`ExceedanceProbability`](financial-metrics.md) as usual — the EP curves are built on **gross**
loss.

## Worked example

[Notebook 05 — Data-centre portfolio](../notebooks/05_data_centre_portfolio.ipynb) runs Hurricane
Michael over a 40-site synthetic portfolio end to end: provenance print, per-coverage totals, a
BI-days map, a terms comparison and a 100-draw uncertainty histogram.

!!! warning "Placeholder values"
    The synthetic value model, the `value_split` fractions and the tier modifier are placeholders,
    and the M&E and IT curves are low-confidence. Compare data-centre portfolios with each other
    rather than reading absolute numbers off them; see
    [Limitations](../methodology/limitations.md).
