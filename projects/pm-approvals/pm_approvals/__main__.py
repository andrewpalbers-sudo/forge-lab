"""python -m pm_approvals draft jobs.csv --fake [--json]

Only the canned fake client (tests/approvals_fake.py) ships; a real client implements LLMClient.
Nothing is sent: this prints requests for a person to review. Exit 0 when every job got a
request (model or fallback), 2 on bad input.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .draft import Draft, LLMClient, draft_all
from .jobs import JobError, parse_jobs

FAKE_MODULE = Path(__file__).resolve().parent.parent / "tests" / "approvals_fake.py"


def load_fake() -> LLMClient:
    spec = importlib.util.spec_from_file_location("approvals_fake", FAKE_MODULE)
    if spec is None or spec.loader is None or not FAKE_MODULE.exists():
        raise JobError(f"fake client not found: {FAKE_MODULE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CannedClient()


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pm_approvals")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("draft", help="draft one approval request per job")
    d.add_argument("jobs", type=Path)
    d.add_argument("--fake", action="store_true", help="use the offline canned client")
    d.add_argument("--json", action="store_true")
    return p


def _render(drafts: list[Draft]) -> str:
    blocks = []
    for d in drafts:
        head = f"== {d.job_id} [{d.status}]"
        if d.reasons:
            head += " reasons: " + "; ".join(d.reasons)
        blocks.append(f"{head}\n{d.text.rstrip()}\n")
    return "\n".join(blocks)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not args.fake:
        print("only --fake is available offline; plug in a client implementing LLMClient", file=sys.stderr)
        return 2
    try:
        text = args.jobs.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        print(f"cannot read {args.jobs}: {e}", file=sys.stderr)
        return 2
    try:
        jobs = parse_jobs(text)
        client = load_fake()
    except JobError as e:
        print(f"bad input: {e}", file=sys.stderr)
        return 2
    drafts = draft_all(jobs, client)
    print(json.dumps([asdict(d) for d in drafts], indent=2) if args.json else _render(drafts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
