"""The Self-check line as real briefs write it, and the X1 closing-lines check. Synthetic briefs only."""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

import pytest

from cc_grader import grade
from cc_grader.__main__ import main
from cc_grader.grade import claimed_failures

FIX = Path(__file__).parent / "fixtures"
RUN = date(2026, 12, 9)
DOC = FIX / "real_layout" / "doc_with_marker.txt"


def _grade(name: str):
    return grade((FIX / name).read_text(encoding="utf-8"), RUN)


def test_failed_none_next_to_a_graded_b3_fail_disagrees():
    report = _grade("self_check_failed_none.txt")
    assert report.failed == ["B3"]
    assert report.self_check["agrees"] is False and report.self_check["missed_failures"] == ["B3"]


def test_failed_b5_with_a_reason_agrees_with_a_graded_b5_fail():
    report = _grade("self_check_failed_b5.txt")  # the reason holds a period and mentions B3
    assert report.failed == ["B5"]
    assert report.self_check["agrees"] is True and report.self_check["claimed_but_passing"] == []


def test_cli_lists_x1_and_no_b8(capsys):
    main([str(DOC), "--json"])
    checks = {c["id"]: c["status"] for c in json.loads(capsys.readouterr().out)["checks"]}
    assert checks["X1"] == "PASS" and "B8" not in checks


@pytest.mark.parametrize("text, named", [
    (" passed. Failed: B5 (reason). B8/B9: passed.", ["B5"]),
    (" passed. Failed: B5 (reason). B6 was close.", ["B5"]),  # the list ended at ")."
    (" passed. Failed: B5 (reason) . B6 was close.", ["B5"]),
    (" passed. Failed: B3 (510 words), B5 (no time). B8: passed.", ["B3", "B5"]),
    (" passed. Failed: B3, B5", ["B3", "B5"]),
    (" passed. Failed: B3/B5", ["B3", "B5"]),
    (" passed. Failed: B5 (see B3. Then B6 (old)). B7: passed", ["B5"]),  # IDs and periods inside a reason
    (" passed. Failed: B5. B8/B9: passed.", ["B5"]),  # no parenthesis: the line end closes the list
    (" passed. Failed: none", []),
    (" passed. Failed: none. B5 was close.", []),
    (" passed. failed: b5 (reason)", ["B5"]),
    (". Failed: B5 (reason)", ["B5"]),
    (" Failed: B5 (reason)", ["B5"]),
    (" passed. Failed:", []),
    (" (B3 FAIL)", ["B3"]),  # the older form still works
    (" (B3: FAILED: 614 words, B6 PASS)", ["B3"]),
    ("", []),
])
def test_claimed_failures(text, named):
    assert claimed_failures(text) == named


def _with_claim(claim: str):
    text = (FIX / "self_check_failed_b5.txt").read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if l.startswith("Self-check:"))
    return grade(text.replace(line, claim), RUN)


def test_naming_the_wrong_check_disagrees_both_ways():
    check = _with_claim("Self-check: 8/9 passed. Failed: B3 (too long).").self_check
    assert (check["agrees"], check["missed_failures"], check["claimed_but_passing"]) == (False, ["B5"], ["B3"])


@pytest.mark.parametrize("claim", ["Self-check: 9/9 passed. Failed: B5 (no source).", "Self-check: 8/9 passed. Failed: none"])
def test_count_contradicting_the_failed_list_disagrees(claim):
    check = _with_claim(claim).self_check
    assert check["agrees"] is False and "contradict" in check["reason"]


def test_the_last_self_check_line_of_the_file_is_compared():
    text = DOC.read_text(encoding="utf-8").replace("7. FLAGS", "Self-check: 1/9 draft\n\n7. FLAGS")
    assert grade(text).self_check["claim"] == "Self-check: 9/9"


def test_x1_reads_the_end_of_the_file_not_of_the_email():
    closing = "Self-check: 9/9\nRead: 2 minutes\nFriction: none\n"
    text = DOC.read_text(encoding="utf-8")
    assert closing in text
    in_email_only = text.replace(closing, "").replace("--- end of email ---", closing + "--- end of email ---")
    for moved, status in ((text, "PASS"), (text + "\n\n", "PASS"), (in_email_only, "FAIL"), (text + "P.S.\n", "FAIL")):
        report = grade(moved)
        assert {c.id: c.status for c in report.checks}["X1"] == status


def test_x1_failure_fails_the_report_but_is_not_expected_in_the_self_check():
    report = grade(DOC.read_text(encoding="utf-8") + "P.S.\n")
    assert report.failed == ["X1"] and not report.ok
    assert report.self_check["agrees"] is True and report.self_check["missed_failures"] == []


def test_long_self_check_lines_parse_quickly():
    start = time.perf_counter()
    for filler in ("(" * 100_000, "B5 " * 50_000, "B5/" * 50_000, " " * 100_000, "B5 (x), " * 20_000, ". " * 50_000):
        claimed_failures(" passed. Failed: " + filler)
        claimed_failures(filler)
    assert time.perf_counter() - start < 5
