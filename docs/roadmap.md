# Roadmap

Planned work, roughly in priority order.

## Hazard

- Intensity-conditioned radius of maximum wind in the stochastic model. The current random walk
  makes the loss tail too heavy.
- A storm-size predictor. Intensity and RMW alone leave a factor of 1.54 scatter on observed wind
  radii.
- Validate the [land surface](methodology/land-surface.md)'s spatial and directional pattern
  (non-airport mesonets, the WeatherFlow coastal network, FCMP towers, post-storm damage
  footprints). Only its level is validated today.
- Make the land surface the default once its pattern is validated. The seven calibration storm
  totals cannot tell the marine and land bases apart.
- Validate the stochastic event set against the historical record: landfall rates by coast
  segment, landfall intensity and the RMW distribution (see the
  [validation summary](validation.md)).
- Storm surge; East and West Pacific basins.

## Vulnerability

- A damage curve with more shape. The one-parameter cubic sits a factor 1.6 below the Hazus
  residential curve at 100 mph gusts and 2.5–3 below at 120–150 mph, and Michael stays
  under-modelled.
- OED-native calibration cases: the curve library's per-occupancy curves are transferred Hazus
  analogues, not fitted to claims.
- Data centres: a cooling/make-up-water term, generator and transfer-switch reliability, and a
  ring-of-points grid-outage estimate.

## Financial

- Reinsurance structures (excess-of-loss layers, quota share) on the event loss table.
