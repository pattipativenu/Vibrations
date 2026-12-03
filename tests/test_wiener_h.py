"""Task 2.1 (wiener-inverse-run): alignment and frozen transfer function. No hardware."""
import json
import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from hypothesis import given, settings
from hypothesis import strategies as st

from vibrations import runs as RN
from vibrations import wiener as W

FS = 805.0
SR = 16000


def mag_H(f):
    """Magnitude-only known transfer function, non-flat over the band, zero phase."""
    return (1.0 + 0.8 * np.exp(-((f - 100.0) ** 2) / (2 * 8.0 ** 2))
            - 0.5 * np.exp(-((f - 125.0) ** 2) / (2 * 6.0 ** 2)))


def apply_H(x, fs, Hf):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / fs)
    return np.fft.irfft(X * Hf(f), n=len(x))


def make_chirp16(dur_s=6.0, f0=78.0, f1=152.0, peak=0.9):
    from scipy.signal import chirp
    t = np.arange(int(SR * dur_s)) / SR
    x = peak * chirp(t, f0, dur_s, f1, method="linear")
    r = int(0.5 * SR)
    ramp = np.linspace(0, 1, r)
    x[:r] *= ramp
    x[-r:] *= ramp[::-1]
    return x.astype(np.float32)


def make_cal_dir(tmp_path, n_repeats=5, dur_s=6.0, silent_s=21.0, noise=2e-5,
                 Hf=mag_H, lags=None, seed=0, kind="calibration", bad_repeat=None):
    rng = np.random.default_rng(seed)
    d = tmp_path / "cal"
    d.mkdir(parents=True, exist_ok=True)
    chirp = make_chirp16(dur_s)
    wav = d / "chirp.wav"
    sf.write(wav, chirp, SR, subtype="FLOAT")
    lags = lags if lags is not None else [7, 11, 5, 9, 13][:n_repeats]
    fs = FS
    lead = int(2.0 * fs)
    zblocks, segs, idx = [], {}, 0

    def noise_block(n):
        return noise * rng.standard_normal(n)

    # silent segment
    nsil = int(silent_s * fs)
    zblocks.append(-1.0 + noise_block(nsil))
    segs["silent"] = [idx, idx + nsil]
    idx += nsil
    # chirp on the sensor grid (band-limited), once; reused per repeat
    t_rep = np.arange(int(dur_s * fs)) / fs
    x_sensor = W.to_sensor_grid(chirp, t_rep, 0.0)
    for r in range(n_repeats):
        zblocks.append(-1.0 + noise_block(lead))      # lead
        idx += lead
        seg_start = idx
        y = apply_H(x_sensor, fs, Hf)
        if bad_repeat is not None and r == bad_repeat:
            y = noise * 50 * rng.standard_normal(len(x_sensor))   # no coherent signal
        lag = lags[r]
        block = -1.0 + noise_block(len(x_sensor) + lag)
        block[lag:lag + len(y)] += y
        zblocks.append(block)
        idx += len(block)
        segs[f"repeat_{r + 1}"] = [seg_start, idx]
        tail = int(1.0 * fs)
        zblocks.append(-1.0 + noise_block(tail))
        idx += tail
    z = np.concatenate(zblocks)
    t = 1000.0 + np.arange(len(z)) / fs
    arr = np.column_stack([t, np.zeros_like(z), np.zeros_like(z), z])
    with open(d / "sensor.csv", "w") as f:
        f.write("t_s,x_g,y_g,z_g\n")
        for row in arr:
            f.write(f"{row[0]:.9f},{row[1]:.8f},{row[2]:.8f},{row[3]:.8f}\n")
    json.dump({"kind": kind, "status": "complete", "status_reason": None,
               "stimulus": {"path": str(wav), "f0": 78.0, "f1": 152.0, "dur_s": dur_s, "peak": 0.9},
               "segments": segs, "sensor": {"csv": "sensor.csv"},
               "run_variables": {"surface": "bed", "volume": 100, "peak": 0.9}},
              open(d / "manifest.json", "w"))
    return str(d), lags


def test_to_sensor_grid_lands_on_grid():
    chirp = make_chirp16(4.0)
    t = np.arange(int(4.0 * FS)) / FS
    x = W.to_sensor_grid(chirp, t, 0.0)
    assert len(x) == len(t)
    # band-limited: energy concentrated in 78-152 Hz
    X = np.abs(np.fft.rfft(x)); f = np.fft.rfftfreq(len(x), 1 / FS)
    inb = X[(f >= 78) & (f <= 152)].sum()
    assert inb / X.sum() > 0.9


def test_match_lag_recovers_integer_delay():
    rng = np.random.default_rng(1)
    x = W.to_sensor_grid(make_chirp16(5.0), np.arange(int(5 * FS)) / FS, 0.0)
    for lag in (0, 23, 137):
        y = np.zeros(len(x) + lag)
        y[lag:lag + len(x)] = x
        y += 1e-4 * rng.standard_normal(len(y))
        m = W.match_lag(y, x, FS)
        assert m.samples == lag
        assert m.corr_abs > 0.9 and m.z_score > 5


