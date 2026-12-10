"""LLM classification behind an interface, with a strict reply parser and a fake client.

Any client with `complete(prompt: str) -> str` works. The reply must be exactly one JSON
object {"category": ..., "urgency": ...} using the label vocabularies; anything else is
invalid and the ticket goes to a human (`needs_review`) as `other` / `urgent`.
"""
from __future__ import annotations

import json
import re
from typing import Protocol

from .schema import CATEGORIES, URGENCIES, Classification, Ticket

INVALID = Classification(category="other", urgency="urgent", valid=False)

PROMPT_TEMPLATE = """You triage maintenance requests for a residential property manager.
Pick one category from: {categories}.
Pick one urgency from: {urgencies}.
emergency = risk to life or major property damage now; urgent = fix within 24-48 hours;
routine = schedule normally.
Reply with only a JSON object: {{"category": "<category>", "urgency": "<urgency>"}}

<ticket>
{text}
</ticket>"""


class LLMClient(Protocol):
    def complete(self, prompt: str) -> str: ...


def build_prompt(ticket: Ticket) -> str:
    return PROMPT_TEMPLATE.format(
        categories=", ".join(CATEGORIES), urgencies=", ".join(URGENCIES), text=ticket.text
    )


def parse_reply(reply: object) -> Classification:
    """Strict parse: exactly one JSON object with two known string labels, else INVALID."""
    if not isinstance(reply, str):
        return INVALID
    try:
        data = json.loads(reply.strip())
    except (json.JSONDecodeError, RecursionError):
        return INVALID
    if not isinstance(data, dict) or set(data) != {"category", "urgency"}:
        return INVALID
    category, urgency = data["category"], data["urgency"]
    if category not in CATEGORIES or urgency not in URGENCIES:
        return INVALID
    return Classification(category=category, urgency=urgency)


def classify(ticket: Ticket, client: LLMClient) -> Classification:
    try:
        reply = client.complete(build_prompt(ticket))
    except Exception:  # noqa: BLE001 - any client failure means a human looks at it
        return INVALID
    return parse_reply(reply)  # never raises: a non-string reply is INVALID


_FAKE_CATEGORY_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("pest", ("roach", "mice", "mouse", "ants", "bed bug", "rodent", "wasp", "termite")),
    ("security", ("lock", "key", "door won't", "deadbolt", "intercom", "gate", "window latch")),
    ("appliance", ("fridge", "refrigerator", "dishwasher", "oven", "stove", "washer", "dryer", "microwave", "disposal")),
    ("hvac", ("heat", "furnace", "a/c", "air condition", "thermostat", "vent", "boiler", "radiator")),
    ("electrical", ("outlet", "breaker", "light", "power", "switch", "wiring")),
    ("plumbing", ("leak", "toilet", "sink", "drain", "faucet", "pipe", "water", "shower", "clog")),
    ("structural", ("ceiling", "wall", "floor", "stair", "roof", "crack", "railing", "window")),
)
_FAKE_URGENT_WORDS: tuple[str, ...] = (
    "leak", "not working", "broken", "won't", "no hot water", "locked out", "overflow", "no power", "clog",
)


class FakeLLM:
    """Offline stand-in for a model: keyword guesses, and it never says `emergency`.

    It plays a model that under-calls urgency, so the eval can show the rules layer
    catching every emergency the model misses.
    """

    def complete(self, prompt: str) -> str:
        match = re.search(r"<ticket>\n(.*)\n</ticket>", prompt, re.DOTALL)
        text = (match.group(1) if match else "").lower()
        category = next(
            (name for name, words in _FAKE_CATEGORY_WORDS if any(w in text for w in words)), "other"
        )
        urgency = "urgent" if any(w in text for w in _FAKE_URGENT_WORDS) else "routine"
        return json.dumps({"category": category, "urgency": urgency})
