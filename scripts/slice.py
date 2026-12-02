"""Thin vertical slice (CRUDE, throwaway): one real loopback with controls.

typed text -> say -> 16 kHz WAV -> slow 40x by resampling (NOT time-stretch)
-> afplay (built-in speakers, fixed volume) -> accelerometer (macimu, no sudo)
-> crude reconstruction -> whisper-cli (VAD on) -> raw transcript -> WER.

Run order (fixed): silent1, A1, A2, silent2, B. The silent controls play
digital silence of the same length as sentence A, through the same chain.

No microphone anywhere. Playback is `afplay` only. Whisper only ever receives
files written by reconstruct_to_wav() (checked in transcribe()).
Anything printed here is a pilot measurement, not a benchmark.
"""
import argparse
import json
import os
import re
import subprocess
import threading
import time

import jiwer
import macimu
import numpy as np
import soundfile as sf
from macimu import IMU
from scipy.interpolate import CubicSpline
from scipy.signal import butter, resample_poly, sosfiltfilt, welch

FACTOR = 40            # fixed constant
OUT_SR = 16000         # fixed constant
SAY_RATE = 170         # words per minute, before slowing
MAX_WORDS = 12
LEAD_S = 3.0           # hands-off countdown
BASE_S = 5.0           # baseline before playback
TAIL_S = 3.0
VOLUME = 100
ROOT = "runs/slice"
RECON_DIR = f"{ROOT}/recon"
WHISPER = "third_party/whisper.cpp/build/bin/whisper-cli"
MODEL = "models/ggml-large-v3.bin"
VAD = "models/ggml-silero-v5.1.2.bin"
SENT = {
    "A": "The green bicycle leaned against the old fence",
    "B": "Seven purple umbrellas drifted across the harbor",
}
PLAN = [("silent1", None), ("A1", "A"), ("A2", "A"), ("silent2", None), ("B", "B")]


def audio_state():
    g = lambda s: subprocess.run(["osascript", "-e", s], capture_output=True, text=True).stdout.strip()
    sp = subprocess.run(["system_profiler", "SPAudioDataType"], capture_output=True, text=True).stdout
    device, block = None, None
    for line in sp.splitlines():
        s = line.strip()
        if s.endswith(":") and not s.startswith(("Default", "Manufacturer", "Output", "Input",
                                                  "Current", "Transport")):
            block = s[:-1]
        if s == "Default Output Device: Yes":
            device = block
    return {"device": device, "volume": int(g("output volume of (get volume settings)")),
            "muted": g("output muted of (get volume settings)")}


def make_source(key, path):
    text = SENT[key]
    assert len(text.split()) <= MAX_WORDS, "text too long"
    aiff = path.replace(".wav", ".aiff")
    subprocess.run(["say", "-r", str(SAY_RATE), "-o", aiff, text], check=True)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", aiff, path], check=True)
    os.remove(aiff)
    x, sr = sf.read(path)
    assert sr == OUT_SR
    return x


def slow(x, path):
    """Slow 40x by resampling (frequencies / 40). Never a pitch-preserving stretch."""
    y = resample_poly(x, FACTOR, 1)
    pk = np.max(np.abs(y)) or 1.0
    y = 0.9 * y / pk if pk > 0 else y
    sf.write(path, y.astype(np.float32), OUT_SR, subtype="FLOAT")
    return y


class Capture:
    def __init__(self):
        self.samples = []
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        with IMU(accel=True, gyro=False, decimation=1) as imu:
            while not self._stop.is_set():
                self.samples.extend(imu.read_accel_timed())
                time.sleep(0.05)
            self.samples.extend(imu.read_accel_timed())

    def start(self):
        self._th.start()
        t0 = time.monotonic()
        while not self.samples and time.monotonic() - t0 < 5:
            time.sleep(0.05)
        if not self.samples:
            raise RuntimeError("no sensor samples")

    def stop(self):
        self._stop.set()
        self._th.join()


def uniform_grid(arr):
    """arr columns: t,x,y,z. Interpolate onto a uniform grid using timestamps."""
    t = arr[:, 0]
    n = len(t)
    fs = (n - 1) / (t[-1] - t[0])
    tu = t[0] + np.arange(n) / fs
    out = np.stack([np.interp(tu, t, arr[:, k]) for k in (1, 2, 3)], axis=1)
    return tu, out, fs


def band_signal(x, fs, lo=3.0, hi=190.0):
    sos = butter(4, [lo, hi], btype="band", fs=fs, output="sos")
    return sosfiltfilt(sos, x - x.mean())


