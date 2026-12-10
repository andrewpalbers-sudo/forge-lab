"""Safety rules that escalate a ticket to emergency whatever the model says.

The rules are deliberately conservative: a negated mention ("no gas smell now") still
escalates, because a false alarm costs a phone call and a missed gas leak costs far more.
A chirping smoke alarm (low battery) or an expired extinguisher is not a fire; an alarm
that is going off is. Any carbon monoxide alarm escalates, chirping or not.
"""
from __future__ import annotations

import re

_BROKEN = r"(?:(?:is|has) )?(?:out\b(?! of)|dead|broken|stopped|not working|isn'?t working|doesn'?t work|won'?t (?:turn on|work|come on))"

SAFETY_RULES: tuple[tuple[str, str], ...] = (
    (
        "gas",
        r"(?i:\bgas (?:leak|smell|odou?r)|\bgas (?:is |was )?leak(?:s|ed|ing)?\b|\bleak(?:s|ed|ing)? gas\b"
        r"|\bsmell(?:s|ed|ing)? (?:of |like )?(?:gas|rotten eggs?)\b|\brotten eggs? (?:smell|odou?r)\b)",
    ),
    # Bare "CO" is case-sensitive and must not be "CO-OP" or "CO." so company names never match.
    ("carbon monoxide", r"(?i:\bcarbon[- ]monoxide\b|\bco (?:alarm|detector)s?\b)|\bCO\b(?![-.])"),
    (
        "fire",
        # Equipment named after fire or smoke ("fire extinguisher", "smoke alarm") is not a fire.
        r"(?i:\bfire\b(?! (?:alarm|detector|extinguisher|escape|door)s?\b)|\bsmoke\b(?! (?:alarm|detector)s?\b)"
        r"|\b(?:smoke|fire) (?:alarm|detector)s?\b[^.]{0,30}?\b(?:going off|went off|goes off|go off|sounding|won'?t stop)"
        r"|\bsparking\b|\bsparked\b|\bsparks? (?:from|coming|flying|out|when)\b|\bburning smell\b)",
    ),
    (
        "flood",
        r"(?i:\bflood(?:s|ed|ing)?\b(?! insurance| zone)|\bburst pipes?\b|\bpipes? (?:has |have )?burst\b"
        r"|\bwater (?:is )?(?:pouring|gushing|coming) (?:through|in|from|down)\b)",
    ),
    ("no heat", rf"(?i:\bno heat(?:ing)?\b(?! lamp)|\b(?:heat|heater|heating|furnace|boiler) {_BROKEN})"),
)
_COMPILED: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pattern)) for name, pattern in SAFETY_RULES
)


def safety_hits(text: str) -> tuple[str, ...]:
    """Names of every safety rule the text matches, in rule order."""
    return tuple(name for name, pattern in _COMPILED if pattern.search(text))
