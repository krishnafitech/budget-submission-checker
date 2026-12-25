# User guide

This guide covers how to prepare the input, run the checker, read the output and tune it. The README has the short version.

## 1. Prepare the input

One CSV, one row per cost center, account and month.

| Column | Required | What goes in it |
|---|---|---|
| Cost_Center | Yes | Cost center code. Read as text, so leading zeros stay. |
| Account | Yes | Account code or name. Read as text. |
| Period | Yes | Month, for example `2027-01`. Read as text. |
| Budget | Yes | Submitted amount. A plain number, no thousands separators. |
| Prior | No | Last year's actual for the same cost center, account and month. |
| Comment | No | What the budget owner wrote. For a comment on the whole line, repeat it on each month. |

Notes:

- Spaces around codes are removed before the checks, so `CC01` and ` CC01 ` are the same key.
- A CSV saved from Excel as "CSV UTF-8" works.
- Extra columns are kept out of the checks and do not need to be removed.
- Without `Prior`, only the blank, number, duplicate, missing cost center, year-in-one-month and same-numbers checks run.
- Most planning tools can export a sheet in this shape, or as a grid with months as columns that can be unpivoted to it.

## 2. Run it

```
budget-submission-checker run --budget budget.csv --out outputs
```

Options:

- `--cost-centers expected_ccs.txt`: text file with one expected cost center per line. Blank lines are skipped. Any cost center in the list with no rows is an Error.
- `--comment-words words.txt`: your own words for the Comment column, one per line, in place of the built-in English list. A word matches the beginning of a word in the comment.
- `--z-limit 4`: the robust z-score limit for month checks. Lower finds more, higher finds less.

From Python:

```python
from budget_check.core import Settings, check, load, summary

df = load("budget.csv")
issues = check(df, Settings(z_limit=4.0, expected_cost_centers=["CC01", "CC02"]))
print(summary(issues, len(df)))
```

## 3. Read the output

`issues.csv` has one row per issue, Errors first, then Warnings, then Info, then by cost center, account and period.

| Column | Meaning |
|---|---|
| Cost_Center, Account | The line |
| Period | The month, or `All` for a line-level check |
| Check | Which check fired |
| Severity | Error, Warning or Info |
| Detail | The reason, with the numbers behind it |
| Budget | The month amount, or the line total for `All` |

How to use the severities:

- Error: almost always a typing mistake. Send back to the budget owner before review.
- Warning: a month far from normal that does not look like a typo. Ask the owner.
- Warning with a comment: it looks like a typing mistake, and the owner gave a reason. Read the comment and decide.
- Info: a line that moved more than 50% against last year. Useful for the reviewer, not a mistake by itself.

`summary.md` has the counts by check and the cost centers with the most errors.

Exit codes: 0 no Errors, 1 Errors found, 2 input problem (missing file or columns). A scheduler can use the exit code to decide whether to send the file back.

## 4. How the month checks work

1. For each month with a last year value, take `log(|budget| / |last year|)`.
2. Take the median across the file and the median absolute deviation (MAD), scaled by 1.4826. The MAD has a floor (`min_spread`, 0.05) so a file built with one flat uplift is still checked.
3. The robust z-score is `(value - median) / MAD`. Months above `z_limit` (4) go to step 4.
4. The month is compared with its own line's usual ratio (the median of the line's other months, or the file median when the line has fewer than 3 other months):
   - 5x to 20x the usual level: Possible extra zero (Error)
   - 1/20 to 1/5 of the usual level: Possible missing zero (Error)
   - In line with the line's other months: the whole line moved, so no month flag. The line check reports it once as Large annual change.
   - Anything else that is far away: Unusual change vs last year (Warning)

The median and MAD are not moved by a few wrong cells, so a single x10 typo does not hide itself or others.

Swapped digits work on their own. A month is a candidate when it is more than `swap_limit` (5) times the usual movement of its account away from its line's level. It is reported when changing the places of two neighbouring digits brings it within `swap_fit` (1) times that movement. Such a month gets no other month flag.

Line checks:

- Year in one month: one month holds 80% or more of the line, the line has 6 or more months, and last year no month held more than 30% (or the line has no last year).
- Months shifted: the first month is 0, all later months are filled, and last year had every month. Needs periods that sort as text, such as `2027-01`.
- Wrong unit: the line's usual ratio to last year is about 1/1,000, 1/100, 100 or 1,000 times that of the file, give or take a factor of 2.5. Needs 6 months with last year values.
- Same numbers: all months are equal to another line, with at least 6 months filled. With last year, the line that fits worse is an Error. When both fit, nothing is reported. Without last year, the second line is a Warning, unless the months are flat.
- Empty line: no budget on a line that had spend last year.
- Large annual change: the line total moves more than 50% against last year.

## 5. Tune it

All limits are in `Settings` in `budget_check/core.py`:

| Setting | Default | Effect |
|---|---|---|
| z_limit | 4.0 | Month z-score limit |
| zero_band_low, zero_band_high | 5.0, 20.0 | Band for extra zero and missing zero |
| min_spread | 0.05 | Floor for the robust spread |
| swap_limit, swap_fit | 5.0, 1.0 | How far off a month must be, and how well the swapped number must fit |
| unit_factors, unit_tolerance | (100, 1000), 2.5 | Which factors count as another unit, and how close |
| copy_margin | 0.2 | How much worse than its twin a copied line must fit last year |
| change_words | English list | Words that make a comment a reason |
| exact_ten | 0.05 | How close to exactly 10x or 1/10 a month must be to stay an Error whatever the comment says |
| one_month_share | 0.8 | Share of the year in one month that is flagged |
| prior_spread_share | 0.3 | Last year's largest month share below which year-in-one-month runs |
| line_change_limit | 0.5 | Annual change that is reported as Info |
| min_prior | 0.01 | Last year values below this count as no last year |

A good way to tune: run the checker on one past submission where you know what was fixed in review, then adjust `z_limit` until the Errors match what reviewers found.

## 6. Limits

- Built for monthly data. Year-in-one-month needs 6 or more periods a line.
- The month checks need at least 10 month rows with last year values.
- It finds typing errors. It does not judge whether a budget is reasonable.
- Results in `docs/benchmark.md` are on synthetic data.
