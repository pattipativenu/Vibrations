"""Property-based tests for spec phase0-feasibility (design Properties 1-5). No hardware."""
import math
from types import SimpleNamespace

import numpy as np
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from vibrations import freqmap as fm
from vibrations import tone_response as tr

GRID = [float(f) for f in range(10, 301, 10)]
widths = st.floats(min_value=0.5, max_value=1000.0, allow_nan=False, allow_infinity=False)
edges = st.floats(min_value=1.0, max_value=5000.0, allow_nan=False, allow_infinity=False)


# Property 1: Minimum factor identity. Validates: Requirements 8.1, 8.2
@given(W=widths, lo=edges, hi=edges)
def test_p1_min_factor_identity(W, lo, hi):
    assume(lo < hi)
    assert fm.min_slowdown(W, lo, hi) * W == pytest.approx(hi - lo, rel=1e-12)


@given(W=st.one_of(st.floats(max_value=0.0, allow_nan=False), st.just(math.nan),
                   st.just(math.inf)))
def test_p1_nonpositive_or_nonfinite_width_raises(W):
    with pytest.raises(ValueError):
        fm.min_slowdown(W)


# Property 2: Shifted band fits. Validates: Requirements 9.1-9.7
@given(f_lo=st.floats(min_value=1.0, max_value=300.0), width=st.floats(min_value=0.5, max_value=300.0),
       F=st.floats(min_value=1.0, max_value=200.0), lo=edges, hi=edges,
       mode=st.sampled_from(["center", "low"]))
def test_p2_shifted_band_fits_or_raises(f_lo, width, F, lo, hi, mode):
    assume(lo < hi)
    f_hi = f_lo + width
    f_min = fm.min_slowdown(width, lo, hi)
    if F >= f_min * (1 + 1e-9):
        s = fm.band_shift(f_lo, f_hi, F, mode, lo, hi)
        tol = 1e-9 * max(1.0, f_hi)
        assert lo / F + s >= f_lo - tol and hi / F + s <= f_hi + tol
    elif F < f_min * (1 - 1e-9):
        with pytest.raises(fm.BandTooNarrow):
            fm.band_shift(f_lo, f_hi, F, mode, lo, hi)


@given(F=st.one_of(st.floats(max_value=0.0, allow_nan=False), st.just(math.nan),
                   st.just(math.inf), st.just(-math.inf)))
def test_p2_invalid_factor_raises_first(F):
    with pytest.raises(fm.InvalidFactor):
        fm.band_shift(100.0, 100.0, F, speech_lo=3000.0, speech_hi=300.0)


@given(lo=st.floats(allow_nan=True, allow_infinity=True),
       hi=st.floats(allow_nan=True, allow_infinity=True))
def test_p2_invalid_speech_band_raises(lo, hi):
    valid = all(math.isfinite(v) for v in (lo, hi)) and 0 < lo < hi
    assume(not valid)
    with pytest.raises(fm.InvalidBand):
        fm.band_shift(50.0, 180.0, 40.0, speech_lo=lo, speech_hi=hi)


# Property 3: Shift round trip. Validates: Requirements 10.1-10.4
# Tolerance 0.02 relative RMS on the middle 80% (chosen; the worst of 2000 random trials
# was 0.0084, from analytic-signal edge leakage of non-integer-cycle sines).
FS_SENSOR = 805.0


@settings(max_examples=60, deadline=None)
@given(n=st.integers(min_value=2000, max_value=8000),
       freqs=st.lists(st.floats(min_value=20.0, max_value=380.0), min_size=1, max_size=3),
       amps=st.lists(st.floats(min_value=0.1, max_value=1.0), min_size=3, max_size=3),
       phases=st.lists(st.floats(min_value=0.0, max_value=6.28), min_size=3, max_size=3),
       s=st.floats(min_value=-15.0, max_value=15.0))
