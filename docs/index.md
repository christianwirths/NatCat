# NatCat

NatCat is a Python framework for tropical-cyclone catastrophe modelling. It turns a storm track
into loss on a portfolio, and a historical track archive into a stochastic event set with
exceedance-probability curves and average annual loss (AAL).

<div class="grid cards" markdown>

<div markdown>

**Hazard**

A vectorised Rankine wind field with motion asymmetry gives maximum sustained wind at any set of
coordinates.

</div>

<div markdown>

**Vulnerability**

A versioned YAML curve library, keyed by occupancy and coverage, carries the source, version and
confidence of every curve.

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

![NatCat pipeline overview](assets/figures/pipeline_overview.svg){ width="100%" }
*Figure: from ATCF best track through hazard, vulnerability and exposure to portfolio loss and
financial metrics; the stochastic path fits on historical tracks to generate an event set.*

## Minimal example

```python
from natcat import plotting
from natcat.exposure import synthetic_portfolio
from natcat.hazards import TropicalCycloneHazard
from natcat.loss import LossCalculator
from natcat.tracks import load_best_track
from natcat.vulnerability import ValueDependentVulnerability

track = load_best_track(2018, "al", "14")          # Hurricane Michael (2018)
portfolio = synthetic_portfolio(n=500, bounds=(28.0, 31.5, -87.5, -83.5), seed=42)

calculator = LossCalculator(TropicalCycloneHazard(track), ValueDependentVulnerability.calibrated())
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
| [Data centres](methodology/data-centre.md) | Component model, downtime and the [parameter research](methodology/data-centre-assumptions.md) |
| [Examples](notebooks/01_single_event_loss.ipynb) | Runnable end-to-end notebooks |
| [API reference](api/data.md) | Signatures for every public class and function |

## Scope

Tropical cyclone, Atlantic basin. The base classes `HazardModel` and `VulnerabilityModel` are
peril-agnostic, so other perils can be added without changing the public API.
