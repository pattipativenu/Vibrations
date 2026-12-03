"""load-project-context: SessionStart output stays small and oriented."""
import subprocess

import pytest

from hook_helpers import REPO, run_hook

SCRIPT = "load_project_context.py"


def git(root, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


@pytest.fixture()
def project(tmp_path):
    (tmp_path / "docs").mkdir()
    lines = ["# Project title line"] + [f"project line {i} " + "x" * 60 for i in range(1, 300)]
    (tmp_path / "docs" / "PROJECT.md").write_text("\n".join(lines) + "\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "first commit subject")
    (tmp_path / "untracked_file.txt").write_text("x")
    return tmp_path


def test_prints_orientation(project):
    r = run_hook(SCRIPT, {"hook_event_name": "SessionStart"}, root=project)
    assert r.returncode == 0
    assert "# Project title line" in r.stdout
    assert "first commit subject" in r.stdout
    assert "?? untracked_file.txt" in r.stdout
    assert "safety-rules.md" in r.stdout
    assert "project line 299" not in r.stdout


def test_output_is_under_3000_characters(project):
    r = run_hook(SCRIPT, {}, root=project)
    assert 0 < len(r.stdout) < 3000


def test_huge_status_and_log_stay_under_limit(project):
    for i in range(400):
        (project / f"file_with_a_fairly_long_name_{i}.txt").write_text("x")
    r = run_hook(SCRIPT, {}, root=project)
    assert r.returncode == 0
    assert len(r.stdout) < 3000
    assert "safety-rules.md" in r.stdout


def test_works_without_git_or_project_md(tmp_path):
    r = run_hook(SCRIPT, {}, root=tmp_path)
    assert r.returncode == 0
    assert "safety-rules.md" in r.stdout
    assert len(r.stdout) < 3000


def test_unreadable_stdin_still_prints(project):
    r = run_hook(SCRIPT, root=project, raw_stdin="garbage")
    assert r.returncode == 0 and r.stdout.strip()


def test_real_repository_output_under_limit():
    r = run_hook(SCRIPT, {}, root=REPO)
    assert r.returncode == 0
    assert 0 < len(r.stdout) < 3000
