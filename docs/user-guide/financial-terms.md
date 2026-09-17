# Financial terms

The vulnerability model produces **ground-up** loss per coverage. What an insurer actually pays is
the **gross** loss: ground-up after the deductibles and limits written on the location.
`natcat.financial.terms` applies those terms, reading them directly from the OED fields carried by
[`Portfolio`](data-model.md).

## OED fields read

| Field | Meaning |
|-------|---------|
| `LocDed1Building`, `LocDed2Other`, `LocDed3Contents`, `LocDed4BI` | Per-coverage deductible amount |
| `LocDedType1Building`, ... | Deductible type: `0` flat currency amount, `2` fraction of that coverage's TIV |
| `LocLimit1Building`, ... | Per-coverage limit amount; `0` means **unlimited** |
| `LocLimitType1Building`, ... | Limit type, same codes as the deductible types |
| `LocDed6All`, `LocDedType6All`, `LocLimit6All`, `LocLimitType6All` | Site-level (combined) terms |
| `BuildingTIV`, `OtherTIV`, `ContentsTIV`, `BITIV` | TIVs behind the percent-of-TIV terms |

Percentages are fractions, so `LocDed1Building = 0.05` with type `2` is a 5 % deductible.
The site TIV used by the coverage-6 terms is the sum of coverages 1&ndash;4.

## Order of operations

For every location, in this order:

1. **Coverage deductible.** `net_c = max(ground_up_c - d_c, 0)`, where `d_c` is either the flat
   amount or the fraction times that coverage's own TIV.
2. **Coverage limit.** `net_c = min(net_c, l_c)` wherever the limit amount is non-zero. A limit of
   `0` is unlimited, per the OED convention.
3. **Site deductible.** `S = sum(net_c)` over the coverages, then `S' = max(S - d_6, 0)`, with `d_6`
   flat or a fraction of the total TIV.
4. **Site limit.** `S'' = min(S', l_6)` when `l_6` is non-zero.
5. **Pro-rating.** `gross_c = S'' * net_c / S`, and zero for every coverage when `S = 0`.

Step 5 is what keeps the gross columns additive: the per-coverage gross values always sum to the
site gross, so a per-coverage report and a site report never disagree. It also guarantees
`0 <= gross_c <= ground_up_c` for every coverage, since each stage is monotone and
`S'' <= S`.

Everything is vectorised over locations; the cost is a few numpy passes per coverage.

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

has_terms(portfolio)                          # True -- the engine cannot skip the waterfall
gross = apply_location_terms(ground_up, portfolio)   # {1: [183_871.0], 3: [101_129.0]}
terms_waterfall(ground_up, portfolio)         # portfolio totals at each stage
```

`terms_waterfall` returns a DataFrame with one row per coverage and the columns `coverage`,
`ground_up`, `after_deductible`, `after_limit` and `gross` &mdash; the stages above, summed over the
portfolio. `gross` can sit below `after_limit` because it carries the pro-rated site terms.

## What is not supported

| Not supported | Behaviour |
|---------------|-----------|
| Percent-of-loss deductibles and limits (OED type `1`) | `NotImplementedError` naming the offending `LocNumber` values and the column |
| Any other type code (`3` and up: percent of other coverages, minimum/maximum deductibles, ...) | `ValueError` |
| Franchise deductibles | Not modelled; a franchise written as a type `0` deductible behaves as an ordinary excess deductible |
| Account- and policy-level terms (`AccDed*`, `PolDed*`, layer attachment and share) | Ignored; only location terms are read |
| Reinsurance of any kind (facultative, treaty, per-risk, catastrophe layers) | Out of scope; treaties are meant to sit on top of the event loss table |
| Blanket, sublimit and step terms | Not modelled |

These are tracked as follow-ups: the account/policy layer and a treaty layer on the ELT are
planned once the event loss table lands; the remaining OED type codes will be added when a test
portfolio needs them. Until then, validate an imported portfolio with `has_terms` and check that
the type codes in it are `0` or `2`.

## Where it runs

The terms are applied after the vulnerability step and before aggregation, so a per-event result
can carry both a ground-up and a gross figure. `has_terms(portfolio)` is false for a portfolio
written without any terms; the waterfall is then a no-op and can be skipped, with gross equal to
ground-up.
