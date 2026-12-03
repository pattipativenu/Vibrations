"""Exploratory magnitude-only equalization of z: candidate `z_mageq` (spec wiener-inverse-run,
Requirement 9, D9). Software only. Never enters the verdict, which uses the Wiener z only.

G(f) = min(H_ref / |H_s(f)|, 10) inside 81.25-148.75 Hz and 0 outside, where |H_s| is the centred
5-bin RMS of |Frozen_H| on its own grid and H_ref its maximum over the band. G is real, so the STFT
phase is unchanged. No coherence gate, no lambda, no H phase, no speech-run spectrum.
|Frozen_H| can be biased low where chirp repeats align poorly, which raises G there (up to the cap).

Band, STFT settings and the pre-filter come from wiener.py (imported, not edited), so they match z.
"""
from __future__ import annotations
import numpy as np
from vibrations import reconstruct as R
from vibrations import wiener as W

MAGEQ = {"name": "z_mageq", "smoothing_bins": 5,
         "smoothing": "centred RMS of |H| on the frozen-H grid (~5 Hz)",
         "reference": "max of smoothed |H| over the band", "cap_db": 20.0,
         "band_hz": [81.25, 148.75], "coherence_gate": None, "lambda": None,
         "phase": "unchanged", "alignment": "same matched-filter lag as z",
         "label": "exploratory, magnitude-only; not the pre-registered z"}
NAME = MAGEQ["name"]
LABEL = MAGEQ["label"]


def _cap() -> float:
    return 10.0 ** (MAGEQ["cap_db"] / 20.0)


def _in_band(f: np.ndarray) -> np.ndarray:
    lo, hi = MAGEQ["band_hz"]
    return (f >= lo) & (f <= hi)


def smoothed_mag(fh: W.FrozenH) -> np.ndarray:
    """Centred RMS of |H| over MAGEQ['smoothing_bins'] bins on the frozen-H grid."""
    n = int(MAGEQ["smoothing_bins"])
    p = np.abs(np.asarray(fh.H)) ** 2
    k = np.ones(n) / n
    return np.sqrt(np.convolve(p, k, mode="same"))


def mageq_gain(fh: W.FrozenH, f: np.ndarray) -> np.ndarray:
    """Real gain on frequencies f: 0 outside the band, between 1 and the cap inside."""
    f = np.asarray(f, dtype=float)
    fg = np.asarray(fh.f, dtype=float)
    hs_grid = smoothed_mag(fh)
    ref = float(np.max(hs_grid[_in_band(fg)]))     # H_ref: band maximum on the frozen-H grid
    hs = np.interp(f, fg, hs_grid)
    inb = _in_band(f)
    g = np.zeros(len(f))
    if not inb.any():
        return g
    cap = _cap()
    with np.errstate(divide="ignore", invalid="ignore"):
        raw = np.where(hs[inb] > 0, ref / hs[inb], np.inf) if ref > 0 else np.full(inb.sum(), np.inf)
    # floor at 0 dB: only matters for interpolated points between grid bins at the band edges
    g[inb] = np.clip(raw, 1.0, cap)
    return g


def gain_summary(fh: W.FrozenH) -> dict:
    """Report-only summary of G over the band on the frozen-H grid (for `freeze`)."""
    f = np.asarray(fh.f, dtype=float)
    inb = _in_band(f)
    g = mageq_gain(fh, f)[inb]
    db = 20.0 * np.log10(g)
    return {"min_db": float(db.min()), "max_db": float(db.max()),
            "n_bins": int(inb.sum()), "n_at_cap": int(np.sum(g >= _cap() - 1e-12)),
            "cap_db": MAGEQ["cap_db"]}


def mageq_z(y: np.ndarray, fs: float, fh: W.FrozenH) -> np.ndarray:
    """Same pre-filter and STFT as wiener_z; multiply by the real gain; same length as y."""
    yb = W._bandpass(np.asarray(y, dtype=float), fs)
    f, _, Z = W._stft(yb, fs)
    out = W._istft(Z * mageq_gain(fh, f)[:, None], fs)
    if len(out) < len(yb):
        out = np.concatenate([out, np.zeros(len(yb) - len(out))])
    return out[:len(yb)]


def reconstruct_mageq(t: np.ndarray, xyz: np.ndarray, fh: W.FrozenH, p: R.ReconParams,
                      lag_samples: int) -> np.ndarray:
    """Cut z at max(0, lag) like z, equalize, then the existing inverse shift and 40x speed-up."""
    t = np.asarray(t, dtype=float)
    xyz = np.asarray(xyz, dtype=float)
    fs = W._measured_fs(t)
    z0 = max(0, int(lag_samples))
    eq = mageq_z(xyz[z0:, 2], fs, fh)
    n = min(len(eq), len(t) - z0)
    rp = R.ReconParams(s_hz=p.s_hz, f_lo=p.f_lo, f_hi=p.f_hi, sweep_bandlimit=False,
                       speech_lo_hz=p.speech_lo_hz, speech_hi_hz=p.speech_hi_hz,
                       factor=p.factor)
    out, _ = R.reconstruct(t[z0:z0 + n], np.column_stack([np.zeros(n), np.zeros(n), eq[:n]]), rp)
    return out["z"]
