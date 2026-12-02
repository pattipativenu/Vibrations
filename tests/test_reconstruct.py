"""Tests for vibrations.reconstruct (loopback-pipeline task 2). No hardware."""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from hypothesis import given, settings
from hypothesis import strategies as st

from vibrations import reconstruct as R
from vibrations import source as S
from vibrations.runs import read_manifest

REPO = Path(__file__).resolve().parents[1]
A1 = REPO / "runs/slice/A1/sensor_raw.npy"
FS = 804.9
S_HZ = 73.75
PARAMS = R.ReconParams(s_hz=S_HZ, f_lo=50.0, f_hi=180.0)


def peak_hz(x, sr):
    X = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return np.fft.rfftfreq(len(x), 1 / sr)[np.argmax(X)], sr / len(x)


def simulated_capture(g_hz, dur_s=90.0, s_hz=S_HZ):
    """Clean simulated capture: slowed tone g -> Played_WAV -> sampled at 804.9 Hz on z."""
    t16 = np.arange(int(S.OUT_SR * dur_s)) / S.OUT_SR
    played = S.make_played(np.sin(2 * np.pi * g_hz * t16), s_hz, 7.5, 75.0)
    ts = 1000.0 + np.arange(int(FS * dur_s)) / FS
    z = -1.0 + 1e-3 * np.interp(ts - ts[0], t16, played)
    return ts, np.column_stack([np.zeros_like(ts), np.zeros_like(ts), z])


# --- Property 3: Shift and exact inverse. Validates: Requirements 3.5, 5.2, 5.3, 5.4 ----
@pytest.mark.parametrize("g", [10.0, 37.3, 60.0])
def test_p3_recon_peak_at_40g(g):
    t, xyz = simulated_capture(g)
    out, _ = R.reconstruct(t, xyz, PARAMS)
    f, b = peak_hz(out["z"], S.OUT_SR)
    assert abs(f - 40 * g) <= b
    assert b == pytest.approx(16000 / len(out["z"])) and b < 0.45


@pytest.mark.parametrize("d", [0.1, -0.1, 0.5, -0.5])
def test_p3_wrong_inverse_falls_outside_tolerance(d):
    g = 37.3
    t, xyz = simulated_capture(g)
    out, _ = R.reconstruct(t, xyz, R.ReconParams(s_hz=S_HZ + d, f_lo=50.0, f_hi=180.0))
    f, b = peak_hz(out["z"], S.OUT_SR)
    assert abs(f - 40 * g) > b
    assert abs((f - 40 * g) - (-40 * d)) <= b      # error is -40 d


def test_p3_sign_error_falls_outside_tolerance():
    g = 37.3
    t, xyz = simulated_capture(g)
    out, _ = R.reconstruct(t, xyz, R.ReconParams(s_hz=-S_HZ, f_lo=50.0, f_hi=180.0))
    f, b = peak_hz(out["z"], S.OUT_SR)
    assert abs(f - 40 * g) > 100 * b


def test_recon_length_is_sped_up_40x():
    t, xyz = simulated_capture(20.0, dur_s=10.0)
    out, fs = R.reconstruct(t, xyz, PARAMS)
    assert len(out["z"]) == int(len(t) / fs * 400)


def test_switch_off_skips_sweep_bandlimit():
    """Strong 20 Hz (outside 50-180 Hz) plus weak 100 Hz: the switch decides which survives."""
    ts = np.arange(int(FS * 20)) / FS
    z = np.sin(2 * np.pi * 20.0 * ts) + 0.1 * np.sin(2 * np.pi * 100.0 * ts)
    xyz = np.column_stack([np.zeros_like(ts), np.zeros_like(ts), z])
    on, _ = R.reconstruct(ts, xyz, R.ReconParams(0.0, 50.0, 180.0, True, 3.0, 190.0))
    off, _ = R.reconstruct(ts, xyz, R.ReconParams(0.0, 50.0, 180.0, False, 3.0, 190.0))
    f_on, b = peak_hz(on["z"], S.OUT_SR)
    f_off, _ = peak_hz(off["z"], S.OUT_SR)
    assert abs(f_on - 4000.0) <= b and abs(f_off - 800.0) <= b


def test_write_recon_lists_files_in_manifest(tmp_path):
    t, xyz = simulated_capture(20.0, dur_s=5.0)
    out, _ = R.reconstruct(t, xyz, PARAMS)
    paths = R.write_recon(str(tmp_path), "A1", out, PARAMS)
    m = read_manifest(str(tmp_path))
    assert set(paths) == set(R.CANDIDATES)
    for name, p in paths.items():
        e = m["recon"][f"A1_{name}"]
        assert (tmp_path / e["path"]).resolve() == Path(p).resolve()
        assert e["sha256"] == S.sha256_file(p)
        x, sr = sf.read(p)
        assert sr == 16000
    assert m["recon_params"]["sweep_bandlimit"] is True
    assert m["recon_params"]["speech_lo_hz"] == 7.5


# --- Property 8: Regression against slice.py. Validates: Requirements 5.6, 5.8, 5.9 -----
@pytest.mark.skipif(not A1.exists(), reason="runs/slice/A1/sensor_raw.npy not present")
def test_p8_matches_slice_reconstruct(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("slice_script", REPO / "scripts/slice.py")
    sl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sl)
    monkeypatch.setattr(sl, "RECON_DIR", str(tmp_path / "slice_recon"))
    arr = np.load(A1)
    res = json.load(open(REPO / "runs/slice/A1/result.json"))
    t0 = arr[0, 0] + 5.0
    w = arr[(arr[:, 0] >= t0) & (arr[:, 0] < t0 + res["playback_s"])]
    paths, _ = sl.reconstruct_to_wav(w, "reg")
    ours, _ = R.reconstruct(w[:, 0], w[:, 1:4], R.ReconParams(0.0, 50.0, 180.0, False, 3.0, 190.0))
    for name in R.CANDIDATES:
        theirs, sr = sf.read(paths[name])
        assert sr == 16000 and len(theirs) == len(ours[name])
        assert np.max(np.abs(theirs - ours[name])) <= 1e-6, name


# --- Property 4 (Recon_WAV part): No clipping. Validates: Requirements 5.5 -------------
@settings(max_examples=20, deadline=None)
@given(scale=st.floats(min_value=1e-9, max_value=10.0), seed=st.integers(0, 2**31 - 1),
       s=st.floats(min_value=-80.0, max_value=80.0), off=st.booleans())
def test_p4_recon_never_clips(scale, seed, s, off):
    rng = np.random.default_rng(seed)
    n = 4000
    t = 50.0 + np.cumsum(rng.uniform(0.9, 1.1, n)) / FS
    xyz = scale * rng.normal(size=(n, 3)) + np.array([0.0, 0.0, -1.0])
    out, _ = R.reconstruct(t, xyz, R.ReconParams(s, 50.0, 180.0, not off))
    for a in out.values():
        assert np.max(np.abs(a)) <= 0.9 + 1e-6
