import time

import pytest

from pm_ledger.memo import find_units


@pytest.mark.parametrize("memo,units,named", [
    ("RENT UNIT 4 11/2", ["2", "4", "11"], ("4",)),  # Gatekeeper's case: the date pays nobody
    ("RENT 10-A", ["10", "10-A"], ("10-A",)),  # Gatekeeper's case: the longest unit wins
    ("RENT 10", ["10", "10-A"], ("10",)),
    ("rent 10-a.", ["10", "A", "10-A"], ("10-A",)),
    ("RENT 4 11/4", ["4"], ("4",)),  # the date only repeats the clear unit
    ("RENT 4B 11/2", ["2B", "4B"], ("4B",)),
    ("RENT 11 2026-11-02", ["2", "11"], ("11",)),
    ("RENT 4 11/02/2026", ["4", "11"], ("4",)),
    ("RENT 4 $450.00", ["4", "450"], ("4",)),
    ("UNIT 4 CHECK 101", ["4", "101"], ("4",)),
    ("UNIT 4 NOV RENT", ["4"], ("4",)),
    ("UNIT 11/2", ["11/2", "2"], ("11/2",)),
    ("UNITS 5A/5B COMBINED", ["5A", "5B"], ("5A", "5B")),
    ("UNITS 2,4", ["2", "4"], ("2", "4")),
    ("UNITS 2, 4 AND 11", ["2", "4", "11"], ("11", "2", "4")),
    ("UNIT#4B", ["4B"], ("4B",)),
    ("RENT-4B", ["4B"], ("4B",)),
    ("4B-NOV (4B)", ["4B"], ("4B",)),
    ("CHECK 2A 2B NOV RENT", ["2A", "2B"], ("2A", "2B")),
    ("UNIT 100", ["10"], ()),
    ("UNIT 4 FOR 2 MONTHS", ["2", "4"], ("4",)),
    ("UNIT 4 FROM 2 TENANTS", ["2", "4"], ("4",)),
    ("UNIT 4 & 5", ["4", "5"], ("4", "5")),
    ("APT 4 AND APT 5", ["4", "5"], ("4", "5")),
    ("SMITH #4", ["4"], ("4",)),
    ("4", ["4"], ("4",)),
    ("101 RENT", ["101"], ("101",)),
    ("NOV 101", ["101"], ("101",)),
])
def test_units_named_clearly(memo, units, named):
    found = find_units(memo, units)
    assert (found.named, found.ambiguous) == (named, ())


@pytest.mark.parametrize("memo,units,candidates", [
    ("RENT 11/2", ["2", "11"], ("11", "2")),
    ("RENT 4 11/2", ["2", "4", "11"], ("11", "2", "4")),
    ("UNITS 4 11/12", ["4", "11", "12"], ("11", "12", "4")),
    ("UNIT 4 & 11/12", ["4", "11", "12"], ("11", "12", "4")),
    ("RENT 11-2", ["2"], ("2",)),
    ("RENT 11.2.26", ["2"], ("2",)),
    ("UNITS 4B/11/2", ["4B", "11", "2"], ("11", "2", "4B")),
    ("RENT 10-B", ["10"], ("10",)),  # 10-B may be a unit with no charge this month
    ("UNIT 10-B", ["10"], ("10",)),
    ("RENT 10-A", ["10", "A"], ("10", "A")),
    ("RENT 10.A", ["10"], ("10",)),
    ("RENT 10/B", ["10"], ("10",)),
    ("RENT 10 A", ["10", "10-A"], ("10",)),
    ("UNIT 10 - A", ["10", "A", "10-A"], ("10", "A")),
    ("RENT NOV 2026", ["2026"], ("2026",)),
    ("INV-4B", ["4B"], ("4B",)),
    ("RENT 4 11 2", ["2", "4", "11"], ("11", "2", "4")),
    ("UNIT 4 11 2", ["2", "4", "11"], ("11", "2", "4")),
    ("BOB 4 RENT 2", ["2", "4"], ("2", "4")),
    ("APT 4 RENT 2", ["2", "4"], ("2", "4")),
    ("RENT 4 ACH 11", ["4", "11"], ("11", "4")),
    ("SMITH FROM 2", ["2"], ("2",)),
    ("4B FROM 2 KIDS", ["2", "4B"], ("2", "4B")),
    ("RENT 2 MONTHS", ["2"], ("2",)),
    ("RENT 1,450", ["1", "450"], ("1", "450")),
    ("RENT 450.00", ["450"], ("450",)),
    ("PAID 11:30", ["11", "30"], ("11", "30")),
    ("RENT NOV 2", ["2"], ("2",)),
    ("RENT 2 NOV", ["2"], ("2",)),
    ("CHECK #101", ["101"], ("101",)),
    ("RENT PART 1 OF 2", ["1", "2"], ("1", "2")),
])
def test_doubtful_mentions_are_left_for_a_person(memo, units, candidates):
    found = find_units(memo, units)
    assert (found.named, found.ambiguous) == ((), candidates)


def test_a_look_alike_without_a_charge_this_month_still_blocks():
    assert find_units("RENT 10 A", ["10"]).named == ("10",)
    assert find_units("RENT 10 A", ["10"], roll_units=["10-A"]).ambiguous == ("10",)


@pytest.mark.parametrize("filler", [" ", "-", "A", "1,", "11/", "4 "])
def test_long_memos_stay_fast(filler):
    start = time.perf_counter()
    find_units("UNIT 4" + filler * 3000 + "X", ["4", "11", "10-A"])
    assert time.perf_counter() - start < 2
