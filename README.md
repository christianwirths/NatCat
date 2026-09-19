<p align="center">
  <img src="docs/assets/figures/pipeline_overview.svg" alt="NatCat modelling chain" width="100%">
</p>

<h1 align="center">NatCat</h1>

<p align="center">
  <em>An open tropical-cyclone catastrophe-modelling framework: from storm track to loss, and from
  a century of historical tracks to a stochastic event set with exceedance-probability curves.</em>
</p>

<p align="center">
  <a href="https://github.com/christianwirths/NatCat/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/christianwirths/NatCat/actions/workflows/ci.yml/badge.svg?branch=dev%2Frefactor-v1"></a>
  <a href="https://christianwirths.github.io/NatCat/"><img alt="Docs" src="https://img.shields.io/badge/docs-mkdocs--material-1E3A8A"></a>
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-2563EB">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-059669"></a>
</p>

---

NatCat implements the standard catastrophe-model chain used in (re)insurance for the tropical
cyclone (TC) peril:

| Component | What it does | Module |
|---|---|---|
| **Data** | Reads NHC ATCF best-track (B-deck) and forecast (A-deck) files, downloads the archive on demand | `natcat.data` |
| **Tracks** | De-duplicates fixes, fills missing radius of maximum wind, interpolates to a fine time step, derives translation speed and heading | `natcat.tracks` |
| **Hazard** | Vectorised parametric wind field (modified Rankine vortex with motion asymmetry, fitted to observed NHC wind radii) giving maximum sustained wind at every location, plus an opt-in land surface (roughness and gust conversion by wind sector) | `natcat.hazards` |
| **Vulnerability** | Calibrated Emanuel (2011) aggregate damage function, a versioned YAML curve library with per-entry provenance (Hazus-derived curves by occupancy, modifiers, beta secondary uncertainty), a three-component data-centre model with explicit downtime, and the original sigmoid curves | `natcat.vulnerability` |
| **Exposure** | OED-native `Portfolio` (occupancy and construction codes, four coverages, policy terms), data-centre portfolios (synthetic or OpenStreetMap), legacy synthetic portfolios, LitPop via CLIMADA | `natcat.exposure` |
| **Loss** | Per-coverage ground-up and gross loss engine, time-evolving loss, multi-year simulation with a streaming event loss table | `natcat.loss` |
| **Stochastic** | Empirical Markov track generator calibrated on 1900–2020 Atlantic best tracks | `natcat.stochastic` |
| **Financial** | Location deductibles and limits (ground-up → gross), AEP/OEP curves with a generalized-Pareto tail, return periods, average annual loss | `natcat.financial` |
| **Plotting** | Publication-quality maps, curves and animations in a consistent house style | `natcat.plotting` |

Full documentation, methodology and API reference: **https://christianwirths.github.io/NatCat/**

## Installation

```bash
git clone https://github.com/christianwirths/NatCat.git
cd NatCat
conda env create -f environment.yml   # creates the "NatCat" env and installs natcat in editable mode
conda activate NatCat
```

Or into an existing environment:

```bash
pip install -e .            # core: numpy, pandas, scipy, matplotlib, scikit-learn, ...
pip install -e ".[geo]"     # + cartopy (maps) and climada (LitPop exposure)
pip install -e ".[land]"    # + rasterio (land-surface roughness from ESA WorldCover)
pip install -e ".[dev,docs]"
```

Track data is downloaded from the NHC archive on first use into `data/raw/` (override with the
`NATCAT_DATA_DIR` environment variable).

## Quickstart: Hurricane Michael (2018)

```python
from natcat import (
    EmanuelVulnerability, LossCalculator, TropicalCycloneHazard,
    load_best_track, synthetic_portfolio, plotting,
)

track = load_best_track(2018, "al", "14")                      # NHC id AL142018, 5-minute track
portfolio = synthetic_portfolio(n=2000, bounds=(29.0, 31.0, -86.5, -84.5), seed=1)

calc = LossCalculator(TropicalCycloneHazard(track), EmanuelVulnerability.calibrated())
result = calc.compute(portfolio)                               # adds intensity, damage_ratio, loss
print(f"Ground-up loss: ${calc.total_loss/1e6:,.1f} M")

plotting.plot_footprint(result, extent=(-89, -79, 24.3, 33.2), portfolio=portfolio, track=track)
```

<p align="center">
  <img src="docs/assets/figures/michael_footprint.png" alt="Modelled damage ratio for Hurricane Michael on LitPop exposure" width="72%">
</p>

The same pipeline evaluated at successive time steps gives the damage evolution as the storm
crosses the portfolio. The see-through bands are the wind field at that moment; the damage
underneath accumulates from its running maximum:

