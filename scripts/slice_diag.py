"""Diagnostics on the slice runs (throwaway). Not a pass/fail test.

1. VAD-off Whisper on the reconstructed files (only to see whether VAD hid anything).
2. Cross-correlation between the PLAYED slowed waveform and the sensor signal
   (5-75 Hz band), versus the same measurement for the silent controls and for
   the wrong reference. A real loopback should show a clear correlation peak at a
   small positive lag for the right reference only.
"""
import glob
import json
import os
import subprocess

import numpy as np
import soundfile as sf
from scipy.signal import butter, correlate, correlation_lags, sosfiltfilt

ROOT = "runs/slice"
BASE_S = 5.0


def load_run(label):
    arr = np.load(f"{ROOT}/{label}/sensor_raw.npy")
    t = arr[:, 0]
    fs = (len(t) - 1) / (t[-1] - t[0])
    tu = t[0] + np.arange(len(t)) / fs
    xyz = np.stack([np.interp(tu, t, arr[:, k]) for k in (1, 2, 3)], axis=1)
    return tu, xyz, fs


def ref_at(path, tu, t_play0):
    r, sr = sf.read(path)
    sos = butter(4, 100, btype="low", fs=sr, output="sos")
    r = sosfiltfilt(sos, r)
    tr = np.arange(len(r)) / sr
    x = np.interp(tu - t_play0, tr, r, left=0.0, right=0.0)
    return x


def xcorr_peak(sig, ref, fs, maxlag_s=3.0):
    sos = butter(4, [5, 75], btype="band", fs=fs, output="sos")
    s = sosfiltfilt(sos, sig - sig.mean())
    r = sosfiltfilt(sos, ref - ref.mean())
    s = (s - s.mean()) / (s.std() + 1e-12)
    r = (r - r.mean()) / (r.std() + 1e-12)
    c = correlate(s, r, mode="full", method="fft") / len(s)
    lags = correlation_lags(len(s), len(r), mode="full") / fs
    near = np.abs(lags) <= maxlag_s
    far = (np.abs(lags) >= 10) & (np.abs(lags) <= 60)
    i = np.argmax(np.abs(c[near]))
    peak = float(c[near][i])
    lag = float(lags[near][i])
    null99 = float(np.percentile(np.abs(c[far]), 99))
    return peak, lag, null99


def main():
    labels = ["silent1", "A1", "A2", "silent2", "B"]
    print("== cross-correlation, 5-75 Hz, lags within +-3 s ==")
    print("peak rho (lag s) | null99 (|rho| at lags 10-60 s) ; per axis x/y/z")
    for lab in labels:
        tu, xyz, fs = load_run(lab)
        t_play0 = tu[0] + BASE_S
        for refkey in ("A", "B"):
            ref = ref_at(f"{ROOT}/slowed_{refkey}.wav", tu, t_play0)
            out = []
            for k in range(3):
                pk, lag, nl = xcorr_peak(xyz[:, k], ref, fs)
                out.append(f"{pk:+.3f}({lag:+.2f}) | {nl:.3f}")
            print(f"{lab:8s} ref={refkey}: " + " ; ".join(out))
    print("\n== VAD-OFF Whisper on reconstructed files (diagnostic only) ==")
    for lab in labels:
        for cand in ("x", "y", "z", "pc1"):
            p = f"{ROOT}/recon/{lab}_{cand}.wav"
            r = subprocess.run(["third_party/whisper.cpp/build/bin/whisper-cli",
                                "-m", "models/ggml-large-v3.bin", "-bs", "5", "-bo", "5",
                                "-l", "en", "-nt", "-f", p], capture_output=True, text=True)
            print(f"{lab:8s} {cand:>3}: {r.stdout.strip()!r}")


if __name__ == "__main__":
    main()
