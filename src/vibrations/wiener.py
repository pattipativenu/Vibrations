"""Alignment and the frozen transfer function (spec wiener-inverse-run, tasks 2-3).

Software only: reads saved files, no hardware, no playback, no microphone. The matched-filter
and spectra logic is ported once from scripts/posthoc_controlled_analysis.py, which stays
unchanged. H and coherence come only from a calibration run directory (kind == "calibration");
no speech or silent capture ever updates them.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field

import numpy as np
import soundfile as sf
from scipy import signal

from vibrations.source import OUT_SR

BAND = (81.25, 148.75)
NPERSEG, NOVERLAP, WINDOW, DETREND = 805, 402, "hann", "linear"
GATE = 0.5                 # pre-registered coherence gate
LAG_SEARCH_S = 3.0         # pre-registered lag window
MIN_SILENT_S = 20.0        # Req 1.5
MIN_REPEAT_Z = 8.0         # proposed: usable repeat needs matched-filter z-score >= this
# (nulls reached ~5.8 in the controlled run; clean chirp repeats exceed ~10)
MIN_USABLE_REPEATS = 3     # proposed: fewer usable repeats refuse the freeze


class TooFewRepeats(RuntimeError):
    """Fewer than MIN_USABLE_REPEATS calibration repeats were usable."""


@dataclass(frozen=True)
class Lag:
    samples: int
    ms: float
    corr_signed: float
    corr_abs: float
    z_score: float
    width95_ms: float
    envelope_lag_ms: float
    repeat: str = ""


@dataclass(frozen=True)
class FrozenH:
    f: np.ndarray
    H: np.ndarray            # complex, 1 Hz grid
    C: np.ndarray            # magnitude-squared coherence
    Pnn_silent: np.ndarray   # calibration silent-segment PSD, same grid
    lags: list
    excluded: list
    source_dir: str
    sha256: str = ""


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _measured_fs(t: np.ndarray) -> float:
    return (len(t) - 1) / (t[-1] - t[0])


def _bandpass(x: np.ndarray, fs: float, lo=BAND[0], hi=BAND[1]) -> np.ndarray:
    sos = signal.butter(4, [lo, hi], btype="band", fs=fs, output="sos")
    return signal.sosfiltfilt(sos, x - x.mean())


def to_sensor_grid(played: np.ndarray, t: np.ndarray, t0: float, lag_samples: int = 0) -> np.ndarray:
    """Band-limited OUT_SR stimulus interpolated onto the sensor times (t - t0), shifted by lag."""
    fs = _measured_fs(t)
    x = _bandpass(np.asarray(played, dtype=float), OUT_SR)
    tx = np.arange(len(x)) / OUT_SR
    shift = lag_samples / fs
    return np.interp((t - t0) - shift, tx, x, left=0.0, right=0.0)


def _welch(x, fs):
    return signal.welch(x, fs, window=WINDOW, nperseg=NPERSEG, noverlap=NOVERLAP, detrend=DETREND)


def _csd(x, y, fs):
    return signal.csd(x, y, fs, window=WINDOW, nperseg=NPERSEG, noverlap=NOVERLAP, detrend=DETREND)


def match_lag(z: np.ndarray, x: np.ndarray, rate: float, search_s: float = LAG_SEARCH_S) -> Lag:
    """Signed normalized cross-correlation of band-limited z against x; peak by absolute value.

    Positive lag means z is delayed relative to x. Overlap is normalized locally at each lag.
    """
    zb = _bandpass(np.asarray(z, dtype=float), rate)
    xb = _bandpass(np.asarray(x, dtype=float), rate)
    search = int(round(search_s * rate))
    lags = np.arange(-search, search + 1)
    corr = np.full(len(lags), np.nan)
    for i, lag in enumerate(lags):
        z0, x0 = max(0, lag), max(0, -lag)
        n = min(len(zb) - z0, len(xb) - x0)
        if n < 1000:
            continue
        zz, xx = zb[z0:z0 + n], xb[x0:x0 + n]
        den = np.linalg.norm(zz) * np.linalg.norm(xx)
        if den:
            corr[i] = float(np.dot(zz, xx) / den)
    fin = np.isfinite(corr)
    k = int(np.nanargmax(np.abs(corr)))
    peak = float(corr[k])
    others = np.delete(np.abs(corr[fin]), np.where(np.where(fin)[0] == k)[0])
    z_score = (abs(peak) - others.mean()) / (others.std(ddof=1) + 1e-12)
    near = lags[fin][np.abs(corr[fin]) >= 0.95 * abs(peak)]
    width95_ms = (near.max() - near.min() + 1) / rate * 1e3 if len(near) else float("nan")
    # envelope (Hilbert-magnitude) peak lag, diagnostic
    env = np.abs(signal.hilbert(np.nan_to_num(corr)))
    env_lag_ms = lags[int(np.argmax(env))] / rate * 1e3
    return Lag(int(lags[k]), lags[k] / rate * 1e3, peak, abs(peak), float(z_score),
               float(width95_ms), float(env_lag_ms))


def _load_capture(cal_dir: str):
    m = json.load(open(os.path.join(cal_dir, "manifest.json")))
    if m.get("kind") != "calibration":
        raise ValueError(f"estimate_frozen_h requires a calibration run, got kind="
                         f"{m.get('kind')!r} at {cal_dir}")
    arr = np.loadtxt(os.path.join(cal_dir, m["sensor"]["csv"]), delimiter=",", skiprows=1, ndmin=2)
    return m, arr


def estimate_frozen_h(cal_dir: str, repeat_order: list | None = None) -> FrozenH:
    """H = mean(Pxy)/mean(Pxx) and C over aligned chirp repeats; H never uses a speech capture."""
    m, arr = _load_capture(cal_dir)
    t, z = arr[:, 0], arr[:, 3]
    fs = _measured_fs(t)
    segs = m["segments"]
    a, b = segs["silent"]
    if (t[b - 1] - t[a]) < MIN_SILENT_S:
        raise ValueError(f"calibration silent segment under {MIN_SILENT_S} s")
    f_grid, Pnn = _welch(z[a:b] - z[a:b].mean(), fs)
    stim = m["stimulus"]["path"]
    if not os.path.isabs(stim):
        stim = os.path.join(cal_dir, stim)
    chirp, _ = sf.read(stim)
    reps = [k for k in segs if k.startswith("repeat_")]
    reps.sort(key=lambda s: int(s.split("_")[1]))
    if repeat_order is not None:
        reps = [reps[i] for i in repeat_order]
    Pxx_l, Pxy_l, lags, excluded = [], [], [], []
    search = int(round(LAG_SEARCH_S * fs))
    for r in reps:
        a, b = segs[r]
        t_seg, z_seg = t[a:b], z[a:b]
        x = to_sensor_grid(chirp, t_seg, t_seg[0])
        lg = match_lag(z_seg, x, fs)
        lg = Lag(**{**asdict(lg), "repeat": r})
        if abs(lg.samples) >= search or lg.z_score < MIN_REPEAT_Z:
            excluded.append({"repeat": r, "reason": f"z={lg.z_score:.2f} lag={lg.samples}"})
            continue
        lags.append(lg)
        z0, x0 = max(0, lg.samples), max(0, -lg.samples)
        n = min(len(z_seg) - z0, len(x) - x0)
        zz = _bandpass(z_seg[z0:z0 + n], fs)
        xx = _bandpass(x[x0:x0 + n], fs)
        f_grid, pxx = _welch(xx, fs)
        _, pxy = _csd(xx, zz, fs)
        Pxx_l.append(pxx)
        Pxy_l.append(pxy)
    if len(lags) < MIN_USABLE_REPEATS:
        raise TooFewRepeats(f"{len(lags)} usable repeats; need {MIN_USABLE_REPEATS}")
    Pxx = np.mean(Pxx_l, axis=0)
    Pxy = np.mean(Pxy_l, axis=0)
    # coherence from averaged spectra; Pyy averaged too
    Pyy_l = []
    for r, lg in zip([lg.repeat for lg in lags], lags):
        a, b = segs[r]
        z_seg = z[a:b]
        x = to_sensor_grid(chirp, t[a:b], t[a])
        z0, x0 = max(0, lg.samples), max(0, -lg.samples)
        n = min(len(z_seg) - z0, len(x) - x0)
        _, pyy = _welch(_bandpass(z_seg[z0:z0 + n], fs), fs)
        Pyy_l.append(pyy)
    Pyy = np.mean(Pyy_l, axis=0)
    H = Pxy / np.maximum(Pxx, 1e-30)
    C = np.abs(Pxy) ** 2 / np.maximum(Pxx * Pyy, 1e-30)
    return FrozenH(f_grid, H, C, Pnn, lags, excluded, cal_dir)


CALIBRATION_SILENT = "calibration_silent"


def lambda_of(Pnn: np.ndarray, Pxx_speech: np.ndarray,
              numerator_source: str = CALIBRATION_SILENT) -> np.ndarray:
    """lambda(f) = Pnn / Pxx_speech. The numerator must be the calibration silent segment.

    A speech or silent speech run as the numerator source is refused (Req 4.7).
    """
    if numerator_source != CALIBRATION_SILENT:
        raise ValueError(f"lambda numerator must be the calibration silent segment, got "
                         f"{numerator_source!r}; silent speech runs never supply it")
    return np.asarray(Pnn, dtype=float) / np.maximum(np.asarray(Pxx_speech, dtype=float), 1e-30)


def _stft(x, fs):
    return signal.stft(x, fs, window=WINDOW, nperseg=NPERSEG, noverlap=NOVERLAP,
                       boundary="zeros", padded=True)


def _istft(Z, fs):
    _, x = signal.istft(Z, fs, window=WINDOW, nperseg=NPERSEG, noverlap=NOVERLAP,
                        boundary=True)
    return x


def apply_frozen_H(x: np.ndarray, fs: float, fh: FrozenH) -> np.ndarray:
    """y = H x, H interpolated onto the signal's rFFT grid (test helper and precheck use)."""
    x = _bandpass(np.asarray(x, dtype=float), fs)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / fs)
    Hr = np.interp(f, fh.f, fh.H.real) + 1j * np.interp(f, fh.f, fh.H.imag)
    return np.fft.irfft(X * Hr, n=len(x))


