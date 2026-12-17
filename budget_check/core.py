"""Checks on a budget submission before review.

Input: one row per cost center, account and month, with the submitted budget and,
when available, last year's actual for the same month.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

KEYS = ["Cost_Center", "Account", "Period"]

SEVERITY_ORDER = {"Error": 0, "Warning": 1, "Info": 2}


@dataclass
class Settings:
    z_limit: float = 4.0              # robust z-score on log(budget / prior) above this is flagged
    one_month_share: float = 0.8      # one month holding this share of the year is flagged
    prior_spread_share: float = 0.3   # ... only when no month held more than this share last year
    line_change_limit: float = 0.5    # annual change vs prior above +/-50% is reported (Info)
    min_prior: float = 0.01           # prior below this is treated as no prior
    zero_band_low: float = 5.0        # flagged month at this many times the line's usual level or more ...
    zero_band_high: float = 20.0      # ... up to this many times is reported as a possible extra zero (and 1/x as a missing zero)
    min_spread: float = 0.05          # floor for the robust spread (log units), so a file built with one flat uplift is still checked
    expected_cost_centers: list[str] = field(default_factory=list)


def _issue(row, check, severity, detail, amount):
    return {
        "Cost_Center": row["Cost_Center"],
        "Account": row["Account"],
        "Period": row["Period"],
        "Check": check,
        "Severity": severity,
        "Detail": detail,
        "Budget": amount,
    }


def load(path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"Cost_Center": str, "Account": str, "Period": str})
    missing = [c for c in KEYS + ["Budget"] if c not in df.columns]
    if missing:
        raise ValueError(f"Input is missing columns: {', '.join(missing)}")
    return df


def check(df: pd.DataFrame, settings: Settings | None = None) -> pd.DataFrame:
    s = settings or Settings()
    df = df.copy()
    for c in KEYS:
        df[c] = df[c].where(df[c].notna(), "").astype(str).str.strip()
    issues = []

    # 1. Blank keys and non-numeric budget
    raw = df["Budget"]
    df["Budget"] = pd.to_numeric(raw, errors="coerce")
    for _, r in df[(df[KEYS] == "").any(axis=1)].iterrows():
        issues.append(_issue(r, "Blank key field", "Error", "Cost center, account or period is blank", r["Budget"]))
    for i in df.index[df["Budget"].isna()]:
        r = df.loc[i]
        shown = "" if pd.isna(raw[i]) else str(raw[i])
        issues.append(_issue(r, "Budget not a number", "Error", f"Value '{shown}' is blank or not a number", np.nan))

    # 2. Duplicate rows
    dup = df[df.duplicated(KEYS, keep="first") & (df[KEYS] != "").all(axis=1)]
    for _, r in dup.iterrows():
        issues.append(_issue(r, "Duplicate row", "Error", "Same cost center, account and period appears more than once", r["Budget"]))

    # 3. Expected cost centers with no submission
    if s.expected_cost_centers:
        present = set(df["Cost_Center"])
        for cc in s.expected_cost_centers:
            if cc not in present:
                issues.append({"Cost_Center": cc, "Account": "", "Period": "", "Check": "Cost center not submitted",
                               "Severity": "Error", "Detail": "Expected cost center has no rows", "Budget": np.nan})

    ok = df.dropna(subset=["Budget"]).drop_duplicates(KEYS)
    ok = ok[(ok[KEYS] != "").all(axis=1)]
    has_prior = "Prior" in ok.columns
    if has_prior:
        ok = ok.assign(Prior=pd.to_numeric(ok["Prior"], errors="coerce"))

    # 4. Month level checks against last year
    if has_prior and len(ok):
        m = ok[ok["Prior"].abs() >= s.min_prior].copy()
        flipped = (np.sign(m["Budget"]) * np.sign(m["Prior"]) < 0)
        for _, r in m[flipped].iterrows():
            issues.append(_issue(r, "Sign flipped", "Error",
                                 f"Budget {r['Budget']:,.2f} has the opposite sign to last year {r['Prior']:,.2f}", r["Budget"]))
        m = m[~flipped & (m["Budget"] != 0)]
        if len(m) >= 10:
            lr = np.log(m["Budget"].abs() / m["Prior"].abs())
            med = lr.median()
            # When most lines carry the same uplift the spread is near zero. A floor keeps the
            # check running, so a x10 typo is still found in a file built with one flat uplift.
            mad = max((lr - med).abs().median() * 1.4826, s.min_spread)
            if mad > 0:
                z = (lr - med) / mad
                line_key = list(zip(m["Cost_Center"], m["Account"]))
                for i in m.index[z.abs() > s.z_limit]:
                    r = m.loc[i]
                    raw = abs(r["Budget"] / r["Prior"])
                    # Compare with the line's own normal ratio (other months), so growth on the
                    # line does not push a x10 typo outside the band. Fall back to the file median.
                    key = (r["Cost_Center"], r["Account"])
                    others = lr[[k == key for k in line_key]].drop(index=i)
                    base = float(np.exp(others.median())) if len(others) >= 3 else float(np.exp(med))
                    ratio = raw / base
                    if s.zero_band_low <= ratio <= s.zero_band_high:
                        name, why = "Possible extra zero", f"about {ratio:.1f}x the line's usual level ({raw:.1f}x last year)"
                    elif 1 / s.zero_band_high <= ratio <= 1 / s.zero_band_low:
                        name, why = "Possible missing zero", f"about 1/{1 / ratio:.0f} of the line's usual level ({raw:.2f}x last year)"
                    elif abs(np.log(ratio)) <= s.z_limit * mad:
                        # The month is in line with the line's other months: the whole line moved,
                        # which the line check reports once as "Large annual change".
                        continue
                    else:
                        name, why = "Unusual change vs last year", f"{raw:.2f}x last year"
                    issues.append(_issue(r, name, "Error" if name != "Unusual change vs last year" else "Warning",
                                         f"{why} (robust z {z[i]:.1f})", r["Budget"]))

    # 5. Line level checks: whole year in one month, empty line, big annual change
    if len(ok):
        g = ok.groupby(["Cost_Center", "Account"])
        tot = g["Budget"].sum().round(2)  # rounded so row order in the file does not change the output
        top = g["Budget"].apply(lambda x: x.abs().max())
        absum = g["Budget"].apply(lambda x: x.abs().sum())
        months = g.size()
        prior_top = prior_tot = None
        if has_prior:
            prior_tot = g["Prior"].sum().round(2)
            prior_top = g["Prior"].apply(lambda x: x.abs().max()) / g["Prior"].apply(lambda x: x.abs().sum()).replace(0, np.nan)
        for key in tot.index:
            cc, ac = key
            row = {"Cost_Center": cc, "Account": ac, "Period": "All"}
            share = top[key] / absum[key] if absum[key] else 0
            # A line with no usable last year (new line, or no Prior column) has nothing to say it
            # was lumpy before, so the check runs on it.
            spread_before = prior_top is None or pd.isna(prior_top[key]) or prior_top[key] <= s.prior_spread_share
            if months[key] >= 6 and share >= s.one_month_share and spread_before:
                peak = ok.loc[g.groups[key]].loc[lambda d: d["Budget"].abs().idxmax(), "Period"]
                issues.append(_issue(row, "Year in one month", "Error",
                                     f"{share:.0%} of the line sits in {peak}", tot[key]))
            if has_prior and pd.notna(prior_tot[key]) and abs(prior_tot[key]) >= s.min_prior:
                if absum[key] == 0:
                    issues.append(_issue(row, "Empty line", "Warning",
                                         f"No budget, last year {prior_tot[key]:,.2f}", 0.0))
                else:
                    chg = tot[key] / prior_tot[key] - 1
                    if abs(chg) > s.line_change_limit:
                        issues.append(_issue(row, "Large annual change", "Info",
                                             f"{chg:+.0%} vs last year", tot[key]))

    out = pd.DataFrame(issues, columns=["Cost_Center", "Account", "Period", "Check", "Severity", "Detail", "Budget"])
    # A line with the whole year in one month also shows a big month ratio. Report it once.
    one = set(map(tuple, out.loc[out["Check"] == "Year in one month", ["Cost_Center", "Account"]].values))
    if one:
        month_ratio = out["Check"].isin(["Possible extra zero", "Possible missing zero", "Unusual change vs last year"])
        same_line = [(a, b) in one for a, b in zip(out["Cost_Center"], out["Account"])]
        out = out[~(month_ratio & pd.Series(same_line, index=out.index))]
    if len(out):
        out["_o"] = out["Severity"].map(SEVERITY_ORDER)
        out = (out.sort_values(["_o", "Cost_Center", "Account", "Period", "Check"], kind="stable")
               .drop(columns="_o").reset_index(drop=True))
    return out


def summary(issues: pd.DataFrame, rows: int) -> str:
    lines = ["# Budget submission check", ""]
    if issues.empty:
        lines += [f"Rows checked: {rows}. No issues found.", ""]
        return "\n".join(lines)
    n = issues["Severity"].value_counts()
    lines += [f"Rows checked: {rows}. Errors: {n.get('Error', 0)}. Warnings: {n.get('Warning', 0)}. Info: {n.get('Info', 0)}.", ""]
    lines += ["| Check | Severity | Count |", "|---|---|---|"]
    by = issues.groupby(["Check", "Severity"]).size().reset_index(name="n")
    by["_o"] = by["Severity"].map(SEVERITY_ORDER)
    for _, r in by.sort_values(["_o", "n"], ascending=[True, False]).iterrows():
        lines.append(f"| {r['Check']} | {r['Severity']} | {r['n']} |")
    by_cc = issues[issues["Severity"] == "Error"].groupby("Cost_Center").size().sort_values(ascending=False)
    if len(by_cc):
        lines += ["", "Cost centers with errors, most first: " + ", ".join(f"{k} ({v})" for k, v in by_cc.head(10).items()) + "."]
    lines.append("")
    return "\n".join(lines)
