import json
from decimal import Decimal
from pathlib import Path

import pytest

from pm_ledger.__main__ import main
from pm_ledger.reconcile import charge_type, owner_totals, reconcile
from pm_ledger.records import LedgerError, parse_charges, parse_deposits, parse_month, parse_owners

FIX = Path(__file__).parent / "fixtures"
ARGS = [str(FIX / "bank.csv"), "--rent-roll", str(FIX / "rent-roll.csv"), "--owners", str(FIX / "owners.csv"), "--month", "2026-11"]


def _load(bank: str | None = None, roll: str | None = None, owners_text: str | None = None, month: str = "2026-11"):
    owners = parse_owners(owners_text or (FIX / "owners.csv").read_text())
    charges = parse_charges(roll or (FIX / "rent-roll.csv").read_text(), owners)
    deposits = parse_deposits(bank or (FIX / "bank.csv").read_text())
    return reconcile(deposits, charges, parse_month(month)), owners, deposits


@pytest.fixture(scope="module")
def run():
    return _load()


def _types(result) -> dict[str, str]:
    return {s.charge.charge_id: charge_type(s) for s in result.charges}


def test_each_match_type_on_the_fixture(run):
    result, _, _ = run
    assert _types(result) == {
        "C01": "exact", "C02": "partial", "C03": "split", "C04": "split", "C05": "multiple",
        "C06": "unpaid", "C07": "exact", "C08": "overpaid", "C09": "split", "C10": "split",
    }
    assert [d.deposit_id for d in result.unmatched] == ["D06"]


def test_partial_and_split_balances(run):
    states = {s.charge.charge_id: s for s in run[0].charges}
    assert states["C02"].balance == Decimal("500.00")
    assert (states["C09"].applied, states["C10"].applied, states["C10"].balance) == (Decimal("1100.00"), Decimal("900.00"), Decimal("100.00"))
    assert states["C05"].deposit_ids == ["D04", "D05"]
    assert states["C08"].credit == Decimal("50.00")


def test_rows_outside_the_month_are_listed_not_applied(run):
    result, _, _ = run
    assert "C00" not in {s.charge.charge_id for s in result.charges}
    used = {a.deposit_id for a in result.allocations} | {d.deposit_id for d in result.unmatched}
    assert {"D00", "D10"}.isdisjoint(used)
    assert [(d.deposit_id, names) for d, names in result.outside_month] == [("D00", True), ("D10", True)]


def test_owner_collected_from_bank_csv_independently(run):
    """Recompute each owner's take straight from the bank file: a deposit naming units of one
    owner goes wholly to that owner; D09 (5A of O2, 5B of O3) is split by hand: 1100 + 900."""
    result, owners, _ = run
    roll = [line.split(",") for line in (FIX / "rent-roll.csv").read_text().splitlines()[1:]]
    unit_owner = {r[1]: r[3] for r in roll if r[4].startswith("2026-11")}
    expected = {o: Decimal("0") for o in owners}
    for line in (FIX / "bank.csv").read_text().splitlines()[1:]:
        dep_id, day, amount, memo = line.split(",", 3)
        tokens = set(memo.upper().replace("/", " ").split())
        named = {unit_owner[u] for u in unit_owner if u in tokens}
        if day.startswith("2026-11") and len(named) == 1:
            expected[named.pop()] += Decimal(amount)
    expected["O2"] += Decimal("1100.00")
    expected["O3"] += Decimal("900.00")
    assert {o["owner_id"]: o["collected"] for o in owner_totals(result, owners)} == expected


def test_credit_on_a_split_charge_is_reported_and_needs_follow_up(tmp_path, capsys):
    (tmp_path / "o.csv").write_text("owner_id,name,fee_rate\nO1,Owner One,0.1\n")
    (tmp_path / "r.csv").write_text("charge_id,unit,owner_id,due_date,amount\nC1,1A,O1,2026-11-01,100\nC2,1B,O1,2026-11-01,100\n")
    (tmp_path / "b.csv").write_text("deposit_id,date,amount,memo\nD1,2026-11-03,300.00,RENT 1A 1B\n")
    args = [str(tmp_path / "b.csv"), "--rent-roll", str(tmp_path / "r.csv"), "--owners", str(tmp_path / "o.csv"), "--month", "2026-11"]
    assert main(["reconcile", *args, "--json"]) == 1
    m = {x["charge_id"]: x for x in json.loads(capsys.readouterr().out)["matches"]}
    assert (m["C2"]["type"], m["C2"]["split"], m["C2"]["credit"], m["C1"]["credit"]) == ("split", True, "100.00", "0.00")


