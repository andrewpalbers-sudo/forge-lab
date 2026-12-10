"""Turn raw email, SMS and web-form requests into one Ticket schema.

Raw record shapes (one JSON object per line in a .jsonl file):
- email: {"id", "channel": "email", "raw": "Subject: ...\\nFrom: ...\\nUnit: ...\\n\\n<body>"}
- sms:   {"id", "channel": "sms", "raw": "Unit 4B: <message>"}
- form:  {"id", "channel": "form", "fields": {"unit", "name", "email", "description"}}
"""
from __future__ import annotations

import re
from typing import Any

from .schema import CHANNELS, Ticket

_UNIT_RE = re.compile(r"\b(?:unit|apt\.?|apartment)\s*#?\s*([A-Za-z0-9-]+)", re.IGNORECASE)
_HEADER_RE = re.compile(r"^([A-Za-z-]+):\s*(.*)$")


class NormalizeError(ValueError):
    """A raw record can't be turned into a ticket."""


def _clean(text: str) -> str:
    return " ".join(text.split())


def _find_unit(text: str) -> str:
    match = _UNIT_RE.search(text)
    return match.group(1).upper() if match else ""


def _from_email(raw: str) -> tuple[str, str, str]:
    head, _, body = raw.partition("\n\n")
    headers: dict[str, str] = {}
    for line in head.splitlines():
        match = _HEADER_RE.match(line.strip())
        if match:
            headers[match.group(1).lower()] = match.group(2).strip()
    subject = headers.get("subject", "")
    text = _clean(f"{subject}. {body}" if subject else body)
    unit = headers.get("unit", "").upper() or _find_unit(f"{subject} {body}")
    return unit, headers.get("from", ""), text


def _from_sms(raw: str) -> tuple[str, str, str]:
    prefix, sep, message = raw.partition(":")
    unit = _find_unit(prefix) if sep else ""
    text = message if sep and unit else raw
    return unit or _find_unit(raw), "sms", _clean(text)


def _from_form(fields: dict[str, Any]) -> tuple[str, str, str]:
    description = str(fields.get("description", ""))
    unit = str(fields.get("unit", "")).upper() or _find_unit(description)
    contact = str(fields.get("email") or fields.get("name") or "")
    return unit, contact, _clean(description)


def normalize(record: dict[str, Any]) -> Ticket:
    """Normalize one raw record; raises NormalizeError on an unknown channel or empty text."""
    channel = record.get("channel")
    if channel not in CHANNELS:
        raise NormalizeError(f"unknown channel: {channel!r}")
    if channel == "form":
        fields = record.get("fields")
        if not isinstance(fields, dict):
            raise NormalizeError("form record needs a 'fields' object")
        unit, contact, text = _from_form(fields)
    else:
        raw = record.get("raw")
        if not isinstance(raw, str):
            raise NormalizeError(f"{channel} record needs a 'raw' string")
        unit, contact, text = _from_email(raw) if channel == "email" else _from_sms(raw)
    if not text:
        raise NormalizeError(f"record {record.get('id')!r} has no request text")
    return Ticket(id=str(record.get("id", "")), channel=channel, unit=unit, contact=contact, text=text)
