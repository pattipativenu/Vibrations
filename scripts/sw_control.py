"""Software-only squeeze/unsqueeze control (THROWAWAY). Everything here is SIMULATED.

Question answered: can the existing reconstruction code (scripts/slice.py, imported
unchanged) turn a clean simulated accelerometer signal back into audio Whisper reads?
If not, the code is at fault regardless of hardware.

Method (no playback, no sensor, no microphone):
  1. Take the slowed WAV that was actually played in the slice (runs/slice/slowed_A.wav,
     slowed_B.wav; made by slice.slow(), 40x by resampling).
  2. Simulate sensor sampling: low-pass at 380 Hz, then interpolate at the REAL sensor
     timestamps of the matching slice run (A1 for A, B for B, silent1 for silence),
     starting 5 s into the capture (slice.BASE_S), like the real playback window.
  3. Put the signal on z. Stage C0: no noise (x = y = 0, z = -1 g + signal).
     Stage C1: Gaussian noise on all axes at CHOSEN in-band SNRs.
     Stage C2: the real recording of that run as noise, signal at CHOSEN in-band SNRs.
  4. slice.reconstruct_to_wav(window, "sw_<stage>_<case>") -> runs/slice/recon/sw_*.wav
     slice.transcribe() (VAD on) and a VAD-off diagnostic; WER via slice.wer/slice.norm.

C0 counts as failed if any of the slice's agreed control rules fail: silence gives words,
or a sentence's normalized WER against its own reference is not lower than against the
other sentence. On C0 failure the script stops before C1/C2.

Usage:
  uv run python scripts/sw_control.py --stage C0
  uv run python scripts/sw_control.py --stage C1   (only after C0 is reviewed)
Writes runs/slice/recon/sw_*.wav and runs/slice/sw_control_<stage>.json.
"""
import argparse
import json
import os
import subprocess
import sys

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfiltfilt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slice as sl  # noqa: E402  (scripts/slice.py, unchanged)

CASES = {  # case -> (slowed wav or None for silence, real run for timestamps/noise, reference)
    "A": ("runs/slice/slowed_A.wav", "A1", "A"),
    "B": ("runs/slice/slowed_B.wav", "B", "B"),
    "silence": (None, "silent1", None),
}
CHOSEN_SNR_DB = [20.0, 10.0, 0.0]   # chosen, not measured
LP_HZ = 380.0
SIG_G = 1e-3                        # chosen signal scale for C0 (irrelevant after normalization)
SEED = 0


def slowed_signal(path, dur_s):
    if path is None:
        return np.zeros(int(dur_s * sl.OUT_SR)), sl.OUT_SR
    x, sr = sf.read(path)
    assert sr == sl.OUT_SR
    sos = butter(8, LP_HZ, btype="low", fs=sr, output="sos")
    return sosfiltfilt(sos, x), sr


def window_rows(arr, dur_s):
    t0 = arr[0, 0] + sl.BASE_S
    m = (arr[:, 0] >= t0) & (arr[:, 0] < t0 + dur_s)
    return np.where(m)[0], t0


def band_power(sig, fs):
    return float(np.mean(sl.band_signal(sig, fs) ** 2))


def simulate(case, stage, snr_db, rng):
    wav, run, _ = CASES[case]
    real = np.load(f"runs/slice/{run}/sensor_raw.npy")
    dur = sf.info(wav).duration if wav else sf.info("runs/slice/slowed_A.wav").duration
    rows, t0 = window_rows(real, dur)
    w = real[rows].copy()
    x, sr = slowed_signal(wav, dur)
    s = np.interp(w[:, 0] - t0, np.arange(len(x)) / sr, x, left=0.0, right=0.0)
    fs = sl.uniform_grid(w)[2]
    if stage == "C0":
        w[:, 1] = 0.0
        w[:, 2] = 0.0
        w[:, 3] = -1.0 + SIG_G * s
        return w, None
    if stage == "C1":
        noise = rng.normal(0.0, 1e-3, size=(len(w), 3))
        w[:, 1:4] = noise + np.array([0.0, 0.0, -1.0])
    # C2 keeps the real recording in w[:, 1:4] as noise
    pn = band_power(w[:, 3] - w[:, 3].mean(), fs)
    ps = band_power(s, fs) if np.any(s) else 0.0
    k = np.sqrt(pn * 10 ** (snr_db / 10) / ps) if ps > 0 else 0.0  # silence: s = 0
    w[:, 3] = w[:, 3] + k * s
    return w, float(k)


def vad_off(path):
    assert os.path.abspath(path).startswith(os.path.abspath(sl.RECON_DIR) + os.sep)
    r = subprocess.run([sl.WHISPER, "-m", sl.MODEL, "-bs", "5", "-bo", "5", "-l", "en", "-nt",
                        "-f", path], capture_output=True, text=True)
    return " ".join(r.stdout.split())


def score(text, ref_key):
    if ref_key is None:
        return None
    own, other = sl.SENT[ref_key], sl.SENT["B" if ref_key == "A" else "A"]
    return {"own_raw": sl.wer(own, text), "own_norm": sl.wer(sl.norm(own), sl.norm(text)),
            "other_raw": sl.wer(other, text), "other_norm": sl.wer(sl.norm(other), sl.norm(text))}


def run_stage(stage):
    rng = np.random.default_rng(SEED)
    snrs = [None] if stage == "C0" else CHOSEN_SNR_DB
    rows = []
    for snr in snrs:
        for case, (_, run, ref) in CASES.items():
            w, k = simulate(case, stage, snr, rng)
            tag = f"sw_{stage}_{case}" + ("" if snr is None else f"_snr{snr:+.0f}")
            paths, fs = sl.reconstruct_to_wav(w, tag)
            for cand in ("x", "y", "z", "pc1"):
                t = sl.transcribe(paths[cand])
                rows.append({"label": "simulated", "stage": stage, "case": case,
                             "snr_db_chosen": snr, "candidate": cand, "file": paths[cand],
                             "timestamps_from": run, "rows": int(len(w)), "fs_hz": fs,
                             "vad_segments": t["vad_segments"], "text_vad_on": t["text"],
                             "text_vad_off_diagnostic": vad_off(paths[cand]),
                             "wer": score(t["text"], ref), "signal_scale": k})
                r = rows[-1]
                print(f"[simulated] {stage} {case:7s} snr(chosen)={snr} {cand:>3}: "
                      f"vad={r['vad_segments']} on={r['text_vad_on']!r} "
                      f"off={r['text_vad_off_diagnostic']!r} wer={r['wer']}", flush=True)
    out = f"runs/slice/sw_control_{stage}.json"
    json.dump(rows, open(out, "w"), indent=1)
    print(f"saved {out}")
    return rows


def c0_failed(rows):
    z = {r["case"]: r for r in rows if r["candidate"] == "z"}
    reasons = []
    if z["silence"]["text_vad_on"].strip():
        reasons.append("silence produced words")
    for c in ("A", "B"):
        w = z[c]["wer"]
        if not w["own_norm"] < w["other_norm"]:
            reasons.append(f"{c}: own normalized WER {w['own_norm']:.2f} not below "
                           f"other {w['other_norm']:.2f}")
    return reasons


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["C0", "C1", "C2"], required=True)
    args = ap.parse_args()
    rows = run_stage(args.stage)
    if args.stage == "C0":
        reasons = c0_failed(rows)
        print("C0 (simulated): " + ("FAILED: " + "; ".join(reasons) if reasons
                                    else "passed the slice control rules on the z candidate"))
        print("Stopping. C1/C2 are run only after review.")


if __name__ == "__main__":
    main()
