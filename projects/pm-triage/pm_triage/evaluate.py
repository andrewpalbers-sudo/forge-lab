"""Score triage against labeled tickets.

Each line of the eval file is a raw record (see normalize.py) plus
"label": {"category": ..., "urgency": ...}.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .classifier import LLMClient
from .normalize import normalize
from .schema import CATEGORIES, URGENCIES, TriageResult
from .triage import triage

DEFAULT_DATA = Path(__file__).resolve().parent.parent / "data" / "tickets.jsonl"


@dataclass(frozen=True)
class EvalReport:
    tickets: int
    category_accuracy: float
    urgency_accuracy: float
    emergency_recall: float | None
    model_emergency_recall: float | None
    rule_escalations: int
    rule_false_alarms: int
    needs_review: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_labeled(path: Path) -> list[dict[str, Any]]:
    records = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        record = json.loads(line)
        label = record.get("label") if isinstance(record, dict) else None
        if (
            not isinstance(label, dict)
            or label.get("category") not in CATEGORIES
            or label.get("urgency") not in URGENCIES
        ):
            raise ValueError(f"{path}:{n}: missing or unknown label")
        records.append(record)
    return records


def _share(hits: int, total: int) -> float | None:
    return round(hits / total, 4) if total else None


def score(pairs: list[tuple[dict[str, str], TriageResult]]) -> EvalReport:
    """Metrics over (label, result) pairs; recall is None when there are no emergencies."""
    emergencies = [(lab, res) for lab, res in pairs if lab["urgency"] == "emergency"]
    escalated = [(lab, res) for lab, res in pairs if res.rule_hits]
    return EvalReport(
        tickets=len(pairs),
        category_accuracy=_share(sum(lab["category"] == r.category for lab, r in pairs), len(pairs)) or 0.0,
        urgency_accuracy=_share(sum(lab["urgency"] == r.urgency for lab, r in pairs), len(pairs)) or 0.0,
        emergency_recall=_share(sum(r.urgency == "emergency" for _, r in emergencies), len(emergencies)),
        model_emergency_recall=_share(
            sum(r.model_urgency == "emergency" for _, r in emergencies), len(emergencies)
        ),
        rule_escalations=len(escalated),
        rule_false_alarms=sum(lab["urgency"] != "emergency" for lab, _ in escalated),
        needs_review=sum(r.needs_review for _, r in pairs),
    )


def run_eval(path: Path, client: LLMClient) -> EvalReport:
    records = load_labeled(path)
    return score([(rec["label"], triage(normalize(rec), client)) for rec in records])
