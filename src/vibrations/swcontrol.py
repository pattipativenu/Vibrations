"""Software-only shifted control (spec loopback-pipeline, task 6). SIMULATED.

The shifted Played_WAV is sampled at the real timestamps of a saved capture from this
device, placed on z (x = y = 0, D3), and passed through the same reconstruction,
transcription and scoring code as a real run. No afplay, no sensor, no osascript, no
microphone. Its saved outcome is the gate that real playback requires (Req 9.5).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import soundfile as sf

from vibrations import reconstruct as R
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import source as S
from vibrations import transcribe as T

GATE_DIR = os.path.join(RN.ROOT, "sw_gate")
SIM_SCALE_G = 1e-3          # chosen (D3); irrelevant after normalization
START_S = 5.0               # scripts/slice.py BASE_S: playback began 5 s into the capture
CAPTURES = {"A": "runs/slice/A1/sensor_raw.npy", "B": "runs/slice/B/sensor_raw.npy",
            "silence": "runs/slice/A1/sensor_raw.npy"}
RULE_NOTE = ("Software control: rule (a) applied to one silent input instead of two; "
             "rules (b) and (c) applied to one run of A and one run of B; the A1/A2 "
             "repeat-agreement value was not computed.")


@dataclass(frozen=True)
class Plan:
    wpm: int = 170
    factor: int = S.FACTOR
    shift: S.ShiftParams = field(default_factory=S.ShiftParams)
    sentences: tuple = (("A", Sc.SENTENCES["A"]), ("B", Sc.SENTENCES["B"]))
    captures: tuple = tuple(sorted(CAPTURES.items()))
    factor_approved: bool = False   # Factor_Exploration_Approval, needed if factor != 40

    def factor_note(self) -> str:
        return "default 40x" if self.factor == S.FACTOR else RN.FACTOR_APPROVAL


def simulate(played: np.ndarray, capture_path: str, start_s: float = START_S) -> np.ndarray:
    """Rows t,x,y,z: `played` (at 16 kHz) sampled at the capture's real timestamps."""
    t = np.load(capture_path)[:, 0]
    t0 = t[0] + start_s
    dur = len(played) / S.OUT_SR
    w = t[(t >= t0) & (t < t0 + dur)]
    if len(w) < 2 or w[-1] - t0 < dur - 0.1:
        raise ValueError(f"{capture_path} has no {dur:.1f} s window after {start_s:g} s")
    z = -1.0 + SIM_SCALE_G * np.interp(w - t0, np.arange(len(played)) / S.OUT_SR, played)
    return np.column_stack([w, np.zeros_like(w), np.zeros_like(w), z])


def played_files(plan: Plan, cache_dir: str = S.CACHE_DIR, run: Callable = subprocess.run):
    """{"A": (path, sha), "B": (...), "silence": (...)} plus s. Silence = zeros, A's length."""
    out = {}
    s = None
    for key, text in plan.sentences:
        p, h, s = S.cached_played(text, plan.wpm, plan.shift, plan.factor, cache_dir, run,
                                  plan.factor_approved)
        out[key] = (p, h)
    n = sf.info(out["A"][0]).frames
    sp = os.path.join(cache_dir, f"silence_{n}.wav")
    if not os.path.exists(sp):
        sf.write(sp, np.zeros(n, dtype=np.float32), S.OUT_SR, subtype="FLOAT")
    out["silence"] = (sp, S.sha256_file(sp))
    return out, s


def gate_key(plan: Plan, played: dict) -> str:
    rec = {"shift_params": plan.shift.record(plan.factor), "sentences": list(plan.sentences),
           "wpm": plan.wpm, "factor": plan.factor,
           "played_sha256": {k: v[1] for k, v in sorted(played.items())},
           "captures": dict(plan.captures)}
    return hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest()[:32], rec


