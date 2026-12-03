"""audit-commands and audit-prompts: append-only JSON lines, never block, never print."""
import json

import pytest

from hook_helpers import run_hook, shell_payload

COMMANDS = "audit_commands.py"
PROMPTS = "audit_prompts.py"


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_command_line_has_fields(tmp_path):
    payload = shell_payload("git status", event="PostToolUse", tool_response={"exit_code": 0})
    r = run_hook(COMMANDS, payload, root=tmp_path)
    assert r.returncode == 0 and r.stdout == ""
    (entry,) = read_lines(tmp_path / "runs" / "audit" / "commands.jsonl")
    assert entry["command"] == "git status"
    assert entry["exit_status"] == 0
    assert entry["tool_name"] == "execute_bash"
    assert entry["session_id"] == "test-session"
    assert entry["ts"].endswith("Z")


@pytest.mark.parametrize(
    "response, expected",
    [
        ({"exitCode": 3}, 3),
        ({"exit_status": 1}, 1),
        ({"result": [{"returncode": 2}]}, 2),
        ({"stdout": "hi"}, None),
        ("plain text", None),
        (None, None),
    ],
)
def test_exit_status_found_when_available(tmp_path, response, expected):
    payload = shell_payload("ls", event="PostToolUse")
    if response is not None:
        payload["tool_response"] = response
    run_hook(COMMANDS, payload, root=tmp_path)
    (entry,) = read_lines(tmp_path / "runs" / "audit" / "commands.jsonl")
    assert entry["exit_status"] == expected


def test_commands_append_one_line_each_and_keep_multiline_commands_whole(tmp_path):
    run_hook(COMMANDS, shell_payload("echo a\necho b", event="PostToolUse"), root=tmp_path)
    run_hook(COMMANDS, shell_payload("ls", event="PostToolUse"), root=tmp_path)
    lines = (tmp_path / "runs" / "audit" / "commands.jsonl").read_text().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["command"] == "echo a\necho b"


@pytest.mark.parametrize("raw", ["not json", "", "[]", '{"tool_input": {}}'])
def test_commands_skip_silently_on_bad_input(tmp_path, raw):
    r = run_hook(COMMANDS, root=tmp_path, raw_stdin=raw)
    assert r.returncode == 0 and r.stdout == ""
    assert not (tmp_path / "runs" / "audit" / "commands.jsonl").exists()


def test_commands_skip_silently_when_runs_is_a_file(tmp_path):
    (tmp_path / "runs").write_text("not a dir")
    r = run_hook(COMMANDS, shell_payload("ls", event="PostToolUse"), root=tmp_path)
    assert r.returncode == 0 and r.stdout == ""


def test_prompt_from_env_var(tmp_path):
    r = run_hook(
        PROMPTS,
        {"hook_event_name": "UserPromptSubmit", "session_id": "s9"},
        root=tmp_path,
        env={"USER_PROMPT": "line one\nline two \u00e9"},
    )
    assert r.returncode == 0 and r.stdout == ""
    (entry,) = read_lines(tmp_path / "runs" / "audit" / "prompts.jsonl")
    assert entry["prompt"] == "line one\nline two \u00e9"
    assert entry["session_id"] == "s9"
    assert entry["ts"].endswith("Z")


def test_prompt_appends(tmp_path):
    run_hook(PROMPTS, {}, root=tmp_path, env={"USER_PROMPT": "one"})
    run_hook(PROMPTS, {}, root=tmp_path, env={"USER_PROMPT": "two"})
    prompts = [e["prompt"] for e in read_lines(tmp_path / "runs" / "audit" / "prompts.jsonl")]
    assert prompts == ["one", "two"]


def test_prompt_falls_back_to_stdin_field(tmp_path):
    run_hook(PROMPTS, {"prompt": "from stdin"}, root=tmp_path)
    (entry,) = read_lines(tmp_path / "runs" / "audit" / "prompts.jsonl")
    assert entry["prompt"] == "from stdin"


def test_no_prompt_writes_nothing(tmp_path):
    r = run_hook(PROMPTS, root=tmp_path, raw_stdin="not json")
    assert r.returncode == 0 and r.stdout == ""
    assert not (tmp_path / "runs" / "audit" / "prompts.jsonl").exists()


def test_prompt_skips_silently_when_runs_is_a_file(tmp_path):
    (tmp_path / "runs").write_text("not a dir")
    r = run_hook(PROMPTS, {}, root=tmp_path, env={"USER_PROMPT": "x"})
    assert r.returncode == 0 and r.stdout == ""
