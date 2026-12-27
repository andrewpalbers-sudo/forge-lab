"""Every expected count, rate and median here is worked out by hand, not by the tool."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pm_vendors.__main__ import main

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
HEADER = "order_id,vendor_id,opened,completed,estimate,invoice,callback\n"


@pytest.fixture
def card(tmp_path, capsys):
    """Run `scorecard --json` on CSV rows; return (exit code, parsed JSON or None, stderr)."""
    def run(rows, header=HEADER, flags=()):
        (tmp_path / "orders.csv").write_text(header + rows, encoding="utf-8")
        try:
            code = main(["scorecard", str(tmp_path / "orders.csv"), "--json", *flags])
        except SystemExit as e:
            code = e.code
        out = capsys.readouterr()
        return code, (json.loads(out.out) if out.out else None), out.err
    return run


def orders(vendor, n, callbacks=0, start=0, estimate="100.00", invoices=None, days=None):
    """n completed orders for one vendor; the first `callbacks` are callbacks."""
    lines = []
    for i in range(n):
        d = days[i] if days else 1
        inv = invoices[i] if invoices else estimate
        cb = "yes" if i < callbacks else "no"
        lines.append(f"{vendor}-{start + i},{vendor},2026-11-01,2026-11-{1 + d:02d},{estimate},{inv},{cb}\n")
    return "".join(lines)


def vendor(result, vendor_id):
    (row,) = [v for v in result[1]["vendors"] if v["vendor_id"] == vendor_id]
    return row


def test_fixture_command_text_and_exit():
    run = subprocess.run([sys.executable, "-m", "pm_vendors", "scorecard", str(FIXTURES / "orders.csv")],
                         cwd=ROOT, capture_output=True, text=True)
    assert run.returncode == 1
    lines = run.stdout.splitlines()
    assert [ln.split()[0] for ln in lines[2:]] == ["PLUMB1", "HVAC2", "PAINT3"]
    assert "REVIEW" in lines[2] and lines[2].rstrip().endswith("callback")


@pytest.mark.parametrize("n,status,code", [(5, "REVIEW", 1), (4, "TOO_FEW", 0)])
def test_callback_rate_040_review_only_with_enough_jobs(card, n, status, code):
    result = card(orders("V1", n, callbacks=2))
    row = vendor(result, "V1")
    assert result[0] == code
    assert row["status"] == status
    assert row["reasons"] == (["callback"] if status == "REVIEW" else [])
    assert row["callback_rate"] == (0.4 if n == 5 else 0.5)


def test_callback_rate_exactly_020_is_ok(card):
    result = card(orders("V1", 5, callbacks=1))
    assert result[0] == 0
    assert vendor(result, "V1")["status"] == "OK"
    assert vendor(result, "V1")["callback_rate"] == 0.2


def test_invoice_exactly_110_percent_is_not_over_one_cent_more_is(card):
    # estimate 100.00: 110.00 is exactly 1.10x, 110.01 is over
    rows = orders("A", 1, estimate="100.00", invoices=["110.00"]) + orders("B", 1, estimate="100.00", invoices=["110.01"])
    result = card(rows, flags=("--min-jobs", "1"))
    assert vendor(result, "A")["over_estimate_rate"] == 0.0
    assert vendor(result, "B")["over_estimate_rate"] == 1.0
    assert vendor(result, "B")["reasons"] == ["over_estimate"]


def test_over_estimate_rate_exactly_030_not_flagged_031_is(card):
    three = ["200.00"] * 3 + ["100.00"] * 7
    result = card(orders("V1", 10, invoices=three))
    assert vendor(result, "V1")["over_estimate_rate"] == 0.3
    assert vendor(result, "V1")["status"] == "OK" and result[0] == 0
    four = ["200.00"] * 4 + ["100.00"] * 6
    result = card(orders("V1", 10, invoices=four))
    assert vendor(result, "V1")["status"] == "REVIEW" and vendor(result, "V1")["reasons"] == ["over_estimate"]


def test_vendor_failing_both_rules_shows_both_reasons(card):
    result = card(orders("V1", 5, callbacks=2, invoices=["200.00"] * 2 + ["100.00"] * 3))
    assert vendor(result, "V1")["reasons"] == ["callback", "over_estimate"]


def test_open_order_counts_only_in_open_and_blank_invoice_left_out(card):
    rows = orders("V1", 2, invoices=["200.00", ""])
    rows += "O1,V1,2026-11-01,,100.00,100.00,yes\n"  # open, invoice not over: counting it would give 0.5
    row = vendor(card(rows, flags=("--min-jobs", "1")), "V1")
    assert (row["completed"], row["open"]) == (2, 1)
    assert row["over_estimate_rate"] == 1.0  # 1 over of 1 invoiced; the blank invoice is not in the denominator
    assert row["callback_rate"] == 0.0


def test_no_invoices_gives_null_over_rate_and_no_completed_gives_null_rates(card):
    rows = orders("A", 1, invoices=[""]) + "O1,B,2026-11-01,,100.00,,no\n"
    result = card(rows, flags=("--min-jobs", "1"))
    assert vendor(result, "A")["over_estimate_rate"] is None
    b = vendor(result, "B")
    assert (b["callback_rate"], b["over_estimate_rate"], b["median_days"], b["status"]) == (None, None, None, "TOO_FEW")


@pytest.mark.parametrize("days,expected", [([2, 3, 4, 5], 3.5), ([1, 3, 9], 3), ([9, 1, 3], 3)])
def test_median_days(card, days, expected):
    row = vendor(card(orders("V1", len(days), days=days)), "V1")
    assert row["median_days"] == expected


def test_vendor_ids_that_share_a_prefix_never_share_counts(card):
    rows = orders("V1", 5, callbacks=2) + orders("V12", 5)
    result = card(rows)
    assert vendor(result, "V1")["status"] == "REVIEW"
    assert vendor(result, "V12")["status"] == "OK"
    assert (vendor(result, "V1")["completed"], vendor(result, "V12")["completed"]) == (5, 5)


def test_sort_review_first_then_callback_desc_then_null_last(card):
    rows = (orders("Z", 5, invoices=["200.00"] * 2 + ["100.00"] * 3)      # REVIEW (over 0.4), callback 0.0
            + orders("A", 5, callbacks=1)                                # OK, callback 0.2 (higher than Z)
            + "O1,AB,2026-11-01,,100.00,,no\n"                           # TOO_FEW, callback null (sorts before B by id)
            + orders("B", 1, callbacks=0))                               # TOO_FEW, callback 0.0
    result = card(rows)
    assert [v["vendor_id"] for v in result[1]["vendors"]] == ["Z", "A", "B", "AB"]
    assert [v["status"] for v in result[1]["vendors"]] == ["REVIEW", "OK", "TOO_FEW", "TOO_FEW"]


def test_equal_rates_sort_by_vendor_id(card):
    result = card(orders("B", 1) + orders("A", 1), flags=("--min-jobs", "1"))
    assert [v["vendor_id"] for v in result[1]["vendors"]] == ["A", "B"]


def test_json_shape(card):
    data = card(orders("V1", 5, callbacks=2))[1]
    assert set(data) == {"min_jobs", "vendors"}
    assert {"vendor_id", "status", "reasons", "completed", "open", "median_days", "over_estimate_rate",
            "callback_rate"} <= set(data["vendors"][0])


@pytest.mark.parametrize("row,message", [
    ("W1,V1,2026-13-01,,100.00,,no\n", "opened"),
    ("W1,V1,2026-11-01,2026/11/02,100.00,,no\n", "completed"),
    ("W1,V1,2026-11-05,2026-11-04,100.00,,no\n", "before opened"),
    ("W1,V1,2026-11-01,,0,,no\n", "estimate"),
    ("W1,V1,2026-11-01,,-5.00,,no\n", "estimate"),
    ("W1,V1,2026-11-01,2026-11-02,100.00,-1.00,no\n", "invoice"),
    ("W1,V1,2026-11-01,,100.00,,maybe\n", "callback"),
    ("W1,V1,2026-11-01,,100.00,,YES\n", "callback"),
    ("W1,V1,2026-11-01,,100.00,,no\nW1,V2,2026-11-01,,100.00,,no\n", "duplicate order_id"),
])
def test_bad_rows_exit_2(card, row, message):
    code, data, err = card(row)
    assert code == 2 and data is None
    assert message in err


def test_missing_column_exits_2(card):
    code, _, err = card("W1,V1,2026-11-01,,100.00,no\n", header="order_id,vendor_id,opened,completed,estimate,callback\n")
    assert code == 2 and "invoice" in err


def test_unreadable_file_exits_2(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        main(["scorecard", str(tmp_path / "missing.csv")])
    assert e.value.code == 2


def test_min_jobs_must_be_positive(card):
    code, _, _ = card(orders("V1", 1), flags=("--min-jobs", "0"))
    assert code == 2


def test_row_with_extra_fields_exits_2(card):
    code, _, err = card("W1,V1,2026-11-01,,100.00,,no,stray\n")
    assert code == 2 and "too many fields" in err


def test_csv_parser_error_exits_2(card):
    code, data, err = card("W1,V1,2026-11-01,,100.00,," + "x" * 200_000 + "\n")
    assert code == 2 and data is None
