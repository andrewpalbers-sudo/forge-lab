"""pm-approvals: each test fails without the rule it names."""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from pm_approvals.__main__ import load_fake, main
from pm_approvals.draft import check_draft, draft_all, draft_one, fallback_text, money
from pm_approvals.jobs import Job, JobError, parse_jobs
from approvals_fake import CannedClient

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
PACKAGE = HERE.parent / "pm_approvals"
HEADER = "job_id,owner,vendor,description,estimate,limit\n"


def job(job_id: str = "J1", estimate: int = 125000, limit: int = 50000) -> Job:
    return Job(job_id, "Harbor View LLC", "Northgate Plumbing", "Replace water heater", estimate, limit)


GOOD = "Job J1: Northgate Plumbing quotes $1,250.00, above your $500.00 limit. Reply APPROVE J1."


class Fixed:
    def __init__(self, reply: object) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.reply  # type: ignore[return-value]


class Boom:
    def complete(self, prompt: str) -> str:
        raise TimeoutError("slow")


# --- fact check -------------------------------------------------------------------------

def test_draft_with_all_four_facts_is_model() -> None:
    d = draft_one(job(), Fixed(GOOD))
    assert (d.status, d.text, d.reasons) == ("model", GOOD, [])


def test_estimate_off_by_one_cent_is_fallback() -> None:
    reasons = check_draft(job(), GOOD.replace("$1,250.00", "$1,249.99"))
    assert reasons == ["estimate $1,250.00 missing", "extra amount $1,249.99"]


def test_extra_amount_is_fallback_even_with_all_facts() -> None:
    text = GOOD + " Permits add $900.00."
    assert check_draft(job(), text) == ["extra amount $900.00"]
    assert draft_one(job(), Fixed(text)).status == "fallback"


def test_amount_equal_in_value_but_unformatted_is_allowed_once_facts_present() -> None:
    # $1250.00 is the estimate's value, so it is not an extra amount; the formatted one is present.
    assert check_draft(job(), GOOD + " That is $1250.00 in total.") == []


def test_estimate_only_unformatted_is_missing() -> None:
    assert check_draft(job(), GOOD.replace("$1,250.00", "$1250.00")) == ["estimate $1,250.00 missing"]


def test_formatted_amount_inside_a_larger_one_does_not_count() -> None:
    reasons = check_draft(job(), GOOD.replace("$1,250.00", "$11,250.00"))
    assert reasons == ["estimate $1,250.00 missing", "extra amount $11,250.00"]


def test_estimate_only_as_prefix_of_a_longer_amount_is_missing() -> None:
    reasons = check_draft(job(), GOOD.replace("$1,250.00", "$1,250.001"))
    assert reasons == ["estimate $1,250.00 missing", "unreadable amount $1,250.001"]


def test_limit_missing() -> None:
    assert check_draft(job(), GOOD.replace(", above your $500.00 limit", "")) == ["limit $500.00 missing"]


def test_different_job_id_is_fallback() -> None:
    assert check_draft(job(), GOOD.replace("J1", "J7")) == ["job_id J1 missing"]


def test_vendor_missing_is_fallback() -> None:
    assert check_draft(job(), GOOD.replace("Northgate Plumbing", "the plumber")) == ["vendor Northgate Plumbing missing"]


@pytest.mark.parametrize("reply", ["", "   \n"])
def test_empty_reply_is_fallback(reply: str) -> None:
    d = draft_one(job(), Fixed(reply))
    assert (d.status, d.reasons) == ("fallback", ["empty reply"])


def test_job_id_must_be_whole_token_short_id() -> None:
    assert check_draft(job("J1"), GOOD.replace("Job J1", "Job J12").replace("APPROVE J1", "APPROVE")) == ["job_id J1 missing"]


