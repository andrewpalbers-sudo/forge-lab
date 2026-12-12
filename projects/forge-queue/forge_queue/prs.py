"""Load a saved PR list (the JSON array `gh api repos/<o>/<r>/pulls?state=all` returns) and index it by task ID.

Several repos' lists may be concatenated into one array, or passed as several files. A PR's repo is
`base.repo.name` when present. The fields read are title, state, draft, merged_at, head.ref, base.repo.name;
anything else in the objects is ignored. A malformed list is a PRListError, never a guess.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

MERGED_TITLE = re.compile(r"^\[loop\] (?P<id>[A-Z]+\d+):")  # a task is done only by a merged PR titled like this
OPEN_TITLE = re.compile(r"^\[loop\] (?:BLOCKED )?(?P<id>[A-Z]+\d+)(?![\w])")  # includes draft BLOCKED PRs
LOOP_BRANCH = re.compile(r"^loop/(?P<id>[A-Z]+\d+)(?:-|$)")
PAGE_SIZE = 100  # GitHub's largest per_page
TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")  # GitHub's UTC form, so strings sort by time


class PRListError(ValueError):
    """The PR list can't be read without guessing."""


@dataclass(frozen=True)
class PR:
    number: int | None
    title: str
    state: str
    merged_at: str | None
    head_ref: str
    repo: str | None


def _nested(obj: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def _to_pr(item: Any, where: str) -> PR:
    if not isinstance(item, dict):
        raise PRListError(f"{where}: not a JSON object")
    title, state, merged_at = item.get("title"), item.get("state"), item.get("merged_at")
    if not isinstance(title, str):
        raise PRListError(f"{where}: 'title' must be a string")
    if state not in ("open", "closed"):
        raise PRListError(f"{where}: 'state' must be 'open' or 'closed', got {state!r}")
    if merged_at is not None and not (isinstance(merged_at, str) and TIMESTAMP.match(merged_at)):
        raise PRListError(f"{where}: 'merged_at' must be null or a UTC timestamp like 2026-12-11T07:12:00Z")
    if merged_at is not None and state != "closed":
        raise PRListError(f"{where}: merged but state is {state!r}")
    head, repo = _nested(item, "head", "ref"), _nested(item, "base", "repo", "name")
    number = item.get("number")
    return PR(number if isinstance(number, int) else None, title, state, merged_at,
              head if isinstance(head, str) else "", repo if isinstance(repo, str) else None)


def parse_prs(text: str, source: str) -> list[PR]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise PRListError(f"{source}: not JSON ({e})") from e
    if not isinstance(data, list):
        raise PRListError(f"{source}: expected a JSON array of pull requests")
    if data and all(isinstance(page, list) for page in data):  # `gh api --paginate --slurp`: a list of pages
        return [_to_pr(item, f"{source}[{p}][{i}]") for p, page in enumerate(data) for i, item in enumerate(page)]
    return [_to_pr(item, f"{source}[{i}]") for i, item in enumerate(data)]


def page_warnings(text: str, source: str) -> list[str]:
    """A plain list of exactly PAGE_SIZE PRs is probably one page of several: older merged PRs would be missing."""
    data = json.loads(text)
    if isinstance(data, list) and len(data) == PAGE_SIZE and not all(isinstance(x, list) for x in data):
        return [f"{source} holds exactly {PAGE_SIZE} PRs, probably one page of more; save with "
                "`gh api --paginate --slurp` so older merged PRs aren't missed"]
    return []


def merged_task_ids(prs: list[PR]) -> set[str]:
    return {m["id"] for pr in prs if pr.merged_at and (m := MERGED_TITLE.match(pr.title))}


def open_prs_by_task(prs: list[PR]) -> dict[str, list[PR]]:
    """Open PRs (drafts included) per task ID, matched by title or by a loop/<ID>-... branch."""
    out: dict[str, list[PR]] = {}
    for pr in prs:
        if pr.state != "open":
            continue
        ids = {m["id"] for m in (OPEN_TITLE.match(pr.title), LOOP_BRANCH.match(pr.head_ref)) if m}
        for task_id in ids:
            out.setdefault(task_id, []).append(pr)
    return out


def last_merged_loop_pr(prs: list[PR]) -> PR | None:
    """The most recently merged `[loop] <ID>:` PR (ISO timestamps compare as strings)."""
    merged = [pr for pr in prs if pr.merged_at and MERGED_TITLE.match(pr.title)]
    return max(merged, key=lambda pr: pr.merged_at or "", default=None)
