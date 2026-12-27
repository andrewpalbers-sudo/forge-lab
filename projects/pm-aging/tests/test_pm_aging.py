from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from pm_aging.__main__ import main
from pm_aging.aging import age_all, bucket_for, total
from pm_aging.load import Charge, Payment

FIX = Path(__file__).parent / "fixtures"
AS_OF = "2026-12-31"
D = date.fromisoformat


def write(tmp: Path, charges: list[str], payments: list[str]) -> tuple[Path, Path]:
    c, p = tmp / "charges.csv", tmp / "payments.csv"
    c.write_text("charge_id,unit,due_date,amount\n" + "".join(r + "\n" for r in charges), encoding="utf-8")
    p.write_text("payment_id,unit,date,amount\n" + "".join(r + "\n" for r in payments), encoding="utf-8")
    return c, p


def report(capsys: pytest.CaptureFixture[str], c: Path, p: Path, as_of: str = AS_OF) -> tuple[int, dict]:
    code = main(["report", str(c), str(p), "--as-of", as_of, "--json"])
    out = capsys.readouterr().out
    return code, (json.loads(out) if code != 2 else {})


def unit_row(data: dict, unit: str) -> dict:
    return next(u for u in data["units"] if u["unit"] == unit)


FOUR_A = ["C1,4A,2026-10-01,1000", "C2,4A,2026-11-01,1000", "C3,4A,2026-12-01,1000"]


