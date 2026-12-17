"""python -m cc_grader <brief.txt> [--run-date YYYY-MM-DD] [--doc-name NAME] [--first-runs workers.json]
                           [--email FILE | --doc-proxy] [--json]

Exit code 0 when every graded check passes and the self-check line agrees, 1 when not, 2 for bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .grade import Report, grade


def _first_runs(path: str | None) -> dict[str, date]:
    if not path:
        return {}
    return {k: date.fromisoformat(v) for k, v in json.loads(Path(path).read_text(encoding="utf-8")).items()}


def _email(path: str | None) -> str | None:
    if path is None:
        return None
    text = Path(path).read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError(f"--email file is blank: {path}")
    return text


def _print_text(report: Report) -> None:
    for c in report.checks:
        print(f"{c.id}  {c.status:<4}  {c.detail}")
    sc = report.self_check
    if sc.get("agrees"):
        print(f"self-check agrees: {sc['claim']}")
    else:
        why = sc.get("reason") or f"missed {sc.get('missed_failures')}, wrongly admitted {sc.get('claimed_but_passing')}"
        print(f"SELF-CHECK DISAGREES: {sc.get('claim')!r}: {why}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cc_grader", description="Grade a Morning Brief's mechanical checks.")
    p.add_argument("file")
    p.add_argument("--run-date", type=date.fromisoformat, help="defaults to the date in the title")
    p.add_argument("--doc-name", help="the Doc's name, e.g. '2027-03-01 - Morning Brief - OK' (B1 is SKIP without it)")
    p.add_argument("--first-runs", help="JSON object: worker name -> first run date (YYYY-MM-DD)")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--email", metavar="FILE", help="the email as sent, for B3 and B7 (wins over the Doc's end-of-email line)")
    source.add_argument("--doc-proxy", action="store_true",
                        help="with no email text, grade B3 and B7 on the Doc minus its Doc-only text (labelled PROXY)")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        text = Path(args.file).read_text(encoding="utf-8-sig")
        first_runs = _first_runs(args.first_runs)
        email = _email(args.email)
    except (OSError, ValueError, AttributeError, TypeError) as e:  # missing file, bad JSON or bad date: usage error, not a grade
        p.error(str(e))
    report = grade(text, args.run_date, first_runs, args.doc_name, email, args.doc_proxy)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        _print_text(report)
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
