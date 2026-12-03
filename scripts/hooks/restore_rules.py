"""restore-rules-after-compaction (PostCompact): print the hard rules again.

Purpose: a conversation summary cannot drop the safety rules.
Usage: Kiro runs `python3 scripts/hooks/restore_rules.py`; stdout joins the agent context.
Source: .kiro/steering/safety-rules.md (front matter removed), capped below 3,000 characters.
Side effects: none.
"""
from __future__ import annotations

import sys

from hooklib import project_root, read_payload

LIMIT = 2990
FALLBACK = (
    "HARD RULES (steering file missing; see .kiro/steering/tech.md): never run playback "
    "(calibrate, wiener-run, afplay, osascript, --i-am-hands-off); tests first; commit only "
    "when uv run pytest exits 0; no retuning after transcripts; label exploratory, simulated, "
    "UNVERIFIED; one counted variable."
)


def strip_front_matter(text: str) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[end + 5:]
    return text


def main() -> int:
    read_payload()
    try:
        path = project_root() / ".kiro" / "steering" / "safety-rules.md"
        text = strip_front_matter(path.read_text(encoding="utf-8")).strip() or FALLBACK
    except Exception:
        text = FALLBACK
    sys.stdout.write(text[:LIMIT] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
