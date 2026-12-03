"""Task 6.1 (wiener-inverse-run): speech-run plumbing. Fake hardware only, no playback.
calibrate and wiener-run are exercised in-process; every hardware path is a recorder or a fake.
"""
import importlib.util
import json
import os
import shutil
from pathlib import Path
import numpy as np
import pytest
from test_controlled import Clock, FakeTools, fake_hw, seed_gate
from test_wiener_h import make_cal_dir
from test_wiener_runs import PINNED_NAMES, copy_pinned, pinned_rv
from vibrations import freeze as FZ
from vibrations import mageq as M
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import swcontrol as SW
from vibrations import tone_response as tr
from vibrations import wiener as W
from vibrations import wiener_run as WR

REPO = Path(__file__).resolve().parents[1]
SURFACE = pinned_rv()["surface"]
A, B = Sc.SENTENCES["A"], Sc.SENTENCES["B"]


def load_cli():
    spec = importlib.util.spec_from_file_location("loopback_cli", REPO / "scripts/loopback.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Whisper(FakeTools):
    """Answers by recon file name (e.g. A1_z); falls back to FakeTools for sw_* files."""
    def __init__(self, by_name=None):
        super().__init__()
        self.by_name = by_name or {}

    def __call__(self, cmd, **kw):
        if os.path.basename(cmd[0]) == "whisper-cli":
            name = os.path.basename(cmd[-1])[:-4]
            if name in self.by_name or not name.startswith("sw_"):
                text = self.by_name.get(name, "")
                seg = "1" if text else "0"
                return type("R", (), {"stdout": text, "stderr":
                                      f"Final speech segments after filtering: {seg}",
                                      "returncode": 0})()
        return super().__call__(cmd, **kw)


GOOD_Z = {"A1_z": A, "A2_z": A, "B_z": B}


@pytest.fixture
def env(tmp_path, monkeypatch):
    pinned = copy_pinned(tmp_path)
    monkeypatch.setattr(RN, "PINNED_PREVIOUS_RUN", pinned)
    # pinned silent runs and captures need no sensor data here; report reads run dirs we create
    cal, _ = make_cal_dir(tmp_path)
    m = json.load(open(os.path.join(cal, "manifest.json")))
    m["run_variables"] = {"surface": SURFACE, "volume": 100, "peak": 0.9}
    json.dump(m, open(os.path.join(cal, "manifest.json"), "w"))
    assert FZ.run_freeze(cal, log=lambda s: None) == 0
    pc = tmp_path / "precheck.json"
    pc.write_text("{}")
    root = tmp_path / "loop"
    root.mkdir()
    cache = str(root / "c")
    seed_gate(root, FakeTools())
    # seed_gate used the real-looking default plan; reuse same cache for played files
    return dict(tmp=tmp_path, pinned=pinned, cal=cal, pc=str(pc), root=str(root), cache=cache)


def plan_for(env, surface=SURFACE, precheck=None):
    return WR.build_wiener_plan(
        surface, env["cal"], SW.Plan(), root=env["root"],
        precheck_ok=precheck or (lambda root: (True, env["pc"])))


def run(env, plan, hw, tools=None, git=None):
    return WR.run_wiener(plan, hw, root=env["root"], cache_dir=env["cache"],
                         run=tools or Whisper(GOOD_Z), log=lambda s: None,
                         git_info=git or (lambda: ("abc123", False)))


# --- plan and one-variable check ---------------------------------------------------------
def test_plan_changes_only_reconstruction(env):
    p = plan_for(env)
    assert p.controlled.change["changed_variables"] == ["reconstruction"]
    assert p.controlled.change["groups"] == [["reconstruction"]]
    assert p.controlled.run_variables.reconstruction == RN.WIENER_RECONSTRUCTION
    assert p.controlled.change["disclosure"] == RN.WIENER_DISCLOSURE
    assert p.controlled.run_variables.volume == 100 and p.controlled.run_variables.peak == 0.9
    assert p.controlled.run_variables.s_hz == 73.75


def test_plan_refuses_surface_other_than_pinned(env):
    with pytest.raises(RN.PlanRefused, match="more than one|surface"):
        plan_for(env, surface="on a desk, lid open")


def test_plan_refuses_placeholder_surface(env):
    with pytest.raises(RN.PlanRefused):
        plan_for(env, surface="<text>")


# --- Property 8: no play without the prerequisites -----------------------------------------
def _mut_manifest(env, **rv):
    p = os.path.join(env["cal"], "manifest.json")
    m = json.load(open(p))
    m["run_variables"].update(rv)
    json.dump(m, open(p, "w"))


def _mut_status(env):
    p = os.path.join(env["cal"], "manifest.json")
    m = json.load(open(p))
    m["status"] = "invalid"
    json.dump(m, open(p, "w"))


def _rm_frozen(env):
    os.remove(os.path.join(env["cal"], "frozen_h.npz"))


def _mut_kind(env):
    p = os.path.join(env["cal"], "manifest.json")
    m = json.load(open(p))
    m["kind"] = "real"
    json.dump(m, open(p, "w"))


@pytest.mark.parametrize("mutate", [
    lambda e: _mut_manifest(e, surface="on a desk"),
    lambda e: _mut_manifest(e, volume=60),
    lambda e: _mut_manifest(e, peak=0.5),
    _mut_status, _rm_frozen, _mut_kind,
])
def test_no_play_when_calibration_prerequisite_fails(env, mutate):
    mutate(env)
    hw, calls = fake_hw(Clock())
    with pytest.raises(RN.PlanRefused):
        plan = plan_for(env)
        run(env, plan, hw)
    assert not any(c[0] == "play" for c in calls)


def test_no_play_without_precheck(env):
    hw, calls = fake_hw(Clock())
    with pytest.raises(Exception) as ei:
        plan_for(env, precheck=lambda root: (False, "no precheck"))
    assert "precheck" in str(ei.value)
    assert not any(c[0] == "play" for c in calls)


def test_no_play_without_software_control_gate(env, tmp_path):
    hw, calls = fake_hw(Clock())
    plan = plan_for(env)
    empty = tmp_path / "emptyroot"
    empty.mkdir()
    with pytest.raises(Exception):
        WR.run_wiener(plan, hw, root=str(empty), cache_dir=env["cache"], run=Whisper(GOOD_Z),
                      log=lambda s: None, git_info=lambda: ("abc", False))
    assert not any(c[0] == "play" for c in calls)


def test_wiener_run_refuses_when_frozen_h_changed_after_prereg(env):
    plan = plan_for(env)
    hw, calls = fake_hw(Clock())
    run(env, plan, hw)
    # a frozen_h.npz with a different hash after pre-registration
    fh = W.load_frozen_h(os.path.join(env["cal"], "frozen_h.npz"))
    W.save_frozen_h(W.FrozenH(fh.f, fh.H * 1.01, fh.C, fh.Pnn_silent, fh.lags, fh.excluded,
                              fh.source_dir), os.path.join(env["cal"], "frozen_h.npz"))
    hw2, calls2 = fake_hw(Clock())
    with pytest.raises(WR.PreregViolation):
        run(env, plan_for(env), hw2)
    assert not any(c[0] == "play" for c in calls2)


# --- Property 9: pre-registration ------------------------------------------------------------
def test_prereg_written_before_first_play_with_fields(env):
    seen = {}
    clock = Clock()
    hw, calls = fake_hw(clock)
    orig = hw.play

    def spy(path):
        pr = os.path.join(env["cal"], "prereg.json")
        if "snap" not in seen:
            seen["exists"] = os.path.exists(pr)
            seen["snap"] = json.load(open(pr)) if seen["exists"] else None
        orig(path)
    hw.play = spy
    run(env, plan_for(env), hw, git=lambda: ("deadbeef", True))
    assert seen["exists"]
    d = seen["snap"]
    assert d["gate"] == 0.5 and d["band_hz"] == [81.25, 148.75] and d["lag_search_s"] == 3.0
    assert d["min_repeat_z"] == 8 and d["min_usable_repeats"] == 3
    assert d["welch"] == {"window": "hann", "nperseg": 805, "noverlap": 402, "detrend": "linear"}
    assert d["lambda_rule"] == WR.LAMBDA_RULE
    assert d["primary_axis"] == "z" and d["written_before_first_playback"] is True
    assert d["frozen_h_sha256"] == W.sha256_file(os.path.join(env["cal"], "frozen_h.npz"))
    assert d["precheck_file"] == env["pc"] and d["precheck_sha256"] == W.sha256_file(env["pc"])
    assert d["git_commit"] == "deadbeef" and d["git_dirty"] is True
    assert d["previous_real_run"]["summary"].endswith("_controlled_summary")
    assert set(d["previous_real_run"]["dirs"]) == set(RN.PINNED_CAPTURES)


@pytest.mark.parametrize("field,value", [
    ("gate", 0.4), ("band_hz", [80.0, 150.0]), ("lag_search_s", 2.0),
    ("lambda_rule", "something else"), ("min_repeat_z", 5), ("welch", {"window": "hann"}),
    ("exploratory", {"z_mageq": {**M.MAGEQ, "cap_db": 30.0}}),
    ("exploratory", {"z_mageq": {**M.MAGEQ, "smoothing_bins": 3}}),
    ("exploratory", {"z_mageq": {**M.MAGEQ, "coherence_gate": 0.5}}),
    ("exploratory", {}),
])
def test_changed_prereg_refuses_reconstruction(env, field, value):
    p = plan_for(env)
    path, sha = WR.write_or_check_prereg(p, git_info=lambda: ("c", False))
    WR.verify_prereg(path, sha, p.frozen_path)          # intact: no error
    d = json.load(open(path))
    d[field] = value
    json.dump(d, open(path, "w"))
    with pytest.raises(WR.PreregViolation):
        WR.verify_prereg(path, sha, p.frozen_path)


def test_code_constant_change_refuses_reconstruction(env, monkeypatch):
    p = plan_for(env)
    path, sha = WR.write_or_check_prereg(p, git_info=lambda: ("c", False))
    monkeypatch.setattr(W, "GATE", 0.4)
    with pytest.raises(WR.PreregViolation):
        WR.verify_prereg(path, sha, p.frozen_path)


def test_missing_prereg_refuses(env):
    p = plan_for(env)
    with pytest.raises(WR.PreregViolation):
        WR.verify_prereg(os.path.join(env["cal"], "prereg.json"), "x", p.frozen_path)


# --- full fake run: provenance, alignment, scoring -------------------------------------------
def test_full_fake_run_manifests_and_verdict(env):
    clock = Clock()
    hw, calls = fake_hw(clock)
    out = run(env, plan_for(env), hw)
    plays = [c for c in calls if c[0] == "play"]
    assert len(plays) == 5
    assert out["result"] == Sc.SIGNAL and out["primary_axis"] == "z"
    pr_sha = W.sha256_file(os.path.join(env["cal"], "prereg.json"))
    fh_sha = W.sha256_file(os.path.join(env["cal"], "frozen_h.npz"))
    for label in ("silent1", "A1", "A2", "silent2", "B"):
        m = RN.read_manifest(out["run_dirs"][label])
        assert m["kind"] == "real" and m["status"] == "complete"
        assert m["run_variables"]["reconstruction"] == RN.WIENER_RECONSTRUCTION
        assert m["alignment"] == WR.ALIGNMENT
        assert m["prereg_sha256"] == pr_sha and m["frozen_h_sha256"] == fh_sha
        assert m["calibration_dir"] == env["cal"]
        assert RN.WIENER_DISCLOSURE in m["disclosures"]
        assert set(m["lag"]) >= {"samples", "ms", "corr_signed", "corr_abs", "z_score",
                                 "width95_ms", "envelope_lag_ms"}
        assert isinstance(m["fixed_lag_samples"], int)
        assert m["lag_reference"] == ("A" if label.startswith("silent") else label[0])
        listed = {v["candidate"] for v in m["recon"].values()}
        assert listed == {"x", "y", "z", "pc1", "z_fixedlag", "z_prev", "z_mageq"}
        assert m["transcripts"]["z"]["label"] == "primary"
        for c in ("x", "y", "pc1", "z_fixedlag", "z_prev"):
            assert "exploratory" in m["transcripts"][c]["label"]


def test_verdict_uses_z_only(env):
    good_x = {"A1_x": A, "A2_x": A, "B_x": B}
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw, tools=Whisper(good_x))   # x perfect, z empty
    assert out["result"] == Sc.NO_SIGNAL
    assert any(e["candidate"] == "x" and e["label"] == Sc.EXPLORATORY for e in out["exploratory"])