def test_out_of_month_payment_for_this_months_unit_needs_follow_up(tmp_path, capsys):
    (tmp_path / "o.csv").write_text("owner_id,name,fee_rate\nO1,Owner One,0.1\n")
    (tmp_path / "r.csv").write_text("charge_id,unit,owner_id,due_date,amount\nC1,9A,O1,2026-11-01,1000\n")
    (tmp_path / "b.csv").write_text("deposit_id,date,amount,memo\nD0,2026-10-31,1000.00,RENT 9A EARLY\n")
    args = [str(tmp_path / "b.csv"), "--rent-roll", str(tmp_path / "r.csv"), "--owners", str(tmp_path / "o.csv"), "--month", "2026-11"]
    assert main(["reconcile", *args]) == 1
    assert "outside_month_deposit D0 2026-10-31" in capsys.readouterr().out


def test_owner_collected_equals_deposits_matched_to_their_units(run):
    result, owners, deposits = run
    totals = {o["owner_id"]: o for o in owner_totals(result, owners)}
    owner_of = {s.charge.charge_id: s.charge.owner_id for s in result.charges}
    for oid, row in totals.items():
        matched = sum((a.amount for a in result.allocations if owner_of[a.charge_id] == oid), Decimal("0"))
        assert row["collected"] == matched
    # and every in-month deposit that matched a unit is fully accounted for, once
    in_month = [d for d in deposits if (d.day.year, d.day.month) == (2026, 11)]
    matched_total = sum((d.amount for d in in_month if d not in result.unmatched), Decimal("0"))
    assert sum((r["collected"] for r in totals.values()), Decimal("0")) == matched_total
    per_deposit: dict[str, Decimal] = {}
    for a in result.allocations:
        per_deposit[a.deposit_id] = per_deposit.get(a.deposit_id, Decimal("0")) + a.amount
    assert all(per_deposit[d.deposit_id] == d.amount for d in in_month if d not in result.unmatched)


def test_owner_statements_match_hand_computed_values(run):
    result, owners, _ = run
    got = {o["owner_id"]: (o["collected"], o["management_fee"], o["net_to_owner"], o["outstanding"]) for o in owner_totals(result, owners)}
    D = Decimal
    assert got == {
        "O1": (D("4950.00"), D("396.00"), D("4554.00"), D("500.00")),   # 1450 + 1000 + 2500 at 8%
        "O2": (D("2700.00"), D("270.00"), D("2430.00"), D("1550.00")),  # 1600 + 1100 (split share) at 10%
        "O3": (D("3483.33"), D("261.25"), D("3222.08"), D("100.00")),   # 1333.33 + 1250 + 900 at 7.5%, 261.24975 rounds half-up
    }


def test_unit_tokens_match_whole_words_only():
    roll = "charge_id,unit,owner_id,due_date,amount\nC1,1,O1,2026-11-01,100.00\nC2,10,O1,2026-11-01,200.00\n"
    bank = "deposit_id,date,amount,memo\nD1,2026-11-02,200.00,RENT UNIT 10\nD2,2026-11-02,50.00,UNIT 100\n"
    result, _, _ = _load(bank, roll)
    assert _types(result) == {"C1": "unpaid", "C2": "exact"}
    assert [d.deposit_id for d in result.unmatched] == ["D2"]


def test_split_skips_a_charge_already_paid():
    roll = "charge_id,unit,owner_id,due_date,amount\nC1,7A,O1,2026-11-01,100.00\nC2,7B,O1,2026-11-01,100.00\n"
    bank = "deposit_id,date,amount,memo\nD1,2026-11-01,100.00,7A\nD2,2026-11-02,100.00,7A 7B\n"
    result, _, _ = _load(bank, roll)
    states = {s.charge.charge_id: s for s in result.charges}
    assert _types(result) == {"C1": "exact", "C2": "split"}
    assert states["C1"].deposit_ids == ["D1"] and states["C2"].applied == Decimal("100.00")


