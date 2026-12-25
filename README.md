# Budget Submission Checker

When 40 budget owners type numbers into a planning model, mistakes happen. An extra zero. A missing zero. A minus sign. The full year typed into one month. Two digits the wrong way round. These usually get found late, in review, or not at all.

Budget Submission Checker reads the submitted budget next to last year's actuals and lists the lines to fix before review. Every flag has a plain reason.

## Checks

- Blank key field (Error): cost center, account or period is blank
- Budget not a number (Error): blank, or text such as `12,000` typed as a string
- Duplicate row (Error): same cost center, account and period twice
- Cost center not submitted (Error): an expected cost center has no rows
- Sign flipped (Error): budget has the opposite sign to last year
- Possible extra zero / missing zero (Error): the month is about 10 times, or about one tenth of, last year
- Year in one month (Error): one month holds 80% or more of the line, when last year was spread out
- Possible swapped digits (Error): the month does not fit its line, and it does when two neighbouring digits change places (31,500 for 13,500)
- Possible months shifted (Error): the first month is empty and all later months are filled, when last year had every month
- Possible wrong unit (Error): the whole line is about 100 or 1,000 times too small or too large, for example typed in lakh
- Same numbers as another line (Error): all months are equal to another line that fits its own last year, and this one does not. Without last year it is a Warning
- Unusual change vs last year (Warning): the month is far from the normal budget-to-last-year ratio and from the line's other months, but not near 10x or 1/10
- Empty line (Warning): no budget where last year had spend
- Large annual change (Info): the line moves more than 50% against last year

When the file has a `Comment` column, the checker reads it. An extra zero, a missing zero, a year in one month or a shifted line becomes a Warning when the comment gives a reason, such as "one-time migration". The reason is shown next to the flag, and nothing is removed from the list. A month at almost exactly ten times its usual level stays an Error, and so do flipped signs, swapped digits, wrong units and copied lines.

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

Input columns: `Cost_Center, Account, Period, Budget`, plus `Prior` (last year actual for the same month) and `Comment` (what the budget owner wrote) when you have them. Most planning tools can export a sheet to this shape.

`--cost-centers` is optional: a text file with one expected cost center per line.

Output:

- `issues.csv`: one row per issue, errors first, with the reason
- `summary.md`: counts by check and the cost centers with most errors

Exit codes: 0 when there are no Errors, 1 when there are, 2 for an input error. So it can run as a step after each submission deadline.

## Known limits

- Built for monthly data. The year-in-one-month rule needs 6 or more periods a line, so it does not run on quarterly data.
- The robust z-score needs at least 10 month rows with last year values to run.
- The limits (`z_limit`, `one_month_share`, `line_change_limit`, `zero_band_low`, `zero_band_high`, `min_spread`) are starting values in `Settings` in `budget_check/core.py`. Tune them on one past cycle.
- The months-shifted check needs periods that sort as text, such as `2027-01` or `202701`. With names such as `Jan` it does not run.
- A budget that really starts one month later on a running line looks the same as a shifted line.
- A swap that changes the month by little is not found. The month then looks like normal movement.
- A pasted line is found only while the line it came from is unchanged in the file.
- A real one-time cost of five to twenty times the usual month looks like an extra zero and is flagged as one, unless a comment explains it.
- The comments are matched with a list of English words, not understood. Give your own list with `--comment-words words.txt`, one word per line.
- A typing error with a good reason in the comment can become a Warning. So read the Warnings that show a comment.
- It finds typing errors. It does not judge whether a budget is reasonable.

## Robustness

The single demo run shows 40 of 40. To see whether that holds, `bench/robustness.py` rebuilds the demo with seeds 1-100 and adds extra random noise to every budget cell (each cell multiplied by a factor around 1 with the given standard deviation).

```
python bench/robustness.py --seeds 100
```

Result for 1.4.0 (the same as 1.3.0, this data has no comments):

