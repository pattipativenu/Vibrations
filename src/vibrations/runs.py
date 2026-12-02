"""Run directories and manifests (spec loopback-pipeline). Extended in task 5."""
from __future__ import annotations

import json
import os

MANIFEST = "manifest.json"


def manifest_path(run_dir: str) -> str:
    return os.path.join(run_dir, MANIFEST)


def read_manifest(run_dir: str) -> dict:
    p = manifest_path(run_dir)
    return json.load(open(p)) if os.path.exists(p) else {}


def update_manifest(run_dir: str, **fields) -> dict:
    """Merge top-level fields into the manifest; written atomically."""
    m = read_manifest(run_dir)
    m.update(fields)
    os.makedirs(run_dir, exist_ok=True)
    tmp = manifest_path(run_dir) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(m, f, indent=1)
    os.replace(tmp, manifest_path(run_dir))
    return m
