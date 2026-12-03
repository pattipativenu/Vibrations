"""audit-commands (PostToolUse, matcher shell): log every agent shell command.

Purpose: evidence trail that the agent ran no playback command.
Usage: Kiro runs `python3 scripts/hooks/audit_commands.py` with the tool call as JSON on stdin.
Appends one JSON line to runs/audit/commands.jsonl: ts, session_id, tool_name, command, exit_status.
exit_status is null when the payload carries no exit code. Skips silently on any error; never
blocks, never prints.
"""
from __future__ import annotations

import sys

from hooklib import append_jsonl, project_root, read_payload, tool_input, utc_stamp

EXIT_KEYS = {"exit_code", "exitCode", "exit_status", "exitStatus", "returncode"}


def find_exit(value, depth=0):
    """First integer under an exit-code key anywhere in the value, else None."""
    if depth > 6:
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            if key in EXIT_KEYS and isinstance(item, int) and not isinstance(item, bool):
                return item
        for item in value.values():
            found = find_exit(item, depth + 1)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = find_exit(item, depth + 1)
            if found is not None:
                return found
    return None


def main() -> int:
    try:
        payload = read_payload()
        command = tool_input(payload).get("command")
        if not isinstance(command, str):
            return 0
        rest = {k: v for k, v in payload.items() if k != "tool_input"}
        append_jsonl(
            project_root() / "runs" / "audit" / "commands.jsonl",
            {
                "ts": utc_stamp(),
                "session_id": payload.get("session_id"),
                "tool_name": payload.get("tool_name"),
                "command": command,
                "exit_status": find_exit(rest),
            },
        )
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
