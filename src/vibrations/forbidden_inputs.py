"""Forbidden audio-input APIs and a scanner for them (no-microphone rule).

This is the only file allowed to contain these names. The test suite excludes
it from the scan by explicit path (SCAN_EXCLUDE in tests/test_forbidden_inputs.py).

Patterns match specific API calls, module imports and whole command tokens,
not bare words. Audio output (e.g. `afplay`) is allowed and not listed.
"""
from __future__ import annotations

import re
from pathlib import Path

# name -> regex. Names are for reporting only.
FORBIDDEN_PATTERNS: dict[str, str] = {
    "sounddevice": r"\b(import|from)\s+sounddevice\b",
    "pyaudio": r"\b(import|from)\s+pyaudio\b",
    "AVCaptureDevice": r"\bAVCaptureDevice\b",
    "AVAudioRecorder": r"\bAVAudioRecorder\b",
    "AVAudioEngine.inputNode": r"\binputNode\b",
    "AudioQueueNewInput": r"\bAudioQueueNewInput\b",
    "ffmpeg avfoundation input": r"-f\W+avfoundation\b",
    "sox default input": r"""["']sox["']\s*,\s*["']-d["']|\bsox\s+-d\b""",
    "rec command": r"""\[\s*["']rec["']""",
}

SCAN_DIRS: tuple[str, ...] = ("src", "scripts")
SCAN_SUFFIXES: tuple[str, ...] = (".py", ".sh")

_COMPILED = {name: re.compile(p) for name, p in FORBIDDEN_PATTERNS.items()}


def scan(root: str | Path, exclude: tuple[str, ...]) -> list[tuple[str, int, str]]:
    """Return (relative path, line number, pattern name) for every match.

    `exclude` holds paths relative to `root` that are skipped exactly.
    """
    root = Path(root)
    skip = {Path(p).as_posix() for p in exclude}
    hits: list[tuple[str, int, str]] = []
    for d in SCAN_DIRS:
        base = root / d
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix not in SCAN_SUFFIXES:
                continue
            rel = path.relative_to(root).as_posix()
            if rel in skip:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for lineno, line in enumerate(text.splitlines(), 1):
                for name, rx in _COMPILED.items():
                    if rx.search(line):
                        hits.append((rel, lineno, name))
    return hits
