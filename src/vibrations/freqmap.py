"""Frequency mapping (spec phase0-feasibility): constant-Hz shift and, later, F arithmetic.

Software only: no hardware, no playback, no microphone.
"""
from __future__ import annotations

import math
import numbers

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


# ---------------------------------------------------------------------------
# Task 6: minimum slowdown factor and band shift (Requirements 7.5, 8, 9)
# ---------------------------------------------------------------------------
FIXED_FACTOR = 40.0                      # .kiro/steering/tech.md; ask before changing
DEFAULT_SPEECH_BAND = (300.0, 3000.0)    # PROPOSAL, not a fact
NO_BAND = "no band"


class InvalidFactor(ValueError):
    """F is not finite or F <= 0."""


class InvalidBand(ValueError):
    """Speech band edges are not positive or speech_lo >= speech_hi."""


class BandTooNarrow(ValueError):
    """The slowed speech band is wider than the responding band."""

    def __init__(self, F: float, f_min: float, width: float, slowed_width: float):
        self.F, self.f_min = F, f_min
        super().__init__(f"slowed speech band {slowed_width:g} Hz wide at F = {F:g} does not "
                         f"fit in a {width:g} Hz band; needs F >= F_min = {f_min:.4g}")


class FactorNotApproved(PermissionError):
    """A factor other than FIXED_FACTOR was to be used without user approval."""


def _check_factor(F: float) -> None:
    if not (isinstance(F, numbers.Real) and math.isfinite(F) and F > 0):
        raise InvalidFactor(f"factor F must be finite and > 0, got {F!r}")


def _check_speech_band(speech_lo: float, speech_hi: float) -> None:
    ok = all(isinstance(v, numbers.Real) and math.isfinite(v) for v in (speech_lo, speech_hi))
    if not ok or speech_lo <= 0 or speech_hi <= 0 or speech_lo >= speech_hi:
        raise InvalidBand(f"speech band must satisfy 0 < speech_lo < speech_hi, "
                          f"got [{speech_lo!r}, {speech_hi!r}]")


def min_slowdown(W_hz: float, speech_lo: float = DEFAULT_SPEECH_BAND[0],
                 speech_hi: float = DEFAULT_SPEECH_BAND[1]) -> float:
    """F_min = (speech_hi - speech_lo) / W_hz. A lower bound only, never a recommendation.

    Raises ValueError if W_hz <= 0 (or not finite), InvalidBand for an invalid speech band.
    """
    _check_speech_band(speech_lo, speech_hi)
    if not (isinstance(W_hz, numbers.Real) and math.isfinite(W_hz) and W_hz > 0):
        raise ValueError(f"band width W must be finite and > 0, got {W_hz!r}")
    return (speech_hi - speech_lo) / W_hz


def band_shift(f_lo: float, f_hi: float, F: float, mode: str = "center",
               speech_lo: float = DEFAULT_SPEECH_BAND[0],
               speech_hi: float = DEFAULT_SPEECH_BAND[1]) -> float:
    """Offset s in Hz so [speech_lo/F, speech_hi/F] + s lies inside [f_lo, f_hi].

    Validation first (Requirement 9.7): InvalidFactor, then InvalidBand. Then
    BandTooNarrow(F, F_min) when the slowed band is wider than f_hi - f_lo.
    """
    _check_factor(F)
    _check_speech_band(speech_lo, speech_hi)
    if mode not in ("center", "low"):
        raise ValueError(f"mode must be 'center' or 'low', got {mode!r}")
    width = f_hi - f_lo
    slowed = (speech_hi - speech_lo) / F
    if slowed > width:
        f_min = min_slowdown(width, speech_lo, speech_hi) if width > 0 else math.inf
        raise BandTooNarrow(F, f_min, width, slowed)
    if mode == "low":
        s = f_lo - speech_lo / F
    else:
        s = (f_lo + f_hi) / 2 - (speech_lo + speech_hi) / (2 * F)
    eps = 1e-9 * max(1.0, abs(f_hi))
    assert speech_lo / F + s >= f_lo - eps and speech_hi / F + s <= f_hi + eps
    return s


def require_factor_approval(F: float, user_approved: bool = False) -> float:
    """Requirement 8.4: any F other than FIXED_FACTOR needs explicit user approval to be used."""
    _check_factor(F)
    if F != FIXED_FACTOR and not user_approved:
        raise FactorNotApproved(f"F = {F:g} differs from the fixed {FIXED_FACTOR:g}x constant; "
                                "it needs explicit user approval before use")
    return F


def per_axis(bands: dict, F: float = FIXED_FACTOR, speech_lo: float = DEFAULT_SPEECH_BAND[0],
             speech_hi: float = DEFAULT_SPEECH_BAND[1]) -> dict:
    """Requirement 7.5: F_min and shift per axis with a band; NO_BAND otherwise.

    bands: {axis: object with f_lo, f_hi, or None}. Nothing is substituted for a missing
    axis. Returns {axis: NO_BAND | dict(W, f_min, F, s_center, s_low, note)}.
    """
    _check_factor(F)
    _check_speech_band(speech_lo, speech_hi)
    out: dict = {}
    for ax, b in bands.items():
        if b is None:
            out[ax] = NO_BAND
            continue
        W = b.f_hi - b.f_lo
        row = {"f_lo": b.f_lo, "f_hi": b.f_hi, "W": W, "F": F,
               "f_min": min_slowdown(W, speech_lo, speech_hi) if W > 0 else math.inf,
               "s_center": None, "s_low": None, "note": None}
        try:
            row["s_center"] = band_shift(b.f_lo, b.f_hi, F, "center", speech_lo, speech_hi)
            row["s_low"] = band_shift(b.f_lo, b.f_hi, F, "low", speech_lo, speech_hi)
        except BandTooNarrow as e:
            row["note"] = str(e)
        out[ax] = row
    return out
