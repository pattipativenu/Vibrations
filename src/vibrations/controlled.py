"""Controlled real run (spec loopback-pipeline, task 7): silent1, A1, A2, silent2, B at 40x.

The decision test. Playback is reached only through `run_controlled`, which itself checks
the software-control gate (Req 9.5) and the one-variable rule (Req 14.3) before the first
call to `hw.play`. No microphone is used; capture is the accelerometer only.
"""
from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np
import soundfile as sf

from vibrations import reconstruct as R
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import source as S
from vibrations import swcontrol as SW
from vibrations import tone_response as tr

ORDER = (("silent1", None), ("A1", "A"), ("A2", "A"), ("silent2", None), ("B", "B"))
VOLUME = 100
COUNTDOWN_S, BASELINE_S, TAIL_S = 3.0, 5.0, 3.0
SCOPE = ("loopback self-test, one MacBook Air M4, one sentence pair, one speaking rate, "
         "shift derived from one sweep per amplitude")
NOT_GENERAL = ("covers one device, one session and one sweep per amplitude; "
               "not proof of a general method")


class GateClosed(RuntimeError):
    """No saved software-control outcome with signal observed for these settings."""


@dataclass(frozen=True)
class ControlledPlan:
    surface: str
    sw: SW.Plan
    run_variables: RN.RunVariables
    previous_run: str
    previous_notes: tuple
    change: dict           # check_one_variable result
    primary_axis: str = Sc.PRIMARY_AXIS


def run_variables_for(sw: SW.Plan, surface: str) -> RN.RunVariables:
    lo, hi = sw.shift.slowed_band(sw.factor)
    return RN.RunVariables(sw.shift.s_hz(sw.factor), sw.shift.f_lo, sw.shift.f_hi,
                           sw.shift.speech_lo, sw.shift.speech_hi, [lo, hi], sw.factor,
                           S.PLAYBACK_PEAK, VOLUME, surface)


def build_plan(surface: str, sw: SW.Plan = SW.Plan(), root: str = RN.ROOT,
               slice_root: str = RN.SLICE_ROOT) -> ControlledPlan:
    """Declare everything before any playback. Refuses factor != 40 (Req 1.6)."""
    if sw.factor != S.FACTOR:
        raise RN.PlanRefused(f"the controlled run uses the fixed {S.FACTOR}x factor, "
                             f"not {sw.factor}")
    rv = run_variables_for(sw, surface)
    prev_path, prev_rv, notes = RN.previous_real_run(root, slice_root)
    change = RN.check_one_variable(prev_rv, rv)
    return ControlledPlan(surface, sw, rv, prev_path, tuple(notes), change)


def estimate_runtime_s(played_s: dict) -> float:
    total = 0.0
    for label, key in ORDER:
        total += S.estimate_runtime_s(played_s["A" if key is None else key])
    return total


def _std_mg(a: np.ndarray) -> dict:
    if len(a) < 2:
        return {ax: None for ax in tr.AXES}
    return {ax: float(a[:, k].std() * 1e3) for k, ax in enumerate(tr.AXES)}


def run_controlled(plan: ControlledPlan, hw: tr.Hardware | None = None,
                   root: str = RN.ROOT, cache_dir: str = S.CACHE_DIR,
                   run: Callable = subprocess.run, log: Callable[[str], None] = print,
                   recon_fn: Callable | None = None, extra_manifest: dict | None = None) -> dict:
    """`recon_fn(label, key, t, xyz, marks, params, played) -> (cands, extra_manifest, fs)`
    replaces the reconstruction (wiener-inverse-run). Only wiener_run passes it, after its own
    pinned-previous-run and one-variable checks; without it the behaviour is unchanged."""
    hw = hw or tr.Hardware()   # raises RealHardwareInTests under pytest, before any check or play
    # Checks repeated here so no caller can reach play without them.
    if plan.sw.factor != S.FACTOR:
        raise RN.PlanRefused("controlled run must use 40x")
    if recon_fn is None:
        prev_path, prev_rv, _ = RN.previous_real_run(root, RN.SLICE_ROOT if root == RN.ROOT
                                                     else os.path.join(root, "..", "slice"))
        RN.check_one_variable(prev_rv, plan.run_variables)
    ok, why = SW.gate_ok(plan.sw, root, cache_dir, run)
    if not ok:
        raise GateClosed(why)
    if run is subprocess.run:
        from vibrations import transcribe as T
        T.check_whisper()
    played, s = SW.played_files(plan.sw, cache_dir, run)
    durations = {k: sf.info(v[0]).duration for k, v in played.items()}
    log(f"microphone: OFF (never used). Shift s = {s:+.2f} Hz ({S.SHIFT_NOTE}).")
    log("Enable Do Not Disturb. Hands off the laptop until the run ends.")
    log(f"Estimated runtime {estimate_runtime_s(durations) / 60:.1f} min.")
    params = R.ReconParams(s_hz=s, f_lo=plan.sw.shift.f_lo, f_hi=plan.sw.shift.f_hi,
                           speech_lo_hz=plan.sw.shift.speech_lo / plan.sw.factor,
                           speech_hi_hz=plan.sw.shift.speech_hi / plan.sw.factor)
    sentences = dict(plan.sw.sentences)
    cfg = tr.SweepConfig()
    results, run_dirs = [], {}
    for label, key in ORDER:
        results.append(_one_run(label, key, plan, hw, played, s, params, sentences, cfg, root,
                                run, log, run_dirs, recon_fn, extra_manifest))
    return _summary(plan, results, run_dirs, root, log)


