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
