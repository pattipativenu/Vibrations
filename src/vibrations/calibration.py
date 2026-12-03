"""Calibration capture (spec wiener-inverse-run, task 4). Plays a chirp; run by the user only.

No microphone. Playback via the injected Hardware's `play` (afplay in production). The capture
records a silent segment of at least 20 s with no playback, then the chirp repeats, so H and its
coherence can be estimated from the chirp alone and lambda's noise from the silent segment.
"""
from __future__ import annotations

import os
from typing import Callable

import numpy as np
import soundfile as sf
from scipy.signal import chirp

from vibrations import runs as RN
from vibrations import tone_response as tr
from vibrations.source import OUT_SR, PLAYBACK_PEAK, sha256_file

F0, F1 = 78.0, 152.0          # covers the 81.25-148.75 Hz played band with ~3 Hz margin
DUR_S = 20.0
RAMP_S = 0.5
VOLUME = 100
N_REPEATS = 5
MIN_SILENT_S = 20.0           # Req 1.5
COUNTDOWN_S, BASELINE_S, SILENT_S, LEAD_S, TAIL_S = 3.0, 5.0, 21.0, 2.0, 3.0


class PrecheckMissing(RuntimeError):
    """No saved Software_Precheck pass; calibration and speech playback are refused."""


def make_chirp(f0: float = F0, f1: float = F1, dur_s: float = DUR_S, sr: int = OUT_SR,
               peak: float = PLAYBACK_PEAK, ramp_s: float = RAMP_S) -> np.ndarray:
    t = np.arange(int(sr * dur_s)) / sr
    x = peak * chirp(t, f0, dur_s, f1, method="linear")
    r = int(ramp_s * sr)
    ramp = np.linspace(0.0, 1.0, r)
    x[:r] *= ramp
    x[-r:] *= ramp[::-1]
    return x.astype(np.float32)


def check_calibration_matches(cal_dir: str, surface: str, volume: int, peak: float) -> None:
    import json
    m = json.load(open(os.path.join(cal_dir, "manifest.json")))
    rv = m.get("run_variables", {})
    if rv.get("surface") != surface or rv.get("volume") != volume or rv.get("peak") != peak:
        raise RN.PlanRefused(
            f"calibration {cal_dir} surface/volume/peak "
            f"({rv.get('surface')!r}, {rv.get('volume')}, {rv.get('peak')}) "
            f"does not match the speech plan ({surface!r}, {volume}, {peak})")


def run_calibration(hw: tr.Hardware, surface: str, n_repeats: int = N_REPEATS,
                    root: str = RN.ROOT, precheck_ok: Callable[[], tuple] | None = None,
                    log: Callable[[str], None] = print) -> str:
    """Capture a >=20 s silent segment then n_repeats chirp repeats. Run by the user only."""
    if not str(surface).strip():
        raise RN.PlanRefused("surface and placement description is empty")
    ok, why = (precheck_ok or (lambda: (False, "no precheck provided")))()
    if not ok:
        raise PrecheckMissing(f"no software-precheck pass; refusing calibration ({why})")

    before = hw.audio_state()
    tr.check_playback_preconditions(before)
    if not hw.imu_available():
        raise tr.SensorMissing("SPU accelerometer not available; nothing played")

    rd = RN.new_run_dir("calibration", "calibration", root=root)
    chirp_wav = make_chirp(dur_s=DUR_S)
    rel = "chirp.wav"
    sf.write(os.path.join(rd, rel), chirp_wav, OUT_SR, subtype="FLOAT")
    cfg = tr.SweepConfig()
    segs: dict = {}
    cap = None
    try:
        hw.set_volume(VOLUME)
        used = hw.audio_state()
        tr.check_playback_preconditions(used)
        for i in range(int(COUNTDOWN_S), 0, -1):
            log(f"calibration: hands off... {i}")
            hw.sleep(1.0)
        cap = hw.capture_factory()
        if not cap.start(tr.FIRST_SAMPLE_TIMEOUT_S):
            raise tr.SensorDataError("no sensor samples within 5 s of capture start")
        hw.sleep(BASELINE_S)
        a = cap.mark()
        hw.sleep(SILENT_S)                       # >= 20 s silent segment, no playback
        segs["silent"] = [a, cap.mark()]
        log("silent segment done")
        for r in range(1, n_repeats + 1):
            hw.sleep(LEAD_S)
            a = cap.mark()
            hw.play(os.path.join(rd, rel))
            segs[f"repeat_{r}"] = [a, cap.mark()]
            hw.sleep(TAIL_S)
            log(f"repeat {r} done")
    except BaseException as e:
        if cap is not None:
            cap.stop()
        _restore(hw, before)
        _write(rd, hw, cap, segs, surface, rel, chirp_wav, cfg,
               RN.STATUS_INCOMPLETE, f"{type(e).__name__}: {e}")
        raise
    cap.stop()
    _restore(hw, before)
    arr = cap.array()
    problem = None
    try:
        problem = tr.validity_problem(arr[:, 0], cfg)
    except tr.SensorDataError as e:
        problem = str(e)
    status = RN.STATUS_INVALID if problem else RN.STATUS_COMPLETE
    _write(rd, hw, cap, segs, surface, rel, chirp_wav, cfg, status, problem, before, used)
    log(f"calibration {status}: {rd}")
    return rd


def _restore(hw, before):
    if before.get("volume") is not None:
        hw.set_volume(before["volume"])


def _write(rd, hw, cap, segs, surface, rel, chirp_wav, cfg, status, reason,
           before=None, used=None):
    arr = cap.array() if cap is not None else np.zeros((0, 4))
    path = os.path.join(rd, "sensor.csv")
    with open(path, "w") as f:
        f.write("t_s,x_g,y_g,z_g\n")
        for row in arr:
            f.write(f"{row[0]:.9f},{row[1]:.8f},{row[2]:.8f},{row[3]:.8f}\n")
    import hashlib
    sha = hashlib.sha256(chirp_wav.tobytes()).hexdigest()
    RN.update_manifest(
        rd, stimulus={"path": rel, "sha256": sha, "f0": F0, "f1": F1, "dur_s": DUR_S,
                      "peak": PLAYBACK_PEAK},
        segments=segs, sensor={"csv": "sensor.csv", "n": int(len(arr))},
        audio_before=before or "n/a", audio_used=used or "n/a",
        run_variables={"surface": surface, "volume": VOLUME, "peak": PLAYBACK_PEAK},
        model=hw.model())
    RN.set_status(rd, status, reason)
