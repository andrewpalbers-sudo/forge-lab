"""Lint the plain text of a Command Center worker spec (RULES R14).

L1  words above the CHECKS heading: at most 450 (a word is a token with a letter or digit)
L2  5 to 9 checks under CHECKS, numbered 1..n, all sharing one letter prefix (W1, W2, ...)
L3  a COSTLY MISTAKE line that names at least one check ID, and only IDs that exist
L4  a SELF-CHECK section with at least one non-empty line under it
L5  no all-caps shouting words outside check IDs, section markers, code spans and known acronyms

The text format (headings, check-line shape) is a synthetic stand-in: change the constants below
if the real specs differ.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

MAX_WORDS_ABOVE_CHECKS = 450
MIN_CHECKS, MAX_CHECKS = 5, 9
ACRONYMS = frozenset({
    "AI", "API", "AM", "PM", "CSV", "HTML", "ID", "IDS", "JSON", "LLM", "MCP", "PDF", "PR",
    "RAG", "SMS", "URL", "UTC", "PT", "PST", "ET", "UK", "US", "USD", "OK", "CLI", "SQL",
    "PASS", "FAIL", "FAILED", "UNAVAILABLE",  # status words in self-check and report formats
})

_HEADING = re.compile(r"^\s*#{0,6}\s*(?P<name>[A-Za-z][A-Za-z -]*?)\s*:?\s*$")
_CHECK_LINE = re.compile(r"^\s*(?:[-*]\s+|\d+[.)]\s+)?\**(?P<prefix>[A-Z]{1,3})(?P<num>\d+)\b\**\s*[:.)\-–—]?\s")
_COSTLY = re.compile(r"^\s*[#*\->\s]*COSTLY MISTAKE\b\**\s*:?(?P<rest>.*)$", re.I)
_ID = re.compile(r"\b[A-Z]{1,3}\d+\b")
_CODE_SPAN = re.compile(r"`[^`]*`")
_CAPS_WORD = re.compile(r"(?<![A-Za-z0-9_])[A-Z][A-Z'’]*[A-Z](?![a-z0-9_])")


@dataclass
class RuleResult:
    id: str
    status: str  # PASS | FAIL
    detail: str


@dataclass
class Spec:
    lines: list[str]
    checks_at: int | None  # index of the CHECKS heading line
    self_check_at: int | None  # index of the SELF-CHECK heading line


def _heading_name(line: str) -> str | None:
    m = _HEADING.match(line)
    return m.group("name").strip().upper() if m else None


def parse_spec(text: str) -> Spec:
    lines = text.splitlines()
    checks_at = self_check_at = None
    for i, line in enumerate(lines):
        name = _heading_name(line)
        if name == "CHECKS" and checks_at is None:
            checks_at = i
        elif name in ("SELF-CHECK", "SELF CHECK") and self_check_at is None:
            self_check_at = i
    return Spec(lines, checks_at, self_check_at)


def word_count(text: str) -> int:
    """Tokens with at least one letter or digit; Markdown markers like '-', '#', '**' are not words."""
    return sum(1 for tok in text.split() if re.search(r"[^\W_]", tok))


def _is_section_end(line: str) -> bool:
    return line.lstrip().startswith("#") or _heading_name(line) in ("SELF-CHECK", "SELF CHECK") or bool(_COSTLY.match(line))


def check_lines(spec: Spec) -> list[tuple[str, int]]:
    """(prefix, number) for each check line under the CHECKS heading, up to the next section."""
    if spec.checks_at is None:
        return []
    found = []
    for line in spec.lines[spec.checks_at + 1:]:
        if _is_section_end(line):
            break
        m = _CHECK_LINE.match(line)
        if m:
            found.append((m.group("prefix"), int(m.group("num"))))
    return found


def check_words(spec: Spec) -> RuleResult:
    if spec.checks_at is None:
        return RuleResult("L1", "FAIL", "no CHECKS heading, so the words above it can't be counted")
    n = word_count("\n".join(spec.lines[: spec.checks_at]))
    status = "PASS" if n <= MAX_WORDS_ABOVE_CHECKS else "FAIL"
    return RuleResult("L1", status, f"{n} words above CHECKS (max {MAX_WORDS_ABOVE_CHECKS})")


def check_numbering(spec: Spec) -> RuleResult:
    if spec.checks_at is None:
        return RuleResult("L2", "FAIL", "no CHECKS heading")
    checks = check_lines(spec)
    problems = []
    if not MIN_CHECKS <= len(checks) <= MAX_CHECKS:
        problems.append(f"{len(checks)} checks (need {MIN_CHECKS} to {MAX_CHECKS})")
    prefixes = sorted({p for p, _ in checks})
    if len(prefixes) > 1:
        problems.append(f"mixed prefixes {', '.join(prefixes)}")
    numbers = [n for _, n in checks]
    if checks and numbers != list(range(1, len(checks) + 1)):
        problems.append(f"numbered {numbers}, expected 1..{len(checks)} in order")
    if problems:
        return RuleResult("L2", "FAIL", "; ".join(problems))
    return RuleResult("L2", "PASS", f"{len(checks)} checks {prefixes[0]}1..{prefixes[0]}{len(checks)}")


def check_costly_mistake(spec: Spec) -> RuleResult:
    lines = [m.group("rest") for m in map(_COSTLY.match, spec.lines) if m]
    if not lines:
        return RuleResult("L3", "FAIL", "no COSTLY MISTAKE line")
    existing = {f"{p}{n}" for p, n in check_lines(spec)}
    named = [i for rest in lines for i in _ID.findall(rest)]
    if not named:
        return RuleResult("L3", "FAIL", "COSTLY MISTAKE line names no check ID")
    unknown = sorted(set(named) - existing, key=named.index)
    if unknown:
        return RuleResult("L3", "FAIL", f"COSTLY MISTAKE names IDs that aren't checks: {', '.join(unknown)}")
    return RuleResult("L3", "PASS", f"COSTLY MISTAKE names {', '.join(dict.fromkeys(named))}")


def check_self_check(spec: Spec) -> RuleResult:
    if spec.self_check_at is None:
        return RuleResult("L4", "FAIL", "no SELF-CHECK section")
    for line in spec.lines[spec.self_check_at + 1:]:
        if line.lstrip().startswith("#") or _COSTLY.match(line) or _heading_name(line) == "CHECKS":
            break
        if line.strip():
            return RuleResult("L4", "PASS", "SELF-CHECK section present")
    return RuleResult("L4", "FAIL", "SELF-CHECK section is empty")


_MARKER_NAMES = re.compile(r"\b(?:SELF-CHECK|COSTLY MISTAKE|CHECKS)\b")


def _strip_markers(line: str) -> str:
    """Drop section markers and references to them so their capitals aren't counted as shouting."""
    return _MARKER_NAMES.sub(" ", line)


