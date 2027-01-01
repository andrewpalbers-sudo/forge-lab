"""python -m pm_apply check applications.csv [--min-ratio 3.0] [--json]

Exit codes: 0 every application OK; 1 any INCOMPLETE or REVIEW; 2 bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .check import INCOMPLETE, OK, REVIEW, Result, check_all
from .load import InputError, load_applications, parse_ratio


def safe(text: str) -> str:
    """Escape control characters so a CSV field cannot forge an extra output line."""
    return "".join(ch if ch.isprintable() else ascii(ch)[1:-1] for ch in text)


def counts(results: list[Result]) -> dict[str, int]:
    return {s: sum(r.status == s for r in results) for s in (OK, REVIEW, INCOMPLETE)}


def render_text(results: list[Result], min_ratio: str) -> str:
    lines = [f"Applications (minimum income/rent ratio {min_ratio})"]
    for r in results:
        lines.append(f"{safe(r.app_id)}\t{r.status}" + (f"\t{', '.join(r.reasons)}" if r.reasons else ""))
    c = counts(results)
    lines.append(f"ok={c[OK]} review={c[REVIEW]} incomplete={c[INCOMPLETE]}")
    lines.append("REVIEW means a person decides; this tool never denies an application.")
    return "\n".join(lines)


def render_json(results: list[Result], min_ratio: str) -> str:
    return json.dumps({
        "min_ratio": min_ratio,
        "applications": [{"app_id": r.app_id, "status": r.status, "reasons": list(r.reasons)} for r in results],
        "counts": counts(results),
    }, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pm_apply")
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help="check rental applications for completeness and income ratio")
    chk.add_argument("applications", type=Path)
    chk.add_argument("--min-ratio", default="3.0", help="minimum monthly_income / rent (default 3.0)")
    chk.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # an app_id the terminal cannot encode must not crash
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    try:
        min_ratio = parse_ratio(args.min_ratio)
        apps = load_applications(args.applications)
    except InputError as exc:
        print(f"error: {safe(str(exc))}", file=sys.stderr)
        return 2
    results = check_all(apps, min_ratio)
    print(render_json(results, args.min_ratio) if args.json else render_text(results, safe(args.min_ratio)))
    return 0 if all(r.status == OK for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
