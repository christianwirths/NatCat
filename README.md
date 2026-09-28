<h1 align="center">NatCat</h1>

<p align="center">
  <em>An open tropical-cyclone catastrophe model: from storm track to portfolio loss and
  exceedance-probability curves.</em>
</p>

<p align="center">
  <a href="https://github.com/christianwirths/NatCat/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/christianwirths/NatCat/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://christianwirths.github.io/NatCat/"><img alt="Docs" src="https://img.shields.io/badge/docs-online-1E3A8A"></a>
  <img alt="Python" src="https://img.shields.io/badge/python-3.10-2563EB">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-059669"></a>
</p>

<p align="center">
  <strong>Status:</strong> research framework, version 0.2.0.dev0. North Atlantic / US wind only
  (no storm surge, no rainfall flooding); damage curve calibrated on 7 US landfalls. Read the
  <a href="docs/methodology/limitations.md">limitations</a> before using any number.
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/pipeline_overview_dark.svg"><img src="docs/assets/figures/pipeline_overview.svg" alt="NatCat modelling chain" width="100%"></picture>
</p>
<p align="center"><em>Figure 1. The NatCat modelling chain: track, wind hazard, vulnerability, exposure, loss and financial metrics.</em></p>

---

NatCat is a transparent tropical-cyclone cat model in Python. Every step, from NHC best track to
wind field, damage ratio and annual exceedance-probability (AEP) curve, is open code with its
parameters fitted to public observations and documented provenance. It reads OED location files,
so a portfolio prepared for a commercial model runs here unchanged, and each loss can be traced to
the wind, curve and terms that produced it.

<p align="center"><em>Table 1. Components of the <code>natcat</code> package.</em></p>

| Component | What it does | Module |
|---|---|---|
| **Data** | Reads NHC ATCF best-track (B-deck) and forecast-aid (A-deck) files, downloads on demand | `natcat.data` |
| **Tracks** | De-duplicates fixes, fills missing radius of maximum wind (RMW), interpolates (linear or spline), derives storm motion | `natcat.tracks` |
| **Hazard** | Vectorised modified-Rankine wind field with motion asymmetry, fitted to observed NHC wind radii; opt-in land surface | `natcat.hazards` |
| **Vulnerability** | Calibrated Emanuel (2011) damage function; versioned YAML curve library with per-curve provenance; data-centre model with downtime | `natcat.vulnerability` |
| **Exposure** | OED `Portfolio`, data-centre, synthetic and LitPop portfolios | `natcat.exposure` |
| **Loss** | Per-coverage ground-up and gross loss, multi-year simulation, event loss table | `natcat.loss` |
| **Stochastic** | Empirical Markov track generator fitted on the Atlantic best-track archive since 1900 | `natcat.stochastic` |
| **Financial** | Location terms, AEP/OEP with a generalised Pareto (GPD) tail, return periods, average annual loss (AAL) | `natcat.financial` |
| **Plotting** | Maps, curves and animations in one house style, light and dark themes | `natcat.plotting` |

Documentation, methodology and API reference: **https://christianwirths.github.io/NatCat/**
([changelog](docs/changelog.md), [contributing](docs/contributing.md)).

## Installation

```bash
git clone https://github.com/christianwirths/NatCat.git
cd NatCat
conda env create -f environment.yml   # creates the "NatCat" env, installs natcat editable
conda activate NatCat
```

Conda is recommended: maps need cartopy and LitPop exposure needs CLIMADA. With pip, use
`pip install -e ".[geo]"`. Other extras: `land` (rasterio, for the land surface), `elt` (pyarrow),
`dev`, `docs`. Data live under `./data` by default; set `NATCAT_DATA_DIR` to move the root.

## Quickstart: Hurricane Michael (2018)

