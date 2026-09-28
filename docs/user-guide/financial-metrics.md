# Financial metrics

Turn simulated annual losses into exceedance-probability curves, return periods and average
annual loss (AAL).

## Build the curves

```python
from natcat.financial import ExceedanceProbability

ep = ExceedanceProbability.from_simulation(results, tail_quantile=0.95)

# or from arrays
ep = ExceedanceProbability(
    annual_losses=results.annual_losses,
    max_event_losses=results.max_event_losses,
    tail_quantile=0.95,
)
```

Below `tail_quantile` both curves are empirical; above it a generalised Pareto distribution (GPD)
fitted to the excesses extrapolates the tail. See
[Exceedance probability](../methodology/exceedance-probability.md) for the derivation.

*Table: The two exceedance-probability curves and what each is used for; probabilities per year,
losses in the portfolio currency.*

| Metric | Probability that... | Built from | Typical use |
|---|---|---|---|
| **AEP** (annual) | total loss in a year exceeds `x` | `annual_losses` | Aggregate covers, capital |
| **OEP** (occurrence) | the largest single event in a year exceeds `x` | `max_event_losses` | Per-occurrence layers |

The OEP curve is capped at the AEP curve, and a warning is logged when the cap binds.

## Query the curves

```python
import numpy as np

losses = np.array([1e7, 5e7, 1e8, 5e8, 1e9])

ep.aep(losses)                                  # annual exceedance probability
ep.oep(losses)                                  # occurrence exceedance probability
ep.return_period(losses, kind="aep")            # years: 1 / probability, inf where it is 0
ep.loss_at_return_period(100, kind="oep")       # 1-in-100 occurrence loss
ep.curve(kind="aep", n_points=200)              # DataFrame [loss, probability, return_period]
ep.aal
shape, loc, scale, threshold = ep.tail_fit(kind="aep")
```

All queries are vectorised. `loss_at_return_period` interpolates the empirical quantile below the
tail threshold and inverts the GPD above it, which is how a 1,000-year simulation yields 250- and
500-year losses.

![AEP and OEP curves on a log-log scale](../assets/figures/ep_curves.png#only-light){ width="100%" }
![AEP and OEP curves on a log-log scale](../assets/figures/ep_curves_dark.png#only-dark){ width="100%" }
*Figure: empirical exceedance probability below the 95th percentile, GPD tail above it.*

## Plot

```python
from natcat import plotting

plotting.plot_ep_curve(ep, kinds=("aep",))
plotting.plot_annual_loss_distribution(results.annual_losses)
```

## Reference

*Table: `ExceedanceProbability` signatures; probabilities per year, return periods in years,
losses in the portfolio currency.*

| Signature | Returns |
|---|---|
| `ExceedanceProbability(annual_losses, max_event_losses=None, *, tail_quantile=0.95)` | instance |
| `ExceedanceProbability.from_simulation(results, **kw)` | instance (classmethod) |
| `ep.aep(loss)` / `ep.oep(loss)` | `NDArray` probability |
| `ep.aep_empirical(loss)` / `ep.oep_empirical(loss)` | `NDArray`, empirical estimator only |
| `ep.return_period(loss, kind="aep"\|"oep")` | `NDArray`, years |
| `ep.loss_at_return_period(rp, kind="aep"\|"oep")` | `NDArray`, loss |
| `ep.curve(kind="aep", n_points=200)` | `pd.DataFrame [loss, probability, return_period]` |
| `ep.aal` | `float` |
| `ep.tail_fit(kind="aep")` | `(shape, loc, scale, threshold)` |

Full signatures: [API reference](../api/financial.md).
