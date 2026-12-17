"""Work out each deposit's due date and who owes what. Dates and sums only."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from .records import DepositError, MoveOut

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class Status:
    move_out: MoveOut
    window_days: int
    due: date
    days_left: int  # negative once the due date has passed
    total_deductions: Decimal

    @property
    def state(self) -> str:
        if self.days_left < 0:
            return "overdue"
        return "due_today" if self.days_left == 0 else "open"

    @property
    def balance_due(self) -> Decimal:
        return max(self.move_out.deposit - self.total_deductions, ZERO)

    @property
    def owed_by_tenant(self) -> Decimal:
        return max(self.total_deductions - self.move_out.deposit, ZERO)


def status_of(m: MoveOut, rules: dict[str, int], as_of: date) -> Status:
    """The move-out date is day 0, so a 21-day window ends 21 calendar days after it."""
    if m.jurisdiction not in rules:
        raise DepositError(f"{m.row}: jurisdiction {m.jurisdiction!r} is not in the rules file")
    window = rules[m.jurisdiction]
    try:
        due = m.move_out + timedelta(days=window)
    except OverflowError:
        raise DepositError(f"{m.row}: move_out {m.move_out} is too late to add {window} days") from None
    total = sum((d.amount for d in m.deductions), ZERO)
    return Status(m, window, due, (due - as_of).days, total)


def statuses(move_outs: list[MoveOut], rules: dict[str, int], as_of: date) -> list[Status]:
    """Earliest due date first; equal dates keep file order."""
    return sorted((status_of(m, rules, as_of) for m in move_outs), key=lambda s: s.due)
