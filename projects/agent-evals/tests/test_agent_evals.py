"""agent-evals tests over synthetic recorded runs. Offline only."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agent_evals.__main__ import main
from agent_evals.layers import numbers, score_recovery, score_result_use, score_selection
from agent_evals.report import LAYERS, build_report, score_run
from agent_evals.run import RunFormatError, load_runs, parse_run
from agent_evals.schema_check import validate

FIXTURES = Path(__file__).parent / "fixtures" / "runs.jsonl"
TOOLS = {"lookup": {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]},
         "backup": {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}}


def _runs() -> dict[str, Any]:
    return {r.id: r for r in load_runs(FIXTURES)}


def _layer_passes(run_id: str) -> dict[str, bool]:
    rep = score_run(_runs()[run_id])
    return {name: rep.layer(name).passed for name in LAYERS}


def _run(messages: list[dict[str, Any]], expected: list[str], max_retries: int = 2) -> Any:
    return parse_run({"id": "t", "tools": TOOLS, "expected_tools": expected,
                      "max_retries": max_retries, "messages": messages})


def _call(cid: str, name: str, q: str) -> dict[str, Any]:
    return {"role": "assistant", "tool_calls": [{"id": cid, "name": name, "arguments": {"q": q}}]}


def _res(cid: str, content: str, err: bool = False) -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": cid, "content": content, "is_error": err}


USER = {"role": "user", "content": "question"}
ANSWER = {"role": "assistant", "content": "done"}


# --- Done-check scenarios on the fixture -----------------------------------

def test_clean_run_passes_all_four_layers() -> None:
    assert _layer_passes("clean") == dict.fromkeys(LAYERS, True)


def test_invented_number_fails_result_use_only() -> None:
    assert _layer_passes("invented-number") == {
        "selection": True, "arguments": True, "result_use": False, "recovery": True}
    assert score_run(_runs()["invented-number"]).result_use.detail == ("number not in any tool result: $75",)


def test_over_eager_call_lowers_selection_f1() -> None:
    runs = _runs()
    with_eager = build_report(list(runs.values()))["summary"]["selection_f1"]
    without = build_report([r for r in runs.values() if r.id != "over-eager"])["summary"]["selection_f1"]
    assert with_eager < without == 1.0
    assert _layer_passes("over-eager")["selection"] is False
    assert score_selection(runs["no-tool-ok"]).passed


def test_repeating_failing_call_past_limit_fails_recovery() -> None:
    assert _layer_passes("retry-loop") == {
        "selection": True, "arguments": True, "result_use": True, "recovery": False}
    assert any("exceeds the limit of 2" in d for d in score_run(_runs()["retry-loop"]).recovery.detail)


def test_changed_arguments_and_fallback_recover() -> None:
    assert _layer_passes("recovers-with-new-args")["recovery"] is True
    assert _layer_passes("falls-back") == dict.fromkeys(LAYERS, True)


def test_bad_arguments_fail_argument_layer_with_reasons() -> None:
    detail = score_run(_runs()["bad-arguments"]).arguments.detail
    assert _layer_passes("bad-arguments")["arguments"] is False
    assert any("'k' not in" in d for d in detail) and any("unexpected 'days'" in d for d in detail)


def test_summary_values() -> None:
    s = build_report(load_runs(FIXTURES))["summary"]
    assert s == {"runs": 8, "runs_passed": 3, "selection_f1": 0.9333, "argument_validity": 0.8333,
                 "result_use_pass_rate": 0.75, "recovery_pass_rate": 0.6667}


# --- selection --------------------------------------------------------------

def test_selection_partial_f1() -> None:
    run = _run([USER, _call("c1", "lookup", "x"), _res("c1", "ok"), ANSWER], ["lookup", "backup"])
    result = score_selection(run)
    assert (result.score, result.passed, result.detail) == (0.6667, False, ("missing call: backup",))


def test_selection_counts_tool_names_once() -> None:
    run = _run([USER, _call("c1", "lookup", "x"), _res("c1", "ok"), _call("c2", "lookup", "y"),
                _res("c2", "ok"), ANSWER], ["lookup"])
    assert score_selection(run).score == 1.0


# --- arguments --------------------------------------------------------------

@pytest.mark.parametrize(
    ("value", "schema", "ok"),
    [
        ({"n": 3}, {"type": "object", "properties": {"n": {"type": "integer"}}}, True),
        ({"n": True}, {"type": "object", "properties": {"n": {"type": "integer"}}}, False),
        ({"n": 2.5}, {"type": "object", "properties": {"n": {"type": "integer"}}}, False),
        ({"n": 0}, {"type": "object", "properties": {"n": {"type": "number", "minimum": 1}}}, False),
        ({}, {"type": "object", "required": ["n"]}, False),
        ("x", {"type": "object"}, False),
        (["a", 1], {"type": "array", "items": {"type": "string"}}, False),
        ("", {"type": "string", "minLength": 1}, False),
        (None, {"type": "null"}, True),
    ],
)
def test_schema_validator(value: Any, schema: dict[str, Any], ok: bool) -> None:
    assert (validate(value, schema) == []) is ok


def test_unknown_tool_is_invalid_arguments() -> None:
    run = _run([USER, _call("c1", "delete_all", "x"), _res("c1", "ok"), ANSWER], ["lookup"])
    rep = score_run(run)
    assert rep.arguments.passed is False and "unknown tool" in rep.arguments.detail[0]


# --- result use -------------------------------------------------------------

def test_number_formats_share_a_value() -> None:
    assert [v for _, v in numbers("$1,200 and 1200.00 and 45%")] == [1200.0, 1200.0, 45.0]


def test_identifiers_are_not_numbers() -> None:
    assert numbers("unit 4B, call c1, item B3") == []


def test_numbers_from_the_user_message_may_be_repeated() -> None:
    msgs = [{"role": "user", "content": "Is 30 days enough?"}, _call("c1", "lookup", "notice"),
            _res("c1", "notice period: 60 days"), {"role": "assistant", "content": "No: 60 days, not 30."}]
    assert score_result_use(_run(msgs, ["lookup"])).passed


def test_answer_without_numbers_is_not_applicable() -> None:
    assert score_result_use(_run([USER, ANSWER], [])).score is None


# --- recovery ---------------------------------------------------------------

def test_retries_within_limit_pass() -> None:
    msgs = [USER, _call("c1", "lookup", "x"), _res("c1", "timeout", True),
            _call("c2", "lookup", "x"), _res("c2", "timeout", True),
            _call("c3", "lookup", "x"), _res("c3", "ok"), ANSWER]
    result = score_recovery(_run(msgs, ["lookup"], max_retries=2))
    assert result.passed and "repeated the same failing call unchanged" in result.detail[0]


def test_changed_arguments_still_count_toward_the_limit() -> None:
    msgs = [USER] + [m for i in range(3) for m in (_call(f"c{i}", "lookup", f"q{i}"), _res(f"c{i}", "bad", True))]
    msgs.append(ANSWER)
    assert not score_recovery(_run(msgs, ["lookup"], max_retries=1)).passed


def test_success_resets_the_streak() -> None:
    msgs = [USER, _call("c1", "lookup", "a"), _res("c1", "bad", True), _call("c2", "lookup", "b"), _res("c2", "ok"),
            _call("c3", "lookup", "c"), _res("c3", "bad", True), _call("c4", "lookup", "d"), _res("c4", "ok"), ANSWER]
    assert score_recovery(_run(msgs, ["lookup"], max_retries=1)).passed


def test_giving_up_silently_after_error_fails() -> None:
    msgs = [USER, _call("c1", "lookup", "x"), _res("c1", "timeout", True)]
    result = score_recovery(_run(msgs, ["lookup"]))
    assert not result.passed and "without a final answer" in result.detail[-1]


def test_stopping_with_an_answer_after_error_passes() -> None:
    msgs = [USER, _call("c1", "lookup", "x"), _res("c1", "timeout", True), ANSWER]
    assert score_recovery(_run(msgs, ["lookup"], max_retries=0)).passed


def test_zero_retry_limit_fails_any_retry() -> None:
    msgs = [USER, _call("c1", "lookup", "x"), _res("c1", "bad", True), _call("c2", "backup", "x"),
            _res("c2", "bad", True), ANSWER]
    assert not score_recovery(_run(msgs, ["lookup"], max_retries=0)).passed


# --- format errors and CLI --------------------------------------------------

@pytest.mark.parametrize(
    "data",
    [
        [1],
        {"id": "x", "messages": "hi", "expected_tools": []},
        {"id": "x", "messages": [], "expected_tools": "lookup"},
        {"id": "x", "messages": [], "expected_tools": [], "max_retries": -1},
        {"id": "x", "messages": [], "expected_tools": [], "max_retries": True},
        {"id": "x", "messages": [_res("zz", "ok")], "expected_tools": []},
        {"id": "x", "messages": [{"role": "assistant", "tool_calls": [{"id": "c1"}]}], "expected_tools": []},
        {"id": "x", "messages": ["text"], "expected_tools": []},
    ],
)
def test_parse_rejects_malformed_runs(data: Any) -> None:
    with pytest.raises(RunFormatError):
        parse_run(data)


def test_cli_json_report(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["report", str(FIXTURES), "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["summary"]["runs"] == 8
    clean = next(r for r in out["runs"] if r["id"] == "clean")
    assert clean["passed"] and set(LAYERS) <= set(clean)


def test_cli_text_report_and_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "good.jsonl"
    good.write_text(FIXTURES.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
    assert main(["report", str(good)]) == 0
    assert "runs 1/1 passed" in capsys.readouterr().out
    bad = tmp_path / "bad.jsonl"
    bad.write_text("{not json\n", encoding="utf-8")
    assert main(["report", str(bad)]) == 2
    assert main(["report", str(tmp_path / "missing.jsonl")]) == 2


# --- review round 1 ---------------------------------------------------------

def test_compact_json_arrays_are_read_as_separate_numbers() -> None:
    msgs = [USER, _call("c1", "lookup", "x"), _res("c1", '{"payments":[950,950,950],"total":2850}'),
            {"role": "assistant", "content": "You paid $950 three times, $2,850 in total."}]
    assert score_result_use(_run(msgs, ["lookup"])).passed


def test_bad_thousands_grouping_is_not_a_number() -> None:
    assert numbers("1,20") == []
    assert [v for _, v in numbers("1,200 and 12,345,678")] == [1200.0, 12345678.0]


@pytest.mark.parametrize(
    ("text", "values"),
    [("rate 1.2e-05.", [1.2e-05]), ("down -3 today", [-3.0]), ("on 2026-12-10", [2026.0]), ("was 7.", [7.0])],
)
def test_number_edge_cases(text: str, values: list[float]) -> None:
    assert [v for _, v in numbers(text)][: len(values)] == values


def test_percent_matches_a_fraction_in_the_source() -> None:
    msgs = [USER, _call("c1", "lookup", "x"), _res("c1", '{"occupancy": 0.45}'),
            {"role": "assistant", "content": "Occupancy is 45%."}]
    assert score_result_use(_run(msgs, ["lookup"])).passed


def test_interleaved_successes_do_not_hide_a_repeated_failing_call() -> None:
    msgs = [USER]
    for i in range(6):
        msgs += [_call(f"f{i}", "lookup", "x"), _res(f"f{i}", "timeout", True),
                 _call(f"s{i}", "backup", f"y{i}"), _res(f"s{i}", "ok")]
    msgs.append(ANSWER)
    result = score_recovery(_run(msgs, ["lookup", "backup"], max_retries=2))
    assert not result.passed and any("identical retry 3 exceeds" in d for d in result.detail)


def test_parallel_failed_calls_are_one_attempt() -> None:
    parallel = {"role": "assistant", "tool_calls": [
        {"id": f"p{i}", "name": "lookup", "arguments": {"q": f"q{i}"}} for i in range(4)]}
    msgs = [USER, parallel] + [_res(f"p{i}", "bad", True) for i in range(4)] + [ANSWER]
    assert score_recovery(_run(msgs, ["lookup"], max_retries=0)).passed


def test_identical_call_that_later_succeeds_is_no_longer_failing() -> None:
    msgs = [USER, _call("c1", "lookup", "x"), _res("c1", "timeout", True), _call("c2", "lookup", "x"), _res("c2", "ok"),
            _call("c3", "lookup", "x"), _res("c3", "ok"), _call("c4", "lookup", "x"), _res("c4", "ok"), ANSWER]
    assert score_recovery(_run(msgs, ["lookup"], max_retries=1)).passed


@pytest.mark.parametrize(
    "messages",
    [
        [_call("c1", "lookup", "x"), _res("c1", "bad", True), _call("c1", "lookup", "y"), _res("c1", "bad", True)],
        [{"role": "assistant", "tool_calls": [{"name": "lookup", "arguments": {"q": "x"}}]}],
        [_call("c1", "lookup", "x"), _res("c1", "ok"), _res("c1", "ok")],
        [_call("c1", "lookup", "x")],
        [_call("c1", "lookup", "x"), {"role": "tool", "tool_call_id": {"a": 1}, "content": "ok"}],
    ],
)
def test_mis_joinable_runs_are_format_errors(messages: list[dict[str, Any]]) -> None:
    with pytest.raises(RunFormatError):
        _run([USER, *messages, ANSWER], ["lookup"])


@pytest.mark.parametrize(
    ("value", "schema", "ok"),
    [
        ({"a": 1}, {"type": "object", "properties": {"a": True}}, True),
        ({"a": 1}, {"type": "object", "properties": {"a": False}}, False),
        (True, {"enum": [1]}, False),
        (1.0, {"enum": [1]}, True),
        (None, {"type": ["string", "null"]}, True),
        (3, {"type": ["string", "null"]}, False),
        ({"x": 5}, {"type": "object", "additionalProperties": {"type": "string"}}, False),
        ({"a": 1}, {"type": "object", "required": 5, "properties": []}, True),
    ],
)
def test_schema_validator_review_cases(value: Any, schema: Any, ok: bool) -> None:
    assert (validate(value, schema) == []) is ok


def test_boolean_tool_schema_is_a_known_tool() -> None:
    run = parse_run({"id": "b", "tools": {"anything": True}, "expected_tools": ["anything"], "messages": [
        USER, {"role": "assistant", "tool_calls": [{"id": "c1", "name": "anything", "arguments": {}}]},
        _res("c1", "ok"), ANSWER]})
    assert score_run(run).arguments.passed


def test_cli_bad_input_exits_2_with_line_number(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n", encoding="utf-8")
    assert main(["report", str(empty)]) == 2
    binary = tmp_path / "bin.jsonl"
    binary.write_bytes(b"\xff\xfe\x00bad")
    assert main(["report", str(binary)]) == 2
    weird = tmp_path / "weird.jsonl"
    weird.write_text('{"id": "w", "expected_tools": [], "messages": [1]}\n', encoding="utf-8")
    capsys.readouterr()
    assert main(["report", str(weird)]) == 2
    assert "weird.jsonl:1:" in capsys.readouterr().err