def test_job_id_must_be_whole_token_long_id() -> None:
    assert check_draft(job("J12"), GOOD) == ["job_id J12 missing"]
    assert check_draft(job("J12"), GOOD.replace("Job J1", "Job").replace("APPROVE J1", "APPROVE")) == ["job_id J12 missing"]
    assert check_draft(job("J12"), GOOD.replace("J1", "J12")) == []


def test_numeric_job_id_inside_an_amount_does_not_count() -> None:
    for jid in ("500", "250", "00"):
        text = GOOD.replace("Job J1", "Job 777").replace("APPROVE J1", "APPROVE")
        assert check_draft(job(jid), text) == [f"job_id {jid} missing"]
    assert check_draft(job("500"), GOOD.replace("J1", "500")) == []


@pytest.mark.parametrize("line", ["Please approve the repair.", "Reply APPROVE or DECLINE J1.",
                                  "We hope you approve this quote."])
def test_the_word_approve_without_an_id_is_not_a_reason(line: str) -> None:
    # Only a missing fact or an extra amount sends a draft to fallback (Gatekeeper round 1 on #40).
    assert check_draft(job(), GOOD + " " + line) == []
    assert draft_one(job(), Fixed(GOOD + " " + line)).status == "model"


@pytest.mark.parametrize("extra", ["$1,250.00,000", "$500.00.75", "$500k", "$500.00 million", "$1,250.00M",
                                   "$ 900.00", "$**900**", "$.99", "$\uff19\uff10\uff10", "\uff04900.00"])
def test_every_dollar_sign_must_start_a_readable_amount(extra: str) -> None:
    reasons = check_draft(job(), GOOD + f" Total {extra} today.")
    assert any(r.startswith("unreadable amount ") for r in reasons), reasons


def test_sentence_punctuation_after_an_amount_is_not_part_of_it() -> None:
    assert check_draft(job(), GOOD.replace("$500.00 limit", "limit of $500.00.")) == []
    assert check_draft(job(), GOOD + " Means $500.00, not more; ok $1,250.00... thanks") == []


def test_job_id_followed_by_punctuation_counts() -> None:
    assert check_draft(job(), GOOD.replace("Job J1:", "Job (J1).")) == []


@pytest.mark.parametrize("bad", ["$1,2,50.00", "$1250.5", "$1,250.001"])
def test_malformed_amount_is_fallback(bad: str) -> None:
    assert f"unreadable amount {bad}" in check_draft(job(), GOOD + f" Or {bad}.")


def test_trailing_comma_is_not_part_of_amount() -> None:
    assert check_draft(job(), GOOD.replace("$1,250.00,", "$1,250.00,,")) == []


def test_non_text_reply_and_client_error_fall_back() -> None:
    assert draft_one(job(), Fixed(None)).reasons == ["reply is not text"]
    d = draft_one(job(), Boom())
    assert (d.status, d.reasons) == ("fallback", ["client error: TimeoutError"])


# --- formatting and template ------------------------------------------------------------

@pytest.mark.parametrize("cents,text", [(125000, "$1,250.00"), (5, "$0.05"), (100000050, "$1,000,000.50"), (99999, "$999.99")])
def test_money_formats_with_thousands_commas(cents: int, text: str) -> None:
    assert money(cents) == text


def test_fallback_text_matches_fixture_byte_for_byte() -> None:
    j = Job("J2", "Maple Court Owners", "Ridge Roofing", "Patch roof over unit 3", 320000, 100000)
    text = fallback_text(j)
    assert text.encode() == (FIXTURES / "expected_fallback_J2.txt").read_bytes()
    for fact in ("J2", "Ridge Roofing", "$3,200.00", "$1,000.00", "Patch roof over unit 3",
                 "Reply APPROVE J2 or DECLINE J2."):
        assert fact in text


def test_fallback_replaces_draft_and_keeps_reasons() -> None:
    d = draft_one(job(), Fixed("Please approve."))
    assert d.status == "fallback" and d.text == fallback_text(job())
    assert len(d.reasons) == 4


