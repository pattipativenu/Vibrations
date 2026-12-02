"""Software-only tests for vibrations.freqmap.freq_shift (Requirement 10). No hardware."""
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest
from scipy.signal import butter, sosfiltfilt

from vibrations import freqmap
from vibrations.freqmap import freq_shift

FS = 16000.0
SOURCE_A = Path(__file__).resolve().parents[1] / "runs/slice/source_A.wav"
# Tolerances chosen in this test (Requirement 10.2), on the middle 90% of the signal:
TOL_SYNTH = 1e-9      # integer-cycle sines: exact up to numerics
TOL_RECORDED = 1e-2   # band-limited `say` recording; filter skirts near 0 Hz cost ~2.5e-3
EDGE = 0.05


@pytest.fixture(autouse=True)
def no_hardware(monkeypatch):
    """Requirement 10.4: any subprocess (afplay, osascript, ...) fails the test."""
    def boom(*a, **k):
        raise AssertionError("freqmap tests must not start processes")
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)


def sines(freqs, amps=None, dur=2.0, fs=FS):
    t = np.arange(int(fs * dur)) / fs
    amps = amps or [1.0] * len(freqs)
    return sum(a * np.sin(2 * np.pi * f * t) for f, a in zip(freqs, amps))


def peaks(x, fs, k):
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1 / fs)
    idx = []
    for i in np.argsort(spec)[::-1]:
        if all(abs(f[i] - f[j]) > 5 for j in idx):
            idx.append(i)
        if len(idx) == k:
            break
    return sorted(f[i] for i in idx)


def rel_err_mid(y, x):
    e = int(EDGE * len(x))
    m = slice(e, len(x) - e)
    return np.sqrt(np.mean((y[m] - x[m]) ** 2)) / np.sqrt(np.mean(x[m] ** 2))


@pytest.mark.parametrize("f0,s", [(100.0, 37.0), (100.0, -40.0), (1000.0, 250.0),
                                  (3000.0, -1200.0), (50.0, 0.0)])
def test_peak_moves_by_s(f0, s):
    y = freq_shift(sines([f0]), FS, s)
    assert abs(peaks(y, FS, 1)[0] - (f0 + s)) <= 0.5 + 1e-9


@pytest.mark.parametrize("s", [50.0, 300.0, -50.0, -60.0, 1000.0])
def test_round_trip_synthetic(s):
    x = sines([100.0, 200.0, 1500.0], [1.0, 0.5, 0.25])
    y = freq_shift(freq_shift(x, FS, s), FS, -s)
    assert rel_err_mid(y, x) < TOL_SYNTH


@pytest.mark.skipif(not SOURCE_A.exists(), reason="runs/slice/source_A.wav not present")
@pytest.mark.parametrize("s", [50.0, 300.0, -50.0, -300.0])
def test_round_trip_recorded_source_a(s):
    import soundfile as sf
    x, fs = sf.read(str(SOURCE_A))
    lo = max(20.0, -s + 100.0)                 # keep content above 0 Hz after a down-shift
    hi = min(7000.0, fs / 2 - max(s, 0.0) - 200.0)   # and below fs/2 after an up-shift
    xb = sosfiltfilt(butter(8, [lo, hi], btype="band", fs=fs, output="sos"), x)
    y = freq_shift(freq_shift(xb, fs, s), fs, -s)
    assert rel_err_mid(y, xb) < TOL_RECORDED


def test_content_pushed_below_zero_is_lost():
    """Documents the limit in Requirement 10.2: the round trip needs content in (0, fs/2)."""
    x = sines([30.0])
    y = freq_shift(freq_shift(x, FS, -100.0), FS, 100.0)
    assert rel_err_mid(y, x) > 0.5


def test_two_to_one_ratio_is_broken():
    f1, s = 100.0, 50.0
    y = freq_shift(sines([f1, 2 * f1]), FS, s)
    lo, hi = peaks(y, FS, 2)
    assert abs(lo - (f1 + s)) <= 0.5 and abs(hi - (2 * f1 + s)) <= 0.5
    assert abs(hi / lo - 2.0) > 0.3


def test_zero_shift_is_identity():
    x = sines([440.0])
    assert rel_err_mid(freq_shift(x, FS, 0.0), x) < TOL_SYNTH


@pytest.mark.parametrize("fs,s", [(0.0, 1.0), (-1.0, 1.0), (float("nan"), 1.0),
                                  (FS, float("inf")), (FS, float("nan"))])
def test_invalid_inputs_raise(fs, s):
    with pytest.raises(ValueError):
        freq_shift(np.zeros(16), fs, s)


def test_freqmap_source_has_no_hardware_calls():
    src = Path(freqmap.__file__).read_text()
    for word in ("afplay", "macimu", "subprocess", "osascript"):
        assert word not in src


# ---------------------------------------------------------------------------
# Task 6: min_slowdown, band_shift, per_axis (Requirements 7.5, 8, 9)
# ---------------------------------------------------------------------------
import math  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from vibrations.freqmap import (FIXED_FACTOR, NO_BAND, BandTooNarrow,  # noqa: E402
                                FactorNotApproved, InvalidBand, InvalidFactor, band_shift,
                                min_slowdown, per_axis, require_factor_approval)

