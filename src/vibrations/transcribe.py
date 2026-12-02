"""Transcription with provenance (spec loopback-pipeline, task 3).

Whisper only ever receives a Recon_WAV listed in its run manifest with a matching
SHA-256. The transcript is saved raw: no correction, editing or filtering.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from typing import Callable

from vibrations.reconstruct import recon_dir
from vibrations.runs import read_manifest
from vibrations.source import sha256_file

WHISPER = "third_party/whisper.cpp/build/bin/whisper-cli"
MODEL = "models/ggml-large-v3.bin"
VAD_MODEL = "models/ggml-silero-v5.1.2.bin"
VAD_RE = re.compile(r"Final speech segments after filtering: (\d+)")


class ProvenanceError(RuntimeError):
    """The file is not reconstruction output listed in its run manifest."""


class WhisperMissing(RuntimeError):
    pass


def check_whisper() -> None:
    for p in (WHISPER, MODEL, VAD_MODEL):
        if not os.path.exists(p):
            raise WhisperMissing(f"missing {p}")


def check_provenance(path: str, run_dir: str) -> str:
    """Return the manifest key for `path`, or raise ProvenanceError."""
    ap = os.path.realpath(path)
    rd = os.path.realpath(recon_dir(run_dir))
    if os.path.dirname(ap) != rd:
        raise ProvenanceError(f"{path} is not inside {recon_dir(run_dir)}")
    for key, e in read_manifest(run_dir).get("recon", {}).items():
        if os.path.realpath(os.path.join(run_dir, e["path"])) == ap:
            if not os.path.exists(ap) or sha256_file(ap) != e["sha256"]:
                raise ProvenanceError(f"{path} does not match its manifest SHA-256")
            return key
    raise ProvenanceError(f"{path} is not listed in the manifest of {run_dir}")


def whisper_cmd(path: str, vad: bool = True) -> list[str]:
    cmd = [WHISPER, "-m", MODEL]
    if vad:
        cmd += ["--vad", "-vm", VAD_MODEL]
    return cmd + ["-bs", "5", "-bo", "5", "-l", "en", "-nt", "-f", path]


def parse_vad_segments(stderr: str) -> int | None:
    m = VAD_RE.search(stderr)
    return int(m.group(1)) if m else None


def transcribe(path: str, run_dir: str, vad: bool = True,
               run: Callable = subprocess.run) -> dict:
    """Raw transcript of a listed Recon_WAV. VAD-off output is labelled 'diagnostic'."""
    key = check_provenance(path, run_dir)
    t0 = time.time()
    r = run(whisper_cmd(path, vad), capture_output=True, text=True)
    out = {
        "key": key,
        "text": r.stdout.strip(),          # raw: only surrounding whitespace removed
        "vad": vad,
        "vad_segments": parse_vad_segments(r.stderr) if vad else None,
        "seconds": round(time.time() - t0, 2),
        "returncode": r.returncode,
        "label": "primary-eligible" if vad else "diagnostic",
    }
    if vad and out["vad_segments"] is None:
        out["note"] = "VAD segment line not found in whisper-cli output"
    return out