def test_prompt_carries_the_facts() -> None:
    client = Fixed(GOOD)
    draft_one(job(), client)
    (prompt,) = client.prompts
    for fact in ('<job id="J1">', "Northgate Plumbing", "$1,250.00", "$500.00"):
        assert fact in prompt


# --- canned fake and CLI ----------------------------------------------------------------

def test_fake_only_sees_the_prompt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    jobs = parse_jobs((FIXTURES / "jobs.csv").read_text())
    monkeypatch.chdir(tmp_path)  # no jobs.csv here

    def no_files(*args: object, **kwargs: object) -> None:
        raise AssertionError("the fake client opened a file")

    monkeypatch.setattr("builtins.open", no_files)
    monkeypatch.setattr("io.open", no_files)
    monkeypatch.setattr(Path, "read_text", no_files)
    client = load_fake()  # import the fake while reads are blocked too
    assert [d.status for d in draft_all(jobs, client)] == ["model", "fallback", "fallback", "fallback"]
    assert client.complete("no tag, no file") == ""


def test_fixture_run_statuses() -> None:
    jobs = parse_jobs((FIXTURES / "jobs.csv").read_text())
    got = {d.job_id: (d.status, d.reasons) for d in draft_all(jobs, CannedClient())}
    assert got == {
        "J1": ("model", []),
        "J2": ("fallback", ["estimate $3,200.00 missing", "extra amount $3,199.99"]),
        "J3": ("fallback", ["extra amount $900.00"]),
        "J12": ("fallback", ["job_id J12 missing"]),
    }


def test_cli_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["draft", str(FIXTURES / "jobs.csv"), "--fake", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [(r["job_id"], r["status"]) for r in rows] == [
        ("J1", "model"), ("J2", "fallback"), ("J3", "fallback"), ("J12", "fallback")]
    assert rows[1]["text"] == (FIXTURES / "expected_fallback_J2.txt").read_text()


def test_cli_text(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["draft", str(FIXTURES / "jobs.csv"), "--fake"]) == 0
    out = capsys.readouterr().out
    assert "== J1 [model]" in out and "== J3 [fallback] reasons: extra amount $900.00" in out


def test_cli_without_fake_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["draft", str(FIXTURES / "jobs.csv")]) == 2


# --- nothing is sent --------------------------------------------------------------------

FORBIDDEN = {"smtplib", "socket", "http", "urllib", "requests", "ssl", "subprocess"}


