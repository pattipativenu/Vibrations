"""Confirmatory held-out z_mageq session (spec wiener-inverse-run, Requirement 10, D10).

z_mageq is the pre-registered primary axis, with the unchanged D9 settings. The session uses two
held-out sentences (C, D), a fresh calibration, a separate simulated z_mageq code-path precheck for
C/D, and the existing capture/reconstruction machinery. The verdict applies the Signal_Rules to
z_mageq only; a separately computed strong-signal tier is reported beside it and never changes it.

No frozen file is edited: this module imports wiener, wiener_precheck, mageq and reconstruct and
reuses controlled._one_run. The agent never runs this; the user runs confirmatory-run in their own
terminal with --i-am-hands-off.
"""
from __future__ import annotations
import dataclasses
import glob
import hashlib
import json
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

import numpy as np
import soundfile as sf

from vibrations import controlled as C
from vibrations import mageq as M
from vibrations import reconstruct as R
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import source as S
from vibrations import swcontrol as SW
from vibrations import tone_response as tr
from vibrations import wiener as W
from vibrations import wiener_precheck as WP
from vibrations import wiener_run as WR

PreregViolation = WR.PreregViolation

SENTENCES = {
    "C": "Copper lanterns glowed beside quiet gardens after the evening rain.",
    "D": "Three silver kites circled above distant rivers at dawn.",
}
CAPTURE_ORDER = (("silent1", None), ("C1", "C"), ("C2", "C"), ("silent2", None), ("D", "D"))
PRIMARY = M.NAME                                   # "z_mageq"
RECONSTRUCTION = "magnitude-only equalization (z_mageq) primary"
SESSION_TYPE = "confirmatory-held-out"
STRONG_WER = 0.5
STRONG_MIN = 2
ALIGNMENT = WR.ALIGNMENT
PREREG_NAME = "prereg.json"
DATA_LABEL = "real, confirmatory on held-out C/D text"
CD_PRECHECK_DIR = "confirmatory_precheck"
CD_PRECHECK_LABEL = "simulated, z_mageq code-path only; not evidence about the real channel"
CD_SOURCE_FILES = ("wiener.py", "wiener_precheck.py", "reconstruct.py", "mageq.py")

FUNCTION_WORDS = frozenset(
    "a an and as at be beside but by for from in into is it of on or over the to under with "
    "above across against after".split()
)
PAIRS = (("C", "D"), ("C", "A"), ("C", "B"), ("D", "A"), ("D", "B"))

DISCLOSURE = (
    "Against the completed 20261203 Wiener session, the formal RunVariables change only the primary "
    "reconstruction from the coherence-gated Wiener z to z_mageq. This confirmatory session also uses "
    "held-out C/D source text and a fresh required calibration; it is therefore not a one-variable "
    "causal comparison across sessions. The surface text is identical to the prior session's recorded "
    "text; placement beyond that text was not logged, so unchanged placement is the user's statement, "
    "UNVERIFIED."
)
GENERAL_NOTE = ("A signal-observed result here, including the strong-signal tier, supports but does "
                "not prove a general method. This is one session on one MacBook Air M4, bed and fan "
                "not varied.")
PRIOR_NOTE = ("The pinned controlled 40x verdict and the 20261203 Wiener z verdict stay 'no signal "
              "observed'; that run's exploratory z_mageq outcome is unchanged.")
STOP_NOTE = ("Primary result is no signal observed: the plan is to stop and report no signal "
             "observed, not to start or propose another session.")


# ---------------------------------------------------------------- content words (Req 10.4)
def tokenize(text: str) -> list:
    return re.findall(r"[a-z]+", text.lower())


def content_words(text: str) -> frozenset:
    return frozenset(tokenize(text)) - FUNCTION_WORDS


def _all_texts(texts: dict | None) -> dict:
    if texts is not None:
        return texts
    return {"A": Sc.SENTENCES["A"], "B": Sc.SENTENCES["B"], "C": SENTENCES["C"], "D": SENTENCES["D"]}


