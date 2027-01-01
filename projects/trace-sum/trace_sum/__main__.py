"""python -m trace_sum summarize spans.jsonl [--slowest N] [--max-error-rate R] [--json]

Exit 0 when the summary printed and no name is over R, 1 when a name's error rate is strictly
greater than R, 2 for bad input or bad options (the message names the line).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from fractions import Fraction
from pathlib import Path

from .spans import NameStats, Span, SpanError, over_limit, read_spans, rounded, slowest, summarize

# plain decimal, optional exponent of at most 3 digits (a huge exponent would make Fraction hang)
RATE = re.compile(r"(?:[0-9]{1,30}(?:\.[0-9]{0,30})?|\.[0-9]{1,30})(?:[eE][+-]?[0-9]{1,3})?")
# C0, DEL, C1 (terminal escapes) and the Unicode line and paragraph separators
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


class Rate(Fraction):
    """--max-error-rate: the exact value, plus the text the user typed (for the message)."""

    text: str


def parse_rate(text: str) -> Rate:
    """R for --max-error-rate: a plain decimal number from 0 to 1, kept exact."""
    if not RATE.fullmatch(text):
        raise argparse.ArgumentTypeError(f"not a number: {text!r}")
    value = Rate(text)
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"must be from 0 to 1, got {text}")
    value.text = text
    return value


def parse_slowest(text: str) -> int:
    if not re.fullmatch(r"[0-9]+", text) or int(text) < 1:
        raise argparse.ArgumentTypeError(f"must be a whole number of at least 1, got {text!r}")
    return int(text)


def safe(text: str) -> str:
    """Escape control characters so a name can't add or fake a line of output."""
    return CONTROL.sub(lambda m: f"\\x{ord(m.group()):02x}" if ord(m.group()) < 256 else f"\\u{ord(m.group()):04x}", text)


def stats_row(s: NameStats) -> dict[str, object]:
    return {"name": s.name, "calls": s.calls, "errors": s.errors, "error_rate": rounded(s.error_rate, 3),
            "median_ms": rounded(s.median_ms, 1), "max_ms": s.max_ms}


def span_row(s: Span) -> dict[str, object]:
    return {"trace_id": s.trace_id, "span_id": s.span_id, "name": s.name, "duration_ms": s.duration_ms, "line": s.line}


def print_table(rows: list[dict[str, object]], columns: list[str]) -> None:
    cells = [[safe(str(r[c])) for c in columns] for r in rows]
    widths = [max(len(c), *(len(row[i]) for row in cells)) for i, c in enumerate(columns)]
    print("  ".join(c.ljust(w) for c, w in zip(columns, widths)).rstrip())
    for row in cells:
        print("  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip())


def as_json(stats: list[dict[str, object]], top: list[dict[str, object]], limit: Fraction | None,
            over: list[str]) -> str:
    names = [{**r, "error_rate": float(r["error_rate"]), "median_ms": float(r["median_ms"])} for r in stats]
    return json.dumps({"names": names, "slowest": top,
                       "max_error_rate": None if limit is None else float(limit), "over_max_error_rate": over},
                      indent=2)


def summarize_cmd(args: argparse.Namespace) -> int:
    try:
        text = Path(args.file).read_text(encoding="utf-8-sig")
        spans = read_spans(text)
    except (OSError, UnicodeDecodeError, SpanError) as e:
        print(f"trace_sum: error: {args.file}: {e}", file=sys.stderr)
        return 2
    stats = [stats_row(s) for s in summarize(spans)]
    top = [span_row(s) for s in slowest(spans, args.slowest)]
    over = [] if args.max_error_rate is None else over_limit(summarize(spans), args.max_error_rate)
    try:
        write(args, stats, top, over)
        sys.stdout.flush()  # small output sits in the buffer; a closed pipe must fail here, not at exit
    except BrokenPipeError:  # e.g. `| head`: the reader left; the exit code still reports the gate
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 1 if over else 0


def write(args: argparse.Namespace, stats: list[dict[str, object]], top: list[dict[str, object]],
          over: list[str]) -> None:
    if args.json:
        print(as_json(stats, top, args.max_error_rate, over))
    else:
        print_table(stats, ["name", "calls", "errors", "error_rate", "median_ms", "max_ms"])
        print(f"\nslowest {len(top)}:")
        print_table(top, ["duration_ms", "trace_id", "span_id", "name", "line"])
        if over:
            print(f"\nover max error rate {args.max_error_rate.text}: {', '.join(safe(n) for n in over)}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="trace_sum", description="Summarize agent trace spans from a JSONL file.")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("summarize", help="per-name calls, errors and latency, plus the slowest spans")
    s.add_argument("file", help="JSONL: one span object per line; blank lines are skipped")
    s.add_argument("--slowest", type=parse_slowest, default=3, metavar="N", help="how many slowest spans to list (default 3)")
    s.add_argument("--max-error-rate", type=parse_rate, metavar="R",
                   help="exit 1 when any name's error rate is strictly greater than R (0 to 1)")
    s.add_argument("--json", action="store_true", help="print JSON instead of tables")
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a non-UTF-8 terminal must not crash on a name like "café"
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    return summarize_cmd(args)


if __name__ == "__main__":
    sys.exit(main())
