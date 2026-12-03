"""Speech-run plumbing for the Wiener-inverse experiment (spec wiener-inverse-run, task 6).

Playback is reached only through `run_wiener`, which checks every prerequisite first: saved
software-precheck pass, saved frozen H, a calibration with matching surface/volume/peak, the
one-variable check against the pinned previous run, the software-control gate, and a written
pre-registration. Hardware is injected; the agent never runs this with real hardware.
"""
from __future__ import annotations
import dataclasses
import json
import os
import subprocess
from dataclasses import asdict, dataclass, field
from typing import Callable
import numpy as np
import soundfile as sf
from scipy import signal
from vibrations import calibration as CAL
from vibrations import controlled as C
from vibrations import mageq as M
from vibrations import reconstruct as R
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import source as S
from vibrations import swcontrol as SW
from vibrations import tone_response as tr
from vibrations import wiener as W

LAMBDA_RULE = "silent calibration segment PSD / Played_WAV PSD; silent runs use sentence A's"
INVERSE = "STFT-domain Wiener on z only; x, y, pc1 previous reconstruction"
ALIGNMENT = ("supervised (matched filter on the known Played_WAV; "
             "would not exist for an unknown source)")
PREREG_NAME = "prereg.json"
FROZEN_NAME = "frozen_h.npz"
_GIT_FIELDS = ("git_commit", "git_dirty")


class PreregViolation(RuntimeError):
    """The pre-registration is missing, was edited, or no longer matches the code constants."""


@dataclass(frozen=True)
class WienerPlan:
    controlled: C.ControlledPlan
    cal_dir: str
    frozen_path: str
    frozen_sha: str
    precheck_file: str
    precheck_ok_fn: Callable = field(repr=False, compare=False, default=None)
    root: str = RN.ROOT


def pinned_surface() -> str:
    """The Previous_Real_Run's recorded surface text (exact, no glob)."""
    return RN.pinned_previous_run()[1].surface


def check_surface_is_pinned(surface: str) -> None:
    why = RN.placeholder_surface(surface)
    if why:
        raise RN.PlanRefused(f"surface and placement description {why}; use the pinned text")
    pinned = pinned_surface()
    if surface != pinned:
        raise RN.PlanRefused("surface text differs from the Previous_Real_Run's recorded text "
                             f"(more than one change would follow); expected exactly: {pinned!r}")


def build_wiener_plan(surface: str, cal_dir: str, sw: SW.Plan = SW.Plan(),
                      root: str = RN.ROOT, precheck_ok: Callable | None = None) -> WienerPlan:
    """Declare everything before any playback; refuse if any prerequisite is missing."""
    if precheck_ok is None:
        from vibrations import wiener_precheck as WP
        precheck_ok = WP.precheck_ok
    why = RN.placeholder_surface(surface)
    if why:
        raise RN.PlanRefused(f"surface and placement description {why}; enter it before the run")
    if sw.factor != S.FACTOR:
        raise RN.PlanRefused(f"the run uses the fixed {S.FACTOR}x factor, not {sw.factor}")
    ok, pc = precheck_ok(root)
    if not ok:
        raise CAL.PrecheckMissing(f"no software-precheck pass; refusing the speech run ({pc})")
    mp = RN.manifest_path(cal_dir)
    if not os.path.exists(mp):
        raise RN.PlanRefused(f"calibration directory {cal_dir} has no manifest")
    m = json.load(open(mp))
    if m.get("kind") != "calibration" or m.get("status") != RN.STATUS_COMPLETE:
        raise RN.PlanRefused(f"{cal_dir} is not a complete calibration run "
                             f"(kind={m.get('kind')}, status={m.get('status')})")
    CAL.check_calibration_matches(cal_dir, surface, C.VOLUME, S.PLAYBACK_PEAK)
    frozen = os.path.join(cal_dir, FROZEN_NAME)
    if not os.path.exists(frozen):
        raise RN.PlanRefused(f"no {FROZEN_NAME} in {cal_dir}; run `freeze` on it first")
    prev_path, prev_rv, notes = RN.pinned_previous_run()
    rv = dataclasses.replace(C.run_variables_for(sw, surface),
                             reconstruction=RN.WIENER_RECONSTRUCTION)
    change = RN.check_one_variable(prev_rv, rv)
    if change["changed_variables"] != ["reconstruction"]:
        raise RN.PlanRefused("the only counted change must be the reconstruction; got "
                             f"{change['changed_variables']}")
    cp = C.ControlledPlan(surface, sw, rv, prev_path, tuple(notes), change)
    return WienerPlan(cp, cal_dir, frozen, W.sha256_file(frozen), str(pc), precheck_ok, root)