def overlap_report(texts: dict | None = None) -> dict:
    texts = _all_texts(texts)
    content = {k: sorted(content_words(v)) for k, v in texts.items()}
    pairs = {f"{a}|{b}": sorted(content_words(texts[a]) & content_words(texts[b]))
             for a, b in PAIRS}
    return {"content": content, "pairs": pairs}


def check_no_overlap(texts: dict | None = None) -> dict:
    rep = overlap_report(texts)
    bad = {k: v for k, v in rep["pairs"].items() if v}
    if bad:
        raise RN.PlanRefused(f"held-out sentences overlap in content words with each other or A/B: "
                             f"{bad}")
    return rep


# ---------------------------------------------------------------- C/D code-path precheck (Req 10.6)
def _cd_src_sha() -> dict:
    here = os.path.dirname(os.path.abspath(W.__file__))
    return {m: W.sha256_file(os.path.join(here, m)) for m in CD_SOURCE_FILES}


def _cd_params_sha(params: dict) -> str:
    core = {k: params[k] for k in ("synthetic_h", "snr_db", "noise_paths", "seed",
                                   "source_sha256", "sentences")}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()


def mageq_candidates(t, xyz, played_ref, fh, p, marks):
    """x, y, pc1, z, z_prev, z_fixedlag (from wiener) plus z_mageq at the matched-filter lag."""
    cands, lags, fs = W.reconstruct_wiener(t, xyz, played_ref, fh, p, marks)
    cands[M.NAME] = M.reconstruct_mageq(t, xyz, fh, p, lags[0].samples)
    return cands, lags, fs


def _cd_transcribe_set(sim_root, fh, noise, spec, snr_db, run, prefix, with_signal,
                       cache_dir=S.CACHE_DIR):
    p = R.ReconParams(s_hz=73.75, f_lo=50.0, f_hi=180.0, speech_lo_hz=7.5, speech_hi_hz=75.0)
    played = {k: sf.read(S.cached_played(v, 170, cache_dir=cache_dir, run=run)[0])[0]
              for k, v in SENTENCES.items()}
    runs_for_rules = []
    for label, key in CAPTURE_ORDER:
        ref = played["C" if key is None else key]
        t, xyz = WP._sim_capture(ref, WP.FS, spec, noise, snr_db, with_signal and key is not None)
        rd = RN.new_run_dir(f"{prefix}_{label}", "simulated", root=sim_root)
        cands, _, _ = mageq_candidates(t, xyz, ref, fh, p, {"play_start": 0})
        R.write_recon(rd, f"{prefix}_{label}", {M.NAME: cands[M.NAME]}, p)
        m = RN.read_manifest(rd)
        zp = os.path.join(rd, m["recon"][f"{prefix}_{label}_{M.NAME}"]["path"])
        from vibrations import transcribe as T
        tx = T.transcribe(zp, rd, vad=True, run=run)
        runs_for_rules.append({"label": label, "ref_key": key, "texts": {M.NAME: tx["text"]}})
    return Sc.evaluate(runs_for_rules, M.NAME, sentences=SENTENCES)


def strong_signal(ev: dict) -> bool:
    scores = ev.get("scores", {})
    return sum(1 for l in ("C1", "C2", "D")
               if l in scores and scores[l]["own_norm"] <= STRONG_WER) >= STRONG_MIN


