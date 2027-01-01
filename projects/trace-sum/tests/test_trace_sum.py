"""Synthetic spans only: invented trace ids, span ids and tool names."""
from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest

from trace_sum.__main__ import main
from trace_sum.spans import median, read_spans, rounded, slowest, summarize

FIX = Path(__file__).parent / "fixtures"


def span(span_id: str, name: str = "search", dur: int = 100, status: str = "ok", trace: str = "t1",
         start: int = 0, **extra: object) -> dict[str, object]:
    return {"trace_id": trace, "span_id": span_id, "name": name, "start_ms": start, "end_ms": start + dur,
            "status": status, **extra}


def with_field(field: str, value: object) -> dict[str, object]:
    return {**span("a"), field: value}


def jsonl(*spans: dict[str, object]) -> str:
    return "".join(json.dumps(s) + "\n" for s in spans)


def run(tmp_path: Path, text: str, *flags: str, capsys=None) -> tuple[int, str, str]:
    f = tmp_path / "spans.jsonl"
    f.write_text(text, encoding="utf-8")
    try:
        code = main(["summarize", str(f), *flags])
    except SystemExit as e:  # argparse errors
        code = e.code
    out, err = capsys.readouterr() if capsys else ("", "")
    return code, out, err


def as_json(tmp_path: Path, text: str, capsys, *flags: str) -> dict:
    code, out, _ = run(tmp_path, text, "--json", *flags, capsys=capsys)
    assert code in (0, 1)
    return json.loads(out)


def row(data: dict, name: str) -> dict:
    return next(r for r in data["names"] if r["name"] == name)


# --- numbers, by value --------------------------------------------------------


def test_median_even_count_is_mean_of_middle_two(tmp_path, capsys):
    data = as_json(tmp_path, jsonl(span("a", dur=300), span("b", dur=100)), capsys)
    assert row(data, "search")["median_ms"] == 200.0


def test_median_odd_count_is_middle_value(tmp_path, capsys):
    data = as_json(tmp_path, jsonl(span("a", dur=30), span("b", dur=10), span("c", dur=20)), capsys)
    assert row(data, "search")["median_ms"] == 20.0


def test_median_half_value_is_exact():
    assert median([1, 2]) == Fraction(3, 2)
    assert rounded(median([1, 2]), 1) == "1.5"


def test_one_error_in_three_calls_prints_0_333(tmp_path, capsys):
    code, out, _ = run(tmp_path, jsonl(span("a"), span("b", status="error"), span("c")), capsys=capsys)
    assert code == 0
    header, line = out.splitlines()[:2]
    assert header.split() == ["name", "calls", "errors", "error_rate", "median_ms", "max_ms"]
    assert line.split() == ["search", "3", "1", "0.333", "100.0", "100"]


def test_rounding_is_half_up_and_exact():
    assert rounded(Fraction(1, 16), 3) == "0.063"  # binary float formatting would give 0.062
    assert rounded(Fraction(2, 3), 3) == "0.667"
    assert rounded(Fraction(10**40 + 1, 2), 1) == f"{(10**40) // 2}.5"  # no Decimal precision limit


def test_names_sorted_and_max_ms(tmp_path, capsys):
    text = jsonl(span("a", "write", dur=5), span("b", "fetch", dur=70), span("c", "fetch", dur=30))
    data = as_json(tmp_path, text, capsys)
    assert [r["name"] for r in data["names"]] == ["fetch", "write"]
    assert row(data, "fetch") == {"name": "fetch", "calls": 2, "errors": 0, "error_rate": 0.0,
                                  "median_ms": 50.0, "max_ms": 70}


def test_zero_duration_span_is_accepted(tmp_path, capsys):
    data = as_json(tmp_path, jsonl(span("a", dur=0, start=40)), capsys)
    assert row(data, "search")["median_ms"] == 0.0 and row(data, "search")["max_ms"] == 0


# --- --max-error-rate ------------------------------------------------------------


def test_rate_exactly_at_limit_exits_0(tmp_path, capsys):
    code, out, _ = run(tmp_path, jsonl(span("a"), span("b", status="error")), "--max-error-rate", "0.5", capsys=capsys)
    assert code == 0 and "over max error rate" not in out


def test_rate_over_limit_exits_1(tmp_path, capsys):
    text = jsonl(span("a"), span("b", status="error"), span("c", status="error"))
    code, out, _ = run(tmp_path, text, "--max-error-rate", "0.5", capsys=capsys)
    assert code == 1
    assert "0.667" in out and out.rstrip().endswith("over max error rate 0.5: search")


