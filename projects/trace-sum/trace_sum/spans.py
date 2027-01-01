"""Read spans from JSONL and summarize them per name.

A span is one JSON object per non-blank line:
    {"trace_id": "t1", "span_id": "s1", "name": "search", "start_ms": 0, "end_ms": 120, "status": "ok"}
Anything ambiguous is an error (exit 2), never a guess.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from fractions import Fraction

STATUSES = ("ok", "error")
ID_FIELDS = ("trace_id", "span_id")
TIME_FIELDS = ("start_ms", "end_ms")
# |ms| <= 10**15 (about 31,000 years) keeps every median, including an x.5 one, exact as a JSON float
MAX_ABS_MS = 10**15
SURROGATE = re.compile(r"[\ud800-\udfff]")


class SpanError(ValueError):
    """Bad input; the CLI prints it and exits 2."""

    def __init__(self, line: int | None, message: str) -> None:
        super().__init__(f"line {line}: {message}" if line is not None else message)


@dataclass(frozen=True)
class Span:
    line: int
    trace_id: str
    span_id: str
    name: str
    start_ms: int
    end_ms: int
    status: str

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass(frozen=True)
class NameStats:
    name: str
    calls: int
    errors: int
    median_ms: Fraction
    max_ms: int

    @property
    def error_rate(self) -> Fraction:
        return Fraction(self.errors, self.calls)


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    seen: set[str] = set()
    for key, _ in pairs:  # linear: a line with many keys must not hang
        if key in seen:
            raise ValueError(f"duplicate key {key!r}")
        seen.add(key)
    return dict(pairs)


def _no_constants(name: str) -> object:
    raise ValueError(f"{name} is not valid JSON")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def parse_span(raw: str, line: int) -> Span:
    """One span from one line of text, or SpanError naming the line."""
    try:
        obj = json.loads(raw, object_pairs_hook=_no_duplicate_keys, parse_constant=_no_constants)
    except ValueError as e:  # JSONDecodeError, duplicate keys, NaN and Infinity
        raise SpanError(line, f"invalid JSON ({e})") from None
    except RecursionError:
        raise SpanError(line, "invalid JSON (nested too deeply)") from None
    if not isinstance(obj, dict):
        raise SpanError(line, f"expected a JSON object, got {type(obj).__name__}")
    for key in (*ID_FIELDS, "name", "status"):
        if key not in obj:
            raise SpanError(line, f"missing field {key!r}")
        if not isinstance(obj[key], str):
            raise SpanError(line, f"{key!r} must be a string")
        if SURROGATE.search(obj[key]):
            raise SpanError(line, f"{key!r} holds an unpaired surrogate (not valid text)")
    for key in ID_FIELDS + ("name",):
        if not obj[key].strip():
            raise SpanError(line, f"{key!r} must not be empty")
    for key in TIME_FIELDS:
        if key not in obj:
            raise SpanError(line, f"missing field {key!r}")
        if not _is_int(obj[key]):
            raise SpanError(line, f"{key!r} must be an integer")
        if abs(obj[key]) > MAX_ABS_MS:
            raise SpanError(line, f"{key!r} must be between -{MAX_ABS_MS} and {MAX_ABS_MS}")
    if obj["end_ms"] < obj["start_ms"]:
        raise SpanError(line, "end_ms is before start_ms")
    if obj["status"] not in STATUSES:
        raise SpanError(line, f"status must be exactly 'ok' or 'error', got {obj['status']!r}")
    return Span(line, obj["trace_id"], obj["span_id"], obj["name"], obj["start_ms"], obj["end_ms"], obj["status"])


def read_spans(text: str) -> list[Span]:
    """Spans from JSONL text. Blank lines are skipped; a file with no spans is an error."""
    spans: list[Span] = []
    seen: dict[tuple[str, str], int] = {}
    # split on "\n" only: str.splitlines would also split on U+2028, which JSON allows inside a string
    for n, raw in enumerate(text.split("\n"), 1):
        if not raw.strip():
            continue
        span = parse_span(raw, n)
        key = (span.trace_id, span.span_id)
        if key in seen:
            raise SpanError(n, f"duplicate span_id {span.span_id!r} in trace {span.trace_id!r} (first on line {seen[key]})")
        seen[key] = n
        spans.append(span)
    if not spans:
        raise SpanError(None, "no spans in file")
    return spans


def median(values: list[int]) -> Fraction:
    """Exact median: the middle value, or the mean of the two middle values for an even count."""
    s = sorted(values)
    mid = len(s) // 2
    return Fraction(s[mid]) if len(s) % 2 else Fraction(s[mid - 1] + s[mid], 2)


def summarize(spans: list[Span]) -> list[NameStats]:
    """Per-name stats, sorted by name."""
    by_name: dict[str, list[Span]] = {}
    for s in spans:
        by_name.setdefault(s.name, []).append(s)
    return [
        NameStats(
            name=name,
            calls=len(group),
            errors=sum(s.status == "error" for s in group),
            median_ms=median([s.duration_ms for s in group]),
            max_ms=max(s.duration_ms for s in group),
        )
        for name, group in sorted(by_name.items())
    ]


def slowest(spans: list[Span], n: int) -> list[Span]:
    """The n longest spans, longest first; ties by span_id, then trace_id, ascending."""
    return sorted(spans, key=lambda s: (-s.duration_ms, s.span_id, s.trace_id))[:n]


def over_limit(stats: list[NameStats], limit: Fraction) -> list[str]:
    """Names whose exact error rate is strictly greater than limit."""
    return [s.name for s in stats if s.error_rate > limit]


def rounded(value: Fraction, places: int) -> str:
    """A non-negative value as text, rounded half up to `places` decimals, exactly (no float error)."""
    if value < 0:
        raise ValueError("rounded() takes a non-negative value")
    scale = 10**places
    q = math.floor(value * scale + Fraction(1, 2))
    return f"{q // scale}.{q % scale:0{places}d}"
