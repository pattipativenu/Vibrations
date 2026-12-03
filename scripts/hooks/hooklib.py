"""Shared helpers for the Kiro hook scripts in this folder.

Purpose: read the hook payload from stdin, find the project root, append JSON lines.
Usage: imported by the sibling scripts (they run as `python3 scripts/hooks/<name>.py`).
Side effects: none by itself. Only stdlib, Python 3.9 compatible (hooks use the system python3).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

LOCK_NAME = ".capture_lock"


def project_root() -> Path:
    """HOOK_PROJECT_ROOT (tests) or the folder two levels above this file."""
    env = os.environ.get("HOOK_PROJECT_ROOT")
    return Path(env) if env else Path(__file__).resolve().parents[2]


def lock_path(root: Path) -> Path:
    return root / "runs" / LOCK_NAME


def read_payload() -> dict:
    """Parse the JSON object on stdin. Return {} when stdin is empty, a tty, or not a JSON object."""
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def tool_input(payload: dict) -> dict:
    value = payload.get("tool_input")
    return value if isinstance(value, dict) else {}


def utc_stamp(compact: bool = False) -> str:
    now = datetime.now(timezone.utc)
    if compact:
        return now.strftime("%Y%m%dT%H%M%S%fZ")
    return now.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def append_jsonl(path: Path, entry: dict) -> bool:
    """Append one JSON line. Return False (never raise) when the write fails."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=True) + "\n")
        return True
    except Exception:
        return False
