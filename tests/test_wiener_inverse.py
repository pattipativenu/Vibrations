"""Task 3.1 (wiener-inverse-run): lambda, the inverse, the candidates. No hardware."""
import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vibrations import reconstruct as R
from vibrations import wiener as W

FS = 805.0
SR = 16000
BAND = W.BAND


def grid():
    f = np.arange(0, 403, 1.0)
    return f


def test_lambda_of_basic():
    f = grid()
    Pnn = np.full_like(f, 2.0)
    Pxx = np.full_like(f, 8.0)
    lam = W.lambda_of(Pnn, Pxx)
    assert np.allclose(lam, 0.25)


def test_lambda_numerator_must_be_calibration_silence(tmp_path):
    # a provenance guard: lambda numerator carries its source; a speech/silent source is refused
    f = grid()
    with pytest.raises(ValueError):
        W.lambda_of(np.full_like(f, 1.0), np.full_like(f, 1.0), numerator_source="A1")
    with pytest.raises(ValueError):
        W.lambda_of(np.full_like(f, 1.0), np.full_like(f, 1.0), numerator_source="silent1")
    # calibration silence is accepted
    W.lambda_of(np.full_like(f, 1.0), np.full_like(f, 1.0), numerator_source="calibration_silent")


def fake_frozen(Hval=2.0, Cval=1.0, band_only=True):
    f = grid()
    H = np.zeros(len(f), complex)
    C = np.zeros(len(f))
    m = (f >= BAND[0]) & (f <= BAND[1])
    H[m] = Hval
    C[m] = Cval if band_only else Cval
    if not band_only:
        H[:] = Hval
        C[:] = Cval
    Pnn = np.full(len(f), 1e-9)
    return W.FrozenH(f, H, C, Pnn, [], [], "cal")


def test_wiener_z_noiseless_recovers_input():
    fh = fake_frozen(Hval=2.0, Cval=1.0, band_only=False)
    t = np.arange(int(8 * FS)) / FS
    x = np.sin(2 * np.pi * 100 * t) + 0.5 * np.sin(2 * np.pi * 120 * t)
    y = W.apply_frozen_H(x, FS, fh)          # y = H x
    lam = np.full(len(fh.f), 1e-12)
    xhat = W.wiener_z(y, FS, fh, lam, gate=0.5)
    xb = W._bandpass(x, FS)
    e = int(0.1 * len(x))
    m = slice(e, len(x) - e)
    rel = np.sqrt(np.mean((xhat[m] - xb[m]) ** 2)) / np.sqrt(np.mean(xb[m] ** 2))
    assert rel < 1e-2


def test_wiener_z_gate_zeroes_low_coherence():
    fh = fake_frozen(Hval=2.0, Cval=0.3, band_only=False)   # coherence below the 0.5 gate
    t = np.arange(int(8 * FS)) / FS
    y = np.sin(2 * np.pi * 100 * t)
    lam = np.full(len(fh.f), 1e-9)
    xhat = W.wiener_z(y, FS, fh, lam, gate=0.5)
    assert np.max(np.abs(xhat)) < 1e-6       # every in-band bin gated out


def test_wiener_z_zero_outside_band():
    fh = fake_frozen(Hval=1.0, Cval=1.0)
    t = np.arange(int(8 * FS)) / FS
    y = np.sin(2 * np.pi * 40 * t)           # outside 81.25-148.75 Hz
    lam = np.full(len(fh.f), 1e-9)
    xhat = W.wiener_z(y, FS, fh, lam, gate=0.5)
    # in-band tone for comparison: recovered at a far larger level
    inb = W.wiener_z(np.sin(2 * np.pi * 110 * t), FS, fh, lam, gate=0.5)
    assert np.max(np.abs(xhat)) < 0.01 * np.max(np.abs(inb))


def test_fixed_lag_uses_no_speech_information():
    fh = fake_frozen()
    object.__setattr__(fh, "lags", [W.Lag(10, 0, 0, 0, 0, 0, 0, "repeat_1"),
                                    W.Lag(12, 0, 0, 0, 0, 0, 0, "repeat_2"),
                                    W.Lag(8, 0, 0, 0, 0, 0, 0, "repeat_3")])
    marks = {"play_start": 4000}
    a = W.fixed_lag_samples(fh, marks)
    b = W.fixed_lag_samples(fh, marks)
    assert a == b == 4000 + 10               # play_start + median([10,12,8])


