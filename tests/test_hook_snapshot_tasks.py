"""snapshot-tasks-before-compaction: PreCompact saves the spec task lists to runs/audit/."""
from hook_helpers import run_hook

SCRIPT = "snapshot_tasks.py"


def make_specs(root):
    for name, body in {"spec-a": "- [x] 1. done task\n- [ ] 2. open task\n", "spec-b": "- [ ] 1. other\n"}.items():
        d = root / ".kiro" / "specs" / name
        d.mkdir(parents=True)
        (d / "tasks.md").write_text(body)


def test_snapshot_written_with_all_task_lists(tmp_path):
    make_specs(tmp_path)
    r = run_hook(SCRIPT, {"hook_event_name": "PreCompact", "session_id": "s1"}, root=tmp_path)
    assert r.returncode == 0
    files = list((tmp_path / "runs" / "audit").glob("tasks_*.md"))
    assert len(files) == 1
    text = files[0].read_text()
    assert "spec-a" in text and "- [ ] 2. open task" in text
    assert "spec-b" in text and "- [ ] 1. other" in text
    assert "s1" in text
    assert len(r.stdout.strip().splitlines()) == 1
    assert "runs/audit" in r.stdout


def test_two_snapshots_do_not_overwrite_each_other(tmp_path):
    make_specs(tmp_path)
    run_hook(SCRIPT, {"session_id": "a"}, root=tmp_path)
    run_hook(SCRIPT, {"session_id": "b"}, root=tmp_path)
    assert len(list((tmp_path / "runs" / "audit").glob("tasks_*.md"))) == 2


def test_no_specs_still_exits_zero(tmp_path):
    r = run_hook(SCRIPT, {}, root=tmp_path)
    assert r.returncode == 0


def test_unwritable_runs_does_not_block_compaction(tmp_path):
    make_specs(tmp_path)
    (tmp_path / "runs").write_text("a file, not a directory")
    r = run_hook(SCRIPT, {}, root=tmp_path)
    assert r.returncode == 0


def test_unreadable_stdin_is_fine(tmp_path):
    make_specs(tmp_path)
    r = run_hook(SCRIPT, root=tmp_path, raw_stdin="not json")
    assert r.returncode == 0
    assert list((tmp_path / "runs" / "audit").glob("tasks_*.md"))
