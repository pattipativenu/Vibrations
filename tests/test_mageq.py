"""Task 8.1 (wiener-inverse-run, Requirement 9, D9): exploratory magnitude-only z_mageq.
Software only: synthetic FrozenH objects, no hardware, no Whisper."""
import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vibrations import mageq as M
from vibrations import reconstruct as R
from vibrations import wiener as W

FS = 805.0
BAND = W.BAND


def grid():
    return np.arange(W.NPERSEG // 2 + 1) * FS / W.NPERSEG      # 1.0 Hz bins at 805 Hz


def frozen(mag):
    """FrozenH with |H| = mag(f) (callable or array) and a random-ish phase that must not matter."""
    f = grid()
    m = mag(f) if callable(mag) else np.asarray(mag, float)
    H = m * np.exp(1j * 0.7 * np.sin(f / 9.0))                # non-zero phase, ignored by D9
    C = np.full(len(f), 0.1)                                   # below the 0.5 gate everywhere
    return W.FrozenH(f, H, C, np.full(len(f), 1e-9), [], [], "cal")


def rms(x):
    return float(np.sqrt(np.mean(np.asarray(x) ** 2)))


def mid(x, frac=0.15):
    e = int(frac * len(x))
    return slice(e, len(x) - e)


def tone(fr, dur=10.0, ph=0.0):
    t = np.arange(int(dur * FS)) / FS
    return np.cos(2 * np.pi * fr * t + ph)


def tone_phase_amp(x, fr):
    t = np.arange(len(x)) / FS
    s = mid(x)
    c = np.exp(-1j * 2 * np.pi * fr * t[s])
    z = 2 * np.mean(x[s] * c)
    return np.angle(z), np.abs(z)


# --- settings and pre-registration constants ---------------------------------------------
def test_mageq_settings_constant():
    assert M.MAGEQ["name"] == "z_mageq"
    assert M.MAGEQ["smoothing_bins"] == 5 and M.MAGEQ["cap_db"] == 20.0
    assert M.MAGEQ["band_hz"] == [81.25, 148.75] == list(W.BAND)
    assert M.MAGEQ["coherence_gate"] is None and M.MAGEQ["lambda"] is None
    assert M.MAGEQ["phase"] == "unchanged"
    assert M.MAGEQ["alignment"] == "same matched-filter lag as z"
    assert M.MAGEQ["label"] == "exploratory, magnitude-only; not the pre-registered z"
    assert M.MAGEQ["reference"] == "max of smoothed |H| over the band"


# --- smoothing and gain ----------------------------------------------------------------------
def test_smoothing_is_centred_5_bin_rms():
    rng = np.random.default_rng(3)
    m = 0.5 + rng.random(len(grid()))
    fh = frozen(m)
    hs = M.smoothed_mag(fh)
    for k in (90, 110, 140):
        assert hs[k] == pytest.approx(np.sqrt(np.mean(m[k - 2:k + 3] ** 2)), rel=1e-12)


def test_gain_flat_h_is_zero_db_in_band_and_zero_outside():
    fh = frozen(lambda f: np.full(len(f), 3e-3))
    f = grid()
    g = M.mageq_gain(fh, f)
    inb = (f >= BAND[0]) & (f <= BAND[1])
    assert np.isrealobj(g)
    assert np.allclose(g[inb], 1.0)
    assert np.all(g[~inb] == 0.0)


def test_gain_reference_is_band_max_and_cap_is_20_db():
    # |H| falls 40 dB across the band: the weak end must hit the +20 dB cap
    fh = frozen(lambda f: 10 ** (-2.0 * (f - BAND[0]) / (BAND[1] - BAND[0])))
    f = grid()
    g = M.mageq_gain(fh, f)
    inb = (f >= BAND[0]) & (f <= BAND[1])
    assert g[inb].min() == pytest.approx(1.0)                  # strongest bin at 0 dB
    assert g[inb].max() == pytest.approx(10.0)                 # capped at +20 dB
    assert np.all(g[inb] <= 10.0 + 1e-12) and np.all(g[inb] >= 1.0 - 1e-12)


def test_zero_bins_take_the_cap():
    def mag(f):
        m = np.full(len(f), 1e-3)
        m[(f >= 105) & (f <= 115)] = 0.0
        return m
    fh = frozen(mag)
    f = grid()
    g = M.mageq_gain(fh, f)
    assert np.all(np.isfinite(g))
    assert g[110] == pytest.approx(10.0)


def test_gain_uses_magnitude_only_not_phase_or_coherence():
    f = grid()
    m = 1e-3 * (1 + 0.5 * np.cos(f / 7.0))
    a = W.FrozenH(f, m.astype(complex), np.ones(len(f)), np.ones(len(f)), [], [], "a")
    b = W.FrozenH(f, m * np.exp(1j * f), np.zeros(len(f)), np.zeros(len(f)), [], [], "b")
    assert np.allclose(M.mageq_gain(a, f), M.mageq_gain(b, f), rtol=1e-12, atol=0)


def test_gain_summary_for_freeze():
    fh = frozen(lambda f: 10 ** (-2.0 * (f - BAND[0]) / (BAND[1] - BAND[0])))
    s = M.gain_summary(fh)
    assert s["min_db"] == pytest.approx(0.0, abs=1e-9)
    assert s["max_db"] == pytest.approx(20.0, abs=1e-9)
    f = grid()
    inb = (f >= BAND[0]) & (f <= BAND[1])
    g = M.mageq_gain(fh, f)
    assert s["n_bins"] == int(inb.sum()) == 67
    assert s["n_at_cap"] == int(np.sum(g[inb] >= 10.0 - 1e-12)) and s["n_at_cap"] > 0


# --- the filter on signals -------------------------------------------------------------------
def test_flat_h_leaves_in_band_signal_unchanged():
    fh = frozen(lambda f: np.full(len(f), 2e-3))
    x = tone(95) + 0.6 * tone(105, ph=1.0) + 0.8 * tone(115, ph=2.0) + 0.5 * tone(125, ph=0.3)
    y = M.mageq_z(x, FS, fh)
    assert len(y) == len(x)
    s = mid(x)
    assert rms(y[s] - x[s]) / rms(x[s]) < 1e-2


def test_phase_unchanged_and_amplitude_scaled_by_gain():
    fh = frozen(lambda f: 1e-3 * (1.0 + 0.04 * (f - 81.25)))      # non-flat magnitude
    x = tone(117, ph=0.9)
    y = M.mageq_z(x, FS, fh)
    p_in, a_in = tone_phase_amp(x, 117)
    p_out, a_out = tone_phase_amp(y, 117)
    dphi = np.degrees(np.angle(np.exp(1j * (p_out - p_in))))
    assert abs(dphi) < 1.0
    g117 = float(M.mageq_gain(fh, np.array([117.0]))[0])
    assert g117 > 1.0
    assert a_out / a_in == pytest.approx(g117, rel=2e-2)


def test_output_zero_outside_band():
    fh = frozen(lambda f: np.full(len(f), 1e-3))
    out = M.mageq_z(tone(40), FS, fh)
    inb = M.mageq_z(tone(110), FS, fh)
    # middle of the signal: the start/end transient of the shared z pre-filter is excluded
    s = mid(out)
    assert np.max(np.abs(out[s])) < 1e-6 * np.max(np.abs(inb[s]))
    # white noise: energy outside the band is negligible
    rng = np.random.default_rng(0)
    y = M.mageq_z(rng.standard_normal(int(20 * FS)), FS, fh)
    Y = np.abs(np.fft.rfft(y)) ** 2
    f = np.fft.rfftfreq(len(y), 1 / FS)
    outside = (f < BAND[0] - 5) | (f > BAND[1] + 5)
    assert Y[outside].sum() < 1e-3 * Y.sum()


def test_reconstruct_mageq_uses_lag_cut_and_peak():
    fh = frozen(lambda f: np.full(len(f), 1e-3))
    t = 1000.0 + np.arange(int(8 * FS)) / FS
    z = -1.0 + 1e-3 * np.sin(2 * np.pi * 110 * (t - t[0]))
    xyz = np.column_stack([np.zeros_like(t), np.zeros_like(t), z])
    p = R.ReconParams(s_hz=73.75, f_lo=50.0, f_hi=180.0, speech_lo_hz=7.5, speech_hi_hz=75.0)
    a0 = M.reconstruct_mageq(t, xyz, fh, p, lag_samples=0)
    a1 = M.reconstruct_mageq(t, xyz, fh, p, lag_samples=400)
    aneg = M.reconstruct_mageq(t, xyz, fh, p, lag_samples=-300)
    assert np.max(np.abs(a0)) <= 0.9 + 1e-6
    assert len(a1) < len(a0)                    # cut later by the lag
    assert len(aneg) == len(a0)                 # negative lag: cut at the marker, as for z


@settings(max_examples=25, deadline=None, derandomize=True)
@given(st.lists(st.floats(1e-4, 1.0), min_size=8, max_size=8))
def test_property12_gain_bounds(knots):
    f = grid()
    kf = np.linspace(70, 160, len(knots))
    fh = frozen(lambda ff: np.interp(ff, kf, knots))
    g = M.mageq_gain(fh, f)
    inb = (f >= BAND[0]) & (f <= BAND[1])
    assert np.isrealobj(g) and np.all(g[~inb] == 0.0)
    assert np.all(g[inb] >= 1.0 - 1e-12) and np.all(g[inb] <= 10.0 + 1e-12)