<p align="center">
  <img src="docs/assets/animations/michael_damage_evolution.gif" alt="Damage evolution of Hurricane Michael" width="72%">
</p>

## Stochastic event set and risk metrics

```python
from natcat import SyntheticTCCatalog, LossSimulator, ExceedanceProbability, load_litpop_exposure

catalog = SyntheticTCCatalog(seed=42).fit("data/raw")          # 1,495 historical Atlantic tracks
portfolio = load_litpop_exposure("USA", bounds=(24.5, 32.0, -87.6, -80.0))

vulnerability = EmanuelVulnerability.calibrated()              # fitted to 7 wind-driven US landfalls
results = LossSimulator(catalog, portfolio, vulnerability, seed=42).run(n_years=1000)
ep = ExceedanceProbability.from_simulation(results)

print(f"AAL: ${results.aal/1e9:.2f} B")
print("1-in-100 AEP:", ep.loss_at_return_period(100, kind="aep"))
plotting.plot_ep_curve(ep)
```

<table align="center">
  <tr>
    <td><img src="docs/assets/figures/synthetic_tracks.png" alt="Historical vs synthetic tracks"></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/assets/figures/ep_curves.png" alt="AEP and OEP curves" width="80%"></td>
  </tr>
</table>

Reference run on the Florida / Gulf-coast LitPop portfolio above (12,201 locations, total insured value $5.1 T; 1,000 simulated years, seed 42):

| Metric | Value |
|---|---|
| Average annual loss (AAL) | $7.0 B |
| 1-in-10 AEP loss | $14 B |
| 1-in-50 AEP loss | $72 B |
| 1-in-100 AEP loss | $118 B |
| 1-in-250 AEP loss | $215 B |

These are ground-up losses from a research model whose wind field is fitted to observed wind radii
and whose damage function is fitted to seven storm loss totals &#8212; not from a validated one. See
the documentation's [limitations page](docs/methodology/limitations.md) before reading anything into
the numbers.

### Data centres and OED portfolios

Exposure can be an OED portfolio — occupancy and construction codes, four coverages, location
deductibles and limits. Occupancy `2306` (data centre) is modelled as a hardened envelope, an
outdoor mechanical/electrical yard and IT contents that follow the envelope, with business
interruption from an explicit downtime model (grid outage, fuel autonomy, restoration):

```python
from natcat.exposure import Portfolio, synthetic_datacentre_portfolio   # or Portfolio.from_oed("loc.csv")
from natcat.loss import LossEngine
from natcat.vulnerability import CurveLibrary, DataCentreModel, LibraryVulnerability

library = CurveLibrary.load()                                  # versioned YAML, provenance per curve
portfolio = synthetic_datacentre_portfolio(40, seed=7, bounds=(29.3, 31.2, -87.0, -84.0))

engine = LossEngine(LibraryVulnerability(library), datacentre=DataCentreModel(library))
result = engine.compute(TropicalCycloneHazard(track), portfolio, event_id="AL142018")

print(result.by_coverage())          # Building / Other / Contents / BI, ground-up and gross
print(result.locations["bi_days"].describe())     # modelled downtime per site
```

The value splits and two of the three data-centre curves are placeholders or low confidence —
see [Data-centre model](docs/methodology/data-centre.md),
[Data-centre assumptions](docs/methodology/data-centre-assumptions.md) and
[notebook 05](notebooks/05_data_centre_portfolio.ipynb).

### Land-surface effects (opt-in)

The hazard paints an over-water wind. Real surface winds over land depend on the land cover of the
few kilometres upwind, and therefore on the wind direction. `natcat.hazards.land_surface` builds a
per-location, per-sector **site coefficient** (over-water 1-minute sustained → over-land 1-minute
sustained) and **gust coefficient** (→ 3-second gust) from ESA WorldCover 10 m land cover and
published boundary-layer physics — the roughness-change relation of Simiu & Scanlan, the turbulence
intensities and peak factors of Harper et al. (2010), the 3 km upwind fetch of the Florida Public
Hurricane Loss Model. Nothing in it is fitted to losses; it is validated against 3,570 station-storm
peak winds from 24 US landfalls, where it cuts the sustained-wind RMSE from 8.3 to 4.1 m/s and the
bias from +6.7 to +1.8 m/s, for every one of the 24 storms.

**What that validates is the level of the reduction, not its pattern.** On the same stations a
single flat factor on the marine wind does as well or better — 0.596 fitted by least squares gives
3.5 m/s, a round unfitted 0.70 gives 4.0 — so the result to claim is that published physics with
*zero* fitted parameters lands where one fitted parameter would. Airport anemometers all sit in the
same narrow band of roughness, so these data have almost no power to test the spatial and
directional pattern, which is the whole point of the layer: taking the direction dependence out
costs 0.02 m/s and taking the site-to-site pattern out 0.06 m/s. The pattern rests on the physics
and is, for now, unvalidated.

