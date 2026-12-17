"""Read grades from CSV, strictly.

A labeled file needs a header row with the columns `id`, `judge` and `human`; a batch file needs only
`id` and `judge` (any order, any case; extra columns are ignored). Labels must be exactly PASS or FAIL after trimming spaces. Anything ambiguous
(a missing or repeated column, an empty or repeated id, another label, no rows) is a GradesError,
never a guess.
"""
from __future__ import annotations

import csv
import io

from .metrics import LABELS, Pair

COLUMNS = ("id", "judge", "human")
BATCH_COLUMNS = ("id", "judge")


class GradesError(ValueError):
    """The grades file can't be read without guessing."""


def _column_index(header: list[str], columns: tuple[str, ...]) -> dict[str, int]:
    names = [h.strip().lower() for h in header]
    index: dict[str, int] = {}
    for col in columns:
        hits = [i for i, name in enumerate(names) if name == col]
        if len(hits) != 1:
            problem = "missing" if not hits else "repeated"
            raise GradesError(f"header: column '{col}' is {problem} (need {', '.join(columns)})")
        index[col] = hits[0]
    return index


def _label(value: str, column: str, line: int) -> str:
    label = value.strip()
    if label not in LABELS:
        raise GradesError(f"line {line}: {column} label {value!r} is not PASS or FAIL")
    return label


def _parse(text: str, columns: tuple[str, ...]) -> list[tuple[str, tuple[str, ...]]]:
    """Return (item id, one label per column after `id`) per row, in file order."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise GradesError(f"empty file: need a header row with {', '.join(columns)}")
    index = _column_index(rows[0], columns)
    width = max(index.values()) + 1
    seen: set[str] = set()
    out: list[tuple[str, tuple[str, ...]]] = []
    for line, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue  # blank line
        if len(row) < width:
            raise GradesError(f"line {line}: expected at least {width} columns, got {len(row)}")
        item = row[index["id"]].strip()
        if not item:
            raise GradesError(f"line {line}: empty id")
        if item in seen:
            raise GradesError(f"line {line}: duplicate id {item!r}")
        seen.add(item)
        out.append((item, tuple(_label(row[index[col]], col, line) for col in columns[1:])))
    if not out:
        raise GradesError("no graded rows after the header")
    return out


def parse_grades(text: str) -> list[tuple[str, Pair]]:
    """Return (item id, (judge, human)) per row of a labeled file, in file order."""
    return [(item, (judge, human)) for item, (judge, human) in _parse(text, COLUMNS)]


def parse_batch(text: str) -> list[tuple[str, str]]:
    """Return (item id, judge label) per row of a batch no human graded; a `human` column is ignored."""
    return [(item, judge) for item, (judge,) in _parse(text, BATCH_COLUMNS)]