def _imported(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_package_imports_no_network_or_mail_module() -> None:
    files = sorted(PACKAGE.glob("*.py"))
    assert len(files) >= 3
    for path in files:
        assert not (_imported(path) & FORBIDDEN), path.name


def test_import_scan_catches_forbidden_imports(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text("import os\nfrom urllib.request import urlopen\nimport http.client\n")
    assert _imported(probe) & FORBIDDEN == {"urllib", "http"}


# --- bad input exits 2 ------------------------------------------------------------------

BAD = {
    "bad amount": HEADER + "J1,O,V,D,12x0,500\n",
    "three decimals": HEADER + "J1,O,V,D,1250.001,500\n",
    "negative": HEADER + "J1,O,V,D,-1250,500\n",
    "unquoted comma": HEADER + "J1,O,V,D,2500,1,000\n",  # would read as limit $0.01
    "estimate equals limit": HEADER + "J1,O,V,D,500,500\n",
    "estimate below limit": HEADER + "J1,O,V,D,400,500.00\n",
    "duplicate job_id": HEADER + "J1,O,V,D,1250,500\nJ1,O,W,E,900,100\n",
    "missing column": "job_id,owner,vendor,description,estimate\nJ1,O,V,D,1250\n",
    "limit cell missing (bad amount)": HEADER + "J1,O,V,D,1250\n",
    "header only, column missing": "job_id,owner,vendor,description,estimate\n",
    "quote swallows the amounts": HEADER + 'J1,O,V,"D,1250,500\n',
    "quote swallows the next row": HEADER + 'J1,O,V,"D,1250,500\nJ2,P,W,"E",900,100\n',
    "quote in last column swallows rows": "job_id,owner,vendor,estimate,limit,description\n"
        'J1,O,V,1250,500,"oops\nJ2,P,W,900,100,E\nJ3,Q,X,800,100,F\n',
    "stray quote in an amount": HEADER + 'J1,O,V,D,1250,"50"0\n',
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_bad_input_raises(name: str) -> None:
    with pytest.raises(JobError):
        parse_jobs(BAD[name])


@pytest.mark.parametrize("name", sorted(BAD))
def test_bad_input_exits_2(name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "jobs.csv"
    path.write_text(BAD[name])
    assert main(["draft", str(path), "--fake"]) == 2
    assert capsys.readouterr().out == ""


def test_unreadable_file_exits_2(tmp_path: Path) -> None:
    assert main(["draft", str(tmp_path / "nope.csv"), "--fake"]) == 2


def test_bom_csv_reads(tmp_path: Path) -> None:
    path = tmp_path / "jobs.csv"
    path.write_bytes(b"\xef\xbb\xbf" + (FIXTURES / "jobs.csv").read_bytes())
    assert main(["draft", str(path), "--fake"]) == 0


def test_good_row_parses_to_cents() -> None:
    (j,) = parse_jobs(HEADER + "J9,O,V,D,1250.5,500\n")
    assert (j.estimate_cents, j.limit_cents) == (125050, 50000)


@pytest.mark.parametrize("row", ['J1,O, ,D,1250,500', 'J 1,O,V,D,1250,500', 'J1,O,V,"two\nlines",1250,500',
                                 'J1,O,V,D,1250,"500"', 'J1,O,V,D,1250,500,,'])
def test_text_fields_outside_the_exit_2_list_are_accepted(row: str) -> None:
    # Exit 2 is only for a bad amount, estimate not above limit, duplicate job_id or missing column.
    (j,) = parse_jobs(HEADER + row + "\n")
    assert (j.estimate_cents, j.limit_cents) == (125000, 50000)


def test_repeated_header_column_is_not_an_error(tmp_path: Path) -> None:
    path = tmp_path / "jobs.csv"
    path.write_text("job_id,owner,vendor,description,estimate,limit,limit\nJ1,O,V,D,1250,500,100\n")
    assert main(["draft", str(path), "--fake"]) == 0
    (j,) = parse_jobs(path.read_text())
    assert j.estimate_cents == 125000 and j.limit_cents in (50000, 10000)


@pytest.mark.parametrize("name", ["unquoted comma", "limit cell missing (bad amount)", "quote swallows the amounts",
                                  "quote swallows the next row", "quote in last column swallows rows",
                                  "stray quote in an amount"])
def test_field_count_problems_are_reported_as_bad_amounts(name: str) -> None:
    with pytest.raises(JobError, match="bad amount"):
        parse_jobs(BAD[name])


def test_broken_quoting_names_the_last_good_line() -> None:
    with pytest.raises(JobError, match=r"^after line 2: bad amount: broken quoting"):
        parse_jobs(HEADER + "J0,O,V,D,1250,500\n" + BAD["quote swallows the next row"][len(HEADER):])


def test_blank_job_id_or_vendor_falls_back_instead_of_passing() -> None:
    blank_id = Job("", "O", "Northgate Plumbing", "D", 125000, 50000)
    assert check_draft(blank_id, GOOD) == ["job_id is blank in the input"]
    blank_vendor = Job("J1", "O", "", "D", 125000, 50000)
    assert check_draft(blank_vendor, GOOD) == ["vendor is blank in the input"]
    assert draft_one(blank_vendor, Fixed(GOOD)).status == "fallback"

