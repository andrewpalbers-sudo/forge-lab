import csv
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
        "C06": "unpaid", "C07": "exact", "C08": "overpaid", "C09": "unpaid", "C10": "unpaid",
        "C11": "split", "C12": "split",
    }
    assert [d.deposit_id for d in result.unmatched] == ["D06"]
    assert [(h.deposit.deposit_id, h.units, h.reason) for h in result.ambiguous] == [("D09", ("5A", "5B"), "split")]


def test_partial_and_split_balances(run):
    states = {s.charge.charge_id: s for s in run[0].charges}
    assert states["C02"].balance == Decimal("500.00")
    assert (states["C03"].applied, states["C04"].applied) == (Decimal("1200.00"), Decimal("1300.00"))
    assert (states["C11"].applied, states["C12"].applied) == (Decimal("900.00"), Decimal("950.00"))
    assert (states["C09"].balance, states["C10"].balance) == (Decimal("1100.00"), Decimal("1000.00"))  # D09 waits for a person
    assert states["C05"].deposit_ids == ["D04", "D05"]
    assert states["C08"].credit == Decimal("50.00")


def test_rows_outside_the_month_are_listed_not_applied(run):
    result, _, _ = run
    assert "C00" not in {s.charge.charge_id for s in result.charges}
    used = {a.deposit_id for a in result.allocations} | {d.deposit_id for d in result.unmatched}
    assert {"D00", "D10"}.isdisjoint(used)
    assert [(d.deposit_id, names) for d, names in result.outside_month] == [("D00", True), ("D10", True)]


# Where each in-month fixture deposit belongs, read by hand from bank.csv and rent-roll.csv.
# D06 names no unit. D09 is $2000 for 5A (O2, $1100) and 5B (O3, $1000): short, so nobody can say whose $100 is missing.
BY_HAND = {
    "D01": {"O1": "1450.00"}, "D02": {"O1": "1000.00"}, "D03": {"O1": "2500.00"}, "D04": {"O2": "800.00"},
    "D05": {"O2": "800.00"}, "D06": {}, "D07": {"O3": "1333.33"}, "D08": {"O3": "1250.00"}, "D09": {},
    "D11": {"O2": "900.00", "O3": "950.00"},
}


def test_owner_collected_from_bank_csv_independently(run):
    result, owners, _ = run
    in_month = [line.split(",")[0] for line in (FIX / "bank.csv").read_text().splitlines()[1:] if ",2026-11-" in line]
    assert sorted(in_month) == sorted(BY_HAND)
    expected = {o: sum((Decimal(share[o]) for share in BY_HAND.values() if o in share), Decimal("0")) for o in owners}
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


def _collected_from_files(bank: str, roll: str) -> tuple[dict[str, Decimal], Decimal]:
    """(collected per owner, dollars left for a person), from the CSV text alone: no reconciler code or output.

    For files where no unit named in a cross-owner deposit has an earlier payment, so rent = open balance."""
    rent = {r["unit"]: (r["owner_id"], Decimal(r["amount"])) for r in csv.DictReader(roll.splitlines()) if r["due_date"].startswith("2026-11")}
    collected, held = {owner: Decimal("0") for owner, _ in rent.values()}, Decimal("0")
    for row in csv.DictReader(bank.splitlines()):
        if not row["date"].startswith("2026-11"):
            continue
        amount, words = Decimal(row["amount"]), row["memo"].upper().replace("/", " ").split()
        named = [rent[u] for u in rent if u in words]
        if len({owner for owner, _ in named}) == 1:
            collected[named[0][0]] += amount
        elif named and amount == sum(r for _, r in named):
            for owner, r in named:
                collected[owner] += r
        else:
            held += amount
    return collected, held


def test_owner_collected_equals_deposits_matched_to_their_units(run):
    result, owners, _ = run
    bank, roll = (FIX / "bank.csv").read_text(), (FIX / "rent-roll.csv").read_text()
    expected, held = _collected_from_files(bank, roll)
    got = {o["owner_id"]: o["collected"] for o in owner_totals(result, owners)}
    assert got == expected
    # every in-month dollar is either collected once or listed for a person
    assert held == sum((d.amount for d in result.unmatched), Decimal("0")) + sum((h.deposit.amount for h in result.ambiguous), Decimal("0"))
    in_month = sum((Decimal(r["amount"]) for r in csv.DictReader(bank.splitlines()) if r["date"].startswith("2026-11")), Decimal("0"))
    assert sum(got.values(), Decimal("0")) + held == in_month


