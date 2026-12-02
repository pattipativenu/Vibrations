"""Tone check: does a played low-frequency tone show up in the accelerometer?

Plays 20, 50 and 100 Hz tones (30 s each) with `afplay` on the built-in
speakers at one fixed output volume, while capturing the accelerometer.
Silent baselines are captured before and after. Reports per-axis spectral
peaks against the local noise floor and against the baselines.

No microphone is used. Playback is `afplay` only. Sensor access uses macimu 0.2.0
with its root check patched in-process (no sudo; see docs/phase0).

Hands off the laptop while this runs (about 2.5 minutes).
"""
import argparse
import csv
import json
import os
import subprocess
import threading
import time

import macimu
import numpy as np
import soundfile as sf
from macimu import IMU
from scipy.signal import welch

SR_OUT = 48000
TONE_S = 30.0
LEAD_S = 2.0
TAIL_S = 3.0
BASE_S = 20.0
TRIM_S = 3.0  # trim from each end of the tone window before analysis
OUT = "runs/tone"


def audio_state():
    vol = subprocess.run(
        ["osascript", "-e", "output volume of (get volume settings)"],
        capture_output=True, text=True).stdout.strip()
    muted = subprocess.run(
        ["osascript", "-e", "output muted of (get volume settings)"],
        capture_output=True, text=True).stdout.strip()
    sp = subprocess.run(["system_profiler", "SPAudioDataType"],
                        capture_output=True, text=True).stdout
    device = None
    block = None
    for line in sp.splitlines():
        s = line.strip()
        if s.endswith(":") and not s.startswith(("Default", "Manufacturer", "Output",
                                                  "Input", "Current", "Transport")):
            block = s[:-1]
        if s == "Default Output Device: Yes":
            device = block
    return {"device": device, "volume": int(vol), "muted": muted}


def make_tone(f, path):
    t = np.arange(int(SR_OUT * TONE_S)) / SR_OUT
    x = 0.9 * np.sin(2 * np.pi * f * t)
    n = int(0.5 * SR_OUT)
    ramp = np.linspace(0, 1, n)
    x[:n] *= ramp
    x[-n:] *= ramp[::-1]
    sf.write(path, x.astype(np.float32), SR_OUT, subtype="FLOAT")


class Capture:
    def __init__(self):
        self.samples = []
        self._stop = threading.Event()
        self._imu = None
        self._th = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        with IMU(accel=True, gyro=False, decimation=1) as imu:
            self._imu = imu
            while not self._stop.is_set():
                self.samples.extend(imu.read_accel_timed())
                time.sleep(0.05)
            self.samples.extend(imu.read_accel_timed())

    def start(self):
        self._th.start()
        t0 = time.monotonic()
        while not self.samples and time.monotonic() - t0 < 5:
            time.sleep(0.05)

    def stop(self):
        self._stop.set()
        self._th.join()

    def mark(self):
        return len(self.samples)


def psd_of(arr, start, end, fs_hint=805.0):
    seg = arr[start:end]
    t = seg[:, 0]
    fs = (len(t) - 1) / (t[-1] - t[0])
    out = []
    for ax in (1, 2, 3):
        x = seg[:, ax] - seg[:, ax].mean()
        f, p = welch(x, fs=fs, nperseg=4096, noverlap=2048, detrend="linear")
        out.append(p)
    return f, np.array(out), fs


def window(arr, a, b, trim):
    t0 = arr[a, 0] + trim
    t1 = arr[b - 1, 0] - trim
    i0 = a + int(np.searchsorted(arr[a:b, 0], t0))
    i1 = a + int(np.searchsorted(arr[a:b, 0], t1))
    return i0, i1


def db(x):
    return 10 * np.log10(x)


