"""Command line: budget-submission-checker run | demo"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import Settings, check, load, summary


def _write(issues, rows, out: Path) -> str:
    out.mkdir(parents=True, exist_ok=True)
    issues.to_csv(out / "issues.csv", index=False)
    text = summary(issues, rows)
    (out / "summary.md").write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="budget-submission-checker",
                                 description="Check a budget submission for typing errors before review")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="check a budget file")
    r.add_argument("--budget", required=True, help="CSV with Cost_Center, Account, Period, Budget and optional Prior and Comment")
    r.add_argument("--cost-centers", help="optional text file, one expected cost center per line")
    r.add_argument("--comment-words", help="optional text file, one word per line, used in place of the built-in list for the Comment column")
    r.add_argument("--out", default="outputs")
    r.add_argument("--z-limit", type=float, default=Settings.z_limit)

    d = sub.add_parser("demo", help="run on synthetic data with planted errors")
    d.add_argument("--out", default="demo_data")

    a = ap.parse_args(argv)
    try:
        if a.cmd == "run":
            s = Settings(z_limit=a.z_limit)
            if a.cost_centers:
                s.expected_cost_centers = [x.strip() for x in Path(a.cost_centers).read_text().splitlines() if x.strip()]
            if a.comment_words:
                s.change_words = tuple(x.strip() for x in Path(a.comment_words).read_text(encoding="utf-8").splitlines() if x.strip())
            df = load(a.budget)
            issues = check(df, s)
            print(_write(issues, len(df), Path(a.out)))
            return 1 if (issues["Severity"] == "Error").any() else 0

        from .demo import make, score
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        df, truth = make()
        df.to_csv(out / "budget.csv", index=False)
        truth.to_csv(out / "planted_errors.csv", index=False)
        issues = check(df)
        text = _write(issues, len(df), out / "outputs")
        sc = score(issues, truth)
        text += (f"\nDemo score: planted {sc['planted']}, caught {sc['caught']}, "
                 f"clean lines flagged as Error {sc['false_error_lines']}.\n")
        (out / "outputs" / "summary.md").write_text(text, encoding="utf-8")
        print(text)
        return 0
    except (ValueError, FileNotFoundError) as e:
        print(f"Input error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
