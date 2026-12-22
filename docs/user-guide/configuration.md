# Configuration

NatCat has no global settings object. It resolves one data directory, and every model parameter
is a keyword argument on the class or function that uses it.

## Data directory

`natcat.config.get_data_dir()` returns the first of:

1. the `NATCAT_DATA_DIR` environment variable;
2. `<repository root>/data`.

```bash
export NATCAT_DATA_DIR=/path/to/data
```

```python
from natcat.config import get_data_dir
print(get_data_dir())
```

Download and load functions (`download_best_track`, `download_archive`, `load_best_track`,
`prepare_inputs`) accept `data_dir=` to override this for one call. `SyntheticTCCatalog.fit`
takes the directory as its first argument.

## Parameters

*Table: Model parameters, where they are set and their defaults; winds in kt,
grid size in degrees.*

| Where | Parameter | Default | Meaning |
|---|---|---|---|
| `TropicalCycloneHazard` | `decay_exponent` | `None` | Rankine outer-decay exponent. `None` uses the relation fitted to observed wind radii, \(n = 0.55 + 0.27\,(v - 100)/100\) clipped to [0.3, 1.0]; a float forces one value |
| `TropicalCycloneHazard` | `asymmetry_factor` | `0.35` | Fraction of translation speed added asymmetrically (fitted to observed wind radii) |
| `TropicalCycloneHazard` | `vmax_includes_motion` | `True` | Treat the best-track maximum wind as already containing the motion term |
| `load_best_track`, `LossSimulator` | `freq` | `"5min"` | Track interpolation step |
| `EmanuelVulnerability` | `v_thresh_kt` / `v_half_kt` | `50.0` / `145.2` | Damage threshold (literature constant) and half-damage wind; `.calibrated()` ships `v_half_kt=163.0` |
| `WindVulnerability` | `threshold_kt` | `40.0` | Wind speed below which damage ratio is 0 |
| `WindVulnerability` | `params` | `CONSTRUCTION_PARAMS` | `v_50`/`k` per construction type |
| `SyntheticTCCatalog` | `grid_size` | `2.0` | Degrees per Markov grid cell |
| `SyntheticTCCatalog` | `land_decay` / `land_rmw_growth` | `None` (fitted `LandDecayModel`) / `1.02` | Inland wind decay and RMW growth |
| `ExceedanceProbability` | `tail_quantile` | `0.95` | Split between empirical curve and GPD tail |
| `CurveLibrary.load` | `path` | `$NATCAT_CURVES`, else the packaged library | Curve library location |

Each parameter is explained on its [methodology](../methodology/wind-field.md) page.

## Reproducibility

Stochastic components take a `seed` and never touch the global `numpy.random` state. The same
seed and fit input give identical catalogs and loss arrays.

```python
catalog = SyntheticTCCatalog(seed=42)
simulator = LossSimulator(catalog, portfolio, vulnerability, seed=7)
```

## Logging

Library code logs through `logging.getLogger("natcat...")` and never prints:

```python
import logging
logging.basicConfig(level=logging.INFO)
```

Long-running calls (`SyntheticTCCatalog.fit`, `SyntheticTCCatalog.generate`, `LossSimulator.run`)
take a `progress: bool` argument for a `tqdm` bar.