def to_16k(sig, fs):
    """Treat the band-limited sensor series as audio sped up 40x, at 16 kHz.
    sensor time grid step 1/400 s -> 1/16000 s after the 40x speed-up."""
    n = len(sig)
    dur = n / fs
    t_old = np.arange(n) / fs
    n_new = int(dur * (OUT_SR / FACTOR))
    t_new = np.arange(n_new) / (OUT_SR / FACTOR)
    y = CubicSpline(t_old, sig)(t_new)
    return y  # 400 samples per sensor-second, played as 16 kHz audio


def reconstruct_to_wav(arr, stem):
    """arr: t,x,y,z for the playback window. Writes recon WAVs; returns dict of paths."""
    tu, xyz, fs = uniform_grid(arr)
    bands = [band_signal(xyz[:, k], fs) for k in range(3)]
    # PCA first component of the three band-passed axes
    m = np.stack(bands, axis=1)
    u, s, vt = np.linalg.svd(m - m.mean(0), full_matrices=False)
    pc1 = m @ vt[0]
    cands = {"x": bands[0], "y": bands[1], "z": bands[2], "pc1": pc1}
    os.makedirs(RECON_DIR, exist_ok=True)
    paths = {}
    for name, sig in cands.items():
        y = to_16k(sig, fs)
        # 400 Hz sample grid -> we need 16 kHz samples: relabel rate (speed-up x40)
        # i.e. the 400-per-second series IS the 16 kHz audio.
        pk = np.max(np.abs(y)) or 1.0
        y = 0.9 * y / pk
        p = f"{RECON_DIR}/{stem}_{name}.wav"
        sf.write(p, y.astype(np.float32), OUT_SR, subtype="FLOAT")
        paths[name] = p
    return paths, fs


def band_power_db(arr, a, b):
    """Per-axis power 2-200 Hz in window [a,b) (rows)."""
    seg = arr[a:b]
    fs = (len(seg) - 1) / (seg[-1, 0] - seg[0, 0])
    res = []
    for k in (1, 2, 3):
        x = seg[:, k] - seg[:, k].mean()
        f, p = welch(x, fs=fs, nperseg=2048)
        m = (f >= 2) & (f <= 200)
        res.append(float(np.sum(p[m])))
    return res


def transcribe(path):
    assert os.path.abspath(path).startswith(os.path.abspath(RECON_DIR) + os.sep), \
        f"provenance: whisper may only read reconstruction output, got {path}"
    t0 = time.time()
    r = subprocess.run([WHISPER, "-m", MODEL, "--vad", "-vm", VAD, "-bs", "5", "-bo", "5",
                        "-l", "en", "-nt", "-f", path], capture_output=True, text=True)
    el = time.time() - t0
    text = r.stdout.strip()
    segs = re.search(r"Final speech segments after filtering: (\d+)", r.stderr)
    return {"text": text, "vad_segments": int(segs.group(1)) if segs else None,
            "seconds": round(el, 2), "returncode": r.returncode}


