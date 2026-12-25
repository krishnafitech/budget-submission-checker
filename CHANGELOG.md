# Changelog

## 1.4.0 (25 Dec 2026)

- New: an optional `Comment` column. When the comment gives a reason, an extra zero, a missing zero, a year in one month or a shifted line is a Warning and not an Error, and the comment is shown in the reason. Files without the column give the same result as before.
- A comment counts for its own month. For checks on the whole line, any comment of the line counts. A year in one month needs a word such as "yearly", a shifted line a word such as "starts".
- A month at almost exactly 10x or 1/10 (within 5%) stays an Error. So do flipped signs, swapped digits, wrong units and copied lines.
- New option `--comment-words` and settings `change_words` and `exact_ten`.
- On the public benchmark F1 goes from 0.778 to 0.822, with 14.8 false flags for each file in place of 22.1. With 30% of the typing errors carrying a good reason it is 0.798.
- Note for schedulers: a file whose flags are all explained now ends with exit code 0.

## 1.3.0 (25 Dec 2026)

- New check: Possible swapped digits (Error). A month that does not fit its line, and does when two neighbouring digits change places. It uses the usual movement of the account, so a noisy account needs a larger jump.
- New check: Possible months shifted (Error). The first month is empty and all later ones are filled, when last year had every month.
- New check: Possible wrong unit (Error). The whole line is about 100 or 1,000 times too small or too large.
- New check: Same numbers as another line (Error, or Warning without last year). The line that fits last year worse is reported, with the name of the other one.
- Change: a line with one of these errors is reported once. Its month flags and, for a wrong unit or a copy, its annual change are left out. In 1.2.0 a line typed in lakh was only an Info note.
- New `bench/budget_errors.py`: scores the checker on a public benchmark with eight kinds of mistakes. F1 goes from 0.542 to 0.778.
- Cost: more clean lines are flagged when the data is very noisy (37 in place of 10 of 20,000 at 20% noise), and a run takes about 1.6 times as long.

## 1.2.0 (17 Dec 2026)

- New `tests/test_independent.py`: 50 tests written against the README, not the code. They found four bugs, fixed here.
- Fix: when most lines carried the same uplift, the robust spread was zero and the month checks did not run at all, so a x10 typo was missed. The spread now has a floor (`min_spread`, default 0.05).
- Fix: on a file with a `Prior` column, a new line with no last year skipped the year-in-one-month check. It now runs, as it does on a file with no `Prior` column.
- Fix: blank keys passed from Python as `None` were not reported as "Blank key field".
- Fix: line totals could differ in the last decimal place with the row order of the file. Totals are now rounded to cents and ties sort by check name, so the same file in any order gives the same output.
- Change: a month that is in line with its own line's other months is no longer reported as "Unusual change vs last year". A line budgeted at 5x last year on every month gave 12 Warnings; it now gives one "Large annual change" (Info). Errors are not affected.
- New `bench/benchmark.py` and `docs/benchmark.md`: right check and month for each planted error, comparison with two simple baselines, a step-change test and run time.
- New `docs/guide.md`: input, options, Python use, output, method and tuning.

## 1.1.0 (17 Dec 2026)

- Fix: a x10 or /10 typo on a line that is budgeted well above or below last year could fall outside the fixed 6x-15x band and be reported as "Unusual change vs last year" (Warning) instead of an Error. Found by running the demo over seeds 1-200: seeds 34, 115 and 168 each missed one x10 typo, at 15.4x, 15.2x and 16.5x last year.
- The band is now measured against the line's own usual budget-to-last-year ratio (median of its other months), and is 5x-20x by default. Both limits are in `Settings` (`zero_band_low`, `zero_band_high`).
- New `bench/robustness.py`: runs the demo over many seeds and extra noise levels. Results are in the README.
- New tests for the case above. CI runs tests on Python 3.10, 3.12 and 3.13 and checks that the demo output matches `docs/demo` byte for byte.
- Issue text for zero checks now shows both the ratio to the line's usual level and to last year.

## 1.0.0 (16 Dec 2026)

- First release. Tested on the synthetic sample in docs/demo, with 40 planted errors. Not yet run on live data.