def shouting_words(spec: Spec, allow: frozenset[str] = frozenset()) -> list[tuple[int, str]]:
    """(line number, word) for each all-caps word that isn't an ID, marker, code span or allowed acronym."""
    ok = ACRONYMS | {a.upper() for a in allow}
    hits = []
    for i, line in enumerate(spec.lines, start=1):
        text = _CODE_SPAN.sub(" ", _strip_markers(line))
        for word in _CAPS_WORD.findall(text):
            if word.replace("’", "'").split("'")[0] not in ok:
                hits.append((i, word))
    return hits


def check_shouting(spec: Spec, allow: frozenset[str] = frozenset()) -> RuleResult:
    hits = shouting_words(spec, allow)
    if not hits:
        return RuleResult("L5", "PASS", "no all-caps shouting words")
    shown = ", ".join(f"{w} (line {n})" for n, w in hits[:8])
    more = f" and {len(hits) - 8} more" if len(hits) > 8 else ""
    return RuleResult("L5", "FAIL", f"all-caps words: {shown}{more}")


def lint(text: str, allow: frozenset[str] = frozenset()) -> list[RuleResult]:
    spec = parse_spec(text)
    return [
        check_words(spec),
        check_numbering(spec),
        check_costly_mistake(spec),
        check_self_check(spec),
        check_shouting(spec, allow),
    ]


def to_dict(results: list[RuleResult]) -> dict:
    return {"ok": all(r.status == "PASS" for r in results), "rules": [asdict(r) for r in results]}