def test_limit_compares_exact_rate_not_printed_rate(tmp_path, capsys):
    # 1/3 prints as 0.333 but is greater than 0.333
    code, _, _ = run(tmp_path, jsonl(span("a"), span("b", status="error"), span("c")), "--max-error-rate", "0.333",
                     capsys=capsys)
    assert code == 1


def test_only_the_offending_name_is_listed(tmp_path, capsys):
    text = jsonl(span("a", "fetch", status="error"), span("b", "write"))
    data = as_json(tmp_path, text, capsys, "--max-error-rate", "0")
    assert data["over_max_error_rate"] == ["fetch"] and data["max_error_rate"] == 0.0


def test_limit_of_one_never_fails(tmp_path, capsys):
    code, _, _ = run(tmp_path, jsonl(span("a", status="error")), "--max-error-rate", "1", capsys=capsys)
    assert code == 0


@pytest.mark.parametrize("good", ["0", "1", "0.5", ".5", "5e-1", "1.0"])
def test_rate_forms_accepted(tmp_path, capsys, good):
    code, _, _ = run(tmp_path, jsonl(span("a")), "--max-error-rate", good, capsys=capsys)
    assert code == 0


# --- --slowest --------------------------------------------------------------------


def test_slowest_ties_by_span_id(tmp_path, capsys):
    text = jsonl(span("b", dur=500), span("a", dur=500), span("c", dur=10))
    data = as_json(tmp_path, text, capsys, "--slowest", "2")
    assert [s["span_id"] for s in data["slowest"]] == ["a", "b"]


def test_slowest_default_three_longest_first(tmp_path, capsys):
    text = jsonl(*(span(f"s{d}", dur=d) for d in (40, 10, 50, 20, 30)))
    data = as_json(tmp_path, text, capsys)
    assert [s["duration_ms"] for s in data["slowest"]] == [50, 40, 30]


def test_slowest_more_than_spans_lists_all(tmp_path, capsys):
    data = as_json(tmp_path, jsonl(span("a")), capsys, "--slowest", "5")
    assert len(data["slowest"]) == 1


def test_slowest_same_span_id_ties_by_trace():
    spans = read_spans(jsonl(span("a", dur=9, trace="t2"), span("a", dur=9, trace="t1")))
    assert [s.trace_id for s in slowest(spans, 2)] == ["t1", "t2"]


def test_slowest_table_is_printed(tmp_path, capsys):
    code, out, _ = run(tmp_path, jsonl(span("b", dur=500), span("a", dur=500)), capsys=capsys)
    lines = out.splitlines()
    i = lines.index("slowest 2:")
    assert lines[i + 1].split() == ["duration_ms", "trace_id", "span_id", "name", "line"]
    assert [ln.split()[2] for ln in lines[i + 2:i + 4]] == ["a", "b"]


# --- ids, blank lines, --json -------------------------------------------------------


def test_same_span_id_in_two_traces_is_accepted(tmp_path, capsys):
    code, _, _ = run(tmp_path, jsonl(span("a", trace="t1"), span("a", trace="t2")), capsys=capsys)
    assert code == 0


def test_blank_lines_between_spans_are_skipped(tmp_path, capsys):
    text = "\n" + json.dumps(span("a")) + "\n\n   \n\t\n" + json.dumps(span("b")) + "\n\n"
    data = as_json(tmp_path, text, capsys)
    assert row(data, "search")["calls"] == 2


def test_line_numbers_count_blank_lines(tmp_path, capsys):
    text = "\n\n" + json.dumps(span("a")) + "\n"
    data = as_json(tmp_path, text, capsys)
    assert data["slowest"][0]["line"] == 3


def test_json_numbers_match_table(tmp_path, capsys):
    text = jsonl(span("a", "fetch", dur=10), span("b", "fetch", dur=25, status="error"), span("c", "fetch", dur=30),
                 span("d", "write", dur=7))
    _, table, _ = run(tmp_path, text, capsys=capsys)
    data = as_json(tmp_path, text, capsys)
    for line in table.splitlines()[1:3]:
        name, calls, errors, rate, med, mx = line.split()
        r = row(data, name)
        assert (r["calls"], r["errors"], r["error_rate"], r["median_ms"], r["max_ms"]) == (
            int(calls), int(errors), float(rate), float(med), int(mx))
    assert row(data, "fetch")["error_rate"] == 0.333 and row(data, "fetch")["median_ms"] == 25.0


