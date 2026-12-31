"""python -m forge_grade <report.txt> [--json]

Exit code 0 when no check FAILs, 1 when any does, 2 for an empty, whitespace-only or unreadable file.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .grade import grade, to_dict


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="forge_grade", description="Grade a daily Forge report (RULES R20).")
    p.add_argument("file")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        text = Path(args.file).read_text(encoding="utf-8-sig")  # a Google Doc text export may start with a BOM
    except (OSError, UnicodeDecodeError) as e:
        p.error(str(e))
    if not text.strip():
        p.error(f"{args.file} is empty")
    results, disagrees = grade(text)
    if args.json:
        print(json.dumps(to_dict(results, disagrees), indent=2))
    else:
        for r in results:
            print(f"{r.id}  {r.status:<4}  {r.detail}")
        if disagrees:
            print("self_check_disagrees: true")
    return 1 if any(r.status == "FAIL" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