BAD_F = [0, 0.0, -1, -40.0, math.inf, -math.inf, math.nan]
BAD_BANDS = [(3000.0, 300.0), (300.0, 300.0), (0.0, 3000.0), (-300.0, 3000.0),
             (300.0, 0.0), (math.nan, 3000.0), (300.0, math.inf)]


@pytest.mark.parametrize("W,lo,hi,expected", [
    (67.5, 300.0, 3000.0, 40.0), (100.0, 300.0, 3000.0, 27.0), (130.0, 300.0, 3000.0, 2700 / 130),
    (50.0, 100.0, 600.0, 10.0)])
def test_min_slowdown_exact(W, lo, hi, expected):
    assert min_slowdown(W, lo, hi) == pytest.approx(expected, rel=1e-12)


def test_min_slowdown_uses_speech_band_parameters():
    assert min_slowdown(100.0) == pytest.approx(27.0)
    assert min_slowdown(100.0, 200.0, 4200.0) == pytest.approx(40.0)


@pytest.mark.parametrize("W", [0.0, -10.0, math.nan, math.inf])
def test_min_slowdown_rejects_bad_width(W):
    with pytest.raises(ValueError):
        min_slowdown(W)


@pytest.mark.parametrize("lo,hi", BAD_BANDS)
def test_min_slowdown_rejects_bad_speech_band(lo, hi):
    with pytest.raises(InvalidBand):
        min_slowdown(100.0, lo, hi)


def test_band_shift_center_and_low_exact():
    # z band of the 0.9 run: 50-180 Hz
    assert band_shift(50.0, 180.0, 40.0, "center") == pytest.approx(115.0 - 41.25)
    assert band_shift(50.0, 180.0, 40.0, "low") == pytest.approx(50.0 - 7.5)


@pytest.mark.parametrize("mode", ["center", "low"])
@pytest.mark.parametrize("f_lo,f_hi,F", [(50.0, 180.0, 40.0), (100.0, 180.0, 40.0),
                                         (60.0, 150.0, 30.0), (100.0, 167.5, 40.0)])
def test_shifted_band_lies_inside(f_lo, f_hi, F, mode):
    s = band_shift(f_lo, f_hi, F, mode)
    assert 300 / F + s >= f_lo - 1e-9 and 3000 / F + s <= f_hi + 1e-9


def test_band_too_narrow_reports_f_min():
    with pytest.raises(BandTooNarrow) as e:
        band_shift(60.0, 120.0, 40.0)        # slowed width 67.5 > 60
    assert e.value.f_min == pytest.approx(45.0) and "45" in str(e.value)


def test_single_point_band_is_too_narrow_with_infinite_f_min():
    with pytest.raises(BandTooNarrow) as e:
        band_shift(150.0, 150.0, 40.0)
    assert math.isinf(e.value.f_min)


@pytest.mark.parametrize("F", BAD_F)
def test_band_shift_rejects_bad_factor(F):
    with pytest.raises(InvalidFactor):
        band_shift(50.0, 180.0, F)


@pytest.mark.parametrize("lo,hi", BAD_BANDS)
def test_band_shift_rejects_bad_speech_band(lo, hi):
    with pytest.raises(InvalidBand):
        band_shift(50.0, 180.0, 40.0, speech_lo=lo, speech_hi=hi)


def test_validation_order_factor_before_band_before_width():
    with pytest.raises(InvalidFactor):        # bad F and bad band and too-narrow band
        band_shift(100.0, 100.0, 0.0, speech_lo=3000.0, speech_hi=300.0)
    with pytest.raises(InvalidBand):          # good F, bad band, too-narrow band
        band_shift(100.0, 100.0, 40.0, speech_lo=3000.0, speech_hi=300.0)


def test_per_axis_partial_axes():
    bands = {"x": None, "y": SimpleNamespace(f_lo=60.0, f_hi=150.0),
             "z": SimpleNamespace(f_lo=50.0, f_hi=180.0)}
    r = per_axis(bands)
    assert r["x"] == NO_BAND
    assert r["y"]["f_min"] == pytest.approx(30.0) and r["y"]["s_center"] == pytest.approx(63.75)
    assert r["z"]["f_min"] == pytest.approx(2700 / 130) and r["z"]["F"] == FIXED_FACTOR
    assert set(r) == {"x", "y", "z"}


def test_per_axis_too_narrow_axis_gets_note_not_shift():
    r = per_axis({"x": SimpleNamespace(f_lo=60.0, f_hi=120.0)})
    assert r["x"]["s_center"] is None and r["x"]["s_low"] is None
    assert "F_min = 45" in r["x"]["note"]


def test_per_axis_empty_computes_nothing():
    assert per_axis({"x": None, "y": None, "z": None}) == {"x": NO_BAND, "y": NO_BAND,
                                                           "z": NO_BAND}


def test_other_factor_needs_approval():
    assert require_factor_approval(40.0) == 40.0
    with pytest.raises(FactorNotApproved):
        require_factor_approval(20.77)
    assert require_factor_approval(20.77, user_approved=True) == 20.77
    with pytest.raises(InvalidFactor):
        require_factor_approval(0.0, user_approved=True)
