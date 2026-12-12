"""Mechanical merge gate for Forge pull requests.

The Gatekeeper agent runs this on every PR before it may merge. It checks what a
prompt can't be trusted to check: protected paths, diff size, secrets, large files
and personal data. Exit code 0 = mergeable by these rules, 1 = needs a fix or Andrew.

Usage:
    python scripts/forge_check.py --repo PATH --base origin/main --head HEAD [--kind build|scout]
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Files no agent PR may touch. A PR that changes one goes to Andrew.
PROTECTED: tuple[str, ...] = (
    ".github/*",
    "FORGE.md",
    "LOOP.md",
    "CLAUDE.md",
    "scripts/forge_check.py",
    "tests/test_forge_check.py",
    "scripts/eval_gate.py",
    "evals/baseline.json",
    "evals/sample.jsonl",
    "evals/fixture_corpus/*",
    "FORGE_PAUSE",
)
# Bookkeeping files that don't count toward the size cap.
BOOKKEEPING: tuple[str, ...] = ("TASK.md", "PROGRESS.md", "BACKLOG.md", "progress/*.md", "SHOWCASE.md")
# A scout PR may change only these.
SCOUT_ALLOWED: tuple[str, ...] = ("TASK.md", "BACKLOG.md", "PROGRESS.md", "progress/*.md", "SHOWCASE.md")

MAX_CHANGED_LINES = 1200
MAX_FILE_BYTES = 1_000_000
MAX_PROGRESS_FILE_LINES = 200
MIN_TASK_SCORE = 8
TASK_RE = re.compile(r"^- \[ \] \*\*([A-Z]+\d+)\b")
SCORE_RE = re.compile(r"^\s*Score:\s*([1-3])\+([1-3])\+([1-3])\+([1-3])\s*=\s*(\d+)\s*(?:\(.*\))?\s*$")

SECRET_PATTERNS: tuple[tuple[str, str], ...] = (
    ("anthropic key", r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    ("openai key", r"sk-[A-Za-z0-9]{32,}"),
    ("github token", r"gh[pousr]_[A-Za-z0-9]{30,}"),
    ("aws key", r"AKIA[0-9A-Z]{16}"),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("password assignment", r"(?i)\bpassword\s*=\s*['\"][^'\"]{6,}['\"]"),
)
# The repos are public: no personal or employer data.
PRIVATE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("personal email", r"andrewpalbers@gmail\.com"),
    ("employer name", r"\b(Affinity|Yardi|Virtuoso)\b"),
    ("real email address", r"[A-Za-z0-9._%+-]+@(?!example\.(?:com|org|net)\b)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    ("US phone number", r"\b\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b"),
    ("SSN", r"\b\d{3}-\d{2}-\d{4}\b"),
)


@dataclass
class Report:
    ok: bool = True
    reasons: list[str] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    changed_lines: int = 0

    def fail(self, reason: str) -> None:
        self.ok = False
        self.reasons.append(reason)


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(path, p) or path == p for p in patterns)


def check_paths(files: list[str], kind: str, report: Report) -> None:
    for f in files:
        if matches(f, PROTECTED):
            report.fail(f"protected path changed: {f}")
        if kind == "scout" and not matches(f, SCOUT_ALLOWED):
            report.fail(f"scout PR may only change {', '.join(SCOUT_ALLOWED)}: {f}")
        if kind == "build" and f in ("TASK.md", "PROGRESS.md", "BACKLOG.md"):
            report.fail(f"build PR must not edit {f}; write progress/<date>-<ID>.md instead")


def check_size(numstat: str, report: Report) -> None:
    total = 0
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        if added == "-":  # binary file
            continue
        if matches(path, BOOKKEEPING):
            if path.startswith("progress/") and int(added) > MAX_PROGRESS_FILE_LINES:
                report.fail(f"progress file over {MAX_PROGRESS_FILE_LINES} lines: {path}")
            continue
        total += int(added) + int(deleted)
    report.changed_lines = total
    if total > MAX_CHANGED_LINES:
        report.fail(f"diff too large: {total} changed lines > {MAX_CHANGED_LINES}; split the task")


def scan_added_text(added_text: str, report: Report) -> None:
    for label, pattern in SECRET_PATTERNS:
        if re.search(pattern, added_text):
            report.fail(f"possible secret added: {label}")
    for label, pattern in PRIVATE_PATTERNS:
        if re.search(pattern, added_text):
            report.fail(f"possible private data added (public repo): {label}")


def check_file_sizes(repo: Path, files: list[str], report: Report) -> None:
    for f in files:
        p = repo / f
        if p.is_file() and p.stat().st_size > MAX_FILE_BYTES:
            report.fail(f"file over {MAX_FILE_BYTES} bytes: {f}")


def lint_tasks(task_md: str, report: Report) -> None:
    """Every open task in TASK.md follows FORGE.md's task format, so Builders can rank it."""
    tasks: list[tuple[str, list[str]]] = []
    for line in task_md.splitlines():
        m = TASK_RE.match(line)
        if m:
            tasks.append((m.group(1), []))
        elif re.match(r"^- \[", line):
            tasks.append(("", []))  # a checked or unbolded item ends the previous task's block
        elif tasks:
            tasks[-1][1].append(line)
    seen: set[str] = set()
    for tid, body in tasks:
        if not tid:
            continue
        if tid in seen:
            report.fail(f"TASK.md: duplicate open task ID {tid}")
        seen.add(tid)
        if not any(b.strip().startswith("Done check:") for b in body):
            report.fail(f"TASK.md: {tid} has no Done check line")
        if not any(b.strip().startswith("Blocked by:") for b in body):
            report.fail(f"TASK.md: {tid} has no Blocked by line")
        scores = [b for b in body if b.strip().startswith("Score:")]
        if not scores:
            report.fail(f"TASK.md: {tid} has no Score line")
            continue
        m = SCORE_RE.match(scores[0])
        if not m:
            report.fail(f"TASK.md: {tid} Score must read 'Score: a+b+c+d = total' with each part 1-3")
            continue
        parts, total = [int(x) for x in m.groups()[:4]], int(m.group(5))
        if sum(parts) != total:
            report.fail(f"TASK.md: {tid} Score parts add up to {sum(parts)}, not {total}")
        elif total < MIN_TASK_SCORE:
            report.fail(f"TASK.md: {tid} scores {total}; tasks under {MIN_TASK_SCORE} belong in BACKLOG.md")