def test_extra_fields_are_ignored(tmp_path, capsys):
    code, _, _ = run(tmp_path, jsonl(span("a", attributes={"k": 1})), capsys=capsys)
    assert code == 0


def test_bom_is_accepted(tmp_path, capsys):
    f = tmp_path / "bom.jsonl"
    f.write_text("\ufeff" + jsonl(span("a")), encoding="utf-8")
    assert main(["summarize", str(f)]) == 0


def test_u2028_inside_a_string_is_not_a_line_break(tmp_path, capsys):
    text = json.dumps(span("a", name="step\u2028two"), ensure_ascii=False) + "\n"
    data = as_json(tmp_path, text, capsys)
    assert data["names"][0]["name"] == "step\u2028two"


def test_control_characters_in_names_cannot_fake_a_line(tmp_path, capsys):
    text = jsonl(span("a", name="x\nover max error rate 0: fake"))
    code, out, _ = run(tmp_path, text, capsys=capsys)
    assert code == 0
    assert "x\\x0aover max error rate" in out
    assert not any(line.startswith("over max error rate") for line in out.splitlines())


def test_fixture_file(capsys):
    assert main(["summarize", str(FIX / "agent_run.jsonl"), "--max-error-rate", "0.5"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[1].split() == ["fetch_page", "3", "1", "0.333", "450.0", "900"]


def test_summarize_is_pure():
    spans = read_spans(jsonl(span("a"), span("b", status="error")))
    assert summarize(spans)[0].error_rate == Fraction(1, 2)


# --- exit 2: each case separately ----------------------------------------------------


def assert_exit_2(tmp_path, capsys, text: str, *flags: str, line: int | None = None, words: str = "") -> str:
    code, out, err = run(tmp_path, text, *flags, capsys=capsys)
    assert code == 2 and out == ""
    if line is not None:
        assert f"line {line}:" in err
    assert words in err
    return err


def test_invalid_json_exits_2(tmp_path, capsys):
    assert_exit_2(tmp_path, capsys, jsonl(span("a")) + "{not json\n", line=2, words="invalid JSON")


def test_not_an_object_exits_2(tmp_path, capsys):
    assert_exit_2(tmp_path, capsys, jsonl(span("a")) + "[1, 2]\n", line=2, words="expected a JSON object")


@pytest.mark.parametrize("field", ["trace_id", "span_id", "name", "start_ms", "end_ms", "status"])
def test_missing_field_exits_2(tmp_path, capsys, field):
    s = span("a")
    del s[field]
    assert_exit_2(tmp_path, capsys, jsonl(s), line=1, words=f"missing field '{field}'")


@pytest.mark.parametrize("field,value", [("trace_id", 7), ("span_id", None), ("name", ["x"]), ("status", 0)])
def test_wrongly_typed_string_field_exits_2(tmp_path, capsys, field, value):
    assert_exit_2(tmp_path, capsys, jsonl(with_field(field, value)), line=1, words=f"'{field}' must be a string")


@pytest.mark.parametrize("field", ["trace_id", "span_id", "name"])
@pytest.mark.parametrize("value", ["", "   "])
def test_empty_id_or_name_exits_2(tmp_path, capsys, field, value):
    assert_exit_2(tmp_path, capsys, jsonl(with_field(field, value)), line=1, words="must not be empty")


def test_start_ms_true_exits_2(tmp_path, capsys):
    s = span("a")
    s["start_ms"] = True
    assert_exit_2(tmp_path, capsys, jsonl(s), line=1, words="'start_ms' must be an integer")


@pytest.mark.parametrize("value", [1.5, 100.0, "100", None])
def test_non_integer_end_ms_exits_2(tmp_path, capsys, value):
    s = span("a")
    s["end_ms"] = value
    assert_exit_2(tmp_path, capsys, jsonl(s), line=1, words="'end_ms' must be an integer")


def test_end_before_start_exits_2(tmp_path, capsys):
    s = span("a")
    s["start_ms"], s["end_ms"] = 50, 49
    assert_exit_2(tmp_path, capsys, jsonl(s), line=1, words="end_ms is before start_ms")


@pytest.mark.parametrize("status", ["ERROR", "Ok", "failed", " ok"])
def test_status_not_exactly_ok_or_error_exits_2(tmp_path, capsys, status):
    assert_exit_2(tmp_path, capsys, jsonl(span("a", status=status)), line=1, words="status must be exactly")


def test_duplicate_span_in_one_trace_exits_2(tmp_path, capsys):
    err = assert_exit_2(tmp_path, capsys, jsonl(span("a"), span("b"), span("a", dur=5)), line=3, words="duplicate span_id")
    assert "first on line 1" in err


def test_duplicate_json_key_exits_2(tmp_path, capsys):
    raw = '{"trace_id": "t1", "span_id": "a", "name": "n", "start_ms": 0, "end_ms": 5, "end_ms": 1, "status": "ok"}\n'
    assert_exit_2(tmp_path, capsys, raw, line=1, words="duplicate key 'end_ms'")


def test_empty_file_exits_2(tmp_path, capsys):
    assert_exit_2(tmp_path, capsys, "", words="no spans")


def test_only_blank_lines_exits_2(tmp_path, capsys):
    assert_exit_2(tmp_path, capsys, "\n   \n\t\n\n", words="no spans")


@pytest.mark.parametrize("bad", ["1.5", "-0.1", "abc", "nan", "inf", "1/2", "", "0x1", "0_5"])
def test_bad_max_error_rate_exits_2(tmp_path, capsys, bad):
    code, out, err = run(tmp_path, jsonl(span("a")), "--max-error-rate", bad, capsys=capsys)
    assert code == 2 and out == "" and "--max-error-rate" in err


@pytest.mark.parametrize("bad", ["0", "-1", "1.5", "two"])
def test_slowest_below_one_exits_2(tmp_path, capsys, bad):
    code, out, err = run(tmp_path, jsonl(span("a")), "--slowest", bad, capsys=capsys)
    assert code == 2 and out == "" and "--slowest" in err


def test_missing_file_exits_2(tmp_path, capsys):
    assert main(["summarize", str(tmp_path / "nope.jsonl")]) == 2


def test_invalid_utf8_exits_2(tmp_path, capsys):
    f = tmp_path / "bad.jsonl"
    f.write_bytes(b'{"name": "\xff"}\n')
    assert main(["summarize", str(f)]) == 2


# --- review round 1: input that crashed, hung or drifted --------------------------------


@pytest.mark.parametrize("const", ["NaN", "Infinity", "-Infinity"])
def test_nan_or_infinity_anywhere_exits_2(tmp_path, capsys, const):
    raw = json.dumps(span("a"))[:-1] + f', "x": {const}}}\n'
    assert_exit_2(tmp_path, capsys, raw, line=1, words="invalid JSON")


def test_deep_nesting_exits_2_not_a_traceback(tmp_path, capsys):
    assert_exit_2(tmp_path, capsys, jsonl(span("a")) + "[" * 200000 + "\n", line=2, words="invalid JSON")


@pytest.mark.parametrize("field", ["trace_id", "span_id", "name", "status"])
def test_lone_surrogate_exits_2(tmp_path, capsys, field):
    raw = json.dumps(with_field(field, "x\ud800"))  # ensure_ascii writes it as \\ud800
    assert "\\ud800" in raw
    assert_exit_2(tmp_path, capsys, raw + "\n", line=1, words="unpaired surrogate")


def test_paired_surrogates_are_fine(tmp_path, capsys):
    data = as_json(tmp_path, jsonl(span("a", name="tool \U0001F600")), capsys)
    assert data["names"][0]["name"] == "tool \U0001F600"


@pytest.mark.parametrize("field,value", [("end_ms", 10**15 + 1), ("start_ms", -(10**15) - 1)])
def test_timestamp_out_of_range_exits_2(tmp_path, capsys, field, value):
    assert_exit_2(tmp_path, capsys, jsonl(with_field(field, value)), line=1, words="must be between")


def test_huge_integer_literal_exits_2(tmp_path, capsys):
    raw = json.dumps(span("a"))[:-1].replace('"end_ms": 100', '"end_ms": ' + "9" * 4400) + "}\n"
    assert "9" * 4400 in raw
    assert_exit_2(tmp_path, capsys, raw, line=1, words="invalid JSON")


def test_widest_range_keeps_json_equal_to_table(tmp_path, capsys):
    lo, hi = -(10**15), 10**15
    text = jsonl(span("a", dur=hi - lo, start=lo), span("b", dur=hi - lo - 1, start=lo))
    _, table, _ = run(tmp_path, text, capsys=capsys)
    assert table.splitlines()[1].split()[4] == "1999999999999999.5"
    data = as_json(tmp_path, text, capsys)
    assert data["names"][0]["median_ms"] == float("1999999999999999.5") == 1999999999999999.5
    assert repr(data["names"][0]["median_ms"]) == "1999999999999999.5"


@pytest.mark.parametrize("bad", ["1e999999999", "1e-999999999", "0." + "0" * 31 + "1", "1e1000"])
def test_huge_rate_text_exits_2_fast(tmp_path, capsys, bad):
    code, out, err = run(tmp_path, jsonl(span("a")), "--max-error-rate", bad, capsys=capsys)
    assert code == 2 and out == "" and "--max-error-rate" in err


# --- review round 2: many keys, closed pipe, non-UTF-8 stdout, escapes, R text ------------

PROJECT = Path(__file__).parent.parent


def cli_subprocess(args: list[str], **env: str) -> "subprocess.Popen[bytes]":
    import os
    import subprocess
    import sys

    base = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}  # buffered, as in normal use
    return subprocess.Popen([sys.executable, "-m", "trace_sum", "summarize", *args], cwd=PROJECT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**base, **env})