```python
from natcat import (
    EmanuelVulnerability, LossCalculator, TropicalCycloneHazard,
    load_best_track, synthetic_portfolio, plotting,
)

track = load_best_track(2018, "al", "14")                      # AL142018, 5-minute steps
portfolio = synthetic_portfolio(n=2000, bounds=(30.2, 31.2, -86.0, -84.5), seed=1)  # on land

calc = LossCalculator(TropicalCycloneHazard(track), EmanuelVulnerability.calibrated())
result = calc.compute(portfolio)                               # adds intensity, damage_ratio, loss
print(f"Ground-up loss: ${calc.total_loss/1e6:,.1f} M")         # Ground-up loss: $60.7 M

plotting.plot_footprint(result, extent=(-89, -79, 24.3, 33.2), portfolio=portfolio, track=track,
                        theme="light")
```

The snippet downloads the Michael best track on first use and prints a ground-up loss of
$60.7 M on 2,000 synthetic locations ($669 M total insured value). Figure 2 runs the same chain on
LitPop exposure, as in [notebook 01](notebooks/01_single_event_loss.ipynb).

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/michael_footprint_dark.png"><img src="docs/assets/figures/michael_footprint.png" alt="Modelled damage ratio for Hurricane Michael on LitPop exposure" width="72%"></picture>
</p>
<p align="center"><em>Figure 2. Modelled damage ratio (loss / total insured value, dimensionless) of Hurricane Michael on 12,201 LitPop tiles (24.5–32.0° N, 80.0–87.6° W), peak 1-minute sustained wind and the calibrated damage curve, spline-interpolated track coloured by Saffir-Simpson category. Modelled ground-up loss $6.39 B (USD).</em></p>

`calc.compute_history` evaluates the same chain at successive time steps:

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/animations/michael_damage_evolution_dark.gif"><img src="docs/assets/animations/michael_damage_evolution.gif" alt="Damage evolution of Hurricane Michael" width="72%"></picture>
</p>
<p align="center"><em>Figure 3. Accumulated damage ratio (dimensionless) of Hurricane Michael in hourly frames; the see-through bands are the wind field (kt) at that moment.</em></p>

## Stochastic event set and risk metrics

The stochastic model needs the full 1900–2020 Atlantic best-track archive (about 1,550 files) and
the `geo` extra for LitPop:

```python
from natcat import (
    EmanuelVulnerability, ExceedanceProbability, LossSimulator, SyntheticTCCatalog,
    load_litpop_exposure, plotting,
)
from natcat.config import get_raw_data_dir
from natcat.data import download_archive

download_archive(range(1900, 2021), basin="al")                # once, into $NATCAT_DATA_DIR/raw
catalog = SyntheticTCCatalog(seed=42).fit(get_raw_data_dir())  # 1,495 usable tracks, 1900–2020
portfolio = load_litpop_exposure("USA", bounds=(24.5, 32.0, -87.6, -80.0))

results = LossSimulator(catalog, portfolio, EmanuelVulnerability.calibrated(), seed=42).run(
    n_years=200
)
ep = ExceedanceProbability.from_simulation(results)

print(f"AAL: ${results.aal/1e9:.2f} B")
print(f"1-in-100 AEP: ${ep.loss_at_return_period([100])[0]/1e9:.0f} B")
plotting.plot_ep_curve(ep)
```

Table 2 and Figure 5 come from the same chain run for 1,000 years
(`python scripts/make_figures.py`); 200 years is enough to check the set-up but not the tail.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/synthetic_tracks_dark.png"><img src="docs/assets/figures/synthetic_tracks.png" alt="Historical vs synthetic tracks" width="100%"></picture>
</p>
<p align="center"><em>Figure 4. 150 historical (a) and 150 synthetic (b) North Atlantic tracks, coloured by Saffir-Simpson category. Panel b shows known generator artefacts: parallel bands, step zig-zags, and Category 3–4 storms north of 40° N east of 60° W; see the <a href="docs/methodology/stochastic-track-generator.md">track-generator validation</a>.</em></p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/ep_curves_dark.png"><img src="docs/assets/figures/ep_curves.png" alt="AEP and OEP curves" width="100%"></picture>
</p>
<p align="center"><em>Figure 5. Aggregate (AEP) and occurrence (OEP) exceedance-probability curves of ground-up loss (USD) for the reference run, with the 90 % sampling interval from order statistics (shown up to a 370-year return period) and the GPD tail above the 95th percentile.</em></p>

