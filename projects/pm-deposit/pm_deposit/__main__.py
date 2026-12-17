"""python -m pm_deposit due <moveouts.csv> --rules <rules.json> --as-of YYYY-MM-DD [--json]

Exit code 0 when nothing is overdue, 1 when at least one deposit is overdue, 2 for bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Callable, TypeVar

from .deadlines import Status, statuses
from .records import DepositError, parse_date, parse_move_outs, parse_rules

T = TypeVar("T")


def _as_dict(s: Status) -> dict[str, Any]:
    m = s.move_out
    return {
        "id": m.id,
        "jurisdiction": m.jurisdiction,
        "window_days": s.window_days,
        "move_out": m.move_out.isoformat(),
        "due": s.due.isoformat(),
        "status": s.state,
        "days_remaining": max(s.days_left, 0),
        "days_overdue": max(-s.days_left, 0),
        "deposit": str(m.deposit),
        "deductions": [{"label": d.label, "amount": str(d.amount)} for d in m.deductions],
        "total_deductions": str(s.total_deductions),
        "balance_due": str(s.balance_due),
        "owed_by_tenant": str(s.owed_by_tenant),
    }


def _timing(row: dict[str, Any]) -> str:
    if row["status"] == "overdue":
        return f"OVERDUE by {row['days_overdue']} day(s)"
    return "due today" if row["status"] == "due_today" else f"{row['days_remaining']} day(s) left"


def _render_text(as_of: date, rows: list[dict[str, Any]]) -> str:
    lines = [f"Deposits as of {as_of.isoformat()}"]
    for r in rows:
        owed = f", tenant owes {r['owed_by_tenant']}" if r["owed_by_tenant"] != "0.00" else ""
        lines.append(f"  {r['id']} ({r['jurisdiction']}, {r['window_days']} days): due {r['due']}, {_timing(r)}; "
                     f"deposit {r['deposit']} - deductions {r['total_deductions']} = return {r['balance_due']}{owed}")
    return "\n".join(lines)


def _load(path: str, parse: Callable[[str], T]) -> T:
    """Parse one file, putting its name in front of any error."""
    try:
        # utf-8-sig tolerates the byte-order mark that spreadsheet CSV exports add
        return parse(Path(path).read_text(encoding="utf-8-sig"))
    except (DepositError, UnicodeDecodeError) as e:
        raise DepositError(f"{Path(path).name}: {e}") from None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pm_deposit", description="Security-deposit return dates and balances.")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("due", help="list each deposit's due date and balance")
    d.add_argument("file", help="CSV of move-outs")
    d.add_argument("--rules", required=True, help="JSON object: jurisdiction code to window in calendar days")
    d.add_argument("--as-of", required=True, help="YYYY-MM-DD")
    d.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        as_of = parse_date(args.as_of, "--as-of")
        result = statuses(_load(args.file, parse_move_outs), _load(args.rules, parse_rules), as_of)
    except (OSError, DepositError) as e:
        p.error(str(e))  # exits 2
    rows = [_as_dict(s) for s in result]
    print(json.dumps({"as_of": as_of.isoformat(), "move_outs": rows}, indent=2) if args.json else _render_text(as_of, rows))
    return 1 if any(r["status"] == "overdue" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
