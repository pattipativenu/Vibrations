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


FACTOR_APPROVAL = "approved for exploration; 40x remains the default"
PROVENANCE_OF_S = ("f_lo", "f_hi", "speech_lo", "speech_hi")


@dataclass(frozen=True)
class RunVariables:
    s_hz: float | None
    f_lo: float | None
    f_hi: float | None
    speech_lo: float | None
    speech_hi: float | None
    playback_bandlimit: list | None     # [lo, hi] Hz (D1), None if not applied
    factor: int
    peak: float
    volume: int | str
    surface: str

    def record(self) -> dict:
        return asdict(self)


def slice_baseline(slice_root: str = SLICE_ROOT) -> tuple[str, RunVariables, list[str]]:
    """The earlier unshifted 40x slice as Previous_Real_Run (Req 14.4).

    Shift 0, no sweep band, no speech-band parameters (it used 3-190 Hz in reconstruction),
    no playback band-limit, factor 40, peak 0.9, volume as logged in its result.json,
    surface unknown (not logged).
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
    return slice_root, RunVariables(0.0, None, None, None, None, None, 40, 0.9, volume,
                                    UNKNOWN), notes


QUARANTINE_NAME = "_quarantine.json"
FILLER_SURFACES = ("todo", "tbd", "placeholder", "xxx", "...", "\u2026")


def placeholder_surface(surface) -> str | None:
    """Reason string if `surface` is a placeholder, else None. 'unknown' is not a placeholder."""
    s = str(surface).strip().lower()
    if s == "":
        return "is empty"
    if s.startswith("<") and s.endswith(">"):
        return "is a placeholder (<...>)"
    if s in FILLER_SURFACES:
        return "is a placeholder (filler word)"
    return None


def quarantine_path(root: str = ROOT) -> str:
    """The ledger file in the parent directory of `root`. For runs/loopback -> runs/_quarantine.json."""
    return os.path.join(os.path.dirname(os.path.abspath(root)), QUARANTINE_NAME)


def quarantined(ledger_path: str) -> frozenset:
    """Basenames of voided run dirs. Missing file -> empty. Malformed -> PlanRefused."""
    if not os.path.exists(ledger_path):
        return frozenset()
    try:
        data = json.load(open(ledger_path))
    except (OSError, ValueError) as e:
        raise PlanRefused(f"quarantine ledger {ledger_path} unreadable or malformed: {e}; "
                          "fix or remove it before the run")
    if not isinstance(data, dict) or not isinstance(data.get("quarantined"), list):
        raise PlanRefused(f"quarantine ledger {ledger_path} unreadable or malformed: "
                          "top level must be an object with a 'quarantined' list; "
                          "fix or remove it before the run")
    names = set()
    for entry in data["quarantined"]:
        run = entry.get("run") if isinstance(entry, dict) else None
        if not isinstance(run, str) or not run.strip():
            raise PlanRefused(f"quarantine ledger {ledger_path} unreadable or malformed: "
                              "each entry needs a non-empty string 'run'; "
                              "fix or remove it before the run")
        names.add(os.path.basename(os.path.normpath(run)))
    return frozenset(names)


def previous_real_run(root: str = ROOT, slice_root: str = SLICE_ROOT, ledger: str | None = None):
    """Last complete, valid, non-quarantined real run; else the slice baseline.

    Returns (path, vars, notes). A missing ledger means none quarantined; a malformed
    ledger raises PlanRefused (via `quarantined`).
    """
    skip = quarantined(ledger if ledger is not None else quarantine_path(root))
    found = []
    for p in glob.glob(os.path.join(root, "*", MANIFEST)):
        if os.path.basename(os.path.dirname(p)) in skip:
            continue
        m = json.load(open(p))
        if (m.get("kind") == "real" and m.get("status") == STATUS_COMPLETE
                and m.get("status_reason") is None and isinstance(m.get("run_variables"), dict)):
            found.append((m.get("created", ""), os.path.dirname(p), m["run_variables"]))
    if found:
        _, d, rv = max(found)
        return d, RunVariables(**rv), []
    return slice_baseline(slice_root)


def changed_variables(prev: RunVariables, new: RunVariables) -> dict:
    """Changes from prev to new, grouped into counted changes (Req 14.3-14.6, 15.7).

    - unknown -> value: recorded, not counted (D2).
    - f_lo, f_hi, speech_lo, speech_hi when prev has s = 0: provenance of s, not counted.
    - playback_bandlimit when s goes from 0 to nonzero: one change together with s_hz.
    """
    changed, uncounted, provenance = [], [], []
    prev_s_zero = not prev.s_hz
    for f in fields(RunVariables):
        a, b = getattr(prev, f.name), getattr(new, f.name)
        if a == b:
            continue
        if a == UNKNOWN:
            uncounted.append(f"{f.name}: unknown -> {b}, not counted, UNVERIFIED")
        elif f.name in PROVENANCE_OF_S and prev_s_zero:
            provenance.append(f"{f.name}: {a} -> {b}, provenance of s, not counted")
        else:
            changed.append(f.name)
    groups = [[c] for c in changed if c != "playback_bandlimit"]
    if "playback_bandlimit" in changed:
        coupled = prev_s_zero and "s_hz" in changed
        if coupled:
            next(g for g in groups if g[0] == "s_hz").append("playback_bandlimit")
        else:
            groups.append(["playback_bandlimit"])
    return {"changed_variables": changed, "groups": groups, "uncounted_changes": uncounted,
            "provenance_of_s": provenance}


def one_variable_caveat(ch: dict) -> str:
    parts = [" and ".join(g) + (" (changed together, counted as one change)" if len(g) > 1
                                else "") for g in ch["groups"]]
    text = f"only {'; '.join(parts) or 'no variable'} changed"
    if ch["provenance_of_s"]:
        names = ", ".join(p.split(":")[0] for p in ch["provenance_of_s"])
        text += f"; {names} recorded as provenance of s because the previous run had s = 0"
    if ch["uncounted_changes"]:
        names = ", ".join(u.split(":")[0] for u in ch["uncounted_changes"])
        text += f"; excluding the change of {names} from unknown"
    return text


def check_one_variable(prev: RunVariables, new: RunVariables) -> dict:
    """Refuse a plan with an empty surface or more than one counted change (Req 14.3, 15.3).

    "unknown" is accepted as a surface and recorded as UNVERIFIED.
    """
    why = placeholder_surface(new.surface)
    if why == "is empty":
        raise PlanRefused("surface and placement description is empty; enter it before the run")
    if why:
        raise PlanRefused(f"surface and placement description {why}; enter it before the run")
    ch = changed_variables(prev, new)
    if len(ch["groups"]) > 1:
        raise PlanRefused(f"more than one run variable changed: {ch['groups']}")
    ch["one_variable_caveat"] = one_variable_caveat(ch)
    ch["notes"] = (["surface of this run: unknown (UNVERIFIED)"]
                   if new.surface == UNKNOWN else [])
    return ch