def test_p3_shift_round_trip(n, freqs, amps, phases, s):
    freqs = [min(max(f, 20.0 + max(-s, 0.0)), 380.0 - max(s, 0.0)) for f in freqs]
    t = np.arange(n) / FS_SENSOR
    x = sum(a * np.sin(2 * np.pi * f * t + p) for f, a, p in zip(freqs, amps, phases))
    y = fm.freq_shift(fm.freq_shift(x, FS_SENSOR, s), FS_SENSOR, -s)
    e = int(0.1 * n)
    m = slice(e, n - e)
    assert np.sqrt(np.mean((y[m] - x[m]) ** 2)) <= 0.02 * np.sqrt(np.mean(x[m] ** 2))


# Property 4: Band comes from labelled points. Validates: Requirements 7.1-7.5
label_sets = st.lists(st.booleans(), min_size=len(GRID), max_size=len(GRID))


@given(flags=label_sets)
def test_p4_band_is_longest_consecutive_labelled_run(flags):
    labels = dict(zip(GRID, flags))
    b = tr.find_band(labels, "z")
    if not any(flags):
        assert b is None
        return
    idx = [GRID.index(p) for p in b.points]
    assert all(labels[p] for p in b.points)
    assert idx == list(range(idx[0], idx[-1] + 1))
    assert (b.f_lo, b.f_hi) == (b.points[0], b.points[-1])
    # no labelled run is wider
    runs, cur = [], []
    for f, v in zip(GRID, flags):
        if v:
            cur.append(f)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    assert b.width == max(r[-1] - r[0] for r in runs)
    # never extends to an unlabelled neighbour
    if idx[0] > 0:
        assert not labels[GRID[idx[0] - 1]]
    if idx[-1] < len(GRID) - 1:
        assert not labels[GRID[idx[-1] + 1]]


# Property 5: No unmeasured output. Validates: Requirements 6.7, 7.2, 7.3, 7.5, 8.3, 8.4,
# 11.2, 11.4, 11.5, 11.6
@given(fx=label_sets, fy=label_sets, fz=label_sets)
def test_p5_per_axis_only_from_bands(fx, fy, fz):
    labels = {"x": dict(zip(GRID, fx)), "y": dict(zip(GRID, fy)), "z": dict(zip(GRID, fz))}
    bands = {ax: tr.find_band(labels[ax], ax) for ax in tr.AXES}
    out = fm.per_axis(bands)
    for ax in tr.AXES:
        if bands[ax] is None:
            assert out[ax] == fm.NO_BAND
        else:
            assert out[ax]["F"] == fm.FIXED_FACTOR
            assert (out[ax]["f_lo"], out[ax]["f_hi"]) == (bands[ax].f_lo, bands[ax].f_hi)


@settings(max_examples=40, deadline=None)
@given(local=st.lists(st.floats(-20, 60), min_size=len(GRID), max_size=len(GRID)),
       base=st.lists(st.floats(-20, 60), min_size=len(GRID), max_size=len(GRID)),
       margins=st.tuples(st.floats(-50, 100), st.floats(-50, 100)))
def test_p5_report_never_invents_values_or_verdicts(local, base, margins):
    res = [tr.ToneResult(f, "z", f, l, b, {}) for f, l, b in zip(GRID, local, base)]
    res += [tr.ToneResult(f, ax, f, -30.0, -30.0, {}) for f in GRID for ax in ("x", "y")]
    meta = {"kind": tr.KIND_OK, "volume": 100, "amplitude": 0.9, "sensor_fs_hz": 804.9,
            "n": 1, "model": "Mac16,13"}
    m = tr.ReportingMargins(*margins)
    rep = tr.render_report([tr.RunAnalysis("a0.9", "runs/x", meta, res)], m)  # never raises
    labelled = any(tr.label_responses(res, m)["z"].values())
    assert (tr.NONE_RESPONDS in rep) == (not labelled)
    if not labelled:
        assert "F_min =" not in rep
    labels = tr.label_responses(res, m)
    for ax in tr.AXES:
        assert (f"- Axis {ax}: no band" in rep) == (not any(labels[ax].values()))
    import re
    assert not re.search(r"\b(pass|passed|fail|failed|gate|verdict:)\b", rep, re.I)


def test_p5_per_axis_ignores_fake_band_objects_only_when_none():
    out = fm.per_axis({"x": None, "z": SimpleNamespace(f_lo=50.0, f_hi=180.0)})
    assert out["x"] == fm.NO_BAND and out["z"]["W"] == 130.0