def test_many_keys_on_one_line_is_fast(tmp_path, capsys):
    import time

    extra = {f"k{i}": 1 for i in range(100_000)}
    start = time.monotonic()
    code, _, _ = run(tmp_path, jsonl(span("a", **extra)), capsys=capsys)
    assert code == 0 and time.monotonic() - start < 5


def test_duplicate_key_found_among_many(tmp_path, capsys):
    raw = json.dumps(span("a", **{f"k{i}": 1 for i in range(1000)}))[:-1] + ', "k500": 2}\n'
    assert_exit_2(tmp_path, capsys, raw, line=1, words="duplicate key 'k500'")


def test_closed_pipe_keeps_exit_code_and_prints_no_traceback(tmp_path):
    f = tmp_path / "big.jsonl"
    f.write_text(jsonl(*(span(f"s{i}", name=f"tool{i:05d}") for i in range(20_000))), encoding="utf-8")
    proc = cli_subprocess([str(f)])
    proc.stdout.readline()
    proc.stdout.close()  # like `| head -1`
    err = proc.stderr.read()
    assert proc.wait(timeout=60) == 0
    assert b"Traceback" not in err


def test_ascii_stdout_does_not_crash(tmp_path):
    f = tmp_path / "cafe.jsonl"
    f.write_text(jsonl(span("a", name="caf\u00e9")), encoding="utf-8")
    proc = cli_subprocess([str(f)], PYTHONIOENCODING="ascii")
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0 and b"Traceback" not in err
    assert b"caf\\xe9" in out


