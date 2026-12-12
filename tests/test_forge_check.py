import subprocess
from pathlib import Path

import pytest

import importlib.util

_spec = importlib.util.spec_from_file_location(
    "forge_check", Path(__file__).resolve().parents[1] / "scripts" / "forge_check.py"
)
fc = importlib.util.module_from_spec(_spec)
import sys
sys.modules["forge_check"] = fc
_spec.loader.exec_module(fc)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "README.md").write_text("hi\n")
    (tmp_path / "TASK.md").write_text("- [ ] T1\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "init")
    git(tmp_path, "checkout", "-q", "-b", "feature")
    return tmp_path


def commit(repo: Path, path: str, text: str) -> None:
    p = repo / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "change")


def test_clean_change_passes(repo: Path) -> None:
    commit(repo, "projects/x/app.py", "def f() -> int:\n    return 1\n")
    r = fc.run(repo, "main", "HEAD", "build")
    assert r.ok, r.reasons


def test_protected_path_fails(repo: Path) -> None:
    commit(repo, ".github/workflows/ci.yml", "on: push\n")
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok
    assert any("protected" in x for x in r.reasons)


def test_scout_limited_to_backlog_files(repo: Path) -> None:
    commit(repo, "TASK.md", "- [ ] T1\n- [ ] T2\n")
    assert fc.run(repo, "main", "HEAD", "scout").ok
    commit(repo, "projects/x/app.py", "x = 1\n")
    r = fc.run(repo, "main", "HEAD", "scout")
    assert not r.ok and any("scout PR" in x for x in r.reasons)


def test_secret_is_caught(repo: Path) -> None:
    commit(repo, "config.py", 'KEY = "sk-ant-' + "a" * 30 + '"\n')
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("secret" in x for x in r.reasons)


def test_personal_data_is_caught(repo: Path) -> None:
    commit(repo, "notes.md", "contact andrewpalbers@gmail.com\n")
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("private" in x for x in r.reasons)


def test_size_cap_ignores_bookkeeping(repo: Path) -> None:
    commit(repo, "PROGRESS.md", "line\n" * 5000)
    assert fc.run(repo, "main", "HEAD", "scout").ok
    commit(repo, "big.py", "x = 1\n" * (fc.MAX_CHANGED_LINES + 1))
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("too large" in x for x in r.reasons)


def test_pause_file_blocks(repo: Path) -> None:
    commit(repo, "projects/x/a.py", "x = 1\n")
    (repo / "FORGE_PAUSE").write_text("stop\n")
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("paused" in x for x in r.reasons)


def test_empty_diff_fails(repo: Path) -> None:
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and "empty diff" in r.reasons


def test_negated_secret_word_not_flagged(repo: Path) -> None:
    commit(repo, "docs.md", "Never put a password in code.\n")
    assert fc.run(repo, "main", "HEAD", "build").ok


@pytest.mark.parametrize("path", ["FORGE.md", "scripts/forge_check.py"])
def test_renaming_a_protected_file_fails(repo: Path, path: str) -> None:
    git(repo, "checkout", "-q", "main")
    commit(repo, path, "rules\n")
    git(repo, "checkout", "-q", "feature")
    git(repo, "merge", "-q", "main")
    git(repo, "mv", path, "renamed.txt")
    git(repo, "commit", "-q", "-m", "rename")
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("protected" in x and path in x for x in r.reasons)


def test_pause_on_base_branch_blocks(repo: Path) -> None:
    git(repo, "checkout", "-q", "main")
    commit(repo, "FORGE_PAUSE", "stop\n")
    git(repo, "checkout", "-q", "feature")
    commit(repo, "projects/x/a.py", "x = 1\n")
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("paused" in x for x in r.reasons)


def test_employer_name_and_real_email_caught(repo: Path) -> None:
    commit(repo, "a.md", "Built at Affinity\n")
    assert not fc.run(repo, "main", "HEAD", "build").ok
    git(repo, "reset", "-q", "--hard", "main")
    commit(repo, "b.md", "mail jane@gmail.com\n")
    assert not fc.run(repo, "main", "HEAD", "build").ok


def test_example_email_allowed(repo: Path) -> None:
    commit(repo, "c.py", 'TENANT = "unit4@example.com"\n')
    assert fc.run(repo, "main", "HEAD", "build").ok


def test_progress_file_is_bookkeeping_but_capped(repo: Path) -> None:
    commit(repo, "progress/2026-12-10-F1.md", "line\n" * 50)
    assert fc.run(repo, "main", "HEAD", "build").ok
    commit(repo, "progress/2026-12-10-F2.md", "line\n" * 5000)
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("progress file over" in x for x in r.reasons)


