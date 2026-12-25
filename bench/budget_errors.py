"""Scores the checker on the public budget error benchmark (eight kinds of mistakes, and real changes that look like them).

The benchmark is in https://github.com/krishnafitech/browser-lab-runner, folder benchmarks/budget_errors.

    git clone https://github.com/krishnafitech/browser-lab-runner ../browser-lab-runner
    python bench/budget_errors.py --lab ../browser-lab-runner            the 20 test files
    python bench/budget_errors.py --lab ../browser-lab-runner --practice the 20 practice files

More options: --no-comments leaves the comments out, --other-words uses other sentences for the comments, and
--reasons 0.3 puts a good reason on 30 percent of the typing errors, which the benchmark itself never does.
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from budget_check import __version__  # noqa: E402
from budget_check.core import check  # noqa: E402


OTHER_REASONS = {
    "new project": ["Phase 2 rollout approved by the board", "extra people for the ERP work", "we now serve two more regions"],
    "cost cut": ["travel freeze", "agency replaced by own staff", "lower volume agreed with procurement"],
    "new line": ["first time budgeted", "was in the IT budget until December"],
    "starts in the year": ["kicks off in Q2", "vendor onboarding from May", "office ready in summer"],
    "ends in the year": ["phase out by autumn", "licence not extended", "team goes to Pune in July"],
    "one-time cost": ["office move", "settlement with the supplier", "annual meeting in Goa", "server refresh", "relocation of two managers"],
    "price step": ["vendor raised fees", "index adjustment in the agreement"],
    "payment moved": ["billing now in March", "paid after audit"]}
OTHER_PLAIN = ["new numbers from Anna", "tbc", "to be confirmed next week", "based on last year", "incl. all teams", "reviewed", "rounded", "no changes", "see mail", "increase as per guideline"]

def change_comments(lines: list[dict], answers: dict, usual: dict, seed: int, other_words: bool, reasons: float) -> None:
    rng = random.Random(f"v{seed}")
    for l in lines:
        a = answers[l["line"]]
        if other_words and l["comment"]:
            fits = a["label"] == "change" and l["comment"] in usual[a["kind"]]
            l["comment"] = rng.choice(OTHER_REASONS[a["kind"]] if fits else OTHER_PLAIN)
        if a["label"] == "error" and rng.random() < reasons:
            l["comment"] = rng.choice(rng.choice(list((OTHER_REASONS if other_words else usual).values())))


def flagged(lines: list[dict], comments: bool = True) -> set[str]:
    """The lines with at least one Error."""
    rows = [(l["cost_center"], l["account"], f"2027-{m + 1:02d}", l["new"][m], l["last"][m],
             l["comment"] if comments else "") for l in lines for m in range(12)]
    issues = check(pd.DataFrame(rows, columns=["Cost_Center", "Account", "Period", "Budget", "Prior", "Comment"]))
    errors = issues[issues["Severity"] == "Error"]
    return {f"{c}-{a}" for c, a in zip(errors["Cost_Center"], errors["Account"])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lab", required=True, help="folder with a copy of browser-lab-runner")
    ap.add_argument("--practice", action="store_true")
    ap.add_argument("--no-comments", action="store_true")
    ap.add_argument("--other-words", action="store_true")
    ap.add_argument("--reasons", type=float, default=0.0)
    a = ap.parse_args()
    sys.path.insert(0, str(Path(a.lab) / "benchmarks" / "budget_errors"))
    import make
    import score

    scores = []
    for seed in score.PRACTICE if a.practice else score.TEST:
        lines, answers = make.make(seed)
        change_comments(lines, answers, make.FITTING, seed, a.other_words, a.reasons)
        scores.append(score.score_file(flagged(lines, not a.no_comments), answers))
    s = score.summary(scores)
    print(f"Version {__version__}: F1 {s['f1']:.3f} ({s['worst']:.2f} to {s['best']:.2f}), "
          f"errors found {s['recall']:.0%}, false flags for each file {s['false']:.1f}")
    for key, kinds in (("found", score.ERRORS), ("wrongly", score.CHANGES)):
        print("\nErrors found" if key == "found" else "\nReal changes flagged by mistake")
        for k, n in kinds.items():
            print(f"  {k:<20}{sum(x[key][k] for x in scores) / n / len(scores):>5.0%}")


if __name__ == "__main__":
    main()
