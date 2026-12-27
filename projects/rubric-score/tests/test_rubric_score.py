from __future__ import annotations

import json
from pathlib import Path

import pytest
from rubric_fake import CannedClient, ConstantClient, reply

from rubric_score.__main__ import main
from rubric_score.evaluate import BUCKETS, bucket_index, calibrate, confidence, evaluate
from rubric_score.inputs import Question
from rubric_score.reply import parse_reply
from rubric_score.score import decide, quote_found, score_all

FIX = Path(__file__).parent / "fixtures"
DOCS, QUESTIONS, LABELS = FIX / "docs", FIX / "questions.json", FIX / "labels.csv"


def run_cli(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def make_case(tmp: Path, docs: dict[str, str], labels: list[tuple[str, str, str]],
              qids: tuple[str, ...] = ("q1",)) -> tuple[Path, Path, Path]:
    d = tmp / "docs"
    d.mkdir()
    for name, text in docs.items():
        (d / f"{name}.txt").write_text(text, encoding="utf-8")
    q = tmp / "questions.json"
    q.write_text(json.dumps([{"id": i, "text": f"question {i}?"} for i in qids]), encoding="utf-8")
    lab = tmp / "labels.csv"
    lab.write_text("doc,question_id,label\n" + "".join(f"{a},{b},{c}\n" for a, b, c in labels), encoding="utf-8")
    return d, q, lab


def use_fake(monkeypatch: pytest.MonkeyPatch, client: object) -> None:
    monkeypatch.setattr("rubric_score.__main__.load_fake", lambda: client)


# --- the fixture eval (Done check) -------------------------------------------------

def test_fixture_eval_text(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run_cli(capsys, "eval", str(DOCS), str(QUESTIONS), str(LABELS), "--fake")
    assert code == 0
    assert "accuracy 0.84 (21 of 25)" in out
    assert "quote_missing 2" in out
    assert "  [0.5, 0.7)     3" in out and "  [0.9, 1.0]    15" in out
    assert out.rstrip().endswith("PASS")


def test_fixture_eval_json_values(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run_cli(capsys, "eval", str(DOCS), str(QUESTIONS), str(LABELS), "--fake", "--json")
    data = json.loads(out)
    assert code == 0
    assert (data["correct"], data["labeled"], data["quote_missing"]) == (21, 25, 2)
    assert data["ece"] < 0.15
    assert [b["n"] for b in data["buckets"]] == [3, 7, 15]
    assert {(d["doc"], d["question_id"], d["predicted"], d["label"]) for d in data["disagreements"]} == {
        ("alder-point", "revenue_up", "yes", "no"),
        ("bramblecrest", "pending_lawsuit", "unsure", "yes"),
        ("duskwater", "material_weakness", "no", "yes"),
        ("emberly-grain", "cash_dividend", "unsure", "yes"),
    }


def test_every_disagreement_is_printed(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = run_cli(capsys, "eval", str(DOCS), str(QUESTIONS), str(LABELS), "--fake")
    for line in ("alder-point revenue_up yes no", "bramblecrest pending_lawsuit unsure yes",
                 "duskwater material_weakness no yes", "emberly-grain cash_dividend unsure yes"):
        assert f"  {line}\n" in out
    assert "disagreements 4" in out


def test_fake_never_sees_labels() -> None:
    client = CannedClient()
    from rubric_score.inputs import load_docs, load_questions
    score_all(load_docs(DOCS), load_questions(QUESTIONS), client)
    assert len(client.prompts) == 25
    assert all("label" not in p for p in client.prompts)


# --- thresholds ---------------------------------------------------------------------

def test_exit_0_at_exactly_min_accuracy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    docs = {f"d{i}": "alpha" for i in range(5)}
    labels = [(f"d{i}", "q1", "no" if i < 4 else "yes") for i in range(5)]  # p=0.1 right on 4 of 5
    use_fake(monkeypatch, ConstantClient(reply(0.1)))
    d, q, lab = make_case(tmp_path, docs, labels)
    code, out, _ = run_cli(capsys, "eval", str(d), str(q), str(lab), "--fake", "--max-ece", "1")
    assert "accuracy 0.80 (4 of 5)" in out
    assert code == 0


def test_exit_1_below_min_accuracy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                   capsys: pytest.CaptureFixture[str]) -> None:
    docs = {f"d{i}": "alpha" for i in range(5)}
    labels = [(f"d{i}", "q1", "no" if i < 3 else "yes") for i in range(5)]
    use_fake(monkeypatch, ConstantClient(reply(0.1)))
    d, q, lab = make_case(tmp_path, docs, labels)
    code, out, _ = run_cli(capsys, "eval", str(d), str(q), str(lab), "--fake", "--max-ece", "1")
    assert code == 1 and "accuracy 0.60 below 0.8" in out
    code, _, _ = run_cli(capsys, "eval", str(d), str(q), str(lab), "--fake", "--max-ece", "1",
                         "--min-accuracy", "0.6")
    assert code == 0


def test_exit_1_when_ece_above_max(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                   capsys: pytest.CaptureFixture[str]) -> None:
    docs = {f"d{i}": "The alpha clause applies." for i in range(10)}
    labels = [(f"d{i}", "q1", "yes" if i < 7 else "no") for i in range(10)]  # right 70%
    use_fake(monkeypatch, ConstantClient(reply(0.95, "alpha clause")))
    d, q, lab = make_case(tmp_path, docs, labels)
    code, out, _ = run_cli(capsys, "eval", str(d), str(q), str(lab), "--fake", "--json", "--min-accuracy", "0.5")
    data = json.loads(out)
    assert data["ece"] == pytest.approx(0.25)
    assert code == 1 and data["failures"] == ["ECE 0.250 above 0.15"]
    code, _, _ = run_cli(capsys, "eval", str(d), str(q), str(lab), "--fake", "--min-accuracy", "0.5",
                         "--max-ece", "0.25")
    assert code == 0


# --- decisions and quotes -------------------------------------------------------------

DOC = "Line one.\nThe Board DECLARED a\n  cash dividend.\nLast line."


def test_invented_quote_becomes_unsure_and_counts() -> None:
    pr = decide("a", "q", reply(0.9, "The board declared a stock split."), DOC)
    assert (pr.prediction, pr.quote_missing) == ("unsure", True)
    report = evaluate([pr], {("a", "q"): "yes"})
    assert (report.correct, report.quote_missing) == (0, 1)


def test_no_with_null_or_unfound_quote_stays_no() -> None:
    assert decide("a", "q", reply(0.2, None), DOC).prediction == "no"
    pr = decide("a", "q", reply(0.2, "not in the document"), DOC)
    assert (pr.prediction, pr.quote_missing) == ("no", False)


def test_yes_with_null_quote_is_unsure() -> None:
    pr = decide("a", "q", reply(0.9, None), DOC)
    assert (pr.prediction, pr.quote_missing) == ("unsure", True)


def test_quote_matches_across_line_break_and_case() -> None:
    assert quote_found("the board declared a cash dividend", DOC)
    assert decide("a", "q", reply(0.9, "the board declared a cash dividend"), DOC).prediction == "yes"


def test_quote_from_another_document_does_not_verify() -> None:
    other = "Revenue fell."
    assert not quote_found("the board declared a cash dividend", other)
    assert decide("b", "q", reply(0.9, "the board declared a cash dividend"), other).prediction == "unsure"


@pytest.mark.parametrize("quote", ["", "   ", " \n\t "])
def test_blank_quote_never_verifies(quote: str) -> None:
    assert not quote_found(quote, DOC)
    assert decide("a", "q", reply(0.9, quote), DOC).prediction == "unsure"


@pytest.mark.parametrize("p,expected", [(0.5, "unsure"), (0.5000001, "unsure"), (0.4999999, "no"), (0, "no")])
def test_probability_thresholds(p: float, expected: str) -> None:
    # 0.5000001 is above 0.5 but has no quote, so it is unsure (quote_missing)
    assert decide("a", "q", reply(p), DOC).prediction == expected


def test_exact_half_is_unsure_not_quote_missing() -> None:
    pr = decide("a", "q", reply(0.5, "the board declared a cash dividend"), DOC)
    assert (pr.prediction, pr.quote_missing) == ("unsure", False)


# --- strict parsing -------------------------------------------------------------------

@pytest.mark.parametrize("raw", [
    '[0.9, null]',                                         # not an object
    '"yes"',
    'Sure: {"probability": 0.9, "quote": null}',            # text around it
    '{"probability": 0.9, "quote": null} thanks',
    '```json\n{"probability": 0.9, "quote": null}\n```',
    '{"probability": true, "quote": null}',                 # bool
    '{"probability": "0.9", "quote": null}',                # numeric string
    '{"probability": 1.01, "quote": null}',                 # outside 0..1
    '{"probability": -0.1, "quote": null}',
    '{"probability": NaN, "quote": null}',
    '{"probability": Infinity, "quote": null}',
    '{"probability": 1e400, "quote": null}',
    '{"probability": 1' + '0' * 400 + ', "quote": null}',   # huge int must not overflow
    '{"probability": 0.9, "quote": 5}',                     # quote neither string nor null
    '{"probability": 0.9, "quote": ["a"]}',
    '{"probability": 0.9}',                                 # missing key
    '{"probability": 0.9, "quote": null, "why": "x"}',      # extra key
    '{"probability": 0.9, "probability": 0.1, "quote": null}',  # duplicate key
    '',
    'not json',
])
def test_invalid_reply_forms(raw: str) -> None:
    assert parse_reply(raw) is None
    assert decide("a", "q", raw, DOC).prediction == "invalid"


def test_valid_replies_parse() -> None:
    assert parse_reply(' {"probability": 1, "quote": "x"}\n') is not None
    assert parse_reply('{"quote": null, "probability": 0}') is not None
    assert parse_reply(None) is None


def test_client_exception_is_invalid() -> None:
    class Boom:
        def complete(self, prompt: str) -> str:
            raise RuntimeError("down")

    preds = score_all({"a": DOC}, [Question("q", "?")], Boom())
    assert preds[0].prediction == "invalid"


def test_invalid_counts_wrong_and_skips_calibration() -> None:
    pr = decide("a", "q", "garbage", DOC)
    report = evaluate([pr], {("a", "q"): "no"})
    assert (report.correct, report.labeled) == (0, 1)
    assert [b.n for b in report.buckets] == [0, 0, 0] and report.ece is None


# --- calibration ----------------------------------------------------------------------

@pytest.mark.parametrize("p,index", [(0.5, 0), (0.69, 0), (0.7, 1), (0.3, 1), (0.89, 1), (0.9, 2), (0.1, 2), (1.0, 2), (0.0, 2)])
def test_bucket_edges(p: float, index: int) -> None:
    assert bucket_index(confidence(p)) == index


def test_named_buckets() -> None:
    assert BUCKETS == ((0.5, 0.7), (0.7, 0.9), (0.9, 1.0))
    buckets, _ = calibrate([(0.5, False), (0.7, True), (0.9, True)])
    assert [b.n for b in buckets] == [1, 1, 1]


def test_empty_bucket_prints_zero_and_adds_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    buckets, ece = calibrate([(0.95, True), (0.95, False)])
    assert [b.n for b in buckets] == [0, 0, 2]
    assert ece == pytest.approx(0.45)  # only the non-empty bucket: |0.95 - 0.5|
    from rubric_score.__main__ import render_text
    report = evaluate([], {})
    report.buckets, report.ece = buckets, ece
    text = render_text(report, [])
    assert "  [0.5, 0.7)     0         -        -" in text


def test_quote_missing_pair_is_a_calibration_miss() -> None:
    pr = decide("a", "q", reply(0.8, "invented"), DOC)
    report = evaluate([pr], {("a", "q"): "yes"})
    assert report.buckets[1].n == 1 and report.buckets[1].hit_rate == 0
    assert report.ece == pytest.approx(0.8)


def test_unlabeled_pairs_are_not_scored() -> None:
    preds = [decide("a", "q", reply(0.1), DOC), decide("b", "q", reply(0.1), DOC)]
    report = evaluate(preds, {("a", "q"): "no"})
    assert (report.correct, report.labeled) == (1, 1)


# --- bad input (exit 2) ---------------------------------------------------------------

def test_exit_2_unreadable_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = str(tmp_path / "nope")
    assert run_cli(capsys, "eval", str(DOCS), str(QUESTIONS), missing, "--fake")[0] == 2
    assert run_cli(capsys, "eval", str(DOCS), missing, str(LABELS), "--fake")[0] == 2
    assert run_cli(capsys, "eval", missing, str(QUESTIONS), str(LABELS), "--fake")[0] == 2
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff\xfe\x00")
    assert run_cli(capsys, "eval", str(DOCS), str(bad), str(LABELS), "--fake")[0] == 2


def test_exit_2_empty_docs_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "empty").mkdir()
    (tmp_path / "empty" / "notes.md").write_text("not a .txt", encoding="utf-8")
    code, _, err = run_cli(capsys, "eval", str(tmp_path / "empty"), str(QUESTIONS), str(LABELS), "--fake")
    assert code == 2 and "no .txt documents" in err


def test_exit_2_duplicate_question_id(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    q = tmp_path / "q.json"
    q.write_text(json.dumps([{"id": "going_concern", "text": "a?"}, {"id": "going_concern", "text": "b?"}]))
    code, _, err = run_cli(capsys, "eval", str(DOCS), str(q), str(LABELS), "--fake")
    assert code == 2 and "duplicate question id" in err


@pytest.mark.parametrize("row,message", [
    ("nosuchdoc,going_concern,yes", "unknown document"),
    ("alder-point,nosuchq,yes", "unknown question"),
    ("alder-point,going_concern,maybe", "label must be yes or no"),
    ("alder-point,going_concern,no", "duplicate label"),
])
def test_exit_2_bad_label_rows(tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str, message: str) -> None:
    lab = tmp_path / "labels.csv"
    lab.write_text(LABELS.read_text(encoding="utf-8") + row + "\n", encoding="utf-8")
    code, _, err = run_cli(capsys, "eval", str(DOCS), str(QUESTIONS), str(lab), "--fake")
    assert code == 2 and message in err


def test_exit_2_missing_label_column(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lab = tmp_path / "labels.csv"
    lab.write_text("doc,question_id\nalder-point,going_concern\n", encoding="utf-8")
    code, _, err = run_cli(capsys, "eval", str(DOCS), str(QUESTIONS), str(lab), "--fake")
    assert code == 2 and "label" in err


def test_exit_2_without_fake(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(capsys, "eval", str(DOCS), str(QUESTIONS), str(LABELS))[0] == 2


# --- score subcommand -------------------------------------------------------------------

def test_score_works_without_labels(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import shutil
    docs = tmp_path / "docs"
    shutil.copytree(DOCS, docs)
    q = tmp_path / "questions.json"
    shutil.copy(QUESTIONS, q)
    assert not list(tmp_path.rglob("*.csv"))
    code, out, _ = run_cli(capsys, "score", str(docs), str(q), "--fake")
    rows = json.loads(out)
    assert code == 0 and len(rows) == 25
    first = rows[0]
    assert (first["doc"], first["question_id"], first["prediction"]) == ("alder-point", "going_concern", "yes")
    assert sum(r["quote_missing"] for r in rows) == 2


def test_ece_exactly_at_max_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                   capsys: pytest.CaptureFixture[str]) -> None:
    # 20 pairs at p=0.85, 14 right: ECE is 0.15 (0.15000000000000002 in floats) and must pass
    docs = {f"d{i:02}": "The alpha clause applies." for i in range(20)}
    labels = [(f"d{i:02}", "q1", "yes" if i < 14 else "no") for i in range(20)]
    use_fake(monkeypatch, ConstantClient(reply(0.85, "alpha clause")))
    d, q, lab = make_case(tmp_path, docs, labels)
    code, out, _ = run_cli(capsys, "eval", str(d), str(q), str(lab), "--fake", "--json", "--min-accuracy", "0.5")
    assert json.loads(out)["ece"] == pytest.approx(0.15)
    assert code == 0
    code, _, _ = run_cli(capsys, "eval", str(d), str(q), str(lab), "--fake", "--min-accuracy", "0.5",
                         "--max-ece", "0.149")
    assert code == 1


def test_exit_2_oversized_csv_field(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lab = tmp_path / "labels.csv"
    lab.write_text("doc,question_id,label\n\"" + "x" * 200_000 + "\",going_concern,yes\n", encoding="utf-8")
    code, _, err = run_cli(capsys, "eval", str(DOCS), str(QUESTIONS), str(lab), "--fake")
    assert code == 2 and "not valid CSV" in err
