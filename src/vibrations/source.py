"""Source audio for the loopback pipeline (spec loopback-pipeline, task 1).

typed text -> `say` -> Source_WAV (16 kHz mono) -> slow 40x by resampling ->
band-limit to the slowed speech band -> shift up by s -> Played_WAV (peak 0.9).

No microphone is used. `say` and `afconvert` only write files. Slowing is resampling
(every frequency divided by 40); a pitch-preserving time-stretch is never used.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from typing import Callable

import numpy as np
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfiltfilt

from vibrations import freqmap as fm

FACTOR = 40            # fixed constant (tech.md)
OUT_SR = 16000         # fixed constant (tech.md)
MAX_WORDS = 12
PLAYBACK_PEAK = 0.9
BANDLIMIT_ORDER = 8
CACHE_DIR = "cache/loopback"
SHIFT_NOTE = "derived from one sweep per amplitude; speech band is a PROPOSAL"
# Runtime estimate pieces (seconds). TRANSCRIBE_S_EACH is an estimate from the earlier
# slice (3.65-3.94 s per file in runs/slice/*/result.json).
COUNTDOWN_S, BASELINE_S, TAIL_S, TRANSCRIBE_S_EACH = 3.0, 5.0, 3.0, 4.0


class TextRejected(ValueError):
    """Empty text or more than MAX_WORDS words; no audio was generated."""


class ShiftMismatch(ValueError):
    """A hard-coded shift differs from band_shift on the Shift_Params bands."""


@dataclass(frozen=True)
class ShiftParams:
    """Shift and its provenance. Defaults: 0.9 sweep, axis z, 50-180 Hz, 300-3000 Hz speech."""
    sweep_run: str = "run_20261202_185643_a0.9"
    amplitude: float = 0.9
    axis: str = "z"
    f_lo: float = 50.0
    f_hi: float = 180.0
    speech_lo: float = 300.0
    speech_hi: float = 3000.0
    mode: str = "center"

    def s_hz(self, factor: float = FACTOR) -> float:
        """Always recomputed with band_shift, so a band change can never reuse an old s."""
        return fm.band_shift(self.f_lo, self.f_hi, factor, self.mode, self.speech_lo,
                             self.speech_hi)

    def slowed_band(self, factor: float = FACTOR) -> tuple[float, float]:
        return self.speech_lo / factor, self.speech_hi / factor

    def record(self, factor: float = FACTOR) -> dict:
        return {**asdict(self), "s_hz": self.s_hz(factor), "factor": factor,
                "note": SHIFT_NOTE}


def resolve_shift(params: ShiftParams, s_hz: float | None = None,
                  factor: float = FACTOR) -> float:
    """Return s from band_shift; refuse a given s that differs from it (Req 3.2)."""
    s = params.s_hz(factor)
    if s_hz is not None and not math.isclose(s_hz, s, rel_tol=0, abs_tol=1e-9):
        raise ShiftMismatch(f"s = {s_hz} differs from band_shift = {s} for bands "
                            f"[{params.f_lo}, {params.f_hi}] / [{params.speech_lo}, "
                            f"{params.speech_hi}] at F = {factor:g}")
    return s


def check_text(text: str, max_words: int = MAX_WORDS) -> str:
    """Collapse whitespace; refuse empty text or more than `max_words` words.
    The pipeline limit stays MAX_WORDS; only the demo passes a larger value."""
    words = text.split()
    if not words:
        raise TextRejected("empty text")
    if len(words) > max_words:
        raise TextRejected(f"{len(words)} words; the limit is {max_words}")
    return " ".join(words)


def make_source(text: str, wpm: int, out_path: str,
                run: Callable = subprocess.run, max_words: int = MAX_WORDS) -> np.ndarray:
    """`say -r wpm` then `afconvert` to 16 kHz mono 16-bit WAV. Returns float samples."""
    text = check_text(text, max_words)
    if not (isinstance(wpm, int) and wpm > 0):
        raise ValueError(f"wpm must be a positive integer, got {wpm!r}")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        aiff = os.path.join(td, "say.aiff")
        run(["say", "-r", str(wpm), "-o", aiff, text], check=True)
        run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{OUT_SR}", "-c", "1", aiff, out_path],
            check=True)
    x, sr = sf.read(out_path)
    if sr != OUT_SR or x.ndim != 1:
        raise RuntimeError(f"unexpected source format: sr={sr}, shape={x.shape}")
    return x


def slow(x: np.ndarray, factor: int = FACTOR, approved: bool = False) -> np.ndarray:
    """Resample by `factor` (polyphase). Played at OUT_SR, every frequency is divided by it.
    A factor other than 40 needs `approved=True` (Factor_Exploration_Approval)."""
    fm.require_factor_approval(float(factor), user_approved=approved)
    return resample_poly(np.asarray(x, dtype=float), int(factor), 1)


def bandlimit(x: np.ndarray, lo: float, hi: float, sr: int = OUT_SR) -> np.ndarray:
    """Zero-phase Butterworth band-pass (order 8)."""
    sos = butter(BANDLIMIT_ORDER, [lo, hi], btype="band", fs=sr, output="sos")
    return sosfiltfilt(sos, np.asarray(x, dtype=float))


def make_played(slowed: np.ndarray, s_hz: float, lo: float, hi: float,
                peak: float = PLAYBACK_PEAK) -> np.ndarray:
    """Band-limit to [lo, hi] (D1), shift up by s_hz, normalize to `peak`."""
    y = fm.freq_shift(bandlimit(slowed, lo, hi), OUT_SR, s_hz)
    m = float(np.max(np.abs(y)))
    if m == 0.0:
        return y
    return peak * y / m


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _key(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


def _index_path(cache_dir: str) -> str:
    return os.path.join(cache_dir, "index.json")


def _load_index(cache_dir: str) -> dict:
    p = _index_path(cache_dir)
    return json.load(open(p)) if os.path.exists(p) else {}


def _save_index(cache_dir: str, idx: dict) -> None:
    os.makedirs(cache_dir, exist_ok=True)
    tmp = _index_path(cache_dir) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(idx, f, indent=1, sort_keys=True)
    os.replace(tmp, _index_path(cache_dir))


def _cached(idx: dict, key: str) -> str | None:
    e = idx.get(key)
    if e and os.path.exists(e["path"]) and sha256_file(e["path"]) == e["sha256"]:
        return e["path"]
    return None


def cached_slowed(text: str, wpm: int, factor: int = FACTOR, cache_dir: str = CACHE_DIR,
                  run: Callable = subprocess.run, approved: bool = False) -> tuple[str, str]:
    """(path, sha256) of the Slowed_WAV; cache key text|wpm|factor (Req 2.7)."""
    text = check_text(text)
    key = "slowed_" + _key(text, wpm, factor)
    idx = _load_index(cache_dir)
    hit = _cached(idx, key)
    if hit:
        return hit, idx[key]["sha256"]
    src = os.path.join(cache_dir, key + "_source.wav")
    path = os.path.join(cache_dir, key + ".wav")
    x = slow(make_source(text, wpm, src, run=run), factor, approved)
    sf.write(path, x.astype(np.float32), OUT_SR, subtype="FLOAT")
    idx[key] = {"path": path, "sha256": sha256_file(path), "source": src,
                "text": text, "wpm": wpm, "factor": factor}
    _save_index(cache_dir, idx)
    return path, idx[key]["sha256"]


def cached_played(text: str, wpm: int, params: ShiftParams = ShiftParams(),
                  factor: int = FACTOR, cache_dir: str = CACHE_DIR,
                  run: Callable = subprocess.run, approved: bool = False
                  ) -> tuple[str, str, float]:
    """(path, sha256, s) of the Played_WAV; key text|wpm|factor|s|band (Req 3.7).

    Reused only if the file's current SHA-256 equals the hash recorded at write time.
    """
    fm.require_factor_approval(float(factor), user_approved=approved)
    s = resolve_shift(params, factor=factor)
    lo, hi = params.slowed_band(factor)
    text = check_text(text)
    key = "played_" + _key(text, wpm, factor, f"{s:.6f}", f"{lo:g}", f"{hi:g}")
    idx = _load_index(cache_dir)
    hit = _cached(idx, key)
    if hit:
        return hit, idx[key]["sha256"], s
    slowed_path, _ = cached_slowed(text, wpm, factor, cache_dir, run, approved)
    slowed, _ = sf.read(slowed_path)
    y = make_played(slowed, s, lo, hi)
    path = os.path.join(cache_dir, key + ".wav")
    sf.write(path, y.astype(np.float32), OUT_SR, subtype="FLOAT")
    idx = _load_index(cache_dir)
    idx[key] = {"path": path, "sha256": sha256_file(path), "text": text, "wpm": wpm,
                "factor": factor, "s_hz": s, "band": [lo, hi], "slowed": slowed_path}
    _save_index(cache_dir, idx)
    return path, idx[key]["sha256"], s


def estimate_runtime_s(played_s: float, n_candidates: int = 4) -> float:
    """Played duration + countdown + baseline + tail + transcription (estimate)."""
    return played_s + COUNTDOWN_S + BASELINE_S + TAIL_S + n_candidates * TRANSCRIBE_S_EACH