def wiener_z(y: np.ndarray, fs: float, fh: FrozenH, lam: np.ndarray,
             gate: float = GATE) -> np.ndarray:
    """Coherence-gated Wiener inverse on z, in BAND only, on H's 1 Hz grid via STFT."""
    y = _bandpass(np.asarray(y, dtype=float), fs)
    f, _, Z = _stft(y, fs)
    H = np.interp(f, fh.f, fh.H.real) + 1j * np.interp(f, fh.f, fh.H.imag)
    C = np.interp(f, fh.f, fh.C)
    lamf = np.interp(f, fh.f, lam)
    keep = (f >= BAND[0]) & (f <= BAND[1]) & (C >= gate)
    G = np.where(keep, np.conj(H) / (np.abs(H) ** 2 + lamf), 0.0)
    Xhat = Z * G[:, None]
    return _istft(Xhat, fs)


def fixed_lag_samples(fh: FrozenH, marks: dict) -> int:
    """play_start marker plus the median calibration repeat lag; uses no speech information."""
    med = int(np.median([lg.samples for lg in fh.lags])) if fh.lags else 0
    return int(marks.get("play_start", 0)) + med


def reconstruct_wiener(t: np.ndarray, xyz: np.ndarray, played_ref: np.ndarray, fh: FrozenH,
                       p, marks: dict) -> tuple[dict, list, float]:
    """z and z_fixedlag by the Wiener inverse; x, y, pc1, z_prev by the previous reconstruction.

    `played_ref` is the Played_WAV for this capture (sentence A's for silent runs) at OUT_SR.
    Returns (candidates, [matched Lag], sensor fs). z uses the matched-filter lag; z_fixedlag uses
    the saved marker plus the median calibration lag (exploratory only).
    """
    from vibrations import reconstruct as R
    t = np.asarray(t, dtype=float)
    xyz = np.asarray(xyz, dtype=float)
    fs = _measured_fs(t)
    prev, _ = R.reconstruct(t, xyz, p)        # x, y, z (prev), pc1
    x_sensor = to_sensor_grid(played_ref, t, t[0])
    lg = match_lag(xyz[:, 2], x_sensor, fs)
    f_pxx, Pxx = _welch(x_sensor, fs)
    lam = lambda_of(np.interp(f_pxx, fh.f, fh.Pnn_silent), Pxx)
    cands = {"x": prev["x"], "y": prev["y"], "pc1": prev["pc1"], "z_prev": prev["z"]}

    def wiener_candidate(lag):
        z0 = max(0, lag)
        zc = xyz[z0:, 2]
        xhat = wiener_z(zc, fs, fh, np.interp(fh.f, f_pxx, lam))
        rp = R.ReconParams(s_hz=p.s_hz, f_lo=p.f_lo, f_hi=p.f_hi, sweep_bandlimit=False,
                           speech_lo_hz=p.speech_lo_hz, speech_hi_hz=p.speech_hi_hz,
                           factor=p.factor)
        n = min(len(xhat), len(t) - z0)
        tt = t[z0:z0 + n]
        xh = xhat[:n]
        out, _ = R.reconstruct(tt, np.column_stack([np.zeros(n), np.zeros(n), xh]), rp)
        return out["z"]

    cands["z"] = wiener_candidate(lg.samples)
    cands["z_fixedlag"] = wiener_candidate(fixed_lag_samples(fh, marks) - int(marks.get("play_start", 0)))
    return cands, [lg], fs


def save_frozen_h(fh: FrozenH, path: str) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    np.savez(path, f=fh.f, H=fh.H, C=fh.C, Pnn_silent=fh.Pnn_silent,
             lags=json.dumps([asdict(lg) for lg in fh.lags]),
             excluded=json.dumps(fh.excluded), source_dir=fh.source_dir,
             welch=json.dumps({"window": WINDOW, "nperseg": NPERSEG, "noverlap": NOVERLAP,
                               "detrend": DETREND}))
    sha = sha256_file(path)
    return sha


def load_frozen_h(path: str) -> FrozenH:
    z = np.load(path, allow_pickle=False)
    lags = [Lag(**d) for d in json.loads(str(z["lags"]))]
    return FrozenH(z["f"], z["H"], z["C"], z["Pnn_silent"], lags,
                   json.loads(str(z["excluded"])), str(z["source_dir"]), sha256_file(path))
