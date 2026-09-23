# NatCat

NatCat is a Python framework for tropical-cyclone catastrophe modelling. It turns a storm track
into loss on a portfolio, and a historical track archive into a stochastic event set with
exceedance-probability curves and average annual loss (AAL).

<div class="grid cards" markdown>

<div markdown>

**Hazard**

A vectorised modified-Rankine wind field with motion asymmetry, fitted to observed NHC wind
radii, gives maximum sustained wind at any set of coordinates.

</div>

<div markdown>

**Land surface**

An opt-in conversion of the over-water wind to an over-land sustained wind or 3-second gust,
from ESA WorldCover land cover and wind direction.

</div>

<div markdown>

**Vulnerability**

The calibrated Emanuel (2011) damage function, and a versioned YAML curve library that carries
the source, version and confidence of every curve.

</div>

<div markdown>

**Data centres**

OED occupancy 2306 gets a three-component model (envelope, outdoor M&E yard, IT contents) and a
downtime model for business interruption.

</div>

<div markdown>

**Stochastic event set**

An empirical Markov track model, fitted on 1900–2020 Atlantic best tracks, generates seeded
synthetic catalogs for thousands of years.

</div>

<div markdown>

**Financial metrics**

AEP and OEP curves with a generalized Pareto tail, return periods and AAL, net of location
policy terms.

</div>

</div>

## Modelling chain

![NatCat pipeline overview](assets/figures/pipeline_overview.svg#only-light){ width="100%" }
![NatCat pipeline overview](assets/figures/pipeline_overview_dark.svg#only-dark){ width="100%" }
*Figure: from ATCF best track through hazard, vulnerability and exposure to portfolio loss and
financial metrics; the stochastic path fits on historical tracks to generate an event set.*

## Minimal example

```python
from natcat import plotting
from natcat.exposure import synthetic_portfolio
from natcat.hazards import TropicalCycloneHazard
from natcat.loss import LossCalculator
from natcat.tracks import load_best_track
from natcat.vulnerability import EmanuelVulnerability

track = load_best_track(2018, "al", "14")          # Hurricane Michael (2018)
portfolio = synthetic_portfolio(n=500, bounds=(28.0, 31.5, -87.5, -83.5), seed=42)

calculator = LossCalculator(TropicalCycloneHazard(track), EmanuelVulnerability.calibrated())
result = calculator.compute(portfolio)
print(f"Ground-up loss: ${calculator.total_loss:,.0f}")

plotting.plot_footprint(result, extent=(-87.5, -83.5, 28.0, 31.5), portfolio=portfolio, track=track)
```

## Where to go next

| Section | Content |
|---|---|
| [Getting started](getting-started/installation.md) | Install, run the quickstart, get the data |
| [User guide](user-guide/concepts.md) | Data model and workflows: single event, stochastic set, metrics, terms, calibration |
| [Methodology](methodology/wind-field.md) | Wind field, vulnerability, track generator, EP engine, [limitations](methodology/limitations.md) |
| [Land surface](methodology/land-surface.md) | Opt-in roughness and gust conversion by wind sector; level validated on 3,570 station peaks, spatial pattern not yet validated |
| [Data centres](methodology/data-centre.md) | Component model, downtime and the [parameter research](methodology/data-centre-assumptions.md) |
| [Examples](notebooks/01_single_event_loss.ipynb) | Runnable end-to-end notebooks |
| [API reference](api/data.md) | Signatures for every public class and function |

## Scope

Tropical cyclone, Atlantic basin. The base classes `HazardModel` and `VulnerabilityModel` are
peril-agnostic, so other perils can be added without changing the public API.