def analyze(arr, segs, freqs):
    print("\n=== analysis (Welch PSD, nperseg=4096) ===")
    base_psds = []
    for name in ("baseline_before", "baseline_after"):
        a, b = segs[name]
        i0, i1 = window(arr, a, b, 2.0)
        f, p, fs = psd_of(arr, i0, i1)
        base_psds.append(p)
        rms = arr[i0:i1, 1:4].std(axis=0) * 1e3
        print(f"{name}: n={i1-i0} fs={fs:.1f} Hz  std mg x/y/z = "
              f"{rms[0]:.3f}/{rms[1]:.3f}/{rms[2]:.3f}")
    base = np.maximum(base_psds[0], base_psds[1])  # conservative: max of the two
    results = {}
    for fq in freqs:
        a, b = segs[f"tone_{fq}"]
        i0, i1 = window(arr, a, b, TRIM_S)
        f, p, fs = psd_of(arr, i0, i1)
        rms = arr[i0:i1, 1:4].std(axis=0) * 1e3
        print(f"\n-- {fq} Hz tone: n={i1-i0} fs={fs:.1f} Hz  std mg x/y/z = "
              f"{rms[0]:.3f}/{rms[1]:.3f}/{rms[2]:.3f}")
        results[fq] = {}
        for k, axn in enumerate("xyz"):
            row = []
            for h, label in ((1, "f"), (2, "2f"), (3, "3f")):
                fc = fq * h
                if fc >= 0.9 * fs / 2:
                    continue
                m = (f >= fc - 0.5) & (f <= fc + 0.5)
                pk = p[k][m].max()
                fpk = f[m][p[k][m].argmax()]
                nb = ((f >= fc - 10) & (f <= fc + 10) &
                      ((f < fc - 2) | (f > fc + 2)) & (f > 1.0))
                local = np.median(p[k][nb])
                bmax = base[k][m].max()
                snr_local = db(pk / local)
                snr_base = db(pk / bmax)
                row.append((label, fpk, snr_local, snr_base))
            results[fq][axn] = row
            txt = "  ".join(f"{lb}@{fp:6.2f}Hz: {sl:+5.1f} dB vs local, {sb:+5.1f} dB vs baseline"
                            for lb, fp, sl, sb in row)
            print(f"   axis {axn}: {txt}")
        # strongest bins anywhere 1-300 Hz on best axis, vs baseline
        for k, axn in enumerate("xyz"):
            m = (f > 1.0) & (f < 300)
            ratio = db(p[k][m] / np.maximum(base[k][m], 1e-30))
            top = np.argsort(ratio)[-3:][::-1]
            print(f"   axis {axn} top3 bins vs baseline: " +
                  ", ".join(f"{f[m][i]:.1f}Hz {ratio[i]:+.1f}dB" for i in top))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--volume", type=int, default=75)
    ap.add_argument("--freqs", default="20,50,100")
    ap.add_argument("--analyze-only", default=None, help="path prefix of saved run")
    args = ap.parse_args()
    freqs = [int(x) for x in args.freqs.split(",")]
    os.makedirs(OUT, exist_ok=True)

    if args.analyze_only:
        arr = np.loadtxt(args.analyze_only + ".csv", delimiter=",", skiprows=1)
        segs = {k: tuple(v) for k, v in json.load(open(args.analyze_only + ".json"))["segs"].items()}
        analyze(arr, segs, freqs)
        return

    macimu.os.geteuid = lambda: 0  # in-process only, no sudo

    st = audio_state()
    print("audio state before:", st)
    if st["device"] != "MacBook Air Speakers":
        raise SystemExit(f"ABORT: default output is {st['device']!r}, not the built-in speakers")
    if st["muted"] != "false":
        raise SystemExit("ABORT: output is muted")
    subprocess.run(["osascript", "-e", f"set volume output volume {args.volume}"], check=True)
    st2 = audio_state()
    print("audio state used  :", st2)
    print("Reminder: close notifications / enable Do Not Disturb. Hands off the laptop.")

    paths = {}
    for fq in freqs:
        paths[fq] = f"{OUT}/tone_{fq}.wav"
        make_tone(fq, paths[fq])

    for i in (3, 2, 1):
        print(f"starting in {i} ...", flush=True)
        time.sleep(1)

    cap = Capture()
    cap.start()
    segs = {}
    t_start = time.time()

    def baseline(name):
        a = cap.mark()
        time.sleep(BASE_S)
        segs[name] = (a, cap.mark())
        print(f"{name} done", flush=True)

    baseline("baseline_before")
    for fq in freqs:
        time.sleep(LEAD_S)
        a = cap.mark()
        subprocess.run(["afplay", paths[fq]], check=True)
        b = cap.mark()
        segs[f"tone_{fq}"] = (a, b)
        print(f"tone_{fq} done", flush=True)
        time.sleep(TAIL_S)
    baseline("baseline_after")
    cap.stop()

    arr = np.array([(s.t, s.x, s.y, s.z) for s in cap.samples])
    stamp = time.strftime("%Y%m%d_%H%M%S")
    prefix = f"{OUT}/run_{stamp}"
    with open(prefix + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "x_g", "y_g", "z_g"])
        for r in arr:
            w.writerow([f"{r[0]:.9f}", f"{r[1]:.8f}", f"{r[2]:.8f}", f"{r[3]:.8f}"])
    json.dump({"audio_before": st, "audio_used": st2, "volume": args.volume,
               "segs": segs, "n": len(arr), "wall_s": time.time() - t_start,
               "freqs": freqs}, open(prefix + ".json", "w"), indent=1)
    print(f"saved {prefix}.csv/.json  samples={len(arr)}")
    analyze(arr, segs, freqs)


if __name__ == "__main__":
    main()