<p align="center"><em>Table 2. Reference run: Florida / Gulf-coast LitPop portfolio (12,201 locations, LitPop asset value $5.1 T, 100 % insured, no policy terms), 1,000 simulated years, seed 42, ground-up loss in USD. Source: <a href="docs/assets/data/simulation_summary.json">simulation_summary.json</a>, written by <code>scripts/make_figures.py</code>.</em></p>

| Return period | AEP loss | OEP loss |
|---|---|---|
| 10 years | $13.6 B | $13.4 B |
| 50 years | $71.7 B | $66.3 B |
| 100 years | $118 B | $108 B |
| 250 years | $215 B | $194 B |
| **AAL** | **$7.01 B** (standard error $1.07 B) | |

## Data centres and OED portfolios

Exposure can be an OED portfolio with occupancy and construction codes, four coverages, and
location deductibles and limits. Data centres (occupancy `2306`) get a three-component model
(envelope, outdoor M&E yard, IT contents) and business interruption (BI) from an explicit downtime
model.

```python
from natcat.exposure import synthetic_datacentre_portfolio  # or Portfolio.from_oed("loc.csv")
from natcat.loss import LossEngine
from natcat.vulnerability import CurveLibrary, DataCentreModel, LibraryVulnerability

library = CurveLibrary.load()
portfolio = synthetic_datacentre_portfolio(40, seed=7, bounds=(29.3, 31.2, -87.0, -84.0))

engine = LossEngine(LibraryVulnerability(library), datacentre=DataCentreModel(library))
result = engine.compute(TropicalCycloneHazard(track), portfolio, event_id="AL142018")  # quickstart track

print(result.by_coverage())        # per coverage; no terms on synthetic sites, so gross = ground-up
print(result.locations["bi_days"].describe())      # modelled downtime per site (days)
```

It warns twice, because the data-centre tier modifier and the value split are placeholders. Two of
the three data-centre curves are placeholders or low confidence. See
[Data-centre portfolios](docs/user-guide/data-centre-portfolio.md), the
[data-centre model](docs/methodology/data-centre.md) and its
[assumptions](docs/methodology/data-centre-assumptions.md).

## Land surface (opt-in)

The hazard paints an over-water wind. The land surface converts it, per location and per wind
sector, to an over-land 1-minute sustained wind or 3-second gust, using the roughness of the 3 km
upwind of each site from ESA WorldCover and published boundary-layer physics. It is off by default.
On 3,570 station-storm peaks from 24 US landfalls it cuts the sustained-wind RMSE from 8.3 to
4.1 m/s with no fitted parameters. A single fitted reduction factor scores better still (3.5 m/s),
so the average over-land reduction is validated but its spatial and directional pattern is not.
For gusts it beats every flat control but is worse than the unreduced marine wind for 8 of 24
storms. See [Land surface](docs/methodology/land-surface.md).

The coefficient grid is built once (`land` extra, about 500 MB of WorldCover downloads and
8–12 min for the Gulf and East coasts):

```bash
python scripts/build_site_coefficients.py --storms all --out data/processed/site_coefficients.npz
```

```python
from natcat import SiteCoefficients

land = SiteCoefficients.load("data/processed/site_coefficients.npz")
hazard = TropicalCycloneHazard(track, land_surface=land)       # over-land 1-min sustained wind
vulnerability = EmanuelVulnerability.for_hazard(hazard)        # the curve fitted on that wind
```

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/michael_land_surface_dark.png"><img src="docs/assets/figures/michael_land_surface.png" alt="Hurricane Michael on the marine, over-land sustained and over-land gust wind bases" width="100%"></picture>
</p>
<p align="center"><em>Figure 6. Lifetime peak 10 m wind (kt) of Hurricane Michael on three wind bases: (a) marine 1-minute sustained (package default), (b) over-land 1-minute sustained, (c) over-land 3-second gust; 8 direction sectors, 3 km upwind fetch.</em></p>

