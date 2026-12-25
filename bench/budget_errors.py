"""Scores the checker on the public budget error benchmark (eight kinds of mistakes, and real changes that look like them).

The benchmark is in https://github.com/krishnafitech/browser-lab-runner, folder benchmarks/budget_errors.

    git clone https://github.com/krishnafitech/browser-lab-runner ../browser-lab-runner
    python bench/budget_errors.py --lab ../browser-lab-runner            the 20 test files
    python bench/budget_errors.py --lab ../browser-lab-runner --practice the 20 practice files
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from budget_check import __version__  # noqa: E402
from budget_check.core import check  # noqa: E402


def flagged(lines: list[dict]) -> set[str]:
    """The lines with at least one Error. The comments in the file are not used."""
    rows = [(l["cost_center"], l["account"], f"2027-{m + 1:02d}", l["new"][m], l["last"][m]) for l in lines for m in range(12)]
    issues = check(pd.DataFrame(rows, columns=["Cost_Center", "Account", "Period", "Budget", "Prior"]))
    errors = issues[issues["Severity"] == "Error"]
    return {f"{c}-{a}" for c, a in zip(errors["Cost_Center"], errors["Account"])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lab", required=True, help="folder with a copy of browser-lab-runner")
    ap.add_argument("--practice", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, str(Path(a.lab) / "benchmarks" / "budget_errors"))
    import score

    scores = score.score_method(flagged, score.PRACTICE if a.practice else score.TEST)
    s = score.summary(scores)
    print(f"Version {__version__}: F1 {s['f1']:.3f} ({s['worst']:.2f} to {s['best']:.2f}), "
          f"errors found {s['recall']:.0%}, false flags for each file {s['false']:.1f}")
    for key, kinds in (("found", score.ERRORS), ("wrongly", score.CHANGES)):
        print("\nErrors found" if key == "found" else "\nReal changes flagged by mistake")
        for k, n in kinds.items():
            print(f"  {k:<20}{sum(x[key][k] for x in scores) / n / len(scores):>5.0%}")


if __name__ == "__main__":
    main()
