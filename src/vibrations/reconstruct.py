"""Reconstruction (spec loopback-pipeline, task 2): sensor samples -> 16 kHz audio.

Ported once from scripts/slice.py (uniform_grid, band_signal, to_16k, reconstruct_to_wav),
which stays unchanged. Added: band-limit to the sweep band [f_lo, f_hi] (switchable) and
the exact inverse shift -s before the speech band-limit. With s = 0, the switch off and
speech edges 3-190 Hz the steps are the same as slice.py (regression test).
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass

import numpy as np
import soundfile as sf
from scipy.interpolate import CubicSpline
from scipy.signal import butter, sosfiltfilt

from vibrations import freqmap as fm
from vibrations.runs import read_manifest, update_manifest
from vibrations.source import FACTOR, OUT_SR, sha256_file
from vibrations.tone_response import SensorDataError, measured_fs

CANDIDATES = ("x", "y", "z", "pc1")
FILTER_ORDER = 4          # as slice.band_signal
RECON_PEAK = 0.9


@dataclass(frozen=True)
class ReconParams:
    s_hz: float
    f_lo: float
    f_hi: float
    sweep_bandlimit: bool = True     # Req 5.8
    speech_lo_hz: float = 7.5        # Req 5.9, default speech_lo / 40
    speech_hi_hz: float = 75.0       # default speech_hi / 40
    factor: int = FACTOR
    factor_approved: bool = False    # Factor_Exploration_Approval for factor != 40

    def record(self) -> dict:
        return asdict(self)


def _bandpass(x: np.ndarray, lo: float, hi: float, fs: float) -> np.ndarray:
    sos = butter(FILTER_ORDER, [lo, hi], btype="band", fs=fs, output="sos")
    return sosfiltfilt(sos, x - x.mean())


def _uniform_grid(t: np.ndarray, xyz: np.ndarray) -> tuple[np.ndarray, float]:
    """Same grid as slice.uniform_grid: len(t) points at the measured rate."""
    t = np.asarray(t, dtype=float)
    if len(t) < 2 or np.any(np.diff(t) <= 0):
        raise SensorDataError("need >= 2 samples with positive intervals")
    fs = measured_fs(t)
    tu = t[0] + np.arange(len(t)) / fs
    return np.stack([np.interp(tu, t, xyz[:, k]) for k in range(3)], axis=1), fs


def _to_out_rate(sig: np.ndarray, fs: float, factor: int) -> np.ndarray:
    """As slice.to_16k: resample to OUT_SR/factor per sensor second; the series is then
    written at OUT_SR, i.e. sped up by `factor`."""
    n = len(sig)
    dur = n / fs
    target = OUT_SR / factor
    n_new = int(dur * target)
    return CubicSpline(np.arange(n) / fs, sig)(np.arange(n_new) / target)


def reconstruct(t: np.ndarray, xyz: np.ndarray, p: ReconParams) -> tuple[dict, float]:
    """Return ({candidate: audio at OUT_SR, peak <= 0.9}, measured sensor fs)."""
    fm.require_factor_approval(float(p.factor), user_approved=p.factor_approved)
    u, fs = _uniform_grid(t, np.asarray(xyz, dtype=float))
    bands = []
    for k in range(3):
        v = u[:, k] - u[:, k].mean()
        if p.sweep_bandlimit:
            v = _bandpass(v, p.f_lo, p.f_hi, fs)
        if p.s_hz != 0:
            v = fm.freq_shift(v, fs, -p.s_hz)
        bands.append(_bandpass(v, p.speech_lo_hz, p.speech_hi_hz, fs))
    m = np.stack(bands, axis=1)
    _, _, vt = np.linalg.svd(m - m.mean(0), full_matrices=False)
    cands = {"x": bands[0], "y": bands[1], "z": bands[2], "pc1": m @ vt[0]}
    out = {}
    for name, sig in cands.items():
        a = _to_out_rate(sig, fs, p.factor)
        pk = float(np.max(np.abs(a))) if len(a) else 0.0
        out[name] = RECON_PEAK * a / pk if pk > 0 else a
    return out, fs


def recon_dir(run_dir: str) -> str:
    return os.path.join(run_dir, "recon")


def write_recon(run_dir: str, stem: str, cands: dict, params: ReconParams) -> dict:
    """Write one float WAV per candidate under run_dir/recon/ and list each, with its
    SHA-256, in the run manifest (provenance for transcribe)."""
    os.makedirs(recon_dir(run_dir), exist_ok=True)
    listed = dict(read_manifest(run_dir).get("recon", {}))
    paths = {}
    for name in cands:                       # accepts extra candidates (e.g. z_fixedlag, z_prev)
        rel = os.path.join("recon", f"{stem}_{name}.wav")
        path = os.path.join(run_dir, rel)
        sf.write(path, np.asarray(cands[name], dtype=np.float32), OUT_SR, subtype="FLOAT")
        listed[f"{stem}_{name}"] = {"path": rel, "sha256": sha256_file(path),
                                    "candidate": name}
        paths[name] = path
    update_manifest(run_dir, recon=listed, recon_params=params.record())
    return paths
