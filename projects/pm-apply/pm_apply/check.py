"""Status per application: INCOMPLETE, REVIEW or OK. REVIEW asks a human to decide; it is never a denial."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .load import COLUMNS, Application

OK, REVIEW, INCOMPLETE = "OK", "REVIEW", "INCOMPLETE"
DEFAULT_MIN_RATIO = Fraction(3)


@dataclass(frozen=True)
class Result:
    app_id: str
    status: str
    reasons: tuple[str, ...]


def below_ratio(income_cents: int, rent_cents: int, min_ratio: Fraction) -> bool:
    """True when income / rent < min_ratio, compared exactly in integer cents (no floats)."""
    return income_cents * min_ratio.denominator < rent_cents * min_ratio.numerator


def check(app: Application, min_ratio: Fraction = DEFAULT_MIN_RATIO) -> Result:
    values = {"monthly_income": app.monthly_income, "rent": app.rent,
              "id_provided": app.id_provided, "signed": app.signed}
    reasons = [f"missing_field:{c}" for c in COLUMNS[1:] if values[c] is None]
    if app.id_provided == "no":
        reasons.append("no_id")
    if app.signed == "no":
        reasons.append("unsigned")
    incomplete = bool(reasons)
    if app.monthly_income is not None and app.rent is not None and below_ratio(app.monthly_income, app.rent, min_ratio):
        reasons.append("income_ratio")
    status = INCOMPLETE if incomplete else (REVIEW if reasons else OK)
    return Result(app.app_id, status, tuple(reasons))


def check_all(apps: list[Application], min_ratio: Fraction = DEFAULT_MIN_RATIO) -> list[Result]:
    return [check(a, min_ratio) for a in apps]
