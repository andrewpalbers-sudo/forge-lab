"""The mechanical checks. Each returns PASS, FAIL or SKIP (cannot be graded) with a reason.

B1  the Doc name (--doc-name) is "YYYY-MM-DD - Morning Brief - OK|FAILED", its date is the run date, and a
    "Status:" line, when present, says the same word; SKIP when no Doc name is given
B2  required sections appear in order: Today, Calendar, Markets, Workers
B3  the email-bound text is fewer than 450 words (tokens with a letter or digit)
B5  every market line has a source and a time, or says UNAVAILABLE
B6  no worker is marked FAILED before its first run date; SKIP when a FAILED worker has no known first run
B7  no drill outline in the email-bound text (it belongs after the end-of-email line)
B8  the email ends with the closing lines Self-check:, Read:, Friction: in that order
Then the brief's own "Self-check:" claim is compared with the graded results.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from .brief import Brief, parse_brief, section_body

SECTIONS = ("Today", "Calendar", "Markets", "Workers")
MAX_EMAIL_WORDS = 450
CLOSING = ("Self-check:", "Read:", "Friction:")
_TITLE = re.compile(r"^#*\s*Morning Brief\s*[-–—:]\s*(.+?)(?:\s*\([^()]*\))?\s*$", re.I)  # "(America/Los_Angeles)" note ignored
DOC_NAME = re.compile(r"^(?P<date>\d{4}-\d{2}-\d{2}) - Morning Brief - (?P<word>OK|FAILED)$")
_STATUS = re.compile(r"^\s*Status:\s*(?P<word>[A-Za-z]*)")  # empty word: a bare "Status:" line
_TIME = re.compile(r"\b\d{1,2}:\d{2}\b")
_SOURCE = re.compile(r"\bsource:\s*\S", re.I)
# "- Name: STATUS tail" or "Name (note): STATUS tail"; the bullet is optional
_WORKER = re.compile(r"^(?:[-*•]\s+)?(?P<name>[^:()]+?)\s*(?P<note>\([^()]*\))?\s*:\s*(?P<status>[A-Z][A-Z ]*[A-Z])\b(?P<tail>.*)$")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_FIRST_RUN = re.compile(
    r"\bfirst run:?\s+(?:(?P<today>today)\b|(?P<iso>\d{4}-\d{2}-\d{2})\b"
    r"|(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\.?,?\s+)?(?P<month>(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)\.?"
    r"\s+(?P<day>\d{1,2})\b(?:,?\s+(?P<year>\d{4})\b)?)", re.I)
_CLAIM = re.compile(r"Self-check:\s*(\d+)\s*/\s*(\d+)", re.I)
_CLAIMED_FAIL = re.compile(r"\b(B\d+)\s*(?::\s*)?FAIL", re.I)  # "B3 FAIL", "B3: FAILED"


@dataclass
class CheckResult:
    id: str
    status: str  # PASS | FAIL | SKIP
    detail: str


@dataclass
class Report:
    checks: list[CheckResult]
    self_check: dict = field(default_factory=dict)

    @property
    def failed(self) -> list[str]:
        return [c.id for c in self.checks if c.status == "FAIL"]

    @property
    def ok(self) -> bool:
        return not self.failed and self.self_check.get("agrees", True)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "checks": [asdict(c) for c in self.checks], "self_check": self.self_check}


def _bullets(lines: list[str]) -> list[str]:
    return [l.strip() for l in lines if re.match(r"^\s*[-*]\s+\S", l)]


def parse_date(text: str) -> date | None:
    text = text.strip().rstrip(".")
    for fmt in ("%Y-%m-%d", "%A, %B %d, %Y", "%B %d, %Y", "%a %b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def title_date(brief: Brief) -> date | None:
    m = _TITLE.match(brief.title)
    return parse_date(m.group(1)) if m else None


def status_word(brief: Brief) -> str | None:
    """The first word of the first "Status:" line anywhere in the Doc, or None when there is no such line."""
    for line in brief.email_lines + brief.rest_lines:
        m = _STATUS.match(line)
        if m:
            return m.group("word")
    return None


def check_doc_name(brief: Brief, doc_name: str | None, run_date: date | None) -> CheckResult:
    if doc_name is None:
        return CheckResult("B1", "SKIP", "no Doc name given (pass --doc-name)")
    m = DOC_NAME.fullmatch(doc_name)  # fullmatch: a trailing newline must not slip past $
    if not m:
        return CheckResult("B1", "FAIL", f"Doc name is not in the format 'YYYY-MM-DD - Morning Brief - OK|FAILED': {doc_name[:80]!r}")
    try:
        d = date.fromisoformat(m.group("date"))
    except ValueError:
        return CheckResult("B1", "FAIL", f"Doc name date is not a real date: {m.group('date')!r}")
    if run_date is None:
        return CheckResult("B1", "SKIP", "no run date to compare the Doc name with (give --run-date or date the title)")
    if d != run_date:
        return CheckResult("B1", "FAIL", f"Doc name date {d} is not the run date {run_date}")
    word, status = m.group("word"), status_word(brief)
    if status is not None and status != word:
        return CheckResult("B1", "FAIL", f"Doc name says {word} but the Status: line says {status or 'nothing'}")
    return CheckResult("B1", "PASS", f"Doc name dated {d}, {word}" + ("" if status is None else ", matches Status: line"))


def check_sections(brief: Brief) -> CheckResult:
    missing = [s for s in SECTIONS if s not in brief.section_order]
    if missing:
        return CheckResult("B2", "FAIL", f"missing sections: {', '.join(missing)}")
    found = [s for s in brief.section_order if s in SECTIONS]
    if found != list(SECTIONS):
        return CheckResult("B2", "FAIL", f"order is {' > '.join(found)}; expected {' > '.join(SECTIONS)}")
    return CheckResult("B2", "PASS", "sections in order")


def word_count(text: str) -> int:
    """Words are tokens with a letter or digit, so bullet and heading markers ("-", "##") don't count."""
    return sum(1 for t in re.findall(r"\S+", text) if re.search(r"\w", t) and not re.fullmatch(r"_+", t))


