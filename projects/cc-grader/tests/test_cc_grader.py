"""Synthetic briefs only: no real inbox, calendar or market data."""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

import pytest

from cc_grader import grade
from cc_grader.__main__ import main
from cc_grader.brief import parse_brief
from cc_grader.grade import MAX_EMAIL_WORDS, SECTIONS, first_run_in_text, title_date, word_count

FIX = Path(__file__).parent / "fixtures"
RUN = date(2026, 12, 9)
CLEAN = (FIX / "clean.txt").read_text(encoding="utf-8")
DOC = "2026-12-09 - Morning Brief - OK"
REAL = FIX / "real_layout" / "mon_ok.txt"
REAL_RUN = date(2027, 3, 1)


def statuses(report) -> dict[str, str]:
    return {c.id: c.status for c in report.checks}


def with_claim(text: str, claim: str) -> str:
    return text.replace("Self-check: 8/9 (B6 PASS, B9 FAIL - one link not checked)", claim)


# --- Done check ---------------------------------------------------------------------------

def test_clean_brief_passes_every_check():
    report = grade(CLEAN, RUN, doc_name=DOC)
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
    assert [c["id"] for c in out["checks"]] == ["B1", "B2", "B3", "B5", "B6", "B7", "X1"]
    assert {c["id"]: c["status"] for c in out["checks"]}["B3"] == "FAIL"
    assert main([str(FIX / "clean.txt"), "--run-date", "2026-12-09", "--doc-name", DOC, "--json"]) == 0


def test_cli_text_output_names_disagreement(capsys):
    assert main([str(FIX / "failed_before_start.txt"), "--run-date", "2026-12-09"]) == 1
    out = capsys.readouterr().out
    assert "B6  FAIL" in out and "SELF-CHECK DISAGREES" in out


# --- each check, failing and passing ------------------------------------------------------

def test_real_layout_fixture_keeps_bom_and_crlf_bytes():
    raw = REAL.read_bytes()  # guards against git or an editor normalizing the fixture away
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw


def test_bom_and_crlf_are_stripped_before_parsing():
    raw = REAL.read_bytes().decode("utf-8")  # BOM and CRLF intact, as a Docs export hands them over
    brief = parse_brief(raw)
    assert brief.title == "Morning Brief - Mon Mar 1, 2027 (America/Los_Angeles)"
    assert not any("\r" in l or "\ufeff" in l for l in brief.email_lines)
    assert brief.closing_lines() == ["Self-check: 9/9", "Read: 2 minutes", "Friction: none"]
    assert title_date(brief) == REAL_RUN  # trailing parenthetical note ignored


def test_b1_passes_on_real_layout_with_matching_doc_name_and_status():
    report = grade(REAL.read_bytes().decode("utf-8"), doc_name="2027-03-01 - Morning Brief - OK")
    b1 = next(c for c in report.checks if c.id == "B1")
    assert b1.status == "PASS" and "Status" in b1.detail