def make_capture(dur_s=8.0, lag=20, noise=1e-5, seed=0):
    rng = np.random.default_rng(seed)
    t = 1000.0 + np.arange(int(dur_s * FS)) / FS
    chirp_like = np.sin(2 * np.pi * 110 * (t - t[0]))
    z = -1.0 + noise * rng.standard_normal(len(t))
    z[lag:lag + len(chirp_like) - lag] += 1e-3 * chirp_like[:len(chirp_like) - lag]
    return t, np.column_stack([np.zeros_like(t), np.zeros_like(t), z])


def test_reconstruct_wiener_candidates_and_peak(tmp_path):
    fh = fake_frozen(Hval=1.0, Cval=1.0)
    object.__setattr__(fh, "lags", [W.Lag(20, 0, 0, 0, 0, 0, 0, "repeat_1")] * 3)
    t, xyz = make_capture()
    played = np.sin(2 * np.pi * 110 * np.arange(int(8 * SR)) / SR).astype(np.float32)
    p = R.ReconParams(s_hz=73.75, f_lo=50.0, f_hi=180.0, speech_lo_hz=7.5, speech_hi_hz=75.0)
    cands, lags, fs = W.reconstruct_wiener(t, xyz, played, fh, p, marks={"play_start": 5})
    assert set(cands) >= {"x", "y", "z", "pc1", "z_fixedlag", "z_prev"}
    for a in cands.values():
        assert np.max(np.abs(a)) <= 0.9 + 1e-6


def test_write_recon_accepts_extra_candidates(tmp_path):
    cands = {c: 0.3 * np.sin(np.arange(1600) / 7.0) for c in
             ("x", "y", "z", "pc1", "z_fixedlag", "z_prev")}
    p = R.ReconParams(s_hz=73.75, f_lo=50.0, f_hi=180.0)
    paths = R.write_recon(str(tmp_path), "A1", cands, p)
    from vibrations.runs import read_manifest
    m = read_manifest(str(tmp_path))
    assert set(paths) == set(cands)
    assert "A1_z_fixedlag" in m["recon"] and "A1_z_prev" in m["recon"]


# Property 2: Noiseless inverse recovers the input. Validates: Requirements 4.1
@settings(max_examples=15, deadline=None)
@given(h=st.floats(0.5, 3.0), seed=st.integers(0, 9999))
def test_property2_noiseless_inverse(h, seed):
    fh = fake_frozen(Hval=h, Cval=1.0, band_only=False)
    rng = np.random.default_rng(seed)
    t = np.arange(int(8 * FS)) / FS
    x = sum(a * np.sin(2 * np.pi * fr * t)
            for fr, a in [(95, 1.0), (110, 0.6), (135, 0.4)])
    y = W.apply_frozen_H(x, FS, fh)
    lam = np.full(len(fh.f), 1e-12)
    xhat = W.wiener_z(y, FS, fh, lam, gate=0.5)
    xb = W._bandpass(x, FS)
    e = int(0.1 * len(x)); m = slice(e, len(x) - e)
    rel = np.sqrt(np.mean((xhat[m] - xb[m]) ** 2)) / np.sqrt(np.mean(xb[m] ** 2))
    assert rel < 1e-2


# Property 3: The gate zeroes low-coherence bins. Validates: Requirements 4.1, 4.4
@settings(max_examples=15, deadline=None)
@given(c=st.floats(0.0, 0.49), seed=st.integers(0, 9999))
def test_property3_gate_zeroes(c, seed):
    fh = fake_frozen(Hval=2.0, Cval=c, band_only=False)
    rng = np.random.default_rng(seed)
    t = np.arange(int(8 * FS)) / FS
    y = rng.standard_normal(len(t))
    lam = np.full(len(fh.f), 1e-9)
    xhat = W.wiener_z(y, FS, fh, lam, gate=0.5)
    assert np.max(np.abs(xhat)) < 1e-6


# Property 5: Lambda numerator provenance. Validates: Requirements 1.5, 4.7
def test_property5_lambda_provenance():
    f = grid()
    W.lambda_of(np.ones_like(f), np.ones_like(f), numerator_source="calibration_silent")
    for bad in ("A1", "A2", "B", "silent1", "silent2", "speech"):
        with pytest.raises(ValueError):
            W.lambda_of(np.ones_like(f), np.ones_like(f), numerator_source=bad)
