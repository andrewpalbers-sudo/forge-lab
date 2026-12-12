"""python -m judge_agree <grades.csv> [--json] [--seed N] [--resamples N]

Exit code 0 when kappa is at or above the floor (0.61), 1 when the kappa flag is raised,
2 for bad input (missing file, bad header, duplicate or empty id, a label other than PASS/FAIL).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .grades import GradesError, parse_grades
from .report import DEFAULT_RESAMPLES, DEFAULT_SEED, build_report, render_text


def _positive(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="judge_agree", description="Agreement between judge and human PASS/FAIL grades.")
    p.add_argument("file", help="CSV with columns id, judge, human")
    p.add_argument("--json", action="store_true", help="print the full report as JSON")
    p.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"bootstrap seed (default {DEFAULT_SEED})")
    p.add_argument("--resamples", type=_positive, default=DEFAULT_RESAMPLES, help=f"bootstrap resamples (default {DEFAULT_RESAMPLES})")
    args = p.parse_args(argv)
    try:
        # utf-8-sig tolerates the byte-order mark that spreadsheet CSV exports add
        rows = parse_grades(Path(args.file).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, GradesError) as e:
        p.error(str(e))  # exits 2
    report = build_report([pair for _, pair in rows], args.resamples, args.seed)
    print(json.dumps(report, indent=2) if args.json else render_text(report))
    return 1 if report["kappa_flag"] else 0


if __name__ == "__main__":
    sys.exit(main())