def test_owner_statements_match_hand_computed_values(run):
    result, owners, _ = run
    got = {o["owner_id"]: (o["collected"], o["management_fee"], o["net_to_owner"], o["outstanding"]) for o in owner_totals(result, owners)}
    D = Decimal
    assert got == {
        "O1": (D("4950.00"), D("396.00"), D("4554.00"), D("500.00")),   # 1450 + 1000 + 2500 at 8%
        "O2": (D("2500.00"), D("250.00"), D("2250.00"), D("2650.00")),  # 1600 + 900 (6A) at 10%; owed 1550 + 1100
        "O3": (D("3533.33"), D("265.00"), D("3268.33"), D("1000.00")),  # 1333.33 + 1250 + 950 (6B) at 7.5%, 264.99975 rounds half-up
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
    assert {"exact", "partial", "split", "multiple", "unpaid", "unmatched_deposit", "ambiguous_deposit"} <= types
    o3 = next(o for o in out["owners"] if o["owner_id"] == "O3")
    assert (o3["collected"], o3["management_fee"], o3["net_to_owner"], o3["fee_rate"]) == ("3533.33", "265.00", "3268.33", "0.075")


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


TWO_OWNERS = ROLL_HEAD + "C1,5A,O2,2026-11-01,1100.00\nC2,5B,O3,2026-11-01,1000.00\nC3,5C,O2,2026-11-01,500.00\nC4,9Z,O3,2026-10-01,700.00\n"


def _collected(bank_rows: str, roll: str = TWO_OWNERS) -> tuple[dict[str, str], list[tuple[str, str]]]:
    result, owners, _ = _load(BANK_HEAD + bank_rows, roll)
    return ({o["owner_id"]: str(o["collected"]) for o in owner_totals(result, owners)},
            [(h.deposit.deposit_id, h.reason) for h in result.ambiguous])


@pytest.mark.parametrize("amount", ["2000.00", "2099.99", "2100.01", "2500.00", "1100.00", "1000.00"])
def test_short_or_over_split_across_owners_is_left_for_a_person(amount):
    assert _collected(f"D1,2026-11-03,{amount},UNITS 5A/5B\n") == ({"O2": "0.00", "O3": "0.00"}, [("D1", "split")])


def test_exact_split_across_owners_is_applied():
    assert _collected("D1,2026-11-03,2100.00,UNITS 5A/5B\n") == ({"O2": "1100.00", "O3": "1000.00"}, [])


def test_cross_owner_split_compares_open_balances_not_rent():
    part_paid = "D1,2026-11-02,300.00,RENT 5A\n"
    assert _collected(part_paid + "D2,2026-11-03,1800.00,UNITS 5A/5B\n") == ({"O2": "1100.00", "O3": "1000.00"}, [])
    assert _collected(part_paid + "D2,2026-11-03,2100.00,UNITS 5A/5B\n") == ({"O2": "300.00", "O3": "0.00"}, [("D2", "split")])


def test_one_other_owner_among_several_units_is_enough_to_hold_a_short_split():
    assert _collected("D1,2026-11-03,2500.00,UNITS 5A 5B 5C\n") == ({"O2": "0.00", "O3": "0.00"}, [("D1", "split")])


@pytest.mark.parametrize("amount", ["1500.00", "1700.00"])
def test_short_or_over_split_within_one_owner_is_applied(amount):
    assert _collected(f"D1,2026-11-03,{amount},UNITS 5A 5C\n") == ({"O2": amount, "O3": "0.00"}, [])


def test_a_named_unit_with_nothing_due_still_counts_as_another_owner():
    """9Z (O3) has no November charge, so the $700 over 5A's rent may be O3's money, not credit on 5A."""
    assert _collected("D1,2026-11-03,1800.00,UNITS 5A 9Z\n") == ({"O2": "0.00", "O3": "0.00"}, [("D1", "split")])
    assert _collected("D1,2026-11-03,1100.00,UNITS 5A 9Z\n") == ({"O2": "1100.00", "O3": "0.00"}, [])


def test_cli_reports_a_held_split(capsys):
    assert main(["reconcile", *ARGS, "--json"]) == 1
    row = next(m for m in json.loads(capsys.readouterr().out)["matches"] if m["type"] == "ambiguous_deposit")
    assert (row["deposit_id"], row["amount"], row["candidate_units"], row["reason"]) == ("D09", "2000.00", ["5A", "5B"], "split")
    main(["reconcile", *ARGS])
    assert "'UNITS 5A/5B COMBINED' owners' shares unknown for 5A, 5B" in capsys.readouterr().out