def test_z_fixedlag_never_enters_verdict(env):
    only_fixed = {"A1_z_fixedlag": A, "A2_z_fixedlag": A, "B_z_fixedlag": B}
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw, tools=Whisper(only_fixed))
    assert out["result"] == Sc.NO_SIGNAL
    assert "z_fixedlag" not in out["per_candidate"]


# --- report ----------------------------------------------------------------------------------
def test_report_contents_and_fixed_strings(env):
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw)
    r = out["report"]
    for k in ("A1", "A2", "B"):
        d = r["lags"][k]
        assert {"samples", "corr_signed", "z_score", "width95_ms"} <= set(d)
    for k in ("silent1", "silent2"):
        assert set(r["nulls"][k]) == {"A", "B"}
    assert len(r["calibration_coherence"]) == 67
    assert r["calibration_share_C_ge_0_5"] == pytest.approx(
        np.mean([c["C"] >= 0.5 for c in r["calibration_coherence"]]))
    assert len(r["a1_a2_coherence"]["bins"]) == 67
    assert isinstance(r["a2_sign_flipped_vs_a1_and_b"], bool)
    assert {"A1", "A2", "B"} <= set(r["own_vs_other"])
    assert "a1_a2_repeat_agreement_norm_wer" in r
    text = out["report_text"]
    assert RN.WIENER_DISCLOSURE in text
    assert WR.ALIGNMENT in text
    assert "12.42 ms" in text and "phase" in text
    assert "one session" in text and "not proof of a general method" in text
    assert "no signal observed" in text and "does not change" in text
    assert "real" in text and "UNVERIFIED" in text
    assert RN.read_manifest(out["summary_dir"])["report"]["lags"]["A1"]["samples"] == \
        r["lags"]["A1"]["samples"]