def test_match_lag_sign_flip():
    x = W.to_sensor_grid(make_chirp16(5.0), np.arange(int(5 * FS)) / FS, 0.0)
    y = -x.copy()
    m = W.match_lag(y, x, FS)
    assert m.samples == 0 and m.corr_signed < 0 and m.corr_abs > 0.9


def test_match_lag_noise_low_zscore():
    rng = np.random.default_rng(2)
    x = W.to_sensor_grid(make_chirp16(5.0), np.arange(int(5 * FS)) / FS, 0.0)
    y = rng.standard_normal(len(x))
    m = W.match_lag(y, x, FS)
    assert m.z_score < W.MIN_REPEAT_Z      # noise falls below the usable-repeat gate


def test_estimate_frozen_h_recovers_magnitude(tmp_path):
    d, lags = make_cal_dir(tmp_path)
    fh = W.estimate_frozen_h(d)
    band = (fh.f >= 85) & (fh.f <= 120) & (fh.C >= 0.9)
    assert band.sum() >= 10
    err_db = 20 * np.log10(np.abs(fh.H[band]) / mag_H(fh.f[band]))
    assert np.max(np.abs(err_db)) < 0.5
    assert np.max(np.abs(np.angle(fh.H[band]))) < np.deg2rad(5)
    assert [lg.samples for lg in fh.lags] == lags


def test_estimate_frozen_h_averages_spectra_not_timeseries(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=3)
    fh1 = W.estimate_frozen_h(d)
    fh2 = W.estimate_frozen_h(d, repeat_order=[4, 3, 2, 1, 0])
    assert np.allclose(fh1.H, fh2.H) and np.allclose(fh1.C, fh2.C)


def test_estimate_frozen_h_refuses_non_calibration(tmp_path):
    d, _ = make_cal_dir(tmp_path, kind="real")
    with pytest.raises(ValueError):
        W.estimate_frozen_h(d)


def test_estimate_frozen_h_excludes_bad_repeat(tmp_path):
    d, _ = make_cal_dir(tmp_path, bad_repeat=2, seed=4)
    fh = W.estimate_frozen_h(d)
    assert any(ex["repeat"] == "repeat_3" for ex in fh.excluded)
    assert len(fh.lags) == 4


def test_estimate_frozen_h_needs_three_usable(tmp_path):
    d, _ = make_cal_dir(tmp_path, n_repeats=3, lags=[7, 11, 5])
    # wreck two of three
    import csv
    arr = np.loadtxt(os.path.join(d, "sensor.csv"), delimiter=",", skiprows=1)
    m = json.load(open(os.path.join(d, "manifest.json")))
    rng = np.random.default_rng(9)
    for r in ("repeat_1", "repeat_2"):
        a, b = m["segments"][r]
        arr[a:b, 3] = -1.0 + 1e-3 * rng.standard_normal(b - a)
    with open(os.path.join(d, "sensor.csv"), "w") as f:
        f.write("t_s,x_g,y_g,z_g\n")
        for row in arr:
            f.write(f"{row[0]:.9f},{row[1]:.8f},{row[2]:.8f},{row[3]:.8f}\n")
    with pytest.raises(W.TooFewRepeats):
        W.estimate_frozen_h(d)


def test_frozen_h_save_load_roundtrip(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=5)
    fh = W.estimate_frozen_h(d)
    out = tmp_path / "frozen_h.npz"
    sha = W.save_frozen_h(fh, str(out))
    fh2 = W.load_frozen_h(str(out))
    assert np.allclose(fh.H, fh2.H) and fh2.sha256 == sha
    assert W.sha256_file(str(out)) == sha


# Property 1: Calibration recovers a known H. Validates: Requirements 2.1, 2.5
@settings(max_examples=12, deadline=None)
@given(seed=st.integers(0, 10_000), bump=st.floats(0.3, 1.2))
def test_property1_recovers_known_H(tmp_path_factory, seed, bump):
    tp = tmp_path_factory.mktemp("p1")
    Hf = lambda f: 1.0 + bump * np.exp(-((f - 100.0) ** 2) / (2 * 9.0 ** 2))
    d, _ = make_cal_dir(tp, Hf=Hf, seed=seed)
    fh = W.estimate_frozen_h(d)
    band = (fh.f >= 90) & (fh.f <= 112) & (fh.C >= 0.9)
    if band.sum() < 5:
        return
    err_db = 20 * np.log10(np.abs(fh.H[band]) / Hf(fh.f[band]))
    assert np.max(np.abs(err_db)) < 0.7


# Property 4: Speech lag never reaches H. Validates: Requirements 2.1, 2.3, 4.6
def test_property4_speech_lag_never_reaches_H(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=6)
    fh = W.estimate_frozen_h(d)
    # a speech capture and any speech lag must not change H
    before = fh.H.copy()
    _ = W.match_lag(np.random.default_rng(0).standard_normal(5000),
                    W.to_sensor_grid(make_chirp16(5.0), np.arange(int(5 * FS)) / FS, 0.0), FS)
    fh2 = W.estimate_frozen_h(d)
    assert np.allclose(before, fh2.H)
    # estimate_frozen_h rejects a non-calibration (speech) dir
    real, _ = make_cal_dir(tmp_path / "r2", kind="real")
    with pytest.raises(ValueError):
        W.estimate_frozen_h(real)
