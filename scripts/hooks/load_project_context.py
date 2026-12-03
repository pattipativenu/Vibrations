"""load-project-context (SessionStart): print a short orientation for a fresh session.

Purpose: start every session knowing the project record, recent commits, tree state and rules.
Usage: Kiro runs `python3 scripts/hooks/load_project_context.py`; stdout joins the agent context.
Output is capped below 3,000 characters (the limit Kiro keeps for hook output).
Side effects: none (runs read-only git commands).
"""
from __future__ import annotations

import subprocess
import sys

from hooklib import project_root, read_payload

LIMIT = 2900
POINTER = (
    "Hard rules: read .kiro/steering/safety-rules.md (always included) and "
    ".kiro/steering/tech.md. Full record: docs/PROJECT.md. Hook list: docs/hooks.md."
)


def git(root, *args):
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, timeout=5
        )
        return out.stdout.splitlines() if out.returncode == 0 else None
    except Exception:
        return None


def clip(line: str, width: int) -> str:
    return line if len(line) <= width else line[: width - 3] + "..."


def project_lines(root, budget: int) -> list:
    try:
        text = (root / "docs" / "PROJECT.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ["(docs/PROJECT.md not found)"]
    lines, used = [], 0
    for line in text.splitlines():
        if not line.strip():
            continue
        line = clip(line, 160)
        if len(lines) >= 25 or used + len(line) + 1 > budget:
            lines.append("... (more in docs/PROJECT.md)")
            break
        lines.append(line)
        used += len(line) + 1
    return lines


def build(root) -> str:
    log = git(root, "log", "--oneline", "-5")
    status = git(root, "status", "--short")
    parts = [POINTER, "", "== git log --oneline -5 =="]
    parts += [clip(x, 100) for x in log] if log is not None else ["(git log unavailable)"]
    parts += ["", "== git status --short =="]
    if status is None:
        parts.append("(git status unavailable)")
    elif not status:
        parts.append("(clean)")
    else:
        parts += [clip(x, 100) for x in status[:12]]
        if len(status) > 12:
            parts.append(f"... and {len(status) - 12} more")
    parts += ["", "== docs/PROJECT.md (first lines) =="]
    fixed = len("\n".join(parts)) + 1
    parts += project_lines(root, max(LIMIT - fixed - 40, 0))
    return "\n".join(parts)[:LIMIT]


def main() -> int:
    read_payload()
    try:
        text = build(project_root())
    except Exception:
        text = POINTER
    sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
