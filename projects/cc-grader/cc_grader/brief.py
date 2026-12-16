"""Split a Morning Brief into its parts: title, sections, email-bound text and closing lines."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

EMAIL_END = "--- end of email ---"  # everything after this line stays out of the email
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")

# Real briefs use "2. WORKERS (due since last brief)", and the email uses a bare "WORKERS".
_REAL_HEADING = re.compile(
    r"^(?:#{1,6}\s+)?(?:\d+[.)]\s*)?(?P<name>VERDICT|WORKERS|TODAY|CALENDAR|REPLIES NEEDED|DRILL|MARKETS|FLAGS)"
    r"\s*(?:\([^()]*\))?\s*:?\s*#*$", re.I)
_CLOSING_LINE = re.compile(r"^(?:Self-check|Read|Friction):")


@dataclass
class Brief:
    title: str
    email_lines: list[str]
    sections: dict[str, list[str]] = field(default_factory=dict)  # heading -> body lines, email part only
    section_order: list[str] = field(default_factory=list)
    rest_lines: list[str] = field(default_factory=list)

    @property
    def email_text(self) -> str:
        return "\n".join(self.email_lines)

    def closing_lines(self, n: int = 3) -> list[str]:
        """The last n non-blank lines of the whole file: in a real Doc they follow the Doc-only text."""
        return [l.strip() for l in self.email_lines + self.rest_lines if l.strip()][-n:]


def _split_email(lines: list[str]) -> tuple[list[str], list[str]]:
    for i, line in enumerate(lines):
        if line.strip().lower() == EMAIL_END:
            return lines[:i], lines[i + 1:]
    return lines, []


def _sections(lines: list[str]) -> tuple[dict[str, list[str]], list[str]]:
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


def section_body(lines: list[str], name: str) -> list[str] | None:
    """Lines under the first heading called `name`, in any heading style, up to the next heading or the
    closing lines. None when there is no such heading."""
    body: list[str] | None = None
    for line in (l.strip() for l in lines):
        m = _REAL_HEADING.match(line)
        if body is None:
            body = [] if m and m["name"].casefold() == name.casefold() else None
        elif m or _HEADING.match(line) or _CLOSING_LINE.match(line):
            break
        else:
            body.append(line)
    return body


def normalize(text: str) -> str:
    """Drop a UTF-8 byte-order mark and turn CRLF (or lone CR) line ends into LF, as Docs exports use them."""
    return text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def parse_brief(text: str) -> Brief:
    lines = normalize(text).split("\n")
    email, rest = _split_email(lines)
    first = next((i for i, l in enumerate(email) if l.strip()), None)
    title = email[first].strip() if first is not None else ""
    sections, order = _sections(email[first + 1:] if first is not None else [])
    return Brief(title=title, email_lines=email, sections=sections, section_order=order, rest_lines=rest)
