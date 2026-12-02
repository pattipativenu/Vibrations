"""Req 13 diagnostic (loopback-pipeline): band energy of the earlier slice, read-only.

Reads only saved files. No playback, no sensor, no osascript, no microphone.
  - runs/slice/{silent1,A1,A2,silent2,B}/sensor_raw.npy and result.json
  - runs/slice/slowed_A.wav, runs/slice/slowed_B.wav
Writes docs/phase0/slice_energy_diagnostic.md. Numbers only, no interpretation.

Usage: uv run python scripts/slice_energy_diag.py
"""
import json
import os

import numpy as np
import soundfile as sf
from scipy.signal import welch

from vibrations.tone_response import AXES, measured_fs, window_psd

ROOT = "runs/slice"
RUNS = ["silent1", "A1", "A2", "silent2", "B"]
SILENT = ["silent1", "silent2"]
PLAYED = ["A1", "A2", "B"]
BASE_S = 5.0                 # scripts/slice.py BASE_S
BANDS = [(7.5, 75.0), (7.5, 85.0), (50.0, 180.0)]
SPLIT = [("below 50 Hz", 0.0, 50.0), ("50-180 Hz", 50.0, 180.0), ("above 180 Hz", 180.0, None)]
OUT = "docs/phase0/slice_energy_diagnostic.md"


def band_power(f, p, lo, hi):
    m = (f >= lo) & (f <= hi)
    return float(np.sum(p[m]))


def sensor_band_powers(run):
    arr = np.load(f"{ROOT}/{run}/sensor_raw.npy")
    res = json.load(open(f"{ROOT}/{run}/result.json"))
    t = arr[:, 0]
    t0 = t[0] + BASE_S
    m = (t >= t0) & (t < t0 + res["playback_s"])
    fs = measured_fs(t)
    f, p = window_psd(t[m], arr[m, 1:4], fs, 2048)
    return {"fs": fs, "n_window": int(m.sum()), "playback_s": res["playback_s"],
            "bp": {(ax, b): band_power(f, p[k], *b) for k, ax in enumerate(AXES) for b in BANDS}}


def wav_split(path):
    x, sr = sf.read(path)
    f, p = welch(x, fs=sr, window="hann", nperseg=1 << 16, noverlap=1 << 15, detrend="linear")
    keep = f > 0                       # above DC
    f, p = f[keep], p[keep]
    total = float(np.sum(p))
    out = []
    for name, lo, hi in SPLIT:          # [lo, hi): each bin counted exactly once
        m = (f >= lo) & (f < hi) if hi is not None else (f >= lo)
        out.append((name, 100.0 * float(np.sum(p[m])) / total))
    return sr, len(x) / sr, f[1] - f[0], out


def db(x):
    return 10 * np.log10(x)


def main():
    S = {r: sensor_band_powers(r) for r in RUNS}
    L = ["# Slice band-energy diagnostic (Req 13, loopback-pipeline)", "",
         "Real data. Read-only: saved files only, no playback, no sensor. Numbers only, no "
         "interpretation.", "",
         "- Source files: `runs/slice/{silent1,A1,A2,silent2,B}/sensor_raw.npy` and "
         "`result.json`; `runs/slice/slowed_A.wav`, `runs/slice/slowed_B.wav`.",
         f"- Playback window: from {BASE_S:g} s after the first timestamp, lasting "
         "`playback_s` from `result.json`. **Approximate, +-0.1 s** (`scripts/slice.py` "
         "did not save playback indices).",
         "- Band power: Welch PSD (regrid at measured fs, nperseg 2048, noverlap 1024, Hann, "
         "linear detrend; `tone_response.window_psd`) summed over the band, in g^2/Hz x bins.",
         "- Reference: mean of the two silent runs' band power for the same axis and band. "
         "Values are 10 log10(run / silent mean) in dB.",
         "- Conditions of the slice (from `result.json`): volume 100, unshifted 40x, peak 0.9. "
         "Surface and placement: unknown (UNVERIFIED, not logged).", "",
         "## Windows", "", "| Run | fs (Hz) | playback_s | samples in window |",
         "|---|---|---|---|"]
    for r in RUNS:
        L.append(f"| {r} | {S[r]['fs']:.2f} | {S[r]['playback_s']:.2f} | {S[r]['n_window']} |")
    L += ["", "## Band power relative to the mean of the silent runs (dB)", ""]
    hdr = " | ".join(f"{ax} {lo:g}-{hi:g}" for ax in AXES for lo, hi in BANDS)
    L += [f"| Run | {hdr} |", "|---|" + "---|" * (len(AXES) * len(BANDS))]
    for r in RUNS:
        cells = []
        for ax in AXES:
            for b in BANDS:
                ref = np.mean([S[q]["bp"][(ax, b)] for q in SILENT])
                cells.append(f"{db(S[r]['bp'][(ax, b)] / ref):+.2f}")
        tag = " (silent)" if r in SILENT else ""
        L.append(f"| {r}{tag} | " + " | ".join(cells) + " |")
    L += ["", "Absolute band power of the silent mean (g^2/Hz summed over bins), for scale:", "",
          f"| | {hdr} |", "|---|" + "---|" * (len(AXES) * len(BANDS)),
          "| silent mean | " + " | ".join(
              f"{np.mean([S[q]['bp'][(ax, b)] for q in SILENT]):.3e}"
              for ax in AXES for b in BANDS) + " |", ""]
    L += ["## Energy split of the slowed source files", "",
          "PSD (Welch, nperseg 65536, Hann, linear detrend) above DC up to Nyquist; "
          "percent of total.", "",
          "| File | sr (Hz) | duration (s) | bin (Hz) | below 50 Hz | 50-180 Hz | above 180 Hz | sum |",
          "|---|---|---|---|---|---|---|---|"]
    for key in ("A", "B"):
        path = f"{ROOT}/slowed_{key}.wav"
        sr, dur, df, parts = wav_split(path)
        v = [p for _, p in parts]
        L.append(f"| `{path}` | {sr} | {dur:.2f} | {df:.4f} | {v[0]:.2f}% | {v[1]:.2f}% | "
                 f"{v[2]:.4f}% | {sum(v):.2f}% |")
    L.append("")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
