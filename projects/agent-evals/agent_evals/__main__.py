"""python -m agent_evals report <runs.jsonl> [--json]

Exit code 0 when every run passes every layer, 1 when any run fails a layer,
2 for bad input (missing file, invalid JSON, a run that breaks the format).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .report import LAYERS, build_report
from .run import RunFormatError, load_runs


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def _print_text(report: dict[str, Any]) -> None:
    print(f"{'run':<24}" + "".join(f"{name:>12}" for name in LAYERS))
    for run in report["runs"]:
        cells = "".join(
            f"{('ok ' if run[n]['passed'] else 'FAIL ') + _fmt(run[n]['score']):>12}" for n in LAYERS
        )
        print(f"{run['id']:<24}{cells}")
        for name in LAYERS:
            for line in run[name]["detail"]:
                print(f"    {name}: {line}")
    s = report["summary"]
    print(
        f"\nruns {s['runs_passed']}/{s['runs']} passed | selection F1 {_fmt(s['selection_f1'])} | "
        f"argument validity {_fmt(s['argument_validity'])} | result use {_fmt(s['result_use_pass_rate'])} | "
        f"recovery {_fmt(s['recovery_pass_rate'])}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent_evals")
    sub = parser.add_subparsers(dest="command", required=True)
    rep = sub.add_parser("report", help="score recorded agent runs on four layers")
    rep.add_argument("file", type=Path)
    rep.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = build_report(load_runs(args.file))
    except (OSError, RunFormatError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2)) if args.json else _print_text(report)
    return 0 if report["summary"]["runs_passed"] == report["summary"]["runs"] else 1


if __name__ == "__main__":
    sys.exit(main())
