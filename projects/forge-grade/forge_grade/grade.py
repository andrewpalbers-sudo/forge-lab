"""Grade the text of a daily Forge report, so a script and not the report's self-check decides.

FG1  Health arithmetic: `<m> merged (<b> build, <s> scout) of <o> opened` needs b + s = m and m <= o
FG2  Needs Andrew items: each `- ` line (other than `- none`) has an https:// URL and ends with
     ` : <reason>`, the reason having at least 4 words and not starting with `same`, `no change`
     or `round` as whole words
FG3  Self-check line: a line starting `Self-check: n/m` exists (one value only) with 0 < m and n <= m, and does not claim n = m
     while FG1 or FG2 FAILed (that case also sets self_check_disagrees)

SKIP never counts as a pass. The section names and line shapes below are a synthetic stand-in
for a Drive format Builders cannot read: change these constants if the real report differs.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

SECTIONS = ("Verdict", "Merged", "Sent back", "Needs Andrew", "Queue", "Health")
HEALTH_SECTION = "Health"
NEEDS_SECTION = "Needs Andrew"
ESCAPED = re.compile(r"\\([#\-\[\]_])")  # a Google Doc export writes \# \- \[ \] \_
HEALTH_RE = re.compile(r"(\d+) merged \((\d+) build, (\d+) scout\) of (\d+) opened")
ITEM_PREFIX = "- "
NONE_ITEM = "- none"
URL_RE = re.compile(r"https://\S")
REASON_SEP = " : "
MIN_REASON_WORDS = 4
BANNED_REASON_START = re.compile(r"(same|no change|round)\b", re.IGNORECASE)
WORD_RE = re.compile(r"\S*[A-Za-z0-9]\S*")  # a word is a token with a letter or digit
SELF_CHECK_RE = re.compile(r"^[-*>#_ ]*Self-check: (\d+) ?/ ?(\d+)(?!\d|\.\d)", re.IGNORECASE)  # starts its line, after any - * > # _ markers


@dataclass
class CheckResult:
    id: str
    status: str  # PASS, FAIL or SKIP
    detail: str


def unescape(text: str) -> str:
    return ESCAPED.sub(r"\1", text)


def collapse(line: str) -> str:
    """Whitespace runs become one space, so regexes stay linear on padded lines."""
    return " ".join(line.split())


def split_sections(text: str) -> tuple[dict[str, list[str]], set[str]]:
    """(section name -> body lines after its heading up to the next heading, names whose heading repeats)."""
    sections: dict[str, list[str]] = {}
    repeated: set[str] = set()
    current: list[str] | None = None
    for line in unescape(text).splitlines():
        name = collapse(line)
        if name in SECTIONS:
            if name in sections:
                repeated.add(name)
            current = sections.setdefault(name, [])
            continue
        if current is not None:
            current.append(line)
    return sections, repeated


def check_health(sections: dict[str, list[str]], repeated: set[str]) -> CheckResult:
    if HEALTH_SECTION in repeated:  # fail closed: which one is the report's?
        return CheckResult("FG1", "FAIL", f"the {HEALTH_SECTION} heading appears more than once")
    if HEALTH_SECTION not in sections:
        return CheckResult("FG1", "SKIP", f"no {HEALTH_SECTION} section")
    match = next((m for line in sections[HEALTH_SECTION] if (m := HEALTH_RE.search(collapse(line)))), None)
    if match is None:
        return CheckResult("FG1", "SKIP", "no '<m> merged (<b> build, <s> scout) of <o> opened' line")
    merged, build, scout, opened = (int(g) for g in match.groups())
    problems = []
    if build + scout != merged:
        problems.append(f"{build} build + {scout} scout = {build + scout}, not {merged}")
    if merged > opened:
        problems.append(f"{merged} merged is more than {opened} opened")
    return CheckResult("FG1", "FAIL" if problems else "PASS", "; ".join(problems) or match.group(0))


def reason_problem(line: str) -> str | None:
    """Why a Needs Andrew item line fails, or None when it passes."""
    if not URL_RE.search(line):
        return "no https:// URL"
    if REASON_SEP not in line:
        return f"no '{REASON_SEP.strip()} <reason>' ending"
    reason = line.rsplit(REASON_SEP, 1)[1].strip()
    if len(WORD_RE.findall(reason)) < MIN_REASON_WORDS:
        return f"reason has fewer than {MIN_REASON_WORDS} words"
    if BANNED_REASON_START.match(reason):
        return "reason starts with 'same', 'no change' or 'round'"
    return None


def check_needs_andrew(sections: dict[str, list[str]], repeated: set[str]) -> CheckResult:
    if NEEDS_SECTION in repeated:  # fail closed: line numbers and items would be ambiguous
        return CheckResult("FG2", "FAIL", f"the {NEEDS_SECTION} heading appears more than once")
    if NEEDS_SECTION not in sections:
        return CheckResult("FG2", "SKIP", f"no {NEEDS_SECTION} section")
    items = [(n, collapse(line)) for n, line in enumerate(sections[NEEDS_SECTION], 1)
             if collapse(line).startswith(ITEM_PREFIX)]
    checked = [(n, line) for n, line in items if line.lower() != NONE_ITEM]
    bad = [(n, p) for n, line in checked if (p := reason_problem(line))]
    if bad:
        return CheckResult("FG2", "FAIL", "lines " + ", ".join(f"{n} ({p})" for n, p in bad))
    return CheckResult("FG2", "PASS", f"{len(checked)} item(s) ok" if checked else "no items")


def check_self_check(text: str, fg1: CheckResult, fg2: CheckResult) -> tuple[CheckResult, bool]:
    """FG3 plus whether the self-check claims full marks while FG1 or FG2 failed."""
    claims = {m.groups() for line in unescape(text).splitlines() if (m := SELF_CHECK_RE.search(collapse(line)))}
    if not claims:
        return CheckResult("FG3", "FAIL", "no 'Self-check: n/m' line"), False
    if len(claims) > 1:
        return CheckResult("FG3", "FAIL", "several Self-check lines with different values"), False
    n, m = (int(g) for g in claims.pop())
    if m == 0 or n > m:
        return CheckResult("FG3", "FAIL", f"Self-check {n}/{m} is impossible"), False
    failed = [r.id for r in (fg1, fg2) if r.status == "FAIL"]
    if n == m and failed:
        return CheckResult("FG3", "FAIL", f"claims {n}/{m} but {', '.join(failed)} FAILed"), True
    return CheckResult("FG3", "PASS", f"{n}/{m}"), False


def grade(text: str) -> tuple[list[CheckResult], bool]:
    sections, repeated = split_sections(text)
    fg1, fg2 = check_health(sections, repeated), check_needs_andrew(sections, repeated)
    fg3, disagrees = check_self_check(text, fg1, fg2)
    return [fg1, fg2, fg3], disagrees


def to_dict(results: list[CheckResult], disagrees: bool) -> dict:
    return {"ok": not any(r.status == "FAIL" for r in results), "self_check_disagrees": disagrees,
            "skipped": [r.id for r in results if r.status == "SKIP"],  # SKIP is not a pass
            "checks": [asdict(r) for r in results]}
