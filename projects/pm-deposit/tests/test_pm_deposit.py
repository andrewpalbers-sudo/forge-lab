"""Every expected date and amount here is worked out by hand from a calendar, not by the tool."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pm_deposit.__main__ import main

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
HEADER = "id,jurisdiction,move_out,deposit,deductions\n"
RULES = '{"MAPLE": 21, "RIVER": 30}'


@pytest.fixture
def due(tmp_path, capsys):
    """Run `due` on CSV rows; return (exit code, stdout, stderr)."""
    def run(rows, as_of="2026-12-15", rules=RULES, header=HEADER, flags=("--json",)):
        (tmp_path / "moveouts.csv").write_text(header + rows, encoding="utf-8")
        (tmp_path / "rules.json").write_text(rules, encoding="utf-8")
        argv = ["due", str(tmp_path / "moveouts.csv"), "--rules", str(tmp_path / "rules.json"), "--as-of", as_of, *flags]
        try:
            code = main(argv)
        except SystemExit as e:
            code = e.code
        captured = capsys.readouterr()
        return code, captured.out, captured.err
    return run


def one(result):
    """The single move-out in a JSON result."""
    (row,) = json.loads(result[1])["move_outs"]
    return row


def test_fixture_command_prints_every_field():
    run = subprocess.run(
        [sys.executable, "-m", "pm_deposit", "due", "tests/fixtures/moveouts.csv", "--rules", "tests/fixtures/rules.json",
         "--as-of", "2026-12-15", "--json"], cwd=ROOT, capture_output=True, text=True)
    assert run.returncode == 1  # M02 is overdue
    report = json.loads(run.stdout)
    assert report["as_of"] == "2026-12-15"
    rows = {r["id"]: r for r in report["move_outs"]}
    assert list(rows) == ["M02", "M01", "M04", "M03"]  # earliest due date first
    assert rows["M01"] == {
        "id": "M01", "jurisdiction": "MAPLE", "window_days": 21, "move_out": "2026-11-24", "due": "2026-12-15",
        "status": "due_today", "days_remaining": 0, "days_overdue": 0, "deposit": "1500.00",
        "deductions": [{"label": "cleaning", "amount": "0.10"}, {"label": "key copy", "amount": "0.20"}],
        "total_deductions": "0.30", "balance_due": "1499.70", "owed_by_tenant": "0.00",
    }
    assert (rows["M02"]["due"], rows["M02"]["status"], rows["M02"]["days_overdue"]) == ("2026-12-14", "overdue", 1)
    assert (rows["M02"]["total_deductions"], rows["M02"]["balance_due"]) == ("475.50", "724.50")
    # 2028-02-10 + 19 days = 29 Feb, + 11 = 11 Mar
    assert (rows["M03"]["due"], rows["M03"]["balance_due"], rows["M03"]["deductions"]) == ("2028-03-11", "900.00", [])
    assert (rows["M04"]["due"], rows["M04"]["days_remaining"]) == ("2026-12-30", 15)
    assert (rows["M04"]["balance_due"], rows["M04"]["owed_by_tenant"]) == ("0.00", "250.25")


@pytest.mark.parametrize("row, expected", [
    ("a,MAPLE,2027-01-20,100,", "2027-02-10"),  # 11 days to 31 Jan, 10 more
    ("a,MAPLE,2026-12-20,100,", "2027-01-10"),  # across a year end
    ("a,RIVER,2028-01-31,100,", "2028-03-01"),  # 29 days to 29 Feb, 1 more
    ("a,RIVER,2028-01-30,100,", "2028-02-29"),  # lands on the leap day
    ("a,RIVER,2027-01-31,100,", "2027-03-02"),  # same dates in a year without 29 Feb
])
def test_due_date_counts_calendar_days(due, row, expected):
    assert one(due(row))["due"] == expected


@pytest.mark.parametrize("as_of, code, state, remaining, overdue", [
    ("2026-12-14", 0, "open", 1, 0),
    ("2026-12-15", 0, "due_today", 0, 0),
    ("2026-12-16", 1, "overdue", 0, 1),
    ("2027-01-15", 1, "overdue", 0, 31),
])
def test_days_around_the_due_date(due, as_of, code, state, remaining, overdue):
    result = due("a,MAPLE,2026-11-24,100,", as_of=as_of)
    row = one(result)
    assert result[0] == code
    assert (row["status"], row["days_remaining"], row["days_overdue"]) == (state, remaining, overdue)


@pytest.mark.parametrize("deposit, deductions, total, balance, owed", [
    ("0.30", "a: 0.10; b: 0.20", "0.30", "0.00", "0.00"),  # binary floats would leave a remainder
    ("100", "a: 100.01", "100.01", "0.00", "0.01"),
    ("100", "a: 99.99", "99.99", "0.01", "0.00"),
    ("0", "a: 5.5", "5.50", "0.00", "5.50"),
    ("100", "cleaning: 10; cleaning: 10", "20.00", "80.00", "0.00"),  # same label twice is two items
])
def test_money_is_exact(due, deposit, deductions, total, balance, owed):
    row = one(due(f"a,MAPLE,2026-12-01,{deposit},{deductions}"))
    assert (row["total_deductions"], row["balance_due"], row["owed_by_tenant"]) == (total, balance, owed)


GOOD = "M01,MAPLE,2026-12-01,100,\n"


@pytest.mark.parametrize("bad, message", [
    ("M02,OAK,2026-12-01,100,", "jurisdiction 'OAK'"),
    ("M02,maple,2026-12-01,100,", "jurisdiction 'maple'"),
    ("M02,,2026-12-01,100,", "jurisdiction ''"),
    ("M01,RIVER,2026-12-02,100,", "duplicate id, first used on line 2"),
    ("M02,MAPLE,2026-12-01,-100,", "'-100' is negative"),
    ("M02,MAPLE,2026-12-01,100,cleaning: -5", "'-5' is negative"),
    ("M02,MAPLE,2026-02-29,100,", "not a real date"),
    ("M02,MAPLE,20261201,100,", "not a YYYY-MM-DD date"),
    ("M02,MAPLE,12/01/2026,100,", "not a YYYY-MM-DD date"),
    ("M02,MAPLE,9999-12-31,100,", "too late"),
    ("M02,MAPLE,2026-12-01,,", "not an amount"),
    ("M02,MAPLE,2026-12-01,$100,", "not an amount"),
    ("M02,MAPLE,2026-12-01,NaN,", "not an amount"),
    ("M02,MAPLE,2026-12-01,1e3,", "not an amount"),
    ("M02,MAPLE,2026-12-01,1.005,", "not an amount"),
    ('M02,MAPLE,2026-12-01,"1,200.00",', "not an amount"),
    ("M02,MAPLE,2026-12-01,100,50.00", "not 'label: amount'"),
    ("M02,MAPLE,2026-12-01,100,cleaning: 5;", "not 'label: amount'"),
    ("M02,MAPLE,2026-12-01,100,: 5", "not 'label: amount'"),
    ('M02,MAPLE,2026-12-01,100,"cleaning: 50, paint: 20"', "not 'label: amount'"),
    ('M02,MAPLE,2026-12-01,100,"cleaning $50, paint: 20"', "not 'label: amount'"),
])
def test_bad_row_exits_2_naming_it(due, bad, message):
    code, out, err = due(GOOD + bad)
    assert (code, out) == (2, "")
    assert "line 3 (id 'M0" in err and bad[:3] in err and message in err


@pytest.mark.parametrize("rows, message", [
    ("", "no move-outs"),
    (",MAPLE,2026-12-01,100,", "line 2: empty id"),
    ("M01,MAPLE,2026-12-01,1,200.00,", "line 2 (starts 'M01'): expected 5 columns, got 6"),
    ("M01,MAPLE,2026-12-01,100", "expected 5 columns, got 4"),
    ('M01,MAPLE,2026-12-01,100,"cleaning: 5', "line 2"),
])
def test_bad_file_exits_2(due, rows, message):
    code, _, err = due(rows)
    assert code == 2 and message in err


def test_line_number_counts_lines_inside_quoted_cells(due):
    code, _, err = due('M01,MAPLE,2026-12-01,100,"cleaning: 5;\npaint: 6"\n\nM02,OAK,2026-12-01,100,')
    assert code == 2 and "line 5 (id 'M02')" in err


@pytest.mark.parametrize("header, message", [
    ("id,jurisdiction,move_out,deposit\n", "'deductions' is missing"),
    ("id,id,jurisdiction,move_out,deposit,deductions\n", "'id' is repeated"),
])
def test_bad_header_exits_2(due, header, message):
    code, _, err = due(GOOD, header=header)
    assert code == 2 and message in err


@pytest.mark.parametrize("rules, message", [
    ('{"MAPLE": 21, "MAPLE": 30}', "more than once"),
    ('{"MAPLE": 0}', "window 0"),
    ('{"MAPLE": -21}', "window -21"),
    ('{"MAPLE": 367}', "window 367"),
    ('{"MAPLE": "21"}', "window '21'"),
    ('{"MAPLE": 21.0}', "window 21.0"),
    ('{"MAPLE": true}', "window True"),
    ('{" MAPLE": 21}', "spaces around it"),
    ('["MAPLE"]', "JSON object"),
    ("{}", "JSON object"),
    ("MAPLE=21", "not valid JSON"),
    pytest.param("[" * 100_000, "not valid JSON", id="deeply nested"),
])
def test_bad_rules_exit_2(due, rules, message):
    code, _, err = due(GOOD, rules=rules)
    assert code == 2 and "rules.json: " in err and message in err


@pytest.mark.parametrize("as_of", ["2026-13-01", "today", "2026-12-1"])
def test_bad_as_of_exits_2(due, as_of):
    code, _, err = due(GOOD, as_of=as_of)
    assert code == 2 and "--as-of" in err


def test_missing_file_exits_2(capsys):
    with pytest.raises(SystemExit) as e:
        main(["due", "nope.csv", "--rules", str(FIXTURES / "rules.json"), "--as-of", "2026-12-15"])
    assert e.value.code == 2 and "nope.csv" in capsys.readouterr().err


def test_byte_order_mark_and_crlf_are_accepted(due):
    row = one(due("a,MAPLE,2026-11-24,100,paint: 5\r\n", header="\ufeff" + HEADER.replace("\n", "\r\n")))
    assert (row["due"], row["balance_due"]) == ("2026-12-15", "95.00")


def test_text_report(due):
    rows = "a,MAPLE,2026-11-23,100,paint: 150.25\nb,MAPLE,2026-11-24,100,paint: 5\nc,RIVER,2026-11-24,100,"
    code, out, _ = due(rows, flags=())
    assert code == 1
    assert out.splitlines() == [
        "Deposits as of 2026-12-15",
        "  a (MAPLE, 21 days): due 2026-12-14, OVERDUE by 1 day(s); deposit 100.00 - deductions 150.25 = return 0.00, tenant owes 50.25",
        "  b (MAPLE, 21 days): due 2026-12-15, due today; deposit 100.00 - deductions 5.00 = return 95.00",
        "  c (RIVER, 30 days): due 2026-12-24, 9 day(s) left; deposit 100.00 - deductions 0.00 = return 100.00",
    ]
