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
    assert fc.run(repo, "main", "HEAD", "build").ok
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