def test_report_has_no_pass_fail_wording_for_calibration(env):
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw)
    cal_part = json.dumps(out["report"]["calibration_coherence"]).lower()
    assert "pass" not in cal_part and "fail" not in cal_part


# --- CLI (in-process; hardware replaced by recorders that raise) ---------------------------------
@pytest.fixture
def cli(monkeypatch, env):
    mod = load_cli()

    def boom(*a, **k):
        raise AssertionError("hardware touched")
    monkeypatch.setattr(tr, "Hardware", boom)
    monkeypatch.setattr(tr, "play", boom)
    monkeypatch.setattr(tr, "Capture", boom)
    monkeypatch.setattr("subprocess.run", boom)
    return mod


class Args:
    def __init__(self, **kw):
        self.surface = SURFACE
        self.wpm = 170
        self.i_am_hands_off = False
        self.dry_run = False
        self.calibration_dir = None
        self.__dict__.update(kw)


def test_calibrate_refuses_without_hands_off(cli, capsys):
    assert cli.cmd_calibrate(Args()) == 5


def test_calibrate_refuses_placeholder_surface(cli):
    assert cli.cmd_calibrate(Args(surface="<text>", i_am_hands_off=True)) == 2


def test_calibrate_refuses_surface_not_matching_pinned(cli, env):
    assert cli.cmd_calibrate(Args(surface="on a desk", i_am_hands_off=True)) == 2