def planned_prereg_constants() -> dict:
    """The pre-registered values that come from code constants (no calibration needed)."""
    return {
        "primary_axis": Sc.PRIMARY_AXIS, "signal_rules": "loopback-pipeline Req 11.5 (a)(b)(c)",
        "gate": W.GATE, "band_hz": list(W.BAND), "lag_search_s": W.LAG_SEARCH_S,
        "min_repeat_z": W.MIN_REPEAT_Z, "min_usable_repeats": W.MIN_USABLE_REPEATS,
        "welch": {"window": W.WINDOW, "nperseg": W.NPERSEG, "noverlap": W.NOVERLAP,
                  "detrend": W.DETREND},
        "lambda_rule": LAMBDA_RULE, "inverse": INVERSE,
        "exploratory": {M.NAME: dict(M.MAGEQ)},
    }


def prereg_record(plan: WienerPlan, git: tuple) -> dict:
    prev = RN.pinned_previous_run()[0]
    return {
        **planned_prereg_constants(),
        "frozen_h_sha256": plan.frozen_sha,
        "precheck_file": plan.precheck_file,
        "precheck_sha256": W.sha256_file(plan.precheck_file),
        "previous_real_run": {"summary": prev, "dirs": {k: RN.PINNED_PREVIOUS_RUN[k]
                                                       for k in RN.PINNED_CAPTURES}},
        "calibration_dir": plan.cal_dir, "surface": plan.controlled.surface,
        "laptop_moved": False,
        "git_commit": git[0], "git_dirty": bool(git[1]),
        "written_before_first_playback": True,
    }


def write_or_check_prereg(plan: WienerPlan, git_info: Callable | None = None) -> tuple[str, str]:
    """Write prereg.json next to the frozen H, or confirm an earlier one has identical
    pre-registered values. Returns (path, sha256)."""
    rec = prereg_record(plan, (git_info or _git_info)())
    path = os.path.join(plan.cal_dir, PREREG_NAME)
    if os.path.exists(path):
        old = json.load(open(path))
        strip = lambda d: {k: v for k, v in d.items() if k not in _GIT_FIELDS}
        if strip(old) != strip(rec):
            raise PreregViolation(f"{path} already holds different pre-registered values; "
                                  "it is never rewritten")
        return path, W.sha256_file(path)
    with open(path, "w") as f:
        json.dump(rec, f, indent=1, sort_keys=True)
    return path, W.sha256_file(path)


def verify_prereg(path: str, expected_sha: str, frozen_path: str) -> dict:
    """Refuse (PreregViolation) unless the file is intact and still agrees with the code."""
    if not os.path.exists(path):
        raise PreregViolation(f"{path} is missing")
    if W.sha256_file(path) != expected_sha:
        raise PreregViolation(f"{path} changed after it was written")
    d = json.load(open(path))
    now = {**planned_prereg_constants(),
           "frozen_h_sha256": W.sha256_file(frozen_path) if os.path.exists(frozen_path) else None}
    for k, v in now.items():
        if d.get(k) != v:
            raise PreregViolation(f"pre-registered {k}={d.get(k)!r} differs from now {v!r}")
    return d


def _git_info() -> tuple:
    def g(*a):
        return subprocess.run(["git", *a], capture_output=True, text=True).stdout.strip()
    return g("rev-parse", "HEAD"), bool(g("status", "--porcelain"))


