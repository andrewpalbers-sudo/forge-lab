"""--apply-to: expected values are worked out by hand in the comments, not taken from the code under test."""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from judge_agree.__main__ import main
from judge_agree.grades import GradesError, parse_batch, parse_grades
from judge_agree.metrics import Confusion, batch_corrected_rate, bootstrap_batch, percentile

FIX = Path(__file__).parent / "fixtures"
LABELED, BATCH = FIX / "apply" / "labeled.csv", FIX / "apply" / "batch.csv"

# labeled.csv: 20 human PASS (judge 18 PASS, 2 FAIL) and 10 human FAIL (judge 2 PASS, 8 FAIL)
# TPR = 18/20 = 0.9, TNR = 8/10 = 0.8. batch.csv: 11 PASS of 20 = 0.55.
# corrected = (0.55 + 0.8 - 1) / (0.9 + 0.8 - 1) = 0.35 / 0.70 = 0.500
C = Confusion(tp=18, fn=2, fp=2, tn=8)


def run(capsys: pytest.CaptureFixture[str], *args: object) -> tuple[int, str]:
    code = main([str(a) for a in args])
    return code, capsys.readouterr().out


def batch_file(tmp_path: Path, passes: int, n: int) -> Path:
    f = tmp_path / "batch.csv"
    f.write_text("id,judge\n" + "".join(f"b{i},{'PASS' if i < passes else 'FAIL'}\n" for i in range(n)))
    return f


def test_hand_computed_batch_rate(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, LABELED, "--apply-to", BATCH, "--json")
    got = json.loads(out)["apply_to"]
    assert code == 0  # labeled kappa 0.700; the batch never changes the exit code
    assert got["n"] == 20
    assert (got["observed_pass_rate"], got["tpr"], got["tnr"]) == (0.55, 0.9, 0.8)
    assert round(got["corrected_pass_rate"], 3) == 0.500
    iv = got["interval"]
    assert 0 <= iv["low"] < 0.5 < iv["high"] <= 1
    assert 0 < iv["defined"] <= iv["resamples"] == 2000


@pytest.mark.parametrize("passes, expected", [(2, 0.0), (19, 1.0)])  # 0.10 < 1 - TNR = 0.2; 0.95 > TPR = 0.9
def test_rate_outside_the_judges_range_is_clipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], passes: int, expected: float
) -> None:
    _, out = run(capsys, LABELED, "--apply-to", batch_file(tmp_path, passes, 20), "--json", "--resamples", 100)
    assert json.loads(out)["apply_to"]["corrected_pass_rate"] == expected


