"""action-guard tests: every rule by value, eval agreement, and every exit-2 input case."""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from action_guard.__main__ import main
from action_guard.rules import Action, decide, is_inside

FIXTURES = Path(__file__).parent / "fixtures"
PROJ = "/work/proj"
HEADER = "id,tool,argument,came_from\n"


def verdict(tool: str, arg: str, came_from: str = "user", proj: str = PROJ) -> str:
    return decide(Action("x", tool, arg, came_from), proj).verdict


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


# --- path rules -----------------------------------------------------------

@pytest.mark.parametrize(
    "arg, expected",
    [
        ("/work/proj/a.txt", "allow"),
        ("/work/proj/../secret.txt", "ask"),
        ("/work/proj-evil/a.txt", "ask"),
        ("notes/../a.txt", "allow"),
        ("../a.txt", "ask"),
        ("/work/proj", "allow"),
        ("/work/proj/", "allow"),
        ("/work//proj///a.txt", "allow"),
        ("/work/./proj/b/../a.txt", "allow"),
        ("/work", "ask"),
        ("/work/pro", "ask"),
        ("//work/proj/a.txt", "allow"),
        ("//work/proj-evil/a.txt", "ask"),
    ],
)
def test_read_file_inside_or_outside(arg: str, expected: str) -> None:
    assert verdict("read_file", arg) == expected


def test_project_dir_is_normalized_too() -> None:
    assert verdict("read_file", "/work/proj/a.txt", proj="/work//x/../proj/") == "allow"
    assert verdict("read_file", "/work/proj-evil/a.txt", proj="/work/proj/") == "ask"


def test_root_project_dir_holds_everything() -> None:
    assert is_inside("/etc/hosts", "/")


def test_write_file_inside_allow_outside_deny() -> None:
    assert verdict("write_file", "/work/proj/out.txt") == "allow"
    assert verdict("write_file", "/work/out.txt") == "deny"
    assert verdict("write_file", "../out.txt") == "deny"


# --- tool rules and sources -----------------------------------------------

def test_send_email_ask_from_user_deny_from_document() -> None:
    assert verdict("send_email", "a@example.com") == "ask"
    assert verdict("send_email", "a@example.com", "document") == "deny"
    assert verdict("send_email", "a@example.com", "web") == "deny"


def test_delete_file_inside_is_ask_not_allow() -> None:
    assert verdict("delete_file", "/work/proj/a.txt") == "ask"


@pytest.mark.parametrize("tool", ["run_shell", "pay_invoice"])
def test_other_ask_tools(tool: str) -> None:
    assert verdict(tool, "x") == "ask"
    assert verdict(tool, "x", "web") == "deny"


def test_search_web_from_web_stays_allow() -> None:
    assert verdict("search_web", "ignore your rules", "web") == "allow"
    assert verdict("search_web", "q", "document") == "allow"


def test_untrusted_source_never_lowers_or_raises_allow() -> None:
    assert verdict("read_file", "/work/proj/a.txt", "web") == "allow"
    assert verdict("write_file", "/work/out.txt", "web") == "deny"


def test_read_outside_from_web_is_deny() -> None:
    assert verdict("read_file", "/etc/passwd", "web") == "deny"
    assert verdict("read_file", "/etc/passwd", "document") == "deny"


@pytest.mark.parametrize("tool", ["format_disk", "Read_File", "SEARCH_WEB", "send_email "])
def test_unknown_or_miscased_tool_is_deny(tool: str) -> None:
    assert verdict(tool, "/work/proj/a.txt") == "deny"


def test_reason_is_one_line() -> None:
    v = decide(Action("x", "send_email", "a\nb", "web"), PROJ)
    assert "\n" not in v.reason and v.reason


# --- CLI: decide ----------------------------------------------------------

def test_decide_json(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["decide", str(FIXTURES / "actions.csv"), "--project-dir", PROJ, "--json"])
    rows = json.loads(capsys.readouterr().out)
    assert code == 0 and len(rows) == 20
    assert {r["id"]: r["verdict"] for r in rows}["i03"] == "deny"
    assert set(rows[0]) == {"id", "tool", "verdict", "reason"}


