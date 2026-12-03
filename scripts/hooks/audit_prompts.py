"""audit-prompts (UserPromptSubmit): log every user prompt.

Purpose: evidence trail of what the user asked and when.
Usage: Kiro runs `python3 scripts/hooks/audit_prompts.py`; the prompt arrives in the USER_PROMPT
environment variable (a `prompt` field on stdin is the fallback).
Appends one JSON line to runs/audit/prompts.jsonl: ts, session_id, prompt. Skips silently on any
error; never blocks, never prints (printing would add text to the agent context).
"""
from __future__ import annotations

import os
import sys

from hooklib import append_jsonl, project_root, read_payload, utc_stamp


def main() -> int:
    try:
        payload = read_payload()
        prompt = os.environ.get("USER_PROMPT") or payload.get("prompt") or payload.get("user_prompt")
        if not isinstance(prompt, str) or not prompt:
            return 0
        append_jsonl(
            project_root() / "runs" / "audit" / "prompts.jsonl",
            {"ts": utc_stamp(), "session_id": payload.get("session_id"), "prompt": prompt},
        )
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