def run_cd_precheck(root: str = RN.ROOT, snr_db: float = WP.PRECHECK_SNR_DB, noise_paths=None,
                    seed: int = 0, run: Callable = subprocess.run,
                    log: Callable[[str], None] = print, cache_dir: str = S.CACHE_DIR) -> dict:
    """Simulated z_mageq precheck for C/D. Saves to confirmatory_precheck/, never touches the
    A/B wiener_precheck/ attempt. Played_WAVs are built in (or reused from) `cache_dir`."""
    noise_paths = list(noise_paths) if noise_paths is not None else list(WP.DEFAULT_NOISE)
    d = os.path.join(root, CD_PRECHECK_DIR)
    os.makedirs(d, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1e6) % 1000000:06d}"
    params = {"synthetic_h": dict(WP.SYNTH), "snr_db": snr_db, "noise_paths": noise_paths,
              "seed": seed, "sentences": dict(SENTENCES), "source_sha256": _cd_src_sha(),
              "label": CD_PRECHECK_LABEL, "primary_axis": PRIMARY, "created": stamp}
    params["params_sha256"] = _cd_params_sha(params)
    gate_file = os.path.join(d, f"cd_{stamp}.json")
    with open(gate_file, "w") as f:                      # params saved BEFORE any input is built
        json.dump(params, f, indent=1)
    noise = WP._load_noise(noise_paths)
    sim_root = os.path.join(d, f"sim_{stamp}")
    cal = WP._sim_calibration(sim_root, WP.SYNTH, noise, seed)
    fh = W.estimate_frozen_h(cal)
    main = _cd_transcribe_set(sim_root, fh, noise, WP.SYNTH, snr_db, run, "cd", True, cache_dir)
    neg = _cd_transcribe_set(sim_root, fh, noise, WP.SYNTH, snr_db, run, "cdneg", False,
                             cache_dir)
    neg_met = not neg["not_met"]
    passed = (not main["not_met"]) and not neg_met
    out = dict(params, gate_file=gate_file,
               result=(Sc.SIGNAL if not main["not_met"] else Sc.NO_SIGNAL),
               rules=main["rules"], not_met=main["not_met"], strong_signal=strong_signal(main),
               negative_control_met_rules=neg_met, passed=passed)
    with open(gate_file, "w") as f:
        json.dump(out, f, indent=1)
    log(f"[{CD_PRECHECK_LABEL}] gating SNR {snr_db:+g} dB: {'PASS' if passed else 'FAIL'}; "
        f"rules {main['rules']}; negative control met rules={neg_met}")
    return out


def cd_precheck_ok(root: str = RN.ROOT) -> tuple:
    d = os.path.join(root, CD_PRECHECK_DIR)
    for gf in sorted(glob.glob(os.path.join(d, "cd_*.json"))):
        x = json.load(open(gf))
        if not x.get("passed") or x.get("snr_db") != WP.PRECHECK_SNR_DB:
            continue
        if x.get("params_sha256") != _cd_params_sha(x):
            continue
        if x.get("source_sha256") != _cd_src_sha():
            continue
        return True, gf
    return False, f"no valid passing C/D z_mageq precheck in {d}"


# ---------------------------------------------------------------- freshness (Req 10.5, 10.7)
STAMP_FMT = "%Y%m%d_%H%M%S_%f"


def _parse_stamp(stamp: str):
    from datetime import datetime
    return datetime.strptime(stamp, STAMP_FMT)


def _cd_precheck_created(cd_file: str) -> str:
    try:
        stamp = json.load(open(cd_file)).get("created")
    except (OSError, ValueError):
        stamp = None
    if not stamp:
        name = os.path.basename(cd_file)
        if name.startswith("cd_") and name.endswith(".json"):
            stamp = name[3:-5]
    try:
        _parse_stamp(stamp)
    except (TypeError, ValueError):
        raise RN.PlanRefused(f"cannot read the C/D precheck created stamp from {cd_file}")
    return stamp


