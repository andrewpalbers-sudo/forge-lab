"""python -m pm_triage eval --fake [--data tickets.jsonl] [--json]
python -m pm_triage triage <requests.jsonl> --fake [--json]
python -m pm_triage guard <orders.csv> --vendors <v.csv> --owners <o.csv> [--as-of YYYY-MM-DD] [--stale-days N] [--json]

Only the offline fake model ships with this prototype; a real client implements
`complete(prompt) -> str` (see classifier.LLMClient). `guard` needs no model.
Exit 2 on bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

from .classifier import FakeLLM
from .evaluate import DEFAULT_DATA, EvalReport, run_eval
from .guard import DEFAULT_STALE_DAYS, Decision, run_guard
from .normalize import NormalizeError, normalize
from .triage import triage


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pm_triage")
    sub = parser.add_subparsers(dest="command", required=True)
    ev = sub.add_parser("eval", help="score triage on labeled tickets")
    ev.add_argument("--data", type=Path, default=DEFAULT_DATA)
    tr = sub.add_parser("triage", help="triage raw requests, one JSON object per line")
    tr.add_argument("file", type=Path)
    for p in (ev, tr):
        p.add_argument("--fake", action="store_true", help="use the offline fake model")
        p.add_argument("--json", action="store_true")
    gd = sub.add_parser("guard", help="check work orders against vendor and owner records before dispatch")
    gd.add_argument("orders", type=Path)
    gd.add_argument("--vendors", type=Path, required=True)
    gd.add_argument("--owners", type=Path, required=True)
    gd.add_argument("--as-of", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD (default today)")
    gd.add_argument("--stale-days", type=int, default=DEFAULT_STALE_DAYS)
    gd.add_argument("--json", action="store_true")
    return parser


def _print_guard(decisions: list[Decision]) -> None:
    for d in decisions:
        flags = [f for f, on in (("EMERGENCY", d.emergency), ("NOTIFY-OWNER", d.notify_owner), ("STALE", d.stale)) if on]
        print(f"{d.order_id}\t{d.decision.upper()}\t{' '.join(flags) or '-'}\t{'; '.join(d.reasons)}")


def _print_eval(report: EvalReport) -> None:
    def fmt(v: float | None) -> str:
        return "n/a" if v is None else f"{v:.3f}"

    print(f"tickets               {report.tickets}")
    print(f"category accuracy     {fmt(report.category_accuracy)}")
    print(f"urgency accuracy      {fmt(report.urgency_accuracy)}")
    print(f"emergency recall      {fmt(report.emergency_recall)}  (model alone {fmt(report.model_emergency_recall)})")
    print(f"rule escalations      {report.rule_escalations}  (false alarms {report.rule_false_alarms})")
    print(f"needs review          {report.needs_review}")


def _triage_file(path: Path, as_json: bool) -> None:
    client = FakeLLM()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        result = triage(normalize(json.loads(line)), client)
        if as_json:
            print(json.dumps(asdict(result)))
        else:
            rules = ",".join(result.rule_hits) or "-"
            print(f"{result.ticket_id}\t{result.urgency}\t{result.category}\trules={rules}")


def _guard(args: argparse.Namespace) -> int:
    try:
        decisions = run_guard(args.orders, args.vendors, args.owners, args.as_of, args.stale_days)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([asdict(d) for d in decisions], indent=2))
    else:
        _print_guard(decisions)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "guard":
        return _guard(args)
    if not args.fake:
        print("only --fake is available offline; plug in a client implementing LLMClient", file=sys.stderr)
        return 2
    try:
        if args.command == "eval":
            report = run_eval(args.data, FakeLLM())
            print(json.dumps(report.to_dict())) if args.json else _print_eval(report)
        else:
            _triage_file(args.file, args.json)
    except (OSError, ValueError, NormalizeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
