# Benchmark report

Version 1.2.0. Seeds 1-100. Each seed builds 40 cost centers x 6 accounts x 12 months (240 lines, 2,880 rows) and plants 40 errors, 10 of each type, on 40 different lines. That gives 4,000 planted errors and 20,000 clean lines in total.

All data is synthetic. These figures show how the checks behave on known errors. They do not predict results on a given company's data.

Reproduce with `python bench/benchmark.py --seeds 100`.

## 1. Right check, right month

The demo score counts a planted error as caught when its line has any Error. This stricter count needs the matching check on the planted month (for year-in-one-month, a line flag that names the planted month).

| Planted error | Planted | Caught with the right check and month | Rate |
|---|---|---|---|
| Extra zero (x10) | 1,000 | 1,000 | 100.0% |
| Missing zero (/10) | 1,000 | 1,000 | 100.0% |
| Sign flipped | 1,000 | 1,000 | 100.0% |
| Full year in one month | 1,000 | 1,000 | 100.0% |

Clean lines flagged as Error: see section 2 (0% noise row). Across the same 20,000 clean lines the checker also raised 3 Warnings and 0 Info notes.

## 2. Against two simple baselines, with extra noise

Extra noise multiplies every budget cell by a random factor around 1 with the given standard deviation. It makes clean data look more like a real submission, where months move for real reasons.

- Fixed 5x rule: Error when a month is above 5x or below 1/5 of last year, or has the opposite sign.
- Plain z-score: mean and standard deviation of log(budget / last year), limit 3, plus the sign check and a flag on months budgeted at zero.

| Extra noise | Method | Planted | Caught | Recall | Clean lines flagged Error |
|---|---|---|---|---|---|
| 0% | This checker | 4,000 | 4,000 | 100.0% | 0 of 20,000 |
| 0% | Fixed 5x rule | 4,000 | 4,000 | 100.0% | 0 of 20,000 |
| 0% | Plain z-score | 4,000 | 4,000 | 100.0% | 0 of 20,000 |
| 10% | This checker | 4,000 | 4,000 | 100.0% | 0 of 20,000 |
| 10% | Fixed 5x rule | 4,000 | 4,000 | 100.0% | 0 of 20,000 |
| 10% | Plain z-score | 4,000 | 4,000 | 100.0% | 0 of 20,000 |
| 20% | This checker | 4,000 | 3,979 | 99.5% | 10 of 20,000 |
| 20% | Fixed 5x rule | 4,000 | 3,994 | 99.9% | 10 of 20,000 |
| 20% | Plain z-score | 4,000 | 3,999 | 100.0% | 165 of 20,000 |
| 30% | This checker | 4,000 | 3,871 | 96.8% | 840 of 20,000 |
| 30% | Fixed 5x rule | 4,000 | 3,947 | 98.7% | 786 of 20,000 |
| 30% | Plain z-score | 4,000 | 3,981 | 99.5% | 1,435 of 20,000 |

On this data the two baselines do as well as the checker on recall, and slightly better at 30% noise. The demo lines all sit near last year, which is the easy case for a fixed rule. The checker's lower recall at high noise comes from x10 and /10 typos whose ratio the noise pushes outside the 5x-20x band. At 30% noise part of the clean-line count is the noise itself: it pushes some clean cells below a fifth of their level or below zero, which all three methods flag.

Two things the line-level count does not show: the baselines say only that a month looks wrong, while the checker names the error type and month (section 1). And the baselines treat every big move as an error, which section 3 tests.

## 3. Real step changes

Same demo data, no extra noise, but on each seed 20 clean lines get a real step change: every month budgeted at 3x to 8x last year, as with a new team or a new program. These lines have no typo.

| Method | Planted | Caught | Clean lines flagged Error | Warnings raised |
|---|---|---|---|---|
| This checker | 4,000 | 4,000 | 0 of 20,000 | 0 |
| Fixed 5x rule | 4,000 | 4,000 | 1,593 of 20,000 | none (Errors only) |
| Plain z-score | 4,000 | 4,000 | 1,158 of 20,000 | none (Errors only) |

The baselines flag the step-change lines as errors, month by month. The checker compares each month with the line's own other months, so a line that moved as a whole is reported once as "Large annual change" (Info), and a x10 typo on such a line is still named as an extra zero.

## 4. Run time

Best of three runs of `check()` on one machine (Python 3.13.18, pandas 3.1.2, numpy 2.5.5).

| Rows | Seconds |
|---|---|
| 2,880 | 0.06 |
| 72,000 | 1.24 |
| 144,000 | 2.45 |

## 5. Cases covered by tests

`tests/test_independent.py` covers cases the demo data does not produce:

- A file built with one flat uplift on every line (the robust spread is zero)
- New lines with no last year, and lines that were paid in one month last year too
- Credit lines stored as negative numbers, zero budget months, blank last-year cells
- A whole line budgeted at 5x last year, with and without a x10 typo on one month
- CSV saved from Excel with a byte order mark, cost center codes with leading zeros
- Blank keys given as spaces or Python None, keys with extra spaces
- Quarterly data, very small files, empty files
- Row order in the file does not change the output
- The command line with a cost center list that has blank lines, and a missing input file
