# Quickstart

Run Hurricane Michael (2018) from best track to a mapped loss footprint.

```python
from natcat import plotting
from natcat.exposure import synthetic_portfolio
from natcat.hazards import TropicalCycloneHazard
from natcat.loss import LossCalculator
from natcat.tracks import load_best_track
from natcat.vulnerability import EmanuelVulnerability

# 1. Track: downloads bal142018.dat into NATCAT_DATA_DIR on first use.
track = load_best_track(2018, "al", "14")

# 2. Hazard: parametric wind field along the track, fitted to observed NHC wind radii.
hazard = TropicalCycloneHazard(track)

# 3. Vulnerability: the calibrated Emanuel (2011) damage function.
vulnerability = EmanuelVulnerability.calibrated()

# 4. Exposure: 500 random locations in the Florida Panhandle.
portfolio = synthetic_portfolio(n=500, bounds=(28.0, 31.5, -87.5, -83.5), seed=42)

# 5. Loss: intensity -> damage ratio -> loss, per location.
calculator = LossCalculator(hazard, vulnerability)
result = calculator.compute(portfolio)

print(f"Total insured value:  ${portfolio['tiv'].sum():,.0f}")
print(f"Ground-up loss:       ${calculator.total_loss:,.0f}")
print(f"Mean damage ratio:    {result['damage_ratio'].mean():.3f}")

# 6. Map the damage on the portfolio.
plotting.plot_footprint(result, extent=(-87.5, -83.5, 28.0, 31.5), portfolio=portfolio, track=track)
```

`load_best_track(year, basin, storm_number)` maps to the NHC ATCF identifier (`AL142018`) and
returns a processed 5-minute track. For the uncalibrated per-construction curve, replace step 3
with `WindVulnerability(construction_type="Masonry")` from `natcat.vulnerability`.

`result` is the portfolio (`location_id`, `latitude`, `longitude`, `tiv`, `construction`) plus
`intensity` (kt), `damage_ratio` (0–1) and `loss` (USD). See
[Data model](../user-guide/data-model.md) for all columns.

![Modelled damage ratio for Hurricane Michael](../assets/figures/michael_footprint.png#only-light){ width="100%" }
![Modelled damage ratio for Hurricane Michael](../assets/figures/michael_footprint_dark.png#only-dark){ width="100%" }
*Figure: modelled damage ratio (loss / TIV, 0–1) of Hurricane Michael (2018) on LitPop exposure
tiles with the calibrated marine curve, the published version of step 6. It uses a spline track
and LitPop rather than the 500 synthetic locations above, so its total ($6.39 B) differs from what
the script prints.*

## Next steps

- [Single-event loss](../user-guide/single-event-loss.md): track options, time-evolving loss
  (`compute_history`), animations, the opt-in land surface.
- [Stochastic event set](../user-guide/stochastic-event-set.md): synthetic catalog and
  multi-year simulation with `LossSimulator`.
- [Financial metrics](../user-guide/financial-metrics.md): AEP, OEP, return periods and AAL.
- [Data-centre portfolios](../user-guide/data-centre-portfolio.md): OED exposure and per-coverage
  loss.
- [Examples](../notebooks/01_single_event_loss.ipynb): complete notebooks.
