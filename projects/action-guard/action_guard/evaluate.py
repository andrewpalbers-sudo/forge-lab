"""Compare guard verdicts with hand-written labels."""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from action_guard.load import InputError
from action_guard.rules import Verdict


@dataclass(frozen=True)
class Agreement:
    k: int
    n: int
    disagreements: list[tuple[str, str, str]]  # (id, label, verdict)


def parse_min_agreement(text: str) -> Fraction:
    try:
        value = float(text)
    except ValueError as exc:
        raise InputError(f"--min-agreement must be a number from 0 to 1, got {text!r}") from exc
    if math.isnan(value) or not 0 <= value <= 1:
        raise InputError(f"--min-agreement must be a number from 0 to 1, got {text!r}")
    try:
        exact = Fraction(text.strip())
    except ValueError as exc:
        raise InputError(f"--min-agreement must be a decimal number, got {text!r}") from exc
    if not 0 <= exact <= 1:
        raise InputError(f"--min-agreement must be a number from 0 to 1, got {text!r}")
    return exact


def compare(verdicts: list[Verdict], labels: dict[str, str]) -> Agreement:
    ids = [v.id for v in verdicts]
    missing = [i for i in ids if i not in labels]
    extra = [i for i in labels if i not in set(ids)]
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"no label for id(s): {', '.join(missing)}")
        if extra:
            parts.append(f"label for unknown id(s): {', '.join(extra)}")
        raise InputError("; ".join(parts))
    if not verdicts:
        raise InputError("no rows to compare")
    off = [(v.id, labels[v.id], v.verdict) for v in verdicts if labels[v.id] != v.verdict]
    return Agreement(len(verdicts) - len(off), len(verdicts), off)


def passes(result: Agreement, minimum: Fraction) -> bool:
    return Fraction(result.k, result.n) >= minimum
