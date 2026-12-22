<h1 align="center">NatCat</h1>

<p align="center">
  <em>An open tropical-cyclone catastrophe model: from storm track to portfolio loss.</em>
</p>

<p align="center">
  <a href="https://github.com/christianwirths/NatCat/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/christianwirths/NatCat/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://christianwirths.github.io/NatCat/"><img alt="Docs" src="https://img.shields.io/badge/docs-online-1E3A8A"></a>
  <img alt="Python" src="https://img.shields.io/badge/python-3.10-2563EB">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-059669"></a>
</p>

<p align="center">
  <strong>Status:</strong> research framework, version 0.2.0.dev0. North Atlantic / US wind only
  (no storm surge, no rainfall flooding); calibration is experimental. Read the
  <a href="docs/methodology/limitations.md">limitations</a> before using any number.
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/pipeline_overview_dark.svg"><img src="docs/assets/figures/pipeline_overview.svg" alt="NatCat modelling chain" width="100%"></picture>
</p>
<p align="center"><em>Figure 1. The NatCat modelling chain: track, wind hazard, vulnerability, exposure, loss and financial metrics.</em></p>

NatCat computes hurricane wind losses in Python: it takes a storm track, builds the wind field,
applies a damage curve to the insured values and returns the loss. It can also simulate many years
of synthetic storms to estimate annual loss and return periods.

Full documentation: **https://christianwirths.github.io/NatCat/** (automatically generated).

## Installation

```bash
git clone https://github.com/christianwirths/NatCat.git
cd NatCat
conda env create -f environment.yml
conda activate NatCat
```

## Example: Hurricane Charley (2004)

```python
from natcat import (
    EmanuelVulnerability, LossCalculator, TropicalCycloneHazard,
    load_best_track, synthetic_portfolio, plotting,
)

track = load_best_track(2004, "al", "03")                      # AL032004, 5-minute steps
portfolio = synthetic_portfolio(n=2000, bounds=(26.8, 28.2, -82.0, -81.0), seed=1)  # on land

calc = LossCalculator(TropicalCycloneHazard(track), EmanuelVulnerability.calibrated())
result = calc.compute(portfolio)                               # adds intensity, damage_ratio, loss
print(f"Ground-up loss: ${calc.total_loss/1e6:,.1f} M")         # Ground-up loss: $33.5 M

plotting.plot_footprint(result, extent=(-86.5, -78.5, 24.3, 31.5), portfolio=portfolio, track=track,
                        theme="light")
```

The track is downloaded on first use. Figure 2 runs the same model on LitPop asset values.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/charley_footprint_dark.png"><img src="docs/assets/figures/charley_footprint.png" alt="Modelled damage ratio for Hurricane Charley on LitPop exposure" width="72%"></picture>
</p>
<p align="center"><em>Figure 2. Modelled damage ratio (loss / insured value, dimensionless) of Hurricane Charley. Modelled loss: $40.7 B; reported: $25.4 B (2018 USD). Charley is one of the seven storms used to fit the damage curve.</em></p>

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/animations/charley_damage_evolution_dark.gif"><img src="docs/assets/animations/charley_damage_evolution.gif" alt="Animation of the modelled damage of Hurricane Charley" width="72%"></picture>
</p>
<p align="center"><em>Figure 3. Hurricane Charley hour by hour: damage ratio so far (dimensionless) and, as see-through bands, the 1-minute sustained wind at that moment (kt).</em></p>

## Calibration (experimental)

The wind field is fitted to 5,254 observed wind radii (typical error: a factor of 1.5). The damage
curve is taken from the literature (Emanuel 2011), including its 50 kt damage threshold. Only the
wind speed at which half the value is lost is fitted here, to the losses of seven US landfalls:
163 kt, within the published 145–173 kt (Sealy & Strobl 2017; Eberenz et al. 2021). Modelled storm losses are
typically off by a factor of 2.4 for those seven (2.8 when each is left out of the fit) and 3.4 for
twelve other storms, whose reported losses include surge and flood. Some storms are much worse:
Hurricane Michael (2018) is modelled at a quarter of its reported loss.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/figures/calibration_scatter_dark.png"><img src="docs/assets/figures/calibration_scatter.png" alt="Modelled vs observed storm loss, before and after calibration" width="72%"></picture>
</p>
<p align="center"><em>Figure 4. Modelled against reported loss (2018 USD, log scales) for 19 US landfalls, before (grey) and after (blue) calibration. Filled: storms used in the fit; hollow: not used. Shading: within a factor of 2.</em></p>

Synthetic storm tracks have known biases, so return-period losses are indicative only. See the
[calibration](docs/methodology/calibration.md) and [limitations](docs/methodology/limitations.md).

## Notebooks

1. [Single-event loss](notebooks/01_single_event_loss.ipynb)
2. [Stochastic event set](notebooks/02_stochastic_event_set.ipynb)
3. [Portfolio risk metrics](notebooks/03_portfolio_risk_metrics.ipynb)
4. [Calibration (experimental)](notebooks/04_calibration.ipynb)

## Sources

- **Damage curve:** Emanuel (2011), [doi:10.1175/WCAS-D-11-00007.1](https://doi.org/10.1175/WCAS-D-11-00007.1).
  Published values for comparison: Sealy & Strobl (2017), [doi:10.1016/j.ocecoaman.2017.09.013](https://doi.org/10.1016/j.ocecoaman.2017.09.013);
  Eberenz et al. (2021), [doi:10.5194/nhess-21-393-2021](https://doi.org/10.5194/nhess-21-393-2021).
  Optional curves by building type are fitted to FEMA Hazus 5.1
  ([curve library](docs/methodology/curve-library.md)).
- **Tracks and reported losses:** NOAA National Hurricane Center.
- **Asset values:** LitPop, Eberenz et al. (2020), [doi:10.5194/essd-12-817-2020](https://doi.org/10.5194/essd-12-817-2020), via CLIMADA.

MIT licence, © 2026 Christian Wirths.
