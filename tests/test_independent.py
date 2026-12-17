"""Independent tests: written against what the README promises, not against the code.

They cover the exact check and period for each planted error, input shapes seen in real
exports, and cases the demo data does not produce.
"""
import time

import numpy as np
import pandas as pd
import pytest

from budget_check.cli import main
from budget_check.core import Settings, check, load
from budget_check.demo import make

EXPECTED = {
    "Extra zero (x10)": "Possible extra zero",
    "Missing zero (/10)": "Possible missing zero",
    "Sign flipped": "Sign flipped",
    "Full year in one month": "Year in one month",
}


def _file(n_cc=5, n_acc=4, uplift=None):
    rows = []
    for c in range(n_cc):
        for a in range(n_acc):
            prior = 1000 * (c + 1) + 100 * a
            for m in range(1, 13):
                budget = prior * uplift if uplift else prior * 1.05 * (1 + 0.01 * (m % 3))
                rows.append([f"CC{c}", f"A{a}", f"2027-{m:02d}", budget, prior])
    return pd.DataFrame(rows, columns=["Cost_Center", "Account", "Period", "Budget", "Prior"])


def _line(df, cc, ac):
    return df.index[(df["Cost_Center"] == cc) & (df["Account"] == ac)]


def _errors(out):
    return out[out["Severity"] == "Error"]


@pytest.mark.parametrize("seed", range(1, 31))
def test_each_planted_error_gets_the_right_check_and_period(seed):
    # The demo score only asks whether the line has any Error. Here each planted error must be
    # reported with its own check, on its own month (or naming that month for year-in-one-month).
    df, truth = make(seed=seed)
    err = _errors(check(df))
    for t in truth.itertuples():
        hit = err[(err["Cost_Center"] == t.Cost_Center) & (err["Account"] == t.Account)
                  & (err["Check"] == EXPECTED[t.Planted])]
        if t.Planted == "Full year in one month":
            hit = hit[hit["Detail"].str.contains(t.Period)]
        else:
            hit = hit[hit["Period"] == t.Period]
        assert len(hit) == 1, (seed, t)


def test_file_built_with_one_flat_uplift_still_finds_extra_zero():
    # Many budgets are last year x one uplift. The spread of the ratios is then zero.
    df = _file(uplift=1.05)
    df.loc[5, "Budget"] *= 10
    df.loc[30, "Budget"] /= 10
    out = check(df)
    assert out.loc[out["Check"] == "Possible extra zero", "Period"].tolist() == [df.loc[5, "Period"]]
    assert out.loc[out["Check"] == "Possible missing zero", "Period"].tolist() == [df.loc[30, "Period"]]


def test_flat_uplift_file_without_typos_has_no_errors():
    assert _errors(check(_file(uplift=1.05))).empty


def test_new_line_with_no_last_year_still_gets_year_in_one_month():
    # README: lines with no last year use the line checks only. Year in one month is a line check.
    df = _file()
    idx = _line(df, "CC1", "A1")
    df.loc[idx, "Prior"] = np.nan
    total = df.loc[idx, "Budget"].sum()
    df.loc[idx, "Budget"] = 0.0
    df.loc[idx[3], "Budget"] = total
    out = check(df)
    line = out[(out["Cost_Center"] == "CC1") & (out["Account"] == "A1")]
    assert line["Check"].tolist() == ["Year in one month"]


def test_lumpy_last_year_is_not_flagged_as_year_in_one_month():
    # Last year was also paid in one month (an annual licence), so this year doing the same is normal.
    df = _file()
    idx = _line(df, "CC2", "A3")
    for col in ("Budget", "Prior"):
        total = df.loc[idx, col].sum()
        df.loc[idx, col] = 0.0
        df.loc[idx[0], col] = total
    out = check(df)
    assert "Year in one month" not in set(out["Check"])


def test_credit_lines_stored_as_negatives():
    # Revenue is often stored negative. Same sign as last year is fine; a x10 typo is still caught.
    df = _file()
    df[["Budget", "Prior"]] *= -1
    df.loc[5, "Budget"] *= 10
    err = _errors(check(df))
    assert err[["Period", "Check"]].values.tolist() == [[df.loc[5, "Period"], "Possible extra zero"]]


def test_zero_budget_month_is_not_a_sign_flip():
    df = _file()
    df.loc[8, "Budget"] = 0.0
    assert "Sign flipped" not in set(check(df)["Check"])