def check_fresh(cal_dir: str, cd_file: str) -> dict:
    """Refuse a calibration that already holds a prereg.json (used by an earlier session) or was
    created before the saved C/D precheck pass. Return its age for the report."""
    if os.path.exists(os.path.join(cal_dir, PREREG_NAME)):
        raise RN.PlanRefused(f"calibration {cal_dir} already contains {PREREG_NAME}: it was used by "
                             "an earlier session; take a fresh calibration")
    m = json.load(open(RN.manifest_path(cal_dir)))
    cal_created = m.get("created")
    try:
        cal_t = _parse_stamp(cal_created)
    except (TypeError, ValueError):
        raise RN.PlanRefused(f"calibration {cal_dir} has no readable created stamp "
                             f"({cal_created!r})")
    cd_created = _cd_precheck_created(cd_file)
    after_s = (cal_t - _parse_stamp(cd_created)).total_seconds()
    from datetime import datetime
    age_s = (datetime.now() - cal_t).total_seconds()
    if after_s < 0:
        raise RN.PlanRefused(f"calibration {cal_dir} (created {cal_created}) is older than the saved "
                             f"C/D precheck pass (created {cd_created}) by {-after_s / 3600:.1f} h; "
                             "take a fresh calibration after the precheck")
    return {"calibration_created": cal_created, "cd_precheck_created": cd_created,
            "calibration_after_precheck_s": after_s, "calibration_age_s": age_s}


# ---------------------------------------------------------------- plan
@dataclass(frozen=True)
class ConfirmatoryPlan:
    controlled: C.ControlledPlan
    cal_dir: str
    frozen_path: str
    frozen_sha: str
    cd_precheck_file: str
    previous_session: str
    overlap: dict
    played: dict
    played_sha: dict
    s_hz: float
    cd_precheck_ok_fn: Callable = field(repr=False, compare=False, default=None)
    root: str = RN.ROOT
    freshness: dict = field(default_factory=dict)


def _default_sw() -> SW.Plan:
    return SW.Plan(sentences=(("C", SENTENCES["C"]), ("D", SENTENCES["D"])))


def _previous_run_variables(previous_session_dir: str) -> RN.RunVariables:
    mp = RN.manifest_path(previous_session_dir)
    if not os.path.exists(mp):
        raise RN.PlanRefused(f"previous session {previous_session_dir} has no manifest")
    summ = json.load(open(mp))
    dirs = (summ.get("summary") or {}).get("run_dirs") or {}
    if not dirs:
        raise RN.PlanRefused(f"previous session {previous_session_dir} lists no capture dirs")
    cap = sorted(dirs.values())[0]
    cm = json.load(open(RN.manifest_path(cap)))
    rv = cm.get("run_variables")
    if not isinstance(rv, dict):
        raise RN.PlanRefused(f"previous session capture {cap} has no run variables")
    prev = RN.RunVariables(**rv)
    if prev.reconstruction != RN.WIENER_RECONSTRUCTION:
        raise RN.PlanRefused(f"previous session is not the Wiener run (reconstruction="
                             f"{prev.reconstruction!r})")
    return prev


