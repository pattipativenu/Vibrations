"""Helpers for the hook-script tests. Scripts are only run on fake stdin."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HOOKS = REPO / "scripts" / "hooks"
# The hook commands call `python3`; test with the same interpreter the hooks get.
PY = shutil.which("python3") or sys.executable


def run_hook(script, payload=None, root=None, env=None, raw_stdin=None, timeout=60):
    """Run scripts/hooks/<script> with JSON on stdin and HOOK_PROJECT_ROOT=root."""
    full_env = dict(os.environ)
    full_env.pop("USER_PROMPT", None)
    full_env.pop("HOOK_PYTEST_CMD", None)
    full_env.pop("HOOK_PYTEST_TIMEOUT", None)
    if root is not None:
        full_env["HOOK_PROJECT_ROOT"] = str(root)
    full_env.update(env or {})
    stdin = raw_stdin if raw_stdin is not None else json.dumps(payload if payload is not None else {})
    return subprocess.run(
        [PY, str(HOOKS / script)],
        input=stdin,
        capture_output=True,
        text=True,
        env=full_env,
        cwd=str(root or REPO),
        timeout=timeout,
    )


def tool_payload(event, tool_name, tool_input, **extra):
    data = {
        "hook_event_name": event,
        "cwd": "/tmp",
        "session_id": "test-session",
        "tool_name": tool_name,
        "tool_input": tool_input,
    }
    data.update(extra)
    return data


def shell_payload(command, event="PreToolUse", **extra):
    return tool_payload(event, "execute_bash", {"command": command}, **extra)


def write_payload(path, tool_name="fs_write", key="path", **more):
    tool_input = {key: path}
    tool_input.update(more)
    return tool_payload("PreToolUse", tool_name, tool_input)
