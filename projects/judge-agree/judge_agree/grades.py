"""Read paired grades from CSV, strictly.

The file needs a header row with the columns `id`, `judge` and `human` (any order, any case; extra
columns are ignored). Labels must be exactly PASS or FAIL after trimming spaces. Anything ambiguous
(a missing or repeated column, an empty or repeated id, another label, no rows) is a GradesError,
never a guess.
"""
from __future__ import annotations

import csv
import io

from .metrics import LABELS, Pair

COLUMNS = ("id", "judge", "human")


class GradesError(ValueError):
    """The grades file can't be read without guessing."""


def _column_index(header: list[str]) -> dict[str, int]:
    names = [h.strip().lower() for h in header]
    index: dict[str, int] = {}
    for col in COLUMNS:
        hits = [i for i, name in enumerate(names) if name == col]
        if len(hits) != 1:
            problem = "missing" if not hits else "repeated"
            raise GradesError(f"header: column '{col}' is {problem} (need id, judge, human)")
        index[col] = hits[0]
    return index


def _label(value: str, column: str, line: int) -> str:
    label = value.strip()
    if label not in LABELS:
        raise GradesError(f"line {line}: {column} label {value!r} is not PASS or FAIL")
    return label


def parse_grades(text: str) -> list[tuple[str, Pair]]:
    """Return (item id, (judge, human)) per row, in file order."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise GradesError("empty file: need a header row with id, judge, human")
    index = _column_index(rows[0])
    width = max(index.values()) + 1
    seen: set[str] = set()
    out: list[tuple[str, Pair]] = []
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
        out.append((item, (_label(row[index["judge"]], "judge", line), _label(row[index["human"]], "human", line))))
    if not out:
        raise GradesError("no graded rows after the header")
    return out