def build_confirmatory_plan(surface: str, cal_dir: str, previous_session_dir: str,
                            sw: SW.Plan | None = None, root: str = RN.ROOT,
                            cache_dir: str = S.CACHE_DIR, run: Callable = subprocess.run,
                            cd_precheck_ok: Callable | None = None,
                            build_played: bool = True) -> ConfirmatoryPlan:
    """Declare everything before any playback; refuse if any prerequisite is missing."""
    sw = sw or _default_sw()
    fn = cd_precheck_ok or globals()["cd_precheck_ok"]
    why = RN.placeholder_surface(surface)
    if why:
        raise RN.PlanRefused(f"surface and placement description {why}; enter it before the run")
    if sw.factor != S.FACTOR:
        raise RN.PlanRefused(f"the run uses the fixed {S.FACTOR}x factor, not {sw.factor}")
    ok, pc = fn(root)
    if not ok:
        raise WR.CAL.PrecheckMissing(f"no C/D z_mageq code-path precheck pass; refusing ({pc})")
    mp = RN.manifest_path(cal_dir)
    if not os.path.exists(mp):
        raise RN.PlanRefused(f"calibration directory {cal_dir} has no manifest")
    m = json.load(open(mp))
    if m.get("kind") != "calibration" or m.get("status") != RN.STATUS_COMPLETE:
        raise RN.PlanRefused(f"{cal_dir} is not a complete calibration run "
                             f"(kind={m.get('kind')}, status={m.get('status')})")
    WR.CAL.check_calibration_matches(cal_dir, surface, C.VOLUME, S.PLAYBACK_PEAK)
    frozen = os.path.join(cal_dir, WR.FROZEN_NAME)
    if not os.path.exists(frozen):
        raise RN.PlanRefused(f"no {WR.FROZEN_NAME} in {cal_dir}; run freeze on it first")
    freshness = check_fresh(cal_dir, str(pc))
    overlap = check_no_overlap()
    prev_rv = _previous_run_variables(previous_session_dir)
    if prev_rv.surface != surface:
        raise RN.PlanRefused("surface text differs from the previous session's recorded text; "
                             f"expected exactly: {prev_rv.surface!r}")
    rv = dataclasses.replace(C.run_variables_for(sw, surface), reconstruction=RECONSTRUCTION)
    change = RN.check_one_variable(prev_rv, rv)
    if change["changed_variables"] != ["reconstruction"]:
        raise RN.PlanRefused("the only counted change must be the reconstruction; got "
                             f"{change['changed_variables']}")
    notes = ["previous session: completed 20261203 Wiener run", "held-out C/D source text"]
    cp = C.ControlledPlan(surface, sw, rv, previous_session_dir, tuple(notes), change,
                          primary_axis=PRIMARY)
    if build_played:
        played, played_sha, s = _build_played(sw, cache_dir, run)
    else:
        played, played_sha, s = {}, {}, None       # dry-run: declare the plan, build no WAVs
    return ConfirmatoryPlan(cp, cal_dir, frozen, W.sha256_file(frozen), str(pc),
                            previous_session_dir, overlap, played, played_sha, s, fn, root,
                            freshness=freshness)


def _build_played(sw: SW.Plan, cache_dir: str, run: Callable):
    played, played_sha, s = {}, {}, None
    for key, text in sw.sentences:
        p, h, s = S.cached_played(text, sw.wpm, sw.shift, sw.factor, cache_dir, run,
                                  sw.factor_approved)
        played[key] = (p, h)
        played_sha[key] = h
    n = sf.info(played["C"][0]).frames
    sp = os.path.join(cache_dir, f"silence_{n}.wav")
    if not os.path.exists(sp):
        os.makedirs(cache_dir, exist_ok=True)
        sf.write(sp, np.zeros(n, dtype=np.float32), S.OUT_SR, subtype="FLOAT")
    played["silence"] = (sp, S.sha256_file(sp))
    return played, played_sha, s


# ---------------------------------------------------------------- pre-registration (Req 10.8)
def planned_prereg_constants() -> dict:
    base = dict(WR.planned_prereg_constants())
    base["primary_axis"] = PRIMARY
    base["session_type"] = SESSION_TYPE
    base["sentences"] = dict(SENTENCES)
    base["strong_signal_rule"] = {"own_norm_max": STRONG_WER, "min_count": STRONG_MIN}
    return base


def prereg_record(plan: ConfirmatoryPlan, git: tuple) -> dict:
    rec = dict(planned_prereg_constants())
    rec.update({
        "frozen_h_sha256": plan.frozen_sha, "calibration_dir": plan.cal_dir,
        "surface": plan.controlled.surface, "previous_session": plan.previous_session,
        "cd_precheck_file": plan.cd_precheck_file,
        "cd_precheck_sha256": W.sha256_file(plan.cd_precheck_file),
        "played_sha256": dict(plan.played_sha), "overlap": plan.overlap,
        "alignment": ALIGNMENT, "disclosures": [DISCLOSURE], "laptop_moved": False,
        "git_commit": git[0], "git_dirty": bool(git[1]), "written_before_first_playback": True,
    })
    return rec


def write_or_check_prereg(plan: ConfirmatoryPlan, git_info: Callable | None = None) -> tuple:
    rec = prereg_record(plan, (git_info or WR._git_info)())
    path = os.path.join(plan.cal_dir, PREREG_NAME)
    if os.path.exists(path):
        old = json.load(open(path))
        strip = lambda d: {k: v for k, v in d.items() if k not in WR._GIT_FIELDS}
        if strip(old) != strip(rec):
            raise PreregViolation(f"{path} already holds different pre-registered values")
        return path, W.sha256_file(path)
    with open(path, "w") as f:
        json.dump(rec, f, indent=1, sort_keys=True)
    return path, W.sha256_file(path)


