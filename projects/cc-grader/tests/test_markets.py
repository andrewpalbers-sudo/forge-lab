"""B5 on the market-line shapes real briefs use. Figures and sources are invented."""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

import pytest

from cc_grader import grade
from cc_grader.__main__ import main
from cc_grader.markets import grade_market_lines

FIX = Path(__file__).parent / "fixtures" / "real_layout"
SOURCED = "- S&P 500: 6,012.40 (Example Market Data, 7:51 AM PT)"
LEAD_IN = "Source: Example Market Data, updated Wed Mar 3 6:39 AM PST"


def b5(text: str, run: date | None = None):
    return next(c for c in grade(text, run).checks if c.id == "B5")


def status(*lines: str) -> str:
    return grade_market_lines(list(lines))[0]


# --- Done check ---------------------------------------------------------------------------

@pytest.mark.parametrize("name, expected, named", [
    ("markets_parenthetical", "PASS", "3 market lines"),
    ("markets_lead_in_source", "PASS", "3 market lines"),
    ("markets_unavailable_paragraph", "PASS", "2 market lines"),
    ("markets_closed", "SKIP", "markets closed"),
    ("markets_missing_time", "FAIL", "'- 10-year yield: 4.12%, source: Example Rates Feed'"),
    ("mon_ok", "PASS", "1 market lines"),
    ("email_unnumbered", "PASS", "1 market lines"),
])
def test_b5_on_fixtures(capsys, name, expected, named):
    main([str(FIX / f"{name}.txt"), "--run-date", "2027-03-01", "--json"])
    check = next(c for c in json.loads(capsys.readouterr().out)["checks"] if c["id"] == "B5")
    assert check["status"] == expected and named in check["detail"], check["detail"]


def test_absent_section_is_skip_with_the_reason():
    saturday = b5((FIX / "sat_no_markets.txt").read_text(encoding="utf-8"), date(2027, 3, 6))
    assert (saturday.status, saturday.detail) == ("SKIP", "no MARKETS section (weekend)")
    monday = b5((FIX / "mon_missing_markets.txt").read_text(encoding="utf-8"), date(2027, 3, 1))
    assert (monday.status, monday.detail) == ("SKIP", "no MARKETS section (see B2)")  # B2 fails it


# --- source and time ----------------------------------------------------------------------

@pytest.mark.parametrize("line, expected", [
    ("- Gold: 2,410.00, source: Example Metals, 07:05 PT", "PASS"),
    ("Gold: 2,410.00, Source: Example Metals, 07:05 PT", "PASS"),
    ("- Gold: 2,410.00 (+0.3%) (Example Metals, Mar 3, 7:51 AM PT)", "PASS"),
    ("- Gold: 2,410.00 (source: Example Metals, 07:05 PT)", "PASS"),
    ("- Gold: 2,410.00 (Example Metals, 7:51AM PT)", "PASS"),
    ("- **Gold:** 2,410.00, **source:** Example Metals, 07:05 PT", "PASS"),
    ("Source: Example Metals, 7:05 PT; Gold: 2,410", "PASS"),  # a lead-in that is also a market line
    ("- Gold: 2,410.00, source: 07:05 PT", "FAIL"),  # no name
    ("- Gold: 2,410.00, source: Example Metals", "FAIL"),
    ("- Gold: 2,410.00, source: Example Metals, 99:99", "FAIL"),
    ("- Gold: 2,410.00 (Example Metals)", "FAIL"),
    ("- Gold: 2,410.00 (7:51 AM PT)", "FAIL"),
    ("- Gold: 2,410.00 (as of Wed, 7:51 AM PT)", "FAIL"),
    ("- Gold: 2,410.00 (up 0.3%, 7:51 AM PT)", "FAIL"),
    ("- Gold: 2,410.00, 7:51 AM PT", "FAIL"),
    ("Gold: 2,410.00", "FAIL"),  # no bullet: still a market line
    ("Stocks look strong today.", "FAIL"),
])
def test_one_line(line, expected):
    assert status(line) == expected


