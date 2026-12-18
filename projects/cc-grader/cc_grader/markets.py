"""B5: every market line names a source and a time, in the shapes real briefs use.

A line passes with "source: NAME, 07:05 PT", with a parenthetical "(NAME, 7:51 AM PT)", or under a lead-in line
"Source: NAME, updated Wed Mar 3 6:39 AM PST". A line or paragraph saying UNAVAILABLE passes when it gives a reason.
"""
from __future__ import annotations

import re

_TIME = re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)")  # "7:51AM" too
_SOURCE = re.compile(r"\bsources?:", re.I)
_PAREN = re.compile(r"\(([^()]*)\)")
_LEAD_IN = re.compile(r"(?:[-*•] )?sources?:", re.I)
_NOT_A_NAME = re.compile(r"(?:as of|updated|at)\b|.*%", re.I)  # "(as of Mar 3, 7:51 AM)", "(up 0.3%, 7:51 AM)"
_BULLET = re.compile(r"[-*•] ")
# "Markets closed higher" reports prices; "Markets closed (holiday)" does not
_CLOSED = re.compile(r"(?:[-*•] )?(?:(?:the|us|u\.s\.|stock) )*markets (?:are |were )?closed\b"
                     r"(?! (?:higher|lower|up|down|mixed|flat|little|near|at)\b)", re.I)
# A price, a percentage or a number after a label; not a time, a date or a year
_FIGURE = re.compile(r"\d\.\d|\d ?%|\d,\d{3}|(?:: [-+]?\$?|\$ ?)\d+(?![\d:/-])|\b(?!(?:19|20)\d\d\b)\d{4,}\b")
# "Silver: 31" or "Silver at 31.10"; not "6:39" or "UNAVAILABLE: 3 tries failed"
_QUOTED_FIGURE = re.compile(r"(?<!UNAVAILABLE)(?:: |(?<!\d):)[-+]?\$?\d+(?![\d:/-])|\d\.\d|\d ?%|\d,\d{3}")
_UNAVAILABLE = re.compile(r"\bUNAVAILABLE\b")
_NO_REASON = {"today", "now", "currently", "yet", "source", "sources"}
_CAUSE = re.compile(r"\b(?:because|since|so|after|due to)\b", re.I)


def _is_name(text: str) -> bool:
    return bool(re.search(r"[^\W\d_]", text)) and not _NOT_A_NAME.match(text.strip())


def has_source_and_time(line: str) -> bool:
    label = _SOURCE.search(line)
    if label:
        name, *rest = _TIME.split(line[label.end():], maxsplit=1)
        if rest and _is_name(name):
            return True
    parts = (text.partition(",") for text in _PAREN.findall(line))
    return any(_is_name(name) and _TIME.search(rest) for name, _, rest in parts)


def _quotes_figure(line: str) -> bool:
    """A figure outside parentheses, where a reason such as "(error: 503)" may hold numbers of its own."""
    return bool(_QUOTED_FIGURE.search(_PAREN.sub("", line)))


def _paragraphs(lines: list[str]) -> list[list[str]]:
    """Runs of non-blank lines; a bullet starts a new one."""
    out: list[list[str]] = [[]]
    for line in lines:
        if not line or _BULLET.match(line):
            out.append([])
        if line:
            out[-1].append(line)
    return [p for p in out if p]


def _gives_reason(paragraph: list[str], i: int) -> bool:
    """Whether line i, with the plain text lines after it, says why the data is UNAVAILABLE."""
    before, after = _UNAVAILABLE.split(paragraph[i], maxsplit=1)
    more = [l for l in paragraph[i + 1:] if not _FIGURE.search(l) and not _UNAVAILABLE.search(l)]
    words = re.findall(r"[^\W\d_]{3,}", " ".join([after, *more]).lower())
    return any(w not in _NO_REASON for w in words) or bool(_CAUSE.search(before))


def _unavailable_ok(paragraph: list[str], i: int) -> bool:
    """Line i says UNAVAILABLE with a reason and quotes no other item's figure, or it quotes no figure and
    belongs to a paragraph that says so."""
    if _UNAVAILABLE.search(paragraph[i]):
        return _gives_reason(paragraph, i) and not _quotes_figure(paragraph[i])
    return not _FIGURE.search(paragraph[i]) and any(
        _UNAVAILABLE.search(l) and _gives_reason(paragraph, j) for j, l in enumerate(paragraph))


def grade_market_lines(section: list[str]) -> tuple[str, str]:
    """(status, detail) for the body of the MARKETS section."""
    paragraphs = _paragraphs([" ".join(l.replace("**", "").split()) for l in section])
    closed = any(_CLOSED.match(l) for p in paragraphs for l in p)
    covered = False  # a lead-in "Source:" line with a time covers the lines below it, up to the next lead-in
    good, bad = 0, []
    for paragraph in paragraphs:
        for i, line in enumerate(paragraph):
            own = has_source_and_time(line)
            if _LEAD_IN.match(line):
                covered = own
                good += own and _quotes_figure(line)
                if not own and not closed:
                    bad.append(line)
            elif own or covered or _unavailable_ok(paragraph, i):
                good += 1
            elif not closed or _FIGURE.search(line):  # a closed market needs no source unless a figure is quoted
                bad.append(line)
    if bad:
        return "FAIL", f"{len(bad)} market line(s) without source and time: {bad[0][:80]!r}"
    if closed:
        return "SKIP", "markets closed"
    if not good:
        return "SKIP", "no market lines in the MARKETS section"
    return "PASS", f"{good} market lines sourced or UNAVAILABLE"