def test_cli_json_prints_matches_and_owner_totals(capsys):
    assert main(["reconcile", *ARGS, "--json"]) == 1  # unpaid, partial and unmatched need follow-up
    out = json.loads(capsys.readouterr().out)
    types = {m["type"] for m in out["matches"]}
    assert {"exact", "partial", "split", "multiple", "unpaid", "unmatched_deposit"} <= types
    o3 = next(o for o in out["owners"] if o["owner_id"] == "O3")
    assert (o3["collected"], o3["management_fee"], o3["net_to_owner"], o3["fee_rate"]) == ("3483.33", "261.25", "3222.08", "0.075")


def test_cli_exits_0_when_everything_reconciles(tmp_path, capsys):
    (tmp_path / "o.csv").write_text("owner_id,name,fee_rate\nO1,Owner One,0.1\n")
    (tmp_path / "r.csv").write_text("charge_id,unit,owner_id,due_date,amount\nC1,9A,O1,2026-11-01,1000\n")
    (tmp_path / "b.csv").write_text("deposit_id,date,amount,memo\nD1,2026-11-03,1000.00,RENT 9A\n")
    args = [str(tmp_path / "b.csv"), "--rent-roll", str(tmp_path / "r.csv"), "--owners", str(tmp_path / "o.csv"), "--month", "2026-11"]
    assert main(["reconcile", *args]) == 0
    assert "net 900.00" in capsys.readouterr().out


BANK_HEAD = "deposit_id,date,amount,memo\n"
ROLL_HEAD = "charge_id,unit,owner_id,due_date,amount\n"


@pytest.mark.parametrize("bank,roll", [
    (BANK_HEAD + "D1,2026-11-02,\"1,450.00\",1A\n", None),
    (BANK_HEAD + "D1,2026-11-02,$1450,1A\n", None),
    (BANK_HEAD + "D1,2026-11-02,-5.00,1A\n", None),
    (BANK_HEAD + "D1,2026-11-02,0,1A\n", None),
    (BANK_HEAD + "D1,2026-11-02,12.345,1A\n", None),
    (BANK_HEAD + "D1,2026-11-02,abc,1A\n", None),
    (BANK_HEAD + "D1,2026-13-02,10.00,1A\n", None),
    (BANK_HEAD + "D1,11/02/2026,10.00,1A\n", None),
    (BANK_HEAD + "D1,20261102,10.00,1A\n", None),
    (BANK_HEAD + "D1,2026-W45-1,10.00,1A\n", None),
    (BANK_HEAD + f"D1,2026-11-02,{'9' * 30},1A\n", None),
    (BANK_HEAD + f"D1,2026-11-02,10.00,{'x' * 200_000}\n", None),
    (f"deposit_id,date,amount,memo,{'x' * 200_000}\n", None),
    (None, ROLL_HEAD + "C1,1A,O1,20261101,10.00\n"),
    (BANK_HEAD + "D1,2026-11-02,10.00,1A\nD1,2026-11-03,10.00,1B\n", None),
    (BANK_HEAD + "D1,2026-11-02,10.00\n", None),
    ("deposit_id,date,amount\nD1,2026-11-02,10.00\n", None),
    (None, ROLL_HEAD + "C1,1A,O1,2026-11-01,10.00\nC1,1B,O1,2026-11-01,10.00\n"),
    (None, ROLL_HEAD + "C1,1A,O9,2026-11-01,10.00\n"),
    (None, ROLL_HEAD + "C1,1A,O1,2026-11-31,10.00\n"),
    (None, ROLL_HEAD + "C1,1A,O1,2026-11-01,10.00\nC2,1a,O1,2026-11-15,10.00\n"),
    (None, ROLL_HEAD + "C1,,O1,2026-11-01,10.00\n"),
])
def test_bad_bank_or_roll_input_is_rejected(bank, roll):
    with pytest.raises(LedgerError):
        _load(bank, roll)


