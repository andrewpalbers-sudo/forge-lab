"""Strict CSV readers for bank deposits, the rent roll and owners. Anything malformed raises
LedgerError with the file and line, nothing is guessed."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

_AMOUNT = re.compile(r"^[0-9]{1,12}(?:\.[0-9]{1,2})?$")  # 12 digits keeps every sum inside Decimal's 28-digit precision
_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
CENT = Decimal("0.01")


class LedgerError(ValueError):
    """Bad input: a missing column, bad amount or date, duplicate id or unknown reference."""


@dataclass(frozen=True)
class Deposit:
    deposit_id: str
    day: date
    amount: Decimal
    memo: str


@dataclass(frozen=True)
class Charge:
    charge_id: str
    unit: str
    owner_id: str
    due: date
    amount: Decimal


@dataclass(frozen=True)
class Owner:
    owner_id: str
    name: str
    fee_rate: Decimal


def parse_amount(raw: str, where: str) -> Decimal:
    """A positive amount with at most 12 digits and two decimals, no currency sign or thousands separator."""
    text = raw.strip()
    if not _AMOUNT.match(text) or Decimal(text) <= 0:
        raise LedgerError(f"{where}: bad amount {raw!r} (want a positive number like 1450.00)")
    return Decimal(text).quantize(CENT)


def parse_date(raw: str, where: str) -> date:
    text = raw.strip()
    try:
        if _DATE.match(text):  # fromisoformat alone also takes 20261102 and 2026-W45-1
            return date.fromisoformat(text)
    except ValueError:
        pass
    raise LedgerError(f"{where}: bad date {raw!r} (want YYYY-MM-DD)")


def parse_month(raw: str) -> tuple[int, int]:
    m = _MONTH.match(raw.strip())
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise LedgerError(f"bad month {raw!r} (want YYYY-MM)")
    return int(m.group(1)), int(m.group(2))


def parse_rate(raw: str, where: str) -> Decimal:
    try:
        rate = Decimal(raw.strip())
    except InvalidOperation:
        raise LedgerError(f"{where}: bad fee_rate {raw!r}") from None
    if not rate.is_finite() or not 0 <= rate < 1:
        raise LedgerError(f"{where}: fee_rate {raw!r} must be a fraction from 0 up to 1, like 0.08")
    return rate


def _rows(text: str, name: str, columns: tuple[str, ...]) -> list[tuple[str, dict[str, str]]]:
    try:
        return _read_rows(text, name, columns)
    except csv.Error as e:  # for example a field over the csv module's size limit
        raise LedgerError(f"{name}: unreadable CSV ({e})") from None


def _read_rows(text: str, name: str, columns: tuple[str, ...]) -> list[tuple[str, dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip().lower() for h in reader.fieldnames or []]
    missing = [c for c in columns if c not in header]
    if missing:
        raise LedgerError(f"{name}: missing column(s) {missing}")
    reader.fieldnames = header
    rows = []
    for n, row in enumerate(reader, start=2):
        if None in row or any(row.get(c) is None for c in columns):
            raise LedgerError(f"{name}:{n}: wrong number of fields")
        rows.append((f"{name}:{n}", {c: row[c] for c in columns}))
    if not rows:
        raise LedgerError(f"{name}: no rows")
    return rows


def _unique_id(where: str, value: str, seen: set[str], label: str) -> str:
    v = value.strip()
    if not v or v in seen:
        raise LedgerError(f"{where}: {label} {value!r} is empty or repeated")
    seen.add(v)
    return v


def parse_deposits(text: str, name: str = "bank.csv") -> list[Deposit]:
    seen: set[str] = set()
    return [
        Deposit(_unique_id(w, r["deposit_id"], seen, "deposit_id"), parse_date(r["date"], w), parse_amount(r["amount"], w), r["memo"])
        for w, r in _rows(text, name, ("deposit_id", "date", "amount", "memo"))
    ]


def parse_charges(text: str, owners: dict[str, Owner], name: str = "rent-roll.csv") -> list[Charge]:
    seen: set[str] = set()
    charges = []
    for w, r in _rows(text, name, ("charge_id", "unit", "owner_id", "due_date", "amount")):
        cid = _unique_id(w, r["charge_id"], seen, "charge_id")
        unit, owner = r["unit"].strip(), r["owner_id"].strip()
        if not unit:
            raise LedgerError(f"{w}: empty unit")
        if owner not in owners:
            raise LedgerError(f"{w}: unknown owner_id {owner!r}")
        charges.append(Charge(cid, unit, owner, parse_date(r["due_date"], w), parse_amount(r["amount"], w)))
    return charges


def parse_owners(text: str, name: str = "owners.csv") -> dict[str, Owner]:
    seen: set[str] = set()
    owners = {}
    for w, r in _rows(text, name, ("owner_id", "name", "fee_rate")):
        oid = _unique_id(w, r["owner_id"], seen, "owner_id")
        owners[oid] = Owner(oid, r["name"].strip(), parse_rate(r["fee_rate"], w))
    return owners
