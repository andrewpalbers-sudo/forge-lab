"""CLI: `decide` prints one verdict per tool call; `eval` compares verdicts with labels."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from action_guard.evaluate import compare, parse_min_agreement, passes
from action_guard.load import InputError, check_project_dir, load_actions, load_labels
from action_guard.rules import Verdict, decide_all


def clean(text: str) -> str:
    """Escape control characters so a field from the CSV can never start a new output line or column."""
    return "".join(ch if ch.isprintable() else ch.encode("unicode_escape").decode("ascii") for ch in text)


def render_text(verdicts: list[Verdict]) -> str:
    return "".join(
        f"{clean(v.id)}\t{v.verdict}\t{clean(v.tool)}\t{clean(v.reason)}\n" for v in verdicts
    )


def render_json(verdicts: list[Verdict]) -> str:
    rows = [{"id": v.id, "tool": v.tool, "verdict": v.verdict, "reason": v.reason} for v in verdicts]
    return json.dumps(rows, indent=2) + "\n"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="action_guard")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("decide", help="print allow/ask/deny for each row of actions.csv")
    d.add_argument("actions", type=Path)
    d.add_argument("--project-dir", required=True)
    d.add_argument("--json", action="store_true")
    e = sub.add_parser("eval", help="compare verdicts with a hand-written id,verdict file")
    e.add_argument("actions", type=Path)
    e.add_argument("labels", type=Path)
    e.add_argument("--project-dir", required=True)
    e.add_argument("--min-agreement", default="1.0")
    return p


def run(args: argparse.Namespace) -> int:
    project_dir = check_project_dir(args.project_dir)
    if args.cmd == "decide":
        verdicts = decide_all(load_actions(args.actions), project_dir)
        sys.stdout.write(render_json(verdicts) if args.json else render_text(verdicts))
        return 0
    minimum = parse_min_agreement(args.min_agreement)
    verdicts = decide_all(load_actions(args.actions), project_dir)
    result = compare(verdicts, load_labels(args.labels))
    print(f"agreement {result.k}/{result.n}")
    for rid, label, got in result.disagreements:
        print(f"disagree {clean(rid)}: label {label}, guard {got}")
    return 0 if passes(result, minimum) else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
