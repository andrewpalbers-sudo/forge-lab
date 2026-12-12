"""python -m forge_queue ready --tasks [REPO=]TASK.md ... --prs prs.json ... [--json]
python -m forge_queue lint  --tasks [REPO=]TASK.md ... [--prs prs.json ...] [--json]

`ready` prints the ordered ready queue, then tasks that are not ready and why, then lint errors; exit 0.
`lint` prints lint errors for every task not yet done (done = merged PR, so without --prs every task is linted);
exit 1 when there are any. Both exit 2 for unreadable files or a malformed PR list. No network.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .prs import PR, PRListError, page_warnings, parse_prs
from .queue import Queue, build_queue, to_dict
from .tasks import Task, load_tasks


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="forge_queue", description="Lint Forge TASK.md files and compute the ready queue.")
    sub = p.add_subparsers(dest="command", required=True)
    for name, prs_required in (("ready", True), ("lint", False)):
        s = sub.add_parser(name)
        s.add_argument("--tasks", action="append", required=True, metavar="[REPO=]PATH",
                       help="a TASK.md; the repo name defaults to its folder (repeatable)")
        s.add_argument("--prs", action="append", required=prs_required, default=None, metavar="PATH",
                       help="saved `gh api .../pulls?state=all` JSON (repeatable)")
        s.add_argument("--json", action="store_true")
    return p


def _load(p: argparse.ArgumentParser, args: argparse.Namespace) -> tuple[list[Task], list[PR]]:
    try:
        tasks = [t for spec in args.tasks for t in load_tasks(spec)]
        texts = [(path, Path(path).read_text(encoding="utf-8")) for path in (args.prs or [])]
        prs = [pr for path, text in texts for pr in parse_prs(text, path)]
    except (OSError, UnicodeDecodeError, PRListError) as e:
        p.error(str(e))  # exits 2
    for path, text in texts:
        for warning in page_warnings(text, path):
            print(f"Warning: {warning}", file=sys.stderr)
    return tasks, prs


def _ref(task: Task) -> str:
    return f"{task.id or '?'} ({task.repo}, {task.file}:{task.line})"


def render_ready(q: Queue) -> str:
    lines = [f"Ready queue (last merged [loop] PR went to: {q.last_merged_repo or 'none'}):"]
    lines += [f"  {i}. {t.id} [{t.score}] {t.name} ({t.repo})" for i, t in enumerate(q.ready, 1)] or ["  NO READY TASK"]
    if q.not_ready:
        lines.append("Not ready:")
        lines += [f"  {t.id}: {'; '.join(reasons)}" for t, reasons in q.not_ready]
    lines += render_lint(q).splitlines() if q.lint_errors else []
    lines += [f"Warning: {w}" for w in q.warnings]
    return "\n".join(lines)


def render_lint(q: Queue) -> str:
    if not q.lint_errors:
        return "Lint: no errors"
    lines = ["Lint errors:"]
    for t in q.lint_errors:
        lines += [f"  {_ref(t)}: {e}" for e in t.errors]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = _parser()
    args = p.parse_args(argv)
    tasks, prs = _load(p, args)
    q = build_queue(tasks, prs)
    if args.json:
        data = to_dict(q)
        print(json.dumps(data if args.command == "ready" else {"lint_errors": data["lint_errors"]}, indent=2))
    else:
        print(render_ready(q) if args.command == "ready" else render_lint(q))
    return 1 if args.command == "lint" and q.lint_errors else 0


if __name__ == "__main__":
    sys.exit(main())