def test_calibrate_refuses_without_precheck(cli, env, monkeypatch):
    from vibrations import wiener_precheck as WP
    monkeypatch.setattr(WP, "precheck_ok", lambda root=RN.ROOT: (False, "none"))
    assert cli.cmd_calibrate(Args(i_am_hands_off=True)) == 3


def test_calibrate_dry_run_plans_and_calls_no_hardware(cli, env, capsys, monkeypatch):
    from vibrations import wiener_precheck as WP
    monkeypatch.setattr(WP, "precheck_ok", lambda root=RN.ROOT: (True, env["pc"]))
    assert cli.cmd_calibrate(Args(dry_run=True)) == 0
    out = capsys.readouterr().out
    assert SURFACE in out and "chirp" in out and "154" in out
    assert "frozen_h" in out or "freeze" in out


def test_wiener_run_refuses_without_hands_off(cli):
    assert cli.cmd_wiener_run(Args()) == 5


def test_wiener_run_refuses_without_frozen_h(cli, env, monkeypatch):
    from vibrations import wiener_precheck as WP
    monkeypatch.setattr(WP, "precheck_ok", lambda root=RN.ROOT: (True, env["pc"]))
    _rm_frozen(env)
    rc = cli.cmd_wiener_run(Args(i_am_hands_off=True, calibration_dir=env["cal"]))
    assert rc == 2


