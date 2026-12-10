"""The four scoring layers, each judged separately so one failure never hides another.

- selection: F1 of called tool names against expected ones; a no-tool case scores 1.0
  only if nothing is called.
- arguments: every call names a known tool and its arguments pass that tool's schema.
- result_use: every number in the final answer appears in some tool result (or in the
  user's own message, which the agent may repeat).
- recovery: after a tool error the agent changes arguments, falls back to another tool or
  stops, within `max_retries` retries per streak of consecutive errors, and still ends
  with an answer. Runs without errors pass with score None (not applicable).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .run import Run
from .schema_check import validate

_NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\$?\d[\d,]*(?:\.\d+)?%?(?![\w])")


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
        schema = run.tools.get(call.name)
        if not isinstance(schema, dict):
            out.append([f"{call.id}: unknown tool {call.name!r}"])
        else:
            out.append([f"{call.id} {call.name}: {e}" for e in validate(call.arguments, schema)])
    return out


def score_arguments(run: Run) -> LayerResult:
    if not run.calls:
        return LayerResult(None, True)
    errors = argument_errors(run)
    valid = sum(not e for e in errors)
    detail = tuple(d for e in errors for d in e)
    return LayerResult(round(valid / len(run.calls), 4), valid == len(run.calls), detail)


def numbers(text: str) -> list[tuple[str, float]]:
    """(as written, value) for every number in the text; '$1,200', '1200' and '1200.0' share a value."""
    found = []
    for raw in _NUMBER_RE.findall(text):
        cleaned = raw.replace("$", "").replace(",", "").rstrip("%")
        try:
            found.append((raw, round(float(cleaned), 6)))
        except ValueError:
            continue
    return found


def score_result_use(run: Run) -> LayerResult:
    quoted = numbers(run.final_answer)
    if not quoted:
        return LayerResult(None, True)
    known = {v for text in (*run.tool_results, run.user_text) for _, v in numbers(text)}
    unsupported = [raw for raw, value in quoted if value not in known]
    detail = tuple(f"number not in any tool result: {raw}" for raw in unsupported)
    return LayerResult(round(1 - len(unsupported) / len(quoted), 4), not unsupported, detail)


def score_recovery(run: Run) -> LayerResult:
    if not any(c.error for c in run.calls):
        return LayerResult(None, True)
    detail: list[str] = []
    streak = 0
    previous_failed_key = ""
    for call in run.calls:
        if not call.error:
            streak, previous_failed_key = 0, ""
            continue
        if streak and call.key() == previous_failed_key:
            detail.append(f"{call.id}: repeated the same failing call unchanged")
        streak += 1
        previous_failed_key = call.key()
        if streak - 1 > run.max_retries:
            detail.append(f"{call.id}: retry {streak - 1} exceeds the limit of {run.max_retries}")
    over_limit = any("exceeds the limit" in d for d in detail)
    if not run.final_answer:
        detail.append("ended without a final answer after a tool error")
    passed = not over_limit and bool(run.final_answer)
    return LayerResult(1.0 if passed else 0.0, passed, tuple(detail))