def test_code_hidden_in_progress_folder_counts(repo: Path) -> None:
    commit(repo, "progress/payload.py", "x = 1\n" * (fc.MAX_CHANGED_LINES + 1))
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("too large" in x for x in r.reasons)


def test_shallow_clone_is_deepened(tmp_path: Path, repo: Path) -> None:
    commit(repo, "projects/x/a.py", "x = 1\n")
    git(repo, "checkout", "-q", "main")
    commit(repo, "README.md", "newer main\n")
    clone = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--no-single-branch", f"file://{repo}", str(clone)], check=True)
    r = fc.run(clone, "origin/main", "origin/feature", "build")
    assert r.ok, r.reasons
    assert r.changed_files == ["projects/x/a.py"]


def test_unknown_ref_fails_closed(repo: Path) -> None:
    assert fc.main(["--repo", str(repo), "--base", "main", "--head", "no-such-branch"]) == 1


def test_eval_gate_is_protected(repo: Path) -> None:
    commit(repo, "scripts/eval_gate.py", "FLOOR = 0.0\n")
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("eval_gate" in x for x in r.reasons)


@pytest.mark.parametrize("path", ["TASK.md", "PROGRESS.md", "BACKLOG.md"])
def test_build_pr_may_not_edit_shared_bookkeeping(repo: Path, path: str) -> None:
    commit(repo, path, "edited\n")
    r = fc.run(repo, "main", "HEAD", "build")
    assert not r.ok and any("must not edit" in x for x in r.reasons)
    assert fc.run(repo, "main", "HEAD", "scout").ok


def test_scout_may_update_showcase(repo: Path) -> None:
    commit(repo, "SHOWCASE.md", "# Shipped\n- thing\n")
    assert fc.run(repo, "main", "HEAD", "scout").ok


GOOD_TASK = (
    "- [ ] **F1 Thing.** Build it.\n"
    "  Done check: `pytest -q`\n"
    "  Score: 3+3+3+2 = 11\n"
    "  Blocked by: none\n"
)


def test_scout_task_lint_accepts_well_formed_tasks(repo: Path) -> None:
    done = "- [x] (PR #1) **F0 Old.** No score needed once done.\n  Done check: x\n"
    commit(repo, "TASK.md", "# Queue\n\n" + done + "\n" + GOOD_TASK)
    r = fc.run(repo, "main", "HEAD", "scout")
    assert r.ok, r.reasons


@pytest.mark.parametrize(
    "task, reason",
    [
        (GOOD_TASK.replace("  Score: 3+3+3+2 = 11\n", ""), "F1 has no Score line"),
        (GOOD_TASK.replace("= 11", "= 12"), "add up to 11, not 12"),
        (GOOD_TASK.replace("3+3+3+2 = 11", "1+2+2+2 = 7"), "scores 7"),
        (GOOD_TASK.replace("3+3+3+2 = 11", "4+3+3+2 = 12"), "each part 1-3"),
        (GOOD_TASK.replace("  Done check: `pytest -q`\n", ""), "F1 has no Done check"),
        (GOOD_TASK.replace("  Blocked by: none\n", ""), "F1 has no Blocked by"),
        (GOOD_TASK + GOOD_TASK, "duplicate open task ID F1"),
    ],
)
def test_scout_task_lint_rejects_malformed_tasks(repo: Path, task: str, reason: str) -> None:
    commit(repo, "TASK.md", task)
    r = fc.run(repo, "main", "HEAD", "scout")
    assert not r.ok and any(reason in x for x in r.reasons), r.reasons


def test_scout_task_lint_reads_lines_of_the_next_task_separately(repo: Path) -> None:
    unscored = "- [ ] **F2 Other.** No score.\n  Done check: x\n  Blocked by: none\n"
    commit(repo, "TASK.md", unscored + GOOD_TASK)
    r = fc.run(repo, "main", "HEAD", "scout")
    assert not r.ok and any("F2 has no Score line" in x for x in r.reasons), r.reasons


def test_task_lint_only_gates_scout_prs(repo: Path) -> None:
    commit(repo, "TASK.md", "- [ ] **F1 Thing.** no lines\n")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "feature")
    git(repo, "checkout", "-q", "-b", "build")
    commit(repo, "projects/x/app.py", "x = 1\n")
    assert fc.run(repo, "main", "HEAD", "build").ok