def test_cli_reads_real_layout_and_doc_name(capsys):
    main([str(REAL), "--run-date", "2027-03-01", "--doc-name", "2027-03-01 - Morning Brief - OK", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert {c["id"]: c["status"] for c in out["checks"]}["B1"] == "PASS"


def test_b1_is_skip_without_doc_name():
    for text in (CLEAN, REAL.read_text(encoding="utf-8")):
        b1 = next(c for c in grade(text, RUN).checks if c.id == "B1")
        assert b1.status == "SKIP" and "--doc-name" in b1.detail


@pytest.mark.parametrize("doc_name, why", [
    ("2026-12-09 - Morning Brief", "format"),  # no OK/FAILED word
    ("2026-12-09 - Morning Brief - ok", "format"),  # word must be upper case
    ("2026-12-09 - Morning Brief - DONE", "format"),
    ("Morning Brief - 2026-12-09 - OK", "format"),
    ("2026-12-09 - Morning Brief - OK.txt", "format"),
    (" 2026-12-09 - Morning Brief - OK", "format"),
    ("2026-12-09 - Morning Brief - OK\n", "format"),
    ("2026-12-9 - Morning Brief - OK", "format"),
    ("2026-02-30 - Morning Brief - OK", "real date"),
    ("2026-12-10 - Morning Brief - OK", "not the run date"),
])
def test_b1_doc_name_fails(doc_name, why):
    b1 = next(c for c in grade(CLEAN, RUN, doc_name=doc_name).checks if c.id == "B1")
    assert b1.status == "FAIL" and why in b1.detail


@pytest.mark.parametrize("status_line, doc_word, expected", [
    ("Status: OK", "OK", "PASS"),
    ("Status: FAILED (markets feed down)", "FAILED", "PASS"),
    ("Status: FAILED", "OK", "FAIL"),
    ("Status: OK", "FAILED", "FAIL"),
    ("Status: NOT OK", "OK", "FAIL"),  # first word NOT is not OK
    ("Status: ok", "OK", "FAIL"),
    ("Status:", "OK", "FAIL"),  # present but says no word
])
def test_b1_status_line_must_say_the_doc_name_word(status_line, doc_word, expected):
    text = REAL.read_text(encoding="utf-8").replace("Status: OK", status_line)
    b1 = next(c for c in grade(text, REAL_RUN, doc_name=f"2027-03-01 - Morning Brief - {doc_word}").checks if c.id == "B1")
    assert b1.status == expected, b1.detail


def test_b1_without_status_line_uses_doc_name_alone():
    assert statuses(grade(CLEAN, RUN, doc_name="2026-12-09 - Morning Brief - FAILED"))["B1"] == "PASS"


def test_b1_doc_name_date_checked_against_explicit_run_date_over_title():
    text = REAL.read_text(encoding="utf-8")
    assert statuses(grade(text, date(2027, 3, 2), doc_name="2027-03-01 - Morning Brief - OK"))["B1"] == "FAIL"
    no_date = CLEAN.replace("Morning Brief - Wednesday, December 9, 2026", "Morning Brief")
    b1 = next(c for c in grade(no_date, doc_name=DOC).checks if c.id == "B1")
    assert b1.status == "SKIP" and "run date" in b1.detail


def test_title_date_defaults_run_date_in_iso_and_long_forms():
    iso = CLEAN.replace("Wednesday, December 9, 2026", "2026-12-09")
    assert statuses(grade(iso, doc_name=DOC))["B1"] == "PASS"
    assert statuses(grade(CLEAN))["B6"] == "PASS"  # run date taken from the title, so B6 is graded


def b2(text: str, run: date | None = REAL_RUN):
    return next(c for c in grade(text, run).checks if c.id == "B2")


@pytest.mark.parametrize("name, run, status, named", [
    ("mon_ok.txt", "2027-03-01", "PASS", []),
    ("sat_no_markets.txt", "2027-03-06", "PASS", []),
    ("email_unnumbered.txt", "2027-03-01", "PASS", []),
    ("mon_missing_markets.txt", "2027-03-01", "FAIL", ["missing", "MARKETS"]),
    ("swapped_order.txt", "2027-03-01", "FAIL", ["out of order", "TODAY comes after REPLIES NEEDED"]),
])
def test_b2_on_real_layout_fixtures(capsys, name, run, status, named):
    main([str(REAL.with_name(name)), "--run-date", run, "--json"])
    check = next(c for c in json.loads(capsys.readouterr().out)["checks"] if c["id"] == "B2")
    assert check["status"] == status and all(n in check["detail"] for n in named), check["detail"]


MON_OK = REAL.read_text(encoding="utf-8-sig")
END = "\n--- end of email ---\n"


@pytest.mark.parametrize("section", SECTIONS)
def test_b2_names_each_missing_section(section):
    text = "\n".join(l for l in MON_OK.splitlines() if section not in l)
    result = b2(text)
    assert result.status == "FAIL" and result.detail == f"missing sections: {section}"


@pytest.mark.parametrize("run, status", [
    (date(2027, 3, 5), "FAIL"),  # Friday
    (date(2027, 3, 6), "PASS"),  # Saturday
    (date(2027, 3, 7), "PASS"),  # Sunday
])
def test_b2_markets_required_on_weekdays_of_the_run_date(run, status):
    text = REAL.with_name("sat_no_markets.txt").read_text(encoding="utf-8")
    assert b2(text, run).status == status  # the run date decides, not the title


def test_b2_weekend_markets_are_optional_but_must_be_in_order():
    saturday = date(2027, 3, 6)
    assert b2(MON_OK, saturday).status == "PASS"
    late = MON_OK.replace("6. MARKETS", "6. TMP").replace("7. FLAGS", "7. MARKETS").replace("6. TMP", "6. FLAGS")
    result = b2(late, saturday)
    assert result.status == "FAIL" and "MARKETS comes after FLAGS" in result.detail


def test_b2_without_any_run_date():
    undated = MON_OK.replace("Mon Mar 1, 2027", "soon")
    assert b2(undated, None).status == "PASS"  # every section is there, so the weekday doesn't matter
    no_markets = undated.replace("6. MARKETS", "6. PRICES")
    assert b2(no_markets, None).status == "SKIP"
    assert b2(no_markets.replace("7. FLAGS", "7. NOTES"), None).detail == "missing sections: FLAGS"


@pytest.mark.parametrize("heading", [
    "2. WORKERS", "WORKERS", "workers", "2) Workers", "## Workers", "## 2. Workers (two due)", "WORKERS:",
    "  2.   WORKERS   (due since last brief)  ",
])
def test_b2_heading_styles(heading):
    assert b2(MON_OK.replace("2. WORKERS (due since last brief)", heading)).status == "PASS"


@pytest.mark.parametrize("line", ["WORKERS are fine", "- WORKERS", "The WORKERS", "WORKERS (two due) look fine", "CO-WORKERS"])
def test_b2_a_sentence_or_bullet_is_not_a_heading(line):
    assert "WORKERS" in b2(MON_OK.replace("2. WORKERS (due since last brief)", line)).detail
    assert b2(MON_OK.replace("- None.", line)).status == "PASS"  # nor is it a repeated section


def test_b2_repeated_section_fails_and_other_headings_are_ignored():
    result = b2(MON_OK.replace("- None.", "- None.\n\n8. TODAY\n- More"))
    assert result.status == "FAIL" and "TODAY appears 2 times" in result.detail
    assert b2(MON_OK.replace("4. REPLIES", "CALENDAR\n- 10:00 Study group\n\n4. REPLIES")).status == "PASS"


def test_b2_reads_only_the_email_part_and_lints_long_space_runs_quickly():
    assert b2(MON_OK + "\n--- end of email ---\nTODAY\n").status == "PASS"
    start = time.perf_counter()
    b2(MON_OK + "\nTODAY" + " " * 20000 + "x")
    assert time.perf_counter() - start < 1


def test_b7_allows_the_required_drill_section_but_not_an_outline_heading():
    assert statuses(grade(MON_OK + END, REAL_RUN))["B7"] == "PASS" and statuses(grade(CLEAN, RUN))["B7"] == "PASS"
    for heading in ("## Drill answer outline", "## Drill (outline)", "## Drill answers"):
        assert statuses(grade(CLEAN.replace("## Drill\nToday", heading + "\nToday"), RUN))["B7"] == "FAIL"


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
    unknown = next(c for c in grade(text, RUN).checks if c.id == "B6")
    assert unknown.status == "SKIP" and "Weekly Review" in unknown.detail  # no first-run date known
    assert statuses(grade(text, RUN, {"Weekly Review": date(2026, 12, 13)}))["B6"] == "FAIL"
    undated = text.replace("Wednesday, December 9, 2026", "soon")
    assert statuses(grade(undated, None))["B6"] == "SKIP"


def b6(workers: str, first_runs: dict[str, date] | None = None, run: date = REAL_RUN, heading: str = "2. WORKERS (due since last brief)"):
    text = f"Morning Brief - Mon Mar 1, 2027\n\n{heading}\n{workers}\n\n3. TODAY\n- Nothing: FAILED\n\nSelf-check: 9/9\n"
    return next(c for c in grade(text, run, first_runs).checks if c.id == "B6")


FAILED_FILE = REAL.with_name("failed_before_first_run.txt")
FIRST_RUNS = REAL.with_name("first_runs.json")


def _cli_b6(capsys, *argv: str) -> dict:
    main([*argv, "--json"])
    return next(c for c in json.loads(capsys.readouterr().out)["checks"] if c["id"] == "B6")


def test_b6_real_layout_needs_first_runs_to_fail(capsys):
    args = [str(FAILED_FILE), "--run-date", "2027-03-01"]
    with_dates = _cli_b6(capsys, *args, "--first-runs", str(FIRST_RUNS))
    assert with_dates["status"] == "FAIL"
    assert "AI Edge" in with_dates["detail"] and "Side-Income Finder" in with_dates["detail"]
    assert "Inbox Sweeper" not in with_dates["detail"] and "Weekly Review" not in with_dates["detail"]
    without = _cli_b6(capsys, *args)
    assert without["status"] == "SKIP"
    assert all(n in without["detail"] for n in ("AI Edge", "Side-Income Finder", "Inbox Sweeper"))


def test_b6_passes_on_mon_ok(capsys):
    assert _cli_b6(capsys, str(REAL), "--run-date", "2027-03-01")["status"] == "PASS"


@pytest.mark.parametrize("line, expected", [
    # the four line shapes, as written and with the status a bad brief would give
    ("- AI Edge: NOT STARTED (first run Sat Mar 6, 2027).", "PASS"),
    ("- AI Edge: FAILED (first run Sat Mar 6, 2027).", "FAIL"),
    ("AI Edge (first run Sat Mar 6): NOT STARTED.", "PASS"),
    ("AI Edge (first run Sat Mar 6): FAILED.", "FAIL"),
    ("- AI Edge (run day Sat Feb 27): FAILED. No file in the folder.", "SKIP"),  # a run day is not a first run
    ("AI Edge: NOT STARTED (first run today, 10:53 AM)", "PASS"),
    ("AI Edge: FAILED (first run today, 10:53 AM)", "PASS"),  # today is the run date, so not before it
    ("AI Edge (first run today, 10:53 AM): FAILED", "PASS"),
    # dates
    ("AI Edge: FAILED (first run 2027-03-06)", "FAIL"),
    ("AI Edge: FAILED (first run 2027-03-01)", "PASS"),
    ("AI Edge: FAILED (first run Sat Feb 27)", "PASS"),
    ("AI Edge: FAILED (first run Saturday, March 6, 2027)", "FAIL"),
    ("AI Edge: FAILED (first run Feb 30)", "FAIL"),  # impossible date
    ("AI Edge: FAILED (first run TBD)", "SKIP"),
    ("AI Edge: FAILED NO FILE", "SKIP"),
    ("- AI Edge: failed (first run Mar 6)", "SKIP"),  # the status word is upper case
    ("- AI Edge: **Failed**", "SKIP"),
    ("AI Edge - FAILED", "SKIP"),  # unreadable line, never PASS
    ("AI Edge: OK (yesterday it FAILED)", "PASS"),
])
def test_b6_worker_line_shapes(line, expected):
    result = b6(line)
    assert result.status == expected, result.detail
    assert expected == "PASS" or "AI Edge" in result.detail


def test_b6_first_runs_file_wins_over_text():
    line = "- AI Edge: FAILED (first run 2027-02-01)"
    assert b6(line).status == "PASS"
    assert b6(line, {"ai edge": date(2027, 3, 6)}).status == "FAIL"
    assert b6("- AI Edge: FAILED (first run 2027-03-06)", {"AI Edge": date(2027, 2, 1)}).status == "PASS"


def test_b6_early_worker_fails_even_when_another_is_unknown():
    result = b6("- AI Edge: FAILED (first run 2027-03-06)\n- Weekly Review: FAILED")
    assert result.status == "FAIL" and "AI Edge" in result.detail and "Weekly Review" in result.detail


@pytest.mark.parametrize("heading", ["WORKERS", "## Workers", "2. WORKERS", "Workers (due since last brief)"])
def test_b6_finds_workers_under_each_heading_style(heading):
    assert b6("- AI Edge: FAILED (first run 2027-03-06)", heading=heading).status == "FAIL"


def test_b6_without_a_workers_section_is_skip():
    assert b6("- AI Edge: FAILED (first run 2027-03-06)", heading="2. HELPERS").status == "SKIP"


def test_first_run_without_a_year_takes_the_nearest_one():
    assert first_run_in_text("(first run Sat Jan 2)", date(2026, 12, 30)) == date(2027, 1, 2)
    assert first_run_in_text("(first run Wed Dec 30)", date(2027, 1, 2)) == date(2026, 12, 30)


def test_b7_drill_outline_in_email_part_fails():
    text = CLEAN.replace("--- end", "## Drill\nDrill outline: chunk overlap.\n\n--- end")
    assert statuses(grade(text, RUN))["B7"] == "FAIL"
    inline = CLEAN.replace("--- end", "Drill outline: chunk overlap.\n\n--- end")
    assert statuses(grade(inline, RUN))["B7"] == "FAIL"
    bullet = CLEAN.replace("## Workers", "- Drill outline: chunk overlap.\n\n## Workers")
    assert statuses(grade(bullet, RUN))["B7"] == "FAIL"


@pytest.mark.parametrize("old, new", [
    ("Read: 3 minutes\n", ""),  # missing line
    ("Read: 3 minutes\nFriction: none", "Friction: none\nRead: 3 minutes"),  # wrong order
    ("Friction: none\n", "Friction: none\nP.S. one more thing\n"),  # not the last lines
])
def test_x1_closing_lines(old, new):
    assert statuses(grade(CLEAN.replace(old, new), RUN))["X1"] == "FAIL"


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
    assert statuses(no_claim)["X1"] == "PASS"