def _one_run(label, key, plan, hw, played, s, params, sentences, cfg, root, run, log,
             run_dirs, recon_fn=None, extra_manifest=None, no_play_on_silent=False):
    from vibrations import transcribe as T
    rd = RN.new_run_dir(label, "real", root=root)
    run_dirs[label] = rd
    file_key = "silence" if key is None else key
    RN.update_manifest(
        rd, text=sentences.get(key, "(silence)"), wpm=plan.sw.wpm, factor=plan.sw.factor,
        shift_params=plan.sw.shift.record(plan.sw.factor), primary_axis=plan.primary_axis,
        played_wav={"path": played[file_key][0], "sha256": played[file_key][1]},
        run_variables=plan.run_variables.record(), previous_real_run=plan.previous_run,
        changed_variables=plan.change["changed_variables"],
        change_groups=plan.change["groups"],
        uncounted_changes=plan.change["uncounted_changes"],
        provenance_of_s=plan.change["provenance_of_s"],
        one_variable_caveat=plan.change["one_variable_caveat"],
        unverified=list(plan.previous_notes) + list(plan.change.get("notes", [])),
        factor_approval="default 40x", normalization_rule=Sc.NORMALIZATION_RULE,
        scope=SCOPE, model=hw.model())
    if extra_manifest:
        RN.update_manifest(rd, **extra_manifest)
    timings = {}
    before = hw.audio_state()
    tr.check_playback_preconditions(before)
    if not hw.imu_available():
        raise tr.SensorMissing("SPU accelerometer not available; nothing played")
    cap = None
    marks = {}
    try:
        hw.set_volume(VOLUME)
        used = hw.audio_state()
        tr.check_playback_preconditions(used)
        RN.update_manifest(rd, audio_before=before, audio_used=used)
        for i in range(int(COUNTDOWN_S), 0, -1):
            log(f"  {label}: hands off... {i}")
            hw.sleep(1.0)
        cap = hw.capture_factory()
        if not cap.start(tr.FIRST_SAMPLE_TIMEOUT_S):
            raise tr.SensorDataError("no sensor samples within 5 s of capture start")
        hw.sleep(BASELINE_S)
        marks["play_start"] = cap.mark()
        t0 = time.time()
        if no_play_on_silent and key is None:
            # Req 10.3: a confirmatory silent run makes no play call; keep the reference-length
            # window by waiting the reference WAV's duration instead.
            hw.sleep(sf.info(played[file_key][0]).duration)
        else:
            hw.play(played[file_key][0])
        timings["playback_s"] = round(time.time() - t0, 2)
        marks["play_end"] = cap.mark()
        hw.sleep(TAIL_S)
    except BaseException as e:
        if cap is not None:
            cap.stop()
        _restore(hw, before)
        arr = cap.array() if cap is not None else np.zeros((0, 4))
        _save_sensor(rd, arr, marks)
        RN.set_status(rd, RN.STATUS_INCOMPLETE, f"{type(e).__name__}: {e}")
        raise
    cap.stop()
    _restore(hw, before)
    arr = cap.array()
    sensor = _save_sensor(rd, arr, marks)
    problem = None
    try:
        problem = tr.validity_problem(arr[:, 0], cfg)
    except tr.SensorDataError as e:
        problem = str(e)
    if problem:
        RN.update_manifest(rd, sensor=sensor, recon={}, transcripts={}, wer=None,
                           timings_s=timings)
        RN.set_status(rd, RN.STATUS_INVALID, problem)
        log(f"  {label}: INVALID ({problem}); not transcribed")
        return {"label": label, "ref_key": key, "invalid": problem}
    a, b = marks["play_start"], marks["play_end"]
    t1 = time.time()
    if recon_fn is None:
        cands, fs = R.reconstruct(arr[a:b, 0], arr[a:b, 1:4], params)
    else:
        cands, extra, fs = recon_fn(label, key, arr[a:b, 0], arr[a:b, 1:4], marks, params,
                                    played)
        RN.update_manifest(rd, **extra)
    names = tuple(cands) if recon_fn is not None else R.CANDIDATES
    R.write_recon(rd, label, cands, params)
    timings["reconstruct_s"] = round(time.time() - t1, 2)
    m = RN.read_manifest(rd)
    tx, texts = {}, {}
    t2 = time.time()
    for c in names:
        p = os.path.join(rd, m["recon"][f"{label}_{c}"]["path"])
        tx[c] = T.transcribe(p, rd, vad=True, run=run)
        tx[c]["label"] = ("primary" if c == plan.primary_axis else
                          "diagnostic candidate" if recon_fn is None else Sc.EXPLORATORY)
        texts[c] = tx[c]["text"]
    pz = os.path.join(rd, m["recon"][f"{label}_{plan.primary_axis}"]["path"])
    vad_off = T.transcribe(pz, rd, vad=False, run=run)
    timings["transcribe_s"] = round(time.time() - t2, 2)
    other_key = next((k for k in sentences if k != key), key)
    wer = ({c: Sc.score(texts[c], sentences[key], sentences[other_key])
            for c in names} if key else None)
    RN.update_manifest(
        rd, sensor=dict(sensor, fs_hz=fs), transcripts=tx,
        transcript_vad_off_diagnostic=vad_off, wer=wer,
        silent_words=({c: Sc.word_count(texts[c]) for c in names}
                      if key is None else None), timings_s=timings)
    RN.set_status(rd, RN.STATUS_COMPLETE)
    pa = plan.primary_axis
    log(f"  {label} [real] {pa}: vad={tx[pa]['vad_segments']} text={texts[pa]!r}")
    return {"label": label, "ref_key": key, "texts": texts}


