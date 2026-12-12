"""Synthetic TASK.md and PR-list fixtures; each test states the outcome FORGE.md's Builder protocol requires."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from forge_queue.__main__ import main
from forge_queue.prs import PR, PRListError, parse_prs
from forge_queue.queue import Queue, build_queue
from forge_queue.tasks import lint_task, load_tasks, parse_tasks

FIX = Path(__file__).parent / "fixtures"
PROJECT = Path(__file__).parent.parent
FORGE_TASKS = str(FIX / "forge-lab" / "TASK.md")
DOC_TASKS = str(FIX / "doc-assistant" / "TASK.md")
PRS = str(FIX / "prs.json")


def fixture_queue(prs: list[PR] | None = None) -> Queue:
    tasks = load_tasks(FORGE_TASKS) + load_tasks(DOC_TASKS)
    if prs is None:
        prs = parse_prs(Path(PRS).read_text(), PRS)
    return build_queue(tasks, prs)


def ready_ids(q: Queue) -> list[str | None]:
    return [t.id for t in q.ready]


def lint_of(q: Queue, task_id: str) -> list[str]:
    return next(t.errors for t in q.lint_errors if t.id == task_id)


def not_ready_reasons(q: Queue, task_id: str) -> list[str]:
    return next(reasons for t, reasons in q.not_ready if t.id == task_id)


# --- the whole fixture ------------------------------------------------------------------------

def test_fixture_ready_queue_order() -> None:
    # T3 has the top score; T2 and F2 tie at 11 and the last merged [loop] PR (F1) went to forge-lab,
    # so doc-assistant's T2 goes first; then F5 (9), then T10 (8).
    assert ready_ids(fixture_queue()) == ["T3", "T2", "F2", "F5", "T10"]


def test_repo_names_come_from_the_folder() -> None:
    q = fixture_queue()
    assert {t.id: t.repo for t in q.ready} == {
        "T3": "doc-assistant", "T2": "doc-assistant", "F2": "forge-lab", "F5": "forge-lab", "T10": "doc-assistant",
    }


# --- Done-check clauses -------------------------------------------------------------------------

def test_task_without_score_is_a_lint_error_naming_its_id() -> None:
    q = fixture_queue()
    assert lint_of(q, "F6") == ["no Score line"]
    assert "F6" not in ready_ids(q)


def test_score_parts_must_add_up() -> None:
    q = fixture_queue()
    assert lint_of(q, "F7") == ["Score parts add up to 12, not the stated total 11"]


def test_merged_blocker_makes_task_ready_open_blocker_does_not() -> None:
    q = fixture_queue()
    assert "F2" in ready_ids(q)  # blocked by F1, merged
    assert "T3" in ready_ids(q)  # blocked by T1, merged
    assert not_ready_reasons(q, "F3") == ["blocked by F4 (no merged [loop] F4: PR)"]  # F4 has only an open PR


def test_task_with_open_pr_is_not_ready() -> None:
    q = fixture_queue()
    assert not_ready_reasons(q, "F4") == ["open PR #2: [loop] F4: Widget store"]
    assert not_ready_reasons(q, "F8") == ["open PR #10: [loop] BLOCKED F8"]  # a draft BLOCKED PR counts


def test_tie_goes_to_the_other_repo() -> None:
    prs = parse_prs(Path(PRS).read_text(), PRS)
    flipped = [PR(p.number, p.title, p.state, "2026-12-12T01:00:00Z" if p.title.startswith("[loop] T1:") else p.merged_at,
                  p.head_ref, p.repo) for p in prs]
    q = fixture_queue(flipped)  # now doc-assistant got the most recent merged [loop] PR
    assert q.last_merged_repo == "doc-assistant"
    assert ready_ids(q) == ["T3", "F2", "T2", "F5", "T10"]


def test_checked_box_without_merged_pr_is_not_done() -> None:
    q = fixture_queue()
    assert "F5" in ready_ids(q)
    assert "F5" not in [t.id for t in q.done]
    assert any(w.startswith("F5 is checked off") for w in q.warnings)


def test_ready_json_prints_ordered_queue(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["ready", "--tasks", FORGE_TASKS, "--tasks", DOC_TASKS, "--prs", PRS, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [t["id"] for t in out["ready"]] == ["T3", "T2", "F2", "F5", "T10"]
    assert [t["score"] for t in out["ready"]] == [12, 11, 11, 9, 8]
    assert out["last_merged_loop_repo"] == "forge-lab"
    assert sorted(t["id"] for t in out["lint_errors"]) == ["F6", "F7", "T4", "T5", "T6"]
    assert sorted(t["id"] for t in out["not_ready"]) == ["F3", "F4", "F8"]
    assert sorted(out["done"]) == ["F1", "T1"]


# --- other rules -------------------------------------------------------------------------------

def test_merged_old_task_without_score_is_not_linted() -> None:
    q = fixture_queue()
    assert "T1" in [t.id for t in q.done]
    assert "T1" not in [t.id for t in q.lint_errors]


def test_score_range_and_floor() -> None:
    q = fixture_queue()
    assert lint_of(q, "T4") == ["Score 7 is below 8; it belongs in BACKLOG.md"]
    assert lint_of(q, "T5") == ["Score parts [4, 2, 2, 1] must each be 1-3"]


def test_unknown_blocker_is_a_lint_error() -> None:
    assert lint_of(fixture_queue(), "T6") == ["Blocked by names T99, which is in no TASK.md and has no merged PR"]


def test_merged_t1_does_not_mark_t10_done() -> None:
    q = fixture_queue()
    assert "T10" in ready_ids(q)


def test_scout_pr_is_ignored() -> None:
    q = fixture_queue()
    assert all("[scout]" not in r for _, reasons in q.not_ready for r in reasons)


def test_duplicate_id_across_files_is_an_error(tmp_path: Path) -> None:
    a = tmp_path / "a" / "TASK.md"
    b = tmp_path / "b" / "TASK.md"
    body = "- [ ] **X1 Same.** text\n  Done check: `true`\n  Score: 3+3+3+3 = 12\n  Blocked by: none\n"
    for f in (a, b):
        f.parent.mkdir()
        f.write_text(body)
    q = build_queue(load_tasks(str(a)) + load_tasks(str(b)), [])
    assert q.ready == []
    assert [e for t in q.lint_errors for e in t.errors] == ["ID X1 is used by 2 tasks"] * 2


@pytest.mark.parametrize(
    "lines, error",
    [
        (["  Score: 3+3+3+3 = 12", "  Blocked by: none"], "no Done check"),
        (["  Done check: `true`", "  Score: 3+3+3+3 = 12"], "no Blocked by line"),
        (["  Done check: `true`", "  Score: 3+3+3 = 9", "  Blocked by: none"], "Score has 3 parts, need 4 (fit+verifiable+size+signal)"),
        (["  Done check: `true`", "  Score: high", "  Blocked by: none"], "Score 'high' is not '<a>+<b>+<c>+<d> = <total>'"),
        (["  Done check: `true`", "  Score: 3+3+3+3 = 12", "  Blocked by: T1 and T2"], "Blocked by 'T1 and T2' is not 'none' or comma-separated IDs"),
        (["  Done check: `true`", "  Score: 3+3+3+3 = 12", "  Score: 3+3+3+3 = 12", "  Blocked by: none"], "repeated 'Score' line"),
    ],
)
def test_field_lint(lines: list[str], error: str) -> None:
    task = parse_tasks("\n".join(["- [ ] **X1 Thing.** text", *lines]), "r", "TASK.md")[0]
    lint_task(task)
    assert error in task.errors


def test_task_line_without_id_head_is_an_error() -> None:
    task = parse_tasks("- [ ] Just a note\n  Done check: `true`\n  Score: 3+3+3+3 = 12\n  Blocked by: none\n", "r", "f")[0]
    lint_task(task)
    assert task.errors == ["task line has no '**<ID> <name>.**' head"]


def test_heading_ends_a_task_block() -> None:
    tasks = parse_tasks("- [ ] **X1 A.** a\n  Done check: `true`\n## Later\n  Score: 3+3+3+3 = 12\n", "r", "f")
    assert "Score" not in tasks[0].fields


def test_open_pr_matched_by_branch_name() -> None:
    task = parse_tasks("- [ ] **X1 A.** a\n  Done check: `true`\n  Score: 3+3+3+3 = 12\n  Blocked by: none\n", "r", "f")
    pr = PR(5, "Some other title", "open", None, "loop/X1-thing", "r")
    q = build_queue(task, [pr])
    assert q.ready == [] and q.not_ready[0][1] == ["open PR #5: Some other title"]


def test_explicit_repo_name_overrides_folder() -> None:
    assert {t.repo for t in load_tasks(f"other={FORGE_TASKS}")} == {"other"}


def test_no_ready_task_message(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    f = tmp_path / "repo" / "TASK.md"
    f.parent.mkdir()
    f.write_text("# empty queue\n")
    prs = tmp_path / "prs.json"
    prs.write_text("[]")
    assert main(["ready", "--tasks", str(f), "--prs", str(prs)]) == 0
    assert "NO READY TASK" in capsys.readouterr().out


# --- PR list and CLI input --------------------------------------------------------------------

@pytest.mark.parametrize(
    "body, message",
    [
        ("{}", "expected a JSON array"),
        ("not json", "not JSON"),
        ('[{"state": "open"}]', "'title' must be a string"),
        ('[{"title": "x", "state": "merged"}]', "'state' must be 'open' or 'closed'"),
        ('[{"title": "x", "state": "closed", "merged_at": "yesterday"}]', "'merged_at' must be null or a UTC timestamp"),
        ('[{"title": "x", "state": "open", "merged_at": "2026-12-11T09:30:00Z"}]', "merged but state is 'open'"),
    ],
)
def test_malformed_pr_list_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str, message: str) -> None:
    f = tmp_path / "prs.json"
    f.write_text(body)
    with pytest.raises(SystemExit) as exc:
        main(["ready", "--tasks", FORGE_TASKS, "--prs", str(f)])
    assert exc.value.code == 2
    assert message in capsys.readouterr().err


def test_missing_tasks_file_exits_2(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["ready", "--tasks", str(tmp_path / "nope.md"), "--prs", PRS])
    assert exc.value.code == 2


def test_parse_prs_reads_github_shape() -> None:
    prs = parse_prs(Path(PRS).read_text(), PRS)
    assert prs[0] == PR(1, "[loop] F1: Widget parser", "closed", "2026-12-11T09:30:00Z", "loop/F1-widget-parser", "forge-lab")
    with pytest.raises(PRListError):
        parse_prs("[1]", "x")


def test_lint_command_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["lint", "--tasks", FORGE_TASKS, "--prs", PRS]) == 1
    out = capsys.readouterr().out
    assert "F6 (forge-lab" in out and "no Score line" in out
    assert main(["lint", "--tasks", FORGE_TASKS, "--prs", PRS, "--json"]) == 1
    assert sorted(t["id"] for t in json.loads(capsys.readouterr().out)["lint_errors"]) == ["F6", "F7"]


def test_lint_without_prs_lints_every_task(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["lint", "--tasks", DOC_TASKS]) == 1
    assert "T1 (doc-assistant" in capsys.readouterr().out  # without a PR list nothing counts as merged


def test_module_entry_point_runs() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "forge_queue", "ready", "--tasks", FORGE_TASKS, "--tasks", DOC_TASKS, "--prs", PRS],
        cwd=PROJECT, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout.splitlines()[1] == "  1. T3 [12] Top task (doc-assistant)"


# --- review follow-ups --------------------------------------------------------------------------

def test_slurped_pages_are_read(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pages = json.loads(Path(PRS).read_text())
    f = tmp_path / "slurp.json"
    f.write_text(json.dumps([pages[:3], pages[3:]]))  # `gh api --paginate --slurp` shape
    assert main(["ready", "--tasks", FORGE_TASKS, "--tasks", DOC_TASKS, "--prs", str(f), "--json"]) == 0
    assert [t["id"] for t in json.loads(capsys.readouterr().out)["ready"]] == ["T3", "T2", "F2", "F5", "T10"]


def test_full_page_warns(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pr = {"number": 1, "title": "[scout] x", "state": "closed", "merged_at": None}
    f = tmp_path / "page.json"
    f.write_text(json.dumps([pr] * 100))
    main(["ready", "--tasks", FORGE_TASKS, "--prs", str(f)])
    assert "exactly 100 PRs" in capsys.readouterr().err


def test_last_merged_repo_unknown_warns() -> None:
    q = build_queue(load_tasks(f"renamed={FORGE_TASKS}"), parse_prs(Path(PRS).read_text(), PRS))
    assert any("matches no --tasks repo" in w for w in q.warnings)


@pytest.mark.parametrize("line", ["* [ ] **X2 Star bullet.** text", "  - [ ] **X3 Nested.** text"])
def test_misplaced_task_line_is_an_error(line: str) -> None:
    tasks = parse_tasks(line + "\n  Done check: `true`\n", "r", "f")
    lint_task(tasks[0])
    assert "task line must start at column 0 with '- [ ] ' or '- [x] '" in tasks[0].errors


def test_self_blocking_is_an_error() -> None:
    task = parse_tasks("- [ ] **X1 A.** a\n  Done check: `true`\n  Score: 3+3+3+3 = 12\n  Blocked by: X1\n", "r", "f")[0]
    lint_task(task)
    assert task.errors == ["X1 lists itself in Blocked by"]


def test_sub_checklist_inside_a_task_keeps_its_fields() -> None:
    text = ("- [ ] **X1 A.** a\n  - [ ] step one\n  - [x] step two\n"
            "  Done check: `true`\n  Score: 3+3+3+3 = 12\n  Blocked by: none\n")
    tasks = parse_tasks(text, "r", "f")
    assert len(tasks) == 1
    lint_task(tasks[0])
    assert tasks[0].errors == [] and tasks[0].score == 12
