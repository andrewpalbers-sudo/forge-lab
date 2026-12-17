"""Read the move-outs CSV and the rules JSON, strictly.

Anything that can't be read without guessing is a DepositError naming the row, never a default.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

COLUMNS = ("id", "jurisdiction", "move_out", "deposit", "deductions")
MAX_WINDOW_DAYS = 366
_AMOUNT = re.compile(r"[0-9]{1,9}(\.[0-9]{1,2})?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# an amount inside a label means two items ran together ("cleaning $50, paint: 20")
_AMOUNT_IN_LABEL = re.compile(r"\$|[0-9]\.[0-9]")


class DepositError(ValueError):
    """The input can't be read without guessing."""


@dataclass(frozen=True)
class Deduction:
    label: str
    amount: Decimal


@dataclass(frozen=True)
class MoveOut:
    row: str  # "line 3 (id 'M02')", for error messages
    id: str
    jurisdiction: str
    move_out: date
    deposit: Decimal
    deductions: tuple[Deduction, ...]


def parse_date(value: str, what: str) -> date:
    text = value.strip()
    if not _DATE.fullmatch(text):
        raise DepositError(f"{what} {value!r} is not a YYYY-MM-DD date")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise DepositError(f"{what} {value!r} is not a real date") from None


def parse_amount(value: str, what: str) -> Decimal:
    text = value.strip()
    if text.startswith("-"):
        raise DepositError(f"{what} {value!r} is negative")
    if not _AMOUNT.fullmatch(text):
        raise DepositError(f"{what} {value!r} is not an amount like 1200 or 1200.00")
    return Decimal(text).quantize(Decimal("0.01"))


def parse_deductions(value: str) -> tuple[Deduction, ...]:
    """Read `label: amount; label: amount`. A blank cell means no deductions."""
    if not value.strip():
        return ()
    out = []
    for item in value.split(";"):
        label, *amounts = (part.strip() for part in item.split(":"))
        if not label or len(amounts) != 1 or _AMOUNT_IN_LABEL.search(label):
            raise DepositError(f"deduction {item.strip()!r} is not 'label: amount' (separate items with ';')")
        out.append(Deduction(label, parse_amount(amounts[0], f"deduction {label!r}")))
    return tuple(out)


def _column_index(header: list[str]) -> dict[str, int]:
    names = [h.strip().lower() for h in header]
    for col in COLUMNS:
        if names.count(col) != 1:
            problem = "repeated" if col in names else "missing"
            raise DepositError(f"header: column '{col}' is {problem} (need {', '.join(COLUMNS)})")
    return {col: names.index(col) for col in COLUMNS}


def _numbered_rows(text: str) -> list[tuple[int, list[str]]]:
    """Non-blank CSV rows with the file line each one starts on."""
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows, start = [], 1
    try:
        for row in reader:
            if any(cell.strip() for cell in row):
                rows.append((start, row))
            start = reader.line_num + 1
    except csv.Error as e:
        raise DepositError(f"line {start}: {e}") from None
    return rows


def _move_out(row: str, item: str, cells: dict[str, str]) -> MoveOut:
    return MoveOut(
        row=row,
        id=item,
        jurisdiction=cells["jurisdiction"].strip(),
        move_out=parse_date(cells["move_out"], "move_out"),
        deposit=parse_amount(cells["deposit"], "deposit"),
        deductions=parse_deductions(cells["deductions"]),
    )


def parse_move_outs(text: str) -> list[MoveOut]:
    """Return the move-outs in file order. Extra columns are ignored."""
    rows = _numbered_rows(text)
    if not rows:
        raise DepositError(f"empty file: need a header row with {', '.join(COLUMNS)}")
    header = rows[0][1]
    index = _column_index(header)
    first_line: dict[str, int] = {}
    out = []
    for line, cells in rows[1:]:
        if len(cells) != len(header):
            raise DepositError(f"line {line} (starts {cells[0]!r}): expected {len(header)} columns, got {len(cells)}")
        item = cells[index["id"]].strip()
        if not item:
            raise DepositError(f"line {line}: empty id")
        row = f"line {line} (id {item!r})"
        if item in first_line:
            raise DepositError(f"{row}: duplicate id, first used on line {first_line[item]}")
        first_line[item] = line
        try:
            out.append(_move_out(row, item, {col: cells[i] for col, i in index.items()}))
        except DepositError as e:
            raise DepositError(f"{row}: {e}") from None
    if not out:
        raise DepositError("no move-outs after the header")
    return out


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    for key in keys:
        if keys.count(key) > 1:
            raise DepositError(f"jurisdiction {key!r} is listed more than once")
    return dict(pairs)


def parse_rules(text: str) -> dict[str, int]:
    """Read `{"CODE": days, ...}`."""
    try:
        rules = json.loads(text, object_pairs_hook=_unique_keys)
    except DepositError:
        raise
    except (ValueError, RecursionError) as e:
        raise DepositError(f"not valid JSON: {e}") from None
    if not isinstance(rules, dict) or not rules:
        raise DepositError("need a JSON object mapping each jurisdiction code to a number of days")
    for code, days in rules.items():
        if not code or code != code.strip():
            raise DepositError(f"jurisdiction code {code!r} is empty or has spaces around it")
        if type(days) is not int or not 1 <= days <= MAX_WINDOW_DAYS:
            raise DepositError(f"jurisdiction {code!r}: window {days!r} is not a whole number of days from 1 to {MAX_WINDOW_DAYS}")
    return rules
