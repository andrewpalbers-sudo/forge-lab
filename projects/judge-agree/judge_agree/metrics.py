"""Agreement between an LLM judge and human grades on the same items (PASS/FAIL).

PASS is the positive class throughout:
  tp  judge PASS, human PASS      fn  judge FAIL, human PASS
  fp  judge PASS, human FAIL      tn  judge FAIL, human FAIL

TPR (judge sensitivity) = tp / (tp + fn); TNR (judge specificity) = tn / (tn + fp).
The bias-corrected pass rate estimates the true (human) pass rate from the judge's observed pass rate:
  (observed + TNR - 1) / (TPR + TNR - 1), clipped to 0..1,
and is undefined when TPR + TNR <= 1 (the judge is no better than chance) or either rate is undefined.
A metric that would divide by zero is reported as None ("undefined"), never as a made-up number.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence

PASS, FAIL = "PASS", "FAIL"
LABELS = (PASS, FAIL)
KAPPA_FLOOR = 0.61  # below this, agreement is not "substantial" (Landis and Koch); the report flags it
METRICS = ("agreement", "kappa", "tpr", "tnr", "judge_pass_rate", "human_pass_rate", "corrected_pass_rate")

Pair = tuple[str, str]  # (judge label, human label)


@dataclass(frozen=True)
class Confusion:
    tp: int
    fn: int
    fp: int
    tn: int

    @property
    def n(self) -> int:
        return self.tp + self.fn + self.fp + self.tn


def confusion(pairs: Sequence[Pair]) -> Confusion:
    """Count the four cells; labels must already be validated as PASS or FAIL."""
    counts = {(j, h): 0 for j in LABELS for h in LABELS}
    for judge, human in pairs:
        counts[(judge, human)] += 1
    return Confusion(tp=counts[(PASS, PASS)], fn=counts[(FAIL, PASS)], fp=counts[(PASS, FAIL)], tn=counts[(FAIL, FAIL)])


def _ratio(num: float, den: float) -> float | None:
    return None if den == 0 else num / den


def cohen_kappa(c: Confusion) -> float | None:
    """(observed - chance) / (1 - chance); None when chance agreement is 1 (both raters used one label only)."""
    if c.n == 0:
        return None
    observed = (c.tp + c.tn) / c.n
    judge_pass, human_pass = (c.tp + c.fp) / c.n, (c.tp + c.fn) / c.n
    chance = judge_pass * human_pass + (1 - judge_pass) * (1 - human_pass)
    return _ratio(observed - chance, 1 - chance)


def corrected_pass_rate(observed: float | None, tpr: float | None, tnr: float | None) -> float | None:
    """Rogan-Gladen correction of the judge's pass rate, clipped to 0..1; None when it is not identifiable."""
    if observed is None or tpr is None or tnr is None or tpr + tnr <= 1:
        return None
    return min(1.0, max(0.0, (observed + tnr - 1) / (tpr + tnr - 1)))


def metrics(c: Confusion) -> dict[str, float | None]:
    """Every point metric for one confusion matrix, keyed by the names in METRICS."""
    tpr, tnr = _ratio(c.tp, c.tp + c.fn), _ratio(c.tn, c.tn + c.fp)
    judge_pass = _ratio(c.tp + c.fp, c.n)
    return {
        "agreement": _ratio(c.tp + c.tn, c.n),
        "kappa": cohen_kappa(c),
        "tpr": tpr,
        "tnr": tnr,
        "judge_pass_rate": judge_pass,
        "human_pass_rate": _ratio(c.tp + c.fn, c.n),
        "corrected_pass_rate": corrected_pass_rate(judge_pass, tpr, tnr),
    }


def kappa_flag(kappa: float | None) -> bool:
    """True when agreement beyond chance is below KAPPA_FLOOR or cannot be shown (undefined kappa)."""
    return kappa is None or kappa < KAPPA_FLOOR


def percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile (q in 0..100) of an already sorted, non-empty sequence."""
    pos = (len(sorted_values) - 1) * q / 100
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


@dataclass(frozen=True)
class Interval:
    low: float | None
    high: float | None
    defined: int  # resamples in which the metric was defined; low/high come from these only


def bootstrap(pairs: Sequence[Pair], resamples: int, seed: int, level: float = 0.95) -> dict[str, Interval]:
    """Percentile bootstrap over items (rows resampled with replacement), reproducible for a given seed."""
    rng = random.Random(seed)
    draws: dict[str, list[float]] = {name: [] for name in METRICS}
    n = len(pairs)
    for _ in range(resamples):
        sample = [pairs[rng.randrange(n)] for _ in range(n)]
        for name, value in metrics(confusion(sample)).items():
            if value is not None:
                draws[name].append(value)
    tail = (1 - level) / 2 * 100
    return {name: _interval(sorted(values), tail) for name, values in draws.items()}


def _interval(values: list[float], tail: float) -> Interval:
    if not values:
        return Interval(None, None, 0)
    return Interval(percentile(values, tail), percentile(values, 100 - tail), len(values))


def batch_corrected_rate(c: Confusion, batch_passes: int, batch_n: int) -> float | None:
    """Corrected pass rate of a batch, with TPR and TNR from the labeled confusion matrix `c`.

    Exact fractions, so rounding can't push TPR + TNR = 1 just above 1 and turn "undefined" into a number.
    """
    if not (c.tp + c.fn and c.tn + c.fp and batch_n):
        return None
    tpr, tnr = Fraction(c.tp, c.tp + c.fn), Fraction(c.tn, c.tn + c.fp)
    rate = corrected_pass_rate(Fraction(batch_passes, batch_n), tpr, tnr)
    return None if rate is None else float(rate)


def bootstrap_batch(pairs: Sequence[Pair], batch: Sequence[str], resamples: int, seed: int, level: float = 0.95) -> Interval:
    """Percentile interval for the batch's corrected rate; every resample redraws the labeled set and the batch."""
    rng = random.Random(seed)
    values: list[float] = []
    for _ in range(resamples):
        labeled = confusion(rng.choices(pairs, k=len(pairs)))
        passes = rng.choices(batch, k=len(batch)).count(PASS)
        rate = batch_corrected_rate(labeled, passes, len(batch))
        if rate is not None:
            values.append(rate)
    return _interval(sorted(values), (1 - level) / 2 * 100)
