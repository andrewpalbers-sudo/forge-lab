"""Canned offline clients. `CannedClient` answers the fixture pairs; it never reads labels.csv.

It finds the pair from the prompt's `<document name=...>` and `<question id=...>` tags and
returns a fixed reply. Two `yes` answers carry bad quotes on purpose (one invented, one
from another filing), one `yes` and one `no` are simply wrong, and the rest are right, so
the fixture eval gives accuracy 0.84 (21 of 25), quote_missing 2 and ECE about 0.09.
"""
from __future__ import annotations

import json
import re

TAGS = re.compile(r'<document name="([^"]+)">.*<question id="([^"]+)">', re.S)


def reply(p: float, quote: str | None = None) -> str:
    return json.dumps({"probability": p, "quote": quote})


CANNED: dict[tuple[str, str], str] = {
    # alder-point
    ("alder-point", "going_concern"): reply(0.95, "raise substantial doubt about the Company's ability to continue as a going concern"),
    ("alder-point", "material_weakness"): reply(0.05),
    ("alder-point", "pending_lawsuit"): reply(0.05),
    ("alder-point", "revenue_up"): reply(0.6, "Revenue from the export segment increased 3%"),  # wrong: total fell
    ("alder-point", "cash_dividend"): reply(0.15),
    # bramblecrest
    ("bramblecrest", "going_concern"): reply(0.05),
    ("bramblecrest", "material_weakness"): reply(0.95, "identified a material weakness in internal control over financial reporting"),
    ("bramblecrest", "pending_lawsuit"): reply(0.8, "The Company is a defendant in a patent suit."),  # invented quote
    ("bramblecrest", "revenue_up"): reply(0.85, "Revenue grew 9% to $210.0 million compared with the prior year"),
    ("bramblecrest", "cash_dividend"): reply(0.1),
    # cobalt-fern
    ("cobalt-fern", "going_concern"): reply(0.05),
    ("cobalt-fern", "material_weakness"): reply(0.25),
    ("cobalt-fern", "pending_lawsuit"): reply(0.38),
    ("cobalt-fern", "revenue_up"): reply(0.95, "Revenue increased 21% to $64.2 million"),
    ("cobalt-fern", "cash_dividend"): reply(0.9, "The board declared a quarterly cash dividend of $0.12 per share"),
    # duskwater
    ("duskwater", "going_concern"): reply(0.05),
    ("duskwater", "material_weakness"): reply(0.4),  # wrong: it does disclose one
    ("duskwater", "pending_lawsuit"): reply(0.05),
    ("duskwater", "revenue_up"): reply(0.2),
    ("duskwater", "cash_dividend"): reply(0.05),
    # emberly-grain
    ("emberly-grain", "going_concern"): reply(0.05),
    ("emberly-grain", "material_weakness"): reply(0.05),
    ("emberly-grain", "pending_lawsuit"): reply(0.78, "has sued the Company over drainage from the north elevator"),
    ("emberly-grain", "revenue_up"): reply(0.95, "Net sales rose 6% to $142.9 million"),
    # the quote exists only in cobalt-fern's filing
    ("emberly-grain", "cash_dividend"): reply(0.82, "The board declared a quarterly cash dividend of $0.12 per share"),
}


def pair_of(prompt: str) -> tuple[str, str]:
    match = TAGS.search(prompt)
    if match is None:
        raise KeyError("prompt has no document/question tags")
    return match.group(1), match.group(2)


class CannedClient:
    """Fixed replies per (document, question); an unknown pair raises (scored invalid)."""

    def __init__(self, canned: dict[tuple[str, str], str] | None = None) -> None:
        self.canned = CANNED if canned is None else canned
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.canned[pair_of(prompt)]


class ConstantClient:
    """Same reply for every prompt."""

    def __init__(self, text: str) -> None:
        self.text = text

    def complete(self, prompt: str) -> str:
        return self.text
