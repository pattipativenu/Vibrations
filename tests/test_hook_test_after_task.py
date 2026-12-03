"""test-after-task: runs pytest after a spec task, records the result, honours the capture lock.

The tests never run the real suite. HOOK_PYTEST_CMD replaces `uv run pytest -q` with a fake.
"""
import importlib.util
import json
import shlex
import sys

import pytest

from hook_helpers import HOOKS, run_hook

SCRIPT = "run_pytest_after_task.py"

FAKE = """\
import sys, pathlib
out, code, marker = sys.argv[1], int(sys.argv[2]), sys.argv[3]
pathlib.Path(marker).write_text("ran")
print(out)
sys.exit(code)
"""


@pytest.fixture()
def fake(tmp_path):
    script = tmp_path / "fake_pytest.py"
    script.write_text(FAKE)
    marker = tmp_path / "marker.txt"

    def make(output, code):
        cmd = [sys.executable, str(script), output, str(code), str(marker)]
        return {"HOOK_PYTEST_CMD": shlex.join(cmd)}

    make.marker = marker
    return make


def result_file(root):
    return root / "runs" / "audit" / "pytest_last.json"


def test_default_command_is_uv_run_pytest_q(monkeypatch):
    monkeypatch.syspath_prepend(str(HOOKS))
    spec = importlib.util.spec_from_file_location("test_after_task", HOOKS / SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.DEFAULT_CMD == ["uv", "run", "pytest", "-q"]


def test_passing_run_is_recorded(tmp_path, fake):
    env = fake("=== 120 passed, 2 skipped in 5.00s ===", 0)
    r = run_hook(SCRIPT, {"hook_event_name": "PostTaskExec"}, root=tmp_path, env=env)
    assert r.returncode == 0
    data = json.loads(result_file(tmp_path).read_text())
    assert data["exit_code"] == 0
    assert data["passed"] == 120 and data["skipped"] == 2 and data["failed"] == 0
    assert data["ts"].endswith("Z")
    lines = r.stdout.strip().splitlines()
    assert len(lines) == 1
    assert "exit 0" in lines[0] and "120 passed" in lines[0] and "2 skipped" in lines[0]


def test_failing_run_is_recorded_and_still_exits_zero(tmp_path, fake):
    env = fake("=== 1 failed, 10 passed, 1 error in 1.0s ===", 1)
    r = run_hook(SCRIPT, {}, root=tmp_path, env=env)
    assert r.returncode == 0
    data = json.loads(result_file(tmp_path).read_text())
    assert data["exit_code"] == 1
    assert data["failed"] == 1 and data["passed"] == 10 and data["errors"] == 1
    assert "exit 1" in r.stdout and "FAIL" in r.stdout
    assert len(r.stdout.strip().splitlines()) == 1


def test_capture_lock_skips_silently(tmp_path, fake):
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / ".capture_lock").write_text("")
    r = run_hook(SCRIPT, {}, root=tmp_path, env=fake("1 passed", 0))
    assert r.returncode == 0
    assert r.stdout == "" and r.stderr == ""
    assert not fake.marker.exists()
    assert not result_file(tmp_path).exists()


def test_timeout_is_recorded(tmp_path):
    sleeper = tmp_path / "sleeper.py"
    sleeper.write_text("import time\ntime.sleep(30)\n")
    env = {"HOOK_PYTEST_CMD": shlex.join([sys.executable, str(sleeper)]), "HOOK_PYTEST_TIMEOUT": "1"}
    r = run_hook(SCRIPT, {}, root=tmp_path, env=env)
    assert r.returncode == 0
    data = json.loads(result_file(tmp_path).read_text())
    assert data["exit_code"] is None and data["timed_out"] is True
    assert "timeout" in r.stdout.lower()


def test_missing_command_is_recorded_not_raised(tmp_path):
    env = {"HOOK_PYTEST_CMD": "definitely-not-a-real-command-xyz"}
    r = run_hook(SCRIPT, {}, root=tmp_path, env=env)
    assert r.returncode == 0
    data = json.loads(result_file(tmp_path).read_text())
    assert data["exit_code"] is None


def test_unreadable_stdin_still_runs(tmp_path, fake):
    r = run_hook(SCRIPT, root=tmp_path, raw_stdin="not json", env=fake("3 passed", 0))
    assert r.returncode == 0
    assert json.loads(result_file(tmp_path).read_text())["passed"] == 3
