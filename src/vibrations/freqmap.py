"""Frequency mapping (spec phase0-feasibility): constant-Hz shift and, later, F arithmetic.

Software only: no hardware, no playback, no microphone.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.signal import hilbert


def freq_shift(x: np.ndarray, fs: float, s_hz: float) -> np.ndarray:
    """Single-sideband shift of every frequency by s_hz: y = Re{hilbert(x) * exp(j 2 pi s t)}.

    The inverse is freq_shift(y, fs, -s_hz). The round trip is exact (up to numerics) only
    for content that stays inside (0, fs/2) before and after the shift: content pushed
    above fs/2 or below 0 Hz is lost. A constant-Hz shift does not preserve harmonic
    ratios (f1 and 2 f1 become f1 + s and 2 f1 + s).
    """
    if not (math.isfinite(fs) and fs > 0):
        raise ValueError(f"fs must be finite and > 0, got {fs}")
    if not math.isfinite(s_hz):
        raise ValueError(f"s_hz must be finite, got {s_hz}")
    x = np.asarray(x, dtype=float)
    if x.ndim != 1:
        raise ValueError("x must be one-dimensional")
    t = np.arange(len(x)) / fs
    return np.real(hilbert(x) * np.exp(2j * np.pi * s_hz * t))
