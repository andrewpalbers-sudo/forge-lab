"""Dispatch guard tests on synthetic CSV fixtures. Offline only."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from pm_triage.__main__ import main
from pm_triage.guard import GuardInputError, check_order, run_guard

GUARD = Path(__file__).parent / "fixtures" / "guard"
ORDERS, VENDORS, OWNERS = GUARD / "orders.csv", GUARD / "vendors.csv", GUARD / "owners.csv"
AS_OF = date(2026, 12, 10)
HEADER = "order_id,owner_id,vendor_id,description,estimate,opened,status,approved\n"


def _decisions(stale_days: int = 7) -> dict[str, object]:
    return {d.order_id: d for d in run_guard(ORDERS, VENDORS, OWNERS, AS_OF, stale_days)}


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


# --- one fixture order per rule ---------------------------------------------

def test_clean_job_dispatches() -> None:
    d = _decisions()["W1"]
    assert (d.decision, d.reasons, d.emergency, d.notify_owner, d.stale) == (
        "dispatch", ("all checks passed",), False, False, False)


def test_expired_certificate_blocks() -> None:
    d = _decisions()["W2"]
    assert d.decision == "block" and d.reasons == ("vendor V2 insurance expired 2026-11-30",)


def test_missing_certificate_blocks() -> None:
    d = _decisions()["W3"]
    assert d.decision == "block" and "no insurance certificate" in d.reasons[0]


def test_certificate_valid_through_its_expiry_date() -> None:
    assert _decisions()["W6"].decision == "dispatch"  # V4 expires on the as-of date


def test_over_limit_estimate_holds() -> None:
    d = _decisions()["W4"]
    assert d.decision == "hold" and d.reasons == ("estimate 1400 exceeds owner O1 limit 500; hold for owner approval",)


def test_over_limit_emergency_dispatches_and_notifies() -> None:
    d = _decisions()["W5"]
    assert (d.decision, d.emergency, d.notify_owner) == ("dispatch", True, True)
    assert "flood" in d.safety_rules and "notify owner" in d.reasons[0]


def test_owner_approved_over_limit_dispatches_with_note() -> None:
    d = _decisions()["W7"]
    assert (d.decision, d.notify_owner) == ("dispatch", False)
    assert d.reasons == ("estimate 1400 exceeds owner O1 limit 500; owner approved",)


def test_emergency_with_expired_vendor_is_still_blocked() -> None:
    d = _decisions()["W8"]
    assert (d.decision, d.emergency) == ("block", True)


def test_stale_job_is_flagged_without_changing_the_decision() -> None:
    d = _decisions()["W6"]
    assert (d.stale, d.days_open, d.reasons) == (True, 20, ("open 20 days (over 7)",))


def test_stale_threshold_is_configurable() -> None:
    assert not _decisions(stale_days=20)["W6"].stale
    assert _decisions(stale_days=19)["W6"].stale
    assert _decisions(stale_days=0)["W4"].stale and not _decisions(stale_days=0)["W5"].stale


def test_closed_job_is_not_checked() -> None:
    d = _decisions()["W9"]
    assert (d.decision, d.stale) == ("closed", False)


def test_limit_boundary_equal_estimate_is_allowed() -> None:
    order = {"order_id": "X", "owner_id": "O1", "vendor_id": "V1", "description": "paint", "estimate": "500.00",
             "opened": "2026-12-10", "status": "open", "approved": ""}
    vendors = {"V1": {"vendor_id": "V1", "insurance_expires": "2027-01-01"}}
    owners = {"O1": {"owner_id": "O1", "approval_limit": "500"}}
    assert check_order(order, vendors, owners, AS_OF).decision == "dispatch"
    over = {**order, "estimate": "500.01"}
    assert check_order(over, vendors, owners, AS_OF).decision == "hold"


def test_unknown_vendor_blocks_and_unknown_owner_holds_unless_emergency() -> None:
    order = {"order_id": "X", "owner_id": "O9", "vendor_id": "V9", "description": "paint", "estimate": "10",
             "opened": "2026-12-10", "status": "open"}
    d = check_order(order, {}, {}, AS_OF)
    assert d.decision == "block" and "unknown vendor" in d.reasons[0] and "unknown owner" in d.reasons[1]
    vendors = {"V9": {"vendor_id": "V9", "insurance_expires": "2027-01-01"}}
    assert check_order(order, vendors, {}, AS_OF).decision == "hold"
    emergency = {**order, "description": "no heat in unit 3"}
    d = check_order(emergency, vendors, {}, AS_OF)
    assert (d.decision, d.notify_owner) == ("dispatch", True)


# --- bad input ---------------------------------------------------------------

@pytest.mark.parametrize(
    "row",
    [
        "W1,O1,V1,x,abc,2026-12-01,open,\n",
        "W1,O1,V1,x,-5,2026-12-01,open,\n",
        "W1,O1,V1,x,NaN,2026-12-01,open,\n",
        "W1,O1,V1,x,10,12/01/2026,open,\n",
        "W1,O1,V1,x,10,2026-12-01,pending,\n",
        "W1,O1,V1,x,10,2026-12-01,open,\nW1,O1,V1,y,10,2026-12-01,open,\n",
    ],
)
def test_bad_order_rows_raise(tmp_path: Path, row: str) -> None:
    orders = _write(tmp_path, "o.csv", HEADER + row)
    with pytest.raises(GuardInputError):
        run_guard(orders, VENDORS, OWNERS, AS_OF)


def test_missing_column_and_bad_vendor_date_raise(tmp_path: Path) -> None:
    with pytest.raises(GuardInputError, match="missing columns"):
        run_guard(_write(tmp_path, "o.csv", "order_id,estimate\nW1,5\n"), VENDORS, OWNERS, AS_OF)
    vendors = _write(tmp_path, "v.csv", "vendor_id,name,insurance_expires\nV1,X,soon\n")
    orders = _write(tmp_path, "o2.csv", HEADER + "W1,O1,V1,x,10,2026-12-01,open,\n")
    with pytest.raises(GuardInputError, match="bad date"):
        run_guard(orders, vendors, OWNERS, AS_OF)


# --- CLI -----------------------------------------------------------------------

def test_cli_guard_json_one_decision_per_order(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["guard", str(ORDERS), "--vendors", str(VENDORS), "--owners", str(OWNERS),
                 "--as-of", "2026-12-10", "--json"])
    assert code == 0
    rows = json.loads(capsys.readouterr().out)
    assert [r["order_id"] for r in rows] == [f"W{i}" for i in range(1, 10)]
    assert {r["order_id"]: r["decision"] for r in rows} == {
        "W1": "dispatch", "W2": "block", "W3": "block", "W4": "hold", "W5": "dispatch",
        "W6": "dispatch", "W7": "dispatch", "W8": "block", "W9": "closed"}
    assert all(r["reasons"] for r in rows)


def test_cli_guard_text_and_bad_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--vendors", str(VENDORS), "--owners", str(OWNERS), "--as-of", "2026-12-10"]
    assert main(["guard", str(ORDERS), *args]) == 0
    assert "W5\tDISPATCH\tEMERGENCY NOTIFY-OWNER" in capsys.readouterr().out
    assert main(["guard", str(tmp_path / "missing.csv"), *args]) == 2
    assert main(["guard", str(ORDERS), *args, "--stale-days", "-1"]) == 2


# --- review round 1 ----------------------------------------------------------

def test_blocked_over_limit_emergency_does_not_claim_dispatch() -> None:
    order = {"order_id": "A", "owner_id": "O1", "vendor_id": "V2", "description": "gas leak in kitchen",
             "estimate": "900", "opened": "2026-12-09", "status": "open"}
    vendors = {"V2": {"vendor_id": "V2", "insurance_expires": "2026-11-30"}}
    owners = {"O1": {"owner_id": "O1", "approval_limit": "500"}}
    d = check_order(order, vendors, owners, AS_OF)
    assert (d.decision, d.emergency, d.notify_owner) == ("block", True, False)
    assert not any("dispatched" in r for r in d.reasons)
    d = check_order({**order, "owner_id": "O9", "vendor_id": "V9"}, {}, {}, AS_OF)
    assert (d.decision, d.notify_owner) == ("block", False)
    assert not any("dispatched" in r for r in d.reasons)


def test_csv_errors_and_oversized_fields_are_bad_input(tmp_path: Path) -> None:
    orders = _write(tmp_path, "o.csv", HEADER + "W1,O1,V1," + "x" * 200_000 + ",10,2026-12-01,open,\n")
    with pytest.raises(GuardInputError, match="unreadable CSV"):
        run_guard(orders, VENDORS, OWNERS, AS_OF)


def test_excel_bom_is_accepted(tmp_path: Path) -> None:
    orders = tmp_path / "o.csv"
    orders.write_bytes(b"\xef\xbb\xbf" + (HEADER + "W1,O1,V1,x,10,2026-12-01,open,\n").encode())
    assert run_guard(orders, VENDORS, OWNERS, AS_OF)[0].decision == "dispatch"


@pytest.mark.parametrize(
    "row",
    [
        "W1,O1,V1,x,1e3,2026-12-01,open,\n",
        "W1,O1,V1,x,1_000,2026-12-01,open,\n",
        "W1,O1,V1,x,\"12,00\",2026-12-01,open,\n",
        "W1,O1,V1,x,10,2026-12-11,open,\n",
        ",O1,V1,x,10,2026-12-01,open,\n",
    ],
)
def test_review_bad_rows_raise(tmp_path: Path, row: str) -> None:
    with pytest.raises(GuardInputError):
        run_guard(_write(tmp_path, "o.csv", HEADER + row), VENDORS, OWNERS, AS_OF)


def test_money_formats_accepted(tmp_path: Path) -> None:
    orders = _write(tmp_path, "o.csv", HEADER + 'W1,O2,V1,x,"$1,200.50",2026-12-01,open,\n')
    assert run_guard(orders, VENDORS, OWNERS, AS_OF)[0].decision == "dispatch"


def test_unused_vendor_with_bad_date_is_bad_input(tmp_path: Path) -> None:
    vendors = _write(tmp_path, "v.csv", "vendor_id,name,insurance_expires\nV1,X,2027-01-01\nV7,Y,soon\n")
    orders = _write(tmp_path, "o.csv", HEADER + "W1,O1,V1,x,10,2026-12-01,open,\n")
    with pytest.raises(GuardInputError, match="vendor V7"):
        run_guard(orders, vendors, OWNERS, AS_OF)


def test_non_ascii_digits_are_not_amounts(tmp_path: Path) -> None:
    orders = _write(tmp_path, "o.csv", HEADER + "W1,O1,V1,x,١٢٣,2026-12-01,open,\n")
    with pytest.raises(GuardInputError, match="bad amount"):
        run_guard(orders, VENDORS, OWNERS, AS_OF)
