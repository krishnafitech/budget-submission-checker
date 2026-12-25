"""Checks on a budget submission before review.

Input: one row per cost center, account and month, with the submitted budget and,
when available, last year's actual for the same month.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

KEYS = ["Cost_Center", "Account", "Period"]

# Checks on a single month against last year. When a line-level error explains the whole line, these are left out.
MONTH_RATIO = ["Possible extra zero", "Possible missing zero", "Possible swapped digits", "Unusual change vs last year"]
LINE_ERRORS = ["Year in one month", "Possible months shifted", "Possible wrong unit", "Same numbers as another line"]

# Errors that can also be a real change. A comment that gives a reason turns them into a question (Warning).
# A flipped sign, swapped digits, another unit or a copied line stays an Error whatever the comment says.
CAN_BE_REAL = ["Possible extra zero", "Possible missing zero", "Year in one month", "Possible months shifted"]

# Beginnings of words that people use when an amount has really changed.
CHANGE_WORDS = ("one-time", "one time", "one-off", "one off", "new", "start", "begin", "open", "launch", "join", "hire", "hiring",
                "end", "close", "closing", "stop", "expire", "cancel", "contract", "renew", "price", "rate", "increase", "reduc",
                "lower", "cut", "saving", "move", "moving", "transfer", "reclass", "project", "event", "conference", "migration",
                "replace", "upgrade", "repair", "legal", "settlement", "audit", "annual", "yearly", "prepaid", "bonus", "severance")
# These two need a reason that fits: a yearly payment, or a later start. "Price increase" does not explain an empty January.
FITTING_WORDS = {"Year in one month": ("annual", "yearly", "once a year", "prepaid", "upfront", "one payment", "one invoice", "one-time", "one-off"),
                 "Possible months shifted": ("start", "begin", "open", "launch", "join", "later", "from february", "from feb")}
# "new numbers" or "no new project" say nothing about a real change.
NO_REASON = re.compile(r"\b(?:no|not|without)\s+(?:\w+\s+)?[\w-]+|\bnew\s+(?:version|numbers?|figures?|file|budget|forecast|input|upload)\b")

# Periods that sort in time order as text: 2027-01, 2027/01, 202701, 01, P01. Names such as Jan-27 do not.
SORTABLE_PERIOD = re.compile(r"(\d{4}\D?\d{2}|\D?\d{2})")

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
    swap_limit: float = 5.0           # a month this many spreads of its account away from the line's level can be swapped digits ...
    swap_fit: float = 1.0             # ... when swapping two digits back brings it within this many spreads
    unit_factors: tuple = (100.0, 1000.0)  # a whole line this many times too small or too large is in another unit
    unit_tolerance: float = 2.5       # ... give or take this factor
    copy_margin: float = 0.2          # of two lines with the same numbers, the one that fits last year worse by this much is the copy
    exact_ten: float = 0.05           # within this share of exactly 10x or 1/10, a comment does not turn the Error into a Warning
    change_words: tuple = CHANGE_WORDS  # a comment with a word that begins like this is taken as a reason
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


def gives_a_reason(comment: str, words: tuple = CHANGE_WORDS) -> bool:
    """Does the comment name a real change? 'one-time migration' does, 'as discussed' does not."""
    text = NO_REASON.sub(" ", comment.lower())
    return bool(words) and re.search(r"\b(?:" + "|".join(re.escape(w.lower()) for w in words) + ")", text) is not None


def _read_comments(out: pd.DataFrame, ok: pd.DataFrame, exact: set, s: Settings) -> pd.DataFrame:
    """Turns an Error that can be a real change into a Warning when the comment gives a reason. Nothing is dropped."""
    notes = ok[ok["Comment"].notna()]
    notes = notes.assign(Comment=notes["Comment"].astype(str).str.strip())
    by_month, by_line = {}, {}
    for c, a, p, text in notes.sort_values("Period")[["Cost_Center", "Account", "Period", "Comment"]].itertuples(index=False):
        by_month[c, a, p] = [text]
        by_line.setdefault((c, a), {})[text] = None   # each comment of the line once, in order of the months
    for i in out.index[(out["Severity"] == "Error") & out["Check"].isin(CAN_BE_REAL)]:
        c, a, p = out.loc[i, ["Cost_Center", "Account", "Period"]]
        if (c, a, p) in exact:
            continue
        words = FITTING_WORDS.get(out.loc[i, "Check"], s.change_words)
        said = by_line.get((c, a), {}) if p == "All" else by_month.get((c, a, p), [])   # a comment on March explains March only
        text = next((x for x in said if gives_a_reason(x, words)), None)
        if text:
            out.loc[i, "Severity"] = "Warning"
            out.loc[i, "Detail"] += f". Comment: {text}"
    return out


def _swapped_back(value: float) -> list[float]:
    """The value with each pair of neighbouring digits (before the decimal point) the other way round."""
    whole = int(abs(value))
    text, rest = str(whole), abs(value) - whole
    return [int(text[:i] + text[i + 1] + text[i] + text[i + 2:]) + rest
            for i in range(len(text) - 1) if text[i] != text[i + 1] and not (i == 0 and text[1] == "0")]


def _copies(ok: pd.DataFrame, misfit: dict, s: Settings) -> list[dict]:
    """Lines whose months are all the same as those of another line."""
    same: dict[tuple, list[tuple]] = {}
    for key, g in ok.sort_values("Period").groupby(["Cost_Center", "Account"]):
        if (g["Budget"] != 0).sum() >= 6:
            same.setdefault(tuple(zip(g["Period"], g["Budget"])), []).append(key)
    issues = []
    for months, keys in same.items():
        if len(keys) < 2:
            continue
        total = round(sum(v for _, v in months), 2)
        known = {k: misfit[k] for k in keys if k in misfit}
        best = min(known, key=lambda k: (known[k], k)) if known else None
        for key in keys:
            row = {"Cost_Center": key[0], "Account": key[1], "Period": "All"}
            if best is not None and key in known:
                # Two lines can be equal for a good reason (a shared rate). Then both fit last year.
                if known[key] - known[best] > s.copy_margin:
                    issues.append(_issue(row, "Same numbers as another line", "Error",
                                         f"All months are equal to {best[0]} {best[1]}, and they do not fit last year of this line", total))
            elif key != keys[0] and len({v for _, v in months}) > 2:
                # No last year to say which one is right. Flat lines are often equal, so they are left out.
                issues.append(_issue(row, "Same numbers as another line", "Warning",
                                     f"All months are equal to {keys[0][0]} {keys[0][1]}", total))
    return issues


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

    exact: set[tuple] = set()         # months almost exactly 10x or 1/10 of the line's level
    misfit: dict[tuple, float] = {}   # how far a line is from last year, for the copy check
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
                same_line = lr.groupby([m["Cost_Center"], m["Account"]])
                members = same_line.groups
                months, middle = same_line.transform("size"), same_line.transform("median")
                # How far months of an account usually are from their own line. Rent hardly moves, training does.
                away = (lr - middle).abs()
                wide = (away.groupby(m["Account"]).transform("median") * 1.4826).clip(lower=s.min_spread)
                level, long = same_line.median(), same_line.size() >= 6
                misfit = (away.groupby([m["Cost_Center"], m["Account"]]).mean() + (level - med).abs())[long].to_dict()

                # A whole line about 100 or 1,000 times too small or too large was typed in another unit.
                for k, off in (level - med)[long].items():
                    for f in s.unit_factors:
                        if abs(abs(off) - np.log(f)) <= np.log(s.unit_tolerance):
                            much = f"1/{f:,.0f} of" if off < 0 else f"{f:,.0f} times"
                            issues.append(_issue({"Cost_Center": k[0], "Account": k[1], "Period": "All"}, "Possible wrong unit", "Error",
                                                 f"The whole line is about {much} its usual level",
                                                 round(float(m.loc[members[k], "Budget"].sum()), 2)))
                            break

                # Two digits the wrong way round: the month is off, and swapping them back makes it fit.
                swapped = set()
                for i in lr.index[(months >= 6) & (away > s.swap_limit * wide)]:
                    r = m.loc[i]
                    usual = float(lr[members[(r["Cost_Center"], r["Account"])]].drop(index=i).median())
                    fits = [b for b in _swapped_back(r["Budget"]) if b and
                            abs(np.log(b / abs(r["Prior"])) - usual) <= s.swap_fit * wide[i]]
                    if fits:
                        best = min(fits, key=lambda b: abs(np.log(b / abs(r["Prior"])) - usual))
                        swapped.add(i)
                        issues.append(_issue(r, "Possible swapped digits", "Error",
                                             f"{abs(r['Budget']):,.2f} does not fit the line, {best:,.2f} does", r["Budget"]))
                for i in m.index[(z.abs() > s.z_limit) & ~m.index.isin(swapped)]:
                    r = m.loc[i]
                    raw = abs(r["Budget"] / r["Prior"])
                    # Compare with the line's own normal ratio (other months), so growth on the
                    # line does not push a x10 typo outside the band. Fall back to the file median.
                    key = (r["Cost_Center"], r["Account"])
                    others = lr[members[key]].drop(index=i)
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
                    if abs(abs(np.log10(ratio)) - 1) <= np.log10(1 + s.exact_ten):
                        exact.add((r["Cost_Center"], r["Account"], r["Period"]))
                    issues.append(_issue(r, name, "Error" if name != "Unusual change vs last year" else "Warning",
                                         f"{why} (robust z {z[i]:.1f})", r["Budget"]))

    # 5. Line level checks: same numbers twice, all months one month late, whole year in one month, empty line, big annual change
    if len(ok):
        issues += _copies(ok, misfit, s)
        if has_prior and all(SORTABLE_PERIOD.fullmatch(p) for p in ok["Period"].unique()):
            for (cc, ac), x in ok.sort_values("Period").groupby(["Cost_Center", "Account"]):
                now, before = x["Budget"].to_numpy(), x["Prior"].abs().to_numpy()
                if len(x) >= 6 and now[0] == 0 and (now[1:] != 0).all() and (before >= s.min_prior).all():
                    issues.append(_issue({"Cost_Center": cc, "Account": ac, "Period": "All"}, "Possible months shifted", "Error",
                                         f"{x['Period'].iloc[0]} is empty and all later months are filled, last year had every month",
                                         round(float(now.sum()), 2)))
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
    # A line-level error also shows up in single months and in the annual change. Report it once.
    keys = pd.Series(list(zip(out["Cost_Center"], out["Account"])), index=out.index, dtype=object)
    explained = set(keys[out["Check"].isin(LINE_ERRORS) & (out["Severity"] == "Error")])
    moved = set(keys[out["Check"].isin(["Possible wrong unit", "Same numbers as another line"])
                     & (out["Severity"] == "Error")])
    out = out[~(out["Check"].isin(MONTH_RATIO) & keys.isin(explained))
              & ~((out["Check"] == "Large annual change") & keys.isin(moved))]
    if "Comment" in ok.columns and len(out):
        out = _read_comments(out.copy(), ok, exact, s)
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