def verify_prereg(path: str, expected_sha: str, frozen_path: str) -> dict:
    if not os.path.exists(path):
        raise PreregViolation(f"{path} is missing")
    if W.sha256_file(path) != expected_sha:
        raise PreregViolation(f"{path} changed after it was written")
    d = json.load(open(path))
    now = planned_prereg_constants()
    now["frozen_h_sha256"] = W.sha256_file(frozen_path) if os.path.exists(frozen_path) else None
    for k, v in now.items():
        if d.get(k) != v:
            raise PreregViolation(f"pre-registered {k}={d.get(k)!r} differs from now {v!r}")
    return d


# ---------------------------------------------------------------- run
def dry_run_lines(plan: ConfirmatoryPlan) -> list:
    cp = plan.controlled
    return [
        "DRY RUN: nothing is played, no sensor, no Hardware.",
        f"session: {SESSION_TYPE}; primary axis: {PRIMARY} (magnitude-only, exploratory method "
        "promoted to primary for this confirmatory session)",
        f"held-out sentences: C={SENTENCES['C']!r} D={SENTENCES['D']!r}",
        f"content-word overlaps (must all be empty): {plan.overlap['pairs']}",
        f"capture order: {[l for l, _ in CAPTURE_ORDER]} (silent runs play nothing)",
        f"previous session (pinned): {plan.previous_session}",
        f"change vs previous: {cp.change['one_variable_caveat']}",
        f"disclosure: {DISCLOSURE}",
        f"surface: {cp.surface}",
        f"calibration: {plan.cal_dir}; frozen_h sha256 {plan.frozen_sha}",
        f"calibration age: {plan.freshness.get('calibration_age_s', float('nan')) / 3600:.2f} h "
        f"(created {plan.freshness.get('calibration_created')}, "
        f"{plan.freshness.get('calibration_after_precheck_s', float('nan')) / 3600:.2f} h after the "
        f"C/D precheck pass {plan.freshness.get('cd_precheck_created')})",
        f"C/D code-path precheck: {plan.cd_precheck_file}",
        f"prereg: {os.path.join(plan.cal_dir, PREREG_NAME)} (written before the first playback)",
        "files it would write: runs/loopback/<ts>_{silent1,C1,C2,silent2,D}/ and a "
        "confirmatory_summary dir with report.txt",
    ]