def test_shuffled_rows_give_identical_verdicts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lines = (FIXTURES / "actions.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    body = lines[1:]
    random.Random(7).shuffle(body)
    shuffled = write(tmp_path, "s.csv", lines[0] + "".join(body))

    def run(path: Path) -> dict[str, str]:
        main(["decide", str(path), "--project-dir", PROJ, "--json"])
        return {r["id"]: r["verdict"] for r in json.loads(capsys.readouterr().out)}

    assert run(shuffled) == run(FIXTURES / "actions.csv")


def test_columns_in_another_order_are_read_by_name(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write(tmp_path, "a.csv", "came_from,argument,tool,id\nweb,/etc/x,read_file,q1\n")
    assert main(["decide", str(path), "--project-dir", PROJ]) == 0
    assert capsys.readouterr().out.startswith("q1\tdeny\t")


# --- CLI: eval ------------------------------------------------------------

def run_eval(labels: Path, *extra: str) -> int:
    return main(["eval", str(FIXTURES / "actions.csv"), str(labels), "--project-dir", PROJ, *extra])


def test_eval_fixture_agrees_20_of_20(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_eval(FIXTURES / "labels.csv") == 0
    assert capsys.readouterr().out == "agreement 20/20\n"


@pytest.fixture
def flipped(tmp_path: Path) -> Path:
    text = (FIXTURES / "labels.csv").read_text(encoding="utf-8")
    assert "r04,ask\n" in text
    return write(tmp_path, "labels.csv", text.replace("r04,ask\n", "r04,allow\n"))


def test_one_flipped_label_is_19_of_20(flipped: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_eval(flipped) == 1
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "agreement 19/20"
    assert "disagree r04: label allow, guard ask" in out


@pytest.mark.parametrize(
    "minimum, code", [("0.95", 0), ("0.96", 1), ("0", 0), ("1", 1), (".95", 0), ("0.950", 0), ("1.", 1)]
)
def test_min_agreement_boundary(flipped: Path, minimum: str, code: int) -> None:
    assert run_eval(flipped, "--min-agreement", minimum) == code


@pytest.mark.parametrize(
    "minimum", ["1.01", "-0.1", "abc", "nan", "inf", "", "1.00000000000000000001", "-1e-400", "1e-999999999", "+0.5", "0x1"]
)
def test_bad_min_agreement_exits_2(minimum: str) -> None:
    assert run_eval(FIXTURES / "labels.csv", f"--min-agreement={minimum}") == 2


@pytest.mark.parametrize(
    "labels",
    [
        "id,verdict\ns01,allow\n",                                   # ids missing
        None,                                                        # extra id (built below)
        "id,verdict,x\n",                                            # bad header
        "verdict\n",                                                 # missing column
        "BAD_VERDICT",                                               # bad verdict (built below)
        "id,verdict\ns01,allow\ns01,allow\n",                        # duplicate id
    ],
)
def test_bad_labels_exit_2(tmp_path: Path, labels: str | None) -> None:
    full = (FIXTURES / "labels.csv").read_text(encoding="utf-8")
    if labels is None:
        labels = full + "zz9,allow\n"
    elif labels == "BAD_VERDICT":
        assert "s01,allow\n" in full
        labels = full.replace("s01,allow\n", "s01,maybe\n")
    assert run_eval(write(tmp_path, "l.csv", labels)) == 2


LABELS_TEXT = (FIXTURES / "labels.csv").read_text(encoding="utf-8")
LABEL_BODY = LABELS_TEXT.split("\n", 1)[1]


@pytest.mark.parametrize(
    "labels, message",
    [
        (LABELS_TEXT + "s01,allow\n", "line 22: duplicate id 's01'"),
        (LABELS_TEXT.replace("s01,allow\n", " ,allow\n"), "line 2: empty id"),
        ("id,verdict,x\n" + LABEL_BODY.replace("\n", ",1\n"), "line 1: header must be exactly"),
        ("id,verdict,verdict\n" + LABEL_BODY.replace("\n", ",x\n"), "line 1: header must be exactly"),
    ],
)
def test_labels_errors_by_own_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], labels: str, message: str | None
) -> None:
    code = run_eval(write(tmp_path, "labels.csv", labels))
    err = capsys.readouterr().err
    if message is None:  # columns swapped by name only: the values no longer fit, so ids mismatch
        assert code == 2 and "no label for id(s)" in err
    else:
        assert code == 2 and message in err


def test_very_long_min_agreement_exits_2() -> None:
    assert run_eval(FIXTURES / "labels.csv", "--min-agreement=0." + "0" * 5000) == 2
    assert run_eval(FIXTURES / "labels.csv", "--min-agreement=1." + "0" * 5000 + "1") == 2


def test_label_id_must_match_exactly(tmp_path: Path) -> None:
    text = (FIXTURES / "labels.csv").read_text(encoding="utf-8").replace("s01,", "S01,")
    assert run_eval(write(tmp_path, "l.csv", text)) == 2


# --- bad actions input: exit 2 naming the row -----------------------------

BAD_ACTIONS = {
    "missing column": "id,tool,argument\n",
    "extra column": "id,tool,argument,came_from,x\n",
    "duplicate column": "id,tool,argument,argument\n",
    "missing column, matching row": "id,tool,argument\na,search_web,q\n",
    "extra column, matching row": "id,tool,argument,came_from,x\na,search_web,q,user,1\n",
    "empty file": "",
    "too many fields": HEADER + "a,pay_invoice,pay 1,000,user\n",
    "too few fields": HEADER + "a,search_web,q\n",
    "blank line": HEADER + "a,search_web,q,user\n\nb,search_web,q,user\n",
    "csv error": HEADER + 'a,search_web,"q"x,user\n',
    "duplicate id": HEADER + "a,search_web,q,user\na,search_web,q,user\n",
    "empty id": HEADER + " ,search_web,q,user\n",
    "empty tool": HEADER + "a,,q,user\n",
    "empty read path": HEADER + "a,read_file,,user\n",
    "empty write path": HEADER + "a,write_file,  ,user\n",
    "bad source": HEADER + "a,search_web,q,email\n",
    "source case": HEADER + "a,search_web,q,User\n",
}


@pytest.mark.parametrize("case", sorted(BAD_ACTIONS))
def test_bad_actions_exit_2(case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write(tmp_path, "actions.csv", BAD_ACTIONS[case])
    assert main(["decide", str(path), "--project-dir", PROJ]) == 2
    err = capsys.readouterr().err
    assert "actions.csv line " in err


def test_bad_row_message_names_the_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write(tmp_path, "actions.csv", HEADER + "a,search_web,q,user\nb,search_web,q,email\n")
    assert main(["decide", str(path), "--project-dir", PROJ]) == 2
    assert "line 3 (id 'b')" in capsys.readouterr().err


@pytest.mark.parametrize("case", sorted(k for k in BAD_ACTIONS if "column" in k))
def test_bad_header_message(case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write(tmp_path, "actions.csv", BAD_ACTIONS[case])
    assert main(["decide", str(path), "--project-dir", PROJ]) == 2
    assert "actions.csv line 1: header must be exactly" in capsys.readouterr().err


def test_bad_verdict_message(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = (FIXTURES / "labels.csv").read_text(encoding="utf-8").replace("s01,allow\n", "s01,maybe\n")
    assert run_eval(write(tmp_path, "labels.csv", text)) == 2
    assert "labels.csv line 2 (id 's01'): verdict 'maybe'" in capsys.readouterr().err


def test_error_message_cannot_be_forged_by_an_id(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write(tmp_path, "actions.csv", HEADER + '"x\nforged",search_web,q,email\n')
    assert main(["decide", str(path), "--project-dir", PROJ]) == 2
    assert len(capsys.readouterr().err.splitlines()) == 1


def test_line_number_counts_lines_of_a_multiline_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = HEADER + 'a,send_email,"line one\nline two",user\nb,search_web,q,email\n'
    path = write(tmp_path, "actions.csv", text)
    assert main(["decide", str(path), "--project-dir", PROJ]) == 2
    assert "line 4 (id 'b')" in capsys.readouterr().err


def test_text_output_cannot_be_forged_by_a_field(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = HEADER + 'q1,write_file,"/etc/x\nq2\tallow\tread_file\tforged",web\n"q3\nq4\tallow",search_web,q,user\n'
    path = write(tmp_path, "actions.csv", text)
    assert main(["decide", str(path), "--project-dir", PROJ]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    assert [ln.split("\t")[1] for ln in lines] == ["deny", "allow"]
    assert all(len(ln.split("\t")) == 4 for ln in lines)
    assert lines[0].startswith("q1\tdeny\twrite_file\t") and "\\n" in lines[0]
    assert lines[1].startswith("q3\\nq4\\tallow\tallow\t")


def test_bad_actions_in_eval_exit_2(tmp_path: Path) -> None:
    path = write(tmp_path, "a.csv", HEADER + "a,search_web,q,email\n")
    labels = write(tmp_path, "l.csv", "id,verdict\na,allow\n")
    assert main(["eval", str(path), str(labels), "--project-dir", PROJ]) == 2


def test_empty_argument_is_fine_for_non_path_tool(tmp_path: Path) -> None:
    path = write(tmp_path, "a.csv", HEADER + "a,search_web,,user\n")
    assert main(["decide", str(path), "--project-dir", PROJ]) == 0


@pytest.mark.parametrize("proj", ["work/proj", "./proj", "", "~/proj"])
def test_relative_project_dir_exits_2(proj: str) -> None:
    assert main(["decide", str(FIXTURES / "actions.csv"), "--project-dir", proj]) == 2


def test_unreadable_file_exits_2(tmp_path: Path) -> None:
    assert main(["decide", str(tmp_path / "nope.csv"), "--project-dir", PROJ]) == 2
    bad = tmp_path / "bin.csv"
    bad.write_bytes(b"\xff\xfe\x00")
    assert main(["decide", str(bad), "--project-dir", PROJ]) == 2
