"""Expected values are worked out by hand in the comments, not taken from the code under test."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from judge_agree.__main__ import main
from judge_agree.grades import GradesError, parse_grades
from judge_agree.metrics import (
    METRICS,
    Confusion,
    bootstrap,
    cohen_kappa,
    confusion,
    corrected_pass_rate,
    kappa_flag,
    metrics,
    percentile,
)
from judge_agree.report import build_report, render_text

FIX = Path(__file__).parent / "fixtures"
PROJECT = Path(__file__).parent.parent


def pairs_of(name: str) -> list[tuple[str, str]]:
    return [pair for _, pair in parse_grades((FIX / name).read_text())]


def run_json(name: str, *extra: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict]:
    code = main([str(FIX / name), "--json", "--resamples", "300", *extra])
    return code, json.loads(capsys.readouterr().out)


# --- perfect agreement: 8 items, 5 PASS and 3 FAIL, judge equals human -------------------------

def test_perfect_agreement_gives_kappa_one() -> None:
    m = metrics(confusion(pairs_of("perfect.csv")))
    assert m["kappa"] == pytest.approx(1.0)
    assert m["agreement"] == 1.0
    assert m["tpr"] == 1.0 and m["tnr"] == 1.0
    assert m["corrected_pass_rate"] == pytest.approx(5 / 8)  # (0.625 + 1 - 1) / (1 + 1 - 1)
    assert not kappa_flag(m["kappa"])


# --- judge always says PASS: 10 items, humans 6 PASS / 4 FAIL ----------------------------------
# tp=6 fp=4 fn=0 tn=0. agreement 0.6; chance = 1.0*0.6 + 0.0*0.4 = 0.6, so kappa = 0 / 0.4 = 0.
# TPR = 6/6 = 1, TNR = 0/4 = 0, TPR + TNR = 1 -> corrected rate undefined.

def test_always_pass_judge() -> None:
    c = confusion(pairs_of("always_pass.csv"))
    assert c == Confusion(tp=6, fn=0, fp=4, tn=0)
    m = metrics(c)
    assert m["kappa"] == pytest.approx(0.0, abs=1e-12)
    assert m["tnr"] == 0.0
    assert m["tpr"] == 1.0
    assert m["corrected_pass_rate"] is None
    assert kappa_flag(m["kappa"])


def test_always_pass_cli_reports_undefined_and_flags(capsys: pytest.CaptureFixture[str]) -> None:
    code, rep = run_json("always_pass.csv", capsys=capsys)
    assert code == 1
    assert rep["metrics"]["corrected_pass_rate"] is None  # JSON null
    assert rep["kappa_flag"] is True
    main([str(FIX / "always_pass.csv"), "--resamples", "50"])
    assert "corrected_pass_rate  undefined" in capsys.readouterr().out


# --- 20-row mixed fixture -----------------------------------------------------------------------
# Cells: tp=9 (judge PASS, human PASS), fn=3 (judge FAIL, human PASS), fp=2 (judge PASS, human FAIL), tn=6.
# agreement = 15/20 = 0.750
# judge pass = 11/20 = 0.55, human pass = 12/20 = 0.60
# chance = 0.55*0.60 + 0.45*0.40 = 0.33 + 0.18 = 0.51
# kappa = (0.75 - 0.51) / (1 - 0.51) = 0.24 / 0.49 = 0.489796 -> 0.490 (flagged, below 0.61)
# TPR = 9/12 = 0.750, TNR = 6/8 = 0.750
# corrected = (0.55 + 0.75 - 1) / (0.75 + 0.75 - 1) = 0.30 / 0.50 = 0.600

def test_mixed_fixture_matches_hand_computation() -> None:
    c = confusion(pairs_of("mixed20.csv"))
    assert c == Confusion(tp=9, fn=3, fp=2, tn=6)
    m = metrics(c)
    assert round(m["agreement"], 3) == 0.750
    assert round(m["kappa"], 3) == 0.490
    assert round(m["tpr"], 3) == 0.750
    assert round(m["tnr"], 3) == 0.750
    assert round(m["judge_pass_rate"], 3) == 0.550
    assert round(m["human_pass_rate"], 3) == 0.600
    assert round(m["corrected_pass_rate"], 3) == 0.600
    assert kappa_flag(m["kappa"])


def test_mixed_cli_json_prints_every_metric_and_flag(capsys: pytest.CaptureFixture[str]) -> None:
    code, rep = run_json("mixed20.csv", capsys=capsys)
    assert code == 1
    assert set(rep["metrics"]) == set(METRICS)
    assert rep["confusion"] == {"tp": 9, "fn": 3, "fp": 2, "tn": 6}
    assert rep["n"] == 20
    assert rep["kappa_flag"] is True and "0.490" in rep["kappa_flag_reason"]
    assert set(rep["bootstrap"]["intervals"]) == set(METRICS)
    for name in METRICS:
        iv = rep["bootstrap"]["intervals"][name]
        assert iv["low"] <= rep["metrics"][name] <= iv["high"], name


def test_cli_exit_zero_when_kappa_high(capsys: pytest.CaptureFixture[str]) -> None:
    code, rep = run_json("perfect.csv", capsys=capsys)
    assert code == 0
    assert rep["kappa_flag"] is False and rep["kappa_flag_reason"] is None


# --- formula edges ------------------------------------------------------------------------------

def test_corrected_rate_formula_and_clipping() -> None:
    assert corrected_pass_rate(0.7, 0.9, 0.8) == pytest.approx(0.5 / 0.7)  # (0.7+0.8-1)/(0.9+0.8-1)
    assert corrected_pass_rate(0.1, 0.9, 0.8) == 0.0  # -0.1/0.7 clipped up
    assert corrected_pass_rate(1.0, 0.8, 0.9) == 1.0  # 0.9/0.7 clipped down
    assert corrected_pass_rate(0.5, 0.4, 0.5) is None  # TPR + TNR < 1
    assert corrected_pass_rate(0.5, None, 0.9) is None  # no human PASS items


def test_kappa_undefined_when_both_raters_use_one_label() -> None:
    c = Confusion(tp=5, fn=0, fp=0, tn=0)
    assert cohen_kappa(c) is None
    assert kappa_flag(None)
    rep = build_report([("PASS", "PASS")] * 5, resamples=20, seed=1)
    assert rep["kappa_flag"] is True and "undefined" in rep["kappa_flag_reason"]
    assert rep["metrics"]["tnr"] is None


def test_kappa_floor_boundary() -> None:
    assert not kappa_flag(0.61)
    assert kappa_flag(0.6099)


def test_percentile_interpolates() -> None:
    assert percentile([1.0, 2.0, 3.0, 4.0, 5.0], 50) == 3.0
    assert percentile([0.0, 10.0], 25) == 2.5
    assert percentile([7.0], 2.5) == 7.0


# --- bootstrap reproducibility ------------------------------------------------------------------

def test_same_seed_gives_identical_intervals() -> None:
    pairs = pairs_of("mixed20.csv")
    assert bootstrap(pairs, 400, seed=7) == bootstrap(pairs, 400, seed=7)
    assert bootstrap(pairs, 400, seed=7) != bootstrap(pairs, 400, seed=8)


def test_same_seed_identical_cli_output(capsys: pytest.CaptureFixture[str]) -> None:
    _, first = run_json("mixed20.csv", "--seed", "3", capsys=capsys)
    _, second = run_json("mixed20.csv", "--seed", "3", capsys=capsys)
    assert first == second


def test_bootstrap_skips_undefined_resamples() -> None:
    # 1 FAIL item in 10: many resamples contain no human FAIL, so TNR is undefined there and skipped.
    pairs = [("PASS", "PASS")] * 9 + [("FAIL", "FAIL")]
    iv = bootstrap(pairs, 200, seed=0)["tnr"]
    assert 0 < iv.defined < 200
    assert iv.low == iv.high == 1.0


# --- strict input: exit 2 -----------------------------------------------------------------------

@pytest.mark.parametrize(
    "body, message",
    [
        ("id,judge,human\na,PASS,PASS\na,FAIL,FAIL\n", "duplicate id"),
        ("id,judge,human\na,PASS,MAYBE\n", "not PASS or FAIL"),
        ("id,judge,human\na,pass,PASS\n", "not PASS or FAIL"),
        ("id,judge,human\na,,PASS\n", "not PASS or FAIL"),
        ("id,judge,human\na,NOT PASS,PASS\n", "not PASS or FAIL"),
        ("id,judge,human\n,PASS,PASS\n", "empty id"),
        ("id,judge\na,PASS\n", "'human' is missing"),
        ("id,judge,human,judge\na,PASS,PASS,FAIL\n", "'judge' is repeated"),
        ("id,judge,human\na,PASS\n", "expected at least 3 columns"),
        ("id,judge,human\n", "no graded rows"),
        ("", "empty file"),
    ],
)
def test_bad_input_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str, message: str) -> None:
    f = tmp_path / "grades.csv"
    f.write_text(body)
    with pytest.raises(SystemExit) as exc:
        main([str(f), "--json"])
    assert exc.value.code == 2
    assert message in capsys.readouterr().err


def test_missing_file_exits_2(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main([str(tmp_path / "nope.csv")])
    assert exc.value.code == 2


def test_header_case_order_and_spaces_accepted() -> None:
    rows = parse_grades("Human, ID ,Judge,notes\n FAIL ,x1, PASS ,looked fine\n\n")
    assert rows == [("x1", ("PASS", "FAIL"))]


def test_duplicate_id_after_trimming_is_rejected() -> None:
    with pytest.raises(GradesError, match="duplicate id"):
        parse_grades("id,judge,human\na,PASS,PASS\n a ,FAIL,FAIL\n")


def test_text_report_shows_matrix_and_flag() -> None:
    out = render_text(build_report(pairs_of("mixed20.csv"), resamples=50, seed=0))
    assert "judge PASS           9           2" in out
    assert "judge FAIL           3           6" in out
    assert "FLAG: kappa 0.490 is below 0.61" in out


def test_module_entry_point_runs() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "judge_agree", str(FIX / "mixed20.csv"), "--json", "--resamples", "50"],
        cwd=PROJECT, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 1
    assert json.loads(proc.stdout)["kappa_flag"] is True


def test_utf8_bom_header_is_accepted(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    f = tmp_path / "excel.csv"
    f.write_bytes("id,judge,human\r\na,PASS,PASS\r\nb,FAIL,FAIL\r\n".encode("utf-8-sig"))
    assert main([str(f), "--json", "--resamples", "20"]) == 0
    assert json.loads(capsys.readouterr().out)["n"] == 2


def test_text_report_shows_partly_defined_intervals() -> None:
    pairs = [("PASS", "PASS")] * 9 + [("FAIL", "FAIL")]
    out = render_text(build_report(pairs, resamples=200, seed=0))
    tnr_line = next(line for line in out.splitlines() if line.strip().startswith("tnr"))
    assert "/200 resamples)" in tnr_line
    agreement_line = next(line for line in out.splitlines() if line.strip().startswith("agreement"))
    assert "defined in" not in agreement_line
