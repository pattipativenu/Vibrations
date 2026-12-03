"""snapshot-tasks-before-compaction (PreCompact): save the spec task lists before history is summarized.

Purpose: keep the exact task state outside the conversation summary.
Usage: Kiro runs `python3 scripts/hooks/snapshot_tasks.py`.
Writes runs/audit/tasks_<UTC time>.md (git-ignored): session id, HEAD, every
.kiro/specs/*/tasks.md, and the hook payload. Prints one line. Never blocks compaction.
"""
from __future__ import annotations

import json
import subprocess
import sys

from hooklib import project_root, read_payload, utc_stamp


def head(root) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def main() -> int:
    payload = read_payload()
    try:
        root = project_root()
        stamp = utc_stamp(compact=True)
        lines = [
            f"# Task list snapshot {stamp}",
            f"session_id: {payload.get('session_id', 'unknown')}",
            f"git HEAD: {head(root)}",
            "",
        ]
        for tasks in sorted((root / ".kiro" / "specs").glob("*/tasks.md")):
            lines += [f"## {tasks.parent.name}/tasks.md", "", tasks.read_text(encoding="utf-8", errors="replace"), ""]
        lines += ["## hook payload", "", json.dumps(payload, indent=2, ensure_ascii=True), ""]
        out = root / "runs" / "audit" / f"tasks_{stamp}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(lines), encoding="utf-8")
        sys.stdout.write(f"Task list snapshot saved to runs/audit/{out.name}\n")
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
