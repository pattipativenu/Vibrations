"""guard-playback: blocks audio-playing commands and every shell call under the capture lock."""
import pytest

from hook_helpers import run_hook, shell_payload

SCRIPT = "guard_playback.py"

BLOCKED = [
    "uv run python scripts/loopback.py calibrate --out runs/x",
    "uv run python scripts/loopback.py wiener-run",
    "uv run python scripts/loopback.py wiener-run --i-am-hands-off",
    "uv run python scripts/loopback.py confirmatory-run --i-am-hands-off",
    "uv run python scripts/loopback.py demo --text 'hello there' --calibration-dir runs/x",
    "uv run python scripts/loopback.py demo --calibration-dir runs/x --silent",
    "python3 scripts/loopback.py demo --dry-run --calibration-dir runs/x",
    "cd /path/to/repo && uv run python scripts/loopback.py demo --calibration-dir x",
    "uv run python scripts/loopback.py --verbose calibrate",
    "python3 scripts/loopback.py calibrate",
    "python scripts/loopback.py wiener-run --foo bar",
    "./scripts/loopback.py wiener-run",
    "cd /path/to/repo && uv run python scripts/loopback.py calibrate",
    "FOO=1 uv run python scripts/loopback.py calibrate",
    "uv run --with numpy python scripts/loopback.py calibrate",
    "uv run python scripts/loopback.py freeze runs/loopback/x --i-am-hands-off",
    "afplay x.wav",
    "/usr/bin/afplay x.wav",
    "osascript -e 'set volume 5'",
    "echo hi && afplay x.wav",
    "echo hi; afplay x.wav",
    "ls | afplay -",
    "FOO=1 afplay x.wav",
    "sudo afplay x.wav",
    "nohup afplay x.wav &",
    "bash -c 'afplay x.wav'",
    'sh -c "uv run python scripts/loopback.py calibrate"',
    "echo $(afplay x.wav)",
    "echo `osascript -e beep`",
    "ls *.wav | xargs afplay",
    "uv run afplay x.wav",
    "time afplay x.wav",
    "(afplay x.wav)",
]

ALLOWED = [
    "git status",
    "git log --oneline -5",
    "grep afplay src/",
    "grep -rn osascript scripts/",
    "rg 'loopback.py calibrate' docs/",
    "cat scripts/loopback.py",
    "sed -n 1,20p scripts/loopback.py",
    "echo 'afplay is used by the CLI'",
    'git commit -m "docs: calibrate and wiener-run notes"',
    "uv run pytest -q",
    "uv run python scripts/loopback.py --help",
    "uv run python scripts/loopback.py freeze runs/loopback/x",
    "grep -- --i-am-hands-off src/",
    "ls runs/loopback",
    "ls runs/demo",
    "grep -n demo scripts/loopback.py",
    "uv run pytest tests/test_demo.py -q",
    "head -20 docs/PROJECT.md",
    "",
]


@pytest.fixture()
def root(tmp_path):
    (tmp_path / "runs").mkdir()
    return tmp_path


@pytest.mark.parametrize("command", BLOCKED)
def test_blocks_playback_commands(root, command):
    r = run_hook(SCRIPT, shell_payload(command), root=root)
    assert r.returncode == 2, (command, r.stdout, r.stderr)
    assert r.stderr.strip()


@pytest.mark.parametrize("command", ALLOWED)
def test_allows_harmless_commands(root, command):
    r = run_hook(SCRIPT, shell_payload(command), root=root)
    assert r.returncode == 0, (command, r.stderr)


def test_demo_is_a_blocked_subcommand(root):
    r = run_hook(SCRIPT, shell_payload("uv run python scripts/loopback.py demo --calibration-dir x"),
                 root=root)
    assert r.returncode == 2 and "demo" in r.stderr


def test_reason_names_the_rule(root):
    r = run_hook(SCRIPT, shell_payload("uv run python scripts/loopback.py calibrate"), root=root)
    assert "calibrate" in r.stderr


@pytest.mark.parametrize("command", ["git status", "ls", "grep afplay src/", "uv run pytest -q"])
def test_capture_lock_blocks_every_shell_call(root, command):
    (root / "runs" / ".capture_lock").write_text("")
    r = run_hook(SCRIPT, shell_payload(command), root=root)
    assert r.returncode == 2
    assert "capture_lock" in r.stderr


def test_no_lock_means_harmless_commands_run(root):
    assert not (root / "runs" / ".capture_lock").exists()
    assert run_hook(SCRIPT, shell_payload("git status"), root=root).returncode == 0


def test_lock_blocks_even_with_unreadable_stdin(root):
    (root / "runs" / ".capture_lock").write_text("")
    r = run_hook(SCRIPT, root=root, raw_stdin="not json")
    assert r.returncode == 2


@pytest.mark.parametrize("raw", ["not json", "", "[]", '{"tool_input": null}', '{"tool_input": {}}'])
def test_unreadable_input_without_lock_does_not_block(root, raw):
    r = run_hook(SCRIPT, root=root, raw_stdin=raw)
    assert r.returncode == 0


def test_hands_off_flag_blocked_from_any_script(root):
    r = run_hook(SCRIPT, shell_payload("python3 other.py --i-am-hands-off"), root=root)
    assert r.returncode == 2
    assert "i-am-hands-off" in r.stderr
