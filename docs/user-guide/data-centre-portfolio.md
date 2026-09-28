# Data-centre portfolios

Build a data-centre portfolio, run a storm over it, read the per-coverage and downtime results,
apply policy terms and run it through the stochastic simulator. The model behind the numbers is
on the [data-centre methodology page](../methodology/data-centre.md).

A data centre is a [`Portfolio`](data-model.md#portfolio-oed) location with OED occupancy code
`2306` ("IFM: Data Center"). `portfolio.is_datacentre` flags those rows, and the loss engine routes
them to `DataCentreModel`.

## Building one

=== "Synthetic"

    ```python
    from natcat.exposure import synthetic_datacentre_portfolio

    portfolio = synthetic_datacentre_portfolio(
        40, seed=7, bounds=(29.3, 31.2, -87.0, -84.0)     # lat_min, lat_max, lon_min, lon_max
    )
    ```

    Sites are sampled on land inside `bounds`. Every TIV derives from the site's IT capacity (log-normal,
    median 10 MW) through placeholder rates per MW: 4.0 M USD building, 6.0 M USD contents,
    1.5 M USD annualised BI. Half of the `NatCatOnsiteCapacityFrac` / `NatCatFuelHours` values are
    left blank to exercise the tier defaults.

=== "OpenStreetMap"

    ```python
    from natcat.exposure import osm_datacentre_portfolio

    portfolio = osm_datacentre_portfolio(bounds=(29.3, 31.2, -87.0, -84.0), seed=7)
    ```

    Site locations (`telecommunication=data_center`) come from the Overpass API, cached under
    `<data dir>/raw/osm/`, with the synthetic value model on top. `load_osm_datacentres()` returns
    the raw frame if you want to attach your own values. Location data © OpenStreetMap
    contributors, ODbL.

=== "OED CSV"

    ```python
    from natcat.exposure import Portfolio

    portfolio = Portfolio.from_oed("locations.csv")      # optional account_path=...
    ```

    Set `OccupancyCode = 2306`, give `BuildingTIV`, `ContentsTIV` and `BITIV` (annualised), and add
    whichever NatCat extension columns you have:

    ```csv
    PortNumber,AccNumber,LocNumber,Latitude,Longitude,OccupancyCode,ConstructionCode,BuildingTIV,OtherTIV,ContentsTIV,BITIV,BIPOI,BIWaitingPeriod,NatCatTier,NatCatOnsitePowerType,NatCatOnsiteCapacityFrac,NatCatFuelHours
    1,1,DC0001,30.15,-85.66,2306,5150,40000000,0,60000000,15000000,365,2,3,diesel,1.0,48
    1,1,DC0002,30.44,-86.60,2306,5200,24000000,9000000,36000000,9000000,180,0,,,,
    ```

    Blank extension columns are filled per column from the
    [tier defaults](../methodology/data-centre.md#tier-defaults); `DC0002` gets the `unknown` row
    (diesel, \(c_0\) 0.90, 36 h). `OtherTIV` is always M&E yard value, reported on coverage 2. With
    `other_is_mande` on (the default), a non-zero `OtherTIV` means `BuildingTIV` is the shell alone.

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
    datacentre=DataCentreModel(library),
)
result = engine.compute(TropicalCycloneHazard(track), portfolio, event_id="AL142018")
```

Without `datacentre=`, data centres get building and contents damage from the library curves and
no business interruption.

```python
result.by_coverage()
#    coverage      name           tiv     ground_up         gross
# 0         1  Building  2.194320e+09  2.541087e+08  2.541087e+08
# 1         2     Other  0.000000e+00  0.000000e+00  0.000000e+00
# 2         3  Contents  3.291480e+09  4.407853e+08  4.407853e+08
# 3         4        BI  8.228700e+08  5.906926e+07  5.906926e+07

result.ground_up, result.gross            # portfolio totals
result.by_model_class()                   # one row per RES/COM/IND/DC/UNK
result.library_version                    # '2026.09.2'
```

Coverage 2 is zero here because the synthetic portfolio has no `OtherTIV`: the M&E yard is split
out of `BuildingTIV` and its loss is reported on coverage 1.

![Downtime per site and loss by coverage for Hurricane Michael on the synthetic data-centre portfolio](../assets/figures/dc_michael.png#only-light){ width="100%" }
![Downtime per site and loss by coverage for Hurricane Michael on the synthetic data-centre portfolio](../assets/figures/dc_michael_dark.png#only-dark){ width="100%" }
*Figure: a, BI days per site against peak marine 1-min sustained wind (kt), by Uptime tier; b,
ground-up loss per OED coverage (million USD) of Hurricane Michael on the 40-site portfolio above.*

`result.locations` holds one row per location: `LocNumber`, `intensity_WTC`, `gu_1`..`gu_4`,
`gross_1`..`gross_4` and `bi_days` (modelled downtime, NaN on non-data-centre rows). `bi_days` is
capped by `BIPOI` and reduced by `BIWaitingPeriod`.

```python
result.locations.nlargest(5, "bi_days")[["LocNumber", "intensity_WTC", "bi_days", "gu_4"]]
```

For the durations behind `bi_days`, call the model directly:

```python
model = DataCentreModel(library)
wind = result.locations["intensity_WTC"].to_numpy()
damage = model.components(wind, portfolio)             # data-centre rows by default
model.downtime(damage, wind, portfolio).to_frame()
#    t_grid  t_fuel  t_env  t_me  t_it  s_me  bi_days
model.describe()                                       # parameters in use, with sources
```

## Policy terms

The engine applies OED location terms whenever the portfolio carries any; see
[Financial terms](financial-terms.md).

```python
from natcat.exposure import Portfolio
from natcat.financial import terms_waterfall

frame = portfolio.to_frame()
frame["LocDed1Building"] = 0.02          # 2 % of building TIV
frame["LocDedType1Building"] = 2         # OED type 2 = fraction of TIV
frame["LocLimit6All"] = 25_000_000.0     # site limit, all coverages
insured = Portfolio(frame)

result = engine.compute(TropicalCycloneHazard(track), insured, event_id="AL142018")
ground_up = {c: result.locations[f"gu_{c}"].to_numpy() for c in (1, 2, 3, 4)}
terms_waterfall(ground_up, insured)      # ground_up -> after_deductible -> after_limit -> gross
```

`LossEngine(..., apply_terms=False)` keeps gross equal to ground-up.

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

Each location draws one uniform per event, shared by all its coverages and components, so a site's
building, contents and yard move together while sites stay independent
([details](../methodology/curve-library.md#secondary-uncertainty)). Repeated calls advance the
engine's generator; pass `rng=` to `compute` to control it. The default `uncertainty=None` is
deterministic.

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

`SimulationResults` keeps per-event totals only. Per-location, per-coverage rows stream to the
sink, one Parquet row group per event, so memory does not grow with the event count. The sink is
optional and needs `pyarrow` (`pip install "natcat[elt]"`). EP curves from
[`ExceedanceProbability`](financial-metrics.md) are built on gross loss.

[Notebook 05](../notebooks/05_data_centre_portfolio.ipynb) runs Hurricane Michael over a 40-site
synthetic portfolio end to end, with a BI-days map, a terms comparison and a 100-draw uncertainty
histogram.

!!! warning "Placeholder values"
    The synthetic value model, the `value_split` fractions and the tier modifier are placeholders,
    and the M&E and IT curves are low-confidence. Compare data-centre portfolios with each other
    rather than reading absolute numbers off them.