def dry_run_lines(plan: WienerPlan) -> list[str]:
    cp = plan.controlled
    return [
        "DRY RUN: nothing is played, no sensor, no Hardware.",
        f"reconstruction (the one counted change): {cp.run_variables.reconstruction}",
        f"previous real run (pinned): {cp.previous_run}",
        f"change vs previous: {cp.change['one_variable_caveat']}",
        f"disclosure: {cp.change['disclosure']}",
        f"surface: {cp.surface}",
        f"shift s = {cp.run_variables.s_hz:+g} Hz, peak {cp.run_variables.peak}, "
        f"volume {cp.run_variables.volume}, factor {cp.run_variables.factor}x",
        f"primary axis: {cp.primary_axis}; signal rules loopback-pipeline Req 11.5 (a)(b)(c)",
        f"precheck: {plan.precheck_file}",
        f"calibration: {plan.cal_dir}",
        f"frozen_h: {plan.frozen_path} sha256 {plan.frozen_sha}",
        f"prereg: {os.path.join(plan.cal_dir, PREREG_NAME)} (written before the first playback)",
        f"gate {W.GATE}, band {W.BAND[0]}-{W.BAND[1]} Hz, lag window +-{W.LAG_SEARCH_S * 1e3:.0f} ms",
        "files it would write: runs/loopback/<ts>_{silent1,A1,A2,silent2,B}/ "
        "(manifest.json, sensor.csv, recon/*.wav) and a controlled_summary dir with report.txt",
        "software-control gate and Whisper are checked at the start of the real run",
    ]


def run_wiener(plan: WienerPlan, hw: tr.Hardware | None = None, root: str | None = None,
               cache_dir: str = S.CACHE_DIR, run: Callable = subprocess.run,
               log: Callable[[str], None] = print, git_info: Callable | None = None) -> dict:
    root = root or plan.root
    cp = plan.controlled
    # every prerequisite again, before Hardware is built and before the first play
    ok, pc = plan.precheck_ok_fn(root)
    if not ok:
        raise CAL.PrecheckMissing(f"no software-precheck pass ({pc})")
    CAL.check_calibration_matches(plan.cal_dir, cp.surface, C.VOLUME, S.PLAYBACK_PEAK)
    if not os.path.exists(plan.frozen_path) or W.sha256_file(plan.frozen_path) != plan.frozen_sha:
        raise PreregViolation("frozen_h.npz is missing or changed since the plan was built")
    prev_path, prev_rv, _ = RN.pinned_previous_run()
    if RN.check_one_variable(prev_rv, cp.run_variables)["changed_variables"] != ["reconstruction"]:
        raise RN.PlanRefused("the only counted change must be the reconstruction")
    ok, why = SW.gate_ok(cp.sw, root, cache_dir, run)
    if not ok:
        raise C.GateClosed(why)
    if run is subprocess.run:
        from vibrations import transcribe as T
        T.check_whisper()
    pr_path, pr_sha = write_or_check_prereg(plan, git_info)
    hw = hw or tr.Hardware()
    fh = W.load_frozen_h(plan.frozen_path)

    def recon_fn(label, key, t, xyz, marks, params, played):
        verify_prereg(pr_path, pr_sha, plan.frozen_path)       # Req 4.4, before every reconstruction
        ref_key = "A" if key is None else key
        ref, _ = sf.read(played[ref_key][0])
        cands, lags, fs = W.reconstruct_wiener(t, xyz, ref, fh, params, marks)
        cands[M.NAME] = M.reconstruct_mageq(t, xyz, fh, params, lags[0].samples)
        extra = {"lag": asdict(lags[0]), "lag_reference": ref_key,
                 "fixed_lag_samples": int(W.fixed_lag_samples(fh, marks)
                                          - int(marks.get("play_start", 0)))}
        return cands, extra, fs

    extra_manifest = {
        "alignment": ALIGNMENT, "prereg_sha256": pr_sha, "prereg_file": pr_path,
        "frozen_h_sha256": plan.frozen_sha, "calibration_dir": plan.cal_dir,
        "disclosures": [RN.WIENER_DISCLOSURE], "data_label": "real",
        "primary_axis_declared_before_playback": cp.primary_axis,
        "one_variable_caveat": f"{cp.change['one_variable_caveat']}. {RN.WIENER_DISCLOSURE}",
    }
    out = C.run_controlled(cp, hw, root=root, cache_dir=cache_dir, run=run, log=log,
                           recon_fn=recon_fn, extra_manifest=extra_manifest)
    _label_mageq(out)
    report = build_report(out, fh)
    text = format_report(out, report)
    RN.update_manifest(out["summary_dir"], report=report, disclosures=[RN.WIENER_DISCLOSURE])
    with open(os.path.join(out["summary_dir"], "report.txt"), "w") as f:
        f.write(text)
    out["report"], out["report_text"] = report, text
    log(text)
    return out


