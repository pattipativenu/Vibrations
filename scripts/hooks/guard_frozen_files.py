"""guard-frozen-files (PreToolUse, matcher write): block writes to pre-registered inputs.

Purpose: protect frozen_h.npz, frozen_h_sc.npz, every prereg.json, everything under runs/, and the three
source files whose hashes the precheck records.
Usage: Kiro runs `python3 scripts/hooks/guard_frozen_files.py` with the tool call as JSON on stdin.
Exit 2 (reason on stderr) blocks the write; exit 0 allows it.
Side effects: none.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from hooklib import project_root, read_payload, tool_input

FROZEN_NAMES = {"frozen_h.npz", "frozen_h_sc.npz", "prereg.json"}
FROZEN_SOURCES = {
    "src/vibrations/wiener.py",
    "src/vibrations/wiener_precheck.py",
    "src/vibrations/reconstruct.py",
}
PATH_KEYS = (
    "path", "file_path", "filePath", "filepath", "filename", "file", "target", "targetFile",
    "destination", "source", "newPath", "oldPath",
)
LIST_KEYS = ("paths", "files")
# Free-text fields: their content may mention a frozen name without writing to it.
TEXT_KEYS = {
    "text", "content", "oldStr", "newStr", "old_str", "new_str", "old_string", "new_string",
    "file_text", "command",
}


def candidate_paths(data: dict) -> list:
    found = [data[k] for k in PATH_KEYS if isinstance(data.get(k), str)]
    for key in LIST_KEYS:
        if isinstance(data.get(key), list):
            found += [v for v in data[key] if isinstance(v, str)]
    if not found:  # unknown field names: any short single-line string that is not free text
        found = [
            v for k, v in data.items()
            if k not in TEXT_KEYS and isinstance(v, str) and "\n" not in v and 0 < len(v) < 500
        ]
    return found


def frozen_reason(raw: str, root: Path):
    expanded = os.path.expanduser(raw)
    full = Path(os.path.realpath(expanded if os.path.isabs(expanded) else root / expanded))
    if full.name in FROZEN_NAMES:
        return f"{full.name} is a pre-registered input."
    try:
        rel = full.relative_to(os.path.realpath(root))
    except ValueError:
        return None
    if rel.parts and rel.parts[0] == "runs":
        return "runs/ holds captured data and audit logs."
    if rel.as_posix() in FROZEN_SOURCES:
        return f"{rel.as_posix()} is hashed by the precheck."
    return None


def main() -> int:
    try:
        root = project_root()
        for raw in candidate_paths(tool_input(read_payload())):
            reason = frozen_reason(raw, root)
            if reason:
                sys.stderr.write(
                    f"BLOCKED by guard-frozen-files: {raw}: {reason} "
                    "For a deliberate change, the user must disable the hook "
                    "(guard-frozen-files) first.\n"
                )
                return 2
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
