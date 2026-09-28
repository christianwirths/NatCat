# NatCat

NatCat is a Python framework for tropical-cyclone catastrophe modelling. It turns a storm track
into loss on a portfolio, and a historical track archive into a stochastic event set with
exceedance-probability curves and average annual loss (AAL).

**Status:** research and teaching framework, not a vendor or regulatory model; see
[Limitations & validation](methodology/limitations.md). This documentation describes version
0.2.0.dev0.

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

AEP and OEP curves with a generalised Pareto tail, return periods and AAL, net of location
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

## Validation at a glance

*Table: What each model component is checked against, and the headline error; factor errors
are dimensionless (modelled / observed), wind errors in m/s or kt as stated.*

| Component | Observations | Metric | Result |
|---|---|---|---|
| Wind field | 5,254 NHC wind radii, 131 Atlantic hurricanes (2004–2020) | Typical factor error on radii | 1.54× (1.54× cross-validated) |
| Land surface | 3,570 station–storm peak winds (ASOS/AWOS) | RMSE of the 1-min sustained peak | 4.07 m/s (8.33 m/s without it) |
| Storm loss | 7 wind-driven US landfalls | Typical factor error on loss | 2.43× (2.83× leave-one-out) |
| Inland decay | 6,762 over-land fixes after landfall (1900–2020) | RMSE of the maximum wind | 8.7 kt |
| Stochastic event set | – | – | Not validated |

Details and links to the evidence are on the [validation summary](validation.md).

## Scope

Tropical cyclone, Atlantic basin. The base classes `HazardModel` and `VulnerabilityModel` are
peril-agnostic, so other perils can be added without changing the public API.

## Citing and licence

NatCat is released under the [MIT licence](https://github.com/christianwirths/NatCat/blob/main/LICENSE).
To cite it, use the metadata in
[`CITATION.cff`](https://github.com/christianwirths/NatCat/blob/main/CITATION.cff); see
[How to cite](about/citing.md) for a formatted reference and the data attributions to carry with
results.