def _label_mageq(out: dict) -> None:
    """controlled.py labels every non-primary transcript "exploratory only"; z_mageq gets its own
    Requirement 9.4 label."""
    for rd in out.get("run_dirs", {}).values():
        m = RN.read_manifest(rd)
        tx = m.get("transcripts") or {}
        if M.NAME in tx:
            tx[M.NAME]["label"] = M.LABEL
            RN.update_manifest(rd, transcripts=tx,
                               candidate_labels={M.NAME: M.LABEL})


# ---------------------------------------------------------------- report (diagnostics only)
Z_VARIANTS = ("z", "z_prev", "z_fixedlag", M.NAME)
VARIANT_LABELS = {"z": "pre-registered", "z_prev": Sc.EXPLORATORY, "z_fixedlag": Sc.EXPLORATORY,
                  M.NAME: M.LABEL}


def z_variants(out: dict) -> dict:
    """Per-capture table of the z variants and rules (a)(b)(c) per variant. Only z decides."""
    labels = ("silent1", "A1", "A2", "silent2", "B")
    rows, runs = [], []
    for l in labels:
        m = RN.read_manifest(out["run_dirs"][l])
        tx = m.get("transcripts") or {}
        key = None if l.startswith("silent") else l[0]
        runs.append({"label": l, "ref_key": key,
                     "texts": {c: tx.get(c, {}).get("text", "") for c in Z_VARIANTS}})
        for c in Z_VARIANTS:
            t = tx.get(c, {})
            r = {"capture": l, "candidate": c, "label": VARIANT_LABELS[c],
                 "transcript": t.get("text", ""), "vad_segments": t.get("vad_segments")}
            if key is None:
                r["words"] = Sc.word_count(r["transcript"])
            else:
                r.update(Sc.score(r["transcript"], Sc.SENTENCES[key],
                                  Sc.SENTENCES["B" if key == "A" else "A"]))
            rows.append(r)
    rules = []
    for c in Z_VARIANTS:
        e = Sc.evaluate(runs, c)
        rules.append({"candidate": c, "label": VARIANT_LABELS[c], "rules": e["rules"],
                      "meets_rules": not e["not_met"], "not_met": e["not_met"]})
    return {"rows": rows, "rules": rules}


def _capture(rd: str):
    m = RN.read_manifest(rd)
    arr = np.loadtxt(os.path.join(rd, m["sensor"]["csv"]), delimiter=",", skiprows=1, ndmin=2)
    a, b = m["sensor"]["marks"]["play_start"], m["sensor"]["marks"]["play_end"]
    return m, arr[a:b]


def _lag_dict(lg) -> dict:
    d = asdict(lg) if dataclasses.is_dataclass(lg) else dict(lg)
    d.pop("repeat", None)
    return d


def _bins(f, v, lo=W.BAND[0], hi=W.BAND[1]) -> list:
    grid = np.arange(np.ceil(lo), np.floor(hi) + 1)
    return [{"f_hz": float(g), "C": float(np.interp(g, f, v))} for g in grid]


