# Glossary

Abbreviations and terms used across these pages, with the unit NatCat uses for each.

*Table: Abbreviations and terms, with the unit NatCat uses; "–" marks a dimensionless or unitless
term.*

| Term | Meaning | Unit |
|---|---|---|
| AAL | Average annual loss: the mean of the simulated annual losses | USD per year |
| AEP | Annual (aggregate) exceedance probability: probability that the total loss in a year exceeds a value | – (per year) |
| ATCF | NHC Automated Tropical Cyclone Forecasting format, the source of best tracks (B-deck) and forecasts (A-deck) | – |
| BI | Business interruption, OED coverage 4; its TIV is annualised | USD |
| ELT | Event loss table: one row per event, location and coverage | USD |
| EP curve | Exceedance-probability curve: loss against AEP or OEP | USD vs – |
| Factor error | Typical modelled / observed ratio, \(10^{\text{RMSE}}\) of the \(\log_{10}\) ratios; 1.0 is perfect | – |
| GPD | Generalised Pareto distribution, fitted to the losses above `tail_quantile` to extrapolate the EP tail | – |
| Ground-up / gross loss | Loss before / after location deductibles and limits | USD |
| Intensity basis | Which wind a number is: `marine_1min` (over-water 1-min sustained, the default), `land_sustained_1min` or `land_gust_3s`; a damage curve is only valid on the basis it was calibrated on | – |
| kt | Knot, 1 nautical mile per hour (0.514 m/s); all wind speeds are 1-min sustained at 10 m unless a gust is stated | kt |
| LitPop | CLIMADA's gridded asset-value dataset (nightlights × population) | USD per tile |
| MDR | Mean damage ratio: expected loss as a fraction of the exposed value | – (0–1) |
| nm | Nautical mile (1.852 km), the unit of RMW and wind radii | nm |
| OED | Oasis Open Exposure Data, the exposure standard whose column names and codes NatCat uses verbatim | – |
| OEP | Occurrence exceedance probability: probability that the largest single event in a year exceeds a value | – (per year) |
| POI | Period of indemnity: the maximum number of BI days paid (`BIPOI`) | days |
| RMW | Radius of maximum wind: distance from the storm centre to the strongest wind | nm |
| Return period | \(1 / \text{probability}\) of an AEP or OEP value | years |
| Saffir–Simpson category | Hurricane category 1–5 by 1-min sustained wind (64, 83, 96, 113, 137 kt thresholds) | – |
| TIV | Total insured value of one coverage at one location | USD |
| \(v_{\text{thresh}}\), \(v_{\text{half}}\) | Emanuel (2011) damage-curve parameters: the wind below which damage is zero, and the wind at which MDR is 0.5 | kt |
| Wind radii | Maximum extent of 34, 50 and 64 kt winds per storm quadrant in the best track | nm |

For the modelling vocabulary behind these terms (portfolio, location, coverage, model class,
site coefficient), see [Concepts & workflow](../user-guide/concepts.md) and
[Data model](../user-guide/data-model.md).
