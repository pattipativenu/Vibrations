"""Guard for the real audio cache (Task 9 fix a).

A test that builds Played_WAVs with fake tools must use a temporary cache. If one writes into the
real cache/loopback/, a later real run reuses the fake file (its recorded hash matches), so the
speakers would play a test tone instead of the sentence. The fingerprint covers index.json and the
set of file names in the cache directory.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
REAL_CACHE = REPO / "cache" / "loopback"


def fingerprint(cache_dir: Path = REAL_CACHE) -> tuple:
    cache_dir = Path(cache_dir)
    index = cache_dir / "index.json"
    digest = hashlib.sha256(index.read_bytes()).hexdigest() if index.exists() else None
    names = tuple(sorted(p.name for p in cache_dir.iterdir())) if cache_dir.is_dir() else ()
    return digest, names


def check_unchanged(before: tuple, after: tuple, nodeid: str) -> None:
    if before != after:
        added = sorted(set(after[1]) - set(before[1]))
        removed = sorted(set(before[1]) - set(after[1]))
        pytest.fail(f"{nodeid} changed the real cache {REAL_CACHE} (index.json "
                    f"{'changed' if before[0] != after[0] else 'unchanged'}; added {added}; "
                    f"removed {removed}). Tests must pass a temporary cache_dir.",
                    pytrace=False)
