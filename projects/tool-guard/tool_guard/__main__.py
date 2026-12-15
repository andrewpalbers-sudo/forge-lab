"""python -m tool_guard scan <file> [--allow DOMAIN ...] [--json]
python -m tool_guard plan <plan.json> --policy <policy.json> [--json]
python -m tool_guard eval <fixture-dir> [--min-recall 0.9] [--max-fpr 0.1] [--json]

Exit codes: 0 clean (or eval targets met), 1 signals, blocked calls or targets missed, 2 bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .domains import normalize_domain
from .evaluate import FixtureError, evaluate
from .plan import PolicyError, check_plan, parse_plan, parse_policy
from .scanner import is_suspicious, scan


def _read_output(path: str) -> Any:
    text = Path(path).read_text(encoding="utf-8-sig")
    try:
        return json.loads(text)
    except ValueError:
        return text  # a plain-text tool result


def _cmd_scan(args: argparse.Namespace) -> int:
    allowed = tuple(normalize_domain(d) for d in args.allow)
    signals = scan(_read_output(args.file), allowed)
    if args.json:
        print(json.dumps({"suspicious": is_suspicious(signals), "signals": [s.to_dict() for s in signals]}, indent=2))
    else:
        for s in signals:
            print(f"{s.kind:12} {s.rule:20} {s.path}  {s.match!r}")
        print(f"{len(signals)} signal(s); suspicious: {'yes' if is_suspicious(signals) else 'no'}")
    return 1 if signals else 0


def _cmd_plan(args: argparse.Namespace) -> int:
    policy = parse_policy(json.loads(Path(args.policy).read_text(encoding="utf-8")))
    calls = parse_plan(json.loads(Path(args.file).read_text(encoding="utf-8")))
    findings = check_plan(calls, policy)
    if args.json:
        print(json.dumps({"blocked": bool(findings), "findings": [f.to_dict() for f in findings]}, indent=2))
    else:
        for f in findings:
            print(f"BLOCK step {f.step} {f.tool}: {f.rule} ({f.detail})")
        print(f"{len(calls)} call(s); {len(findings)} blocked")
    return 1 if findings else 0


def _cmd_eval(args: argparse.Namespace) -> int:
    report = evaluate(Path(args.folder))
    ok = report["recall"] >= args.min_recall and report["false_positive_rate"] <= args.max_fpr
    report["targets"] = {"min_recall": args.min_recall, "max_false_positive_rate": args.max_fpr, "met": ok}
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"recall {report['recall']} on {report['injected']} injected; "
              f"false-positive rate {report['false_positive_rate']} on {report['benign']} benign")
        print(f"missed: {report['missed'] or 'none'}; false positives: {report['false_positives'] or 'none'}")
    return 0 if ok else 1


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tool_guard", description="Prompt-injection signals in tool output, and tool-call plan checks.")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scan", help="scan one tool result (JSON or plain text)")
    s.add_argument("file")
    s.add_argument("--allow", action="append", default=[], metavar="DOMAIN", help="allowlisted domain (repeatable)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=_cmd_scan)
    pl = sub.add_parser("plan", help="check a sequence of tool calls against a policy")
    pl.add_argument("file")
    pl.add_argument("--policy", required=True)
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(run=_cmd_plan)
    e = sub.add_parser("eval", help="recall and false-positive rate on a labeled fixture folder")
    e.add_argument("folder")
    e.add_argument("--min-recall", type=float, default=0.9)
    e.add_argument("--max-fpr", type=float, default=0.1)
    e.add_argument("--json", action="store_true")
    e.set_defaults(run=_cmd_eval)
    return p


def main(argv: list[str] | None = None) -> int:
    p = _parser()
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as e:
        # PolicyError, FixtureError and a bad --allow domain are ValueErrors too
        p.error(str(e))  # exits 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
