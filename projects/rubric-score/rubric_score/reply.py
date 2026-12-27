"""Strict parser for the model's reply: one JSON object {"probability": p, "quote": q}.

Anything else is invalid: not an object, text around it, missing or extra keys, a
duplicate key, a bool or numeric string as probability, a probability outside 0..1 or not
finite, or a quote that is neither a string nor null. Surrounding whitespace is allowed.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

KEYS = frozenset({"probability", "quote"})


@dataclass(frozen=True)
class Reply:
    probability: float
    quote: str | None


class _Duplicate(ValueError):
    pass


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise _Duplicate("duplicate key")
    return dict(pairs)


def parse_reply(reply: object) -> Reply | None:
    """Return the parsed reply, or None when it is invalid. Never raises."""
    if not isinstance(reply, str):
        return None
    try:
        data = json.loads(reply.strip(), object_pairs_hook=_no_duplicates)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or set(data) != KEYS:
        return None
    p, quote = data["probability"], data["quote"]
    if isinstance(p, bool) or not isinstance(p, (int, float)):
        return None
    if not 0 <= p <= 1:  # also rejects NaN and inf; checked before float() so a huge int can't overflow
        return None
    if quote is not None and not isinstance(quote, str):
        return None
    return Reply(probability=float(p), quote=quote)
