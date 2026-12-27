"""python -m rubric_score eval <docs_dir> <questions.json> <labels.csv> --fake [--min-accuracy 0.8] [--max-ece 0.15] [--json]
python -m rubric_score score <docs_dir> <questions.json> --fake

Exit codes: 0 ok; 1 accuracy below --min-accuracy or ECE above --max-ece; 2 bad input.
Only the canned fake client (tests/rubric_fake.py) ships; a real client implements LLMClient.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from fractions import Fraction
from pathlib import Path

from .evaluate import Report, evaluate
from .inputs import InputError, load_docs, load_labels, load_questions
from .score import LLMClient, score_all

FAKE_MODULE = Path(__file__).resolve().parent.parent / "tests" / "rubric_fake.py"


def load_fake() -> LLMClient:
    """The canned client lives with the tests; it never sees labels.csv."""
    spec = importlib.util.spec_from_file_location("rubric_fake", FAKE_MODULE)
    if spec is None or spec.loader is None:
        raise InputError(f"fake client not found: {FAKE_MODULE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CannedClient()


def _unit(text: str) -> float:
    value = float(text)
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rubric_score")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("eval", "score"):
        p = sub.add_parser(name)
        p.add_argument("docs", type=Path)
        p.add_argument("questions", type=Path)
        if name == "eval":
            p.add_argument("labels", type=Path)
            p.add_argument("--min-accuracy", type=_unit, default=0.8)
            p.add_argument("--max-ece", type=_unit, default=0.15)
            p.add_argument("--json", action="store_true")
        p.add_argument("--fake", action="store_true", help="use the offline canned client")
    return parser


def _fmt(x: float | None, places: int = 3) -> str:
    return "-" if x is None else f"{x:.{places}f}"


def failures(report: Report, min_accuracy: float, max_ece: float) -> list[str]:
    out = []
    # exact comparison: 4 of 5 is exactly 0.8, never 0.7999...
    if Fraction(report.correct, max(report.labeled, 1)) < Fraction(str(min_accuracy)):
        out.append(f"accuracy {report.accuracy:.2f} below {min_accuracy}")
    # round away float noise: 0.15000000000000002 is an ECE of exactly 0.15, which passes
    if report.ece is not None and round(report.ece, 9) > max_ece:
        out.append(f"ECE {report.ece:.3f} above {max_ece}")
    return out


def render_text(report: Report, fails: list[str]) -> str:
    lines = [
        f"accuracy {report.accuracy:.2f} ({report.correct} of {report.labeled})",
        f"quote_missing {report.quote_missing}",
        f"disagreements {len(report.disagreements)}",
    ]
    lines += [f"  {d} {q} {p} {lab}" for d, q, p, lab in report.disagreements]
    lines.append("calibration")
    lines.append(f"  {'bucket':<12} {'n':>3} {'mean_conf':>9} {'hit_rate':>8}")
    for b in report.buckets:
        lines.append(f"  {b.label:<12} {b.n:>3} {_fmt(b.mean_confidence):>9} {_fmt(b.hit_rate):>8}")
    lines.append(f"ECE {_fmt(report.ece)}")
    lines.append("FAIL: " + "; ".join(fails) if fails else "PASS")
    return "\n".join(lines)


def render_json(report: Report, fails: list[str]) -> str:
    return json.dumps({
        "accuracy": report.accuracy, "correct": report.correct, "labeled": report.labeled,
        "quote_missing": report.quote_missing,
        "disagreements": [dict(zip(("doc", "question_id", "predicted", "label"), d)) for d in report.disagreements],
        "buckets": [{"bucket": b.label, "n": b.n, "mean_confidence": b.mean_confidence,
                     "hit_rate": b.hit_rate} for b in report.buckets],
        "ece": report.ece, "failures": fails,
    }, indent=2)


def run(args: argparse.Namespace) -> int:
    if not args.fake:
        print("only --fake is available offline; plug in a client implementing LLMClient", file=sys.stderr)
        return 2
    docs = load_docs(args.docs)
    questions = load_questions(args.questions)
    labels = load_labels(args.labels, docs, questions) if args.command == "eval" else {}
    preds = score_all(docs, questions, load_fake())
    if args.command == "score":
        print(json.dumps([p.as_dict() for p in preds], indent=2))
        return 0
    report = evaluate(preds, labels)
    fails = failures(report, args.min_accuracy, args.max_ece)
    print(render_json(report, fails) if args.json else render_text(report, fails))
    return 1 if fails else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
