"""Sign-consistent Frozen_H and candidates (Amendment 10A, D10A).

H_sc uses the same usable calibration repeats and Welch/CSD procedure as wiener.estimate_frozen_h.
Only each repeat's alignment lag can change: within +-5 samples of its absolute matched-filter peak,
the lag with largest |corr| and the majority repeat sign is used. When all repeat signs agree this
is a no-op: H_sc, C and the saved lags equal Frozen_H's outputs.

`z_mageq_sc_despike` band-passes z, clips that signal to median +- 5*1.4826*MAD, and passes the
clipped signal as the reconstruction input. It is exploratory; confirmatory.py makes z_mageq_sc the
primary axis. This module imports, but does not edit, wiener.py or mageq.py.
"""
from __future__ import annotations
import json
import os
from dataclasses import asdict

import numpy as np
import soundfile as sf

from vibrations import mageq as M
from vibrations import reconstruct as R
from vibrations import wiener as W

SIGNCONS = {
    "window_samples": 5,
    "majority": "more common sign of the usable repeats' absolute-peak correlations",
    "tie": "sign of the usable repeat with the largest |corr|",
    "selection": "largest |corr| among lags within +-5 samples whose sign equals the majority sign",
    "fallback": "keep the absolute-peak lag and flag the repeat",
    "no_op": "H_sc equals Frozen_H when all signs agree",
}
DESPIKE = {
    "k": 5.0,
    "scale": 1.4826,
    "centre": "median",
    "spread": "MAD",
    "signal": "band-passed z (81.25-148.75 Hz) over the analysis window",
    "use": "the clipped band-passed z replaces z as the reconstruction input",
    "applies_to": "z_mageq_sc_despike only",
}
PRIMARY = "z_mageq_sc"
CANDIDATE_NAMES = ("z_mageq", PRIMARY, "z_mageq_sc_despike", "z_wiener_sc")
FROZEN_SC_NAME = "frozen_h_sc.npz"


def corr_at_lags(z: np.ndarray, x: np.ndarray, rate: float, lags) -> dict:
    """Signed locally normalized correlation at integer lags, matching wiener.match_lag.

    Positive lag means z is delayed relative to x. The same band-pass and minimum overlap are used.
    """
    zb = W._bandpass(np.asarray(z, dtype=float), rate)
    xb = W._bandpass(np.asarray(x, dtype=float), rate)
    out = {}
    for lag in lags:
        lag = int(lag)
        z0, x0 = max(0, lag), max(0, -lag)
        n = min(len(zb) - z0, len(xb) - x0)
        if n < 1000:
            out[lag] = float("nan")
            continue
        zz, xx = zb[z0:z0 + n], xb[x0:x0 + n]
        den = np.linalg.norm(zz) * np.linalg.norm(xx)
        out[lag] = float(np.dot(zz, xx) / den) if den else float("nan")
    return out


def choose_lags(peaks: dict, curves: dict, search: int) -> dict:
    """Apply Amendment 10A's majority-sign, +-5-sample selection rule.

    peaks maps repeat -> {samples, corr}; curves maps repeat -> {lag: signed correlation}. The
    chosen lag falls back to the absolute peak and is flagged when no majority-sign candidate exists
    or the selected candidate is at the lag-search edge.
    """
    signs = {r: 1 if p["corr"] > 0 else -1 for r, p in peaks.items()}
    npos = sum(s > 0 for s in signs.values())
    nneg = len(signs) - npos
    if npos == nneg:
        best = max(peaks, key=lambda r: abs(peaks[r]["corr"]))
        majority = signs[best]
    else:
        majority = 1 if npos > nneg else -1
    chosen, chosen_corr, changed, flagged = {}, {}, {}, {}
    for r, p in peaks.items():
        abs_lag = int(p["samples"])
        eligible = [(int(l), float(c)) for l, c in curves[r].items()
                    if np.isfinite(c) and np.sign(c) == majority]
        if not eligible:
            chosen[r], chosen_corr[r] = abs_lag, float(p["corr"])
            changed[r], flagged[r] = False, True
            continue
        lag, corr = max(eligible, key=lambda q: abs(q[1]))
        if abs(lag) >= search:
            chosen[r], chosen_corr[r] = abs_lag, float(p["corr"])
            changed[r], flagged[r] = False, True
            continue
        chosen[r], chosen_corr[r] = lag, corr
        changed[r], flagged[r] = lag != abs_lag, False
    return {"majority_sign": majority, "chosen": chosen, "chosen_corr": chosen_corr,
            "changed": changed, "flagged": flagged, "signs": signs}


