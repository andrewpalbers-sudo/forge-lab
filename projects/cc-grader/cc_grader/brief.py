"""Split a Morning Brief into its parts: title, sections, email-bound text and closing lines."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

EMAIL_END = "--- end of email ---"  # everything after this line stays out of the email
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")


@dataclass
class Brief:
    title: str
    email_lines: list[str]
    sections: dict[str, list[str]] = field(default_factory=dict)  # heading -> body lines, email part only
    rest_lines: list[str] = field(default_factory=list)
    has_email_end: bool = False  # False: no end-of-email line, so email_lines is the whole Doc

    def closing_lines(self, n: int = 3) -> list[str]:
        return [l.strip() for l in self.email_lines if l.strip()][-n:]


def _split_email(lines: list[str]) -> tuple[list[str], list[str], bool]:
    for i, line in enumerate(lines):
        if line.strip().lower() == EMAIL_END:
            return lines[:i], lines[i + 1:], True
    return lines, [], False


def split_sections(lines: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    sections: dict[str, list[str]] = {}
    order: list[str] = []
    current: str | None = None
    for line in lines:
        m = _HEADING.match(line.strip())
        if m:
            current = m.group(1).strip()
            order.append(current)
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    return sections, order


def normalize(text: str) -> str:
    """Drop a UTF-8 byte-order mark and turn CRLF (or lone CR) line ends into LF, as Docs exports use them."""
    return text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def parse_brief(text: str) -> Brief:
    lines = normalize(text).split("\n")
    email, rest, has_email_end = _split_email(lines)
    first = next((i for i, l in enumerate(email) if l.strip()), None)
    title = email[first].strip() if first is not None else ""
    sections, _ = split_sections(email[first + 1:] if first is not None else [])
    return Brief(title=title, email_lines=email, sections=sections, rest_lines=rest,
                 has_email_end=has_email_end)
