"""python -m pm_aging report charges.csv payments.csv --as-of YYYY-MM-DD [--json]

Exit codes: 0 nothing owed; 1 some balance owed; 2 bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .aging import BUCKETS, UnitAging, age_all, total
from .load import InputError, load_charges, load_payments, parse_date


def money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def row_dict(r: UnitAging) -> dict[str, str]:
    d = {b: money(r.buckets[b]) for b in BUCKETS}
    d["balance"] = money(r.balance)
    d["credit"] = money(r.credit)
    return d


def render_json(rows: list[UnitAging], tot: UnitAging, as_of: str) -> str:
    return json.dumps({
        "as_of": as_of,
        "units": [{"unit": r.unit, **row_dict(r), "open": [
            {"charge_id": c.charge_id, "due_date": c.due_date.isoformat(), "age": age, "amount": money(left)}
            for c, age, left in r.open]} for r in rows],
        "total": row_dict(tot),
    }, indent=2)


def render_text(rows: list[UnitAging], tot: UnitAging, as_of: str) -> str:
    cols = (*BUCKETS, "balance", "credit")
    width = max([4, 5, *(len(r.unit) for r in rows)])
    lines = [f"Aging as of {as_of}", f"{'unit':<{width}} " + " ".join(f"{c:>10}" for c in cols)]
    for r in [*rows, tot]:
        d = row_dict(r)
        lines.append(f"{r.unit:<{width}} " + " ".join(f"{d[c]:>10}" for c in cols))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pm_aging")
    sub = parser.add_subparsers(dest="command", required=True)
    rep = sub.add_parser("report")
    rep.add_argument("charges", type=Path)
    rep.add_argument("payments", type=Path)
    rep.add_argument("--as-of", required=True)
    rep.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        as_of = parse_date(args.as_of)
        charges = load_charges(args.charges)
        payments = load_payments(args.payments)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    rows = age_all(charges, payments, as_of)
    tot = total(rows)
    print(render_json(rows, tot, args.as_of) if args.json else render_text(rows, tot, args.as_of))
    return 1 if tot.balance > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