def _calibration_data(cal_dir: str):
    m, arr = W._load_capture(cal_dir)
    t, z = arr[:, 0], arr[:, 3]
    fs = W._measured_fs(t)
    a, b = m["segments"]["silent"]
    if (t[b - 1] - t[a]) < W.MIN_SILENT_S:
        raise ValueError(f"calibration silent segment under {W.MIN_SILENT_S} s")
    stimulus = m["stimulus"]["path"]
    if not os.path.isabs(stimulus):
        stimulus = os.path.join(cal_dir, stimulus)
    chirp, _ = sf.read(stimulus)
    reps = sorted((k for k in m["segments"] if k.startswith("repeat_")),
                  key=lambda s: int(s.split("_")[1]))
    return m, t, z, fs, chirp, reps


def _spectra_at_lag(z_seg, x, lag, fs):
    z0, x0 = max(0, lag), max(0, -lag)
    n = min(len(z_seg) - z0, len(x) - x0)
    zz = W._bandpass(z_seg[z0:z0 + n], fs)
    xx = W._bandpass(x[x0:x0 + n], fs)
    f, pxx = W._welch(xx, fs)
    _, pxy = W._csd(xx, zz, fs)
    _, pyy = W._welch(zz, fs)
    return f, pxx, pxy, pyy


def estimate_frozen_h_sc(cal_dir: str) -> tuple[W.FrozenH, dict]:
    """Estimate H_sc, C_sc and report every absolute/chosen repeat lag.

    The averaging is spectra-only as in wiener.estimate_frozen_h. It deliberately calls no speech
    capture and never changes Frozen_H or frozen_h.npz.
    """
    m, t, z, fs, chirp, reps = _calibration_data(cal_dir)
    search = int(round(W.LAG_SEARCH_S * fs))
    peaks, curves, xs, usable, excluded = {}, {}, {}, [], []
    for r in reps:
        a, b = m["segments"][r]
        x = W.to_sensor_grid(chirp, t[a:b], t[a])
        lg = W.match_lag(z[a:b], x, fs)
        lg = W.Lag(**{**asdict(lg), "repeat": r})
        if abs(lg.samples) >= search or lg.z_score < W.MIN_REPEAT_Z:
            excluded.append({"repeat": r, "reason": f"z={lg.z_score:.2f} lag={lg.samples}"})
            continue
        usable.append(r)
        peaks[r] = {"samples": lg.samples, "corr": lg.corr_signed, "lag": lg}
        lo = lg.samples - SIGNCONS["window_samples"]
        hi = lg.samples + SIGNCONS["window_samples"]
        curves[r] = corr_at_lags(z[a:b], x, fs, range(lo, hi + 1))
        xs[r] = x
    if len(usable) < W.MIN_USABLE_REPEATS:
        raise W.TooFewRepeats(f"{len(usable)} usable repeats; need {W.MIN_USABLE_REPEATS}")
    choice = choose_lags(peaks, curves, search)
    Pxx_l, Pxy_l, Pyy_l, lags, rows = [], [], [], [], []
    for r in usable:
        a, b = m["segments"][r]
        selected = choice["chosen"][r]
        f, pxx, pxy, pyy = _spectra_at_lag(z[a:b], xs[r], selected, fs)
        Pxx_l.append(pxx); Pxy_l.append(pxy); Pyy_l.append(pyy)
        old = peaks[r]["lag"]
        corr = choice["chosen_corr"][r]
        lg = W.Lag(selected, selected / fs * 1e3, corr, abs(corr), old.z_score,
                   old.width95_ms, old.envelope_lag_ms, r)
        lags.append(lg)
        rows.append({"repeat": r, "abs_peak_lag": old.samples, "abs_peak_corr": old.corr_signed,
                     "chosen_lag": selected, "chosen_corr": corr,
                     "changed": choice["changed"][r], "flagged": choice["flagged"][r]})
    Pxx = np.mean(Pxx_l, axis=0)
    Pxy = np.mean(Pxy_l, axis=0)
    Pyy = np.mean(Pyy_l, axis=0)
    H = Pxy / np.maximum(Pxx, 1e-30)
    C = np.abs(Pxy) ** 2 / np.maximum(Pxx * Pyy, 1e-30)
    a, b = m["segments"]["silent"]
    _, Pnn = W._welch(z[a:b] - z[a:b].mean(), fs)
    fh = W.FrozenH(f, H, C, Pnn, lags, excluded, cal_dir)
    band = (f >= W.BAND[0]) & (f <= W.BAND[1])
    report = {"majority_sign": choice["majority_sign"], "repeats": rows,
              "changed_count": sum(row["changed"] for row in rows),
              "share_C_ge_gate": {"n": int((C[band] >= W.GATE).sum()), "total": int(band.sum())},
              "excluded": excluded}
    return fh, report


