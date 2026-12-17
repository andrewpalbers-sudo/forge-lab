"""Which text B3 and B7 grade: the --email file, the Doc above its end-of-email line, a proxy, or nothing."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from cc_grader import grade
from cc_grader.__main__ import main
from cc_grader.email_text import has_doc_only_label, starts_doc_only
from cc_grader.grade import word_count

FIX = Path(__file__).parent / "fixtures" / "real_layout"
END = "--- end of email ---"
MARKED, UNMARKED, EMAIL_ONLY, OUTLINE = (
    (FIX / f"{n}.txt").read_text(encoding="utf-8")
    for n in ("doc_with_marker", "doc_no_marker", "email_only", "outline_in_email"))


def checks(report) -> dict[str, tuple[str, str]]:
    return {c.id: (c.status, c.detail) for c in report.checks}


def run_cli(capsys, name: str, *args: str) -> dict[str, tuple[str, str]]:
    main([str(FIX / name), *args, "--json"])
    return {c["id"]: (c["status"], c["detail"]) for c in json.loads(capsys.readouterr().out)["checks"]}


# --- Done check ---------------------------------------------------------------------------

def test_fixture_sizes_are_the_ones_the_task_names():
    email, doc_only = MARKED.split(END)
    assert word_count(email) == 380 and word_count(doc_only.split("Self-check:")[0]) == 400
    assert word_count(UNMARKED) > 450  # so a PASS on it proves the Doc-only text was left out


def test_doc_with_marker_grades_only_the_text_above_it(capsys):
    got = run_cli(capsys, "doc_with_marker.txt")
    assert got["B3"][0] == "PASS" and got["B3"][1].startswith("380 ") and got["B7"][0] == "PASS"
    assert "PROXY" not in got["B3"][1] + got["B7"][1]


def test_doc_without_marker_is_skip_and_proxy_only_on_request(capsys):
    got = run_cli(capsys, "doc_no_marker.txt")
    assert got["B3"] == got["B7"] == ("SKIP", "email text not available")
    proxy = run_cli(capsys, "doc_no_marker.txt", "--doc-proxy")
    assert proxy["B3"][0] == "PASS" and proxy["B3"][1].startswith("380 ") and "PROXY" in proxy["B3"][1]
    assert proxy["B7"][0] == "PASS" and "PROXY" in proxy["B7"][1]


def test_over_length_email_fails_b3(capsys):
    got = run_cli(capsys, "over_length_email.txt")
    assert got["B3"][0] == "FAIL" and got["B3"][1].startswith("500 ")


def test_outline_in_the_email_part_fails_b7(capsys):
    status, detail = run_cli(capsys, "outline_in_email.txt")["B7"]
    assert status == "FAIL" and "Model answer outline:" in detail


def test_email_file_takes_precedence_over_the_marker(capsys):
    got = run_cli(capsys, "doc_with_marker.txt", "--email", str(FIX / "email_only.txt"))
    assert got["B3"][0] == "PASS" and got["B3"][1].startswith(f"{word_count(EMAIL_ONLY)} ")
    over = run_cli(capsys, "doc_with_marker.txt", "--email", str(FIX / "over_length_email.txt"))
    assert over["B3"][0] == "FAIL"  # the Doc alone passes
    outline = checks(grade(MARKED, email=EMAIL_ONLY + "\nModel answer outline: overlap.\n"))
    assert outline["B7"][0] == "FAIL"
    assert checks(grade(OUTLINE, email=EMAIL_ONLY))["B7"][0] == "PASS"  # and the other way round


# --- edges --------------------------------------------------------------------------------

def test_email_file_changes_only_b3_and_b7():
    plain, with_email = checks(grade(MARKED)), checks(grade(MARKED, email="Only a line."))
    assert {k for k in plain if plain[k] != with_email[k]} == {"B3"}  # B7 passes either way


def test_email_file_bom_and_crlf_are_stripped():
    email = "﻿" + EMAIL_ONLY.replace("\n", "\r\n") + "\r\nSelf-check: 9/9\r\n"
    assert checks(grade(MARKED, email=email))["B3"] == checks(grade(MARKED, email=EMAIL_ONLY))["B3"]


def test_closing_lines_are_never_counted():
    closing = "\nSelf-check: 9/9 passed. Failed: none\nRead: 2 minutes\nFriction: none\n"
    base = checks(grade(MARKED))["B3"]
    assert checks(grade(MARKED.replace(END, closing + END)))["B3"] == base
    assert checks(grade(MARKED.replace(END, closing + "P.S. bye\n" + END)))["B3"][1].startswith("382 ")


def test_an_earlier_read_line_is_ordinary_text():
    email = "Read: chapter two\n\nSelf-check: 9/9\nRead: 2 minutes\nFriction: none"
    assert checks(grade(MARKED, email=email))["B3"][1].startswith("3 ")


def test_proxy_is_ignored_when_the_email_text_is_known():
    assert checks(grade(MARKED, doc_proxy=True)) == checks(grade(MARKED))
    assert checks(grade(OUTLINE, doc_proxy=True))["B7"][0] == "FAIL"


def test_proxy_block_ends_at_a_numbered_heading_but_not_at_a_numbered_point():
    doc = "\n".join(["Brief", "Model answer outline:", "1. Overlap repeats text", "2) Measure it", "## Notes",
                     "8. CALENDAR (today)", "two words", "RUN NOTES", "hidden", "6. Markets", "three more words"])
    detail = checks(grade(doc, doc_proxy=True))["B3"][1]
    kept = "Brief 8. CALENDAR (today) two words 6. Markets three more words"
    assert detail.startswith(f"{word_count(kept)} ")


def test_proxy_still_fails_on_a_label_inside_a_line():
    doc = UNMARKED.replace("- None.", "- None. Model answer outline: overlap.")
    status, detail = checks(grade(doc, doc_proxy=True))["B7"]
    assert status == "FAIL" and "PROXY" in detail


@pytest.mark.parametrize("text", ["", "  \n\n"])
def test_blank_email_text_is_skip_not_a_zero_word_pass(text):
    assert checks(grade(MARKED, email=text))["B3"][0] == "SKIP"
    assert checks(grade(text + END + "\nRUN NOTES"))["B3"][0] == "SKIP"


def test_cli_rejects_a_missing_or_blank_email_file_and_email_with_proxy(tmp_path):
    blank = tmp_path / "blank.txt"
    blank.write_text("\n", encoding="utf-8")
    doc = str(FIX / "doc_with_marker.txt")
    for args in (["--email", str(tmp_path / "none.txt")], ["--email", str(blank)],
                 ["--email", str(FIX / "email_only.txt"), "--doc-proxy"]):
        with pytest.raises(SystemExit) as e:
            main([doc, *args])
        assert e.value.code == 2


@pytest.mark.parametrize("line", [
    "DRILL ANSWER OUTLINE", "Model answer outline:", "RUN NOTES", "RUN NOTES for Monday", "## Run notes",
    "- Model answer outline: overlap", "**Model Answer Outline**", "  Model   answer outline", "8. RUN NOTES (Doc only)",
    "Run notes:", "drill answer outline for today",
])
def test_labels_at_the_start_of_a_line(line):
    assert starts_doc_only(line) and has_doc_only_label(line)


@pytest.mark.parametrize("line", [
    "Run notes from Tuesday are due", "The model answer outline is in the Doc.", "My run notes: see the log",
    "RUN NOTESHEET", "5. DRILL", "Drill: outline the answer",
])
def test_ordinary_sentences_are_not_labels(line):
    assert not starts_doc_only(line) and not has_doc_only_label(line)


def test_long_space_runs_are_fast():
    start = time.perf_counter()
    checks(grade("1." + " " * 20000 + "x\n" + UNMARKED + "\n8. " + "A " * 10000 + "x", doc_proxy=True))
    assert time.perf_counter() - start < 1
