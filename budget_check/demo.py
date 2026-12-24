"""Synthetic budget submission with planted errors. All names and numbers are invented."""
from __future__ import annotations

import numpy as np
import pandas as pd

ERRORS = ["Extra zero (x10)", "Missing zero (/10)", "Sign flipped", "Full year in one month"]


def make(seed: int = 14, cost_centers: int = 40, planted: int = 40) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    ccs = [f"CC{3001 + i}" for i in range(cost_centers)]
    accounts = ["Salaries", "Travel", "Software", "Contractors", "Training", "Facilities"]
    rows = []
    for cc in ccs:
        for ac in accounts:
            prior = rng.lognormal(11.5, 0.8)          # monthly spend last year
            growth = rng.normal(1.07, 0.05)
            for m in range(1, 13):
                rows.append([cc, ac, f"2027-{m:02d}", round(prior * growth * rng.normal(1, 0.05), 2),
                             round(prior * rng.normal(1, 0.08), 2)])
    df = pd.DataFrame(rows, columns=["Cost_Center", "Account", "Period", "Budget", "Prior"])

    lines = df.groupby(["Cost_Center", "Account"]).ngroup()
    picks = rng.choice(lines.max() + 1, planted, replace=False)
    truth = []
    for k, line in enumerate(picks):
        kind = ERRORS[k % len(ERRORS)]
        idx = df.index[lines == line]
        r = idx[rng.integers(0, 12)]
        if kind == "Extra zero (x10)":
            df.loc[r, "Budget"] = round(df.loc[r, "Budget"] * 10, 2)
        elif kind == "Missing zero (/10)":
            df.loc[r, "Budget"] = round(df.loc[r, "Budget"] / 10, 2)
        elif kind == "Sign flipped":
            df.loc[r, "Budget"] = -df.loc[r, "Budget"]
        else:
            total = df.loc[idx, "Budget"].sum()
            df.loc[idx, "Budget"] = 0.0
            df.loc[r, "Budget"] = round(total, 2)
        truth.append({"Cost_Center": df.loc[r, "Cost_Center"], "Account": df.loc[r, "Account"],
                      "Period": df.loc[r, "Period"], "Planted": kind})
    return df, pd.DataFrame(truth)


def score(issues: pd.DataFrame, truth: pd.DataFrame) -> dict:
    """How many planted errors were caught, and how many Error flags hit clean lines."""
    err = issues[issues["Severity"] == "Error"]
    hit_lines = set(zip(err["Cost_Center"], err["Account"]))
    caught = sum((r.Cost_Center, r.Account) in hit_lines for r in truth.itertuples())
    planted_lines = set(zip(truth["Cost_Center"], truth["Account"]))
    false_flags = len({x for x in hit_lines if x not in planted_lines})
    return {"planted": len(truth), "caught": caught, "false_error_lines": false_flags}