def save_frozen_h_sc(fh: W.FrozenH, path: str) -> str:
    """Save H_sc once. Existing frozen_h_sc.npz is never overwritten."""
    if os.path.exists(path):
        raise FileExistsError(f"{path} already exists and is never overwritten")
    return W.save_frozen_h(fh, path)


def despike(zb: np.ndarray) -> tuple[np.ndarray, tuple[float, float]]:
    """Clip the band-passed analysis-window z to median +- k*1.4826*MAD."""
    x = np.asarray(zb, dtype=float)
    med = float(np.median(x))
    mad = float(np.median(np.abs(x - med)))
    half = DESPIKE["k"] * DESPIKE["scale"] * mad
    bounds = (med - half, med + half)
    return np.clip(x, *bounds), bounds


def reconstruct_mageq_sc_despike(t, xyz, fh_sc, p: R.ReconParams, lag_samples: int) -> np.ndarray:
    """The clipped band-passed z replaces z as the H_sc magnitude-equalizer input."""
    t, xyz = np.asarray(t, dtype=float), np.asarray(xyz, dtype=float)
    fs = W._measured_fs(t)
    clipped, _ = despike(W._bandpass(xyz[:, 2], fs))
    clipped_xyz = np.column_stack([np.zeros(len(t)), np.zeros(len(t)), clipped])
    return M.reconstruct_mageq(t, clipped_xyz, fh_sc, p, lag_samples)


def sc_candidates(t, xyz, played_ref, fh: W.FrozenH, fh_sc: W.FrozenH, p, marks):
    """Original and sign-consistent candidate family, all using the same matched-filter cut."""
    cands, lags, fs = W.reconstruct_wiener(t, xyz, played_ref, fh, p, marks)
    lag = lags[0].samples
    cands["z_mageq"] = M.reconstruct_mageq(t, xyz, fh, p, lag)
    cands[PRIMARY] = M.reconstruct_mageq(t, xyz, fh_sc, p, lag)
    cands["z_mageq_sc_despike"] = reconstruct_mageq_sc_despike(t, xyz, fh_sc, p, lag)
    sc_wiener, _, _ = W.reconstruct_wiener(t, xyz, played_ref, fh_sc, p, marks)
    cands["z_wiener_sc"] = sc_wiener["z"]
    return cands, lags, fs
