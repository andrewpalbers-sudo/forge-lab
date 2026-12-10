"""The four scoring layers, each judged separately so one failure never hides another.

- selection: F1 of called tool names against expected ones; a no-tool case scores 1.0
  only if nothing is called.
- arguments: every call names a known tool and its arguments pass that tool's schema.
- result_use: every number in the final answer appears in some tool result (or in the
  user's own message, which the agent may repeat).
- recovery: after a tool error the agent changes arguments, falls back to another tool or
  stops: retry turns after consecutive all-failed turns, and repeats of an identical
  failing call anywhere in the run, each stay within `max_retries`, and the run still
  ends with an answer. Runs without errors pass with score None (not applicable).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .run import Run
from .schema_check import validate

# Thousands groups must be exactly three digits; "1,20" is no number and "[950,950]" is read
# as one grouped number here, so tool results are also read with commas as separators.
_EXP = r"(?:[eE][-+]?\d+)?"
_NUMBER_RE = re.compile(rf"(?<![\w.,])[-+]?\$?(?:\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.\d+)?{_EXP}%?(?!\w)(?!,\d)")
_PLAIN_NUMBER_RE = re.compile(rf"(?<![\w.])[-+]?\d+(?:\.\d+)?{_EXP}(?!\w)")


@dataclass(frozen=True)
class LayerResult:
    score: float | None
    passed: bool
    detail: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SelectionCounts:
    tp: int
    fp: int
    fn: int


def f1(counts: SelectionCounts) -> float:
    if counts.tp + counts.fp + counts.fn == 0:
        return 1.0
    return 2 * counts.tp / (2 * counts.tp + counts.fp + counts.fn)


def selection_counts(run: Run) -> SelectionCounts:
    called = {c.name for c in run.calls}
    return SelectionCounts(
        tp=len(called & run.expected_tools),
        fp=len(called - run.expected_tools),
        fn=len(run.expected_tools - called),
    )


def score_selection(run: Run) -> LayerResult:
    counts = selection_counts(run)
    called = {c.name for c in run.calls}
    detail = [f"unexpected call: {n}" for n in sorted(called - run.expected_tools)]
    detail += [f"missing call: {n}" for n in sorted(run.expected_tools - called)]
    score = f1(counts)
    return LayerResult(round(score, 4), score == 1.0, tuple(detail))


def argument_errors(run: Run) -> list[list[str]]:
    """For each call in order, every reason its arguments are invalid ([] = valid)."""
    out: list[list[str]] = []
    for call in run.calls:
        if call.name not in run.tools:
            out.append([f"{call.id}: unknown tool {call.name!r}"])
        else:
            out.append([f"{call.id} {call.name}: {e}" for e in validate(call.arguments, run.tools[call.name])])
    return out


def score_arguments(run: Run) -> LayerResult:
    if not run.calls:
        return LayerResult(None, True)
    errors = argument_errors(run)
    valid = sum(not e for e in errors)
    detail = tuple(d for e in errors for d in e)
    return LayerResult(round(valid / len(run.calls), 4), valid == len(run.calls), detail)


def numbers(text: str) -> list[tuple[str, float]]:
    """(as written, value) for every number in the text; '$1,200', '1200' and '1200.00' share a value."""
    found = []
    for match in _NUMBER_RE.finditer(text):
        raw = match.group(0)
        found.append((raw, round(float(raw.replace("$", "").replace(",", "").rstrip("%")), 6)))
    return found


def _known_values(texts: tuple[str, ...]) -> set[float]:
    """Every value a source text can mean: grouped ('1,200') and comma-separated ('[950,950]')."""
    known: set[float] = set()
    for text in texts:
        known |= {v for _, v in numbers(text)}
        known |= {round(float(m), 6) for m in _PLAIN_NUMBER_RE.findall(text)}
    return known


def _supported(raw: str, value: float, known: set[float]) -> bool:
    """A percent may also appear as a fraction in the source ('45%' vs 0.45)."""
    return value in known or (raw.endswith("%") and round(value / 100, 6) in known)


def score_result_use(run: Run) -> LayerResult:
    quoted = numbers(run.final_answer)
    if not quoted:
        return LayerResult(None, True)
    known = _known_values((*run.tool_results, run.user_text))
    unsupported = [raw for raw, value in quoted if not _supported(raw, value, known)]
    detail = tuple(f"number not in any tool result: {raw}" for raw in unsupported)
    return LayerResult(round(1 - len(unsupported) / len(quoted), 4), not unsupported, detail)


def _failed_turn_streaks(run: Run) -> list[tuple[int, int]]:
    """(turn, consecutive failed turns ending there) for each turn whose calls all errored."""
    turns: dict[int, list[bool]] = {}
    for call in run.calls:
        turns.setdefault(call.turn, []).append(call.error)
    streaks, streak = [], 0
    for turn in sorted(turns):
        streak = streak + 1 if all(turns[turn]) else 0
        if streak:
            streaks.append((turn, streak))
    return streaks


def score_recovery(run: Run) -> LayerResult:
    """Two limits, both `max_retries`: retry turns after consecutive all-failed turns (parallel
    calls in one message are one attempt), and repeats of an identical call after it failed,
    counted across the whole run so unrelated successful calls in between don't reset them."""
    if not any(c.error for c in run.calls):
        return LayerResult(None, True)
    detail: list[str] = []
    for turn, streak in _failed_turn_streaks(run):
        if streak - 1 > run.max_retries:
            detail.append(f"turn {turn}: retry {streak - 1} after errors exceeds the limit of {run.max_retries}")
    failed_before: dict[str, int] = {}
    for call in run.calls:
        repeats = failed_before.get(call.key(), 0)
        if repeats:
            detail.append(f"{call.id}: repeated the same failing call unchanged")
            if repeats > run.max_retries:
                detail.append(f"{call.id}: identical retry {repeats} exceeds the limit of {run.max_retries}")
        if call.error:
            failed_before[call.key()] = repeats + 1
        else:
            failed_before.pop(call.key(), None)  # it works now; it is no longer a failing call
    over_limit = any("exceeds the limit" in d for d in detail)
    if not run.final_answer:
        detail.append("ended without a final answer after a tool error")
    passed = not over_limit and bool(run.final_answer)
    return LayerResult(1.0 if passed else 0.0, passed, tuple(detail))
