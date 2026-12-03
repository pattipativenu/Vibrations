"""Task 10.1 (Amendment 10A, D10A): sign-consistent H_sc and candidates.
Synthetic calibrations only. No hardware, no Whisper and no real cache."""
import json
import os

import numpy as np
import pytest
import soundfile as sf

from test_wiener_h import FS, make_cal_dir
from vibrations import mageq as M
from vibrations import reconstruct as R
from vibrations import signcons as SC
from vibrations import wiener as W


def flip_repeat(cal_dir, repeat="repeat_5"):
    """Polarity-invert a repeat's z about its segment mean (synthetic test helper)."""
    m = json.load(open(os.path.join(cal_dir, "manifest.json")))
    p = os.path.join(cal_dir, m["sensor"]["csv"])
    arr = np.loadtxt(p, delimiter=",", skiprows=1, ndmin=2)
    a, b = m["segments"][repeat]
    seg = arr[a:b, 3]
    arr[a:b, 3] = 2 * seg.mean() - seg
    with open(p, "w") as f:
        f.write("t_s,x_g,y_g,z_g\n")
        for row in arr:
            f.write(f"{row[0]:.9f},{row[1]:.8f},{row[2]:.8f},{row[3]:.8f}\n")


def share(fh):
    m = (fh.f >= W.BAND[0]) & (fh.f <= W.BAND[1])
    return int((fh.C[m] >= W.GATE).sum())


# ---------------------------------------------------------------- constants and correlation helper
def test_settings_constants():
    assert SC.SIGNCONS["window_samples"] == 5
    assert "largest |corr|" in SC.SIGNCONS["selection"]
    assert SC.DESPIKE["k"] == 5.0 and SC.DESPIKE["scale"] == 1.4826
    assert "replaces z" in SC.DESPIKE["use"]
    assert SC.PRIMARY == "z_mageq_sc"
    assert set(SC.CANDIDATE_NAMES) == {
        "z_mageq", "z_mageq_sc", "z_mageq_sc_despike", "z_wiener_sc"
    }


def test_corr_at_lags_matches_match_lag_at_peak(tmp_path):
    d, _ = make_cal_dir(tmp_path)
    m = json.load(open(os.path.join(d, "manifest.json")))
    arr = np.loadtxt(os.path.join(d, "sensor.csv"), delimiter=",", skiprows=1)
    chirp, _ = sf.read(m["stimulus"]["path"])
    a, b = m["segments"]["repeat_3"]
    t, z = arr[a:b, 0], arr[a:b, 3]
    x = W.to_sensor_grid(chirp, t, t[0])
    lg = W.match_lag(z, x, FS)
    c = SC.corr_at_lags(z, x, FS, [lg.samples - 1, lg.samples, lg.samples + 1])
    assert c[lg.samples] == pytest.approx(lg.corr_signed, abs=1e-12)


# ---------------------------------------------------------------- pure selection rule
def peak(samples, corr):
    return {"samples": samples, "corr": corr}


def curve(center, values):
    """Values are for lags center-5 .. center+5."""
    return {center - 5 + i: v for i, v in enumerate(values)}


def test_no_op_when_all_signs_agree():
    peaks = {"repeat_1": peak(10, -0.8), "repeat_2": peak(12, -0.7), "repeat_3": peak(9, -0.75)}
    curves = {r: curve(p["samples"], [-0.1] * 5 + [p["corr"]] + [-0.1] * 5) for r, p in peaks.items()}
    out = SC.choose_lags(peaks, curves, search=2415)
    assert out["majority_sign"] == -1
    assert all(out["chosen"][r] == peaks[r]["samples"] for r in peaks)
    assert not any(out["changed"].values()) and not any(out["flagged"].values())


