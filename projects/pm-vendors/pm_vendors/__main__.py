"""python -m pm_vendors scorecard <orders.csv> [--min-jobs 5] [--json]

Exit code 0 when no vendor needs review, 1 when at least one is REVIEW, 2 for bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

from .records import OrderError, parse_orders
from .scorecard import VendorScore, scorecard


def _num(rate: Fraction | None) -> float | None:
    return None if rate is None else round(float(rate), 3)


def _as_dict(s: VendorScore) -> dict[str, Any]:
    return {"vendor_id": s.vendor_id, "status": s.status, "reasons": list(s.reasons), "completed": s.completed,
            "open": s.open, "median_days": s.median_days, "over_estimate_rate": _num(s.over_estimate_rate),
            "callback_rate": _num(s.callback_rate)}


def _cell(value: Any) -> str:
    return "-" if value is None else str(value)


def _render_text(rows: list[dict[str, Any]], min_jobs: int) -> str:
    lines = [f"Vendor scorecard (min jobs {min_jobs})",
             f"  {'vendor':<10} {'status':<8} {'done':>5} {'open':>5} {'median_d':>9} {'over_est':>9} {'callback':>9}  reasons"]
    for r in rows:
        lines.append(f"  {r['vendor_id']:<10} {r['status']:<8} {r['completed']:>5} {r['open']:>5} "
                     f"{_cell(r['median_days']):>9} {_cell(r['over_estimate_rate']):>9} {_cell(r['callback_rate']):>9}  "
                     f"{', '.join(r['reasons'])}")
    return "\n".join(lines)


def _min_jobs(value: str) -> int:
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a whole number") from None
    if n < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return n


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pm_vendors", description="Vendor scorecard from work orders.")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scorecard", help="score each vendor and flag the ones to review")
    s.add_argument("file", help="CSV of work orders")
    s.add_argument("--min-jobs", type=_min_jobs, default=5, help="completed orders needed before a vendor is judged")
    s.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        # utf-8-sig tolerates the byte-order mark that spreadsheet CSV exports add
        orders = parse_orders(Path(args.file).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, OrderError) as e:
        p.error(f"{Path(args.file).name}: {e}")  # exits 2
    rows = [_as_dict(v) for v in scorecard(orders, args.min_jobs)]
    print(json.dumps({"min_jobs": args.min_jobs, "vendors": rows}, indent=2) if args.json else _render_text(rows, args.min_jobs))
    return 1 if any(r["status"] == "REVIEW" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
