"""Turn raw email, SMS and web-form requests into one Ticket schema.

Raw record shapes (one JSON object per line in a .jsonl file):
- email: {"id", "channel": "email", "raw": "Subject: ...\\nFrom: ...\\nUnit: ...\\n\\n<body>"}
- sms:   {"id", "channel": "sms", "raw": "Unit 4B: <message>"}
- form:  {"id", "channel": "form", "fields": {"unit", "name", "email", "description"}}

An email has headers only when its first lines are header-shaped, include Subject or
From, and end at a blank line; otherwise all of it is body, so a body line like
"Note: gas leak" is never mistaken for a header and dropped.
"""
from __future__ import annotations

import re
from typing import Any

from .schema import CHANNELS, Ticket

# A unit id has a digit in it ("4B", "12", "3-C"), so "my a/c unit is leaking" finds none.
_UNIT_RE = re.compile(r"\b(?:unit|apt\.?|apartment)\s*[:#]?\s*([A-Za-z]?\d[A-Za-z0-9-]*)\b", re.IGNORECASE)
_HEADER_RE = re.compile(r"^(subject|from|to|date|unit):\s*(.*)$", re.IGNORECASE)
_ANY_HEADER_RE = re.compile(r"^([A-Za-z][A-Za-z-]*):\s*(.*)$")
_UNIT_PREFIX_RE = re.compile(r"^(?:unit|apt\.?|apartment)\s*#?\s*", re.IGNORECASE)


class NormalizeError(ValueError):
    """A raw record can't be turned into a ticket."""


def _clean(text: str) -> str:
    return " ".join(text.split())


def _find_unit(text: str) -> str:
    match = _UNIT_RE.search(text)
    return match.group(1).upper() if match else ""


def _field(fields: dict[str, Any], name: str) -> str:
    value = fields.get(name)
    return value.strip() if isinstance(value, str) else ""


def _split_headers(lines: list[str]) -> tuple[dict[str, str], list[str], int]:
    """Read a header block only if it has a Subject or From line and ends at a blank line.

    Returns (known headers, unknown header lines, body start). Unknown header lines
    ("Urgent: gas leak") are kept as text. Without a valid block the whole email is body,
    so a first line like "Date: whenever, gas smell" is never dropped.
    """
    headers: dict[str, str] = {}
    extra: list[str] = []
    for i, line in enumerate(lines):
        if not line.strip():
            return (headers, extra, i + 1) if {"subject", "from"} & set(headers) else ({}, [], 0)
        match = _ANY_HEADER_RE.match(line.strip())
        if not match:
            return {}, [], 0
        known = _HEADER_RE.match(line.strip())
        if known:
            headers[known.group(1).lower()] = known.group(2).strip()
        elif match.group(1).lower() != "cc":
            extra.append(line.strip())
    return {}, [], 0


def _unit_value(value: str) -> str:
    return _UNIT_PREFIX_RE.sub("", value).strip().upper()


def _from_email(raw: str) -> tuple[str, str, str]:
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    headers, extra, body_start = _split_headers(lines)
    body = "\n".join(extra + lines[body_start:])
    subject = headers.get("subject", "")
    text = _clean(f"{subject}. {body}" if subject and body.strip() else subject or body)
    unit = _unit_value(headers.get("unit", "")) or _find_unit(f"{subject} {body}")
    return unit, headers.get("from", ""), text


def _from_sms(raw: str) -> tuple[str, str, str]:
    prefix, sep, message = raw.partition(":")
    unit = _find_unit(prefix) if sep else ""
    text = message if sep and unit else raw
    return unit or _find_unit(raw), "sms", _clean(text)


def _from_form(fields: dict[str, Any]) -> tuple[str, str, str]:
    description = _field(fields, "description")
    unit = _field(fields, "unit").upper() or _find_unit(description)
    contact = _field(fields, "email") or _field(fields, "name")
    return unit, contact, _clean(description)


def normalize(record: Any) -> Ticket:
    """Normalize one raw record; raises NormalizeError on any malformed record or empty text."""
    if not isinstance(record, dict):
        raise NormalizeError("each record must be a JSON object")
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
