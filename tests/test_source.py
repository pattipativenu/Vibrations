"""Tests for vibrations.source (loopback-pipeline task 1). No audio is played."""
import math
import os
import time

import numpy as np
import pytest
import soundfile as sf
from hypothesis import given, settings
from hypothesis import strategies as st

from vibrations import freqmap as fm
from vibrations import source as S

SR = S.OUT_SR


class FakeSay:
    """Stands in for `say` + `afconvert`: writes a 2 s 440 Hz tone as the converted WAV."""

    def __init__(self, f=440.0, dur=2.0):
        self.f, self.dur, self.calls = f, dur, []

    def __call__(self, cmd, check=True, **kw):
        self.calls.append(list(cmd))
        if cmd[0] == "afconvert":
            t = np.arange(int(SR * self.dur)) / SR
            sf.write(cmd[-1], 0.5 * np.sin(2 * np.pi * self.f * t), SR, subtype="PCM_16")


def peak_hz(x, sr=SR):
    X = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return np.fft.rfftfreq(len(x), 1 / sr)[np.argmax(X)], sr / len(x)


# --- text, say, afconvert -------------------------------------------------------------
def test_make_source_commands_and_format(tmp_path):
    run = FakeSay()
    x = S.make_source("The green bicycle", 170, str(tmp_path / "s.wav"), run=run)
    assert run.calls[0][:3] == ["say", "-r", "170"] and run.calls[0][-1] == "The green bicycle"
    assert run.calls[1][:5] == ["afconvert", "-f", "WAVE", "-d", "LEI16@16000"]
    assert x.ndim == 1 and len(x) == 2 * SR


@pytest.mark.parametrize("text", ["", "   ", " ".join(["w"] * 13)])
def test_text_rejected_before_any_audio(tmp_path, text):
    run = FakeSay()
    with pytest.raises(S.TextRejected):
        S.make_source(text, 170, str(tmp_path / "s.wav"), run=run)
    assert run.calls == []


def test_twelve_words_allowed(tmp_path):
    S.make_source(" ".join(["w"] * 12), 170, str(tmp_path / "s.wav"), run=FakeSay())


def test_default_word_limit_stays_12():
    assert S.MAX_WORDS == 12
    with pytest.raises(S.TextRejected, match="limit is 12"):
        S.check_text(" ".join(["w"] * 13))


def test_max_words_parameter_allows_20_and_refuses_21(tmp_path):
    assert S.check_text(" ".join(["w"] * 20), max_words=20) == " ".join(["w"] * 20)
    with pytest.raises(S.TextRejected, match="limit is 20"):
        S.check_text(" ".join(["w"] * 21), max_words=20)
    run = FakeSay()
    S.make_source(" ".join(["w"] * 20), 170, str(tmp_path / "s.wav"), run=run, max_words=20)
    run21 = FakeSay()
    with pytest.raises(S.TextRejected):
        S.make_source(" ".join(["w"] * 21), 170, str(tmp_path / "t.wav"), run=run21, max_words=20)
    assert run21.calls == []


def test_text_is_one_argument_not_shell(tmp_path):
    run = FakeSay()
    S.make_source("fence; rm -rf ~", 170, str(tmp_path / "s.wav"), run=run)
    assert run.calls[0][-1] == "fence; rm -rf ~" and "shell" not in run.calls[0]


# --- slowing, band-limit, shift ---------------------------------------------------------
def test_slow_is_resampling_by_40():
    t = np.arange(SR) / SR
    y = S.slow(np.sin(2 * np.pi * 400.0 * t))
    assert len(y) == 40 * SR
    f, b = peak_hz(y)
    assert abs(f - 10.0) <= b


def test_slow_refuses_other_factor_without_approval():
    with pytest.raises(fm.FactorNotApproved):
        S.slow(np.zeros(10), factor=20)


def test_bandlimit_passband_and_stopband():
    t = np.arange(SR * 60) / SR
    mid = slice(SR * 10, -SR * 10)
    g = lambda f: S.bandlimit(np.sin(2 * np.pi * f * t), 7.5, 75.0)[mid].std() * math.sqrt(2)
    assert g(20.0) == pytest.approx(1.0, abs=0.01)
    assert g(3.0) < 0.01 and g(120.0) < 0.01


def test_dc_is_removed_before_shift():
    """D1: without the band-limit a DC offset would become a tone at s."""
    x = np.full(SR * 20, 0.1)
    y = S.make_played(x + 1e-3 * np.sin(2 * np.pi * 20.0 * np.arange(len(x)) / SR),
                      73.75, 7.5, 75.0)
    f, b = peak_hz(y)
    assert abs(f - (20.0 + 73.75)) <= b


def test_played_peak_and_shift():
    t = np.arange(SR * 20) / SR
    y = S.make_played(np.sin(2 * np.pi * 30.0 * t), 73.75, 7.5, 75.0)
    assert np.max(np.abs(y)) == pytest.approx(0.9)
    f, b = peak_hz(y)
    assert abs(f - 103.75) <= b


# --- shift parameters ----------------------------------------------------------------
def test_default_shift_is_73_75():
    p = S.ShiftParams()
    assert p.s_hz() == pytest.approx(73.75) and p.slowed_band() == (7.5, 75.0)
    rec = p.record()
    assert rec["sweep_run"] == "run_20261202_185643_a0.9" and "one sweep per amplitude" in rec["note"]