def build_report(out: dict, fh: W.FrozenH) -> dict:
    labels = ("silent1", "A1", "A2", "silent2", "B")
    rds = out["run_dirs"]
    ms = {l: RN.read_manifest(rds[l]) for l in labels}
    if any("lag" not in m for m in ms.values()):
        return {"not_evaluated": out.get("reason", "a run is invalid"),
                "calibration_coherence": _bins(fh.f, fh.C)}
    lags = {l: _lag_dict(ms[l]["lag"]) for l in labels}
    wav = {k: ms[k]["played_wav"]["path"] for k in ("A1", "B")}
    nulls = {}
    for l in ("silent1", "silent2"):
        _, a = _capture(rds[l])
        t, z = a[:, 0], a[:, 3]
        fs = W._measured_fs(t)
        nulls[l] = {}
        for key, p in (("A", wav["A1"]), ("B", wav["B"])):
            x = W.to_sensor_grid(sf.read(p)[0], t, t[0])
            nulls[l][key] = _lag_dict(W.match_lag(z, x, fs))
    cal = _bins(fh.f, fh.C)
    share = float(np.mean([c["C"] >= W.GATE for c in cal]))
    # A1 vs A2 coherence of z, each aligned by its own matched-filter lag
    zs = []
    for l in ("A1", "A2"):
        _, a = _capture(rds[l])
        z0 = max(0, int(lags[l]["samples"]))
        zs.append(a[z0:, 3])
    n = min(len(zs[0]), len(zs[1]))
    fs = W._measured_fs(_capture(rds["A1"])[1][:, 0])
    z1, z2 = W._bandpass(zs[0][:n], fs), W._bandpass(zs[1][:n], fs)
    f, c = signal.coherence(z1, z2, fs, window=W.WINDOW, nperseg=min(W.NPERSEG, n),
                            noverlap=min(W.NOVERLAP, n // 2), detrend=W.DETREND)
    a1a2 = _bins(f, c)
    sgn = {l: float(np.sign(lags[l]["corr_signed"])) for l in ("A1", "A2", "B")}
    flipped = bool(sgn["A2"] != sgn["A1"] and sgn["A2"] != sgn["B"])
    rep = {"lags": {l: lags[l] for l in labels}, "nulls": nulls,
           "calibration_coherence": cal, "calibration_share_C_ge_0_5": share,
           "a1_a2_coherence": {"bins": a1a2, "mean": float(np.mean([b["C"] for b in a1a2]))},
           "a2_sign_flipped_vs_a1_and_b": flipped, "signs": sgn,
           "fixed_lag_samples": {l: ms[l]["fixed_lag_samples"] for l in labels},
           "result": out["result"]}
    rep["z_variants"] = z_variants(out)
    rep["z_mageq_gain"] = M.gain_summary(fh)
    if out.get("per_candidate"):
        rep["own_vs_other"] = out["per_candidate"]["z"]["scores"]
        rep["a1_a2_repeat_agreement_norm_wer"] = out.get("repeat_agreement_a1_a2_norm_wer")
    return rep


PHASE_NOTE = ("Phase is coarse: the matched-filter 95% peak width was 12.42 ms in the post-hoc "
              "analysis and the sensor sample period of about 1.242 ms exceeds a tenth of a 100 Hz "
              "cycle, so H phase is not a calibrated physical phase estimate (integer-sample "
              "alignment alone allows up to pi f / fs = 33 degrees at 148.75 Hz).")
SESSION_NOTE = ("This is one session on one MacBook Air M4, with the bed and the fan not varied. "
                "One session is not proof of a general method.")
VERDICT_NOTE = ("This result does not change the controlled 40x run's verdict (no signal "
                "observed); it stands as its own run.")
LABEL_NOTE = ("Real: all sensor captures, lags, coherence and transcripts above. Simulated: the "
              "software precheck only (a code-path check, not evidence about the real channel). "
              "UNVERIFIED: the cause of any sign flip, that H stays stable between the calibration "
              "and the speech runs, and that the placement is unchanged from the previous run.")


def format_report(out: dict, rep: dict) -> str:
    L = [f"[real] result on z (pre-registered, Signal_Rules (a)(b)(c)): {out['result']}",
         f"alignment: {ALIGNMENT}",
         f"one-variable statement: {out['one_variable_caveat']}.",
         RN.WIENER_DISCLOSURE]
    if "not_evaluated" in rep:
        L.append(f"not evaluated: {rep['not_evaluated']}")
    else:
        L.append("diagnostics (do not change the verdict):")
        for l, d in rep["lags"].items():
            L.append(f"  [real] {l}: lag {d['samples']:+d} samples ({d['ms']:+.1f} ms), signed corr "
                     f"{d['corr_signed']:+.3f}, z-score {d['z_score']:.1f}, 95% width "
                     f"{d['width95_ms']:.1f} ms, envelope lag {d['envelope_lag_ms']:+.1f} ms")
        for l, d in rep["nulls"].items():
            L.append(f"  [real] {l} null vs A's WAV: signed corr {d['A']['corr_signed']:+.3f} "
                     f"(z-score {d['A']['z_score']:.1f}); vs B's WAV: {d['B']['corr_signed']:+.3f} "
                     f"(z-score {d['B']['z_score']:.1f})")
        L.append(f"  [real] A2 sign flipped relative to A1 and B: {rep['a2_sign_flipped_vs_a1_and_b']} "
                 f"(signs {rep['signs']}); cause of any flip UNVERIFIED")
        L.append(f"  [real] A1-vs-A2 z coherence over 81.25-148.75 Hz: mean "
                 f"{rep['a1_a2_coherence']['mean']:.3f}")
        L.append(f"  [real] calibration coherence: share of 1 Hz bins with C >= 0.5: "
                 f"{rep['calibration_share_C_ge_0_5']:.3f}")
        L.append("  [real] calibration coherence per 1 Hz bin: " +
                 ", ".join(f"{int(b['f_hz'])}:{b['C']:.2f}" for b in rep["calibration_coherence"]))
        for l, sc in rep.get("own_vs_other", {}).items():
            L.append(f"  [real] {l} z own vs other normalized WER: {sc['own_norm']:.3f} vs "
                     f"{sc['other_norm']:.3f}")
        if "a1_a2_repeat_agreement_norm_wer" in rep:
            L.append(f"  [real] A1/A2 repeat agreement (normalized WER, no threshold): "
                     f"{rep['a1_a2_repeat_agreement_norm_wer']}")
    if "z_variants" in rep:
        L.append("z variants (only z decides the verdict):")
        L.append("  capture | candidate | label | VAD segs | own raw/norm | other raw/norm | "
                 "silent words | transcript")
        for r in rep["z_variants"]["rows"]:
            wer = (f"{r['own_raw']:.3f}/{r['own_norm']:.3f} | {r['other_raw']:.3f}/"
                   f"{r['other_norm']:.3f} | -" if "own_raw" in r else f"- | - | {r['words']}")
            L.append(f"  [real] {r['capture']} | {r['candidate']} | {r['label']} | "
                     f"{r['vad_segments']} | {wer} | {r['transcript']!r}")
        for r in rep["z_variants"]["rules"]:
            L.append(f"  [real] rules (a)(b)(c) on {r['candidate']} ({r['label']}): "
                     f"{r['rules']}; not met {r['not_met']}")
        g = rep["z_mageq_gain"]
        L.append(f"  [real] z_mageq gain over the band: min {g['min_db']:+.1f} dB, max "
                 f"{g['max_db']:+.1f} dB, {g['n_at_cap']} of {g['n_bins']} bins at the "
                 f"+{g['cap_db']:g} dB cap; |Frozen_H| can be biased low where chirp repeats "
                 "align poorly, which raises this gain (UNVERIFIED)")
    L += ["x, y, pc1, z_fixedlag, z_prev and z_mageq are exploratory only and never change the verdict.",
          PHASE_NOTE, SESSION_NOTE, VERDICT_NOTE, LABEL_NOTE]
    return "\n".join(L)