@pytest.mark.parametrize("owners", [
    "owner_id,name,fee_rate\nO1,A,0.08\nO1,B,0.10\n",
    "owner_id,name,fee_rate\nO1,A,8%\n",
    "owner_id,name,fee_rate\nO1,A,1.5\n",
    "owner_id,name,fee_rate\nO1,A,NaN\n",
    "owner_id,name\nO1,A\n",
    "owner_id,name,fee_rate\n",
])
def test_bad_owners_are_rejected(owners):
    with pytest.raises(LedgerError):
        parse_owners(owners)


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "Nov 2026", ""])
def test_bad_month_is_rejected(month):
    with pytest.raises(LedgerError):
        parse_month(month)


def test_cli_bad_input_exits_2(tmp_path):
    bad = tmp_path / "bank.csv"
    bad.write_text(BANK_HEAD + "D1,2026-11-02,10.00,1A\nD1,2026-11-03,10.00,1B\n")
    with pytest.raises(SystemExit) as e:
        main(["reconcile", str(bad), *ARGS[1:]])
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e:
        main(["reconcile", *ARGS[:-1], "2026-13"])
    assert e.value.code == 2


@pytest.mark.parametrize("row", [f"D1,2026-11-02,{'9' * 30},1A", f"D1,2026-11-02,10.00,{'x' * 200_000}", "D1,20261102,10.00,1A"])
def test_cli_exits_2_not_a_traceback(tmp_path, row):
    (tmp_path / "bank.csv").write_text(BANK_HEAD + row + "\n")
    with pytest.raises(SystemExit) as e:
        main(["reconcile", str(tmp_path / "bank.csv"), *ARGS[1:]])
    assert e.value.code == 2


def test_largest_amounts_total_exactly():
    roll = ROLL_HEAD + "".join(f"C{i},{i}A,O1,2026-11-01,999999999999.99\n" for i in range(50))
    bank = BANK_HEAD + "".join(f"D{i},2026-11-02,999999999999.99,RENT {i}A\n" for i in range(50))
    result, owners, _ = _load(bank, roll)
    assert owner_totals(result, owners)[0]["collected"] == Decimal("49999999999999.50")


def test_a_date_in_the_memo_pays_no_other_owner():
    roll = ROLL_HEAD + "C1,2,O1,2026-11-01,100.00\nC2,4,O2,2026-11-01,100.00\nC3,11,O3,2026-11-01,100.00\n"
    result, owners, _ = _load(BANK_HEAD + "D1,2026-11-02,150.00,RENT UNIT 4 11/2\n", roll)
    assert {o["owner_id"]: o["collected"] for o in owner_totals(result, owners)} == {
        "O1": Decimal("0.00"), "O2": Decimal("150.00"), "O3": Decimal("0.00")}


def test_a_hyphenated_unit_is_not_its_prefix():
    roll = ROLL_HEAD + "C1,10,O1,2026-11-01,100.00\nC2,10-A,O2,2026-11-01,100.00\n"
    result, _, _ = _load(BANK_HEAD + "D1,2026-11-02,100.00,RENT 10-A\n", roll)
    assert _types(result) == {"C1": "unpaid", "C2": "exact"}


def test_ambiguous_deposit_is_reported_not_applied(tmp_path, capsys):
    (tmp_path / "o.csv").write_text("owner_id,name,fee_rate\nO1,Owner One,0.1\n")
    (tmp_path / "r.csv").write_text(ROLL_HEAD + "C1,2,O1,2026-11-01,100\n")
    (tmp_path / "b.csv").write_text(BANK_HEAD + "D0,2026-10-31,100.00,RENT NOV 2\nD1,2026-11-03,100.00,RENT 11/2\n"
                                    "D2,2026-11-04,100.00,UNIT 2\n")
    args = [str(tmp_path / "b.csv"), "--rent-roll", str(tmp_path / "r.csv"), "--owners", str(tmp_path / "o.csv"), "--month", "2026-11"]
    assert main(["reconcile", *args, "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    by_id = {m["deposit_id"]: m for m in out["matches"] if "deposit_id" in m}
    assert (by_id["D1"]["type"], by_id["D1"]["candidate_units"], by_id["D1"]["amount"]) == ("ambiguous_deposit", ["2"], "100.00")
    assert by_id["D0"]["names_unit_this_month"] is True
    assert out["owners"][0]["collected"] == "100.00"
    main(["reconcile", *args])
    assert "ambiguous_deposit D1 2026-11-03 100.00 'RENT 11/2' may name 2" in capsys.readouterr().out
