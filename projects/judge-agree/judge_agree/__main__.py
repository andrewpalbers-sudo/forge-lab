"""python -m judge_agree <grades.csv> [--apply-to <batch.csv>] [--json] [--seed N] [--resamples N]

--apply-to estimates the true pass rate of a batch only the judge graded (columns id, judge).
Exit code 0 when kappa is at or above the floor (0.61), 1 when the kappa flag is raised,
2 for bad input (missing file, bad header, duplicate or empty id, a label other than PASS/FAIL).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .grades import GradesError, parse_batch, parse_grades
from .report import DEFAULT_RESAMPLES, DEFAULT_SEED, build_batch_report, build_report, render_batch, render_text


def _positive(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def _read(path: str) -> str:
    # utf-8-sig tolerates the byte-order mark that spreadsheet CSV exports add
    return Path(path).read_text(encoding="utf-8-sig")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="judge_agree", description="Agreement between judge and human PASS/FAIL grades.")
    p.add_argument("file", help="CSV with columns id, judge, human")
    p.add_argument("--apply-to", metavar="BATCH", help="CSV with columns id, judge: estimate this batch's true pass rate")
    p.add_argument("--json", action="store_true", help="print the full report as JSON")
    p.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"bootstrap seed (default {DEFAULT_SEED})")
    p.add_argument("--resamples", type=_positive, default=DEFAULT_RESAMPLES, help=f"bootstrap resamples (default {DEFAULT_RESAMPLES})")
    args = p.parse_args(argv)
    try:
        rows = parse_grades(_read(args.file))
    except (OSError, UnicodeDecodeError, GradesError) as e:
        p.error(str(e))  # exits 2
    batch: list[str] = []
    if args.apply_to is not None:
        try:
            batch = [label for _, label in parse_batch(_read(args.apply_to))]
        except (OSError, UnicodeDecodeError, GradesError) as e:
            p.error(f"--apply-to: {e}")
    pairs = [pair for _, pair in rows]
    report = build_report(pairs, args.resamples, args.seed)
    text = "" if args.json else render_text(report)
    if batch:
        report["apply_to"] = build_batch_report(pairs, batch, args.resamples, args.seed)
        text += "" if args.json else "\n\n" + render_batch(report["apply_to"])
    print(json.dumps(report, indent=2) if args.json else text)
    return 1 if report["kappa_flag"] else 0


if __name__ == "__main__":
    sys.exit(main())
