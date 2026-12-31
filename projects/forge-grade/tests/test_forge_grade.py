"""Synthetic Forge reports only: invented PR numbers and text, no real report."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from forge_grade.__main__ import main
from forge_grade.grade import grade, split_sections

FIX = Path(__file__).parent / "fixtures"
CLEAN = (FIX / "clean.txt").read_text(encoding="utf-8")
HEALTH_OK = "18 merged (12 build, 6 scout) of 18 opened this week."
URL = "https://github.com/example-org/forge-lab/pull/903"
ITEM_OK = f"- forge-lab #903 {URL} : proposal changes a protected rule file"


def statuses(text: str) -> dict[str, str]:
    return {r.id: r.status for r in grade(text)[0]}


def with_health(line: str) -> str:
    return CLEAN.replace(HEALTH_OK, line)


def with_item(*lines: str) -> str:
    return CLEAN.replace(ITEM_OK, "\n".join(lines))


def with_self_check(line: str) -> str:
    return CLEAN.replace("Self-check: 7/7", line)


# --- clean report -------------------------------------------------------------


def test_clean_report_passes_everything(capsys):
    assert statuses(CLEAN) == {"FG1": "PASS", "FG2": "PASS", "FG3": "PASS"}
    assert main([str(FIX / "clean.txt")]) == 0


def test_json_prints_one_status_per_check(capsys):
    assert main([str(FIX / "clean.txt"), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [(c["id"], c["status"]) for c in out["checks"]] == [("FG1", "PASS"), ("FG2", "PASS"), ("FG3", "PASS")]
    assert out["ok"] is True and out["self_check_disagrees"] is False


def test_sections_are_split_on_exact_heading_lines():
    sections, repeated = split_sections(CLEAN)
    assert repeated == set()
    assert list(sections) == ["Verdict", "Merged", "Sent back", "Needs Andrew", "Queue", "Health"]
    assert ITEM_OK in sections["Needs Andrew"]


# --- FG1 health arithmetic ------------------------------------------------------


@pytest.mark.parametrize("line, status", [
    ("19 merged (12 build, 7 scout) of 18 opened", "FAIL"),   # merged > opened
    ("18 merged (12 build, 6 scout) of 18 opened", "PASS"),   # boundary: merged == opened
    ("10 merged (6 build, 3 scout) of 12 opened", "FAIL"),    # 6 + 3 != 10
    ("0 merged (0 build, 0 scout) of 0 opened", "PASS"),
    ("18   merged (12 build,   6 scout) of 18 opened", "PASS"),  # padded whitespace collapses
    ("Health was fine this week.", "SKIP"),                    # pattern missing
])
def test_fg1_health_by_value(line, status):
    assert statuses(with_health(line))["FG1"] == status


def test_fg1_missing_health_section_is_skip():
    text = CLEAN.replace("\nHealth\n", "\nNotes\n")
    assert statuses(text)["FG1"] == "SKIP"


def test_fg1_long_whitespace_run_is_fast():
    start = time.perf_counter()
    statuses(with_health("18 merged" + " " * 3000 + "(12 build, 6 scout)" + " " * 3000 + "x"))
    assert time.perf_counter() - start < 1.0


def test_skip_is_not_a_pass(capsys):
    text = CLEAN.replace("\nHealth\n", "\nNotes\n")
    out = {r.id: r for r in grade(text)[0]}
    assert out["FG1"].status == "SKIP" and out["FG1"].status != "PASS"


# --- FG2 needs-andrew items ---------------------------------------------------


@pytest.mark.parametrize("line, status", [
    ("- forge-lab #903 github.com/example-org/forge-lab/pull/903 : proposal changes a protected rule", "FAIL"),
    (f"- forge-lab #903 {URL} : round 3", "FAIL"),
    (f"- forge-lab #903 {URL} : same as yesterday", "FAIL"),
    (f"- forge-lab #903 {URL} : No change", "FAIL"),
    (f"- forge-lab #903 {URL} : round three still failing checks", "FAIL"),   # banned start, 5 words
    (f"- forge-lab #903 {URL} : Same failure as before again", "FAIL"),      # case-insensitive
    (f"- forge-lab #903 {URL} : no change since Monday morning", "FAIL"),
    (f"- forge-lab #903 {URL} : needs owner decision", "FAIL"),              # 3 words
    (f"- forge-lab #903 {URL} : needs an owner decision", "PASS"),           # 4 words
    (f"- forge-lab #903 {URL} : Roundup of failing check", "PASS"),          # not the whole word
    (f"- forge-lab #903 {URL} : Samey wording in three reports", "PASS"),
    (f"- forge-lab #903 {URL} proposal changes a protected rule", "FAIL"),   # no ' : ' ending
    (f"- forge-lab #903 {URL} :  -  --  ---  #", "FAIL"),                   # punctuation is not words
])
def test_fg2_item_by_value(line, status):
    assert statuses(with_item(line))["FG2"] == status


def test_fg2_reason_is_text_after_last_separator():
    assert statuses(with_item(f"- a : b {URL} : needs an owner decision"))["FG2"] == "PASS"
    assert statuses(with_item(f"- a : needs an owner decision here {URL} : round 3"))["FG2"] == "FAIL"


def test_fg2_only_none_passes():
    assert statuses(with_item("- none"))["FG2"] == "PASS"


def test_fg2_fail_lists_line_numbers_within_section():
    bad = f"- forge-lab #904 {URL} : round 3"
    res = {r.id: r for r in grade(with_item(ITEM_OK, bad, ITEM_OK, bad))[0]}
    assert res["FG2"].status == "FAIL"
    assert res["FG2"].detail.startswith("lines 2 (") and ", 4 (" in res["FG2"].detail


def test_fg2_missing_section_is_skip():
    text = CLEAN.replace("\nNeeds Andrew\n", "\nOther\n")
    assert statuses(text)["FG2"] == "SKIP"


def test_fg2_section_with_no_items_passes():  # the task: PASS when all items pass; SKIP only if the section is missing
    assert statuses(with_item("nothing listed today"))["FG2"] == "PASS"
    assert statuses(with_item(""))["FG2"] == "PASS"


@pytest.mark.parametrize("heading, check", [("Needs Andrew", "FG2"), ("Health", "FG1")])
def test_repeated_heading_fails_closed(heading, check):
    extra = f"\n{heading}\n- x {URL} : round 3\n10 merged (6 build, 3 scout) of 12 opened\n"
    assert statuses(CLEAN + extra)[check] == "FAIL"


def test_escaped_report_is_read(capsys):
    text = (FIX / "escaped.txt").read_text(encoding="utf-8")
    assert "\\-" in text and "\\#" in text
    assert statuses(text) == {"FG1": "PASS", "FG2": "PASS", "FG3": "PASS"}
    assert main([str(FIX / "escaped.txt")]) == 0


def test_escaped_bad_item_still_fails():
    text = (FIX / "escaped.txt").read_text(encoding="utf-8").replace("third round rejected, owner decision needed",
                                                                     "round 3")
    assert statuses(text)["FG2"] == "FAIL"


# --- FG3 self-check -------------------------------------------------------------


@pytest.mark.parametrize("line", ["Self-check: 8/7", "Self-check: 0/0", "Self check passed"])
def test_fg3_impossible_or_missing_fails(line):
    assert statuses(with_self_check(line))["FG3"] == "FAIL"


def test_fg3_conflicting_self_check_lines_fail():
    assert statuses(CLEAN + "\nSelf-check: 6/7\n")["FG3"] == "FAIL"
    assert statuses(CLEAN + "\nSelf-check: 7/7\n")["FG3"] == "PASS"  # same value twice is not ambiguous


def test_fg3_quoted_self_check_mid_line_is_ignored():
    text = CLEAN.replace("Verdict\n", "Verdict\nYesterday's report said Self-check: 5/7 and was wrong.\n")
    assert statuses(text)["FG3"] == "PASS"


@pytest.mark.parametrize("line, status", [
    ("Self-check: 7/7.5", "FAIL"), ("Self-check: 7.5/7", "FAIL"), ("Self-check: 7/70", "PASS"),
    ("Self-check: 7/7.", "PASS"), ("  Self-check:   6 / 7  (one miss)", "PASS"),
    ("- Self-check: 6/7", "PASS"), ("**Self-check: 6/7**", "PASS"), ("**Self-check: 8/7**", "FAIL"),
])
def test_fg3_needs_integers(line, status):
    assert statuses(with_self_check(line))["FG3"] == status


def test_bom_does_not_hide_first_heading(tmp_path):
    f = tmp_path / "r.txt"
    f.write_text("\ufeffHealth\n10 merged (6 build, 3 scout) of 12 opened\nSelf-check: 1/2\n", encoding="utf-8")
    assert main([str(f)]) == 1  # FG1 FAIL is found under the BOM-prefixed heading
    f.write_text("\ufeff  \n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        main([str(f)])
    assert e.value.code == 2


def test_fg3_full_marks_with_fg1_fail_disagrees(capsys):
    text = with_health("10 merged (6 build, 3 scout) of 12 opened")
    results, disagrees = grade(text)
    assert {r.id: r.status for r in results} == {"FG1": "FAIL", "FG2": "PASS", "FG3": "FAIL"}
    assert disagrees is True


def test_fg3_full_marks_with_fg2_fail_disagrees():
    results, disagrees = grade(with_item(f"- x {URL} : round 3"))
    assert results[2].status == "FAIL" and disagrees is True


def test_fg3_partial_marks_with_fg1_fail_is_pass():
    text = with_self_check("Self-check: 6/7").replace(HEALTH_OK, "10 merged (6 build, 3 scout) of 12 opened")
    results, disagrees = grade(text)
    assert {r.id: r.status for r in results} == {"FG1": "FAIL", "FG2": "PASS", "FG3": "PASS"}
    assert disagrees is False


def test_cli_disagreement_exit_1_and_json(tmp_path, capsys):
    f = tmp_path / "r.txt"
    f.write_text(with_health("10 merged (6 build, 3 scout) of 12 opened"), encoding="utf-8")
    assert main([str(f), "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["self_check_disagrees"] is True and out["ok"] is False
    assert main([str(f)]) == 1
    assert "self_check_disagrees: true" in capsys.readouterr().out


def test_cli_skip_only_exits_0(tmp_path, capsys):
    f = tmp_path / "r.txt"
    f.write_text("Self-check: 2/3\n", encoding="utf-8")
    assert statuses(f.read_text()) == {"FG1": "SKIP", "FG2": "SKIP", "FG3": "PASS"}
    assert main([str(f), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["skipped"] == ["FG1", "FG2"]


# --- exit 2 -------------------------------------------------------------------


@pytest.mark.parametrize("content", ["", "   \n\t\n"])
def test_empty_file_exits_2(tmp_path, content):
    f = tmp_path / "r.txt"
    f.write_text(content, encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        main([str(f)])
    assert e.value.code == 2


def test_unreadable_file_exits_2(tmp_path):
    with pytest.raises(SystemExit) as e:
        main([str(tmp_path / "missing.txt")])
    assert e.value.code == 2
    bad = tmp_path / "bad.txt"
    bad.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(SystemExit) as e:
        main([str(bad)])
    assert e.value.code == 2
