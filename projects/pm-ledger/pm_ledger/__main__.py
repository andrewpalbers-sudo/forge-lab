"""python -m pm_ledger reconcile <bank.csv> --rent-roll <roll.csv> --owners <owners.csv> --month YYYY-MM [--json]

Exit code 0 when every charge is paid and every deposit matched, 1 when something needs follow-up
(a balance or credit on any charge, an unmatched or ambiguous deposit, or an out-of-month deposit that may name a unit charged this month), 2 for bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from .reconcile import Result, charge_type, owner_totals, reconcile
from .records import LedgerError, parse_charges, parse_deposits, parse_month, parse_owners

FOLLOW_UP = frozenset({"unpaid", "partial", "overpaid", "unmatched_deposit", "ambiguous_deposit"})

HELD_TEXT = {"memo": "may name", "split": "owners' shares unknown for"}


def _money(value: Any) -> Any:
    if isinstance(value, Decimal):
        return f"{value:.2f}" if value.as_tuple().exponent == -2 else str(value)
    if isinstance(value, dict):
        return {k: _money(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_money(v) for v in value]
    return value


def build_report(result: Result, owners: dict, month: str) -> dict[str, Any]:
    matches: list[dict[str, Any]] = [{
        "type": charge_type(s),
        "charge_id": s.charge.charge_id,
        "unit": s.charge.unit,
        "owner_id": s.charge.owner_id,
        "deposit_ids": list(s.deposit_ids),
        "charged": s.charge.amount,
        "applied": s.applied,
        "balance": max(s.balance, Decimal("0.00")),
        "credit": s.credit,
        "split": s.split,
    } for s in result.charges]
    matches += [{"type": "unmatched_deposit", "deposit_id": d.deposit_id, "date": d.day.isoformat(), "amount": d.amount, "memo": d.memo}
                for d in result.unmatched]
    matches += [{"type": "ambiguous_deposit", "deposit_id": h.deposit.deposit_id, "date": h.deposit.day.isoformat(),
                 "amount": h.deposit.amount, "memo": h.deposit.memo, "candidate_units": list(h.units), "reason": h.reason}
                for h in result.ambiguous]
    matches += [{"type": "outside_month_deposit", "deposit_id": d.deposit_id, "date": d.day.isoformat(), "amount": d.amount,
                 "memo": d.memo, "names_unit_this_month": names} for d, names in result.outside_month]
    return {"month": month, "matches": matches, "owners": owner_totals(result, owners)}


def _needs_follow_up(report: dict[str, Any]) -> bool:
    return any(
        m["type"] in FOLLOW_UP or m.get("names_unit_this_month", False)
        or m.get("balance", 0) > 0 or m.get("credit", 0) > 0
        for m in report["matches"]
    )


def _render_text(report: dict[str, Any]) -> str:
    lines = [f"Reconciliation {report['month']}"]
    for m in report["matches"]:
        if "deposit_id" in m:  # a deposit that was not applied
            maybe = f" {HELD_TEXT[m['reason']]} {', '.join(m['candidate_units'])}" if "reason" in m else ""
            lines.append(f"  {m['type']} {m['deposit_id']} {m['date']} {m['amount']:.2f} {m['memo']!r}{maybe}")
        else:
            lines.append(f"  {m['type']:<10} {m['charge_id']} unit {m['unit']}: charged {m['charged']:.2f}, applied {m['applied']:.2f}, "
                         f"balance {m['balance']:.2f}, credit {m['credit']:.2f} {m['deposit_ids']}")
    lines.append("Owner statements")
    for o in report["owners"]:
        lines.append(f"  {o['owner_id']} {o['name']}: collected {o['collected']:.2f}, fee {o['management_fee']:.2f} "
                     f"at {o['fee_rate']}, net {o['net_to_owner']:.2f}, outstanding {o['outstanding']:.2f}")
    return "\n".join(lines)


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8-sig")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pm_ledger", description="Rent-to-bank reconciliation and owner statements.")
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("reconcile", help="match one month's deposits to rent charges")
    r.add_argument("bank")
    r.add_argument("--rent-roll", required=True)
    r.add_argument("--owners", required=True)
    r.add_argument("--month", required=True, help="YYYY-MM")
    r.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        month = parse_month(args.month)
        owners = parse_owners(_read(args.owners), Path(args.owners).name)
        charges = parse_charges(_read(args.rent_roll), owners, Path(args.rent_roll).name)
        deposits = parse_deposits(_read(args.bank), Path(args.bank).name)
        report = build_report(reconcile(deposits, charges, month), owners, args.month.strip())
    except (OSError, UnicodeDecodeError, LedgerError) as e:
        p.error(str(e))  # exits 2
    print(json.dumps(_money(report), indent=2) if args.json else _render_text(report))
    return 1 if _needs_follow_up(report) else 0


if __name__ == "__main__":
    sys.exit(main())