def test_wrong_lobe_chooses_largest_abs_majority_sign_lag():
    peaks = {"r1": peak(201, -0.78), "r2": peak(201, -0.77), "r3": peak(218, -0.77),
             "r4": peak(212, -0.66), "r5": peak(209, +0.569)}
    curves = {r: curve(p["samples"], [-0.1] * 5 + [p["corr"]] + [-0.1] * 5)
              for r, p in peaks.items() if r != "r5"}
    # Within r5's +-5 window, -0.52 at +213 beats -0.31 at +207 by absolute correlation.
    curves["r5"] = curve(209, [-0.1, -0.31, 0.14, 0.32, -0.20, +0.569, 0.10, -0.41, 0.24, -0.52, 0.1])
    out = SC.choose_lags(peaks, curves, search=2415)
    assert out["majority_sign"] == -1
    assert out["chosen"]["r5"] == 213
    assert out["chosen_corr"]["r5"] == pytest.approx(-0.52)
    assert out["changed"]["r5"] is True and out["flagged"]["r5"] is False


def test_tie_break_uses_largest_abs_peak_sign():
    peaks = {"r1": peak(1, -0.7), "r2": peak(2, -0.6), "r3": peak(3, +0.9), "r4": peak(4, +0.8)}
    curves = {r: {p["samples"]: p["corr"]} for r, p in peaks.items()}
    out = SC.choose_lags(peaks, curves, search=2415)
    assert out["majority_sign"] == +1        # r3's |corr| is the largest tie-breaker


def test_fallback_keeps_peak_and_flags_when_no_majority_lag_in_window():
    peaks = {"r1": peak(10, -0.8), "r2": peak(11, -0.7), "r3": peak(12, +0.9)}
    curves = {"r1": {10: -0.8}, "r2": {11: -0.7}, "r3": {12: +0.9, 13: +0.2}}
    out = SC.choose_lags(peaks, curves, search=2415)
    assert out["majority_sign"] == -1
    assert out["chosen"]["r3"] == 12 and out["flagged"]["r3"] is True


def test_edge_candidate_keeps_peak_and_flags():
    peaks = {"r1": peak(10, -0.8), "r2": peak(11, -0.7), "r3": peak(2410, +0.9)}
    curves = {"r1": {10: -0.8}, "r2": {11: -0.7}, "r3": {2410: +0.9, 2415: -0.8}}
    out = SC.choose_lags(peaks, curves, search=2415)
    assert out["chosen"]["r3"] == 2410 and out["flagged"]["r3"] is True


# ---------------------------------------------------------------- H_sc estimator
def test_no_op_h_sc_equals_frozen_h_when_signs_agree(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=7)
    original = W.estimate_frozen_h(d)
    sc, report = SC.estimate_frozen_h_sc(d)
    assert np.allclose(sc.H, original.H, rtol=1e-12, atol=1e-12)
    assert np.allclose(sc.C, original.C, rtol=1e-12, atol=1e-12)
    assert np.allclose(sc.Pnn_silent, original.Pnn_silent, rtol=1e-12, atol=1e-12)
    assert report["changed_count"] == 0


def test_flipped_repeat_recovers_coherence(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=8)
    reference = W.estimate_frozen_h(d)
    reference_share = share(reference)
    flip_repeat(d)
    flipped = W.estimate_frozen_h(d)
    sc, report = SC.estimate_frozen_h_sc(d)
    assert share(sc) > share(flipped)
    assert share(sc) >= 0.8 * reference_share
    assert report["changed_count"] >= 1
    assert any(r["changed"] for r in report["repeats"])


def test_sc_report_contains_abs_peak_and_chosen_lag(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=9)
    flip_repeat(d)
    _, report = SC.estimate_frozen_h_sc(d)
    assert len(report["repeats"]) == 5
    for r in report["repeats"]:
        assert {"repeat", "abs_peak_lag", "abs_peak_corr", "chosen_lag", "chosen_corr",
                "changed", "flagged"} <= set(r)


