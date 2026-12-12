"""Build the agreement report (a plain dict, ready for JSON) and render it as text."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any, Sequence

from .metrics import KAPPA_FLOOR, METRICS, Pair, bootstrap, confusion, kappa_flag, metrics

DEFAULT_RESAMPLES = 2000
DEFAULT_SEED = 0
LEVEL = 0.95


def build_report(pairs: Sequence[Pair], resamples: int = DEFAULT_RESAMPLES, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    c = confusion(pairs)
    point = metrics(c)
    flagged = kappa_flag(point["kappa"])
    if point["kappa"] is None:
        reason = "kappa undefined: judge and humans each used one label only, so agreement beyond chance can't be shown"
    elif flagged:
        reason = f"kappa {point['kappa']:.3f} is below {KAPPA_FLOOR}"
    else:
        reason = None
    return {
        "n": c.n,
        "confusion": {"tp": c.tp, "fn": c.fn, "fp": c.fp, "tn": c.tn},
        "metrics": point,
        "kappa_floor": KAPPA_FLOOR,
        "kappa_flag": flagged,
        "kappa_flag_reason": reason,
        "bootstrap": {
            "resamples": resamples,
            "seed": seed,
            "level": LEVEL,
            "intervals": {name: asdict(iv) for name, iv in bootstrap(pairs, resamples, seed, LEVEL).items()},
        },
    }


def _fmt(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.3f}"


def render_text(report: dict[str, Any]) -> str:
    c, b = report["confusion"], report["bootstrap"]
    lines = [
        f"items: {report['n']}",
        "confusion (rows judge, columns human):",
        "              human PASS  human FAIL",
        f"  judge PASS  {c['tp']:>10}  {c['fp']:>10}",
        f"  judge FAIL  {c['fn']:>10}  {c['tn']:>10}",
        f"metric               value      {int(b['level'] * 100)}% interval (seed {b['seed']}, {b['resamples']} resamples)",
    ]
    for name in METRICS:
        iv = b["intervals"][name]
        span = "undefined" if iv["low"] is None else f"{_fmt(iv['low'])} .. {_fmt(iv['high'])}"
        if 0 < iv["defined"] < b["resamples"]:
            span += f"  (defined in {iv['defined']}/{b['resamples']} resamples)"
        lines.append(f"  {name:<20} {_fmt(report['metrics'][name]):<10} {span}")
    status = f"FLAG: {report['kappa_flag_reason']}" if report["kappa_flag"] else f"kappa at or above {report['kappa_floor']}"
    lines.append(status)
    return "\n".join(lines)
