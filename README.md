# Budget Submission Checker

When 40 budget owners type numbers into a planning model, mistakes happen. An extra zero. A missing zero. A minus sign. The full year typed into one month. These usually get found late, in review, or not at all.

Budget Submission Checker reads the submitted budget next to last year's actuals and lists the lines to fix before review. Every flag has a plain reason.

## Checks

- Blank key field (Error): cost center, account or period is blank
- Budget not a number (Error): blank, or text such as `12,000` typed as a string
- Duplicate row (Error): same cost center, account and period twice
- Cost center not submitted (Error): an expected cost center has no rows
- Sign flipped (Error): budget has the opposite sign to last year
- Possible extra zero / missing zero (Error): the month is about 10 times, or about one tenth of, last year
- Year in one month (Error): one month holds 80% or more of the line, when last year was spread out
- Unusual change vs last year (Warning): the month is far from the normal budget-to-last-year ratio and from the line's other months, but not near 10x or 1/10
- Empty line (Warning): no budget where last year had spend
- Large annual change (Info): the line moves more than 50% against last year

The month checks use a robust z-score: the log of budget over last year, compared with the median of all lines, scaled by the median absolute deviation. One very wrong number does not move the median, so it stands out. Each flagged month is then compared with its own line's other months, so a line that moved as a whole (a new team, say) is reported once as a large annual change, not as 12 month flags. Lines with no last year use the line checks only.

## Install

```
pip install -e .
```

## Run the demo

```
budget-submission-checker demo --out demo_data
```

The demo builds 40 cost centers x 6 accounts x 12 months, plants 40 errors (10 of each type), runs the checks and scores the result.

## Demo output

`docs/demo` holds the output of `budget-submission-checker demo --out docs/demo`: `budget.csv`, `planted_errors.csv`, and `outputs/issues.csv` and `outputs/summary.md`. On this sample all 40 planted errors are caught and no clean line is flagged as an Error. All names and numbers are synthetic.

## Run on your file

```
budget-submission-checker run --budget budget.csv --cost-centers expected_ccs.txt --out outputs
```

Input columns: `Cost_Center, Account, Period, Budget`, plus `Prior` (last year actual for the same month) when you have it. Most planning tools can export a sheet to this shape.

`--cost-centers` is optional: a text file with one expected cost center per line.

Output:

- `issues.csv`: one row per issue, errors first, with the reason
- `summary.md`: counts by check and the cost centers with most errors

Exit codes: 0 when there are no Errors, 1 when there are, 2 for an input error. So it can run as a step after each submission deadline.

## Known limits

- Built for monthly data. The year-in-one-month rule needs 6 or more periods a line, so it does not run on quarterly data.
- The robust z-score needs at least 10 month rows with last year values to run.
- The limits (`z_limit`, `one_month_share`, `line_change_limit`, `zero_band_low`, `zero_band_high`, `min_spread`) are starting values in `Settings` in `budget_check/core.py`. Tune them on one past cycle.
- It finds typing errors. It does not judge whether a budget is reasonable.

## Robustness

The single demo run shows 40 of 40. To see whether that holds, `bench/robustness.py` rebuilds the demo with seeds 1-100 and adds extra random noise to every budget cell (each cell multiplied by a factor around 1 with the given standard deviation).

```
python bench/robustness.py --seeds 100
```

Result for 1.2.0 (the same as 1.1.0):

| Extra noise | Planted | Caught | Recall | Clean lines flagged Error (of 20,000) |
|---|---|---|---|---|
| 0% | 4,000 | 4,000 | 100.0% | 0 |
| 10% | 4,000 | 4,000 | 100.0% | 0 |
| 20% | 4,000 | 3,979 | 99.5% | 10 |
| 30% | 4,000 | 3,871 | 96.8% | 840 |

Same runs on 1.0.0: 3,999, 3,985, 3,852 and 3,648 caught, with 0, 0, 7 and 482 clean lines flagged.

At 30% noise most of the "clean" flags are not checker mistakes: the added noise itself pushes some clean cells to a fifth of their level (753 missing-zero flags) or below zero (101 sign flips). Sign flips and year-in-one-month are caught at every noise level. Remaining misses are x10 or /10 typos whose ratio lands outside 5x-20x because of the noise.

These are synthetic numbers. They show how the checks behave, not how they will do on a given company's data.

## Benchmark

`docs/benchmark.md` has the full report: right check and right month for each planted error type, comparison with a fixed 5x rule and a plain z-score, a test with real step changes on clean lines, and run time. Reproduce it with:

```
python bench/benchmark.py --seeds 100
```

In short: on the demo data all three methods catch the planted errors. When some clean lines have a real step change (a whole year at 3x to 8x last year), the fixed rule flags 1,593 clean lines as errors and the plain z-score 1,158, out of 20,000. The checker flags none.

## Documentation

`docs/guide.md` covers the input format, options, Python use, how to read the output, how the checks work and how to tune the limits.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest -q
```

`tests/test_check.py` covers each check. `tests/test_independent.py` was written against this README rather than the code, and covers cases the demo does not produce: a file built with one flat uplift, new lines with no last year, credit lines stored as negatives, Excel CSV files, blank keys, quarterly data, empty files, row order and step changes.

## Background

The method comes from an earlier notebook experiment that tested it on the same kind of synthetic data in Google Colab.

## License

Copyright (c) 2026 Krishna Singh. All rights reserved.

You may read this code and run it for your own learning and evaluation. You may not redistribute it, sell it or reuse it in other software without written permission. See [LICENSE](LICENSE).
