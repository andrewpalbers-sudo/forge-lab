"""Match one month's bank deposits to rent-roll charges and total each owner's statement.

A deposit points at units by naming them in its memo (a whole token, case ignored, e.g.
"ZELLE RENT 4B"; see memo.py). Deposits are applied in date order, then id order:
- naming no unit of the month's charges: unmatched_deposit;
- a mention that may be a date, an amount, a reference or another unit: ambiguous_deposit, not applied;
- naming one unit: applied to that unit's charge, any excess becomes the tenant's credit;
- naming several units of one owner: split, filling each named charge's open balance in charge_id
  order, with any excess credited to the last one (the owner's total is the same either way);
- naming units of different owners: split only when the amount equals the named open balances
  exactly. A short or over amount is an ambiguous_deposit, so no owner's money is a guess.
Each charge is then typed: unpaid (no money), exact (one deposit, paid in full), partial (one
deposit, balance left), multiple (two or more deposits), split (got part of a split deposit),
overpaid (paid in full with credit left over). A split charge also reports its own balance and
credit. Deposits dated outside the month are listed, not applied; one that names a unit charged
this month (an early or late payment) needs follow-up."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from .memo import find_units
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


@dataclass(frozen=True)
class Held:
    """An ambiguous deposit, kept out of every charge and owner total until a person decides."""
    deposit: Deposit
    units: tuple[str, ...]  # the units it names or might name
    reason: str  # "memo" (the mention may be something else) or "split" (owners' shares are unknown)


@dataclass
class Result:
    charges: list[ChargeState]
    allocations: list[Allocation]
    unmatched: list[Deposit]
    ambiguous: list[Held]
    outside_month: list[tuple[Deposit, bool]]  # (deposit, names or may name a unit charged this month)


def in_month(day, month: tuple[int, int]) -> bool:
    return (day.year, day.month) == month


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


def _split_is_a_guess(dep: Deposit, targets: list[ChargeState], other_owners: set[str]) -> bool:
    """True when the units named have different owners and the amount isn't exactly what they owe."""
    owners = {s.charge.owner_id for s in targets} | other_owners
    return len(owners) > 1 and dep.amount != sum((s.balance for s in targets), ZERO)


def reconcile(deposits: list[Deposit], charges: list[Charge], month: tuple[int, int]) -> Result:
    by_unit = _charges_by_unit([c for c in charges if in_month(c.due, month)])
    units = [s.charge.unit for s in by_unit.values()]
    roll_units = [c.unit for c in charges]
    uncharged = [c for c in charges if c.unit.casefold() not in by_unit]  # known units with nothing due this month
    ordered = sorted(deposits, key=lambda d: (d.day, d.deposit_id))
    allocations: list[Allocation] = []
    unmatched: list[Deposit] = []
    ambiguous: list[Held] = []
    outside: list[tuple[Deposit, bool]] = []
    for dep in ordered:
        found = find_units(dep.memo, units, roll_units)
        if not in_month(dep.day, month):
            outside.append((dep, bool(found.named or found.ambiguous)))
            continue
        if found.ambiguous:
            ambiguous.append(Held(dep, found.ambiguous, "memo"))
            continue
        targets = [by_unit[u.casefold()] for u in found.named]
        targets.sort(key=lambda s: s.charge.charge_id)
        if not targets:
            unmatched.append(dep)
            continue
        also_named = {u.casefold() for u in find_units(dep.memo, roll_units).named}
        others = [c for c in uncharged if c.unit.casefold() in also_named]
        if _split_is_a_guess(dep, targets, {c.owner_id for c in others}):
            ambiguous.append(Held(dep, tuple(sorted({*found.named, *(c.unit for c in others)})), "split"))
            continue
        allocations += _allocate(dep, targets)
    return Result(sorted(by_unit.values(), key=lambda s: s.charge.charge_id), allocations, unmatched, ambiguous, outside)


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