def test_undefined_rate_has_no_interval(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # mixed counts with TPR 1/2 and TNR 1/2: the sum is 1, though some resamples land above 1
    f = tmp_path / "chance.csv"
    f.write_text("id,judge,human\na,PASS,PASS\nb,FAIL,PASS\nc,PASS,FAIL\nd,FAIL,FAIL\n")
    _, out = run(capsys, f, "--apply-to", BATCH, "--json", "--resamples", 200)
    got = json.loads(out)["apply_to"]
    assert got["corrected_pass_rate"] is None
    assert got["interval"]["low"] is None and got["interval"]["high"] is None
    assert got["interval"]["defined"] > 0
    _, text = run(capsys, f, "--apply-to", BATCH, "--resamples", 200)
    assert text.splitlines()[-1] == "  corrected_pass_rate  undefined (TPR + TNR is not above 1)"


def test_no_human_fail_leaves_tnr_undefined(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    f = tmp_path / "labeled.csv"
    f.write_text("id,judge,human\na,PASS,PASS\nb,FAIL,PASS\n")
    _, text = run(capsys, f, "--apply-to", BATCH, "--resamples", 20)
    assert "undefined (TPR or TNR is undefined)" in text


def test_rate_is_undefined_when_tpr_plus_tnr_is_below_one() -> None:
    assert batch_corrected_rate(Confusion(tp=4, fn=6, fp=5, tn=5), 11, 20) is None  # 0.4 + 0.5


def test_tpr_plus_tnr_of_exactly_one_is_undefined_for_every_split() -> None:
    # TPR = a/n and TNR = (n-a)/n always sum to 1; float rounding must not make any of them look defined
    for n in range(1, 60):
        for a in range(n + 1):
            assert batch_corrected_rate(Confusion(tp=a, fn=n - a, fp=a, tn=n - a), 1, 2) is None, (a, n)


def test_same_seed_gives_identical_output(capsys: pytest.CaptureFixture[str]) -> None:
    args = (LABELED, "--apply-to", BATCH, "--json", "--resamples", 300)
    first = run(capsys, *args, "--seed", 3)
    assert first == run(capsys, *args, "--seed", 3)
    assert first != run(capsys, *args, "--seed", 4)


def _interval_resampling_one_side(batch_moves: bool) -> tuple[float, float]:
    """The interval when only the batch (or only the labeled set) is redrawn and the other is held fixed."""
    rng, values = random.Random(0), []
    pairs = [p for _, p in parse_grades(LABELED.read_text())]
    labels = [j for _, j in parse_batch(BATCH.read_text())]
    for _ in range(2000):
        drawn = pairs if batch_moves else rng.choices(pairs, k=30)
        passes = rng.choices(labels, k=20).count("PASS") if batch_moves else 11
        count = {cell: drawn.count(cell) for cell in set(pairs)}
        c = Confusion(count["PASS", "PASS"], count["FAIL", "PASS"], count["PASS", "FAIL"], count["FAIL", "FAIL"])
        rate = batch_corrected_rate(c, passes, 20)
        if rate is not None:
            values.append(rate)
    values.sort()
    return percentile(values, 2.5), percentile(values, 97.5)


@pytest.mark.parametrize("batch_moves", [True, False])
def test_interval_is_wider_than_with_either_side_held_fixed(batch_moves: bool) -> None:
    pairs = [p for _, p in parse_grades(LABELED.read_text())]
    both = bootstrap_batch(pairs, [j for _, j in parse_batch(BATCH.read_text())], 2000, seed=0)
    low, high = _interval_resampling_one_side(batch_moves)
    assert both.high - both.low > high - low


@pytest.mark.parametrize(
    "body, message",
    [
        ("id,judge\na,PASS\na,FAIL\n", "duplicate id"),
        ("id,judge\na,MAYBE\n", "not PASS or FAIL"),
        ("id,judge\na,pass\n", "not PASS or FAIL"),
        ("id,judge\n", "no graded rows"),
        ("", "need a header row with id, judge"),
        ("id,human\na,PASS\n", "'judge' is missing"),
    ],
)
def test_bad_batch_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str, message: str) -> None:
    f = tmp_path / "batch.csv"
    f.write_text(body)
    with pytest.raises(SystemExit) as exc:
        main([str(LABELED), "--apply-to", str(f)])
    err = capsys.readouterr()
    assert exc.value.code == 2 and err.out == ""
    assert "--apply-to:" in err.err and message in err.err


def test_missing_batch_file_exits_2(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main([str(LABELED), "--apply-to", str(tmp_path / "nope.csv")])
    assert exc.value.code == 2


def test_labeled_file_still_needs_human_column() -> None:
    with pytest.raises(GradesError, match="'human' is missing"):
        parse_grades(BATCH.read_text())


def test_batch_ignores_other_columns() -> None:
    assert parse_batch("note,judge,human,id\nx,PASS,??,a\n") == [("a", "PASS")]


def test_output_without_apply_to_is_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    # golden files were recorded from main before --apply-to existed
    mixed = FIX / "mixed20.csv"
    assert run(capsys, mixed) == (1, (FIX / "golden" / "mixed20.txt").read_text())
    assert run(capsys, mixed, "--json") == (1, (FIX / "golden" / "mixed20.json").read_text())


def test_apply_to_only_appends_to_the_report(capsys: pytest.CaptureFixture[str]) -> None:
    _, plain = run(capsys, LABELED)
    _, applied = run(capsys, LABELED, "--apply-to", BATCH)
    assert applied.startswith(plain)
    assert "corrected_pass_rate  0.500" in applied.removeprefix(plain)
