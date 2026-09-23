<p align="center">
  <img src="docs/assets/figures/pipeline_overview.svg" alt="NatCat modelling chain" width="100%">
</p>

<h1 align="center">NatCat</h1>

<p align="center">
  <em>An open tropical-cyclone catastrophe model: from storm track to loss, and from a century of
  historical tracks to a stochastic event set with exceedance-probability curves.</em>
</p>

<p align="center">
  <a href="https://github.com/christianwirths/NatCat/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/christianwirths/NatCat/actions/workflows/ci.yml/badge.svg?branch=dev%2Frefactor-v1"></a>
  <a href="https://christianwirths.github.io/NatCat/"><img alt="Docs" src="https://img.shields.io/badge/docs-mkdocs--material-1E3A8A"></a>
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-2563EB">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-059669"></a>
</p>

---

| Component | What it does | Module |
|---|---|---|
| **Data** | Reads NHC ATCF best-track and forecast files, downloads on demand | `natcat.data` |
| **Tracks** | De-duplicates fixes, fills missing RMW, interpolates, derives storm motion | `natcat.tracks` |
| **Hazard** | Vectorised Rankine wind field with motion asymmetry | `natcat.hazards` |
| **Vulnerability** | Versioned YAML curve library with per-curve provenance; data-centre model with downtime | `natcat.vulnerability` |
| **Exposure** | OED `Portfolio`, data-centre, synthetic and LitPop portfolios | `natcat.exposure` |
| **Loss** | Per-coverage ground-up and gross loss, multi-year simulation, event loss table | `natcat.loss` |
| **Stochastic** | Empirical Markov track generator fitted on 1900–2020 Atlantic tracks | `natcat.stochastic` |
| **Financial** | Location terms, AEP/OEP with a GPD tail, return periods, AAL | `natcat.financial` |
| **Plotting** | Maps, curves and animations in one house style | `natcat.plotting` |

Documentation, methodology and API reference: **https://christianwirths.github.io/NatCat/**

## Installation

```bash
git clone https://github.com/christianwirths/NatCat.git
cd NatCat
conda env create -f environment.yml   # creates the "NatCat" env, installs natcat editable
conda activate NatCat
```

Or `pip install -e .` into an existing environment. Extras: `geo` (cartopy, CLIMADA), `elt`
(pyarrow), `dev`, `docs`. Track data downloads into `data/raw/` on first use; set
`NATCAT_DATA_DIR` to change the location.

## Quickstart: Hurricane Michael (2018)

```python
from natcat import (
    LossCalculator, TropicalCycloneHazard, ValueDependentVulnerability,
    load_best_track, synthetic_portfolio, plotting,
)

track = load_best_track(2018, "al", "14")                      # AL142018, 5-minute steps
portfolio = synthetic_portfolio(n=2000, bounds=(29.0, 31.0, -86.5, -84.5), seed=1)

calc = LossCalculator(TropicalCycloneHazard(track), ValueDependentVulnerability.calibrated())
result = calc.compute(portfolio)                               # adds intensity, damage_ratio, loss
print(f"Ground-up loss: ${calc.total_loss/1e6:,.1f} M")

plotting.plot_footprint(result, extent=(-89, -79, 24.3, 33.2), portfolio=portfolio, track=track)
```

<p align="center">
  <img src="docs/assets/figures/michael_footprint.png" alt="Modelled damage ratio for Hurricane Michael on LitPop exposure" width="72%">
</p>

`calc.compute_history` evaluates the same chain at successive time steps:

<p align="center">
  <img src="docs/assets/animations/michael_damage_evolution.gif" alt="Damage evolution of Hurricane Michael" width="72%">
</p>

## Stochastic event set and risk metrics

Continuing from the quickstart:

```python
from natcat import ExceedanceProbability, LossSimulator, SyntheticTCCatalog, load_litpop_exposure

catalog = SyntheticTCCatalog(seed=42).fit("data/raw")          # 1,495 historical Atlantic tracks
portfolio = load_litpop_exposure("USA", bounds=(24.5, 32.0, -87.6, -80.0))

vulnerability = ValueDependentVulnerability.calibrated()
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

Reference run: Florida / Gulf-coast LitPop portfolio (12,201 locations, TIV $5.1 T), 1,000
simulated years, seed 42, ground-up loss.

| Metric | Value |
|---|---|
| Average annual loss (AAL) | $11.7 B |
| 1-in-10 AEP loss | $23 B |
| 1-in-50 AEP loss | $100 B |
| 1-in-100 AEP loss | $154 B |
| 1-in-250 AEP loss | $262 B |

This is a research model. Read the [limitations page](docs/methodology/limitations.md) before
using these numbers.

## Data centres and OED portfolios

Exposure can be an OED portfolio with occupancy and construction codes, four coverages, and
location deductibles and limits. Data centres (occupancy `2306`) get a three-component model
(envelope, outdoor M&E yard, IT contents) and business interruption from an explicit downtime
model.

```python
from natcat.exposure import Portfolio, synthetic_datacentre_portfolio   # or Portfolio.from_oed("loc.csv")
from natcat.loss import LossEngine
from natcat.vulnerability import CurveLibrary, DataCentreModel, LibraryVulnerability

