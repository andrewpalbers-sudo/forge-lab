"""Synthetic briefs only: no real inbox, calendar or market data."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from cc_grader import grade
from cc_grader.__main__ import main
from cc_grader.grade import MAX_EMAIL_WORDS, word_count

FIX = Path(__file__).parent / "fixtures"
RUN = date(2026, 12, 9)
CLEAN = (FIX / "clean.txt").read_text(encoding="utf-8")


def statuses(report) -> dict[str, str]:
    return {c.id: c.status for c in report.checks}


def with_claim(text: str, claim: str) -> str:
    return text.replace("Self-check: 8/9 (B6 PASS, B9 FAIL - one link not checked)", claim)


# --- Done check ---------------------------------------------------------------------------

def test_clean_brief_passes_every_check():
    report = grade(CLEAN, RUN)
    assert set(statuses(report).values()) == {"PASS"} and len(report.checks) == 7
    assert report.self_check["agrees"] and report.ok


def test_over_length_brief_claiming_9_of_9_is_b3_fail_and_disagreement():
    report = grade((FIX / "over_length.txt").read_text(encoding="utf-8"), RUN)
    assert statuses(report)["B3"] == "FAIL" and report.failed == ["B3"]
    assert report.self_check == {"claim": "Self-check: 9/9", "agrees": False,
                                 "missed_failures": ["B3"], "claimed_but_passing": []}
    assert not report.ok


def test_worker_failed_before_first_run_is_b6_fail():
    report = grade((FIX / "failed_before_start.txt").read_text(encoding="utf-8"), RUN)
    assert report.failed == ["B6"]
    detail = next(c.detail for c in report.checks if c.id == "B6")
    assert "Weekly Review" in detail and "Inbox Sweeper" not in detail  # failing after its first run is allowed
    assert report.self_check["missed_failures"] == ["B6"]


def test_cli_json_prints_per_check_results(capsys):
    code = main([str(FIX / "over_length.txt"), "--run-date", "2026-12-09", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and out["ok"] is False
    assert [c["id"] for c in out["checks"]] == ["B1", "B2", "B3", "B5", "B6", "B7", "B8"]
    assert {c["id"]: c["status"] for c in out["checks"]}["B3"] == "FAIL"
    assert main([str(FIX / "clean.txt"), "--run-date", "2026-12-09", "--json"]) == 0


def test_cli_text_output_names_disagreement(capsys):
    assert main([str(FIX / "failed_before_start.txt"), "--run-date", "2026-12-09"]) == 1
    out = capsys.readouterr().out
    assert "B6  FAIL" in out and "SELF-CHECK DISAGREES" in out


# --- each check, failing and passing ------------------------------------------------------

@pytest.mark.parametrize("title, run_date", [
    ("Daily Notes - Wednesday, December 9, 2026", RUN),  # wrong name
    ("Morning Brief - someday", RUN),  # unreadable date
    ("Morning Brief - Thursday, December 10, 2026", RUN),  # not the run date
    ("Morning Brief - Friday, December 9, 2026", RUN),  # weekday does not match the date
])
def test_b1_title_fails(title, run_date):
    text = CLEAN.replace("Morning Brief - Wednesday, December 9, 2026", title)
    assert statuses(grade(text, run_date))["B1"] == "FAIL"


def test_b1_accepts_iso_date_and_defaults_run_date_to_title():
    text = CLEAN.replace("Wednesday, December 9, 2026", "2026-12-09")
    assert statuses(grade(text, RUN))["B1"] == "PASS"
    assert statuses(grade(CLEAN))["B6"] == "PASS"  # run date taken from the title, so B6 is graded


def test_b2_missing_and_out_of_order_sections():
    missing = CLEAN.replace("## Calendar", "## Agenda")
    assert statuses(grade(missing, RUN))["B2"] == "FAIL"
    swapped = CLEAN.replace("## Markets", "## TMP").replace("## Workers", "## Markets").replace("## TMP", "## Workers")
    report = grade(swapped, RUN)
    assert statuses(report)["B2"] == "FAIL"
    assert "Workers > Markets" in next(c.detail for c in report.checks if c.id == "B2")


def test_b3_limit_is_fewer_than_450_and_ignores_text_after_email_end():
    base = word_count(CLEAN.split("--- end of email ---")[0])
    pad = lambda n: CLEAN.replace("## Calendar", " ".join(["word"] * n) + "\n\n## Calendar")  # noqa: E731
    assert statuses(grade(pad(MAX_EMAIL_WORDS - 1 - base), RUN))["B3"] == "PASS"
    assert statuses(grade(pad(MAX_EMAIL_WORDS - base), RUN))["B3"] == "FAIL"
    after = CLEAN + "\n" + " ".join(["appendix"] * 1000)
    assert statuses(grade(after, RUN))["B3"] == "PASS"


def test_b3_does_not_count_bullet_and_heading_markers():
    bullets = "\n".join(f"- item{i} ok" for i in range(160))  # 480 raw tokens, 320 words
    report = grade(CLEAN.replace("## Calendar", bullets + "\n\n## Calendar"), RUN)
    detail = next(c.detail for c in report.checks if c.id == "B3")
    assert statuses(report)["B3"] == "PASS" and detail.startswith(f"{word_count(CLEAN.split('---')[0]) + 320} ")
    assert word_count("## Markets\n- S&P 500: 6,012.40 -- ok") == 5


@pytest.mark.parametrize("line", [
    "- Gold: 2,410.00, 07:05 PT",  # no source
    "- Gold: 2,410.00, source: Example Metals Feed",  # no time
    "- Gold: n/a",  # neither, and not the UNAVAILABLE word
])
def test_b5_market_line_without_source_and_time_fails(line):
    text = CLEAN.replace("- Bitcoin: UNAVAILABLE (feed timed out)", line)
    assert statuses(grade(text, RUN))["B5"] == "FAIL"


def test_b6_unreadable_first_run_date_is_fail_not_crash():
    text = CLEAN.replace("- Weekly Review: NOT STARTED (first run 2026-12-13)", "- Weekly Review: FAILED (first run 2026-13-45)")
    report = grade(text, RUN)
    assert statuses(report)["B6"] == "FAIL" and "unreadable" in next(c.detail for c in report.checks if c.id == "B6")


def test_cli_bad_input_exits_2(tmp_path, capsys):
    bad_json = tmp_path / "runs.json"
    bad_json.write_text("{not json", encoding="utf-8")
    bad_date = tmp_path / "dates.json"
    bad_date.write_text('{"Weekly Review": "2026-13-45"}', encoding="utf-8")
    for argv in ([str(tmp_path / "missing.txt")],
                 [str(FIX / "clean.txt"), "--first-runs", str(bad_json)],
                 [str(FIX / "clean.txt"), "--first-runs", str(bad_date)]):
        with pytest.raises(SystemExit) as e:
            main(argv)
        assert e.value.code == 2


def test_b6_uses_first_runs_mapping_and_skips_without_run_date():
    text = CLEAN.replace("- Weekly Review: NOT STARTED (first run 2026-12-13)", "- Weekly Review: FAILED")
    assert statuses(grade(text, RUN))["B6"] == "PASS"  # no first-run date known
    assert statuses(grade(text, RUN, {"Weekly Review": date(2026, 12, 13)}))["B6"] == "FAIL"
    undated = text.replace("Wednesday, December 9, 2026", "soon")
    assert statuses(grade(undated, None))["B6"] == "SKIP"


def test_b7_drill_outline_in_email_part_fails():
    text = CLEAN.replace("Self-check:", "## Drill\nDrill outline: chunk overlap.\n\nSelf-check:")
    assert statuses(grade(text, RUN))["B7"] == "FAIL"
    inline = CLEAN.replace("Self-check:", "Drill outline: chunk overlap.\n\nSelf-check:")
    assert statuses(grade(inline, RUN))["B7"] == "FAIL"
    bullet = CLEAN.replace("## Workers", "- Drill outline: chunk overlap.\n\n## Workers")
    assert statuses(grade(bullet, RUN))["B7"] == "FAIL"


@pytest.mark.parametrize("old, new", [
    ("Read: 3 minutes\n", ""),  # missing line
    ("Read: 3 minutes\nFriction: none", "Friction: none\nRead: 3 minutes"),  # wrong order
    ("Friction: none\n", "Friction: none\nP.S. one more thing\n"),  # not the last lines
])
def test_b8_closing_lines(old, new):
    assert statuses(grade(CLEAN.replace(old, new), RUN))["B8"] == "FAIL"


# --- self-check comparison ----------------------------------------------------------------

def test_self_check_naming_a_passing_check_as_failed_disagrees():
    report = grade(with_claim(CLEAN, "Self-check: 8/9 (B3 FAIL)"), RUN)
    assert report.failed == [] and report.self_check["claimed_but_passing"] == ["B3"]
    assert not report.self_check["agrees"]


def test_self_check_that_names_the_real_failure_agrees():
    text = (FIX / "over_length.txt").read_text(encoding="utf-8").replace("Self-check: 9/9", "Self-check: 8/9 (B3: FAILED, 614 words)")
    report = grade(text, RUN)
    assert report.failed == ["B3"] and report.self_check["agrees"]


def test_self_check_count_contradicting_named_failure_disagrees():
    text = (FIX / "over_length.txt").read_text(encoding="utf-8").replace("Self-check: 9/9", "Self-check: 9/9 (B3 FAIL)")
    report = grade(text, RUN)
    assert report.self_check["missed_failures"] == [] and not report.self_check["agrees"]
    assert "contradict" in report.self_check["reason"]


def test_missing_or_unreadable_self_check_disagrees():
    no_claim = grade(with_claim(CLEAN, "Self-check: done"), RUN)
    assert no_claim.self_check["agrees"] is False and "no readable" in no_claim.self_check["reason"]
    assert statuses(no_claim)["B8"] == "PASS"
