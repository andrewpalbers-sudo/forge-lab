"""Lint the plain text of a Command Center worker spec (RULES R14).

L1  words above the CHECKS heading: at most 450 (a word is a token with a letter or digit)
L2  5 to 9 checks under CHECKS, numbered 1..n, all sharing one letter prefix (W1, W2, ...)
L3  a COSTLY MISTAKE line that names at least one check ID, and only IDs that exist
L4  a SELF-CHECK section with at least one non-empty line in it
L5  no all-caps shouting words outside check IDs, section markers, code, known acronyms and status
    phrases; a line made only of capitalised words (a heading) is exempt except for EMPHASIS words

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
    "RAG", "SMS", "URL", "UTC", "GMT", "PT", "PST", "PDT", "ET", "EST", "EDT", "CT", "CST", "CDT",
    "MT", "MST", "MDT", "UK", "US", "USD", "OK", "CLI", "SQL", "FAQ",
    "PASS", "FAIL", "FAILED", "UNAVAILABLE",  # status words in self-check and report formats
    "README", "RULES", "GOALS",  # file and Command Center doc names
    "SPEC", "STATUS", "CHANGELOG",  # worker doc names
    "YYYY", "MM", "DD", "HH",  # date and time placeholders (YYYY-MM-DD, HH:MM)
    "DRYRUN",  # status word
    "ML", "CS",
})
STATUS_PHRASES = ("NOT STARTED",)  # multi-word status words; "NOT" alone is still shouting
# Emphasis that fails even on a heading-only line, e.g. a line "IMPORTANT" or "NEVER SEND MAIL".
EMPHASIS = frozenset({"NEVER", "MUST", "IMPORTANT", "ALWAYS", "CRITICAL", "DO", "NOT", "DON'T"})
REFERENCE_PREFIXES = frozenset({"R"})  # rule references like R14, never check IDs
CHECKS, SELF_CHECK, COSTLY = "CHECKS", "SELF-CHECK", "COSTLY MISTAKE"

# A section marker: optional '#'s and '**', the name, an optional "(note)", optional ':' or dash, then text.
_MARKER = re.compile(
    r"^\s*(?P<hashes>#{0,6})\s*(?P<bold>[*_]{0,2})\s*(?P<name>CHECKS|SELF[- ]CHECK|COSTLY MISTAKES?)\b"
    r"\s*[*_]{0,2}\s*(?:\([^)]*\))?\s*(?P<sep>:|[-–—]+)?\s*[*_]{0,2}\s*(?P<rest>.*)$",
    re.I,
)
_ID_TOKEN = r"(?P<prefix>[A-Z]{1,3})(?P<num>\d+)(?![^\W_])"
_CHECK_LINE = re.compile(r"^ ?(?:[-*]\s+|\d+[.)]\s+)?(?:\*\*|__)?" + _ID_TOKEN)
_ID = re.compile(r"(?<![\w])([A-Za-z]{1,3})(\d+)(?![\w])")
_HARD_HEADING = re.compile(r"^\s*(?:#.*|(?:\*\*|__)[^*_]+(?:\*\*|__):?)\s*$")
_LABEL = re.compile(r"^[A-Za-z][A-Za-z ]{0,40}:\s*$")
_CODE_SPAN = re.compile(r"`[^`]*`")
_TOKEN = re.compile(r"[\w'’‘]+(?:\.\w+)*")  # "TASK.md" stays one token
_SHOUT = re.compile(r"[^\W\d_]{2,}(?:['’][^\W\d_]+)?")
_MARKER_NAMES = re.compile(r"\b(?:SELF[- ]CHECK|COSTLY MISTAKES?|CHECKS)\b")
_STATUS_PHRASE = re.compile(r"\b(?:" + "|".join(re.escape(p) for p in STATUS_PHRASES) + r")\b")
_CAPS_WORD = r"[^\W\d_a-z][^\Wa-z]*(?:['’][^\Wa-z]+)?(?:[-/&][^\Wa-z]+)*"
# A heading: optional '#'s, bold and "2." numbering, one or more all-caps words, an optional
# trailing "(note)" in any case, and an optional colon.
_HEADING_ONLY = re.compile(
    r"^\s*#{0,6}\s*(?:[*_]{2})?\s*(?:\d+[.)]\s*)?" + _CAPS_WORD + r"(?:\s+" + _CAPS_WORD + r")*"
    r"\s*(?:[*_]{2})?\s*(?:\([^()]*\))?\s*:?\s*(?:[*_]{2})?\s*$"
)


@dataclass
class RuleResult:
    id: str
    status: str  # PASS | FAIL
    detail: str


@dataclass
class Marker:
    name: str  # CHECKS | SELF-CHECK | COSTLY MISTAKE
    line: int  # 0-based index
    strong: bool  # a '#' heading or written in capitals
    rest: str  # text after the marker on the same line


@dataclass
class Spec:
    lines: list[str]
    markers: list[Marker]

    def first(self, name: str) -> Marker | None:
        found = [m for m in self.markers if m.name == name]
        strong = [m for m in found if m.strong]
        return (strong or found or [None])[0]


def _squeeze(line: str) -> str:
    """Single spaces, none at the ends. The line patterns backtrack badly on long whitespace runs."""
    return " ".join(line.split())


def _marker(line: str, i: int) -> Marker | None:
    m = _MARKER.match(_squeeze(line))
    if not m:
        return None
    raw = m.group("name")
    name = CHECKS if raw.upper() == CHECKS else SELF_CHECK if raw.upper().startswith("SELF") else COSTLY
    rest = m.group("rest").strip()
    emphasised = bool(m.group("bold")) or raw.isupper()
    if rest and not m.group("sep") and not (name == COSTLY and emphasised):
        return None  # prose such as "Checks are run daily", not a marker
    if name == CHECKS and rest:
        return None
    return Marker(name, i, bool(m.group("hashes")) or raw.isupper(), rest)


def parse_spec(text: str) -> Spec:
    lines = text.splitlines()
    markers = [mk for i, line in enumerate(lines) if (mk := _marker(line, i))]
    return Spec(lines, markers)


def word_count(text: str) -> int:
    """Tokens with at least one letter or digit; Markdown markers like '-', '#', '**' are not words."""
    return sum(1 for tok in text.split() if re.search(r"[^\W_]", tok))


def _section(spec: Spec, start: Marker) -> list[str]:
    """Lines after a marker up to the next marker, '#' heading or bold-only line."""
    out = []
    marker_lines = {m.line for m in spec.markers}
    for i in range(start.line + 1, len(spec.lines)):
        if i in marker_lines or _HARD_HEADING.match(spec.lines[i]):
            break
        out.append(spec.lines[i])
    return out


def check_lines(spec: Spec) -> list[tuple[str, int]]:
    """(prefix, number) for each check line under CHECKS. Indented lines are continuations.

    A 'Label:' line ends the checks only when the next check-like line restarts the numbering
    (an example output), so a label between W3 and W4 doesn't cut the list short.
    """
    start = spec.first(CHECKS)
    if start is None:
        return []
    found: list[tuple[str, int]] = []
    after_label = False
    for line in _section(spec, start):
        if _LABEL.match(line):
            after_label = True
            continue
        m = _CHECK_LINE.match(line)
        if not m:
            continue
        item = (m.group("prefix"), int(m.group("num")))
        if after_label and found and item[1] <= found[-1][1]:
            break
        found.append(item)
    return found


def check_words(spec: Spec) -> RuleResult:
    start = spec.first(CHECKS)
    if start is None:
        return RuleResult("L1", "FAIL", "no CHECKS heading, so the words above it can't be counted")
    n = word_count("\n".join(spec.lines[: start.line]))
    status = "PASS" if n <= MAX_WORDS_ABOVE_CHECKS else "FAIL"
    return RuleResult("L1", status, f"{n} words above CHECKS (max {MAX_WORDS_ABOVE_CHECKS})")


def check_numbering(spec: Spec) -> RuleResult:
    if spec.first(CHECKS) is None:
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


def _costly_text(spec: Spec) -> list[str]:
    """Text of every COSTLY MISTAKE marker: its own line, or the section under it when used as a heading."""
    return [m.rest or "\n".join(_section(spec, m)) for m in spec.markers if m.name == COSTLY]


def check_costly_mistake(spec: Spec) -> RuleResult:
    texts = _costly_text(spec)
    if not texts:
        return RuleResult("L3", "FAIL", "no COSTLY MISTAKE line")
    checks = check_lines(spec)
    existing = {f"{p}{n}" for p, n in checks}
    prefixes = {p for p, _ in checks}
    named = [f"{p.upper()}{n}" for t in texts for p, n in _ID.findall(t)]
    # Rule references (R14) are not check names, unless the checks themselves use that prefix.
    ours = [i for i in named if re.match(r"[A-Z]+", i).group() not in REFERENCE_PREFIXES - prefixes]
    if not ours:
        return RuleResult("L3", "FAIL", "COSTLY MISTAKE names no check ID")
    unknown = list(dict.fromkeys(i for i in ours if i not in existing))
    if unknown:
        return RuleResult("L3", "FAIL", f"COSTLY MISTAKE names IDs that aren't checks: {', '.join(unknown)}")
    return RuleResult("L3", "PASS", f"COSTLY MISTAKE names {', '.join(dict.fromkeys(ours))}")


def check_self_check(spec: Spec) -> RuleResult:
    start = spec.first(SELF_CHECK)
    if start is None:
        return RuleResult("L4", "FAIL", "no SELF-CHECK section")
    if start.rest or any(line.strip() for line in _section(spec, start)):
        return RuleResult("L4", "PASS", "SELF-CHECK section present")
    return RuleResult("L4", "FAIL", "SELF-CHECK section is empty")


def _is_shouting(token: str, ok: frozenset[str]) -> bool:
    token = token.strip("_'’‘")
    if not _SHOUT.fullmatch(token) or token != token.upper():
        return False  # IDs (W1), identifiers (FOO_BAR), mixed case and single letters
    return re.split(r"['’]", token)[0] not in ok


def _fenced_lines(lines: list[str]) -> set[int]:
    """Indexes of lines inside closed ``` or ~~~ fences (a fence left open hides nothing)."""
    fences = [i for i, line in enumerate(lines) if line.lstrip().startswith(("```", "~~~"))]
    inside: set[int] = set()
    for open_, close in zip(fences[0::2], fences[1::2]):
        inside.update(range(open_, close + 1))
    return inside


def shouting_words(spec: Spec, allow: frozenset[str] = frozenset()) -> list[tuple[int, str]]:
    """(line number, word) for each all-caps word outside IDs, markers, code and allowed acronyms."""
    ok = ACRONYMS | {a.upper() for a in allow}
    hits = []
    code = _fenced_lines(spec.lines)
    for i, line in enumerate(spec.lines, start=1):
        if i - 1 in code:
            continue
        text = _STATUS_PHRASE.sub(" ", _MARKER_NAMES.sub(" ", _CODE_SPAN.sub(" ", line)))
        words = [t.strip("_'’‘") for t in _TOKEN.findall(text) if _is_shouting(t, ok)]
        if _HEADING_ONLY.match(_squeeze(line)):
            words = [w for w in words if w.replace("’", "'") in EMPHASIS]  # section names are fine; emphasis is not
        hits += [(i, w) for w in words]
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