def check_task_file(repo: Path, head: str, report: Report) -> None:
    shown = subprocess.run(
        ["git", "-C", str(repo), "show", f"{head}:TASK.md"], capture_output=True, text=True
    )
    if shown.returncode == 0:
        lint_tasks(shown.stdout, report)


def added_lines(diff: str) -> str:
    return "\n".join(
        line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")
    )


def ensure_merge_base(repo: Path, base: str, head: str) -> bool:
    """Shallow clones (the agents clone with --depth 1) have no merge base; deepen once."""
    def has_base() -> bool:
        return subprocess.run(
            ["git", "-C", str(repo), "merge-base", base, head], capture_output=True
        ).returncode == 0

    if has_base():
        return True
    for depth in ("200", "2000"):
        subprocess.run(
            ["git", "-C", str(repo), "fetch", "-q", f"--deepen={depth}", "origin",
             "+refs/heads/*:refs/remotes/origin/*"],
            capture_output=True,
        )
        if has_base():
            return True
    return False


def run(repo: Path, base: str, head: str, kind: str) -> Report:
    report = Report()
    if not ensure_merge_base(repo, base, head):
        report.fail(f"no merge base between {base} and {head}; fetch more history and rerun")
        return report
    paused_on_base = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{base}:FORGE_PAUSE"], capture_output=True
    ).returncode == 0
    if paused_on_base or (repo / "FORGE_PAUSE").exists():
        report.fail("FORGE_PAUSE is present: Forge is paused")
    files = [f for f in _git(repo, "diff", "--name-only", "--no-renames", f"{base}...{head}").splitlines() if f]
    report.changed_files = files
    if not files:
        report.fail("empty diff")
    check_paths(files, kind, report)
    check_size(_git(repo, "diff", "--numstat", "--no-renames", f"{base}...{head}"), report)
    scan_added_text(added_lines(_git(repo, "diff", "--no-renames", f"{base}...{head}")), report)
    check_file_sizes(repo, files, report)
    if kind == "scout":
        check_task_file(repo, head, report)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--kind", choices=("build", "scout"), default="build")
    args = ap.parse_args(argv)
    try:
        report = run(args.repo, args.base, args.head, args.kind)
    except subprocess.CalledProcessError as e:  # fail closed, never crash silently
        report = Report()
        report.fail(f"git error: {' '.join(e.cmd[3:])}: {e.stderr.strip()[:200]}")
    print(json.dumps(report.__dict__, indent=2))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
