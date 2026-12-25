"""Tests for the four checks added in 1.3.0: swapped digits, months one month late, another unit, same numbers twice."""
import numpy as np
import pandas as pd
import pytest

from budget_check.core import Settings, check


def _file(seed=0, n_cc=6, n_acc=4):
    """Lines with their own level and a little noise, whole numbers."""
    rng, rows = np.random.default_rng(seed), []
    for c in range(n_cc):
        for a in range(n_acc):
            level = 4000 * (1 + c) + 700 * a
            for m in range(1, 13):
                rows.append([f"CC{c}", f"A{a}", f"2027-{m:02d}", float(round(level * 1.05 * rng.normal(1, 0.02))),
                             float(round(level * rng.normal(1, 0.02)))])
    return pd.DataFrame(rows, columns=["Cost_Center", "Account", "Period", "Budget", "Prior"])


def _line(df, cc, ac):
    return df.index[(df["Cost_Center"] == cc) & (df["Account"] == ac)]


def _errors(df, **settings):
    e = check(df, Settings(**settings))
    e = e[e["Severity"] == "Error"]
    return e[["Cost_Center", "Account", "Period", "Check"]].values.tolist()


def test_the_file_itself_is_clean():
    assert _errors(_file()) == []


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize("cents", [0, 0.25])
def test_swapped_digits(sign, cents):
    df = _file()
    idx = _line(df, "CC2", "A1")
    df.loc[idx, "Budget"], df.loc[idx, "Prior"] = 13500.0, 13000.0
    df.loc[idx[4], "Budget"] = 31500 + cents
    df[["Budget", "Prior"]] *= sign
    out = check(df)
    assert out[["Period", "Check", "Severity"]].values.tolist() == [["2027-05", "Possible swapped digits", "Error"]]
    assert f"{13500 + cents:,.2f} does" in out["Detail"][0]


def test_a_real_jump_that_no_swap_explains_is_no_swap():
    df = _file()
    idx = _line(df, "CC2", "A1")
    df.loc[idx, "Budget"], df.loc[idx, "Prior"] = 13500.0, 13000.0
    df.loc[idx[4], "Budget"] = 30000.0
    assert check(df)["Check"].tolist() == ["Unusual change vs last year"]


def test_months_one_month_late():
    df = _file()
    idx = _line(df, "CC3", "A0")
    df.loc[idx, "Budget"] = [0.0, *df.loc[idx[:-1], "Budget"]]
    assert _errors(df) == [["CC3", "A0", "All", "Possible months shifted"]]


def test_empty_january_is_fine_when_last_year_had_none_either():
    df = _file()
    idx = _line(df, "CC3", "A0")
    df.loc[idx[0], ["Budget", "Prior"]] = 0.0
    assert _errors(df) == []


def test_month_names_do_not_sort_so_the_late_check_stays_out():
    # As text, 2027-01 comes first. With Jan, Feb, Mar the first one would be April.
    df = _file()
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    df["Period"] = [names[int(p[-2:]) - 1] for p in df["Period"]]
    df.loc[_line(df, "CC3", "A0")[3], "Budget"] = 0.0
    assert _errors(df) == []


@pytest.mark.parametrize("factor,text", [(1 / 100, "1/100 of"), (100, "100 times"), (1 / 1000, "1/1,000 of")])
def test_line_in_another_unit_is_reported_once(factor, text):
    df = _file()
    df.loc[_line(df, "CC4", "A3"), "Budget"] *= factor
    out = check(df)
    assert out[["Cost_Center", "Account", "Check"]].values.tolist() == [["CC4", "A3", "Possible wrong unit"]]
    assert text in out["Detail"][0]


@pytest.mark.parametrize("factor", [0.1, 0.25, 5, 10])
def test_a_large_cut_or_growth_is_not_another_unit(factor):
    df = _file()
    df.loc[_line(df, "CC4", "A3"), "Budget"] *= factor
    assert _errors(df) == []


def test_pasted_line_flags_the_copy_and_names_the_original():
    df = _file()
    df.loc[_line(df, "CC5", "A2"), "Budget"] = df.loc[_line(df, "CC1", "A1"), "Budget"].values
    out = check(df)
    out = out[out["Severity"] == "Error"]
    assert out[["Cost_Center", "Account", "Check"]].values.tolist() == [["CC5", "A2", "Same numbers as another line"]]
    assert "CC1 A1" in out["Detail"].iloc[0]


def test_two_equal_lines_that_both_fit_last_year_are_fine():
    df = _file()
    for col in ("Budget", "Prior"):
        df.loc[_line(df, "CC5", "A2"), col] = df.loc[_line(df, "CC1", "A1"), col].values
    assert "Same numbers as another line" not in set(check(df)["Check"])


def test_equal_lines_without_last_year_are_a_warning_unless_flat():
    df = _file().drop(columns="Prior")
    df.loc[_line(df, "CC5", "A2"), "Budget"] = df.loc[_line(df, "CC1", "A1"), "Budget"].values
    df.loc[_line(df, "CC0", "A0").union(_line(df, "CC0", "A1")), "Budget"] = 900.0
    out = check(df)
    assert out[["Cost_Center", "Account", "Severity"]].values.tolist() == [["CC5", "A2", "Warning"]]


def test_row_order_does_not_matter_with_all_four():
    df = _file()
    a, b = _line(df, "CC3", "A0"), _line(df, "CC4", "A3")
    df.loc[a, "Budget"] = [0.0, *df.loc[a[:-1], "Budget"]]
    df.loc[b, "Budget"] *= 0.01
    df.loc[_line(df, "CC5", "A2"), "Budget"] = df.loc[_line(df, "CC1", "A1"), "Budget"].values
    idx = _line(df, "CC2", "A1")
    df.loc[idx, "Budget"], df.loc[idx, "Prior"] = 13500.0, 13000.0
    df.loc[idx[4], "Budget"] = 31500.0
    first = check(df)
    assert (first["Severity"] == "Error").sum() == 4
    for seed in range(3):
        pd.testing.assert_frame_equal(first, check(df.sample(frac=1, random_state=seed)))


def test_two_checks_do_not_report_the_same_line_twice():
    df = _file()
    idx = _line(df, "CC4", "A3")
    df.loc[idx, "Budget"] *= 0.01
    df.loc[idx[2], "Budget"] *= 10
    assert _errors(df) == [["CC4", "A3", "All", "Possible wrong unit"]]