def test_blank_prior_cells_are_skipped_not_flagged():
    df = _file()
    df.loc[[1, 13, 25], "Prior"] = np.nan
    assert _errors(check(df)).empty


def test_csv_with_byte_order_mark_and_leading_zero_codes(tmp_path):
    # Excel "CSV UTF-8" adds a byte order mark. Cost center codes such as 0101 must keep the zero.
    df = _file()
    df["Cost_Center"] = df["Cost_Center"].str.replace("CC", "010")
    p = tmp_path / "b.csv"
    p.write_bytes(df.to_csv(index=False).encode("utf-8-sig"))
    got = load(p)
    assert list(got.columns[:4]) == ["Cost_Center", "Account", "Period", "Budget"]
    assert got["Cost_Center"].iloc[0] == "0100"


def test_blank_keys_from_python_none_and_spaces():
    df = _file()
    df["Account"] = df["Account"].astype(object)
    df.loc[3, "Account"] = None
    df.loc[4, "Cost_Center"] = "   "
    out = check(df)
    assert (out["Check"] == "Blank key field").sum() == 2


def test_keys_with_spaces_match_after_trim():
    df = _file()
    dup = df.iloc[[10]].copy()
    dup["Cost_Center"] = " " + dup["Cost_Center"] + " "
    out = check(pd.concat([df, dup], ignore_index=True))
    assert (out["Check"] == "Duplicate row").sum() == 1


def test_quarterly_data_runs_without_year_in_one_month():
    df = _file()
    q = df[df["Period"].str[-2:].isin(["03", "06", "09", "12"])].copy()
    q.loc[q.index[0], "Budget"] *= 10
    out = check(q)
    assert "Year in one month" not in set(out["Check"])
    assert "Possible extra zero" in set(out["Check"])


def test_small_and_empty_files_do_not_fail():
    assert check(_file().head(5)).empty
    assert check(_file().head(0)).empty


def test_row_order_does_not_change_the_output():
    df, _ = make(seed=5)
    a = check(df)
    b = check(df.sample(frac=1, random_state=1))
    pd.testing.assert_frame_equal(a, b)


def test_tighter_z_limit_flags_more_and_looser_flags_less():
    df, _ = make(seed=7)
    n = [len(check(df, Settings(z_limit=z))) for z in (3.0, 4.0, 6.0)]
    assert n[0] >= n[1] >= n[2]


def test_cli_cost_center_list_with_blank_lines(tmp_path):
    b = tmp_path / "b.csv"
    _file().to_csv(b, index=False)
    ccs = tmp_path / "cc.txt"
    ccs.write_text("CC0\n\n  CC1  \nCC7\n")
    out = tmp_path / "o"
    assert main(["run", "--budget", str(b), "--cost-centers", str(ccs), "--out", str(out)]) == 1
    issues = pd.read_csv(out / "issues.csv", dtype=str)
    assert issues.loc[issues["Check"] == "Cost center not submitted", "Cost_Center"].tolist() == ["CC7"]


def test_cli_missing_file_is_an_input_error(tmp_path):
    assert main(["run", "--budget", str(tmp_path / "none.csv"), "--out", str(tmp_path / "o")]) == 2


def test_issue_columns_are_stable():
    out = check(_file())
    assert list(out.columns) == ["Cost_Center", "Account", "Period", "Check", "Severity", "Detail", "Budget"]


def test_large_file_finishes_in_reasonable_time():
    # 1,000 cost centers x 6 accounts x 12 months = 72,000 rows.
    df, _ = make(seed=3, cost_centers=1000, planted=200)
    start = time.perf_counter()
    check(df)
    assert time.perf_counter() - start < 30


def test_whole_line_step_change_is_reported_once_not_every_month():
    # A new team budgeted at 5x last year on every month is a real change, not 12 typos.
    df = _file()
    idx = _line(df, "CC3", "A2")
    df.loc[idx, "Budget"] *= 5
    out = check(df)
    line = out[(out["Cost_Center"] == "CC3") & (out["Account"] == "A2")]
    assert line["Check"].tolist() == ["Large annual change"]
    assert line["Severity"].tolist() == ["Info"]


def test_extra_zero_on_a_line_with_a_step_change():
    df = _file()
    idx = _line(df, "CC3", "A2")
    df.loc[idx, "Budget"] *= 5
    df.loc[idx[6], "Budget"] *= 10
    err = _errors(check(df))
    assert err[["Period", "Check"]].values.tolist() == [[df.loc[idx[6], "Period"], "Possible extra zero"]]