def _restore(hw, before):
    if before.get("volume") is not None:
        hw.set_volume(before["volume"])


def _save_sensor(rd, arr, marks) -> dict:
    path = os.path.join(rd, "sensor.csv")
    with open(path, "w") as f:
        f.write("t_s,x_g,y_g,z_g\n")
        for r in arr:
            f.write(f"{r[0]:.9f},{r[1]:.8f},{r[2]:.8f},{r[3]:.8f}\n")
    a = marks.get("play_start", len(arr))
    sensor = {"csv": "sensor.csv", "n": int(len(arr)),
              "duration_s": float(arr[-1, 0] - arr[0, 0]) if len(arr) > 1 else 0.0,
              "fs_hz": tr.measured_fs(arr[:, 0]) if len(arr) > 1 else 0.0,
              "baseline_std_mg": _std_mg(arr[:a, 1:4]), "marks": marks}
    RN.update_manifest(rd, sensor=sensor)
    return sensor


def _summary(plan, results, run_dirs, root, log) -> dict:
    invalid = [r["label"] for r in results if "invalid" in r]
    out = {"kind": "real", "scope": SCOPE, "primary_axis": plan.primary_axis,
           "run_dirs": run_dirs, "one_variable_caveat": plan.change["one_variable_caveat"],
           "changed_variables": plan.change["changed_variables"],
           "uncounted_changes": plan.change["uncounted_changes"],
           "provenance_of_s": plan.change["provenance_of_s"]}
    if invalid:
        out.update(result="not evaluated", reason=f"invalid runs: {invalid}")
    else:
        rules = Sc.signal_rules(results, plan.primary_axis)
        a1 = next(r for r in results if r["label"] == "A1")["texts"][plan.primary_axis]
        a2 = next(r for r in results if r["label"] == "A2")["texts"][plan.primary_axis]
        out.update(result=rules["result"], rules=rules["rules"], not_met=rules["not_met"],
                   exploratory=rules["exploratory"],
                   repeat_agreement_a1_a2_norm_wer=Sc.repeat_agreement(a1, a2),
                   per_candidate=rules["per_candidate"])
        if rules["result"] == Sc.SIGNAL:
            out["limits"] = NOT_GENERAL
    d = RN.new_run_dir("controlled_summary", "real", root=root)
    RN.update_manifest(d, summary=out)
    RN.set_status(d, RN.STATUS_COMPLETE)
    RN.update_manifest(d, run_variables="n/a (summary)")
    out["summary_dir"] = d
    log(f"[real] result on {plan.primary_axis}: {out['result']}. {plan.change['one_variable_caveat']}.")
    return out
