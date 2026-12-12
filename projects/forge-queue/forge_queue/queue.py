"""The Builder's pick order (FORGE.md Builder protocol, step 2c), computed instead of worked out by hand.

A task is done only when a PR titled `[loop] <ID>:` has merged; its checkbox is ignored. A task is ready when
it is not done, passes lint, every blocker is done, and no open PR (draft or not) is building it. Ready tasks
sort by Score, highest first; equal scores go first to the repo that did not get the most recent merged
`[loop]` PR, then by file and line order.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from .prs import PR, MERGED_TITLE, last_merged_loop_pr, merged_task_ids, open_prs_by_task
from .tasks import Task, lint_task


@dataclass
class Queue:
    ready: list[Task] = field(default_factory=list)
    not_ready: list[tuple[Task, list[str]]] = field(default_factory=list)
    lint_errors: list[Task] = field(default_factory=list)
    done: list[Task] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    last_merged_repo: str | None = None


def _last_merged_repo(prs: list[PR], repo_of: dict[str, str]) -> str | None:
    pr = last_merged_loop_pr(prs)
    if pr is None:
        return None
    m = MERGED_TITLE.match(pr.title)
    return pr.repo or (repo_of.get(m["id"]) if m else None)


def _blocker_reasons(task: Task, merged: set[str], known: set[str]) -> tuple[list[str], list[str]]:
    """(not-ready reasons, lint errors) for the task's blockers."""
    waiting = [b for b in task.blocked_by if b not in merged and b in known]
    unknown = [b for b in task.blocked_by if b not in merged and b not in known]
    reasons = [f"blocked by {b} (no merged [loop] {b}: PR)" for b in waiting]
    errors = [f"Blocked by names {b}, which is in no TASK.md and has no merged PR" for b in unknown]
    return reasons, errors


def build_queue(tasks: list[Task], prs: list[PR]) -> Queue:
    q = Queue()
    merged = merged_task_ids(prs)
    open_by_id = open_prs_by_task(prs)
    counts = Counter(t.id for t in tasks if t.id)
    known = set(counts)
    repo_of = {t.id: t.repo for t in tasks if t.id}
    q.last_merged_repo = _last_merged_repo(prs, repo_of)
    order = {repo: i for i, repo in enumerate(dict.fromkeys(t.repo for t in tasks))}
    if q.last_merged_repo is not None and q.last_merged_repo not in order:
        q.warnings.append(f"the last merged [loop] PR went to '{q.last_merged_repo}', which matches no --tasks repo "
                          f"({', '.join(order)}); ties fall back to file order. Use --tasks NAME=PATH")
    for task in tasks:
        if task.id in merged and counts[task.id] == 1:
            q.done.append(task)
            continue
        lint_task(task)
        if task.id and counts[task.id] > 1:
            task.errors.append(f"ID {task.id} is used by {counts[task.id]} tasks")
        reasons, blocker_errors = _blocker_reasons(task, merged, known)
        task.errors.extend(blocker_errors)
        if task.errors:
            q.lint_errors.append(task)
            continue
        if task.checked:
            q.warnings.append(f"{task.id} is checked off but has no merged [loop] {task.id}: PR; treated as not done")
        reasons += [f"open PR #{pr.number}: {pr.title}" for pr in open_by_id.get(task.id or "", [])]
        if reasons:
            q.not_ready.append((task, reasons))
        else:
            q.ready.append(task)
    q.ready.sort(key=lambda t: (-(t.score or 0), t.repo == q.last_merged_repo, order[t.repo], t.line))
    return q


def _task_ref(task: Task) -> dict[str, Any]:
    return {"id": task.id, "name": task.name, "repo": task.repo, "file": task.file, "line": task.line}


def to_dict(q: Queue) -> dict[str, Any]:
    return {
        "ready": [{**_task_ref(t), "score": t.score, "blocked_by": list(t.blocked_by)} for t in q.ready],
        "not_ready": [{**_task_ref(t), "reasons": reasons} for t, reasons in q.not_ready],
        "lint_errors": [{**_task_ref(t), "errors": t.errors} for t in q.lint_errors],
        "done": [t.id for t in q.done],
        "warnings": q.warnings,
        "last_merged_loop_repo": q.last_merged_repo,
    }
