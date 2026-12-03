"""Realistic software check (spec loopback-pipeline, Req 16). Diagnostic only, never a gate.

The Played_WAV is shaped by the z-axis amplitude response estimated from the 0.9 sweep
(assumes a linear response, UNVERIFIED), sampled at real sensor timestamps, and mixed with
noise taken from the real silent runs at chosen SNRs. Everything is labelled "simulated"
and "SNR chosen". No playback, no sensor, no microphone, no gate writes.
"""
from __future__ import annotations

import json
import os
from typing import Callable

import numpy as np
import soundfile as sf

from vibrations import reconstruct as R
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import source as S
from vibrations import swcontrol as SW
from vibrations import tone_response as tr

SWEEP_09 = "runs/tone_sweep/run_20261202_185643_a0.9"
NOISE_RUNS = ("runs/slice/silent1/sensor_raw.npy", "runs/slice/silent2/sensor_raw.npy")
SNRS_DB = (10.0, 5.0, 0.0, -5.0)
RESPONSE_NOTE = ("response modelled from a 10 Hz tone sweep (z snr_base_dB, linear "
                 "interpolation in dB between grid points, amplitude = 10^(dB/20)); "
                 "UNVERIFIED against the real path")
START_S = SW.START_S


def z_response_db(sweep_prefix: str = SWEEP_09) -> tuple[np.ndarray, np.ndarray]:
    """Grid frequencies and the z-axis peak-over-baseline in dB from the 0.9 sweep."""
    res = tr.analyse_run(sweep_prefix)
    pts = sorted((r.f_hz, r.snr_base_db) for r in res if r.axis == "z")
    return np.array([f for f, _ in pts]), np.array([d for _, d in pts])


def shape_by_response(x: np.ndarray, sr: int, grid: np.ndarray, gain_db: np.ndarray) -> np.ndarray:
    """Multiply each FFT bin by the interpolated response (dB), relative to its max."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    g = np.interp(f, grid, gain_db, left=gain_db[0], right=gain_db[-1]) - gain_db.max()
    return np.fft.irfft(X * 10 ** (g / 20), n=len(x))


def _band_power(x: np.ndarray, fs: float, lo: float, hi: float) -> float:
    return float(np.mean(R._bandpass(x, lo, hi, fs) ** 2)) if len(x) > 50 else 0.0


def simulate_realistic(played: np.ndarray, noise_z: np.ndarray, capture_path: str,
                       snr_db: float, band: tuple[float, float], grid, gain_db,
                       start_s: float = START_S) -> np.ndarray:
    """Rows t,x,y,z: shaped played (signal) + silent-run noise at `snr_db` in `band`, on z."""
    t = np.load(capture_path)[:, 0]
    t0 = t[0] + start_s
    dur = len(played) / S.OUT_SR
    m = (t >= t0) & (t < t0 + dur)
    w = t[m]
    if len(w) < 2:
        raise ValueError(f"{capture_path}: no {dur:.1f}s window")
    shaped = shape_by_response(played, S.OUT_SR, grid, gain_db)
    sig = np.interp(w - t0, np.arange(len(shaped)) / S.OUT_SR, shaped, left=0.0, right=0.0)
    noise = noise_z[:len(w)] if len(noise_z) >= len(w) else np.resize(noise_z, len(w))
    fs = tr.measured_fs(w)
    ps, pn = _band_power(sig, fs, *band), _band_power(noise, fs, *band)
    k = np.sqrt(ps / (pn * 10 ** (snr_db / 10))) if pn > 0 and ps > 0 else 0.0
    z = -1.0 + 1e-3 * sig + k * (noise - noise.mean())   # -1 g gravity + signal + scaled noise
    return np.column_stack([w, np.zeros_like(w), np.zeros_like(w), z])


def run_realistic(factor: int = S.FACTOR, wpm: int = 170, snrs=SNRS_DB,
                  root: str = RN.ROOT, cache_dir: str = S.CACHE_DIR,
                  run: Callable = None, log: Callable[[str], None] = print) -> dict:
    import subprocess
    from vibrations import transcribe as T
    run = run or subprocess.run
    if run is subprocess.run:
        T.check_whisper()
    plan = SW.Plan(wpm=wpm, factor=factor, factor_approved=(factor != S.FACTOR))
    played, s = SW.played_files(plan, cache_dir, run)
    lo, hi = plan.shift.slowed_band(factor)
    played_band = (lo + s, hi + s)
    grid, gain = z_response_db()
    noise = {}
    for lab, cap in (("A", SW.CAPTURES["A"]), ("B", SW.CAPTURES["B"]),
                     ("silence", SW.CAPTURES["silence"])):
        arr = np.load(NOISE_RUNS[0])
        noise[lab] = arr[:, 3]
    params = R.ReconParams(s_hz=s, f_lo=plan.shift.f_lo, f_hi=plan.shift.f_hi,
                           speech_lo_hz=plan.shift.speech_lo / factor,
                           speech_hi_hz=plan.shift.speech_hi / factor,
                           factor=factor, factor_approved=(factor != S.FACTOR))
    sentences = dict(plan.sentences)
    out = {"label": "simulated", "snr_label": "SNR chosen", "factor": factor, "s_hz": s,
           "played_band_hz": [round(x, 2) for x in played_band],
           "response_note": RESPONSE_NOTE, "per_snr": {}}
    for snr in snrs:
        runs_for_rules = []
        for label, key, cap in (("silence", None, SW.CAPTURES["silence"]),
                                ("A", "A", SW.CAPTURES["A"]), ("B", "B", SW.CAPTURES["B"])):
            pl = sf.read(played["silence" if key is None else key][0])[0]
            arr = simulate_realistic(pl, noise[label], cap, snr, played_band, grid, gain)
            rd = RN.new_run_dir(f"rc_F{factor}_snr{snr:+.0f}_{label}", "simulated", root=root)
            cands, fs = R.reconstruct(arr[:, 0], arr[:, 1:4], params)
            R.write_recon(rd, f"rc_{label}", cands, params)
            m = RN.read_manifest(rd)
            p = os.path.join(rd, m["recon"][f"rc_{label}_z"]["path"])
            tx = T.transcribe(p, rd, vad=True, run=run)
            RN.update_manifest(rd, factor_approval="realistic check, not a gate",
                               snr_db_chosen=snr, response_note=RESPONSE_NOTE,
                               label_note="simulated / SNR chosen")
            RN.set_status(rd, RN.STATUS_COMPLETE)
            runs_for_rules.append({"label": label, "ref_key": key,
                                   "texts": {"z": tx["text"], "x": "", "y": "", "pc1": ""}})
            log(f"[simulated/SNR chosen] F{factor} {snr:+.0f}dB {label:7s} z: "
                f"vad={tx['vad_segments']} {tx['text']!r}")
        rules = Sc.signal_rules(runs_for_rules, "z", candidates=("z",), sentences=sentences)
        out["per_snr"][f"{snr:+.0f}"] = {
            "result": rules["result"], "rules": rules["rules"], "not_met": rules["not_met"],
            "A_z": runs_for_rules[1]["texts"]["z"], "B_z": runs_for_rules[2]["texts"]["z"],
            "silence_words": Sc.word_count(runs_for_rules[0]["texts"]["z"])}
    d = os.path.join(root, "realistic")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, f"F{factor}.json"), "w") as f:
        json.dump(out, f, indent=1)
    return out
