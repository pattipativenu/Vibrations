# Agent hooks

Files: `.kiro/hooks/<id>.json` (schema `v1`). Scripts: `scripts/hooks/` (stdlib only, run by the system `python3`).
Tests: `tests/test_hook_*.py` feed fake JSON on stdin and never run a real command.
Logs and the capture lock live under `runs/` (git-ignored), so `git_dirty` in prereg.json stays false.
Hooks load at session start: after a change, open a new session.

| Hook | Trigger | Matcher | Action | Cost | Benefit |
| --- | --- | --- | --- | --- | --- |
| `guard-playback` | PreToolUse | `shell` | command, 10 s | none | Blocks `scripts/loopback.py calibrate`, `wiener-run`, `confirmatory-run` and `demo` (including `--dry-run`), `--i-am-hands-off`, and `afplay` or `osascript` at command position. Blocks every shell call while `runs/.capture_lock` exists. "The agent never plays audio" and "nothing runs during a capture" become enforced rules, and the lock keeps CPU load and fan noise off the sensor. |
| `guard-frozen-files` | PreToolUse | `write` | command, 10 s | none | Blocks writes to `frozen_h.npz`, `frozen_h_sc.npz`, any `prereg.json`, anything under `runs/`, and `src/vibrations/wiener.py`, `wiener_precheck.py`, `reconstruct.py`. A stray edit cannot invalidate a saved pass or the precheck source hashes. |
| `load-project-context` | SessionStart | none | command, 30 s | none | Prints the head of `docs/PROJECT.md`, `git log --oneline -5`, `git status --short` and a pointer to the rules (under 3,000 characters). A fresh session starts oriented. |
| `restore-rules-after-compaction` | PostCompact | none | command, 10 s | none | Prints `.kiro/steering/safety-rules.md` again (under 3,000 characters). The summary cannot drop the safety rules. |
| `snapshot-tasks-before-compaction` | PreCompact | none | command, 10 s | none | Saves every `.kiro/specs/*/tasks.md` and session info to `runs/audit/tasks_<time>.md` before history is summarized. |
| `audit-commands` | PostToolUse | `shell` | command, 10 s | none | Appends one JSON line per agent shell command (time, command, exit status when the payload has one) to `runs/audit/commands.jsonl`. Evidence that no playback ran. |
| `audit-prompts` | UserPromptSubmit | none | command, 10 s | none | Appends one JSON line per prompt (from `USER_PROMPT`) to `runs/audit/prompts.jsonl`. Never blocks. |
| `test-after-task` | PostTaskExec | none | command, 600 s | none | Runs `uv run pytest -q`, writes exit code and counts to `runs/audit/pytest_last.json`, prints one line. Enforces "commit only when pytest exits 0" after every spec task. Does nothing while the lock exists. |

No hook uses an agent-prompt action, so none costs credits.

## Capture lock

Before a real `calibrate` or `wiener-run`, in your own terminal:

```
touch runs/.capture_lock
```

While the file exists, `guard-playback` blocks every agent shell command and `test-after-task` skips its run.
After the run, remove it in your own terminal (the agent cannot, because its shell calls are blocked):

```
rm runs/.capture_lock
```

Commit all hook files with a clean tree before the next calibrate or wiener-run.

## Deliberate exceptions

To change a frozen file or run a blocked command on purpose, disable the matching hook (set `"enabled": false` in its JSON file, or turn it off in the Kiro hooks panel), make the change, then enable it again.

## Limits

- The guards read the tool input only. A shell redirect such as `echo x > prereg.json` or a script that calls `afplay` internally is not seen by `guard-frozen-files` or `guard-playback`.
- Exit status in `commands.jsonl` is recorded only if the PostToolUse payload carries an exit-code field. Otherwise it is `null`.
- Field names read from stdin (`tool_input.command`, `tool_input.path`) match the tool arguments and the Kiro hook docs. They were not captured live: hooks do not load mid-session. After the first real session, check one `commands.jsonl` line has a non-empty `command`.