| Extra noise | Planted | Caught | Recall | Clean lines flagged Error (of 20,000) |
|---|---|---|---|---|
| 0% | 4,000 | 4,000 | 100.0% | 0 |
| 10% | 4,000 | 4,000 | 100.0% | 2 |
| 20% | 4,000 | 3,979 | 99.5% | 37 |
| 30% | 4,000 | 3,874 | 96.9% | 891 |

1.2.0 flagged 0, 0, 10 and 840 clean lines in the same runs. The added flags since 1.3.0 are mostly swapped digits: with more noise, a swap fits by chance more often.

Same runs on 1.0.0: 3,999, 3,985, 3,852 and 3,648 caught, with 0, 0, 7 and 482 clean lines flagged.

At 30% noise most of the "clean" flags are not checker mistakes: the added noise itself pushes some clean cells to a fifth of their level (753 missing-zero flags) or below zero (101 sign flips). Sign flips and year-in-one-month are caught at every noise level. Remaining misses are x10 or /10 typos whose ratio lands outside 5x-20x because of the noise.

These are synthetic numbers. They show how the checks behave, not how they will do on a given company's data.

## Benchmark

`docs/benchmark.md` has the full report: right check and right month for each planted error type, comparison with a fixed 5x rule and a plain z-score, a test with real step changes on clean lines, and run time. Reproduce it with:

```
python bench/benchmark.py --seeds 100
```

In short: on the demo data all three methods catch the planted errors. When some clean lines have a real step change (a whole year at 3x to 8x last year), the fixed rule flags 1,593 clean lines as errors and the plain z-score 1,158, out of 20,000. The checker flags none.

## A harder test

The demo has four kinds of mistakes and quiet data. The [budget error benchmark](https://github.com/krishnafitech/browser-lab-runner/tree/main/benchmarks/budget_errors) has eight kinds, accounts with their own noise, and 100 real changes for every 60 mistakes. Average of its 20 test files, 500 lines each:

| Version | F1 | Errors found | False flags for each file |
|---|---|---|---|
| 1.2.0 | 0.542 | 51% | 21.7 |
| 1.3.0 | 0.778 | 87% | 22.1 |
| 1.4.0, reads the comments | 0.822 | 87% | 14.8 |

```
python bench/budget_errors.py --lab ../browser-lab-runner
```

Found by kind in 1.4.0: sign flipped, year in one month and months shifted 100%, typed in lakh 99%, extra and missing zero 96%, line pasted twice 64%, digits swapped 42%. Of the one-time costs, 35% are still taken for an extra zero, down from 77% in 1.3.0.

In the benchmark no typing error has a good reason in its comment, which is kinder than real life. So I tried two changes on the same files:

| Change | F1 | Errors found | False flags for each file |
|---|---|---|---|
| No comments (`--no-comments`) | 0.778 | 87% | 22.1 |
| Other sentences in the comments (`--other-words`) | 0.803 | 86% | 17.5 |
| 30% of the typing errors have a good reason (`--reasons 0.3`) | 0.798 | 83% | 14.8 |

The benchmark data was written by the author of this checker, and the four checks and the comments were added after its first result. The limits were chosen on its practice files and on other seeds of the demo. The test files were scored once for each version.

## Documentation

`docs/guide.md` covers the input format, options, Python use, how to read the output, how the checks work and how to tune the limits.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest -q
```

`tests/test_check.py` covers the first checks and `tests/test_line_mistakes.py` the four of 1.3.0, with cases that must not be flagged. `tests/test_comments.py` covers the comments. `tests/test_independent.py` was written against this README rather than the code, and covers cases the demo does not produce: a file built with one flat uplift, new lines with no last year, credit lines stored as negatives, Excel CSV files, blank keys, quarterly data, empty files, row order and step changes.

## Background

The method comes from an earlier notebook experiment that tested it on the same kind of synthetic data in Google Colab.

## License

Copyright (c) 2026 Krishna Singh. All rights reserved.

You may read this code and run it for your own learning and evaluation. You may not redistribute it, sell it or reuse it in other software without written permission. See [LICENSE](LICENSE).
