"""Run directories, manifests and run variables (spec loopback-pipeline, task 5)."""
from __future__ import annotations

import glob
import json
import os
import time
from dataclasses import asdict, dataclass, fields

MANIFEST = "manifest.json"
ROOT = "runs/loopback"
SLICE_ROOT = "runs/slice"
UNKNOWN = "unknown"
KINDS = ("real", "simulated")
STATUS_COMPLETE, STATUS_INCOMPLETE, STATUS_INVALID = "complete", "incomplete", "invalid"
SHIFT_NOTE = "derived from one sweep per amplitude"
# Req 10.1 fields every finished real or simulated run manifest must contain.
REQUIRED_FIELDS = ("label", "kind", "status", "status_reason", "text", "wpm", "factor",
                   "shift_params", "audio_before", "audio_used", "sensor", "recon",
                   "transcripts", "wer", "normalization_rule", "timings_s", "model",
                   "run_variables", "previous_real_run", "changed_variables")


class PlanRefused(RuntimeError):
    """The planned run violates the one-variable rule or lacks required inputs."""


def manifest_path(run_dir: str) -> str:
    return os.path.join(run_dir, MANIFEST)


def read_manifest(run_dir: str) -> dict:
    p = manifest_path(run_dir)
    return json.load(open(p)) if os.path.exists(p) else {}


def update_manifest(run_dir: str, **fields_) -> dict:
    """Merge top-level fields into the manifest; written atomically."""
    m = read_manifest(run_dir)
    m.update(fields_)
    os.makedirs(run_dir, exist_ok=True)
    tmp = manifest_path(run_dir) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(m, f, indent=1)
    os.replace(tmp, manifest_path(run_dir))
    return m


def new_run_dir(label: str, kind: str, root: str = ROOT) -> str:
    """runs/loopback/<YYYYmmdd_HHMMSS_us>_<label>/ with an 'incomplete' manifest."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1e6) % 1000000:06d}"
    d = os.path.join(root, f"{stamp}_{label}")
    os.makedirs(d, exist_ok=False)
    update_manifest(d, label=label, kind=kind, created=stamp, status=STATUS_INCOMPLETE,
                    status_reason="not finished")
    return d


def set_status(run_dir: str, status: str, reason: str | None = None) -> None:
    if status != STATUS_COMPLETE and not reason:
        raise ValueError("an incomplete or invalid run needs a reason")
    update_manifest(run_dir, status=status, status_reason=reason)


def missing_fields(manifest: dict) -> list[str]:
    return [f for f in REQUIRED_FIELDS if f not in manifest]


@dataclass(frozen=True)
class RunVariables:
    s_hz: float | None
    f_lo: float | None
    f_hi: float | None
    speech_lo: float | None
    speech_hi: float | None
    peak: float
    volume: int | str
    surface: str

    def record(self) -> dict:
        return asdict(self)


def slice_baseline(slice_root: str = SLICE_ROOT) -> tuple[str, RunVariables, list[str]]:
    """The earlier unshifted 40x slice as Previous_Real_Run (Req 14.4).

    Shift 0, no sweep band, no speech-band parameters (it used 3-190 Hz in reconstruction),
    peak 0.9, volume as logged in its result.json, surface unknown (not logged).
    """
    vols = set()
    for p in glob.glob(os.path.join(slice_root, "*", "result.json")):
        st = json.load(open(p)).get("audio_state", {})
        if "volume" in st:
            vols.add(st["volume"])
    volume = vols.pop() if len(vols) == 1 else UNKNOWN
    notes = ["surface and placement of runs/slice: unknown (UNVERIFIED, not logged)"]
    if volume == UNKNOWN:
        notes.append("volume of runs/slice: unknown (UNVERIFIED)")
    return slice_root, RunVariables(0.0, None, None, None, None, 0.9, volume, UNKNOWN), notes


def previous_real_run(root: str = ROOT, slice_root: str = SLICE_ROOT):
    """Last complete, valid real run; else the slice baseline. Returns (path, vars, notes)."""
    found = []
    for p in glob.glob(os.path.join(root, "*", MANIFEST)):
        m = json.load(open(p))
        if (m.get("kind") == "real" and m.get("status") == STATUS_COMPLETE
                and m.get("status_reason") is None and "run_variables" in m):
            found.append((m.get("created", ""), os.path.dirname(p), m["run_variables"]))
    if found:
        _, d, rv = max(found)
        return d, RunVariables(**rv), []
    return slice_baseline(slice_root)


def changed_variables(prev: RunVariables, new: RunVariables) -> tuple[list[str], list[str]]:
    """(counted changes, uncounted 'unknown -> value' changes, D2 / Req 15.7)."""
    counted, uncounted = [], []
    for f in fields(RunVariables):
        a, b = getattr(prev, f.name), getattr(new, f.name)
        if a == b:
            continue
        if a == UNKNOWN:
            uncounted.append(f"{f.name}: unknown -> {b}, not counted, UNVERIFIED")
        else:
            counted.append(f.name)
    return counted, uncounted


def one_variable_caveat(counted: list[str], uncounted: list[str]) -> str:
    base = f"only {', '.join(counted) or 'no variable'} changed"
    if uncounted:
        names = ", ".join(u.split(":")[0] for u in uncounted)
        return f"{base}, excluding the change of {names} from unknown"
    return base


def check_one_variable(prev: RunVariables, new: RunVariables) -> dict:
    """Refuse a plan with an empty surface or more than one counted change (Req 14.3, 15.3)."""
    if not str(new.surface).strip() or new.surface == UNKNOWN:
        raise PlanRefused("surface and placement description is empty; enter it before the run")
    counted, uncounted = changed_variables(prev, new)
    if len(counted) > 1:
        raise PlanRefused(f"more than one run variable changed: {counted}")
    return {"changed_variables": counted, "uncounted_changes": uncounted,
            "one_variable_caveat": one_variable_caveat(counted, uncounted)}
