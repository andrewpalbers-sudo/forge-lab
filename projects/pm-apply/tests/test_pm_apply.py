from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest

from pm_apply.__main__ import main
from pm_apply.check import below_ratio

FIX = Path(__file__).parent / "fixtures"
HEADER = "app_id,monthly_income,rent,id_provided,signed"


def write(tmp: Path, rows: list[str], header: str = HEADER) -> Path:
    path = tmp / "applications.csv"
    path.write_text(header + "\n" + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


def run(capsys: pytest.CaptureFixture[str], path: Path, *extra: str) -> tuple[int, dict]:
    code = main(["check", str(path), "--json", *extra])
    out = capsys.readouterr().out
    return code, (json.loads(out) if code != 2 else {})


def one(capsys: pytest.CaptureFixture[str], tmp_path: Path, row: str, *extra: str) -> dict:
    code, out = run(capsys, write(tmp_path, [row]), *extra)
    assert code in (0, 1)
    return out["applications"][0]


def bad(capsys: pytest.CaptureFixture[str], path: Path, *extra: str) -> str:
    code = main(["check", str(path), *extra])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    return captured.err


# --- income ratio, exact in cents -------------------------------------------------------------

def test_exactly_three_times_rent_is_ok(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,3000.00,1000.00,yes,yes") == {"app_id": "a1", "status": "OK", "reasons": []}


def test_one_cent_under_three_times_is_review(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,2999.99,1000.00,yes,yes") == {
        "app_id": "a1", "status": "REVIEW", "reasons": ["income_ratio"]}


def test_min_ratio_flag_lowers_the_bar(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,2500.00,1000.00,yes,yes")["status"] == "REVIEW"
    assert one(capsys, tmp_path, "a1,2500.00,1000.00,yes,yes", "--min-ratio", "2.5")["status"] == "OK"
    assert one(capsys, tmp_path, "a1,2499.99,1000.00,yes,yes", "--min-ratio", "2.5")["status"] == "REVIEW"


def test_ratio_just_above_and_just_below_three(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,1000.00,333.33,yes,yes")["status"] == "OK"  # 3.0003
    assert one(capsys, tmp_path, "a1,1000.00,333.34,yes,yes")["status"] == "REVIEW"  # 2.9999


def test_ratio_is_exact_where_floats_are_not():
    # 0.1 * 3 == 0.30000000000000004 in floats; in cents 30 is exactly 3 times 10.
    assert not below_ratio(30, 10, Fraction(3))
    assert below_ratio(29, 10, Fraction(3))
    assert not below_ratio(1001, 1000, Fraction("1.001"))
    assert below_ratio(1000, 1000, Fraction("1.001"))


def test_zero_income_is_review_not_bad_input(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,0,1000,yes,yes")["reasons"] == ["income_ratio"]


def test_amount_forms(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,3000,1000,yes,yes")["status"] == "OK"
    assert one(capsys, tmp_path, "a1,3000.5,1000.1,yes,yes")["status"] == "OK"  # 3000.50 >= 3000.30
    assert one(capsys, tmp_path, "a1,3000.2,1000.1,yes,yes")["status"] == "REVIEW"  # 3000.20 < 3000.30


# --- completeness ---------------------------------------------------------------------------------

def test_blank_signed_is_missing_field(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,3000.00,1000.00,yes,") == {
        "app_id": "a1", "status": "INCOMPLETE", "reasons": ["missing_field:signed"]}


def test_whitespace_only_field_counts_as_blank(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,3000.00,1000.00,  ,yes")["reasons"] == ["missing_field:id_provided"]


def test_signed_no_is_unsigned(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,3000.00,1000.00,yes,no") == {
        "app_id": "a1", "status": "INCOMPLETE", "reasons": ["unsigned"]}


def test_no_id_and_low_income_is_incomplete_and_lists_both(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,2000.00,1000.00,no,yes") == {
        "app_id": "a1", "status": "INCOMPLETE", "reasons": ["no_id", "income_ratio"]}


def test_incomplete_wins_over_review_in_status(capsys, tmp_path):
    got = one(capsys, tmp_path, "a1,100.00,1000.00,no,no")
    assert got["status"] == "INCOMPLETE"
    assert got["reasons"] == ["no_id", "unsigned", "income_ratio"]


def test_blank_income_is_incomplete_without_income_ratio(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,,1000.00,yes,yes") == {
        "app_id": "a1", "status": "INCOMPLETE", "reasons": ["missing_field:monthly_income"]}


def test_blank_rent_is_incomplete_without_income_ratio(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,1.00,,yes,yes")["reasons"] == ["missing_field:rent"]


def test_every_blank_field_is_listed_in_column_order(capsys, tmp_path):
    assert one(capsys, tmp_path, "a1,,,,")["reasons"] == [
        "missing_field:monthly_income", "missing_field:rent", "missing_field:id_provided", "missing_field:signed"]


def test_yes_yes_with_enough_income_has_no_reasons(capsys, tmp_path):
    # negative case: nothing flags a complete, qualifying application
    assert one(capsys, tmp_path, "a1,9000.00,1000.00,yes,yes")["reasons"] == []


# --- exit codes ---------------------------------------------------------------------------------

def test_exit_0_when_all_ok(capsys, tmp_path):
    code, out = run(capsys, write(tmp_path, ["a1,3000,1000,yes,yes", "a2,5000,1200,yes,yes"]))
    assert code == 0
    assert out["counts"] == {"OK": 2, "REVIEW": 0, "INCOMPLETE": 0}


def test_exit_1_for_one_review_among_ok(capsys, tmp_path):
    code, out = run(capsys, write(tmp_path, ["a1,3000,1000,yes,yes", "a2,2999.99,1000,yes,yes", "a3,4000,1000,yes,yes"]))
    assert code == 1
    assert [a["status"] for a in out["applications"]] == ["OK", "REVIEW", "OK"]


def test_exit_1_for_one_incomplete_among_ok(capsys, tmp_path):
    code, _ = run(capsys, write(tmp_path, ["a1,3000,1000,yes,yes", "a2,3000,1000,yes,no"]))
    assert code == 1


def test_fixture_end_to_end(capsys):
    code, out = run(capsys, FIX / "applications.csv")
    assert code == 1
    assert {a["app_id"]: a["status"] for a in out["applications"]} == {
        "A-100": "OK", "A-101": "REVIEW", "A-102": "INCOMPLETE", "A-103": "INCOMPLETE", "A-104": "OK"}


def test_text_output(capsys):
    assert main(["check", str(FIX / "applications.csv")]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Applications (minimum income/rent ratio 3.0)"
    assert lines[2] == "A-101\tREVIEW\tincome_ratio"
    assert lines[-2] == "ok=2 review=1 incomplete=2"


def test_text_output_escapes_a_newline_in_app_id(capsys, tmp_path):
    path = write(tmp_path, ['"x\nA-999\tOK",3000,1000,yes,no'])
    assert main(["check", str(path)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "x\\nA-999\\tOK\tINCOMPLETE\tunsigned"
    assert len(lines) == 4


def test_blank_lines_are_skipped(capsys, tmp_path):
    code, out = run(capsys, write(tmp_path, ["", "a1,3000,1000,yes,yes", ""]))
    assert code == 0 and len(out["applications"]) == 1


# --- bad input: exit 2, never 1 -----------------------------------------------------------------------

def test_unquoted_comma_amount_is_a_field_count_error(capsys, tmp_path):
    err = bad(capsys, write(tmp_path, ["a1,3,000.00,1000.00,yes,yes"]))
    assert "line 2: 6 fields, expected 5" in err


def test_too_few_fields(capsys, tmp_path):
    assert "line 2: 4 fields, expected 5" in bad(capsys, write(tmp_path, ["a1,3000,1000,yes"]))


def test_duplicate_header_column(capsys, tmp_path):
    assert "duplicate column: signed" in bad(capsys, write(tmp_path, [], header=HEADER + ",signed"))


def test_missing_header_column(capsys, tmp_path):
    err = bad(capsys, write(tmp_path, [], header="app_id,monthly_income,rent,id_provided"))
    assert "missing column: signed" in err


def test_extra_header_column(capsys, tmp_path):
    assert "extra column: notes" in bad(capsys, write(tmp_path, [], header=HEADER + ",notes"))


def test_empty_file(capsys, tmp_path):
    path = tmp_path / "applications.csv"
    path.write_text("", encoding="utf-8")
    assert "empty file" in bad(capsys, path)


def test_csv_error(capsys, tmp_path):
    # a lenient reader would read "3000"0 as 30000 and call the row OK
    assert "cannot read" in bad(capsys, write(tmp_path, ['a1,"3000"0,1000,yes,yes']))


def test_unterminated_quote_is_a_csv_error(capsys, tmp_path):
    assert "cannot read" in bad(capsys, write(tmp_path, ['a1,3000,1000,yes,"yes']))


def test_unreadable_file(capsys, tmp_path):
    assert "cannot read" in bad(capsys, tmp_path / "missing.csv")


def test_duplicate_app_id(capsys, tmp_path):
    err = bad(capsys, write(tmp_path, ["a1,3000,1000,yes,yes", "a1,3000,1000,yes,yes"]))
    assert "line 3: duplicate app_id 'a1'" in err


def test_blank_app_id(capsys, tmp_path):
    assert "line 2: empty app_id" in bad(capsys, write(tmp_path, [" ,3000,1000,yes,yes"]))


@pytest.mark.parametrize("amount", ["3000.001", "$3000", "-3000", "3e3", "abc", "3000.", ".50", "+3000"])
def test_bad_income_amount(capsys, tmp_path, amount):
    assert "monthly_income: bad amount" in bad(capsys, write(tmp_path, [f"a1,{amount},1000,yes,yes"]))


def test_bad_rent_amount(capsys, tmp_path):
    assert "rent: bad amount" in bad(capsys, write(tmp_path, ["a1,3000,1000.123,yes,yes"]))


@pytest.mark.parametrize("rent", ["0", "0.00", "000.0"])
def test_zero_rent(capsys, tmp_path, rent):
    assert "rent must be above zero" in bad(capsys, write(tmp_path, [f"a1,3000,{rent},yes,yes"]))


@pytest.mark.parametrize("column,row", [
    ("id_provided", "a1,3000,1000,Yes,yes"),
    ("id_provided", "a1,3000,1000,y,yes"),
    ("signed", "a1,3000,1000,yes,NO"),
    ("signed", "a1,3000,1000,yes,true"),
])
def test_yes_no_field_with_other_value(capsys, tmp_path, column, row):
    assert f"{column}: must be yes or no" in bad(capsys, write(tmp_path, [row]))


@pytest.mark.parametrize("ratio", ["0", "0.0", "-1", "abc", "nan", "inf", "", "1e3", "3/1", "9" * 5000])
def test_bad_min_ratio(capsys, tmp_path, ratio):
    assert "--min-ratio" in bad(capsys, write(tmp_path, ["a1,3000,1000,yes,yes"]), "--min-ratio", ratio)


def test_bad_row_after_good_rows_still_exits_2(capsys, tmp_path):
    # a REVIEW row before the bad one must not turn exit 2 into exit 1
    bad(capsys, write(tmp_path, ["a1,1000,1000,yes,yes", "a2,3000,1000,maybe,yes"]))


def test_columns_in_another_order(capsys, tmp_path):
    path = write(tmp_path, ["yes,no,a1,1000,3000"], header="signed,id_provided,app_id,rent,monthly_income")
    assert run(capsys, path)[1]["applications"][0]["reasons"] == ["no_id"]


def test_no_applications_exits_0(capsys, tmp_path):
    code, out = run(capsys, write(tmp_path, []))
    assert code == 0 and out["applications"] == []


@pytest.mark.parametrize("income", ["\uff13000", "\u0663000", "3000.\uff10\uff10"])
def test_non_ascii_digits_are_bad_amounts(capsys, tmp_path, income):
    assert "monthly_income: bad amount" in bad(capsys, write(tmp_path, [f"a1,{income},1000,yes,yes"]))


def test_non_ascii_digit_min_ratio_is_bad(capsys, tmp_path):
    assert "--min-ratio" in bad(capsys, write(tmp_path, ["a1,3000,1000,yes,yes"]), "--min-ratio", "\u0663")


def test_trailing_comma_header_names_the_empty_column(capsys, tmp_path):
    assert "extra column: ''" in bad(capsys, write(tmp_path, [], header=HEADER + ","))


def test_text_output_on_an_ascii_terminal_does_not_crash(tmp_path):
    import os
    import subprocess
    import sys
    path = write(tmp_path, ["\u00e91,3000,1000,yes,yes"])
    env = {**os.environ, "PYTHONIOENCODING": "ascii"}
    proc = subprocess.run([sys.executable, "-m", "pm_apply", "check", str(path)], capture_output=True,
                          text=True, encoding="ascii", env=env, cwd=Path(__file__).parents[1])
    assert proc.returncode == 0, proc.stderr
    assert "\\xe91\tOK" in proc.stdout