@pytest.mark.parametrize("char,shown", [("\x9b", "\\x9b"), ("\x85", "\\x85"), ("\u2028", "\\u2028"),
                                        ("\u2029", "\\u2029"), ("\x1b", "\\x1b"), ("\x7f", "\\x7f")])
def test_c1_and_line_separators_are_escaped(tmp_path, capsys, char, shown):
    code, out, _ = run(tmp_path, jsonl(span("a", name=f"a{char}2J")), capsys=capsys)
    assert code == 0 and f"a{shown}2J" in out and char not in out


def test_over_message_shows_r_as_typed(tmp_path, capsys):
    r = "0.9999999999999999999999999"
    code, out, _ = run(tmp_path, jsonl(span("a", status="error")), "--max-error-rate", r, capsys=capsys)
    assert code == 1 and out.rstrip().endswith(f"over max error rate {r}: search")


@pytest.mark.parametrize("flags,code", [([], 0), (["--json"], 0), (["--max-error-rate", "0"], 1)])
def test_closed_pipe_with_small_buffered_output_keeps_exit_code(tmp_path, flags, code):
    # review round 3: small output is flushed at exit, outside the try, unless flushed in it
    f = tmp_path / "small.jsonl"
    f.write_text(jsonl(span("a", status="error")), encoding="utf-8")
    proc = cli_subprocess([str(f), *flags])
    proc.stdout.close()  # the reader is gone before the tool writes anything
    err = proc.stderr.read()
    assert proc.wait(timeout=60) == code
    assert b"BrokenPipeError" not in err and b"Traceback" not in err
