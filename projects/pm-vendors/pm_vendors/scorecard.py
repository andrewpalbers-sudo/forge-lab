"""Per-vendor scorecard: speed, invoices over estimate, callbacks, and a REVIEW / OK / TOO_FEW status.

Rates are compared as exact fractions, so 1 of 5 is exactly 0.20 and never drifts over a threshold.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from statistics import median

from .records import Order

CALLBACK_LIMIT = Fraction(20, 100)      # REVIEW when callback_rate is strictly above this
OVER_ESTIMATE_LIMIT = Fraction(30, 100)  # REVIEW when over_estimate_rate is strictly above this
OVER_FACTOR_PERCENT = 110                # an invoice is over when it is strictly above 110% of its estimate


@dataclass(frozen=True)
class VendorScore:
    vendor_id: str
    completed: int
    open: int
    median_days: float | None
    over_estimate_rate: Fraction | None
    callback_rate: Fraction | None
    status: str
    reasons: tuple[str, ...]


def is_over(order: Order) -> bool:
    """Integer cents: invoice * 100 > estimate * 110, so exactly 1.10x is not over."""
    return order.invoice_cents is not None and order.invoice_cents * 100 > order.estimate_cents * OVER_FACTOR_PERCENT


def _rate(hits: int, total: int) -> Fraction | None:
    return Fraction(hits, total) if total else None


def _status(completed: int, over: Fraction | None, callback: Fraction | None, min_jobs: int) -> tuple[str, tuple[str, ...]]:
    if completed < min_jobs:
        return "TOO_FEW", ()
    reasons = tuple(name for name, rate, limit in (("callback", callback, CALLBACK_LIMIT),
                                                   ("over_estimate", over, OVER_ESTIMATE_LIMIT))
                    if rate is not None and rate > limit)
    return ("REVIEW", reasons) if reasons else ("OK", ())


def score_vendor(vendor_id: str, orders: list[Order], min_jobs: int) -> VendorScore:
    done = [o for o in orders if o.completed is not None]
    invoiced = [o for o in done if o.invoice_cents is not None]
    days = [(o.completed - o.opened).days for o in done]  # type: ignore[operator]
    over = _rate(sum(is_over(o) for o in invoiced), len(invoiced))
    callback = _rate(sum(o.callback for o in done), len(done))
    status, reasons = _status(len(done), over, callback, min_jobs)
    return VendorScore(vendor_id, len(done), len(orders) - len(done),
                       round(float(median(days)), 1) if days else None, over, callback, status, reasons)


def _sort_key(s: VendorScore) -> tuple[int, int, Fraction, str]:
    """REVIEW first, then callback_rate high to low with no rate last, then vendor_id."""
    return (s.status != "REVIEW", s.callback_rate is None, -(s.callback_rate or Fraction(0)), s.vendor_id)


def scorecard(orders: list[Order], min_jobs: int) -> list[VendorScore]:
    by_vendor: dict[str, list[Order]] = {}
    for o in orders:
        by_vendor.setdefault(o.vendor_id, []).append(o)
    return sorted((score_vendor(v, os, min_jobs) for v, os in by_vendor.items()), key=_sort_key)
