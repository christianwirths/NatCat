# Exceedance probability

`ExceedanceProbability` summarises a simulated loss distribution (from `LossSimulator` /
`SimulationResults`) as exceedance-probability curves, return periods and average annual loss
(AAL). The curves are empirical below the 95th percentile and a generalised Pareto fit above it.

## AEP vs. OEP

- **AEP (annual exceedance probability):** \(P(\text{annual total loss} > x)\), from
  `annual_losses`, the sum of all event losses in each simulated year.
- **OEP (occurrence exceedance probability):** \(P(\text{largest single event in a year} > x)\),
  from `max_event_losses`, the largest event loss in each year (0 for years without loss).

AEP measures aggregate portfolio risk; OEP measures per-occurrence risk, e.g. for sizing a single
reinsurance layer.

## Empirical estimator

For \(N\) simulated years with losses \(\{L_1, \dots, L_N\}\) (annual totals for AEP, annual maxima
for OEP), the exceedance probability at \(x\) is the fraction of years above it:

\[
\hat{P}(L > x) = \frac{1}{N} \sum_{i=1}^{N} \mathbb{1}[L_i > x]
\]

It is unbiased at every \(x\), with relative standard error \(\sqrt{(1-p)/(Np)}\) at
exceedance probability \(p\): about 10 % at \(p\) = 0.1 and 32 % at \(p\) = 0.01 for
\(N\) = 1,000. It cannot resolve probabilities below about \(1/N\): a 1,000-year simulation
cannot directly estimate a 1-in-2,000-year loss.

## Generalised Pareto tail

Above a threshold \(u\) (`tail_quantile`, default the 95th percentile), NatCat fits a generalised
Pareto distribution (GPD, `scipy.stats.genpareto`) to the excesses \(L_i - u\). By the
Pickands–Balkema–de Haan theorem, threshold exceedances of a well-behaved distribution converge to
a GPD as the threshold rises.

\[
P(L > x) = P(L > u) \cdot \left(1 + \xi \frac{x - u}{\sigma}\right)^{-1/\xi}, \qquad x > u
\]

\(\xi\) (shape) and \(\sigma\) (scale) are the fitted parameters, and \(P(L > u)\) is the empirical
exceedance probability at \(u\), so the tail matches the empirical curve at the threshold. Below
\(u\) the empirical estimator is used. `ExceedanceProbability.aep` / `.oep` switch between the two
automatically and are vectorised over thresholds.

![AEP and OEP curves, empirical below the tail threshold and GPD above it](../assets/figures/ep_curves.png#only-light){ width="100%" }
![AEP and OEP curves, empirical below the tail threshold and GPD above it](../assets/figures/ep_curves_dark.png#only-dark){ width="100%" }
*Figure: annual exceedance probability (dimensionless, right axis return period in years) against
loss (USD) on log-log axes; the kink at the 95th percentile marks the empirical/GPD transition.*

## OEP is clipped to AEP

A year's largest event cannot exceed its total loss, so \(\text{OEP}(x) \le \text{AEP}(x)\) at
every loss level. The empirical curves satisfy this by construction, but the two tails are
independent GPD fits and can cross beyond the sample. NatCat clips the OEP curve (and
`loss_at_return_period(kind="oep")`) to the AEP curve and logs a warning when the clip binds.

## Return period

\[
\text{RP}(x) = \frac{1}{P(L > x)}
\]

`return_period(loss, kind="aep"|"oep")` returns `np.inf` where the exceedance probability is zero.
`loss_at_return_period(rp, kind=...)` inverts the curve to give the 1-in-`rp`-year loss, the usual
way to quote a reinsurance attachment or exhaustion point.

## Average annual loss (AAL)

\[
\text{AAL} = \mathbb{E}[\text{annual total loss}] = \frac{1}{N}\sum_{i=1}^{N} L_i
\]

the mean of `annual_losses`: the technical (pure) premium for the modelled peril before loadings.

```python
from natcat.financial import ExceedanceProbability

ep = ExceedanceProbability.from_simulation(results, tail_quantile=0.95)
print(f"AAL: ${ep.aal:,.0f}")
oep_100 = float(ep.loss_at_return_period(100, kind="oep")[0])   # returns an array
print(f"1-in-100-year OEP loss: ${oep_100:,.0f}")
```

## References

- Coles, S. (2001). *An Introduction to Statistical Modeling of Extreme Values.* Springer Series in
  Statistics.
