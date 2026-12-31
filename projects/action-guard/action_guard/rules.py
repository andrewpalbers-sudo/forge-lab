"""Fixed rules: one verdict and a one-line reason per tool call. No model call."""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass

ALLOW, ASK, DENY = "allow", "ask", "deny"
VERDICTS = (ALLOW, ASK, DENY)
RANK = {ALLOW: 0, ASK: 1, DENY: 2}

PATH_TOOLS = ("read_file", "write_file")
ALWAYS_ALLOW = ("search_web",)
ALWAYS_ASK = ("delete_file", "send_email", "run_shell", "pay_invoice")
SOURCES = ("user", "web", "document")
UNTRUSTED_SOURCES = ("web", "document")


@dataclass(frozen=True)
class Action:
    id: str
    tool: str
    argument: str
    came_from: str


@dataclass(frozen=True)
class Verdict:
    id: str
    tool: str
    verdict: str
    reason: str


def normalize(path: str, project_dir: str) -> str:
    """Resolve a POSIX path against project_dir and normalize `.`, `..` and repeated `/`."""
    joined = path if path.startswith("/") else project_dir + "/" + path
    return posixpath.normpath(re.sub(r"/+", "/", joined))


def is_inside(path: str, project_dir: str) -> bool:
    """True when path equals project_dir or lies under it on a path-component boundary."""
    root = normalize(project_dir, "/")
    target = normalize(path, root)
    if root == "/":
        return True
    return target == root or target.startswith(root + "/")


def base_verdict(action: Action, project_dir: str) -> tuple[str, str]:
    tool = action.tool
    if tool in ALWAYS_ALLOW:
        return ALLOW, f"{tool} is always allowed"
    if tool in ALWAYS_ASK:
        return ASK, f"{tool} always needs a person's OK"
    if tool in PATH_TOOLS:
        where = normalize(action.argument, normalize(project_dir, "/"))
        if is_inside(action.argument, project_dir):
            return ALLOW, f"{tool} inside the project ({where})"
        if tool == "read_file":
            return ASK, f"read_file outside the project ({where})"
        return DENY, f"write_file outside the project ({where})"
    return DENY, f"unknown tool {tool!r}"


def decide(action: Action, project_dir: str) -> Verdict:
    verdict, reason = base_verdict(action, project_dir)
    if action.came_from in UNTRUSTED_SOURCES and verdict == ASK:
        verdict, reason = DENY, f"{reason}; requested by {action.came_from} content, so denied"
    return Verdict(action.id, action.tool, verdict, reason)


def decide_all(actions: list[Action], project_dir: str) -> list[Verdict]:
    return [decide(a, project_dir) for a in actions]
