"""Read charges.csv and payments.csv strictly; any bad input raises InputError (exit 2).

Amounts are dollars with at most two decimals (`1000`, `1000.5`, `1000.50`; no `$`, commas
or signs) read as integer cents, and must be above zero. Dates are `YYYY-MM-DD`.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

AMOUNT = re.compile(r"(\d{1,12})(?:\.(\d{1,2}))?")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
CHARGE_COLUMNS = ("charge_id", "unit", "due_date", "amount")
PAYMENT_COLUMNS = ("payment_id", "unit", "date", "amount")


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Charge:
    charge_id: str
    unit: str
    due_date: date
    cents: int


@dataclass(frozen=True)
class Payment:
    payment_id: str
    unit: str
    date: date
    cents: int


def parse_cents(text: str) -> int:
    match = AMOUNT.fullmatch(text)
    if match is None:
        raise InputError(f"bad amount {text!r}: dollars with at most two decimals")
    whole, frac = match.group(1), match.group(2) or ""
    cents = int(whole) * 100 + int(frac.ljust(2, "0") or "0")
    if cents <= 0:
        raise InputError(f"amount must be above zero: {text!r}")
    return cents


def parse_date(text: str) -> date:
    if DATE.fullmatch(text) is None:
        raise InputError(f"bad date {text!r}: use YYYY-MM-DD")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise InputError(f"bad date {text!r}: {exc}") from exc


def read_rows(path: Path, columns: tuple[str, ...]) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            header = reader.fieldnames or []
            if len(header) != len(set(header)):
                raise InputError(f"{path.name}: duplicate column in header")
            missing = [c for c in columns if c not in (reader.fieldnames or [])]
            if missing:
                raise InputError(f"{path.name}: missing column(s): {', '.join(missing)}")
            rows = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    for n, row in enumerate(rows, start=2):
        if None in row:  # more fields than the header, e.g. an unquoted 1,000
            raise InputError(f"{path.name} line {n}: more fields than the header; amounts take no commas")
        for c in columns:
            if not (row.get(c) or "").strip():
                raise InputError(f"{path.name} line {n}: empty {c}")
    return rows


def _unique(ids: list[str], what: str) -> None:
    seen: set[str] = set()
    for i in ids:
        if i in seen:
            raise InputError(f"duplicate {what}: {i}")
        seen.add(i)


def load_charges(path: Path) -> list[Charge]:
    rows = read_rows(path, CHARGE_COLUMNS)
    _unique([r["charge_id"] for r in rows], "charge_id")
    return [Charge(r["charge_id"], r["unit"], parse_date(r["due_date"]), parse_cents(r["amount"])) for r in rows]


def load_payments(path: Path) -> list[Payment]:
    rows = read_rows(path, PAYMENT_COLUMNS)
    _unique([r["payment_id"] for r in rows], "payment_id")
    return [Payment(r["payment_id"], r["unit"], parse_date(r["date"]), parse_cents(r["amount"])) for r in rows]