def check_length(brief: Brief) -> CheckResult:
    n = word_count(brief.email_text)
    status = "PASS" if n < MAX_EMAIL_WORDS else "FAIL"
    return CheckResult("B3", status, f"{n} email-bound words (limit: fewer than {MAX_EMAIL_WORDS})")


def check_markets(brief: Brief) -> CheckResult:
    lines = _bullets(brief.sections.get("Markets", []))
    if not lines:
        return CheckResult("B5", "SKIP", "no market lines")
    bad = [l for l in lines if "UNAVAILABLE" not in l and not (_SOURCE.search(l) and _TIME.search(l))]
    if bad:
        return CheckResult("B5", "FAIL", f"{len(bad)} market line(s) without source and time: {bad[0][:80]!r}")
    return CheckResult("B5", "PASS", f"{len(lines)} market lines sourced or UNAVAILABLE")


def _nearest_year(month: int, day: int, run_date: date) -> date:
    """The date closest to the run date, for "Sat Mar 6" with no year. ValueError when no such date exists."""
    options = []
    for year in (run_date.year - 1, run_date.year, run_date.year + 1):
        try:
            options.append(date(year, month, day))
        except ValueError:  # Feb 29 outside a leap year, or an impossible day
            continue
    if not options:
        raise ValueError(f"no such date: month {month}, day {day}")
    return min(options, key=lambda d: abs((d - run_date).days))


def first_run_in_text(text: str, run_date: date) -> date | None:
    """The date after "first run": ISO, "Sat Mar 6, 2027", "Sat Mar 6" or "today" (the run date).

    None when the text gives no date; ValueError for an impossible one such as 2026-13-45."""
    m = _FIRST_RUN.search(text)
    if not m:
        return None
    if m["today"]:
        return run_date
    if m["iso"]:
        return date.fromisoformat(m["iso"])
    month = _MONTHS.index(m["month"][:3].lower()) + 1
    if m["year"]:
        return date(int(m["year"]), month, int(m["day"]))
    return _nearest_year(month, int(m["day"]), run_date)


