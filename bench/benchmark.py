"""Benchmark report for the checker. Writes docs/benchmark.md.

Usage (from the repo root):
    python bench/benchmark.py --seeds 100 --out docs/benchmark.md

All data is synthetic (budget_check.demo.make). Run time figures depend on the machine.
"""
from __future__ import annotations

import argparse
import platform
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from budget_check import __version__  # noqa: E402
from budget_check.core import check  # noqa: E402
from budget_check.demo import ERRORS, make, score  # noqa: E402

EXPECTED = {
    "Extra zero (x10)": "Possible extra zero",
    "Missing zero (/10)": "Possible missing zero",
    "Sign flipped": "Sign flipped",
    "Full year in one month": "Year in one month",
}
NOISE = [0.0, 0.1, 0.2, 0.3]


def _noisy(seed: int, noise: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    df, truth = make(seed=seed)
    if noise:
        rng = np.random.default_rng(seed + 1000)
        df["Budget"] = (df["Budget"] * rng.normal(1, noise, len(df))).round(2)
    return df, truth


def _step_changes(seed: int, lines: int = 20) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Demo data where some clean lines have a real step change: the whole year budgeted at
    3x to 8x last year (new team, new program). No typo on those lines."""
    df, truth = make(seed=seed)
    rng = np.random.default_rng(seed + 2000)
    planted = set(zip(truth["Cost_Center"], truth["Account"]))
    keys = [k for k in df.groupby(["Cost_Center", "Account"]).groups if k not in planted]
    for i in rng.choice(len(keys), lines, replace=False):
        cc, ac = keys[i]
        mask = (df["Cost_Center"] == cc) & (df["Account"] == ac)
        df.loc[mask, "Budget"] = (df.loc[mask, "Budget"] * rng.uniform(3, 8)).round(2)
    return df, truth


def fixed_ratio_rule(df: pd.DataFrame) -> pd.DataFrame:
    """Baseline 1: a rule many teams write first. Error when the month is above 5x or below 1/5
    of last year, or has the opposite sign."""
    r = df["Budget"] / df["Prior"]
    bad = (r > 5) | (r.abs() < 0.2) | (r < 0)
    return df.loc[bad, ["Cost_Center", "Account", "Period"]].assign(Severity="Error")


def plain_z_score(df: pd.DataFrame, limit: float = 3.0) -> pd.DataFrame:
    """Baseline 2: classic z-score (mean and standard deviation) on log(budget / last year),
    plus the same sign check."""
    m = df[(df["Budget"] != 0) & (df["Prior"] != 0)]
    lr = np.log((m["Budget"] / m["Prior"]).abs())
    z = (lr - lr.mean()) / lr.std()
    bad = m[(z.abs() > limit) | (m["Budget"] * m["Prior"] < 0)]
    zero = df[(df["Budget"] == 0) & (df["Prior"] != 0)]   # months emptied by a year-in-one-month error
    return pd.concat([bad, zero])[["Cost_Center", "Account", "Period"]].assign(Severity="Error")


def exact_hits(issues: pd.DataFrame, truth: pd.DataFrame) -> dict:
    err = issues[issues["Severity"] == "Error"]
    out = {k: 0 for k in ERRORS}
    for t in truth.itertuples():
        hit = err[(err["Cost_Center"] == t.Cost_Center) & (err["Account"] == t.Account)
                  & (err["Check"] == EXPECTED[t.Planted])]
        hit = hit[hit["Detail"].str.contains(t.Period)] if t.Planted == "Full year in one month" \
            else hit[hit["Period"] == t.Period]
        out[t.Planted] += int(len(hit) > 0)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=100)
    ap.add_argument("--out", default="docs/benchmark.md")
    a = ap.parse_args()
    seeds = range(1, a.seeds + 1)
    clean = a.seeds * 200

    # 1. Exact attribution and warnings on the demo data without extra noise
    exact = {k: 0 for k in ERRORS}
    planted_by_type = {k: 0 for k in ERRORS}
    warn_clean = info_clean = 0
    for seed in seeds:
        df, truth = make(seed=seed)
        issues = check(df)
        for k, v in exact_hits(issues, truth).items():
            exact[k] += v
        for k in truth["Planted"]:
            planted_by_type[k] += 1
        planted_lines = set(zip(truth["Cost_Center"], truth["Account"]))
        other = issues[[x not in planted_lines for x in zip(issues["Cost_Center"], issues["Account"])]]
        warn_clean += int((other["Severity"] == "Warning").sum())
        info_clean += int((other["Severity"] == "Info").sum())

    # 2. Checker against two simple baselines, with extra noise
    methods = {"This checker": check, "Fixed 5x rule": fixed_ratio_rule, "Plain z-score": plain_z_score}
    table = []
    for noise in NOISE:
        for name, fn in methods.items():
            planted = caught = false = 0
            for seed in seeds:
                df, truth = _noisy(seed, noise)
                sc = score(fn(df), truth)
                planted += sc["planted"]
                caught += sc["caught"]
                false += sc["false_error_lines"]
            table.append((noise, name, planted, caught, false))

    # 3. Real step changes on clean lines
    steps = []
    for name, fn in methods.items():
        planted = caught = false = warn = 0
        for seed in seeds:
            df, truth = _step_changes(seed)
            issues = fn(df)
            sc = score(issues, truth)
            planted += sc["planted"]
            caught += sc["caught"]
            false += sc["false_error_lines"]
            warn += int((issues["Severity"] == "Warning").sum())
        steps.append((name, planted, caught, false, warn))

    # 4. Run time
    speed = []
    for ccs in (40, 1000, 2000):
        df, _ = make(seed=1, cost_centers=ccs, planted=min(40, ccs))
        best = min(_timed(df) for _ in range(3))
        speed.append((len(df), best))

    lines = [
        "# Benchmark report",
        "",
        f"Version {__version__}. Seeds 1-{a.seeds}. Each seed builds 40 cost centers x 6 accounts x 12 months "
        "(240 lines, 2,880 rows) and plants 40 errors, 10 of each type, on 40 different lines. "
        f"That gives {a.seeds * 40:,} planted errors and {clean:,} clean lines in total.",
        "",
        "All data is synthetic. These figures show how the checks behave on known errors. "
        "They do not predict results on a given company's data.",
        "",
        "Reproduce with `python bench/benchmark.py --seeds " + str(a.seeds) + "`.",
        "",
        "## 1. Right check, right month",
        "",
        "The demo score counts a planted error as caught when its line has any Error. "
        "This stricter count needs the matching check on the planted month "
        "(for year-in-one-month, a line flag that names the planted month).",
        "",
        "| Planted error | Planted | Caught with the right check and month | Rate |",
        "|---|---|---|---|",
    ]
    for k in ERRORS:
        lines.append(f"| {k} | {planted_by_type[k]:,} | {exact[k]:,} | {exact[k] / planted_by_type[k]:.1%} |")
    lines += [
        "",
        f"Clean lines flagged as Error: see section 2 (0% noise row). Across the same {clean:,} clean lines the "
        f"checker also raised {warn_clean:,} Warnings and {info_clean:,} Info notes.",
        "",
        "## 2. Against two simple baselines, with extra noise",
        "",
        "Extra noise multiplies every budget cell by a random factor around 1 with the given standard deviation. "
        "It makes clean data look more like a real submission, where months move for real reasons.",
        "",
        "- Fixed 5x rule: Error when a month is above 5x or below 1/5 of last year, or has the opposite sign.",
        "- Plain z-score: mean and standard deviation of log(budget / last year), limit 3, plus the sign check "
        "and a flag on months budgeted at zero.",
        "",
        "| Extra noise | Method | Planted | Caught | Recall | Clean lines flagged Error |",
        "|---|---|---|---|---|---|",
    ]
    for noise, name, planted, caught, false in table:
        lines.append(f"| {noise:.0%} | {name} | {planted:,} | {caught:,} | {caught / planted:.1%} | {false:,} of {clean:,} |")
    lines += [
        "",
        "On this data the two baselines do as well as the checker on recall, and slightly better at 30% noise. "
        "The demo lines all sit near last year, which is the easy case for a fixed rule. "
        "The checker's lower recall at high noise comes from x10 and /10 typos whose ratio the noise pushes "
        "outside the 5x-20x band. At 30% noise part of the clean-line count is the noise itself: it pushes some "
        "clean cells below a fifth of their level or below zero, which all three methods flag.",
        "",
        "Two things the line-level count does not show: the baselines say only that a month looks wrong, while "
        "the checker names the error type and month (section 1). And the baselines treat every big move as an "
        "error, which section 3 tests.",
        "",
        "## 3. Real step changes",
        "",
        "Same demo data, no extra noise, but on each seed 20 clean lines get a real step change: every month "
        "budgeted at 3x to 8x last year, as with a new team or a new program. These lines have no typo.",
        "",
        "| Method | Planted | Caught | Clean lines flagged Error | Warnings raised |",
        "|---|---|---|---|---|",
    ]
    for name, planted, caught, false, warn in steps:
        shown = f"{warn:,}" if name == "This checker" else "none (Errors only)"
        lines.append(f"| {name} | {planted:,} | {caught:,} | {false:,} of {clean:,} | {shown} |")
    lines += [
        "",
        "The baselines flag the step-change lines as errors, month by month. The checker compares each month "
        "with the line's own other months, so a line that moved as a whole is reported once as "
        "\"Large annual change\" (Info), and a x10 typo on such a line is still named as an extra zero.",
        "",
        "## 4. Run time",
        "",
        "Best of three runs of `check()` on one machine "
        f"(Python {platform.python_version()}, pandas {pd.__version__}, numpy {np.__version__}).",
        "",
        "| Rows | Seconds |",
        "|---|---|",
    ]
    for rows, sec in speed:
        lines.append(f"| {rows:,} | {sec:.2f} |")
    lines += [
        "",
        "## 5. Cases covered by tests",
        "",
        "`tests/test_independent.py` covers cases the demo data does not produce:",
        "",
        "- A file built with one flat uplift on every line (the robust spread is zero)",
        "- New lines with no last year, and lines that were paid in one month last year too",
        "- Credit lines stored as negative numbers, zero budget months, blank last-year cells",
        "- A whole line budgeted at 5x last year, with and without a x10 typo on one month",
        "- CSV saved from Excel with a byte order mark, cost center codes with leading zeros",
        "- Blank keys given as spaces or Python None, keys with extra spaces",
        "- Quarterly data, very small files, empty files",
        "- Row order in the file does not change the output",
        "- The command line with a cost center list that has blank lines, and a missing input file",
        "",
    ]
    Path(a.out).write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def _timed(df: pd.DataFrame) -> float:
    start = time.perf_counter()
    check(df)
    return time.perf_counter() - start


if __name__ == "__main__":
    main()
