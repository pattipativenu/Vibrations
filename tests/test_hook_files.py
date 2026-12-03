"""The .kiro/hooks/*.json files, the steering file and docs/hooks.md match the plan."""
import json
import re

import pytest

from hook_helpers import HOOKS, REPO

ACCEPTED_TRIGGERS = {
    "PreToolUse", "PostToolUse", "PermissionRequest", "SessionStart", "Stop", "SubagentStop",
    "UserPromptSubmit", "PreTaskExec", "PostTaskExec", "PreCompact", "PostCompact",
    "PostFileCreate", "PostFileSave", "PostFileDelete",
}

# id -> (trigger, matcher, script, timeout)
EXPECTED = {
    "guard-playback": ("PreToolUse", "shell", "guard_playback.py", 10),
    "guard-frozen-files": ("PreToolUse", "write", "guard_frozen_files.py", 10),
    "load-project-context": ("SessionStart", None, "load_project_context.py", 30),
    "restore-rules-after-compaction": ("PostCompact", None, "restore_rules.py", 10),
    "snapshot-tasks-before-compaction": ("PreCompact", None, "snapshot_tasks.py", 10),
    "audit-commands": ("PostToolUse", "shell", "audit_commands.py", 10),
    "audit-prompts": ("UserPromptSubmit", None, "audit_prompts.py", 10),
    "test-after-task": ("PostTaskExec", None, "run_pytest_after_task.py", 600),
}


def load(hook_id):
    return json.loads((REPO / ".kiro" / "hooks" / f"{hook_id}.json").read_text())


@pytest.mark.parametrize("hook_id", sorted(EXPECTED))
def test_hook_file_matches_plan(hook_id):
    trigger, matcher, script, timeout = EXPECTED[hook_id]
    data = load(hook_id)
    assert data["version"] == "v1"
    (hook,) = data["hooks"]
    assert hook["name"] and hook.get("description")
    assert hook["trigger"] == trigger and trigger in ACCEPTED_TRIGGERS
    assert hook.get("matcher") == matcher
    assert hook["action"]["type"] == "command"
    assert hook["action"]["command"] == f"python3 scripts/hooks/{script}"
    assert hook["timeout"] == timeout
    assert (HOOKS / script).is_file()


def test_no_unexpected_hook_files():
    found = {p.stem for p in (REPO / ".kiro" / "hooks").glob("*.json")}
    assert found == set(EXPECTED)


def test_every_hook_script_has_a_test_file():
    scripts = {p.stem for p in HOOKS.glob("*.py") if not p.name.startswith("_") and p.stem != "hooklib"}
    expected = {script.split(".")[0] for _, _, script, _ in EXPECTED.values()}
    assert scripts == expected
    tests = " ".join(p.read_text() for p in (REPO / "tests").glob("test_hook_*.py"))
    for script in sorted(scripts):
        assert f"{script}.py" in tests, script


def test_docs_table_lists_every_hook_and_the_lock_commands():
    text = (REPO / "docs" / "hooks.md").read_text()
    for hook_id in EXPECTED:
        assert re.search(rf"^\|\s*`?{re.escape(hook_id)}`?\s*\|", text, re.M), hook_id
    assert "touch runs/.capture_lock" in text
    assert "rm runs/.capture_lock" in text
    for column in ("Trigger", "Matcher", "Action", "Cost", "Benefit"):
        assert column in text


def test_runs_is_git_ignored():
    assert "runs/" in (REPO / ".gitignore").read_text().splitlines()