def check_workers(brief: Brief, run_date: date | None, first_runs: dict[str, date]) -> CheckResult:
    if run_date is None:
        return CheckResult("B6", "SKIP", "no run date (give --run-date or date the title)")
    lines = section_body(brief.email_lines, "Workers")
    if lines is None:
        return CheckResult("B6", "SKIP", "no WORKERS section found")
    known = {name.strip().casefold(): d for name, d in first_runs.items()}
    early, unreadable, unknown = [], [], []
    for line in lines:
        m = _WORKER.match(line)
        if not m:
            if re.search(r"\bFAILED\b|:\W*(?i:failed)\b", line):
                unknown.append(repr(line[:60]))  # a failure this parser can't read must not pass
            continue
        if not re.match(r"FAILED\b", m["status"]):
            continue
        name = m["name"].strip()
        try:
            start = known.get(name.casefold()) or first_run_in_text(f"{m['note'] or ''} {m['tail']}", run_date)
        except ValueError:
            unreadable.append(name)
            continue
        if start is None:
            unknown.append(name)
        elif start > run_date:
            early.append(f"{name} (first run {start})")
    problems = [f"marked FAILED before first run: {', '.join(early)}"] if early else []
    problems += [f"unreadable first run date for {', '.join(unreadable)}"] if unreadable else []
    no_date = f"FAILED with no first-run date (give --first-runs): {', '.join(unknown)}"
    if problems:
        return CheckResult("B6", "FAIL", "; ".join(problems + ([no_date] if unknown else [])))
    if unknown:
        return CheckResult("B6", "SKIP", no_date)
    return CheckResult("B6", "PASS", "no worker marked FAILED before its first run")


def check_drill(brief: Brief) -> CheckResult:
    hits = [h for h in brief.section_order if "drill" in h.lower()]
    hits += [l.strip() for l in brief.email_lines if re.match(r"^\s*(?:[-*]\s*)?drill outline\b", l, re.I)]
    if hits:
        return CheckResult("B7", "FAIL", f"drill outline in the email part: {hits[0]!r}")
    return CheckResult("B7", "PASS", "no drill outline in the email part")


def check_closing(brief: Brief) -> CheckResult:
    last = brief.closing_lines(len(CLOSING))
    if len(last) == len(CLOSING) and all(l.startswith(p) for l, p in zip(last, CLOSING)):
        return CheckResult("B8", "PASS", "closing lines present")
    return CheckResult("B8", "FAIL", f"email must end with {' / '.join(CLOSING)} lines; ends with {last!r}")


def parse_claim(brief: Brief) -> dict | None:
    line = next((l.strip() for l in brief.email_lines if l.strip().startswith("Self-check:")), None)
    if line is None:
        return None
    m = _CLAIM.search(line)
    if not m:
        return {"line": line, "passed": None, "total": None, "claimed_failures": []}
    passed, total = int(m.group(1)), int(m.group(2))
    return {"line": line, "passed": passed, "total": total, "claimed_failures": sorted({i.upper() for i in _CLAIMED_FAIL.findall(line[m.end():])})}


def compare_claim(claim: dict | None, checks: list[CheckResult]) -> dict:
    """Where the brief's own self-check line disagrees with the graded checks.

    It agrees only when every graded FAIL is named in the line (e.g. "8/9 (B3 FAIL)") and nothing
    it names is graded PASS. A bare "9/9" next to a graded FAIL is the case this exists to catch.
    """
    if claim is None or claim["passed"] is None:
        return {"claim": claim["line"] if claim else None, "agrees": False, "reason": "no readable 'Self-check: n/m' line"}
    failed = {c.id for c in checks if c.status == "FAIL"}
    passing = {c.id for c in checks if c.status == "PASS"}
    named = set(claim["claimed_failures"])
    missed = sorted(failed - named)
    wrong = sorted(named & passing)
    consistent = (claim["passed"] == claim["total"]) == (not named)  # "9/9 (B3 FAIL)" contradicts itself
    result = {"claim": claim["line"], "agrees": not missed and not wrong and consistent,
              "missed_failures": missed, "claimed_but_passing": wrong}
    if not consistent:
        result["reason"] = "the n/m count and the named failures contradict each other"
    return result


def grade(text: str, run_date: date | None = None, first_runs: dict[str, date] | None = None,
          doc_name: str | None = None) -> Report:
    brief = parse_brief(text)
    run_date = run_date or title_date(brief)
    checks = [
        check_doc_name(brief, doc_name, run_date),
        check_sections(brief),
        check_length(brief),
        check_markets(brief),
        check_workers(brief, run_date, first_runs or {}),
        check_drill(brief),
        check_closing(brief),
    ]
    return Report(checks, compare_claim(parse_claim(brief), checks))