# ---------------------------------------------------------------- despike and candidates
def test_despike_replaces_bandpassed_input_and_clips_exactly():
    rng = np.random.default_rng(4)
    x = rng.normal(0, 0.1, 1001)
    x[500] = 10.0
    out, bound = SC.despike(x)
    assert np.all(out[np.arange(len(out)) != 500] == x[np.arange(len(out)) != 500])
    assert out[500] == pytest.approx(bound[1])


def test_despike_does_not_change_bounded_samples():
    x = np.linspace(-1, 1, 1001)
    out, bound = SC.despike(x)
    assert np.array_equal(out, x)
    assert bound[0] < -1 and bound[1] > 1


def test_despike_candidate_uses_clipped_bandpassed_z(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=10)
    fh_sc, _ = SC.estimate_frozen_h_sc(d)
    t = 1000.0 + np.arange(int(8 * FS)) / FS
    z = -1 + 1e-3 * np.sin(2 * np.pi * 110 * (t - t[0]))
    z[1000] += 5.0
    xyz = np.column_stack([np.zeros_like(t), np.zeros_like(t), z])
    p = R.ReconParams(s_hz=73.75, f_lo=50, f_hi=180, speech_lo_hz=7.5, speech_hi_hz=75)
    out = SC.reconstruct_mageq_sc_despike(t, xyz, fh_sc, p, lag_samples=0)
    raw_bp = W._bandpass(z, FS)
    clipped, _ = SC.despike(raw_bp)
    want = M.reconstruct_mageq(t, np.column_stack([np.zeros_like(t), np.zeros_like(t), clipped]),
                               fh_sc, p, lag_samples=0)
    assert np.allclose(out, want, rtol=1e-12, atol=1e-12)


def test_sc_candidates_include_all_exploratory_variants(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=11)
    fh = W.estimate_frozen_h(d)
    fh_sc, _ = SC.estimate_frozen_h_sc(d)
    t = 1000.0 + np.arange(int(8 * FS)) / FS
    xyz = np.column_stack([np.zeros_like(t), np.zeros_like(t),
                           -1 + 1e-3 * np.sin(2 * np.pi * 110 * (t - t[0]))])
    played = np.sin(2 * np.pi * 110 * np.arange(int(8 * 16000)) / 16000).astype(np.float32)
    p = R.ReconParams(s_hz=73.75, f_lo=50, f_hi=180, speech_lo_hz=7.5, speech_hi_hz=75)
    cands, lags, _ = SC.sc_candidates(t, xyz, played, fh, fh_sc, p, {"play_start": 0})
    assert {"x", "y", "z", "pc1", "z_prev", "z_fixedlag", *SC.CANDIDATE_NAMES} <= set(cands)
    assert len(lags) == 1


# ---------------------------------------------------------------- files never overwrite
def test_save_sc_does_not_modify_frozen_h_and_refuses_overwrite(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=12)
    fh = W.estimate_frozen_h(d)
    p0 = os.path.join(d, "frozen_h.npz")
    W.save_frozen_h(fh, p0)
    before = W.sha256_file(p0)
    fh_sc, _ = SC.estimate_frozen_h_sc(d)
    psc = os.path.join(d, "frozen_h_sc.npz")
    SC.save_frozen_h_sc(fh_sc, psc)
    assert W.sha256_file(p0) == before
    with pytest.raises(FileExistsError):
        SC.save_frozen_h_sc(fh_sc, psc)


# ---------------------------------------------------------------- Property 15
def test_property15_sign_consistency(tmp_path):
    d, _ = make_cal_dir(tmp_path, seed=13)
    fh = W.estimate_frozen_h(d)
    fh_sc, rep = SC.estimate_frozen_h_sc(d)
    assert np.allclose(fh.H, fh_sc.H) and rep["changed_count"] == 0
    flip_repeat(d)
    fh_flip = W.estimate_frozen_h(d)
    fh_sc_flip, rep_flip = SC.estimate_frozen_h_sc(d)
    assert share(fh_sc_flip) > share(fh_flip)
    assert rep_flip["changed_count"] >= 1