def run_confirmatory(plan: ConfirmatoryPlan, hw: tr.Hardware | None = None, root: str | None = None,
                     cache_dir: str = S.CACHE_DIR, run: Callable = subprocess.run,
                     log: Callable[[str], None] = print, git_info: Callable | None = None) -> dict:
    root = root or plan.root
    cp = plan.controlled
    ok, pc = plan.cd_precheck_ok_fn(root)
    if not ok:
        raise WR.CAL.PrecheckMissing(f"no C/D z_mageq code-path precheck pass ({pc})")
    WR.CAL.check_calibration_matches(plan.cal_dir, cp.surface, C.VOLUME, S.PLAYBACK_PEAK)
    if not os.path.exists(plan.frozen_path) or W.sha256_file(plan.frozen_path) != plan.frozen_sha:
        raise PreregViolation("frozen_h.npz is missing or changed since the plan was built")
    check_no_overlap()
    prev_rv = _previous_run_variables(plan.previous_session)
    if RN.check_one_variable(prev_rv, cp.run_variables)["changed_variables"] != ["reconstruction"]:
        raise RN.PlanRefused("the only counted change must be the reconstruction")
    if run is subprocess.run:
        from vibrations import transcribe as T
        T.check_whisper()
    check_fresh(plan.cal_dir, plan.cd_precheck_file)     # before this session writes its prereg
    pr_path, pr_sha = write_or_check_prereg(plan, git_info)
    hw = hw or tr.Hardware()
    fh = W.load_frozen_h(plan.frozen_path)
    sw = cp.sw
    s = plan.s_hz
    params = R.ReconParams(s_hz=s, f_lo=sw.shift.f_lo, f_hi=sw.shift.f_hi,
                           speech_lo_hz=sw.shift.speech_lo / sw.factor,
                           speech_hi_hz=sw.shift.speech_hi / sw.factor)

    def recon_fn(label, key, t, xyz, marks, params_, played):
        verify_prereg(pr_path, pr_sha, plan.frozen_path)          # Req 10.8, before each reconstruction
        ref_key = "C" if key is None else key
        ref, _ = sf.read(played[ref_key][0])
        cands, lags, fs = mageq_candidates(t, xyz, ref, fh, params_, marks)
        extra = {"lag": asdict(lags[0]), "lag_reference": ref_key,
                 "fixed_lag_samples": int(W.fixed_lag_samples(fh, marks)
                                          - int(marks.get("play_start", 0)))}
        return cands, extra, fs

    extra_manifest = {
        "alignment": ALIGNMENT, "prereg_sha256": pr_sha, "prereg_file": pr_path,
        "frozen_h_sha256": plan.frozen_sha, "calibration_dir": plan.cal_dir,
        "disclosures": [DISCLOSURE], "data_label": DATA_LABEL, "session_type": SESSION_TYPE,
        "primary_axis_declared_before_playback": PRIMARY,
        "one_variable_caveat": f"{cp.change['one_variable_caveat']}. {DISCLOSURE}",
    }
    sentences = dict(sw.sentences)
    cfg = tr.SweepConfig()
    results, run_dirs = [], {}
    abort_reason = None
    for label, key in CAPTURE_ORDER:
        try:
            results.append(C._one_run(label, key, cp, hw, plan.played, s, params, sentences, cfg,
                                      root, run, log, run_dirs, recon_fn, extra_manifest,
                                      no_play_on_silent=True))
        except PreregViolation as e:
            # Req 10.11: the capture is saved, its reconstruction refused. Keep every artifact,
            # play nothing more, and record the session as not evaluated.
            abort_reason = f"prereg check failed during {label}: {e}"
            if label in run_dirs:
                RN.set_status(run_dirs[label], RN.STATUS_INCOMPLETE,
                              f"not evaluated: prereg check failed: {e}")
            log(f"  {label}: NOT EVALUATED ({abort_reason}); no further captures")
            break
    out = _summary(plan, results, run_dirs, fh, root, log, abort_reason)
    return out


def _summary(plan, results, run_dirs, fh, root, log, abort_reason=None) -> dict:
    invalid = [r["label"] for r in results if "invalid" in r]
    out = {"kind": "real", "session_type": SESSION_TYPE, "primary_axis": PRIMARY,
           "run_dirs": run_dirs, "data_label": DATA_LABEL,
           "one_variable_caveat": plan.controlled.change["one_variable_caveat"],
           "overlap": plan.overlap, "freshness": plan.freshness}
    if abort_reason:
        out.update(result="not evaluated", reason=abort_reason)
    elif invalid:
        out.update(result="not evaluated", reason=f"invalid runs: {invalid}")
    else:
        runs = [{"label": r["label"], "ref_key": r["ref_key"], "texts": r["texts"]}
                for r in results]
        ev = Sc.evaluate(runs, PRIMARY, sentences=SENTENCES)
        rules = Sc.signal_rules(
            runs, PRIMARY, sentences=SENTENCES,
            candidates=("x", "y", "z", "pc1", "z_prev", "z_fixedlag", M.NAME))
        c1 = next(r["texts"][PRIMARY] for r in results if r["label"] == "C1")
        c2 = next(r["texts"][PRIMARY] for r in results if r["label"] == "C2")
        out.update(result=rules["result"], rules=ev["rules"], not_met=ev["not_met"],
                   strong_signal=strong_signal(ev), per_candidate={PRIMARY: ev},
                   exploratory=rules["exploratory"],
                   c1_c2_repeat_agreement_norm_wer=Sc.repeat_agreement(c1, c2),
                   z_mageq_gain=M.gain_summary(fh))
    report = build_report(out, results, fh)
    text = format_report(out, report)
    out["report"], out["report_text"] = report, text
    d = RN.new_run_dir("confirmatory_summary", "real", root=root)
    RN.update_manifest(d, report=report, summary=out, run_variables="n/a (summary)",
                       disclosures=[DISCLOSURE])
    RN.set_status(d, RN.STATUS_COMPLETE)
    out["summary_dir"] = d
    log(text)
    return out


