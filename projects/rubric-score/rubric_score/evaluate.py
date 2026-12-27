"""Accuracy, disagreements and calibration of predictions against labels.

Accuracy is over labeled pairs; `unsure` and `invalid` count as wrong. Calibration uses the
labeled pairs that have a probability (every pair except `invalid`): confidence is
max(p, 1 - p) and a hit means the final prediction equals the label, so a `yes` demoted to
`unsure` for a missing quote is a miss at its original confidence.
Buckets: [0.5, 0.7), [0.7, 0.9), [0.9, 1.0]. ECE = sum over non-empty buckets of
n / N * |mean confidence - hit rate|, N = pairs in the calibration; null when N is 0.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .score import Prediction

BUCKETS: tuple[tuple[float, float], ...] = ((0.5, 0.7), (0.7, 0.9), (0.9, 1.0))


@dataclass
class Bucket:
    low: float
    high: float
    confidences: list[float] = field(default_factory=list)
    hits: int = 0

    @property
    def n(self) -> int:
        return len(self.confidences)

    @property
    def mean_confidence(self) -> float | None:
        return sum(self.confidences) / self.n if self.n else None

    @property
    def hit_rate(self) -> float | None:
        return self.hits / self.n if self.n else None

    @property
    def label(self) -> str:
        close = "]" if self.high == 1.0 else ")"
        return f"[{self.low}, {self.high}{close}"


@dataclass
class Report:
    labeled: int
    correct: int
    quote_missing: int
    disagreements: list[tuple[str, str, str, str]]
    buckets: list[Bucket]
    ece: float | None

    @property
    def accuracy(self) -> float:
        return self.correct / self.labeled if self.labeled else 0.0


def confidence(p: float) -> float:
    return round(max(p, 1 - p), 12)  # round so 1 - 0.3 lands exactly on 0.7


def bucket_index(conf: float) -> int:
    if conf < 0.7:
        return 0
    return 1 if conf < 0.9 else 2


def calibrate(pairs: list[tuple[float, bool]]) -> tuple[list[Bucket], float | None]:
    """Bucket (probability, hit) pairs and compute ECE."""
    buckets = [Bucket(low, high) for low, high in BUCKETS]
    for p, hit in pairs:
        conf = confidence(p)
        b = buckets[bucket_index(conf)]
        b.confidences.append(conf)
        b.hits += int(hit)
    total = len(pairs)
    if not total:
        return buckets, None
    ece = sum(b.n / total * abs(b.mean_confidence - b.hit_rate) for b in buckets if b.n)  # type: ignore[operator]
    return buckets, ece


def evaluate(preds: list[Prediction], labels: dict[tuple[str, str], str]) -> Report:
    labeled = correct = quote_missing = 0
    disagreements: list[tuple[str, str, str, str]] = []
    cal: list[tuple[float, bool]] = []
    for pr in preds:
        if pr.quote_missing:
            quote_missing += 1
        label = labels.get((pr.doc, pr.question_id))
        if label is None:
            continue
        labeled += 1
        hit = pr.prediction == label
        correct += hit
        if not hit:
            disagreements.append((pr.doc, pr.question_id, pr.prediction, label))
        if pr.probability is not None:
            cal.append((pr.probability, hit))
    buckets, ece = calibrate(cal)
    return Report(labeled, correct, quote_missing, disagreements, buckets, ece)