```python
from natcat import SiteCoefficients, TropicalCycloneHazard, EmanuelVulnerability

land = SiteCoefficients.load("data/processed/site_coefficients/all_esa_worldcover_s8_f3_built_up_r0.002_t150.npz")
hazard = TropicalCycloneHazard(track, land_surface=land)          # over-land 1-min sustained wind
vulnerability = EmanuelVulnerability.for_hazard(hazard)           # the curve fitted on that wind
```

<p align="center">
  <img src="docs/assets/figures/michael_land_surface.png" alt="Hurricane Michael on the marine, over-land sustained and over-land gust wind bases" width="100%">
</p>

The damage maps on the two bases look alike, because each basis has its own calibrated curve and the
refit absorbs the overall level. The land surface shows in the ratio between them: coastal and open
tiles take more damage, forested ones down to a quarter.

<p align="center">
  <img src="docs/assets/figures/michael_land_damage.png" alt="Hurricane Michael damage ratio on the default and the over-land wind, and their ratio" width="100%">
</p>

**It is off by default**, so nothing else in this README changes: the marine basis stays the package
default in this release and the land surface is an explicit opt-in that needs a coefficient grid
built once (`scripts/build_site_coefficients.py`, `pip install -e ".[land]"`). Its gust chain is the
weaker half — worse than the marine baseline for 8 of the 24 storms — and the over-land inflow angle
comes out about 13° short. The land-basis damage curves fit the seven calibration storms nominally
better (2.22x and 2.18x against 2.43x), but at seven storms that is not a result: the paired sign
test gives p = 0.23 and one storm, Isaias, carries the whole gain. See [Land surface](docs/methodology/land-surface.md). Land cover: © ESA
WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021), CC-BY 4.0; station
winds: Iowa Environmental Mesonet ASOS/AWOS archive.

## Calibration

`natcat.calibration` calibrates the model in **two independent steps**, each against observations of
the thing being fitted.