## Calibration

`natcat.calibration` calibrates in two independent steps, each against observations of the thing
being fitted. The typical factor error is 10 to the power of the root-mean-square log10 ratio of
modelled to observed values.

1. **Wind field.** The decay exponent and asymmetry factor are fitted to 5,254 observed NHC wind
   radii from hurricane fixes of 131 Atlantic storms, 2004–2020, never to losses. The exponent
   rises with intensity, `n = clip(0.55 + 0.27 (v - 100)/100, 0.3, 1.0)` with `v` the symmetric
   maximum wind in kt; the typical factor error is 1.54× both in sample and under 4-fold
   cross-validation.
2. **Damage function.** `EmanuelVulnerability` is fitted with one free parameter, the half-damage
   wind, on the seven wind-driven US landfalls of the bundled loss table (GDP-normalised to 2018
   USD). The fit gives 163 kt (90 % bootstrap interval 139–188 kt), inside the published range of
   145–173 kt (CLIMADA default after Sealy & Strobl 2017; Eberenz et al. 2021, region NA2), with
   a typical factor error of 2.43× in sample and 2.83× leave-one-out.

See [Calibration](docs/user-guide/calibration.md) and the
[methodology](docs/methodology/calibration.md).

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/calibration_scatter_dark.png"><img src="docs/assets/figures/calibration_scatter.png" alt="Modelled vs observed storm loss, before and after calibration" width="72%"></picture>
</p>
<p align="center"><em>Figure 7. Modelled against observed ground-up loss (2018 USD, log scales) for 19 US landfalls, before (grey) and after (blue) calibration. Filled: the 7 wind-driven storms fitted; hollow: 12 storms whose reported totals include surge and flood, not fitted. Storms that cannot be named beside their marker carry a number keyed under the statistics table. Shading: within a factor of 2.</em></p>

## Example notebooks

<p align="center"><em>Table 3. Example notebooks.</em></p>

| Notebook | Content |
|---|---|
| [`01_single_event_loss`](notebooks/01_single_event_loss.ipynb) | Best track to loss, footprint map, time-evolving damage, the opt-in land surface |
| [`02_stochastic_event_set`](notebooks/02_stochastic_event_set.ipynb) | Genesis, Markov track walk, historical vs synthetic tracks |
| [`03_portfolio_risk_metrics`](notebooks/03_portfolio_risk_metrics.ipynb) | Multi-year simulation, AAL, AEP/OEP, layer pricing |
| [`04_calibration`](notebooks/04_calibration.ipynb) | Observed losses, fitting the damage function, applying it to Michael |
| [`05_data_centre_portfolio`](notebooks/05_data_centre_portfolio.ipynb) | OED data centres, per-coverage loss, BI days, terms, secondary uncertainty |
| [`06_curve_library_playground`](notebooks/06_curve_library_playground.ipynb) | Interactive tour of the curve library |

## Development

```bash
pytest -q                                # tests; run offline, data-dependent tests skip
ruff check natcat tests                  # lint
mkdocs serve                             # docs at http://127.0.0.1:8000
python scripts/make_figures.py --quick   # regenerate figures (200-year simulation)
```

## How to cite

Cite the software with the metadata in [`CITATION.cff`](CITATION.cff) (GitHub's "Cite this
repository" button renders it as APA or BibTeX), and cite the data sources below.

## Data credits

- Best tracks: NOAA National Hurricane Center ATCF archive, https://ftp.nhc.noaa.gov/atcf/ (US
  government work, public domain).
- Exposure: LitPop (Eberenz et al. 2020) via CLIMADA, CC-BY 4.0.
- Land cover: © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021)
  processed by the ESA WorldCover consortium, CC-BY 4.0 (Zanaga et al. 2022).
