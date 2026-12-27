"""Read the work-orders CSV, strictly.

Anything that can't be read without guessing is an OrderError naming the line, never a default.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date

COLUMNS = ("order_id", "vendor_id", "opened", "completed", "estimate", "invoice", "callback")
_AMOUNT = re.compile(r"[0-9]{1,9}(\.[0-9]{1,2})?")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class OrderError(ValueError):
    """The input can't be read without guessing."""


@dataclass(frozen=True)
class Order:
    order_id: str
    vendor_id: str
    opened: date
    completed: date | None
    estimate_cents: int
    invoice_cents: int | None
    callback: bool


def parse_date(value: str, what: str) -> date:
    text = value.strip()
    if not _DATE.fullmatch(text):
        raise OrderError(f"{what} {value!r} is not a YYYY-MM-DD date")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise OrderError(f"{what} {value!r} is not a real date") from None


def parse_cents(value: str, what: str) -> int:
    """'1250', '1250.5' or '1250.50' -> 125050; a minus sign or anything else is an error."""
    text = value.strip()
    if text.startswith("-"):
        raise OrderError(f"{what} {value!r} is negative")
    if not _AMOUNT.fullmatch(text):
        raise OrderError(f"{what} {value!r} is not an amount like 1250 or 1250.00")
    whole, _, frac = text.partition(".")
    return int(whole) * 100 + int(frac.ljust(2, "0") or 0)


def _callback(value: str, where: str) -> bool:
    text = value.strip()
    if text not in ("yes", "no"):
        raise OrderError(f"{where}: callback {value!r} must be yes or no")
    return text == "yes"


def _row(raw: dict[str, str], where: str) -> Order:
    order_id, vendor_id = raw["order_id"].strip(), raw["vendor_id"].strip()
    if not order_id or not vendor_id:
        raise OrderError(f"{where}: order_id and vendor_id must not be blank")
    opened = parse_date(raw["opened"], f"{where}: opened")
    completed = parse_date(raw["completed"], f"{where}: completed") if raw["completed"].strip() else None
    if completed is not None and completed < opened:
        raise OrderError(f"{where}: completed {completed} is before opened {opened}")
    estimate = parse_cents(raw["estimate"], f"{where}: estimate")
    if estimate == 0:
        raise OrderError(f"{where}: estimate must be more than 0")
    invoice = parse_cents(raw["invoice"], f"{where}: invoice") if raw["invoice"].strip() else None
    return Order(order_id, vendor_id, opened, completed, estimate, invoice, _callback(raw["callback"], where))


def _read_rows(text: str) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    """Header and (line number, row) pairs; any csv-level error becomes an OrderError."""
    reader = csv.DictReader(io.StringIO(text))
    try:
        header = list(reader.fieldnames or [])
        rows = [(reader.line_num, raw) for raw in reader]
    except csv.Error as e:
        raise OrderError(f"not a readable CSV: {e}") from None
    return header, rows


def parse_orders(text: str) -> list[Order]:
    header, rows = _read_rows(text)
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        raise OrderError(f"missing column(s): {', '.join(missing)}")
    orders: list[Order] = []
    seen: set[str] = set()
    for line, raw in rows:
        where = f"line {line}"
        if any(raw.get(c) is None for c in COLUMNS):
            raise OrderError(f"{where}: too few fields")
        if None in raw:
            raise OrderError(f"{where}: too many fields")
        order = _row(raw, where)
        if order.order_id in seen:
            raise OrderError(f"{where}: duplicate order_id {order.order_id!r}")
        seen.add(order.order_id)
        orders.append(order)
    return orders
