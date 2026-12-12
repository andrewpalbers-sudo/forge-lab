"""Match one month's bank deposits to rent-roll charges and total each owner's statement.

A deposit points at units by naming them in its memo (a whole token, case ignored, e.g.
"ZELLE RENT 4B"). Deposits are applied in date order, then id order:
- naming no unit of the month's charges: unmatched_deposit;
- naming one unit: applied to that unit's charge, any excess becomes the tenant's credit;
- naming several units: split, filling each named charge's open balance in charge_id order,
  with any excess credited to the last one.
Each charge is then typed: unpaid (no money), exact (one deposit, paid in full), partial (one
deposit, balance left), multiple (two or more deposits), split (got part of a split deposit),
overpaid (paid in full with credit left over). A split charge also reports its own balance and
credit. Deposits dated outside the month are listed, not applied; one that names a unit charged
this month (an early or late payment) needs follow-up."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from .records import CENT, Charge, Deposit, LedgerError, Owner

ZERO = Decimal("0.00")


@dataclass
class ChargeState:
    charge: Charge
    applied: Decimal = ZERO
    credit: Decimal = ZERO
    deposit_ids: list[str] = field(default_factory=list)
    split: bool = False

    @property
    def balance(self) -> Decimal:
        return self.charge.amount - self.applied


@dataclass(frozen=True)
class Allocation:
    deposit_id: str
    charge_id: str
    amount: Decimal  # applied plus credit from this deposit to this charge


@dataclass
class Result:
    charges: list[ChargeState]
    allocations: list[Allocation]
    unmatched: list[Deposit]
    outside_month: list[tuple[Deposit, bool]]  # (deposit, names a unit charged this month)


def in_month(day, month: tuple[int, int]) -> bool:
    return (day.year, day.month) == month


def _unit_pattern(unit: str) -> re.Pattern[str]:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(unit) + r"(?![A-Za-z0-9])", re.I)


def _charges_by_unit(charges: list[Charge]) -> dict[str, ChargeState]:
    by_unit: dict[str, ChargeState] = {}
    for c in sorted(charges, key=lambda c: c.charge_id):
        key = c.unit.casefold()
        if key in by_unit:
            raise LedgerError(f"unit {c.unit!r} has two charges this month ({by_unit[key].charge.charge_id}, {c.charge_id})")
        by_unit[key] = ChargeState(c)
    return by_unit


def _apply(state: ChargeState, deposit_id: str, amount: Decimal, take_excess: bool) -> Decimal:
    """Apply up to the open balance; return what is left (or 0 when the excess is kept as credit)."""
    used = min(amount, max(state.balance, ZERO))
    state.applied += used
    left = amount - used
    if take_excess:
        state.credit += left
        used, left = amount, ZERO
    if used > 0 and deposit_id not in state.deposit_ids:
        state.deposit_ids.append(deposit_id)
    return left


def _allocate(dep: Deposit, targets: list[ChargeState]) -> list[Allocation]:
    allocations, left = [], dep.amount
    for i, state in enumerate(targets):
        before = state.applied + state.credit
        left = _apply(state, dep.deposit_id, left, take_excess=i == len(targets) - 1)
        got = state.applied + state.credit - before
        if got > 0:
            allocations.append(Allocation(dep.deposit_id, state.charge.charge_id, got))
            state.split = state.split or len(targets) > 1
        if left == 0:
            break
    return allocations


def reconcile(deposits: list[Deposit], charges: list[Charge], month: tuple[int, int]) -> Result:
    by_unit = _charges_by_unit([c for c in charges if in_month(c.due, month)])
    patterns = {key: _unit_pattern(state.charge.unit) for key, state in by_unit.items()}
    allocations: list[Allocation] = []
    unmatched: list[Deposit] = []
    outside = [(d, any(rx.search(d.memo) for rx in patterns.values()))
               for d in sorted(deposits, key=lambda d: (d.day, d.deposit_id)) if not in_month(d.day, month)]
    for dep in sorted((d for d in deposits if in_month(d.day, month)), key=lambda d: (d.day, d.deposit_id)):
        targets = [by_unit[k] for k, rx in patterns.items() if rx.search(dep.memo)]
        targets.sort(key=lambda s: s.charge.charge_id)
        if not targets:
            unmatched.append(dep)
            continue
        allocations += _allocate(dep, targets)
    return Result(sorted(by_unit.values(), key=lambda s: s.charge.charge_id), allocations, unmatched, outside)


def charge_type(state: ChargeState) -> str:
    if not state.deposit_ids:
        return "unpaid"
    if state.split:
        return "split"
    if state.credit > 0:
        return "overpaid"
    if len(state.deposit_ids) > 1:
        return "multiple"
    return "exact" if state.balance == 0 else "partial"


def owner_totals(result: Result, owners: dict[str, Owner]) -> list[dict[str, Decimal | str]]:
    """Per owner: rent charged, collected (every deposit dollar matched to their units), fee, net, still owed."""
    owner_of = {s.charge.charge_id: s.charge.owner_id for s in result.charges}
    rows = []
    for oid in sorted({s.charge.owner_id for s in result.charges}):
        owner = owners[oid]
        collected = sum((a.amount for a in result.allocations if owner_of[a.charge_id] == oid), ZERO)
        mine = [s for s in result.charges if s.charge.owner_id == oid]
        fee = (collected * owner.fee_rate).quantize(CENT, rounding=ROUND_HALF_UP)
        rows.append({
            "owner_id": oid,
            "name": owner.name,
            "fee_rate": owner.fee_rate,
            "charged": sum((s.charge.amount for s in mine), ZERO),
            "collected": collected,
            "management_fee": fee,
            "net_to_owner": collected - fee,
            "outstanding": sum((max(s.balance, ZERO) for s in mine), ZERO),
        })
    return rows
