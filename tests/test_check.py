import pandas as pd
import pytest

from budget_check.cli import main
from budget_check.core import Settings, check
from budget_check.demo import make, score


def _base(n_cc=5, n_acc=4):
    rows = []
    for c in range(n_cc):
        for a in range(n_acc):
            base = 1000 * (c + 1) + 100 * a
            for m in range(1, 13):
                rows.append([f"CC{c}", f"A{a}", f"2027-{m:02d}", base * 1.05 * (1 + 0.01 * (m % 3)), base])
    return pd.DataFrame(rows, columns=["Cost_Center", "Account", "Period", "Budget", "Prior"])


def _checks(out):
    return set(out["Check"])


def test_clean_file_has_no_errors():
    out = check(_base())
    assert not (out["Severity"] == "Error").any()


def test_extra_and_missing_zero():
    df = _base()
    df.loc[5, "Budget"] *= 10
    df.loc[40, "Budget"] /= 10
    out = check(df)
    assert {"Possible extra zero", "Possible missing zero"} <= _checks(out)


def test_sign_flipped():
    df = _base()
    df.loc[7, "Budget"] *= -1
    out = check(df)
    assert out.loc[out["Check"] == "Sign flipped", "Period"].tolist() == [df.loc[7, "Period"]]


def test_year_in_one_month_reported_once():
    df = _base()
    idx = df.index[(df["Cost_Center"] == "CC1") & (df["Account"] == "A1")]
    total = df.loc[idx, "Budget"].sum()
    df.loc[idx, "Budget"] = 0.0
    df.loc[idx[3], "Budget"] = total
    out = check(df)
    line = out[(out["Cost_Center"] == "CC1") & (out["Account"] == "A1")]
    assert line["Check"].tolist() == ["Year in one month"]


def test_blank_duplicate_and_text_values():
    df = _base()
    df["Budget"] = df["Budget"].astype(object)
    df.loc[2, "Budget"] = "12,000"
    df = pd.concat([df, df.iloc[[10]]], ignore_index=True)
    df.loc[11, "Account"] = ""
    out = check(df)
    assert {"Budget not a number", "Duplicate row", "Blank key field"} <= _checks(out)


def test_missing_cost_center_and_empty_line():
    df = _base()
    df.loc[(df["Cost_Center"] == "CC2") & (df["Account"] == "A0"), "Budget"] = 0.0
    out = check(df, Settings(expected_cost_centers=["CC0", "CC9"]))
    assert out.loc[out["Check"] == "Cost center not submitted", "Cost_Center"].tolist() == ["CC9"]
    assert "Empty line" in _checks(out)


def test_works_without_prior_column():
    df = _base().drop(columns="Prior")
    idx = df.index[(df["Cost_Center"] == "CC0") & (df["Account"] == "A0")]
    df.loc[idx, "Budget"] = 0.0
    df.loc[idx[0], "Budget"] = 50000
    out = check(df)
    assert "Year in one month" in _checks(out)


def test_demo_catches_every_planted_error():
    df, truth = make()
    sc = score(check(df), truth)
    assert sc["caught"] == sc["planted"] == 40
    assert sc["false_error_lines"] == 0


def test_cli_exit_codes(tmp_path):
    p = tmp_path / "b.csv"
    _base().to_csv(p, index=False)
    assert main(["run", "--budget", str(p), "--out", str(tmp_path / "o")]) == 0
    bad = _base()
    bad.loc[3, "Budget"] *= -1
    bad.to_csv(p, index=False)
    assert main(["run", "--budget", str(p), "--out", str(tmp_path / "o")]) == 1
    pd.DataFrame({"x": [1]}).to_csv(p, index=False)
    assert main(["run", "--budget", str(p), "--out", str(tmp_path / "o")]) == 2
    assert (tmp_path / "o" / "issues.csv").exists()


def test_extra_zero_on_a_growing_line_is_an_error():
    # The line is budgeted 60% above last year. A x10 typo is then 16x last year, which a
    # fixed 6x-15x band called "Unusual change" (Warning). Against the line's own level it is 10x.
    df = _base()
    line = (df["Cost_Center"] == "CC1") & (df["Account"] == "A2")
    df.loc[line, "Budget"] = df.loc[line, "Prior"] * 1.6
    i = df.index[line][4]
    df.loc[i, "Budget"] *= 10
    out = check(df)
    hit = out[(out["Period"] == df.loc[i, "Period"]) & (out["Cost_Center"] == "CC1") & (out["Account"] == "A2")]
    assert "Possible extra zero" in set(hit["Check"])
    assert (hit.loc[hit["Check"] == "Possible extra zero", "Severity"] == "Error").all()


def test_seed_sweep_has_no_misses_or_false_errors():
    # Seeds 34, 115 and 168 each missed one x10 typo with the fixed 6x-15x band in 1.0.0.
    for seed in (1, 2, 3, 34, 115, 168):
        df, truth = make(seed=seed)
        sc = score(check(df), truth)
        assert sc["caught"] == sc["planted"], seed
        assert sc["false_error_lines"] == 0, seed
