"""python -m spec_lint <spec.txt> [--allow WORD ...] [--json]

Exit code 0 when every rule passes, 1 when any fails (each failing rule is printed), 2 for bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .lint import lint, to_dict


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="spec_lint", description="Lint a Command Center worker spec (RULES R14).")
    p.add_argument("file")
    p.add_argument("--allow", action="append", default=[], metavar="WORD", help="an all-caps acronym to accept (repeatable)")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        text = Path(args.file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:  # missing or unreadable file: usage error, not a lint result
        p.error(str(e))
    results = lint(text, frozenset(args.allow))
    if args.json:
        print(json.dumps(to_dict(results), indent=2))
    else:
        for r in results:
            print(f"{r.id}  {r.status:<4}  {r.detail}")
    return 0 if all(r.status == "PASS" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
