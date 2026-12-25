"""Tests for the Comment column (1.4.0): a reason turns some Errors into Warnings, and nothing disappears."""
import numpy as np
import pandas as pd
import pytest

from budget_check.cli import main
from budget_check.core import Settings, check, gives_a_reason


def _file():
    rows = [[f"CC{c}", f"A{a}", f"2027-{m:02d}", 1000 * (c + 1) * 1.05 * (1 + 0.01 * (m % 3)), 1000.0 * (c + 1), None]
            for c in range(5) for a in range(4) for m in range(1, 13)]
    return pd.DataFrame(rows, columns=["Cost_Center", "Account", "Period", "Budget", "Prior", "Comment"]).astype({"Comment": object})


def _line(df, cc="CC1", ac="A1"):
    return df.index[(df["Cost_Center"] == cc) & (df["Account"] == ac)]


def _found(df, **settings):
    out = check(df, Settings(**settings))
    return out.loc[out["Severity"] != "Info", ["Period", "Check", "Severity"]].values.tolist()


@pytest.mark.parametrize("text", ["one-time migration", "One-off legal case", "Office moves in May", "New project", "price increase",
                                  "contract ends in June", "replacement of old machines"])
def test_reasons(text):
    assert gives_a_reason(text)


@pytest.mark.parametrize("text", ["", "ok", "as discussed", "see last year", "please check", "no new project", "not a one-time cost",
                                  "new numbers from Anna", "new version", "weekend", "accurate", "corporate", "renumbered"])
def test_no_reasons(text):
    assert not gives_a_reason(text)


def test_a_reason_makes_a_warning_and_the_comment_is_shown():
    df = _file()
    i = _line(df)[4]
    df.loc[i, "Budget"] *= 7
    assert _found(df) == [["2027-05", "Possible extra zero", "Error"]]
    df.loc[i, "Comment"] = "one-time migration"
    assert _found(df) == [["2027-05", "Possible extra zero", "Warning"]]
    assert check(df)["Detail"].iloc[0].endswith("Comment: one-time migration")


def test_a_comment_without_a_reason_changes_nothing():
    df = _file()
    i = _line(df)[4]
    df.loc[i, "Budget"] *= 7
    df.loc[i, "Comment"] = "as discussed"
    pd.testing.assert_frame_equal(check(df), check(df.drop(columns="Comment")))


def test_a_comment_on_another_month_does_not_explain_this_one():
    df = _file()
    idx = _line(df)
    df.loc[idx[4], "Budget"] *= 7
    df.loc[idx[2], "Comment"] = "one-time migration"
    assert _found(df) == [["2027-05", "Possible extra zero", "Error"]]


@pytest.mark.parametrize("factor,check_name", [(10, "Possible extra zero"), (0.1, "Possible missing zero")])
def test_exactly_ten_times_stays_an_error(factor, check_name):
    df = _file()
    i = _line(df)[4]
    df.loc[i, "Budget"] *= factor
    df.loc[i, "Comment"] = "one-time migration"
    assert _found(df) == [["2027-05", check_name, "Error"]]


def test_a_flipped_sign_and_another_unit_stay_errors():
    df = _file()
    idx = _line(df)
    df.loc[idx, "Budget"] /= 100
    df.loc[idx, "Comment"] = "new contract"
    i = _line(df, "CC3", "A2")[0]
    df.loc[i, "Budget"] *= -1
    df.loc[i, "Comment"] = "one-time refund"
    assert sorted(x[1:] for x in _found(df)) == [["Possible wrong unit", "Error"], ["Sign flipped", "Error"]]


@pytest.mark.parametrize("text,severity", [("paid once a year from now on", "Warning"), ("yearly invoice", "Warning"), ("price increase", "Error")])
def test_year_in_one_month_needs_a_reason_that_fits(text, severity):
    df = _file()
    idx = _line(df)
    total = df.loc[idx, "Budget"].sum()
    df.loc[idx, "Budget"] = 0.0
    df.loc[idx[3], ["Budget", "Comment"]] = [total, text]
    assert _found(df) == [["All", "Year in one month", severity]]


@pytest.mark.parametrize("text,severity", [("new team starts in February", "Warning"), ("price increase", "Error")])
def test_months_shifted_needs_a_reason_that_fits(text, severity):
    df = _file()
    idx = _line(df)
    df.loc[idx[0], "Budget"] = 0.0
    df.loc[idx, "Comment"] = text
    assert _found(df) == [["All", "Possible months shifted", severity]]


def test_blank_comments_and_numbers_do_not_fail():
    df = _file()
    df.loc[3, "Comment"], df.loc[4, "Comment"], df.loc[5, "Comment"] = "", 12, np.nan
    assert _found(df) == []


def test_own_words_and_no_words():
    df = _file()
    i = _line(df)[4]
    df.loc[i, "Budget"] *= 7
    df.loc[i, "Comment"] = "Umzug nach Pune"
    assert _found(df)[0][2] == "Error"
    assert _found(df, change_words=("umzug",))[0][2] == "Warning"
    df.loc[i, "Comment"] = "one-time migration"
    assert _found(df, change_words=())[0][2] == "Error"


def test_command_line_word_list(tmp_path):
    df = _file()
    i = _line(df)[4]
    df.loc[i, "Budget"] *= 7
    df.loc[i, "Comment"] = "Umzug nach Pune"
    df.to_csv(tmp_path / "b.csv", index=False)
    (tmp_path / "w.txt").write_text("Umzug\n\n", encoding="utf-8")
    args = ["run", "--budget", str(tmp_path / "b.csv"), "--out", str(tmp_path / "o")]
    assert main(args) == 1
    assert main([*args, "--comment-words", str(tmp_path / "w.txt")]) == 0


def test_row_order_and_nothing_is_lost():
    df = _file()
    for k, (cc, ac) in enumerate([("CC0", "A0"), ("CC1", "A1"), ("CC2", "A2")]):
        df.loc[_line(df, cc, ac)[k + 2], "Budget"] *= 7
        df.loc[_line(df, cc, ac), "Comment"] = "new project"
    a, plain = check(df), check(df.drop(columns="Comment"))
    pd.testing.assert_frame_equal(a, check(df.sample(frac=1, random_state=2)))
    assert sorted(zip(a["Cost_Center"], a["Period"], a["Check"])) == sorted(zip(plain["Cost_Center"], plain["Period"], plain["Check"]))
