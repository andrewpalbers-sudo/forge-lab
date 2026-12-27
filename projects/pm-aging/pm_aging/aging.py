"""Apply payments to charges and age what is left, per unit.

Only charges due on or before as-of count; payments dated after as-of are ignored. Within
one unit, payments (date, then payment_id) pay that unit's counted charges oldest due_date
first, ties by charge_id. Money left over is the unit's `credit`, never applied to a charge.
Age = as-of minus due_date in days: 0-30, 31-60, 61-90, 90+ (91 or more).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .load import Charge, Payment

BUCKETS = ("0-30", "31-60", "61-90", "90+")


def bucket_for(age: int) -> str:
    if age <= 30:
        return "0-30"
    if age <= 60:
        return "31-60"
    return "61-90" if age <= 90 else "90+"


@dataclass
class UnitAging:
    unit: str
    buckets: dict[str, int] = field(default_factory=lambda: dict.fromkeys(BUCKETS, 0))
    credit: int = 0
    charged: int = 0  # counted charges
    applied: int = 0  # payments applied to counted charges
    open: list[tuple[Charge, int, int]] = field(default_factory=list)  # (charge, age, cents left)

    @property
    def balance(self) -> int:
        return sum(self.buckets.values())


def age_unit(unit: str, charges: list[Charge], payments: list[Payment], as_of: date) -> UnitAging:
    """Charges and payments must already be this unit's counted ones."""
    result = UnitAging(unit)
    open_charges = sorted(charges, key=lambda c: (c.due_date, c.charge_id))
    remaining = [c.cents for c in open_charges]
    result.charged = sum(remaining)
    money = sum(p.cents for p in sorted(payments, key=lambda p: (p.date, p.payment_id)))
    for i, owed in enumerate(remaining):
        paid = min(owed, money)
        remaining[i] -= paid
        money -= paid
        result.applied += paid
    result.credit = money
    for charge, left in zip(open_charges, remaining):
        age = (as_of - charge.due_date).days
        result.buckets[bucket_for(age)] += left
        if left:
            result.open.append((charge, age, left))
    return result


def age_all(charges: list[Charge], payments: list[Payment], as_of: date) -> list[UnitAging]:
    """One row per unit with a counted charge or payment, sorted by unit (exact string match)."""
    counted_c = [c for c in charges if c.due_date <= as_of]
    counted_p = [p for p in payments if p.date <= as_of]
    units = sorted({c.unit for c in counted_c} | {p.unit for p in counted_p})
    return [
        age_unit(u, [c for c in counted_c if c.unit == u], [p for p in counted_p if p.unit == u], as_of)
        for u in units
    ]


def total(rows: list[UnitAging]) -> UnitAging:
    out = UnitAging("TOTAL")
    for r in rows:
        for b in BUCKETS:
            out.buckets[b] += r.buckets[b]
        out.credit += r.credit
        out.charged += r.charged
        out.applied += r.applied
    return out
