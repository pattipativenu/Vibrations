"""Software-only precheck (spec wiener-inverse-run, task 5). No hardware, no sensor.

Does NOT use a real Frozen_H. It applies a fixed non-flat synthetic H to a clean simulated z
capture of the shifted Played_WAVs, adds saved silent-run noise at a chosen SNR, estimates H from
a simulated chirp calibration built with the same synthetic H and noise, then inverts with the
same Wiener formula, the 0.5 gate and the Lambda_Rule. It passes only if the Signal_Rules are met
on z and a pure-noise negative control does not meet them. Every attempt is saved to a new file;
earlier attempts are never overwritten.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from typing import Callable

import numpy as np
import soundfile as sf

from vibrations import calibration as CAL
from vibrations import reconstruct as R
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import source as S
from vibrations import transcribe as T
from vibrations import wiener as W

PRECHECK_SNR_DB = 10.0
SWEEP_SNRS_DB = (5.0, 0.0, -5.0)
FS = 805.0
SOURCE_FILES = ("wiener.py", "wiener_precheck.py", "reconstruct.py")
DEFAULT_NOISE = (RN.PINNED_PREVIOUS_RUN["silent1"] + "/sensor.csv",
                 RN.PINNED_PREVIOUS_RUN["silent2"] + "/sensor.csv")
LABEL = "simulated; noise from saved silent captures, not the calibration silent segment"
SWEEP_LABEL = "simulated, SNR chosen"
# Fixed non-flat synthetic H spec (chosen values, written to the gate file before the run).
SYNTH = {"bump_db": 6.0, "bump_hz": 100.0, "dip_db": -9.0, "dip_hz": 125.0,
         "tilt_db": -3.0, "delay_s": 0.012}


def synthetic_h(f: np.ndarray, spec: dict = SYNTH) -> np.ndarray:
    f = np.asarray(f, dtype=float)
    mag_db = (spec["bump_db"] * np.exp(-((f - spec["bump_hz"]) ** 2) / (2 * 8.0 ** 2))
              + spec["dip_db"] * np.exp(-((f - spec["dip_hz"]) ** 2) / (2 * 6.0 ** 2))
              + spec["tilt_db"] * (f - W.BAND[0]) / (W.BAND[1] - W.BAND[0]))
    mag = 10 ** (mag_db / 20)
    phase = -2 * np.pi * f * spec["delay_s"]
    return mag * np.exp(1j * phase)


def _src_sha() -> dict:
    here = os.path.dirname(os.path.abspath(__file__))
    return {m: W.sha256_file(os.path.join(here, m)) for m in SOURCE_FILES}


def _params_sha(params: dict) -> str:
    core = {k: params[k] for k in ("synthetic_h", "snr_db", "noise_paths", "wrap_offsets",
                                   "seed", "source_sha256")}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()


def _load_noise(paths) -> np.ndarray:
    chunks = []
    for p in paths:
        arr = np.loadtxt(p, delimiter=",", skiprows=1, ndmin=2)
        chunks.append(arr[:, 3] - arr[:, 3].mean())
    return np.concatenate(chunks)


def _apply_synth(x: np.ndarray, fs: float, spec: dict) -> np.ndarray:
    xb = W._bandpass(np.asarray(x, dtype=float), fs)
    X = np.fft.rfft(xb)
    f = np.fft.rfftfreq(len(xb), 1 / fs)
    return np.fft.irfft(X * synthetic_h(f, spec), n=len(xb))


def _band_power(x, fs):
    return float(np.mean(W._bandpass(x, fs) ** 2))


def _scaled_noise(sig_band_power, noise, fs, snr_db):
    pn = _band_power(noise, fs)
    if pn <= 0:
        return noise
    k = np.sqrt(sig_band_power / (pn * 10 ** (snr_db / 10)))
    return k * noise


def _sim_calibration(tmp_root, spec, noise_stream, seed):
    """Build a simulated calibration dir from the synthetic H and the precheck noise."""
    rng = np.random.default_rng(seed)
    chirp = CAL.make_chirp(dur_s=8.0)
    d = RN.new_run_dir("sim_cal", "calibration", root=tmp_root)
    sf.write(os.path.join(d, "chirp.wav"), chirp, S.OUT_SR, subtype="FLOAT")
    fs = FS
    blocks, segs, idx, off = [], {}, 0, 0

    def take(n):
        nonlocal off
        seg = np.resize(noise_stream[off:], n) if off + n > len(noise_stream) else \
            noise_stream[off:off + n]
        off = (off + n) % max(len(noise_stream), 1)
        return seg.copy()

    nsil = int(21.0 * fs)
    blocks.append(-1.0 + take(nsil))
    segs["silent"] = [0, nsil]
    idx = nsil
    t_rep = np.arange(int(8.0 * fs)) / fs
    x_sensor = W.to_sensor_grid(chirp, t_rep, 0.0)
    y_clean = _apply_synth(x_sensor, fs, spec)
    for r in range(1, 6):
        lead = int(2.0 * fs)
        blocks.append(-1.0 + take(lead)); idx += lead
        a = idx
        lag = 6 + r
        n = len(y_clean) + lag
        blk = -1.0 + take(n)
        blk[lag:lag + len(y_clean)] += y_clean + _scaled_noise(
            _band_power(y_clean, fs), take(len(y_clean)), fs, 20.0)
        blocks.append(blk); idx += n
        segs[f"repeat_{r}"] = [a, idx]
        tail = int(1.0 * fs)
        blocks.append(-1.0 + take(tail)); idx += tail
    z = np.concatenate(blocks)
    t = 1000.0 + np.arange(len(z)) / fs
    with open(os.path.join(d, "sensor.csv"), "w") as f:
        f.write("t_s,x_g,y_g,z_g\n")
        for row in np.column_stack([t, np.zeros_like(z), np.zeros_like(z), z]):
            f.write(f"{row[0]:.9f},{row[1]:.8f},{row[2]:.8f},{row[3]:.8f}\n")
    RN.update_manifest(d, stimulus={"path": "chirp.wav"}, segments=segs,
                       sensor={"csv": "sensor.csv"},
                       run_variables={"surface": "sim", "volume": 100, "peak": 0.9})
    RN.set_status(d, RN.STATUS_COMPLETE)
    return d


def _sim_capture(played, fs, spec, noise, snr_db, with_signal):
    n = int(len(played) / S.OUT_SR * fs)
    t = 1000.0 + np.arange(n) / fs
    x = W.to_sensor_grid(played, t, t[0])
    y = _apply_synth(x, fs, spec) if with_signal else np.zeros(n)
    nz = _scaled_noise(_band_power(x, fs) if with_signal else 1.0,
                       np.resize(noise, n), fs, snr_db)
    z = -1.0 + y + nz
    return t, np.column_stack([np.zeros(n), np.zeros(n), z])


def _transcribe_set(sim_root, fh, noise, spec, snr_db, run, stem_prefix, with_signal):
    runs_for_rules = []
    p = R.ReconParams(s_hz=73.75, f_lo=50.0, f_hi=180.0, speech_lo_hz=7.5, speech_hi_hz=75.0)
    played = {}
    for key, text in (("A", Sc.SENTENCES["A"]), ("B", Sc.SENTENCES["B"])):
        pth, _, _ = S.cached_played(text, 170, run=run)
        played[key] = sf.read(pth)[0]
    played["silence"] = np.zeros(len(played["A"]), dtype=np.float32)
    for label, ref in (("silence", None), ("A", "A"), ("B", "B")):
        t, xyz = _sim_capture(played["A" if label == "silence" else label], FS, spec, noise,
                              snr_db, with_signal and label != "silence")
        rd = RN.new_run_dir(f"{stem_prefix}_{label}", "simulated", root=sim_root)
        cands, _, _ = W.reconstruct_wiener(t, xyz, played["A" if label == "silence" else label],
                                           fh, p, marks={"play_start": 0})
        R.write_recon(rd, f"{stem_prefix}_{label}", cands, p)
        m = RN.read_manifest(rd)
        zp = os.path.join(rd, m["recon"][f"{stem_prefix}_{label}_z"]["path"])
        tx = T.transcribe(zp, rd, vad=True, run=run)
        runs_for_rules.append({"label": label, "ref_key": ref,
                               "texts": {"z": tx["text"]}})
    return Sc.signal_rules(runs_for_rules, "z", candidates=("z",))


def run_precheck(root: str = RN.ROOT, snr_db: float = PRECHECK_SNR_DB, sweep=SWEEP_SNRS_DB,
                 noise_paths=None, seed: int = 0, run: Callable = subprocess.run,
                 log: Callable[[str], None] = print) -> dict:
    noise_paths = list(noise_paths) if noise_paths is not None else list(DEFAULT_NOISE)
    gate_dir = os.path.join(root, "wiener_precheck")
    os.makedirs(gate_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1e6) % 1000000:06d}"
    params = {"synthetic_h": dict(SYNTH), "snr_db": snr_db, "noise_paths": noise_paths,
              "wrap_offsets": {"A": 0, "B": 1, "silence": 2}, "seed": seed,
              "source_sha256": _src_sha(), "label": LABEL}
    params["params_sha256"] = _params_sha(params)
    gate_file = os.path.join(gate_dir, f"gate_{stamp}.json")
    with open(gate_file, "w") as f:                       # params saved BEFORE any input is built
        json.dump(params, f, indent=1)

    noise = _load_noise(noise_paths)
    sim_root = os.path.join(gate_dir, f"sim_{stamp}")
    cal = _sim_calibration(sim_root, SYNTH, noise, seed)
    fh = W.estimate_frozen_h(cal)

    main = _transcribe_set(sim_root, fh, noise, SYNTH, snr_db, run, "pc", with_signal=True)
    neg = _transcribe_set(sim_root, fh, noise, SYNTH, snr_db, run, "neg", with_signal=False)
    neg_met = neg["result"] == Sc.SIGNAL
    passed = (main["result"] == Sc.SIGNAL) and not neg_met

    out = dict(params, gate_file=gate_file, result=main["result"], rules=main["rules"],
               not_met=main["not_met"], negative_control_met_rules=neg_met, passed=passed)
    with open(gate_file, "w") as f:
        json.dump(out, f, indent=1)
    log(f"[{LABEL}] gating SNR {snr_db:+g} dB: {'PASS' if passed else 'FAIL'}; "
        f"rules {main['rules']}; negative control met rules={neg_met}")

    by_snr = {}
    for s in sweep:
        m = _transcribe_set(sim_root, fh, noise, SYNTH, s, run, f"sw{s:g}", with_signal=True)
        by_snr[str(float(s))] = {"result": m["result"], "rules": m["rules"],
                                 "not_met": m["not_met"]}
        log(f"[{SWEEP_LABEL}] SNR {s:+g} dB: {m['result']}")
    with open(os.path.join(gate_dir, f"sweep_{stamp}.json"), "w") as f:
        json.dump({"label": SWEEP_LABEL, "by_snr": by_snr, "gate_file": gate_file}, f, indent=1)
    out["sweep"] = by_snr
    return out


def precheck_ok(root: str = RN.ROOT) -> tuple[bool, str]:
    """True only if a saved gating attempt passed with SNR == PRECHECK_SNR_DB and its params
    hash and source hashes still match. Never reads the sweep files."""
    gate_dir = os.path.join(root, "wiener_precheck")
    files = sorted(__import__("glob").glob(os.path.join(gate_dir, "gate_*.json")))
    for gf in files:
        d = json.load(open(gf))
        if not d.get("passed") or d.get("snr_db") != PRECHECK_SNR_DB:
            continue
        if d.get("params_sha256") != _params_sha(d):
            continue
        if d.get("source_sha256") != _src_sha():
            continue
        return True, gf
    return False, f"no valid passing precheck in {gate_dir}"
