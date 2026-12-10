"""Per-run and aggregate scores across the four layers."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .layers import (
    LayerResult,
    argument_errors,
    SelectionCounts,
    f1,
    score_arguments,
    score_recovery,
    score_result_use,
    score_selection,
    selection_counts,
)
from .run import Run

LAYERS: tuple[str, ...] = ("selection", "arguments", "result_use", "recovery")


@dataclass(frozen=True)
class RunReport:
    id: str
    selection: LayerResult
    arguments: LayerResult
    result_use: LayerResult
    recovery: LayerResult

    def layer(self, name: str) -> LayerResult:
        return getattr(self, name)

    @property
    def passed(self) -> bool:
        return all(self.layer(name).passed for name in LAYERS)


def score_run(run: Run) -> RunReport:
    return RunReport(run.id, score_selection(run), score_arguments(run), score_result_use(run), score_recovery(run))


def _pass_rate(reports: list[RunReport], name: str) -> float | None:
    applicable = [r for r in reports if r.layer(name).score is not None]
    if not applicable:
        return None
    return round(sum(r.layer(name).passed for r in applicable) / len(applicable), 4)


def aggregate(runs: list[Run], reports: list[RunReport]) -> dict[str, Any]:
    """Selection as micro F1 over all runs; the other layers as pass rates over runs where they apply."""
    counts = [selection_counts(r) for r in runs]
    total = SelectionCounts(sum(c.tp for c in counts), sum(c.fp for c in counts), sum(c.fn for c in counts))
    calls = [c for r in runs for c in r.calls]
    valid_calls = sum(not errors for r in runs for errors in argument_errors(r))
    return {
        "runs": len(runs),
        "runs_passed": sum(r.passed for r in reports),
        "selection_f1": round(f1(total), 4),
        "argument_validity": round(valid_calls / len(calls), 4) if calls else None,
        "result_use_pass_rate": _pass_rate(reports, "result_use"),
        "recovery_pass_rate": _pass_rate(reports, "recovery"),
    }


def build_report(runs: list[Run]) -> dict[str, Any]:
    reports = [score_run(r) for r in runs]
    return {
        "summary": aggregate(runs, reports),
        "runs": [{"id": rep.id, "passed": rep.passed, **{n: asdict(rep.layer(n)) for n in LAYERS}} for rep in reports],
    }
