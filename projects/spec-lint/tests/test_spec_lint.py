"""Synthetic worker specs only: no real inbox, calendar or employer data."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from spec_lint.__main__ import main
from spec_lint.lint import MAX_WORDS_ABOVE_CHECKS, lint, parse_spec, shouting_words, word_count

FIX = Path(__file__).parent / "fixtures"
CLEAN = (FIX / "clean.txt").read_text(encoding="utf-8")
CHECKS_BLOCK = """## CHECKS
- W1: the first line names the worker and the run date.
- W2: no message was sent, archived or deleted.
- W3: every message with a question mark from the last 24 hours is listed.
- W4: each line has sender, subject and age in hours.
- W5: newsletters and receipts are left out.
- W6: the summary is under 200 words.
"""


def statuses(text: str, allow: frozenset[str] = frozenset()) -> dict[str, str]:
    return {r.id: r.status for r in lint(text, allow)}


def detail(text: str, rule: str) -> str:
    return next(r.detail for r in lint(text) if r.id == rule)


def only_fails(text: str, rule: str) -> None:
    s = statuses(text)
    assert s[rule] == "FAIL", detail(text, rule)
    assert [k for k, v in s.items() if v == "FAIL"] == [rule], s


def with_checks(lines: str) -> str:
    return CLEAN.replace(CHECKS_BLOCK, "## CHECKS\n" + lines)


def test_clean_spec_passes_every_rule():
    assert set(statuses(CLEAN).values()) == {"PASS"}


# --- L1 words above CHECKS ------------------------------------------------------------------

def _filler(n: int) -> str:
    return " ".join(f"word{i}" for i in range(n))


def test_words_above_checks_at_limit_passes():
    base = word_count(CLEAN.split("## CHECKS")[0])
    text = _filler(MAX_WORDS_ABOVE_CHECKS - base) + "\n" + CLEAN
    assert statuses(text)["L1"] == "PASS"
    assert f"{MAX_WORDS_ABOVE_CHECKS} words" in detail(text, "L1")


def test_words_above_checks_over_limit_fails():
    base = word_count(CLEAN.split("## CHECKS")[0])
    only_fails(_filler(MAX_WORDS_ABOVE_CHECKS - base + 1) + "\n" + CLEAN, "L1")


def test_words_below_checks_dont_count():
    text = CLEAN + "\n" + _filler(600) + "\n"
    assert statuses(text)["L1"] == "PASS"


def test_markdown_markers_are_not_words():
    assert word_count("## Job\n- read the inbox\n- **bold** -- * #") == 5


def test_missing_checks_heading_fails_l1_and_l2():
    s = statuses(CLEAN.replace("## CHECKS", "## Things to verify"))
    assert s["L1"] == "FAIL" and s["L2"] == "FAIL"


@pytest.mark.parametrize("heading", ["CHECKS", "CHECKS:", "# CHECKS", "### Checks"])
def test_checks_heading_forms(heading):
    assert statuses(CLEAN.replace("## CHECKS", heading))["L2"] == "PASS"


# --- L2 5 to 9 numbered checks with one prefix ----------------------------------------------

def _checks(n: int, prefix: str = "W") -> str:
    return "".join(f"- {prefix}{i}: check number {i}.\n" for i in range(1, n + 1))


@pytest.mark.parametrize("n", [5, 9])
def test_check_count_bounds_pass(n):
    assert statuses(with_checks(_checks(n)))["L2"] == "PASS"


@pytest.mark.parametrize("n", [4, 10])
def test_check_count_out_of_bounds_fails(n):
    only_fails(with_checks(_checks(n)), "L2")
    assert f"{n} checks" in detail(with_checks(_checks(n)), "L2")


def test_mixed_prefixes_fail():
    lines = _checks(5).replace("- W4:", "- Q4:")
    text = with_checks(lines)
    assert statuses(text)["L2"] == "FAIL"
    assert "mixed prefixes Q, W" in detail(text, "L2")


def test_gap_in_numbering_fails():
    text = with_checks(_checks(6).replace("- W4:", "- W7:"))
    assert statuses(text)["L2"] == "FAIL"
    assert "expected 1..6" in detail(text, "L2")


def test_duplicate_number_fails():
    assert statuses(with_checks(_checks(6).replace("- W5:", "- W4:")))["L2"] == "FAIL"


@pytest.mark.parametrize("shape", ["W{i}: x", "- W{i}. x", "* **W{i}** x", "{i}. W{i} - x", "W{i} x"])
def test_check_line_shapes(shape):
    lines = "".join(shape.format(i=i) + "\n" for i in range(1, 7))
    assert statuses(with_checks(lines))["L2"] == "PASS"


def test_continuation_lines_are_not_checks():
    lines = _checks(5).replace("check number 2.\n", "check number 2.\n  see the note in step 4 for details.\n")
    assert statuses(with_checks(lines))["L2"] == "PASS"


def test_checks_section_ends_at_next_heading():
    # IDs listed after SELF-CHECK are not checks: only 4 remain above it.
    text = with_checks(_checks(4)) + "W5: a line after the self-check heading\n"
    assert statuses(text)["L2"] == "FAIL"


# --- L3 COSTLY MISTAKE ----------------------------------------------------------------------

def test_missing_costly_mistake_fails():
    text = "\n".join(l for l in CLEAN.splitlines() if not l.startswith("COSTLY MISTAKE"))
    only_fails(text, "L3")


def test_costly_mistake_without_ids_fails():
    text = CLEAN.replace("(W2), or missing a message that asks a question (W3)", "or missing a question")
    only_fails(text, "L3")
    assert "names no check ID" in detail(text, "L3")


def test_costly_mistake_naming_unknown_id_fails():
    text = CLEAN.replace("(W3)", "(W8)")
    only_fails(text, "L3")
    assert "W8" in detail(text, "L3")


def test_costly_mistake_with_wrong_prefix_fails():
    only_fails(CLEAN.replace("(W2)", "(B2)"), "L3")


def test_costly_mistake_naming_only_other_prefix_fails():
    text = CLEAN.replace("(W2)", "(B2)").replace("(W3)", "(B3)")
    only_fails(text, "L3")
    assert "B2, B3" in detail(text, "L3")


def test_costly_mistake_typo_next_to_valid_id_fails():
    text = CLEAN.replace("(W3)", "(Q3)")
    only_fails(text, "L3")
    assert "Q3" in detail(text, "L3")


def test_costly_mistake_only_rule_reference_fails():
    line = next(l for l in CLEAN.splitlines() if l.startswith("COSTLY MISTAKE"))
    only_fails(CLEAN.replace(line, "COSTLY MISTAKE: breaking R14."), "L3")


def test_r_prefix_checks_are_still_checked():
    text = CLEAN
    for i in range(1, 7):
        text = text.replace(f"W{i}", f"R{i}")
    assert set(statuses(text).values()) == {"PASS"}
    only_fails(text.replace("(R3)", "(R9)"), "L3")


@pytest.mark.parametrize("old,new", [
    ("COSTLY MISTAKE:", "COSTLY MISTAKE —"),
    ("COSTLY MISTAKE:", "COSTLY MISTAKE -"),
    ("COSTLY MISTAKE:", "**Costly mistake**"),
    ("COSTLY MISTAKE:", "COSTLY MISTAKE"),
])
def test_costly_mistake_without_colon_is_found(old, new):
    text = CLEAN.replace(old, new)
    assert set(statuses(text).values()) == {"PASS"}, lint(text)


def test_prose_costly_mistake_without_separator_is_not_a_marker():
    line = next(l for l in CLEAN.splitlines() if l.startswith("COSTLY MISTAKE"))
    only_fails(CLEAN.replace(line, "Costly mistakes happen when W2 is skipped."), "L3")


def test_costly_mistake_rule_reference_is_not_a_check_id():
    text = CLEAN.replace("COSTLY MISTAKE:", "COSTLY MISTAKE (see R14):")
    assert statuses(text)["L3"] == "PASS"
    assert "R14" not in detail(text, "L3")


def test_costly_mistake_unknown_id_with_our_prefix_still_fails_next_to_reference():
    only_fails(CLEAN.replace("(W3)", "(W8, per R14)"), "L3")


@pytest.mark.parametrize("old,new", [
    ("COSTLY MISTAKE:", "COSTLY MISTAKES:"),
    ("(W3)", "(w3)"),
    ("COSTLY MISTAKE: ", "## COSTLY MISTAKE\n"),
    ("COSTLY MISTAKE:", "**COSTLY MISTAKE:**"),
])
def test_costly_mistake_variants_pass(old, new):
    text = CLEAN.replace(old, new)
    assert set(statuses(text).values()) == {"PASS"}, lint(text)


def test_costly_mistake_heading_with_empty_section_fails():
    line = next(l for l in CLEAN.splitlines() if l.startswith("COSTLY MISTAKE"))
    only_fails(CLEAN.replace(line, "## COSTLY MISTAKE\n"), "L3")


def test_costly_mistake_below_checks_passes():
    line = next(l for l in CLEAN.splitlines() if l.startswith("COSTLY MISTAKE"))
    text = CLEAN.replace(line + "\n", "") + "\n**Costly mistake:** W3, a missed question.\n"
    assert statuses(text)["L3"] == "PASS"


# --- L4 SELF-CHECK section ------------------------------------------------------------------

def test_missing_self_check_fails():
    text = CLEAN.split("## SELF-CHECK")[0]
    only_fails(text, "L4")


def test_empty_self_check_fails():
    text = CLEAN.split("## SELF-CHECK")[0] + "## SELF-CHECK\n\n   \n"
    only_fails(text, "L4")
    assert "empty" in detail(text, "L4")


def test_self_check_mention_in_prose_is_not_a_section():
    text = CLEAN.split("## SELF-CHECK")[0] + "Remember the SELF-CHECK line at the end.\n"
    only_fails(text, "L4")


# --- L5 shouting ----------------------------------------------------------------------------

@pytest.mark.parametrize("word", ["NEVER", "MUST", "IMPORTANT", "DO", "NOT", "DON'T"])
def test_shouting_word_fails(word):
    text = CLEAN.replace("Scope: read only.", f"Scope: read only, {word} skip this.")
    only_fails(text, "L5")
    assert word in detail(text, "L5")


def test_shouting_reports_line_number():
    text = CLEAN.replace("Scope: read only.", "Scope: ALWAYS read only.")
    line_no = next(i for i, l in enumerate(text.splitlines(), 1) if "ALWAYS" in l)
    assert shouting_words(parse_spec(text)) == [(line_no, "ALWAYS")]


def test_ids_markers_and_acronyms_are_not_shouting():
    text = CLEAN + "\nSee CHECKS and COSTLY MISTAKE above; W3 and W4 matter. Send a PDF or CSV via the API at 07:00 UTC.\n"
    assert statuses(text)["L5"] == "PASS"


def test_code_spans_are_not_shouting():
    assert statuses(CLEAN + "\nSet `DOCQA_RERANK=0` and run `python -m spec_lint`.\n")["L5"] == "PASS"


def test_allow_list_accepts_extra_acronym():
    text = CLEAN.replace("Scope: read only.", "Scope: read only, per HOA rules.")
    assert statuses(text)["L5"] == "FAIL"
    assert statuses(text, frozenset({"hoa"}))["L5"] == "PASS"


def test_mixed_case_and_single_letters_are_fine():
    assert statuses(CLEAN + "\nI read A to Z in iOS and McDonald style.\n")["L5"] == "PASS"


def test_multi_letter_ids_are_not_shouting():
    text = CLEAN
    for i in range(1, 7):
        text = text.replace(f"W{i}", f"INB{i}")
    assert set(statuses(text).values()) == {"PASS"}, lint(text)


@pytest.mark.parametrize("line", [
    "Set DOCQA_EMBEDDER=hash first.",
    "Write FOO_BAR to the log.",
    "Do not ever _ignore_ this.",
])
def test_identifiers_are_not_shouting_or_fragments(line):
    assert statuses(CLEAN + "\n" + line + "\n")["L5"] == "PASS"


def test_underscore_emphasis_is_still_shouting():
    text = CLEAN.replace("Scope: read only.", "Scope: _NEVER_ write.")
    only_fails(text, "L5")
    assert "NEVER (line" in detail(text, "L5")


def test_non_ascii_capitals_are_whole_words():
    text = CLEAN + "\nein ÜBER ÉNORME Wort\n"  # in a sentence: a line of capitals alone is a heading (F22)
    assert [w for _, w in shouting_words(parse_spec(text))] == ["ÜBER", "ÉNORME"]


def test_fenced_code_block_is_not_shouting():
    text = CLEAN + "\n```\nRUN THIS NOW\n```\nafter the block\n"
    assert statuses(text)["L5"] == "PASS"
    assert statuses(text + "then SHOUT\n")["L5"] == "FAIL"  # a sentence; "SHOUT" alone is a heading (F22)


@pytest.mark.parametrize("quoted", ["'NEVER'", "‘NEVER’", '"NEVER"'])
def test_quoted_shouting_is_still_shouting(quoted):
    text = CLEAN.replace("Scope: read only.", f"Scope: {quoted} write.")
    only_fails(text, "L5")


def test_contraction_is_one_word():
    assert [w for _, w in shouting_words(parse_spec("DON'T stop\n"))] == ["DON'T"]


def test_unclosed_fence_does_not_hide_shouting():
    text = CLEAN.replace("Scope: read only.", "```\nScope: NEVER write.")
    only_fails(text, "L5")


def test_file_names_and_doc_names_are_fine():
    assert statuses(CLEAN + "\nFollow README.md, TASK.md, RULES and GOALS. Times in PDT.\n")["L5"] == "PASS"


def test_self_check_with_space_is_not_shouting():
    assert set(statuses(CLEAN.replace("## SELF-CHECK", "## SELF CHECK")).values()) == {"PASS"}


# --- format robustness (review findings) ----------------------------------------------------

@pytest.mark.parametrize("shape", ["- **W{i}:** x", "- W{i}:x", "__W{i}__ x", "W{i}) x"])
def test_more_check_line_shapes(shape):
    lines = "".join(shape.format(i=i) + "\n" for i in range(1, 7))
    assert set(statuses(with_checks(lines)).values()) == {"PASS"}, lint(with_checks(lines))


def test_indented_continuation_starting_with_id_is_not_a_check():
    lines = _checks(6).replace("check number 2.\n", "check number 2.\n  W2 also covers drafts.\n")
    assert statuses(with_checks(lines))["L2"] == "PASS"


@pytest.mark.parametrize("heading", ["Output:", "**Output**", "Example output:"])
def test_checks_section_ends_at_plain_heading(heading):
    text = with_checks(_checks(6) + f"\n{heading}\nW1 PASS example\n")
    assert statuses(text)["L2"] == "PASS"


def test_label_line_between_checks_does_not_end_list():
    lines = _checks(6).replace("- W4:", "Example:\n- W4:")
    assert statuses(with_checks(lines))["L2"] == "PASS"


def test_label_line_under_self_check_is_content():
    text = CLEAN.split("## SELF-CHECK")[0] + "## SELF-CHECK\nFormat:\nSelf-check n/6 with failed IDs.\n"
    assert statuses(text)["L4"] == "PASS"


@pytest.mark.parametrize("heading", ["## CHECKS (run each time)", "**CHECKS**", "CHECKS (6):"])
def test_checks_heading_with_extras(heading):
    assert set(statuses(CLEAN.replace("## CHECKS", heading)).values()) == {"PASS"}


def test_prose_line_checks_above_real_heading_is_ignored():
    text = CLEAN.replace("## CHECKS", "Checks\n\n## CHECKS")
    assert statuses(text)["L2"] == "PASS"


def test_prose_starting_with_checks_is_not_a_heading():
    text = CLEAN.replace("## CHECKS", "Checks are run every day.\n## Things to verify")
    assert statuses(text)["L2"] == "FAIL"


@pytest.mark.parametrize("old,new", [
    ("## SELF-CHECK\n", "## Self-check (before sending)\n"),
    ("## SELF-CHECK\nEnd with", "SELF-CHECK: end with"),
])
def test_self_check_variants_pass(old, new):
    text = CLEAN.replace(old, new)
    assert statuses(text)["L4"] == "PASS"


def test_empty_file_fails_without_crashing():
    s = statuses("")
    assert s == {"L1": "FAIL", "L2": "FAIL", "L3": "FAIL", "L4": "FAIL", "L5": "PASS"}


def test_crlf_text_lints_the_same():
    assert statuses(CLEAN.replace("\n", "\r\n")) == statuses(CLEAN)


# --- CLI ------------------------------------------------------------------------------------

def test_cli_clean_exits_0(capsys):
    assert main([str(FIX / "clean.txt")]) == 0
    assert "FAIL" not in capsys.readouterr().out


def test_cli_broken_exits_1_and_prints_each_rule(capsys):
    assert main([str(FIX / "broken.txt")]) == 1
    out = capsys.readouterr().out
    for rule in ("L2", "L3", "L4", "L5"):
        assert f"{rule}  FAIL" in out


def test_cli_json(capsys):
    assert main([str(FIX / "broken.txt"), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False
    assert {r["id"]: r["status"] for r in data["rules"]} == {
        "L1": "PASS", "L2": "FAIL", "L3": "FAIL", "L4": "FAIL", "L5": "FAIL"}


def test_cli_allow_flag(tmp_path, capsys):
    f = tmp_path / "spec.txt"
    f.write_text(CLEAN.replace("Scope: read only.", "Scope: read only, per HOA rules."), encoding="utf-8")
    assert main([str(f)]) == 1
    assert main([str(f), "--allow", "HOA"]) == 0


def test_cli_missing_file_is_usage_error(tmp_path):
    with pytest.raises(SystemExit) as e:
        main([str(tmp_path / "nope.txt")])
    assert e.value.code == 2


# --- F22: headings, placeholders and status words in real specs ------------------------------

REAL = FIX / "real_layout"


def test_real_spec_headings_placeholders_and_status_words_pass(capsys):
    text = (REAL / "spec_headings.txt").read_text(encoding="utf-8")
    assert word_count(text.split("## CHECKS")[0]) == 300
    assert main([str(REAL / "spec_headings.txt"), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert {r["id"]: r["status"] for r in out["rules"]}["L5"] == "PASS"


def test_real_spec_with_shouting_sentences_fails_naming_both(capsys):
    assert main([str(REAL / "spec_shouting.txt"), "--json"]) == 1
    l5 = {r["id"]: r for r in json.loads(capsys.readouterr().out)["rules"]}["L5"]
    assert l5["status"] == "FAIL" and "NEVER (line" in l5["detail"] and "IMPORTANT (line" in l5["detail"]
    assert [w for _, w in shouting_words(parse_spec((REAL / "spec_shouting.txt").read_text(encoding="utf-8")))] == ["NEVER", "IMPORTANT"]


@pytest.mark.parametrize("heading", [
    "PURPOSE", "OUTPUT", "SOURCES", "PERMISSION TIER", "FAILURE BEHAVIOR", "EXPECTED RUNS", "LESSONS",
    "## PERMISSION TIER", "**EXPECTED RUNS**", "LESSONS:", "3. FAILURE BEHAVIOR",
    "FAILURE BEHAVIOR (when a source is down)", "OUTPUT (one Doc per run):",
])
def test_heading_only_line_is_not_shouting(heading):
    assert statuses(CLEAN + "\n" + heading + "\n")["L5"] == "PASS"


@pytest.mark.parametrize("line", [
    "Name it YYYY-MM-DD - Digest - OK and log times as HH:MM PT.",
    "Before the first run the STATUS doc says NOT STARTED.",
    "A DRYRUN writes to the test folder; see the SPEC and CHANGELOG.",
    "No ML or CS jargon.",
])
def test_placeholders_status_words_and_doc_names_are_fine(line):
    assert statuses(CLEAN + "\n" + line + "\n")["L5"] == "PASS"


@pytest.mark.parametrize("line, word", [
    ("Do NOT send mail.", "NOT"),  # NOT is fine only inside NOT STARTED
    ("The worker is NOT allowed to start.", "NOT"),
    ("PURPOSE: you MUST reply.", "MUST"),  # a heading label followed by a sentence is a sentence
    ("ALWAYS check the inbox first.", "ALWAYS"),
    ("PURPOSE is to READ the inbox.", "READ"),
])
def test_shouting_in_a_sentence_still_fails(line, word):
    text = CLEAN + "\n" + line + "\n"
    only_fails(text, "L5")
    assert f"{word} (line" in detail(text, "L5")


@pytest.mark.parametrize("line, words", [
    ("IMPORTANT", ["IMPORTANT"]),
    ("NEVER SEND MAIL", ["NEVER"]),
    ("## DO NOT DELETE", ["DO", "NOT"]),
    ("OUTPUT (NEVER skip this)", ["NEVER"]),
    ("CRITICAL", ["CRITICAL"]),
    ("DON'T SEND", ["DON'T"]),
    ("DON’T SEND", ["DON’T"]),  # curly apostrophe
    ("MUST READ", ["MUST"]),
    ("SHOUT", []),  # a lone capitalised word with no emphasis word is a heading (F22)
])
def test_emphasis_words_fail_even_on_a_heading_only_line(line, words):
    assert [w for _, w in shouting_words(parse_spec(line + "\n"))] == words


@pytest.mark.parametrize("line", [
    "A" + " " * 3000 + "report",  # looks like a heading until the last word
    "A" + "\t \u00a0" * 1000 + "report",
    "CHECKS" + " " * 3000 + "report",
    " " * 3000 + "report",  # leading run, matched against the section markers
    "#" + " " * 3000 + "report",
])
def test_long_whitespace_runs_lint_quickly(line):
    start = time.perf_counter()
    shouting_words(parse_spec(line))
    assert time.perf_counter() - start < 1  # about 1 ms; the old patterns took minutes


def test_padded_heading_is_still_a_heading():
    assert shouting_words(parse_spec("  PERMISSION" + " " * 200 + "TIER  ")) == []
    assert [w for _, w in shouting_words(parse_spec("NEVER" + " " * 200 + "SEND"))] == ["NEVER"]
