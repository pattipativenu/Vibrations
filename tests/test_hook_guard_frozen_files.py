"""guard-frozen-files: blocks writes to pre-registered inputs and precheck-hashed sources."""
import pytest

from hook_helpers import run_hook, tool_payload, write_payload

SCRIPT = "guard_frozen_files.py"

BLOCKED = [
    "frozen_h_sc.npz",
    "runs/loopback/20261204_100000_000000_calibration/frozen_h_sc.npz",
    "frozen_h.npz",
    "runs/loopback/20261203_163416_110278_calibration/frozen_h.npz",
    "prereg.json",
    "runs/loopback/x/prereg.json",
    "docs/prereg.json",
    "runs/anything.txt",
    "runs/audit/commands.jsonl",
    "./runs/x",
    "src/vibrations/wiener.py",
    "src/vibrations/wiener_precheck.py",
    "src/vibrations/reconstruct.py",
    "./src/vibrations/wiener.py",
    "src/vibrations/../vibrations/wiener.py",
]

ALLOWED = [
    "src/vibrations/forbidden_inputs.py",
    "src/vibrations/wiener_run.py",
    "src/vibrations/freeze.py",
    "src/other/wiener.py",
    "src/vibrations/wiener.py.md",
    "docs/PROJECT.md",
    "docs/hooks.md",
    "tests/test_wiener_run.py",
    "scripts/hooks/guard_playback.py",
    "runsheet.md",
    "notes/prereg.json.md",
    ".kiro/steering/safety-rules.md",
]


@pytest.fixture()
def root(tmp_path):
    return tmp_path


@pytest.mark.parametrize("path", BLOCKED)
def test_blocks_relative_paths(root, path):
    r = run_hook(SCRIPT, write_payload(path), root=root)
    assert r.returncode == 2, (path, r.stderr)
    assert "disable the hook" in r.stderr


@pytest.mark.parametrize("path", BLOCKED)
def test_blocks_absolute_paths_inside_root(root, path):
    absolute = str((root / path).resolve()) if not path.startswith("/") else path
    r = run_hook(SCRIPT, write_payload(absolute), root=root)
    assert r.returncode == 2, (absolute, r.stderr)


@pytest.mark.parametrize("path", ALLOWED)
def test_allows_other_paths(root, path):
    r = run_hook(SCRIPT, write_payload(path), root=root)
    assert r.returncode == 0, (path, r.stderr)


def test_allows_path_outside_project(root):
    assert run_hook(SCRIPT, write_payload("/etc/hosts"), root=root).returncode == 0
    assert run_hook(SCRIPT, write_payload("/elsewhere/runs/x.txt"), root=root).returncode == 0


@pytest.mark.parametrize("key", ["file_path", "filePath", "filename"])
def test_other_path_keys_are_checked(root, key):
    r = run_hook(SCRIPT, write_payload("runs/x", key=key), root=root)
    assert r.returncode == 2


def test_paths_list_is_checked(root):
    payload = tool_payload("PreToolUse", "fs_write", {"paths": ["docs/a.md", "runs/x"]})
    assert run_hook(SCRIPT, payload, root=root).returncode == 2


def test_other_write_tool_names_are_checked(root):
    r = run_hook(SCRIPT, write_payload("prereg.json", tool_name="str_replace"), root=root)
    assert r.returncode == 2


def test_file_content_that_mentions_a_frozen_name_is_allowed(root):
    payload = write_payload("docs/hooks.md", text="frozen_h.npz\n", oldStr="prereg.json", newStr="runs/x")
    assert run_hook(SCRIPT, payload, root=root).returncode == 0


@pytest.mark.parametrize("raw", ["not json", "", "[]", '{"tool_input": null}', '{"tool_input": {}}'])
def test_unreadable_input_does_not_block(root, raw):
    assert run_hook(SCRIPT, root=root, raw_stdin=raw).returncode == 0


def test_runs_check_is_relative_to_the_project_root(root):
    inside = str(root / "runs" / "a.txt")
    assert run_hook(SCRIPT, write_payload(inside), root=root).returncode == 2
