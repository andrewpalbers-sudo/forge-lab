"""Pre-dispatch checks for work orders against vendor and owner records. Pure code, exact.

CSV inputs (header row required; extra columns are ignored):
- orders:  order_id, owner_id, vendor_id, description, estimate, opened (YYYY-MM-DD),
           status (open | closed), approved (yes | no | empty)
- vendors: vendor_id, name, insurance_expires (YYYY-MM-DD, empty = no certificate on file)
- owners:  owner_id, name, approval_limit

Per open order, in order of severity:
- block: the vendor is unknown, or its insurance certificate is missing or expired
  (a certificate is valid through its expiry date). Emergencies are blocked too:
  send a different, insured vendor.
- hold: the owner is unknown, or the estimate exceeds the owner's approval limit and the
  order is not approved. An emergency (F2's safety rules on the description) is never
  held for these: it is dispatched with `notify_owner` set and the reason as a note
  (unless its vendor is blocked: then nothing goes out, so the owner isn't notified yet).
- dispatch: otherwise.
Any open order whose age is more than `stale_days` is flagged `stale`, whatever its
decision. Closed orders get the decision `closed` and no checks.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .rules import safety_hits

DEFAULT_STALE_DAYS = 7
_MONEY_RE = re.compile(r"^\$?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$", re.ASCII)

ORDER_COLUMNS = ("order_id", "owner_id", "vendor_id", "description", "estimate", "opened", "status")
VENDOR_COLUMNS = ("vendor_id", "insurance_expires")
OWNER_COLUMNS = ("owner_id", "approval_limit")


class GuardInputError(ValueError):
    """A CSV is missing a column or holds a value that can't be read."""


@dataclass(frozen=True)
class Decision:
    order_id: str
    decision: str
    reasons: tuple[str, ...]
    emergency: bool = False
    notify_owner: bool = False
    stale: bool = False
    days_open: int = 0
    safety_rules: tuple[str, ...] = field(default_factory=tuple)


def read_csv(path: Path, required: tuple[str, ...]) -> list[dict[str, str]]:
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:  # -sig: accept Excel's BOM
            reader = csv.DictReader(fh)
            missing = [c for c in required if c not in (reader.fieldnames or [])]
            if missing:
                raise GuardInputError(f"{path}: missing columns {missing}")
            return [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]
    except UnicodeDecodeError as exc:
        raise GuardInputError(f"{path}: not UTF-8 text") from exc
    except csv.Error as exc:
        raise GuardInputError(f"{path}: unreadable CSV ({exc})") from exc


def _date(value: str, where: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise GuardInputError(f"{where}: bad date {value!r}") from exc


def _money(value: str, where: str) -> Decimal:
    """A plain non-negative amount: '1200', '1,200.50', '$900'. No exponents, signs or odd grouping."""
    if not _MONEY_RE.match(value):
        raise GuardInputError(f"{where}: bad amount {value!r}")
    try:
        return Decimal(value.replace("$", "").replace(",", ""))
    except InvalidOperation as exc:  # pragma: no cover - the pattern already rules this out
        raise GuardInputError(f"{where}: bad amount {value!r}") from exc


def _index(rows: list[dict[str, str]], key: str, what: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        if not row[key]:
            raise GuardInputError(f"empty {what} id")
        if row[key] in out:
            raise GuardInputError(f"duplicate {what} id {row[key]!r}")
        out[row[key]] = row
    return out


def _vendor_reasons(vendor: dict[str, str] | None, vendor_id: str, as_of: date) -> list[str]:
    if vendor is None:
        return [f"unknown vendor {vendor_id!r}"]
    expires = vendor["insurance_expires"]
    if not expires:
        return [f"vendor {vendor_id} has no insurance certificate on file"]
    if _date(expires, f"vendor {vendor_id}") < as_of:
        return [f"vendor {vendor_id} insurance expired {expires}"]
    return []


def _limit_reasons(
    order: dict[str, str], owner: dict[str, str] | None, emergency: bool, blocked: bool
) -> tuple[list[str], list[str], bool]:
    """(hold reasons, notes, notify_owner). An emergency is never held: its problem becomes a note,
    and the owner is notified only when the job actually goes out (not when the vendor is blocked)."""
    oid = order["order_id"]
    if owner is None:
        problem = f"unknown owner {order['owner_id']!r}; can't check the approval limit"
    else:
        estimate = _money(order["estimate"], f"order {oid} estimate")
        limit = _money(owner["approval_limit"], f"owner {owner['owner_id']} approval_limit")
        if estimate <= limit:
            return [], [], False
        problem = f"estimate {estimate} exceeds owner {owner['owner_id']} limit {limit}"
        if order.get("approved", "").lower() == "yes":
            return [], [f"{problem}; owner approved"], False
    if emergency and blocked:
        return [], [f"{problem}; emergency: notify owner when an insured vendor is sent"], False
    if emergency:
        return [], [f"{problem}; emergency dispatched, notify owner"], True
    return [f"{problem}; hold for owner approval"], [], False


def check_order(
    order: dict[str, str],
    vendors: dict[str, dict[str, str]],
    owners: dict[str, dict[str, str]],
    as_of: date,
    stale_days: int = DEFAULT_STALE_DAYS,
) -> Decision:
    oid = order["order_id"]
    status = order["status"].lower()
    if status not in ("open", "closed"):
        raise GuardInputError(f"order {oid}: status must be open or closed, not {order['status']!r}")
    if status == "closed":
        return Decision(oid, "closed", ("closed; not checked",))
    days_open = (as_of - _date(order["opened"], f"order {oid} opened")).days
    if days_open < 0:
        raise GuardInputError(f"order {oid}: opened {order['opened']} is after the as-of date {as_of}")
    hits = safety_hits(order["description"])
    blocks = _vendor_reasons(vendors.get(order["vendor_id"]), order["vendor_id"], as_of)
    holds, notices, notify = _limit_reasons(order, owners.get(order["owner_id"]), bool(hits), bool(blocks))
    stale = days_open > stale_days
    decision = "block" if blocks else "hold" if holds else "dispatch"
    reasons = blocks + holds + notices
    if stale:
        reasons.append(f"open {days_open} days (over {stale_days})")
    if not reasons:
        reasons.append("all checks passed")
    return Decision(oid, decision, tuple(reasons), bool(hits), notify, stale, days_open, hits)


def run_guard(
    orders_path: Path, vendors_path: Path, owners_path: Path, as_of: date, stale_days: int = DEFAULT_STALE_DAYS
) -> list[Decision]:
    if stale_days < 0:
        raise GuardInputError("stale days must be zero or more")
    vendors = _index(read_csv(vendors_path, VENDOR_COLUMNS), "vendor_id", "vendor")
    owners = _index(read_csv(owners_path, OWNER_COLUMNS), "owner_id", "owner")
    for vid, vendor in vendors.items():  # every record is checked, used by an order or not
        if vendor["insurance_expires"]:
            _date(vendor["insurance_expires"], f"vendor {vid}")
    for oid, owner in owners.items():
        _money(owner["approval_limit"], f"owner {oid} approval_limit")
    orders = read_csv(orders_path, ORDER_COLUMNS)
    _index(orders, "order_id", "order")
    return [check_order(o, vendors, owners, as_of, stale_days) for o in orders]