library = CurveLibrary.load()
portfolio = synthetic_datacentre_portfolio(40, seed=7, bounds=(29.3, 31.2, -87.0, -84.0))

engine = LossEngine(LibraryVulnerability(library), datacentre=DataCentreModel(library))
result = engine.compute(TropicalCycloneHazard(track), portfolio, event_id="AL142018")

print(result.by_coverage())                        # ground-up and gross per coverage
print(result.locations["bi_days"].describe())      # modelled downtime per site
```

The value splits and two of the three data-centre curves are placeholders or low confidence. See
[Data-centre portfolios](docs/user-guide/data-centre-portfolio.md), the
[data-centre model](docs/methodology/data-centre.md) and its
[assumptions](docs/methodology/data-centre-assumptions.md).

## Calibration

`natcat.calibration` fits the vulnerability curve and the wind-field parameters to GDP-normalised
US landfall losses from NHC Tropical Cyclone Reports. The package defaults
(`decay_exponent=0.5`, `asymmetry_factor=0.3`, `ValueDependentVulnerability.calibrated()`) are
its result: a typical factor error of 1.89x on the bundled 19-storm set, against 4.35x
uncalibrated. See [Calibration](docs/user-guide/calibration.md) and the
[methodology](docs/methodology/calibration.md), which lists the caveats on the loss data.

<p align="center">
  <img src="docs/assets/figures/calibration_scatter.png" alt="Modelled vs observed storm loss, before and after calibration" width="72%">
</p>

## Example notebooks

| Notebook | Content |
|---|---|
| [`01_single_event_loss`](notebooks/01_single_event_loss.ipynb) | Best track to loss, footprint map, time-evolving damage |
| [`02_stochastic_event_set`](notebooks/02_stochastic_event_set.ipynb) | Genesis, Markov track walk, historical vs synthetic tracks |
| [`03_portfolio_risk_metrics`](notebooks/03_portfolio_risk_metrics.ipynb) | Multi-year simulation, AAL, AEP/OEP, layer pricing |
| [`04_calibration`](notebooks/04_calibration.ipynb) | Observed losses, fitting `ValueDependentVulnerability` |
| [`05_data_centre_portfolio`](notebooks/05_data_centre_portfolio.ipynb) | OED data centres, per-coverage loss, BI days, terms, secondary uncertainty |
| [`06_curve_library_playground`](notebooks/06_curve_library_playground.ipynb) | Interactive tour of the curve library |

## Development

```bash
pytest -q                                # tests; run offline, data-dependent tests skip
ruff check natcat tests                  # lint
mkdocs serve                             # docs at http://127.0.0.1:8000
python scripts/make_figures.py --quick   # regenerate figures (200-year simulation)
```

The repository holds `natcat/`, `tests/`, `docs/`, `notebooks/`, `scripts/` and `legacy/`
(first-generation forecast code, unmaintained).

## Roadmap

- Intensity-conditioned RMW in the stochastic model (the current random walk makes the tail too heavy)
- Holland (1980) wind profile
- Per-occupancy curves fitted to claims (currently transferred Hazus analogues)
- Storm surge; East and West Pacific basins
- Reinsurance structures (excess-of-loss, quota share) on the event loss table
- Data centres: cooling/make-up water, generator and transfer-switch reliability, ring-of-points grid outage

## References

- Holland, G. J. (1980). An analytic model of the wind and pressure profiles in hurricanes. *Mon. Wea. Rev.*
- Vickery, P. J., Skerlj, P. F., & Twisdale, L. A. (2000). Simulation of hurricane risk in the U.S. using empirical track model. *J. Struct. Eng.*
- Emanuel, K., Ravela, S., Vivant, E., & Risi, C. (2006). A statistical deterministic approach to hurricane risk assessment. *Bull. Amer. Meteor. Soc.*
- Coles, S. (2001). *An Introduction to Statistical Modeling of Extreme Values.* Springer.
- Eberenz, S., Stocker, D., Röösli, T., & Bresch, D. N. (2020). Asset exposure data for global physical risk assessment (LitPop). *Earth Syst. Sci. Data.*
- NHC/JTWC Automated Tropical Cyclone Forecasting (ATCF) best-track data: https://ftp.nhc.noaa.gov/atcf/

## License

MIT. Copyright (c) 2026 Christian Wirths.
