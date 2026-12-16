"""Which lines of a brief went into the email, so B3 and B7 grade the email and not the whole Doc."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .brief import Brief, normalize

CLOSING = ("Self-check:", "Read:", "Friction:")  # the Doc's last lines, never email text
DOC_ONLY_LABELS = ("DRILL ANSWER OUTLINE", "Model answer outline", "RUN NOTES")

# Both are matched on a line with single spaces. A label counts anywhere in a line when spelled as above, and at
# the start of a line in any case; "Run notes" not in capitals also needs a ":", "(" or the line's end after it,
# because an ordinary sentence can start with those words.
_LABEL = re.compile(r"\b(?:" + "|".join(DOC_ONLY_LABELS) + r")\b")
_LABEL_START = re.compile(
    r"(?:[-*•] |#{1,6} )?(?:\d+[.)] ?)?\**"
    r"(?:(?i:drill answer outline|model answer outline)|RUN NOTES|(?i:run notes)(?=\** ?(?:[:(]|$)))\b")


@dataclass(frozen=True)
class EmailText:
    lines: list[str]
    proxy: bool = False  # True when this is the Doc minus its Doc-only text, not the real email

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def _squeeze(line: str) -> str:
    return " ".join(line.split())


def starts_doc_only(line: str) -> bool:
    return bool(_LABEL_START.match(_squeeze(line)))


def has_doc_only_label(line: str) -> bool:
    return starts_doc_only(line) or bool(_LABEL.search(_squeeze(line)))


def _is_numbered_heading(line: str, sections: tuple[str, ...]) -> bool:
    """"6. MARKETS (as of 07:05 PT)": a known section in any case, or any name in capitals. A numbered
    point inside an answer outline ("1. Overlap repeats text") is not a heading."""
    m = re.fullmatch(r"(?:#{1,6} )?\d+[.)] ?(?P<name>[^():]+?) ?(?:\([^()]*\))? ?:?", _squeeze(line))
    return bool(m) and (m["name"].upper() in sections or re.fullmatch(r"[A-Z][A-Z &/'-]+", m["name"]) is not None)


def _without_closing(lines: list[str]) -> list[str]:
    """Drop the last line starting with each closing label; an earlier "Read: ..." is ordinary text."""
    drop = {max((i for i, l in enumerate(lines) if l.strip().startswith(p)), default=-1) for p in CLOSING}
    return [l for i, l in enumerate(lines) if i not in drop]


def _without_doc_only(lines: list[str], sections: tuple[str, ...]) -> list[str]:
    kept: list[str] = []
    skipping = False
    for line in lines:
        if starts_doc_only(line):
            skipping = True
        elif _is_numbered_heading(line, sections):
            skipping = False
        if not skipping:
            kept.append(line)
    return kept


def find_email_text(brief: Brief, email: str | None, doc_proxy: bool, sections: tuple[str, ...]) -> EmailText | None:
    """The email's own text if given, else the Doc above its end-of-email line, else (only with doc_proxy)
    the Doc minus its Doc-only text, else None. None too when the text found is blank."""
    if email is not None:
        found = EmailText(_without_closing(normalize(email).split("\n")))
    elif brief.has_email_end:
        found = EmailText(_without_closing(brief.email_lines))
    elif doc_proxy:
        found = EmailText(_without_doc_only(_without_closing(brief.email_lines), sections), proxy=True)
    else:
        return None
    return found if found.text.strip() else None
