"""Safety rules that escalate a ticket to emergency whatever the model says.

Each rule looks for a hazard word near a failure or alarm word within one sentence
("gas ... smell", "furnace ... died"), not for fixed phrases, so plain tenant wording
still matches. The rules are deliberately conservative: a negated mention ("no gas smell
now") still escalates, because a false alarm costs a phone call and a missed gas leak
costs far more. Equipment named after a hazard (a chirping smoke alarm, an expired fire
extinguisher, a heat lamp) is not a hazard; an alarm going off is. Any carbon monoxide
alarm escalates, chirping or not.
"""
from __future__ import annotations

import re

_NEAR = r"[^.!?\n]{0,25}?"  # same sentence, a few words apart
_FAILED = (
    r"(?:went out|(?:is |'s )out\b(?! of control)|out of order|died|dead|quit|broken|stopped|"
    r"not working|isn'?t working|doesn'?t work|won'?t (?:turn on|work|come on))"
)

SAFETY_RULES: tuple[tuple[str, str], ...] = (
    (
        "gas",
        rf"(?i:\b(?:gas|propane)\b{_NEAR}\b(?:smell|leak|odou?r)|\b(?:smell|leak|odou?r)\w*{_NEAR}\b(?:gas|propane)\b"
        rf"|\bgassy\b|\brotten eggs? (?:smell|odou?r)|\bsmell\w* (?:of |like )?rotten eggs?\b)",
    ),
    # Bare "CO" is case-sensitive, and not "CO-OP" or a company "CO." followed by more lower-case text.
    ("carbon monoxide", r"(?i:\bcarbon[- ]monoxide\b|\bco (?:alarm|detector)s?\b)|\bCO\b(?!-)(?!\.\s*[a-z])"),
    (
        "fire",
        rf"(?i:\bfire\b(?! (?:alarm|detector|extinguisher|escape|door)s?\b)|\bsmoke\b(?! (?:alarm|detector)s?\b)"
        rf"|\b(?:smoke|fire) (?:alarm|detector)s?\b{_NEAR}\b(?:going off|went off|goes off|go off|sounding|won'?t stop)"
        rf"|\bspark(?:s|ed|ing)?\b(?! joy| plug)|\bflames?\b|\bburning smell\b)",
    ),
    (
        "flood",
        r"(?i:\bflood(?:s|ed|ing)?\b(?! insurance| zone)|\bburst pipes?\b|\bpipes? (?:has |have )?burst\b"
        r"|\bunder ?water\b|\bwater (?:is )?(?:pouring|gushing|coming|leaking) (?:through|in|from|down)\b)",
    ),
    (
        "no heat",
        rf"(?i:\bno heat(?:ing)?\b(?! lamp)|\b(?:heat(?! lamp)|heater|heating|furnace|boiler)(?:'s)?\b{_NEAR}\b{_FAILED})",
    ),
)
_COMPILED: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pattern)) for name, pattern in SAFETY_RULES
)


def safety_hits(text: str) -> tuple[str, ...]:
    """Names of every safety rule the text matches, in rule order."""
    return tuple(name for name, pattern in _COMPILED if pattern.search(text))