def test_the_heading_time_does_not_cover_the_lines():
    text = (FIX / "email_unnumbered.txt").read_text(encoding="utf-8")
    text = text.replace("MARKETS\n", "MARKETS (as of 07:05 PT)\n").replace(", source: Example Market Data, 07:05 PT", "")
    assert b5(text).status == "FAIL"


def test_lead_in_covers_only_the_lines_below_it():
    assert status(LEAD_IN, "", "- Gold: 2,410.00") == "PASS"
    assert status("- Gold: 2,410.00", LEAD_IN, "- Silver: 31.10") == "FAIL"
    assert status(LEAD_IN, "- Gold: 2,410.00", "Source: Example Rates", "- Yield: 4.12%") == "FAIL"
    assert "'Source: Example Metals'" in grade_market_lines(["Source: Example Metals", "- Gold: 2,410.00"])[1]
    assert status("**Source:** Example Metals, 6:39 AM PT", "Gold: 2,410") == "PASS"
    assert status(LEAD_IN) == "SKIP"  # a source with nothing under it is not a pass


# --- UNAVAILABLE and closed ---------------------------------------------------------------

@pytest.mark.parametrize("lines, expected", [
    (["- Bitcoin: UNAVAILABLE (timeout)"], "PASS"),
    (["- Bitcoin: UNAVAILABLE (feed", "timed out)"], "PASS"),
    (["The feed timed out, so figures are UNAVAILABLE."], "PASS"),
    (["- Bitcoin: UNAVAILABLE"], "FAIL"),
    (["Gold: UNAVAILABLE (feed down), Silver: 31.10"], "FAIL"),  # another item's figure on the same line
    (["Silver: 31.10, Gold: UNAVAILABLE (feed down)"], "FAIL"),
    (["Gold UNAVAILABLE (feed down), Silver at 31.10"], "FAIL"),
    (["Gold: UNAVAILABLE (feed down, error: 503)"], "PASS"),
    (["UNAVAILABLE: 3 tries timed out"], "PASS"),
    (["- Bitcoin: UNAVAILABLE today (07:05 PT)"], "FAIL"),  # a time is not a reason
    (["- Bitcoin: unavailable (timeout)"], "FAIL"),
    (["- Bitcoin: UNAVAILABLE (timeout)", "- Gold: 2,410.00"], "FAIL"),
    (["Bitcoin: UNAVAILABLE (timeout)", "Gold: 2410"], "FAIL"),  # same paragraph, but it quotes a figure
    (["Bitcoin: UNAVAILABLE", "Gold: UNAVAILABLE"], "FAIL"),
    (["UNAVAILABLE: feed down", "", "Stocks look strong."], "FAIL"),  # another paragraph
])
def test_unavailable_needs_a_reason_and_covers_only_its_paragraph(lines, expected):
    assert status(*lines) == expected


@pytest.mark.parametrize("lines, expected", [
    (["- Markets closed (holiday)"], "SKIP"),
    (["US markets are closed.", "They reopen Tuesday at 6:30 AM PT."], "SKIP"),
    (["Markets closed.", "Source: Example Market Data"], "SKIP"),
    (["Markets closed.", SOURCED], "SKIP"),
    (["Markets closed.", "- S&P 500: 6,012.40"], "FAIL"),  # an unsourced figure is not excused
    (["Markets closed higher on Monday."], "FAIL"),
    ([], "SKIP"),
])
def test_closed(lines, expected):
    assert status(*lines) == expected


def test_long_lines_are_fast():
    start = time.perf_counter()
    text = (FIX / "email_unnumbered.txt").read_text(encoding="utf-8")
    b5(text.replace("MARKETS\n", "MARKETS" + " " * 20000 + "x\nMARKETS\n" + "source: " * 3000 + "\n" + "(" * 5000 + "a, " * 5000 + "\n"))
    assert time.perf_counter() - start < 1