def test_4a_partial_payment(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, data = report(capsys, *write(tmp_path, FOUR_A, ["P1,4A,2026-11-05,1500"]))
    row = unit_row(data, "4A")
    assert (row["0-30"], row["31-60"], row["61-90"], row["90+"], row["credit"]) == (
        "1000.00", "500.00", "0.00", "0.00", "0.00")
    assert code == 1


def test_4a_overpayment_is_credit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, data = report(capsys, *write(tmp_path, FOUR_A, ["P1,4A,2026-11-05,3200"]))
    row = unit_row(data, "4A")
    assert row["credit"] == "200.00" and row["balance"] == "0.00"
    assert all(row[b] == "0.00" for b in ("0-30", "31-60", "61-90", "90+"))
    assert code == 0


@pytest.mark.parametrize("age,bucket", [(0, "0-30"), (30, "0-30"), (31, "31-60"), (60, "31-60"),
                                        (61, "61-90"), (90, "61-90"), (91, "90+"), (400, "90+")])
def test_bucket_edges(age: int, bucket: str) -> None:
    assert bucket_for(age) == bucket


def test_ages_through_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    as_of = D(AS_OF)
    expected = {30: "0-30", 31: "31-60", 60: "31-60", 61: "61-90", 90: "61-90", 91: "90+"}
    charges = [f"C{age},U{age},{as_of - timedelta(days=age)},10" for age in expected]
    _, data = report(capsys, *write(tmp_path, charges, []))
    for age, bucket in expected.items():
        row = unit_row(data, f"U{age}")
        assert row[bucket] == "10.00", (age, row)
        assert row["balance"] == "10.00"


def test_due_on_as_of_counts_day_after_does_not(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, data = report(capsys, *write(tmp_path, ["C1,8,2026-12-31,100", "C2,8,2027-01-01,999"], []))
    row = unit_row(data, "8")
    assert row["0-30"] == "100.00" and row["balance"] == "100.00"
    assert code == 1


def test_payment_after_as_of_is_ignored(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, data = report(capsys, *write(tmp_path, ["C1,8,2026-12-01,100"],
                                       ["P1,8,2027-01-01,100", "P2,8,2026-12-31,40"]))
    row = unit_row(data, "8")
    assert row["balance"] == "60.00" and row["credit"] == "0.00"
    assert code == 1


def test_same_day_charges_cleared_lowest_id_first(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # C-B comes first in the file, but C-A has the lower id, so the 300 payment clears C-A
    charges = ["C-B,3,2026-12-01,500", "C-A,3,2026-12-01,300"]
    _, data = report(capsys, *write(tmp_path, charges, ["P,3,2026-12-02,300"]))
    assert unit_row(data, "3")["open"] == [{"charge_id": "C-B", "due_date": "2026-12-01", "age": 30, "amount": "500.00"}]


def test_oldest_due_date_paid_first_regardless_of_id() -> None:
    charges = [Charge("A-new", "3", D("2026-12-01"), 100), Charge("Z-old", "3", D("2026-09-01"), 100)]
    rows = age_all(charges, [Payment("P", "3", D("2026-12-02"), 100)], D(AS_OF))
    assert [c.charge_id for c, _, _ in rows[0].open] == ["A-new"]
    assert rows[0].buckets["0-30"] == 100 and rows[0].buckets["90+"] == 0


def test_units_5_and_15_never_share(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, data = report(capsys, *write(tmp_path, ["C1,5,2026-12-01,100", "C2,15,2026-12-01,100"],
                                       ["P1,15,2026-12-02,100"]))
    assert unit_row(data, "5")["balance"] == "100.00"
    assert unit_row(data, "15")["balance"] == "0.00"
    assert unit_row(data, "15")["credit"] == "0.00"
    assert code == 1


def test_payment_for_unit_without_charges_is_credit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, data = report(capsys, *write(tmp_path, ["C1,5,2026-12-01,100"],
                                       ["P1,5,2026-12-01,100", "P2,12,2026-12-10,75.5"]))
    assert unit_row(data, "12")["credit"] == "75.50"
    assert unit_row(data, "12")["balance"] == "0.00"
    assert data["total"]["credit"] == "75.50"
    assert code == 0


def test_credit_is_never_applied_to_a_later_uncounted_charge(tmp_path: Path,
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    code, data = report(capsys, *write(tmp_path, ["C1,5,2027-01-01,100"], ["P1,5,2026-12-01,100"]))
    assert unit_row(data, "5")["credit"] == "100.00" and code == 0


def test_buckets_plus_applied_equal_counted_charges() -> None:
    from pm_aging.load import load_charges, load_payments
    charges, payments = load_charges(FIX / "charges.csv"), load_payments(FIX / "payments.csv")
    rows = age_all(charges, payments, D(AS_OF))
    for r in rows:
        assert r.balance + r.applied == r.charged
    tot = total(rows)
    counted = sum(c.cents for c in charges if c.due_date <= D(AS_OF))
    assert tot.balance + tot.applied == counted == 755050
    paid = sum(p.cents for p in payments if p.date <= D(AS_OF))
    assert tot.applied + tot.credit == paid


def test_fixture_hand_computed(capsys: pytest.CaptureFixture[str]) -> None:
    code, data = report(capsys, FIX / "charges.csv", FIX / "payments.csv")
    assert code == 1
    assert data["as_of"] == AS_OF
    assert [u["unit"] for u in data["units"]] == ["12", "15", "4A", "5", "7B", "9"]
    four_a = unit_row(data, "4A")
    assert {k: v for k, v in four_a.items() if k != "open"} == {
        "unit": "4A", "0-30": "1000.00", "31-60": "500.00", "61-90": "0.00",
        "90+": "0.00", "balance": "1500.00", "credit": "0.00"}
    assert [(o["charge_id"], o["age"], o["amount"]) for o in four_a["open"]] == [
        ("C02", 60, "500.00"), ("C03", 30, "1000.00")]
    assert unit_row(data, "5")["0-30"] == "850.00" and unit_row(data, "5")["90+"] == "0.00"
    assert unit_row(data, "9")["61-90"] == "700.50"
    assert unit_row(data, "15")["credit"] == "50.00"
    assert unit_row(data, "7B")["balance"] == "0.00"
    assert data["total"] == {"0-30": "1850.00", "31-60": "500.00", "61-90": "700.50", "90+": "0.00",
                             "balance": "3050.50", "credit": "150.00"}


def test_json_shape_money_strings(capsys: pytest.CaptureFixture[str]) -> None:
    _, data = report(capsys, FIX / "charges.csv", FIX / "payments.csv")
    assert set(data) == {"units", "total", "as_of"}
    for row in [*data["units"], data["total"]]:
        for key, value in row.items():
            if key in ("unit", "open"):
                continue
            assert isinstance(value, str)
            whole, frac = value.split(".")
            assert whole.isdigit() and len(frac) == 2 and frac.isdigit()
        for item in row.get("open", []):
            assert isinstance(item["amount"], str) and item["amount"].split(".")[1].isdigit()


def test_text_report(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["report", str(FIX / "charges.csv"), str(FIX / "payments.csv"), "--as-of", AS_OF])
    out = capsys.readouterr().out
    assert code == 1
    assert out.splitlines()[0] == "Aging as of 2026-12-31"
    assert out.splitlines()[-1].split() == ["TOTAL", "1850.00", "500.00", "700.50", "0.00", "3050.50", "150.00"]


def test_nothing_owed_exit_0(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert report(capsys, *write(tmp_path, [], []))[0] == 0


# --- exit 2 ----------------------------------------------------------------------------

GOOD_C, GOOD_P = "C1,5,2026-12-01,100", "P1,5,2026-12-02,100"


@pytest.mark.parametrize("charges,payments", [
    (["C1,5,2026-13-01,100"], [GOOD_P]),          # bad date
    (["C1,5,20261201,100"], [GOOD_P]),            # not YYYY-MM-DD
    ([GOOD_C], ["P1,5,2026-2-3,100"]),
    (["C1,5,2026-12-01,-5"], [GOOD_P]),           # negative
    (["C1,5,2026-12-01,0"], [GOOD_P]),            # zero
    ([GOOD_C], ["P1,5,2026-12-02,0.00"]),
    (["C1,5,2026-12-01,10.005"], [GOOD_P]),       # more than two decimals
    (["C1,5,2026-12-01,$100"], [GOOD_P]),         # not a plain number
    (["C1,5,2026-12-01,1e3"], [GOOD_P]),
    ([GOOD_C, "C1,6,2026-12-01,100"], [GOOD_P]),  # duplicate charge_id
    ([GOOD_C], [GOOD_P, "P1,6,2026-12-02,5"]),    # duplicate payment_id
    (["C1,,2026-12-01,100"], [GOOD_P]),           # empty unit
])
def test_exit_2_bad_rows(tmp_path: Path, capsys: pytest.CaptureFixture[str], charges: list[str],
                         payments: list[str]) -> None:
    assert report(capsys, *write(tmp_path, charges, payments))[0] == 2


def test_exit_2_missing_column(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    c, p = write(tmp_path, [GOOD_C], [GOOD_P])
    c.write_text("charge_id,unit,amount\nC1,5,100\n", encoding="utf-8")
    assert main(["report", str(c), str(p), "--as-of", AS_OF]) == 2
    assert "missing column(s): due_date" in capsys.readouterr().err
    c2, _ = write(tmp_path, [GOOD_C], [GOOD_P])
    p.write_text("payment_id,date,amount\nP1,2026-12-02,100\n", encoding="utf-8")
    assert report(capsys, c2, p)[0] == 2


def test_exit_2_unreadable_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    c, p = write(tmp_path, [GOOD_C], [GOOD_P])
    assert report(capsys, tmp_path / "missing.csv", p)[0] == 2
    assert report(capsys, c, tmp_path / "missing.csv")[0] == 2
    bad = tmp_path / "bin.csv"
    bad.write_bytes(b"\xff\xfe\x00\x01")
    assert report(capsys, bad, p)[0] == 2
    big = tmp_path / "big.csv"
    big.write_text('charge_id,unit,due_date,amount\n"' + "x" * 200_000 + '",5,2026-12-01,1\n', encoding="utf-8")
    assert report(capsys, big, p)[0] == 2


def test_exit_2_bad_as_of(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert report(capsys, *write(tmp_path, [GOOD_C], [GOOD_P]), as_of="2026-12-32")[0] == 2


@pytest.mark.parametrize("charges,payments", [
    (["C1,5,2026-12-01,1,000"], [GOOD_P]),        # unquoted thousands separator must not become $1
    ([GOOD_C], ["P1,5,2026-12-02,1,500"]),
    (['C1,5,2026-12-01,"1,000"'], [GOOD_P]),      # quoted, still not a plain amount
])
def test_exit_2_extra_fields_or_commas(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                       charges: list[str], payments: list[str]) -> None:
    assert report(capsys, *write(tmp_path, charges, payments))[0] == 2


def test_exit_2_duplicate_column(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    c, p = write(tmp_path, [GOOD_C], [GOOD_P])
    c.write_text("charge_id,unit,due_date,amount,amount\nC1,5,2026-12-01,100,5\n", encoding="utf-8")
    assert main(["report", str(c), str(p), "--as-of", AS_OF]) == 2
    assert "duplicate column" in capsys.readouterr().err
