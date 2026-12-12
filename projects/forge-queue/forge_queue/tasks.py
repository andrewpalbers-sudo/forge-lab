"""Parse TASK.md files in FORGE.md's task format and lint each task.

A task starts with a line at column 0:
  - [ ] **<ID> <name>.** <text>          (or `- [x] (PR #n) **...`)
followed by indented field lines:
  Done check: <command or test>
  Score: <fit>+<verifiable>+<size>+<signal> = <total>   (each 1-3, total = the sum, at least 8)
  Blocked by: <IDs, comma separated, or none>
The patterns are named constants so a format change in FORGE.md is a one-line change here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

TASK_LINE = re.compile(r"^- \[(?P<box>[ xX])\]\s*(?:\(PR #\d+\)\s*)?(?P<rest>.*)$")
LOOSE_TASK_LINE = re.compile(r"^\s*[-*+]\s*\[[ xX]\]")  # anything that looks like a task line
TASK_HEAD = re.compile(r"^\*\*(?P<id>[A-Z]+\d+)\s+(?P<name>[^*]+?)\.?\*\*")
SCORE = re.compile(r"^(?P<parts>\d+(?:\s*\+\s*\d+)*)\s*=\s*(?P<total>\d+)\s*(?:\(.*\))?$")
ID_TOKEN = re.compile(r"^[A-Z]+\d+$")
FIELDS = ("Done check", "Score", "Blocked by")
SCORE_PARTS = 4  # fit, verifiable, size, signal
PART_MIN, PART_MAX = 1, 3
MIN_TOTAL = 8


@dataclass
class Task:
    id: str | None
    name: str
    repo: str
    file: str
    line: int
    checked: bool
    fields: dict[str, str] = field(default_factory=dict)
    score: int | None = None
    blocked_by: tuple[str, ...] = ()
    errors: list[str] = field(default_factory=list)


def _parse_head(rest: str) -> tuple[str | None, str]:
    m = TASK_HEAD.match(rest)
    return (m["id"], m["name"].strip()) if m else (None, rest.strip()[:60])


def _add_field(task: Task, line: str) -> None:
    for name in FIELDS:
        if line.startswith(name + ":"):
            if name in task.fields:
                task.errors.append(f"repeated '{name}' line")
            task.fields[name] = line[len(name) + 1:].strip()
            return


def parse_tasks(text: str, repo: str, file: str) -> list[Task]:
    """Split a TASK.md into tasks; field values are raw text until lint_task checks them."""
    tasks: list[Task] = []
    current: Task | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        m = TASK_LINE.match(raw)
        if m:
            task_id, name = _parse_head(m["rest"])
            current = Task(task_id, name, repo, file, number, m["box"] != " ")
            tasks.append(current)
        elif current is not None and raw[:1] in (" ", "\t"):
            _add_field(current, raw.strip())  # indented lines, sub-checklists included, belong to the open task
        elif LOOSE_TASK_LINE.match(raw):
            current = Task(None, raw.strip()[:60], repo, file, number, False)
            current.errors.append("task line must start at column 0 with '- [ ] ' or '- [x] '")
            tasks.append(current)
        elif raw.strip():
            current = None  # a heading or prose ends the task block
    return tasks


def _lint_score(task: Task) -> None:
    raw = task.fields.get("Score")
    if raw is None:
        task.errors.append("no Score line")
        return
    m = SCORE.match(raw)
    if not m:
        task.errors.append(f"Score '{raw}' is not '<a>+<b>+<c>+<d> = <total>'")
        return
    parts = [int(p) for p in re.split(r"\s*\+\s*", m["parts"])]
    total = int(m["total"])
    errors: list[str] = []
    if len(parts) != SCORE_PARTS:
        errors.append(f"Score has {len(parts)} parts, need {SCORE_PARTS} (fit+verifiable+size+signal)")
    if any(not PART_MIN <= p <= PART_MAX for p in parts):
        errors.append(f"Score parts {parts} must each be {PART_MIN}-{PART_MAX}")
    if sum(parts) != total:
        errors.append(f"Score parts add up to {sum(parts)}, not the stated total {total}")
    elif total < MIN_TOTAL:
        errors.append(f"Score {total} is below {MIN_TOTAL}; it belongs in BACKLOG.md")
    task.errors.extend(errors)
    if not errors:
        task.score = total


def _lint_blocked_by(task: Task) -> None:
    raw = task.fields.get("Blocked by")
    if raw is None:
        task.errors.append("no Blocked by line")
        return
    if raw.strip().lower() == "none":
        return
    ids = tuple(part.strip() for part in raw.split(","))
    bad = [i for i in ids if not ID_TOKEN.match(i)]
    if bad:
        task.errors.append(f"Blocked by '{raw}' is not 'none' or comma-separated IDs")
        return
    if task.id in ids:
        task.errors.append(f"{task.id} lists itself in Blocked by")
        return
    task.blocked_by = ids


def lint_task(task: Task) -> None:
    """Fill task.errors, task.score and task.blocked_by from the raw fields."""
    if task.id is None and not task.errors:
        task.errors.append("task line has no '**<ID> <name>.**' head")
    if not task.fields.get("Done check"):
        task.errors.append("no Done check")
    _lint_score(task)
    _lint_blocked_by(task)


def load_tasks(spec: str) -> list[Task]:
    """`[REPO=]PATH`: the repo name defaults to the folder holding the file (a repo checkout)."""
    repo, sep, path = spec.partition("=")
    if not sep:
        repo, path = "", spec
    p = Path(path)
    text = p.read_text(encoding="utf-8")  # OSError propagates: the CLI turns it into exit 2
    return parse_tasks(text, repo or p.resolve().parent.name, str(p))
