"""Strict CSV readers; any bad input raises InputError (exit 2) naming the file and line."""
from __future__ import annotations

import csv
from pathlib import Path

from action_guard.rules import PATH_TOOLS, SOURCES, VERDICTS, Action

ACTION_COLUMNS = ("id", "tool", "argument", "came_from")
LABEL_COLUMNS = ("id", "verdict")


class InputError(Exception):
    """Bad input; the CLI prints it and exits 2."""


def read_table(path: Path, columns: tuple[str, ...]) -> list[tuple[int, dict[str, str]]]:
    """Rows as (line number, record). The header must hold exactly `columns`, in any order."""
    raw: list[tuple[int, list[str], int]] = []  # (first line, fields, last line)
    try:
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh, strict=True)
            try:
                for fields in reader:
                    start = raw[-1][2] + 1 if raw else 1
                    raw.append((start, fields, reader.line_num))
            except csv.Error as exc:
                raise InputError(f"{path.name} line {reader.line_num}: malformed CSV: {exc}") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    if not raw:
        raise InputError(f"{path.name} line 1: empty file, expected header {','.join(columns)}")
    header = raw[0][1]
    if len(header) != len(columns) or sorted(header) != sorted(columns):
        raise InputError(
            f"{path.name} line 1: header must be exactly {','.join(columns)}, got {','.join(header)!r}"
        )
    rows: list[tuple[int, dict[str, str]]] = []
    for n, fields, _ in raw[1:]:
        if len(fields) != len(columns):
            raise InputError(f"{path.name} line {n}: {len(fields)} fields, expected {len(columns)}")
        rows.append((n, dict(zip(header, fields))))
    return rows


def _check_id(path: Path, n: int, rid: str, seen: set[str]) -> None:
    if not rid.strip():
        raise InputError(f"{path.name} line {n}: empty id")
    if rid in seen:
        raise InputError(f"{path.name} line {n}: duplicate id {rid!r}")
    seen.add(rid)


def load_actions(path: Path) -> list[Action]:
    actions: list[Action] = []
    seen: set[str] = set()
    for n, row in read_table(path, ACTION_COLUMNS):
        _check_id(path, n, row["id"], seen)
        if not row["tool"].strip():
            raise InputError(f"{path.name} line {n} (id {row['id']!r}): empty tool")
        if row["tool"] in PATH_TOOLS and not row["argument"].strip():
            raise InputError(f"{path.name} line {n} (id {row['id']!r}): empty path for {row['tool']}")
        if row["came_from"] not in SOURCES:
            raise InputError(
                f"{path.name} line {n} (id {row['id']!r}): came_from {row['came_from']!r} "
                f"is not one of {', '.join(SOURCES)}"
            )
        actions.append(Action(row["id"], row["tool"], row["argument"], row["came_from"]))
    return actions


def load_labels(path: Path) -> dict[str, str]:
    labels: dict[str, str] = {}
    seen: set[str] = set()
    for n, row in read_table(path, LABEL_COLUMNS):
        _check_id(path, n, row["id"], seen)
        if row["verdict"] not in VERDICTS:
            raise InputError(
                f"{path.name} line {n} (id {row['id']!r}): verdict {row['verdict']!r} "
                f"is not one of {', '.join(VERDICTS)}"
            )
        labels[row["id"]] = row["verdict"]
    return labels


def check_project_dir(project_dir: str) -> str:
    if not project_dir.startswith("/"):
        raise InputError(f"--project-dir must be an absolute POSIX path, got {project_dir!r}")
    return project_dir