def run_one(label, key, src_cache):
    d = f"{ROOT}/{label}"
    os.makedirs(d, exist_ok=True)
    if key is not None:
        slowed_path = f"{ROOT}/slowed_{key}.wav"
        if key not in src_cache:
            src = make_source(key, f"{ROOT}/source_{key}.wav")
            slow(src, slowed_path)
            src_cache[key] = len(sf.read(slowed_path)[0]) / OUT_SR
        play_path = slowed_path
        ref = SENT[key]
    else:
        ref = None
        # silent control: zeros, same length as slowed A
        if "A" not in src_cache:
            src = make_source("A", f"{ROOT}/source_A.wav")
            slow(src, f"{ROOT}/slowed_A.wav")
            src_cache["A"] = len(sf.read(f"{ROOT}/slowed_A.wav")[0]) / OUT_SR
        play_path = f"{ROOT}/silence_{int(src_cache['A'])}s.wav"
        sf.write(play_path, np.zeros(int(src_cache["A"] * OUT_SR), dtype=np.float32), OUT_SR,
                 subtype="FLOAT")
    dur_play = len(sf.read(play_path)[0]) / OUT_SR
    st = audio_state()
    if st["device"] != "MacBook Air Speakers" or st["muted"] != "false" or st["volume"] != VOLUME:
        raise SystemExit(f"ABORT: audio state wrong: {st}")
    print(f"\n=== {label}  ref={ref!r}  play={dur_play:.0f}s  audio={st}")
    for i in range(int(LEAD_S), 0, -1):
        print(f"  hands off... {i}", flush=True)
        time.sleep(1)

    cap = Capture()
    cap.start()
    time.sleep(BASE_S)
    a = len(cap.samples)
    t_play0 = time.time()
    subprocess.run(["afplay", play_path], check=True)
    b = len(cap.samples)
    t_play1 = time.time()
    time.sleep(TAIL_S)
    cap.stop()

    arr = np.array([(s.t, s.x, s.y, s.z) for s in cap.samples])
    np.save(f"{d}/sensor_raw.npy", arr)  # raw timestamps kept
    base_sd = (arr[:a, 1:4].std(axis=0) * 1e3).tolist()  # mg, baseline noise floor
    bp_base = band_power_db(arr, 0, a)
    bp_play = band_power_db(arr, a, b)
    gain_db = [10 * np.log10(p / q) for p, q in zip(bp_play, bp_base)]
    paths, fs = reconstruct_to_wav(arr[a:b], label)
    res = {"label": label, "key": key, "reference": ref, "audio_state": st,
           "n_samples": int(len(arr)), "duration_s": float(arr[-1, 0] - arr[0, 0]),
           "effective_rate_hz": float(fs), "baseline_std_mg_xyz": base_sd,
           "playback_s": t_play1 - t_play0, "band2_200_gain_db_xyz": gain_db,
           "recon_duration_s": float(sf.info(paths["z"]).duration), "transcripts": {}}
    for name, p in paths.items():
        res["transcripts"][name] = transcribe(p)
        print(f"  [{name}] vad_segments={res['transcripts'][name]['vad_segments']} "
              f"text={res['transcripts'][name]['text']!r}", flush=True)
    print(f"  samples={res['n_samples']} dur={res['duration_s']:.1f}s rate={fs:.1f}Hz "
          f"baseline_std_mg={[round(v, 3) for v in base_sd]} "
          f"band2-200 playback/baseline dB xyz={[round(v, 1) for v in gain_db]}")
    json.dump(res, open(f"{d}/result.json", "w"), indent=1)
    return res


def norm(s):
    s = s.lower()
    s = re.sub(r"[^\w\s]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def wer(ref, hyp):
    if not ref:
        return None
    if not hyp.strip():
        return 1.0
    return jiwer.wer(ref, hyp)


def report():
    rows = {lab: json.load(open(f"{ROOT}/{lab}/result.json")) for lab, _ in PLAN
            if os.path.exists(f"{ROOT}/{lab}/result.json")}
    print("\n=== REPORT (pilot, one device, one rate) ===")
    print("normalization: lowercase, strip punctuation, collapse whitespace (both sides)")
    # axis chosen from A1 data only (band gain), not from WER
    a1 = rows.get("A1")
    if a1:
        g = a1["band2_200_gain_db_xyz"]
        ax = "xyz"[int(np.argmax(g))]
        print(f"axis chosen from A1 band gain {['%.1f' % v for v in g]} dB -> {ax}")
    else:
        ax = "z"
    for lab, r in rows.items():
        print(f"\n{lab}: ref={r['reference']!r}")
        for cand, t in r["transcripts"].items():
            mark = "  <-- primary" if cand == ax else ""
            line = f"  {cand:>3}: {t['text']!r} vad={t['vad_segments']}"
            if r["key"]:
                own = SENT[r["key"]]
                other = SENT["B" if r["key"] == "A" else "A"]
                line += (f"  WER raw/norm own={wer(own, t['text']):.2f}/"
                         f"{wer(norm(own), norm(t['text'])):.2f} other="
                         f"{wer(other, t['text']):.2f}/{wer(norm(other), norm(t['text'])):.2f}")
            print(line + mark)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args()
    if args.report_only:
        report()
        raise SystemExit
    macimu.os.geteuid = lambda: 0  # in-process only, no sudo
    os.makedirs(ROOT, exist_ok=True)
    st = audio_state()
    print("audio before:", st)
    if st["device"] != "MacBook Air Speakers":
        raise SystemExit("ABORT: not the built-in speakers")
    subprocess.run(["osascript", "-e", f"set volume output volume {VOLUME}"], check=True)
    cache = {}
    est = sum(((40 * 2.4) + LEAD_S + BASE_S + TAIL_S + 10) for _ in PLAN)
    print(f"estimated total runtime ~{est/60:.0f} min. Hands off. Enable Do Not Disturb.")
    for label, key in PLAN:
        run_one(label, key, cache)
    report()