def test_wiener_run_dry_run_prints_plan(cli, env, capsys, monkeypatch):
    from vibrations import wiener_precheck as WP
    monkeypatch.setattr(WP, "precheck_ok", lambda root=RN.ROOT: (True, env["pc"]))
    rc = cli.cmd_wiener_run(Args(dry_run=True, calibration_dir=env["cal"]))
    out = capsys.readouterr().out
    assert rc == 0
    assert "reconstruction" in out and RN.WIENER_DISCLOSURE in out
    assert "frozen_h" in out and "prereg" in out
    assert not os.path.exists(os.path.join(env["cal"], "prereg.json"))


def test_cli_registers_subcommands(cli, monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "cmd_calibrate", lambda a: seen.append(("cal", a.surface)) or 0)
    monkeypatch.setattr(cli, "cmd_wiener_run", lambda a: seen.append(("wr", a.calibration_dir)) or 0)
    monkeypatch.setattr("sys.argv", ["x", "calibrate", "--surface", "s", "--dry-run"])
    assert cli.main() == 0
    monkeypatch.setattr("sys.argv", ["x", "wiener-run", "--surface", "s", "--calibration-dir",
                                     "d", "--dry-run"])
    assert cli.main() == 0
    assert seen == [("cal", "s"), ("wr", "d")]


# --- Requirement 9: z_mageq (exploratory, magnitude-only) -------------------------------------
def test_prereg_contains_z_mageq_settings(env):
    p = plan_for(env)
    path, _ = WR.write_or_check_prereg(p, git_info=lambda: ("c", False))
    d = json.load(open(path))
    assert d["exploratory"] == {"z_mageq": M.MAGEQ}
    assert d["exploratory"]["z_mageq"]["cap_db"] == 20.0
    assert d["exploratory"]["z_mageq"]["smoothing_bins"] == 5
    assert d["exploratory"]["z_mageq"]["coherence_gate"] is None


def test_prereg_record_shows_z_mageq_without_calibration():
    rec = WR.planned_prereg_constants()
    assert rec["exploratory"] == {"z_mageq": M.MAGEQ}
    assert rec["gate"] == 0.5 and rec["band_hz"] == [81.25, 148.75]


def test_code_mageq_constant_change_refuses_reconstruction(env, monkeypatch):
    p = plan_for(env)
    path, sha = WR.write_or_check_prereg(p, git_info=lambda: ("c", False))
    monkeypatch.setattr(M, "MAGEQ", {**M.MAGEQ, "cap_db": 25.0})
    with pytest.raises(WR.PreregViolation):
        WR.verify_prereg(path, sha, p.frozen_path)


def test_z_mageq_written_transcribed_and_labelled(env):
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw)
    for label in ("silent1", "A1", "A2", "silent2", "B"):
        m = RN.read_manifest(out["run_dirs"][label])
        e = m["recon"][f"{label}_z_mageq"]
        assert e["candidate"] == "z_mageq" and len(e["sha256"]) == 64
        assert m["transcripts"]["z_mageq"]["label"] == M.MAGEQ["label"]
        assert m["transcripts"]["z_mageq"]["vad"] is True


def test_verdict_ignores_z_mageq(env):
    only_mageq = {"A1_z_mageq": A, "A2_z_mageq": A, "B_z_mageq": B}
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw, tools=Whisper(only_mageq))
    assert out["result"] == Sc.NO_SIGNAL
    assert "z_mageq" not in out["per_candidate"]
    row = {r["candidate"]: r for r in out["report"]["z_variants"]["rules"]}
    assert row["z_mageq"]["meets_rules"] is True and row["z_mageq"]["label"] == M.MAGEQ["label"]
    assert row["z"]["meets_rules"] is False and row["z"]["label"] == "pre-registered"


def test_report_z_variants_table(env):
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw)
    tab = out["report"]["z_variants"]
    cands = ("z", "z_prev", "z_fixedlag", "z_mageq")
    rows = tab["rows"]
    assert {(r["capture"], r["candidate"]) for r in rows} == {
        (c, k) for c in ("silent1", "A1", "A2", "silent2", "B") for k in cands}
    for r in rows:
        assert "transcript" in r and "vad_segments" in r
        if r["capture"].startswith("silent"):
            assert "words" in r
        else:
            assert {"own_raw", "own_norm", "other_raw", "other_norm"} <= set(r)
    text = out["report_text"]
    assert "z variants (only z decides the verdict)" in text
    assert M.MAGEQ["label"] in text
    assert "z_fixedlag" in text and "z_prev" in text
