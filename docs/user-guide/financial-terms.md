# Policy terms

Turn ground-up loss per coverage into gross loss by applying the OED location deductibles and
limits carried on a [`Portfolio`](data-model.md). The functions live in `natcat.financial.terms`;
`LossEngine` and `LossSimulator` call them automatically when the portfolio has terms.

## Example

```python
import numpy as np
from natcat.exposure import Portfolio
from natcat.financial import apply_location_terms, has_terms, terms_waterfall

portfolio = Portfolio.from_records(
    LocNumber=[1], Latitude=[30.0], Longitude=[-85.0],
    BuildingTIV=[1_000_000.0], ContentsTIV=[500_000.0],
    LocDed1Building=[50_000.0], LocLimit1Building=[200_000.0], LocDed6All=[25_000.0],
)
ground_up = {1: np.array([400_000.0]), 3: np.array([110_000.0])}

has_terms(portfolio)                                 # True
gross = apply_location_terms(ground_up, portfolio)   # {1: [183_871.0], 3: [101_129.0]}
terms_waterfall(ground_up, portfolio)                # portfolio totals at each stage
```

`terms_waterfall` returns one row per coverage with columns `coverage`, `ground_up`,
`after_deductible`, `after_limit` and `gross`, summed over the portfolio. `gross` can be below
`after_limit` because it includes the pro-rated site terms. When `has_terms(portfolio)` is false,
gross equals ground-up and the waterfall is skipped.

## OED fields read

*Table: OED location-term fields NatCat reads; amounts in the location currency, percentages as
fractions (0–1).*

| Field | Meaning |
|-------|---------|
| `LocDed1Building`, `LocDed2Other`, `LocDed3Contents`, `LocDed4BI` | Per-coverage deductible |
| `LocDedType1Building`, ... | `0` flat amount, `2` fraction of that coverage's TIV |
| `LocLimit1Building`, ... | Per-coverage limit; `0` means unlimited |
| `LocLimitType1Building`, ... | Same codes as the deductible types |
| `LocDed6All`, `LocDedType6All`, `LocLimit6All`, `LocLimitType6All` | Site-level terms; percentages apply to the sum of coverages 1–4 |
| `BuildingTIV`, `OtherTIV`, `ContentsTIV`, `BITIV` | TIVs behind percent-of-TIV terms |

Percentages are fractions: `LocDed1Building = 0.05` with type `2` is a 5 % deductible.

## Order of operations

For each location:

1. **Coverage deductible**: `net_c = max(ground_up_c - d_c, 0)`.
2. **Coverage limit**: `net_c = min(net_c, l_c)` where `l_c` is non-zero.
3. **Site deductible**: `S = sum(net_c)`, then `S' = max(S - d_6, 0)`.
4. **Site limit**: `S'' = min(S', l_6)` where `l_6` is non-zero.
5. **Pro-rating**: `gross_c = S'' * net_c / S`, or zero when `S = 0`.

Pro-rating keeps per-coverage gross additive to the site gross and guarantees
`0 <= gross_c <= ground_up_c`. All steps are vectorised over locations.

## Not supported

*Table: Policy terms NatCat does not apply and what happens instead; no units.*

| Term | Behaviour |
|------|-----------|
| Percent-of-loss deductibles and limits (type `1`) | `NotImplementedError` naming the `LocNumber` values and column |
| Other type codes (`3` and up) | `ValueError` |
| Franchise deductibles | Not modelled; a type `0` franchise behaves as an ordinary deductible |
| Account- and policy-level terms (`AccDed*`, `PolDed*`, layers) | Ignored |
| Reinsurance | Out of scope; treaties are meant to sit on the event loss table |
| Blanket, sublimit and step terms | Not modelled |

Before running an imported portfolio, check that its type codes are `0` or `2`.
