# Concepts & workflow

NatCat follows the standard catastrophe-model decomposition, hazard × vulnerability × exposure =
loss, extended with a stochastic event set and exceedance-probability metrics.

## Components

*Table: The cat-model components, the question each answers and the NatCat classes that implement
it; no units.*

| Component | Question | NatCat class/function |
|---|---|---|
| Hazard | How intense is the peril at this location? | `natcat.hazards.TropicalCycloneHazard`, optionally with a [land surface](../methodology/land-surface.md) (`SiteCoefficients`) |
| Vulnerability | What fraction of value is damaged at that intensity? | `natcat.vulnerability.EmanuelVulnerability` ([calibrated aggregate curve](../methodology/vulnerability.md)), `LibraryVulnerability` ([curve library](../methodology/curve-library.md)), `DataCentreModel`, `ValueDependentVulnerability`, `WindVulnerability` |
| Exposure | What value is at risk, and where? | `natcat.exposure.Portfolio` (OED), `synthetic_portfolio`, `load_litpop_exposure` |
| Loss | Combine the three into ground-up loss | `natcat.loss.LossEngine` (per coverage), `LossCalculator` |
| Policy terms | What does the policy pay? | `natcat.financial.apply_location_terms` |

One track is one event. `natcat.stochastic.SyntheticTCCatalog` generates thousands of synthetic
events, `natcat.loss.LossSimulator` runs the loss engine over every event in every simulated
year, and `natcat.financial.ExceedanceProbability` turns the annual losses into risk metrics.

## Two workflows

```text
Single historical/forecast track -> TropicalCycloneHazard -> LossCalculator
                                                                    |
                                                                    v
                                                     Ground-up loss per location

Historical track archive -> SyntheticTCCatalog -> LossSimulator -> SimulationResults
                                                                          |
                                                                          v
                                                              ExceedanceProbability
                                                                          |
                                                                          v
                                                    AEP / OEP / return period / AAL
```

1. **Single-event loss**: one track, one footprint, one loss per location, optionally as a time
   series through landfall. See [Single-event loss](single-event-loss.md).
2. **Portfolio risk metrics**: fit the track generator on the archive, simulate many years
   against a portfolio, summarise the annual losses as EP curves. See
   [Stochastic event set](stochastic-event-set.md) and [Financial metrics](financial-metrics.md).

Both accept an [OED `Portfolio`](data-model.md#portfolio-oed) or a legacy DataFrame. With a
`Portfolio`, losses come back per coverage (Building, Other, Contents, BI) and net of location
deductibles and limits, and data centres use their own model. See
[Data-centre portfolios](data-centre-portfolio.md) and [Policy terms](financial-terms.md).

## Package layout

![natcat package layout by architectural layer](../assets/figures/architecture_packages.svg#only-light){ width="100%" }
![natcat package layout by architectural layer](../assets/figures/architecture_packages_dark.svg#only-dark){ width="100%" }
*Figure: I/O, model-component, engine and analytics/output layers of the `natcat` package, with
`natcat.utils` as a shared dependency of every layer.*

## Design principles

- **Peril-agnostic base classes.** `HazardModel` and `VulnerabilityModel` are abstract;
  `TropicalCycloneHazard` and the vulnerability models above implement them for TC. A second
  peril would not change how `LossCalculator` is used.
- **Each component is calibrated against observations of that component.** The wind field is
  fitted to observed NHC wind radii, never to losses. Only the damage function is fitted to
  losses, with one free parameter. See [Calibration](../methodology/calibration.md).
- **Pure, vectorised functions.** Track and wind-field functions never mutate their input and
  operate on whole arrays, which matters when a simulation calls them for thousands of storms.
- **Deterministic when seeded.** `SyntheticTCCatalog` and `LossSimulator` take a `seed` and
  thread one `numpy.random.Generator` through every sampling step.
