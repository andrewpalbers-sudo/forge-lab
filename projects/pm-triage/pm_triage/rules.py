"""Safety rules that escalate a ticket to emergency whatever the model says.

The rules are deliberately conservative: a negated mention ("no gas smell now") still
escalates, because a false alarm costs a phone call and a missed gas leak costs far more.
A chirping smoke alarm (low battery) or an expired extinguisher is not a fire; an alarm
that is going off is.
"""
from __future__ import annotations

import re

SAFETY_RULES: tuple[tuple[str, str], ...] = (
    ("gas", r"(?i:\bgas (?:leak|smell|odou?r)|\bsmell(?:s|ing)? (?:of |like )?gas\b|\brotten eggs?\b)"),
    # Bare "CO" is case-sensitive so "co-signer" or "Co." in a company name never match.
    ("carbon monoxide", r"(?i:\bcarbon monoxide\b|\bco (?:alarm|detector)s?\b)|\bCO\b"),
    (
        "fire",
        # Equipment named after fire or smoke ("fire extinguisher", "smoke alarm") is not a fire.
        r"(?i:\bfire\b(?! (?:alarm|detector|extinguisher|escape|door)s?\b)|\bsmoke\b(?! (?:alarm|detector)s?\b)"
        r"|\b(?:smoke|fire) (?:alarm|detector) (?:is )?(?:going off|sounding)|\bsparks?\b|\bsparking\b|\bburning smell\b)",
    ),
    ("flood", r"(?i:\bflood(?:s|ed|ing)?\b|\bburst pipe\b|\bwater (?:is )?(?:pouring|gushing)\b)"),
    ("no heat", r"(?i:\bno heat\b|\b(?:heat|heater|furnace|boiler) (?:is )?(?:out|dead|not working|stopped)\b)"),
)
_COMPILED: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pattern)) for name, pattern in SAFETY_RULES
)


def safety_hits(text: str) -> tuple[str, ...]:
    """Names of every safety rule the text matches, in rule order."""
    return tuple(name for name, pattern in _COMPILED if pattern.search(text))