def test_hard_coded_shift_must_match_band_shift():
    assert S.resolve_shift(S.ShiftParams(), 73.75) == pytest.approx(73.75)
    with pytest.raises(S.ShiftMismatch):
        S.resolve_shift(S.ShiftParams(), 80.0)


def test_band_change_recomputes_shift():
    p = S.ShiftParams(f_lo=100.0, f_hi=180.0)
    assert p.s_hz() == pytest.approx(140.0 - 41.25)
    with pytest.raises(S.ShiftMismatch):
        S.resolve_shift(p, 73.75)
    q = S.ShiftParams(speech_lo=200.0, speech_hi=2600.0)
    assert q.s_hz() == pytest.approx(115.0 - 2800.0 / 80)


# --- caches ------------------------------------------------------------------------
def test_slowed_cache_reused(tmp_path):
    run = FakeSay()
    p1, h1 = S.cached_slowed("a b c", 170, cache_dir=str(tmp_path), run=run)
    n = len(run.calls)
    p2, h2 = S.cached_slowed("a b c", 170, cache_dir=str(tmp_path), run=run)
    assert (p1, h1) == (p2, h2) and len(run.calls) == n
    S.cached_slowed("a b c", 150, cache_dir=str(tmp_path), run=run)
    assert len(run.calls) > n


def test_played_cache_key_includes_s_and_checks_hash(tmp_path):
    run = FakeSay(f=1200.0)
    p1, h1, s1 = S.cached_played("a b c", 170, cache_dir=str(tmp_path), run=run)
    assert h1 == S.sha256_file(p1) and s1 == pytest.approx(73.75)
    p2, _, _ = S.cached_played("a b c", 170, cache_dir=str(tmp_path), run=run)
    assert p2 == p1
    p3, _, s3 = S.cached_played("a b c", 170, S.ShiftParams(f_lo=100.0), cache_dir=str(tmp_path),
                                run=run)
    assert p3 != p1 and s3 != s1
    original, _ = sf.read(p1, dtype="float32")
    # tamper: one changed byte forces regeneration
    with open(p1, "r+b") as f:
        f.seek(-4, os.SEEK_END)
        f.write(b"\x00\x00\x80\x3f")
    tampered = S.sha256_file(p1)
    # libsndfile stamps FLOAT WAVs with a PEAK chunk holding a Unix time in seconds, so a
    # rebuild in a later second has new bytes. Cross a second boundary on purpose.
    time.sleep(1.05)
    p4, h4, _ = S.cached_played("a b c", 170, cache_dir=str(tmp_path), run=run)
    # Guaranteed: same path, tampered file replaced, recorded hash matches the new file,
    # and the samples are identical. Byte identity across rebuilds is not guaranteed.
    assert p4 == p1 and S.sha256_file(p4) == h4 != tampered
    assert S._load_index(str(tmp_path))[os.path.basename(p4)[:-4]]["sha256"] == h4
    rebuilt, _ = sf.read(p4, dtype="float32")
    assert np.array_equal(rebuilt, original)
    # the rebuilt entry is reused as-is
    assert S.cached_played("a b c", 170, cache_dir=str(tmp_path), run=run)[:2] == (p4, h4)


def test_runtime_estimate():
    assert S.estimate_runtime_s(91.28) == pytest.approx(91.28 + 3 + 5 + 3 + 16)


def test_no_microphone_in_source_module():
    from pathlib import Path
    from vibrations.forbidden_inputs import scan
    root = Path(__file__).resolve().parents[1]
    assert not [h for h in scan(root, ("src/vibrations/forbidden_inputs.py",))
                if h[0] == "src/vibrations/source.py"]


# --- Property 1: Slow length. Validates: Requirements 2.2 -----------------------------
@settings(max_examples=50, deadline=None)
@given(n=st.integers(min_value=1, max_value=4000), seed=st.integers(0, 2**31 - 1))
def test_p1_slow_length(n, seed):
    x = np.random.default_rng(seed).normal(size=n)
    assert abs(len(S.slow(x)) - 40 * n) <= 1


# --- Property 2: Slow divides frequency. Validates: Requirements 2.3, 2.4 --------------
@settings(max_examples=25, deadline=None)
@given(f=st.floats(min_value=300.0, max_value=3000.0))
def test_p2_slow_divides_frequency(f):
    t = np.arange(SR // 2) / SR
    y = S.slow(np.sin(2 * np.pi * f * t))
    fp, b = peak_hz(y)
    assert abs(fp - f / 40) <= b


# --- Property 4 (Played_WAV part): No clipping. Validates: Requirements 3.4 ------------
@settings(max_examples=25, deadline=None)
@given(scale=st.floats(min_value=1e-6, max_value=1e3), seed=st.integers(0, 2**31 - 1),
       s=st.floats(min_value=0.0, max_value=120.0))
def test_p4_played_never_clips(scale, seed, s):
    x = scale * np.random.default_rng(seed).normal(size=SR * 4)
    y = S.make_played(x, s, 7.5, 75.0)
    assert np.max(np.abs(y)) <= 0.9 + 1e-6