**Step 1 &#8212; the wind field, against wind observations.** The modified-Rankine decay exponent
and the motion-asymmetry factor are fitted to 5,254 observed NHC 34/50/64 kt quadrant wind radii
from 131 Atlantic hurricanes (2004&#8211;2020), never to losses. Observed radii imply a decay that
steepens with intensity &#8212; a median exponent of 0.45 at Category 1 rising to 0.68 at
Category 5 &#8212; so the default is a relation, `n = 0.55 + 0.27 (v - 100)/100`, rather than one
number. Typical factor error 1.54x in sample and 1.55x under 4-fold cross-validation with whole
storms held out. A single exponent of 0.5 (natcat 0.1) is unbiased at Category 1 but makes a
Category 5 wind field 1.9x too wide, which is why the old footprints spread faint damage across
whole regions.

```python
from natcat.calibration import fit_wind_field, load_wind_radii

fit = fit_wind_field(load_wind_radii("data/raw"))   # 4-fold CV by storm
print(fit.summary())
```

<p align="center">
  <img src="docs/assets/figures/wind_field_fit.png" alt="Implied decay exponent and wind-radius bias, natcat 0.1 vs 0.2" width="86%">
</p>

**Step 2 &#8212; the damage function, against losses.** On top of that wind field,
`EmanuelVulnerability` (the Emanuel 2011 cubic sigmoid) is fitted with a **single free parameter**:
the half-damage wind speed, on the seven storms of the bundled table whose NHC-reported damage is
wind-driven. The threshold stays at the literature 50 kt. The fit returns 163 kt, inside the
published range for the USA (Emanuel 2011: 145 kt; Eberenz et al. 2021 on LitPop: 167&#8211;173 kt)
and inside its own bootstrap interval of 139&#8211;188 kt. Typical factor error 2.43x in sample,
2.83x leave-one-out.

```python
from natcat.calibration import Calibrator, prepare_inputs, cases_from_inputs, load_observed_losses, normalise_losses
from natcat.vulnerability import EmanuelVulnerability

observed = normalise_losses(load_observed_losses(), reference_year=2018)   # GDP-normalised by default
inputs = prepare_inputs(observed)                  # track + regional exposure per storm, once
cases = cases_from_inputs(inputs)                  # footprints at the fitted wind field
wind_cases = [c for c in cases if c.meta["damage_driver"] == "wind"]
print(Calibrator(wind_cases, EmanuelVulnerability(), param_names=["v_half_kt"]).fit(seed=0).summary())
```

<p align="center">
  <img src="docs/assets/figures/calibration_scatter.png" alt="Modelled vs observed storm loss, before and after calibration" width="72%">
</p>

Candidly: this fits storm totals **worse** than natcat 0.1 did. The old five-parameter logistic,
not even refitted, scores 1.90x on these seven storms against 2.43x for the shipped curve. natcat
0.1 achieved that by fitting the wind field and the damage curve to the same storm totals, and
totals cannot say *where* loss sits &#8212; a wind field twice too wide and a curve capped at 53 %
damage cancelled out. The trade is one fitted parameter instead of seven, a published functional
form landing in the published range, out-of-sample validation on both steps, and a spatial damage
pattern that is defensible.

See [Calibration](docs/user-guide/calibration.md)
and [Calibration methodology](docs/methodology/calibration.md) &#8212; including a frank list of
caveats around the bundled loss data &#8212; before using a calibrated
model for anything beyond exploration.

## Example notebooks

| Notebook | Content |
|---|---|
| [`01_single_event_loss`](notebooks/01_single_event_loss.ipynb) | Best track to portfolio loss, footprint map, time-evolving damage, the opt-in land surface |
| [`02_stochastic_event_set`](notebooks/02_stochastic_event_set.ipynb) | Genesis sampling, Markov track walk, historical vs synthetic comparison |
| [`03_portfolio_risk_metrics`](notebooks/03_portfolio_risk_metrics.ipynb) | Multi-year simulation, AAL, AEP/OEP, return periods, layer pricing |
| [`04_calibration`](notebooks/04_calibration.ipynb) | Observed losses, cases, fitting the damage function, applying it to Hurricane Michael |
| [`05_data_centre_portfolio`](notebooks/05_data_centre_portfolio.ipynb) | OED data-centre portfolio, curve provenance, per-coverage loss, BI days, policy terms, secondary uncertainty |

## Repository layout

```
natcat/        the package (see table above)
tests/         pytest suite, runs offline (data-dependent tests skip on a clean clone)
docs/          MkDocs Material site: user guide, methodology, API reference
notebooks/     executed example notebooks
scripts/       make_figures.py regenerates every figure in docs/assets
legacy/        first-generation A-deck forecast notebooks and modules (unmaintained)
```

## Development

```bash
pytest -q                 # tests
ruff check natcat tests   # lint
mkdocs serve              # docs at http://127.0.0.1:8000
python scripts/make_figures.py --quick   # regenerate figures (200-year simulation)
```

## Roadmap

- Intensity-conditioned radius of maximum wind in the stochastic model (currently an unconstrained
  random walk, which makes the loss tail too heavy)
- Validate the land surface's spatial and directional *pattern* — non-airport mesonets, the
  WeatherFlow coastal network, FCMP towers, post-storm damage footprints. Today only its level is
  validated ([land surface](docs/methodology/land-surface.md))
- Make the land surface the default: it is the better-validated wind, though the seven storm totals
  cannot tell the two bases apart, and the marine basis ships as the default in this release
- A damage curve with more shape: the one-parameter cubic sigmoid sits a factor 1.6 below the Hazus
  residential curve at 100 mph gusts and 2.5-3 below at 120-150 mph, and Michael stays
  under-modelled
- A storm-size predictor: intensity and RMW alone leave a factor of 1.54 scatter on observed wind
  radii
- OED-native calibration cases: the curve library's per-occupancy curves are transferred Hazus
  analogues, not fitted against claims
- Storm-surge sub-peril; East Pacific and West Pacific basins
- Reinsurance structures (excess-of-loss layers, quota share) on top of the event loss table
- Data centres: a cooling/make-up-water term, generator and transfer-switch reliability, and a
  ring-of-points grid-outage estimate

## References

- Holland, G. J. (1980). An analytic model of the wind and pressure profiles in hurricanes. *Mon. Wea. Rev.*
- Vickery, P. J., Skerlj, P. F., & Twisdale, L. A. (2000). Simulation of hurricane risk in the U.S. using empirical track model. *J. Struct. Eng.*
- Emanuel, K., Ravela, S., Vivant, E., & Risi, C. (2006). A statistical deterministic approach to hurricane risk assessment. *Bull. Amer. Meteor. Soc.*
- Coles, S. (2001). *An Introduction to Statistical Modeling of Extreme Values.* Springer.
- Eberenz, S., Stocker, D., Röösli, T., & Bresch, D. N. (2020). Asset exposure data for global physical risk assessment (LitPop). *Earth Syst. Sci. Data.*
- NHC/JTWC Automated Tropical Cyclone Forecasting (ATCF) best-track data: https://ftp.nhc.noaa.gov/atcf/

## License

MIT. Copyright (c) 2026 Christian Wirths.
