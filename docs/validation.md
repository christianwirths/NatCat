# Validation summary

Each NatCat component is fitted or checked against observations of that component, never against
portfolio losses alone. This page collects the headline numbers in one table. The methods, the
per-storm results and the caveats are on the linked methodology pages and in
[Limitations & validation](methodology/limitations.md).

*Table: Observations each component is checked against and the headline error; factor errors are
dimensionless (typical modelled / observed ratio; see the [glossary](about/glossary.md)), wind
errors in m/s or kt as stated.*

| Component | Observations | Metric | Result | Details |
|---|---|---|---|---|
| Wind field | 5,254 NHC 34/50/64 kt wind radii from 131 Atlantic hurricanes, 2004–2020 | Typical factor error on the quadrant radius | 1.54× in sample; 1.54× in 4-fold cross-validation by storm | [Wind field](methodology/wind-field.md#fitting-the-wind-field-to-observed-wind-radii) |
| Land surface | 3,570 station–storm peak winds at 1,078 ASOS/AWOS stations, 24 storms | RMSE of the peak 1-min sustained wind | 4.07 m/s with the land surface; 8.33 m/s with the over-water wind unchanged | [Land surface](methodology/land-surface.md#validation-against-station-winds) |
| Land surface, gust | 3,276 station–storm peak gusts | RMSE of the peak 3-s gust | 4.96 m/s with the land surface; 6.49 m/s without | [Land surface](methodology/land-surface.md#validation-against-station-winds) |
| Storm loss | 7 wind-driven US landfalls (Andrew 1992, Charley 2004, Jeanne 2004, Wilma 2005, Michael 2018, Isaias 2020, Zeta 2020), GDP-normalised to 2018 | Typical factor error on storm loss | 2.43× in sample; 2.83× leave-one-out | [Calibration](methodology/calibration.md#validation) |
| Inland decay | 6,762 over-land fixes within 48 h of a landfall at ≥ 34 kt (709 storms, 1900–2020) | RMSE of the maximum sustained wind | 8.7 kt | [Stochastic track generator](methodology/stochastic-track-generator.md#inland-decay) |
| Stochastic event set | – | – | Not validated | [Stochastic track generator](methodology/stochastic-track-generator.md) |

## Reading the table

- **Level, not pattern.** The station comparison tests the level of the over-land wind. It does
  not test its spatial or directional pattern, which rests on the published roughness physics.
- **Seven storms.** The loss fit has one free parameter (\(v_{\text{half}}\)) and seven storms, so
  its out-of-sample error is the leave-one-out number, and the 90 % bootstrap interval of
  \(v_{\text{half}}\) is wide (139–188 kt). Michael is under-modelled by a factor of about 4
  (modelled / observed 0.26).
- **In-sample decay.** The inland decay RMSE is the residual of the fit, not an out-of-sample
  score.
- **Event set.** Landfall rates by coast segment, landfall intensity and the RMW distribution of
  the synthetic catalog have not been compared with the historical record. Treat EP curves and AAL
  from it as indicative.

## Sources

The numbers come from the files the calibration and validation scripts write:

*Table: Result files behind the validation numbers; paths relative to the repository root.*

| Numbers | File | Written by |
|---|---|---|
| Wind field | `docs/assets/data/wind_field_calibration.json` | `scripts/calibrate_wind_field.py` |
| Land surface | `docs/assets/data/land_wind_validation.json` | `scripts/validate_land_wind.py` |
| Storm loss | `docs/assets/data/calibration_result.json` | `scripts/calibrate.py` |
| Inland decay | `SyntheticTCCatalog(seed=42).fit(...).land_decay` on the 1900–2020 archive | `natcat.stochastic.LandDecayModel.fit` |