def run_software_control(plan: Plan = Plan(), root: str = RN.ROOT,
                         cache_dir: str = S.CACHE_DIR, run: Callable = subprocess.run,
                         log: Callable[[str], None] = print) -> dict:
    if run is subprocess.run:
        T.check_whisper()
    played, s = played_files(plan, cache_dir, run)
    key, key_rec = gate_key(plan, played)
    caps = dict(plan.captures)
    params = R.ReconParams(s_hz=s, f_lo=plan.shift.f_lo, f_hi=plan.shift.f_hi,
                           speech_lo_hz=plan.shift.speech_lo / plan.factor,
                           speech_hi_hz=plan.shift.speech_hi / plan.factor,
                           factor=plan.factor, factor_approved=plan.factor_approved)
    sentences = dict(plan.sentences)
    runs_for_rules, details = [], {}
    for label, ref_key in (("silence", None), ("A", "A"), ("B", "B")):
        rd = RN.new_run_dir(f"sw_{label}", "simulated", root=root)
        arr = simulate(sf.read(played[label][0])[0], caps[label])
        cands, fs = R.reconstruct(arr[:, 0], arr[:, 1:4], params)
        R.write_recon(rd, f"sw_{label}", cands, params)
        m = RN.read_manifest(rd)
        tx, txd = {}, {}
        for c in R.CANDIDATES:
            p = os.path.join(rd, m["recon"][f"sw_{label}_{c}"]["path"])
            tx[c] = T.transcribe(p, rd, vad=True, run=run)
            txd[c] = T.transcribe(p, rd, vad=False, run=run)
            log(f"[simulated] {label:7s} {c:>3}: vad={tx[c]['vad_segments']} "
                f"on={tx[c]['text']!r} off(diagnostic)={txd[c]['text']!r}")
        texts = {c: tx[c]["text"] for c in R.CANDIDATES}
        runs_for_rules.append({"label": label, "ref_key": ref_key, "texts": texts})
        wer = ({c: Sc.score(texts[c], sentences[ref_key],
                            sentences["B" if ref_key == "A" else "A"]) for c in R.CANDIDATES}
               if ref_key else None)
        RN.update_manifest(
            rd, text=sentences.get(ref_key, "(silence)"), wpm=plan.wpm, factor=plan.factor,
            shift_params={**plan.shift.record(plan.factor), "note": S.SHIFT_NOTE},
            audio_before="n/a (simulated)", audio_used="n/a (simulated)",
            sensor={"timestamps_from": caps[label], "start_s": START_S, "n": int(len(arr)),
                    "duration_s": float(arr[-1, 0] - arr[0, 0]), "fs_hz": fs,
                    "signal": f"z = -1 g + {SIM_SCALE_G:g} g x Played_WAV (chosen), x = y = 0"},
            played_wav={"path": played[label][0], "sha256": played[label][1]},
            transcripts=tx, transcripts_vad_off_diagnostic=txd, wer=wer,
            silent_words=({c: Sc.word_count(texts[c]) for c in R.CANDIDATES}
                          if ref_key is None else None),
            normalization_rule=Sc.NORMALIZATION_RULE, timings_s={},
            model="simulated (no hardware)", primary_axis=Sc.PRIMARY_AXIS,
            run_variables="n/a (simulated)", previous_real_run="n/a (simulated)",
            changed_variables="n/a (simulated)", label_note="simulated",
            factor_approval=plan.factor_note(),
            run_label="exploration" if plan.factor != S.FACTOR else "default factor")
        RN.set_status(rd, RN.STATUS_COMPLETE)
        details[label] = {"run_dir": rd, "texts": texts,
                          "vad_segments": {c: tx[c]["vad_segments"] for c in R.CANDIDATES},
                          "vad_off_diagnostic": {c: txd[c]["text"] for c in R.CANDIDATES},
                          "wer": wer}
    rules = Sc.signal_rules(runs_for_rules)
    outcome = {"label": "simulated", "factor": plan.factor, "s_hz": s,
               "factor_approval": plan.factor_note(), "gate_key": key, "key_fields": key_rec,
               "result": rules["result"], "rules": rules["rules"], "not_met": rules["not_met"],
               "exploratory": rules["exploratory"], "rule_note": RULE_NOTE,
               "primary_axis": rules["primary_axis"], "details": details,
               "normalization_rule": Sc.NORMALIZATION_RULE}
    gd = os.path.join(root, "sw_gate")
    os.makedirs(gd, exist_ok=True)
    with open(os.path.join(gd, f"{key}.json"), "w") as f:
        json.dump(outcome, f, indent=1)
    return outcome


def gate_ok(plan: Plan, root: str = RN.ROOT, cache_dir: str = S.CACHE_DIR,
            run: Callable = subprocess.run) -> tuple[bool, str]:
    """True only if a saved outcome for exactly these settings met the signal rules."""
    played, _ = played_files(plan, cache_dir, run)
    key, _ = gate_key(plan, played)
    p = os.path.join(root, "sw_gate", f"{key}.json")
    if not os.path.exists(p):
        return False, f"no software-control outcome for key {key}"
    o = json.load(open(p))
    if o.get("result") != Sc.SIGNAL:
        return False, f"software-control outcome {key}: {o.get('result')}, not met {o.get('not_met')}"
    return True, key