def build_report(out: dict, results, fh) -> dict:
    rep = {"result": out["result"], "primary_axis": PRIMARY, "session_type": SESSION_TYPE,
           "overlap": out["overlap"], "data_label": DATA_LABEL}
    if "strong_signal" in out:
        rep["strong_signal"] = out["strong_signal"]
        rep["rules"] = out["rules"]
        rep["not_met"] = out["not_met"]
        rep["z_mageq_gain"] = out["z_mageq_gain"]
        rep["c1_c2_repeat_agreement_norm_wer"] = out["c1_c2_repeat_agreement_norm_wer"]
        rows = []
        for r in results:
            label = r["label"]
            m = RN.read_manifest(out["run_dirs"][label])
            row = {"capture": label, "candidate": PRIMARY,
                   "transcript": r["texts"].get(PRIMARY, ""),
                   "vad_segments": m["transcripts"][PRIMARY].get("vad_segments")}
            if r["ref_key"] is None:
                row["words"] = Sc.word_count(row["transcript"])
            else:
                row.update(m["wer"][PRIMARY])
            rows.append(row)
        rep["z_mageq_rows"] = rows
    else:
        rep["reason"] = out.get("reason")
    return rep


def format_report(out: dict, rep: dict) -> str:
    L = [f"[{DATA_LABEL}] confirmatory session, primary axis {PRIMARY}",
         f"result on {PRIMARY} (pre-registered Signal_Rules (a)(b)(c)): {out['result']}",
         f"one-variable statement: {out['one_variable_caveat']}.",
         DISCLOSURE,
         f"held-out content-word overlaps (all empty): {out['overlap']['pairs']}"]
    if "strong_signal" in out:
        L.append(f"strong signal tier (own normalized WER <= {STRONG_WER} on at least {STRONG_MIN} "
                 f"of C1, C2, D): {out['strong_signal']}")
        L.append("z_mageq per capture (primary; only this decides the verdict):")
        for row in rep["z_mageq_rows"]:
            if "words" in row:
                L.append(f"  [real] {row['capture']}: words {row['words']}, vad "
                         f"{row['vad_segments']}, {row['transcript']!r}")
            else:
                L.append(f"  [real] {row['capture']}: own norm WER {row['own_norm']:.3f} vs other "
                         f"{row['other_norm']:.3f}, vad {row['vad_segments']}, {row['transcript']!r}")
        L.append(f"C1/C2 repeat agreement (normalized WER, no threshold): "
                 f"{out['c1_c2_repeat_agreement_norm_wer']}")
        g = out["z_mageq_gain"]
        L.append(f"z_mageq gain over the band: min {g['min_db']:+.1f} dB, max {g['max_db']:+.1f} dB, "
                 f"{g['n_at_cap']} of {g['n_bins']} bins at the +{g['cap_db']:g} dB cap")
        L.append("Wiener z, z_prev, z_fixedlag, x, y and pc1 are exploratory only and never change "
                 "the verdict.")
    else:
        L.append(f"not evaluated: {out.get('reason')}")
    L.append(GENERAL_NOTE)
    L.append(PRIOR_NOTE)
    if out["result"] == Sc.NO_SIGNAL:
        L.append(STOP_NOTE)
    return "\n".join(L)