- Station winds: Iowa Environmental Mesonet ASOS/AWOS archive, Iowa State University.
- Observed losses: NHC Tropical Cyclone Reports, https://www.nhc.noaa.gov/data/tcr/.

## References

- Coles, S. (2001). *An Introduction to Statistical Modeling of Extreme Values.* Springer. [doi:10.1007/978-1-4471-3675-0](https://doi.org/10.1007/978-1-4471-3675-0)
- Eberenz, S., Lüthi, S., & Bresch, D. N. (2021). Regional tropical cyclone impact functions for globally consistent risk assessments. *Nat. Hazards Earth Syst. Sci.*, 21, 393–415. [doi:10.5194/nhess-21-393-2021](https://doi.org/10.5194/nhess-21-393-2021)
- Eberenz, S., Stocker, D., Röösli, T., & Bresch, D. N. (2020). Asset exposure data for global physical risk assessment. *Earth Syst. Sci. Data*, 12(2), 817–833. [doi:10.5194/essd-12-817-2020](https://doi.org/10.5194/essd-12-817-2020)
- Emanuel, K. (2011). Global warming effects on U.S. hurricane damage. *Weather, Climate, and Society*, 3(4), 261–268. [doi:10.1175/WCAS-D-11-00007.1](https://doi.org/10.1175/WCAS-D-11-00007.1)
- Emanuel, K., Ravela, S., Vivant, E., & Risi, C. (2006). A statistical deterministic approach to hurricane risk assessment. *Bull. Amer. Meteor. Soc.*, 87(3), 299–314. [doi:10.1175/BAMS-87-3-299](https://doi.org/10.1175/BAMS-87-3-299)
- Harper, B. A., Kepert, J. D., & Ginger, J. D. (2010). *Guidelines for converting between various wind averaging periods in tropical cyclone conditions.* WMO/TD-No. 1555, World Meteorological Organization.
- Mani, B., et al. (2026). Reask Metryc: A probabilistic wind gust model for tropical cyclone event response with global coverage. *J. Catastrophe Risk and Resilience*, 4:05. [doi:10.63024/wnbk-07j1](https://doi.org/10.63024/wnbk-07j1)
- OasisLMF. *Open Exposure Data (OED) standard.* https://github.com/OasisLMF/ODS_OpenExposureData
- Powell, M. D., et al. (2005). State of Florida hurricane loss projection model: atmospheric science component. *J. Wind Eng. Ind. Aerodyn.*, 93, 651–674. [doi:10.1016/j.jweia.2005.05.008](https://doi.org/10.1016/j.jweia.2005.05.008)
- Sealy, K. S., & Strobl, E. (2017). A hurricane loss risk assessment of coastal properties in the Caribbean: Evidence from the Bahamas. *Ocean Coast. Manag.*, 149, 42–51. [doi:10.1016/j.ocecoaman.2017.09.013](https://doi.org/10.1016/j.ocecoaman.2017.09.013)
- Vickery, P. J., Skerlj, P. F., & Twisdale, L. A. (2000). Simulation of hurricane risk in the U.S. using empirical track model. *J. Struct. Eng.*, 126(10), 1222–1237. [doi:10.1061/(ASCE)0733-9445(2000)126:10(1222)](https://doi.org/10.1061/(ASCE)0733-9445(2000)126:10(1222))
- Vickery, P. J., Wadhera, D., Powell, M. D., & Chen, Y. (2009). A hurricane boundary layer and wind field model for use in engineering applications. *J. Appl. Meteor. Climatol.*, 48, 381–405. [doi:10.1175/2008JAMC1841.1](https://doi.org/10.1175/2008JAMC1841.1)
- Zanaga, D., et al. (2022). *ESA WorldCover 10 m 2021 v200.* [doi:10.5281/zenodo.7254221](https://doi.org/10.5281/zenodo.7254221)

## License

MIT. Copyright (c) 2026 Christian Wirths.
