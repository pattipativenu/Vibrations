"""Task 9.1 (wiener-inverse-run, Requirement 10, D10): confirmatory held-out z_mageq session.
Fake hardware only, no playback. calibrate/wiener-run/confirmatory-run are never executed as
commands here; the module functions run in-process with fake hardware and fake Whisper.
"""
import dataclasses
import importlib.util
import json
import os
from pathlib import Path

import pytest

from test_controlled import Clock, FakeTools, fake_hw
from test_wiener_h import make_cal_dir
from vibrations import confirmatory as CF
from vibrations import controlled as C
from vibrations import freeze as FZ
from vibrations import mageq as M
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import signcons as SC
from vibrations import swcontrol as SW
from vibrations import tone_response as tr
from vibrations import wiener as W
from vibrations import wiener_run as WR

REPO = Path(__file__).resolve().parents[1]
SURFACE = ("On a bed in my bedroom, on a soft surface; lid open; fan running in the room; "
           "setup details not otherwise logged (unknown)")
Cc, Dd = CF.SENTENCES["C"], CF.SENTENCES["D"]


def load_cli():
    spec = importlib.util.spec_from_file_location("loopback_cli", REPO / "scripts/loopback.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- fake Whisper
class RunResult:
    def __init__(self, text, seg):
        self.stdout, self.returncode = text, 0
        self.stderr = f"Final speech segments after filtering: {seg}"


class CDWhisper(FakeTools):
    """Answers the full-run recon files by exact stem; say/afconvert via FakeTools."""
    def __init__(self, by_name=None):
        super().__init__()
        self.by_name = by_name or {}

    def __call__(self, cmd, **kw):
        if os.path.basename(cmd[0]) == "whisper-cli":
            stem = os.path.basename(cmd[-1])[:-4]
            text = self.by_name.get(stem, "")
            return RunResult(text, "1" if text else "0")
        return super().__call__(cmd, **kw)


class CDPrecheckWhisper(FakeTools):
    """For run_cd_precheck: C/D sentences on the main set, empty on the neg set."""
    def __init__(self, signal=True):
        super().__init__()
        self.signal = signal

    def __call__(self, cmd, **kw):
        if os.path.basename(cmd[0]) == "whisper-cli":
            name = os.path.basename(cmd[-1])
            neg = name.startswith("cdneg_")
            text = ""
            if self.signal and not neg:
                if name.startswith("cd_C1_") or name.startswith("cd_C2_"):
                    text = Cc
                elif name.startswith("cd_D_"):
                    text = Dd
            return RunResult(text, "1" if text else "0")
        return super().__call__(cmd, **kw)


GOOD = {"C1_z_mageq_sc": Cc, "C2_z_mageq_sc": Cc, "D_z_mageq_sc": Dd}


# ---------------------------------------------------------------- fixtures
def make_prev_session(tmp_path, surface=SURFACE):
    """A completed Wiener session: a summary dir pointing at one capture with its run_variables."""
    rv = dataclasses.asdict(dataclasses.replace(
        C.run_variables_for(SW.Plan(), surface), reconstruction=RN.WIENER_RECONSTRUCTION))
    cap = tmp_path / "prevses" / "20261203_164418_265298_A1"
    cap.mkdir(parents=True)
    json.dump({"kind": "real", "status": "complete", "created": "20261203_164418_265298",
               "run_variables": rv, "shift_params": {"s_hz": 73.75},
               "run_variables_reconstruction": RN.WIENER_RECONSTRUCTION},
              open(cap / "manifest.json", "w"))
    summ = tmp_path / "prevses" / "20261203_165323_395825_controlled_summary"
    summ.mkdir(parents=True)
    json.dump({"kind": "real", "status": "complete", "created": "20261203_165323_395825",
               "summary": {"run_dirs": {"A1": str(cap)}}},
              open(summ / "manifest.json", "w"))
    return str(summ)


CAL_CREATED = "20261201_100000_000000"
CD_CREATED = "20261201_090000_000000"          # C/D precheck pass, one hour before calibration


def set_cal_created(cal, created):
    mp = os.path.join(cal, "manifest.json")
    m = json.load(open(mp))
    m["created"] = created
    json.dump(m, open(mp, "w"))


@pytest.fixture
def env(tmp_path):
    cal, _ = make_cal_dir(tmp_path)
    m = json.load(open(os.path.join(cal, "manifest.json")))
    m["run_variables"] = {"surface": SURFACE, "volume": 100, "peak": 0.9}
    m["created"] = CAL_CREATED
    json.dump(m, open(os.path.join(cal, "manifest.json"), "w"))
    assert FZ.run_freeze(cal, log=lambda s: None) == 0
    prev = make_prev_session(tmp_path)
    cd = tmp_path / f"cd_{CD_CREATED}.json"
    cd.write_text(json.dumps({"created": CD_CREATED}))
    root = tmp_path / "loop"
    root.mkdir()
    return dict(tmp=tmp_path, cal=cal, prev=prev, cd=str(cd), root=str(root),
                cache=str(root / "c"))


def plan_for(env, surface=SURFACE):
    return CF.build_confirmatory_plan(
        surface, env["cal"], env["prev"], root=env["root"], cache_dir=env["cache"],
        run=CDWhisper(GOOD), cd_precheck_ok=lambda root: (True, env["cd"]))


def run(env, plan, hw, tools=None):
    return CF.run_confirmatory(plan, hw, root=env["root"], cache_dir=env["cache"],
                               run=tools or CDWhisper(GOOD), log=lambda s: None,
                               git_info=lambda: ("abc123", False))


# ---------------------------------------------------------------- content words (Req 10.4)
def test_tokenize_and_content_words():
    assert CF.tokenize("The green, bicycle!") == ["the", "green", "bicycle"]
    assert CF.content_words("The green bicycle") == frozenset({"green", "bicycle"})


def test_content_word_sets_match_requirement():
    rep = CF.overlap_report()
    assert rep["content"]["A"] == ["bicycle", "fence", "green", "leaned", "old"]
    assert rep["content"]["B"] == ["drifted", "harbor", "purple", "seven", "umbrellas"]
    assert rep["content"]["C"] == ["copper", "evening", "gardens", "glowed", "lanterns",
                                   "quiet", "rain"]
    assert rep["content"]["D"] == ["circled", "dawn", "distant", "kites", "rivers", "silver",
                                   "three"]


def test_all_pairwise_overlaps_empty():
    rep = CF.overlap_report()
    assert set(rep["pairs"]) == {"C|D", "C|A", "C|B", "D|A", "D|B"}
    assert all(v == [] for v in rep["pairs"].values())
    assert CF.check_no_overlap()["pairs"]["C|D"] == []


def test_check_no_overlap_refuses_planted_overlap():
    texts = {"A": Sc.SENTENCES["A"], "B": Sc.SENTENCES["B"],
             "C": "Copper lanterns and a green bicycle", "D": Dd}
    with pytest.raises(RN.PlanRefused, match="overlap"):
        CF.check_no_overlap(texts)


# ---------------------------------------------------------------- C/D code-path precheck (Req 10.6)
@pytest.fixture
def noise(tmp_path):
    import numpy as np
    paths = []
    for i, nm in enumerate(("n1.csv", "n2.csv")):
        p = tmp_path / nm
        rng = np.random.default_rng(i + 1)
        t = 1000.0 + np.arange(int(95.0 * 805.0)) / 805.0
        z = -1.0 + 2e-5 * rng.standard_normal(len(t))
        with open(p, "w") as f:
            f.write("t_s,x_g,y_g,z_g\n")
            for row in np.column_stack([t, np.zeros_like(t), np.zeros_like(t), z]):
                f.write(f"{row[0]:.9f},{row[1]:.8f},{row[2]:.8f},{row[3]:.8f}\n")
        paths.append(str(p))
    return paths


def test_cd_precheck_uses_the_given_cache_only(tmp_path, noise):
    root, cache = str(tmp_path / "loop"), tmp_path / "tmpcache"
    CF.run_cd_precheck(root=root, noise_paths=noise, run=CDPrecheckWhisper(True),
                       cache_dir=str(cache), log=lambda s: None)
    idx = json.load(open(cache / "index.json"))
    texts = {v["text"] for v in idx.values()}
    assert {Cc, Dd} <= texts
    assert all(v["path"].startswith(str(cache)) for v in idx.values())


def test_cd_precheck_records_its_created_stamp(tmp_path, noise):
    root = str(tmp_path / "loop")
    out = CF.run_cd_precheck(root=root, noise_paths=noise, run=CDPrecheckWhisper(True),
                             cache_dir=str(tmp_path / "c"), log=lambda s: None)
    assert os.path.basename(out["gate_file"]) == f"cd_{out['created']}.json"


def test_cd_precheck_passes_and_is_separate_from_ab(tmp_path, noise):
    root = str(tmp_path / "loop")
    out = CF.run_cd_precheck(root=root, noise_paths=noise, run=CDPrecheckWhisper(True),
                             cache_dir=str(tmp_path / "c"), log=lambda s: None)
    assert out["passed"] is True
    assert out["label"] == CF.CD_PRECHECK_LABEL
    assert "mageq.py" in out["source_sha256"]
    files = os.listdir(os.path.join(root, CF.CD_PRECHECK_DIR))
    assert any(f.startswith("cd_") and f.endswith(".json") for f in files)
    # the A/B attempt directory is untouched
    assert not os.path.exists(os.path.join(root, "wiener_precheck"))
    assert CF.cd_precheck_ok(root)[0] is True


def test_cd_precheck_ok_false_on_snr_or_source_or_param_change(tmp_path, noise):
    root = str(tmp_path / "loop")
    CF.run_cd_precheck(root=root, noise_paths=noise, run=CDPrecheckWhisper(True),
                       cache_dir=str(tmp_path / "c"), log=lambda s: None)
    gf = sorted(Path(root, CF.CD_PRECHECK_DIR).glob("cd_*.json"))[0]
    d = json.load(open(gf))
    assert d["snr_db"] == 10.0
    d["snr_db"] = 5.0
    json.dump(d, open(gf, "w"))
    assert CF.cd_precheck_ok(root)[0] is False
    d["snr_db"] = 10.0
    d["source_sha256"] = dict(d["source_sha256"], **{"mageq.py": "0" * 64})
    json.dump(d, open(gf, "w"))
    assert CF.cd_precheck_ok(root)[0] is False


def test_cd_precheck_ok_false_when_no_attempt(tmp_path):
    assert CF.cd_precheck_ok(str(tmp_path / "loop"))[0] is False


# ---------------------------------------------------------------- plan + one variable (Req 10.1, 10.7)
def test_plan_changes_only_reconstruction(env):
    p = plan_for(env)
    assert p.controlled.change["changed_variables"] == ["reconstruction"]
    assert p.controlled.run_variables.reconstruction == CF.RECONSTRUCTION
    assert p.controlled.primary_axis == "z_mageq_sc"
    assert dict(p.controlled.sw.sentences) == CF.SENTENCES


def test_plan_refuses_surface_not_matching_previous(env):
    with pytest.raises(RN.PlanRefused):
        plan_for(env, surface="on a desk, lid open")


def test_plan_refuses_placeholder_surface(env):
    with pytest.raises(RN.PlanRefused):
        plan_for(env, surface="<text>")


def test_plan_refuses_without_cd_precheck(env):
    with pytest.raises(Exception) as ei:
        CF.build_confirmatory_plan(SURFACE, env["cal"], env["prev"], root=env["root"],
                                   cd_precheck_ok=lambda root: (False, "none"))
    assert "precheck" in str(ei.value).lower()


def test_plan_refuses_without_frozen_h(env):
    os.remove(os.path.join(env["cal"], "frozen_h.npz"))
    with pytest.raises(RN.PlanRefused):
        plan_for(env)


def test_plan_refuses_non_calibration_dir(env):
    mp = os.path.join(env["cal"], "manifest.json")
    m = json.load(open(mp))
    m["kind"] = "real"
    json.dump(m, open(mp, "w"))
    with pytest.raises(RN.PlanRefused):
        plan_for(env)


# ---------------------------------------------------------------- C/D WAV provenance (Part A.3)
class Recorder(CDWhisper):
    def __init__(self):
        super().__init__(GOOD)
        self.cmds = []

    def __call__(self, cmd, **kw):
        self.cmds.append(list(cmd))
        return super().__call__(cmd, **kw)


def test_cd_wavs_come_from_say_to_a_file_and_hashes_are_preregistered(env):
    rec = Recorder()
    p = CF.build_confirmatory_plan(SURFACE, env["cal"], env["prev"], root=env["root"],
                                   cache_dir=env["cache"], run=rec,
                                   cd_precheck_ok=lambda root: (True, env["cd"]))
    says = [c for c in rec.cmds if os.path.basename(c[0]) == "say"]
    assert len(says) == 2
    for c in says:
        assert "-o" in c and c[c.index("-o") + 1].endswith(".aiff")   # writes a file, plays nothing
    assert not any(os.path.basename(c[0]) in ("afplay", "osascript") for c in rec.cmds)
    path, _ = CF.write_or_check_prereg(p, git_info=lambda: ("c", False))
    d = json.load(open(path))
    for k in ("C", "D"):
        assert d["played_sha256"][k] == W.sha256_file(p.played[k][0])


# ---------------------------------------------------------------- freshness (Req 10.5, 10.7; fix b)
def test_plan_refuses_calibration_with_existing_prereg(env):
    with open(os.path.join(env["cal"], CF.PREREG_NAME), "w") as f:
        json.dump({"inverse": "an earlier session"}, f)
    with pytest.raises(RN.PlanRefused, match="prereg"):
        plan_for(env)


def test_plan_refuses_calibration_older_than_cd_precheck(env):
    set_cal_created(env["cal"], "20261201_080000_000000")     # before the 09:00 precheck pass
    with pytest.raises(RN.PlanRefused, match="older than") as ei:
        plan_for(env)
    assert "1.0 h" in str(ei.value)


def test_plan_refuses_calibration_without_created_stamp(env):
    mp = os.path.join(env["cal"], "manifest.json")
    m = json.load(open(mp))
    m.pop("created")
    json.dump(m, open(mp, "w"))
    with pytest.raises(RN.PlanRefused, match="created"):
        plan_for(env)


def test_plan_reports_calibration_age(env):
    p = plan_for(env)
    fr = p.freshness
    assert fr["calibration_created"] == CAL_CREATED
    assert fr["cd_precheck_created"] == CD_CREATED
    assert fr["calibration_after_precheck_s"] == pytest.approx(3600.0)
    assert fr["calibration_age_s"] > 0
    assert any("calibration age" in ln for ln in CF.dry_run_lines(p))


def test_old_wiener_calibration_is_refused_by_the_prereg_rule(env):
    # the 20261203_163416 calibration holds the Wiener session's prereg.json
    with open(os.path.join(env["cal"], CF.PREREG_NAME), "w") as f:
        json.dump(WR.planned_prereg_constants(), f)
    with pytest.raises(RN.PlanRefused):
        plan_for(env)


def test_run_rechecks_freshness_before_hardware(env):
    p = plan_for(env)
    with open(os.path.join(env["cal"], CF.PREREG_NAME), "w") as f:
        json.dump({"inverse": "stale"}, f)
    hw, calls = fake_hw(Clock())
    with pytest.raises(RN.PlanRefused):
        run(env, p, hw)
    assert not any(c[0] == "play" for c in calls)


# ---------------------------------------------------------------- mid-run prereg failure (Req 10.11; fix c)
def test_midrun_prereg_failure_is_not_evaluated_and_keeps_artifacts(env):
    clock = Clock()
    hw, calls = fake_hw(clock)
    orig = hw.play
    state = {"n": 0}

    def tamper_on_first_play(path):
        state["n"] += 1
        if state["n"] == 1:                          # C1 plays; its reconstruction must refuse
            pr = os.path.join(env["cal"], CF.PREREG_NAME)
            d = json.load(open(pr))
            d["gate"] = 0.4
            json.dump(d, open(pr, "w"))
        orig(path)
    hw.play = tamper_on_first_play
    out = run(env, plan_for(env), hw)
    assert out["result"] == "not evaluated"
    assert "prereg" in out["reason"].lower() and "C1" in out["reason"]
    assert sum(1 for c in calls if c[0] == "play") == 1        # nothing played after the failure
    assert list(out["run_dirs"]) == ["silent1", "C1"]
    s1 = RN.read_manifest(out["run_dirs"]["silent1"])
    assert s1["status"] == "complete"
    c1 = RN.read_manifest(out["run_dirs"]["C1"])
    assert c1["status"] != "complete" and "prereg" in (c1.get("status_reason") or "").lower()
    assert os.path.exists(os.path.join(out["run_dirs"]["C1"], "sensor.csv"))
    sm = RN.read_manifest(out["summary_dir"])
    assert sm["report"]["result"] == "not evaluated"
    assert "prereg" in sm["report"]["reason"].lower()
    assert "not evaluated" in out["report_text"]


# ---------------------------------------------------------------- prereg (Req 10.8)
def test_prereg_contents(env):
    p = plan_for(env)
    path, sha = CF.write_or_check_prereg(p, git_info=lambda: ("deadbeef", True))
    d = json.load(open(path))
    assert d["session_type"] == CF.SESSION_TYPE and d["primary_axis"] == "z_mageq_sc"
    assert d["sentences"] == CF.SENTENCES
    assert set(d["played_sha256"]) == {"C", "D"} and all(len(v) == 64 for v in d["played_sha256"].values())
    assert d["overlap"]["pairs"]["C|D"] == []
    assert d["cd_precheck_file"] == env["cd"]
    assert d["cd_precheck_sha256"] == W.sha256_file(env["cd"])
    assert d["previous_session"] == env["prev"]
    assert d["exploratory"]["z_mageq"] == M.MAGEQ
    assert d["git_commit"] == "deadbeef" and d["git_dirty"] is True
    CF.verify_prereg(path, sha, p.frozen_path)          # intact


@pytest.mark.parametrize("field,value", [
    ("gate", 0.4), ("primary_axis", "z"), ("session_type", "other"),
])
def test_changed_prereg_refuses(env, field, value):
    p = plan_for(env)
    path, sha = CF.write_or_check_prereg(p, git_info=lambda: ("c", False))
    d = json.load(open(path))
    d[field] = value
    json.dump(d, open(path, "w"))
    with pytest.raises(WR.PreregViolation):
        CF.verify_prereg(path, sha, p.frozen_path)


def test_changed_mageq_constant_refuses(env, monkeypatch):
    p = plan_for(env)
    path, sha = CF.write_or_check_prereg(p, git_info=lambda: ("c", False))
    monkeypatch.setattr(M, "MAGEQ", {**M.MAGEQ, "cap_db": 25.0})
    with pytest.raises(WR.PreregViolation):
        CF.verify_prereg(path, sha, p.frozen_path)


# ---------------------------------------------------------------- full fake run (Req 10.2, 10.3, 10.9-10.13)
def test_full_run_order_and_no_play_on_silent(env):
    clock = Clock()
    hw, calls = fake_hw(clock)
    out = run(env, plan_for(env), hw)
    plays = [c for c in calls if c[0] == "play"]
    assert len(plays) == 3                      # C1, C2, D only; silent runs play nothing
    names = [os.path.basename(c[1]) for c in plays]
    assert not any("silence" in n for n in names)
    assert list(out["run_dirs"]) == ["silent1", "C1", "C2", "silent2", "D"]


def test_full_run_signal_and_strong(env):
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw)
    assert out["result"] == Sc.SIGNAL
    assert out["primary_axis"] == "z_mageq_sc"
    assert out["strong_signal"] is True
    for label in ("silent1", "C1", "C2", "silent2", "D"):
        m = RN.read_manifest(out["run_dirs"][label])
        assert m["run_variables"]["reconstruction"] == CF.RECONSTRUCTION
        assert m["alignment"] == WR.ALIGNMENT
        assert CF.DATA_LABEL in m["data_label"] or m["data_label"] == CF.DATA_LABEL
        assert CF.DISCLOSURE in m["disclosures"]
        listed = {v["candidate"] for v in m["recon"].values()}
        assert listed == {"x", "y", "z", "pc1", "z_fixedlag", "z_prev", "z_mageq",
                          "z_mageq_sc", "z_mageq_sc_despike", "z_wiener_sc"}
        assert m["transcripts"]["z_mageq_sc"]["label"] == "primary"
        for c in ("x", "y", "z", "pc1", "z_fixedlag", "z_prev", "z_mageq",
                  "z_mageq_sc_despike", "z_wiener_sc"):
            assert "exploratory" in m["transcripts"][c]["label"]


def test_verdict_uses_z_mageq_sc_only(env):
    # z (Wiener) perfect, z_mageq_sc empty -> still no signal
    only_z = {"C1_z": Cc, "C2_z": Cc, "D_z": Dd}
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw, tools=CDWhisper(only_z))
    assert out["result"] == Sc.NO_SIGNAL
    assert "z_mageq_sc" in out["per_candidate"] and "z" not in out["per_candidate"]


def test_strong_signal_reported_but_does_not_change_verdict(env):
    # C1 wrong (rule b fails), C2 and D correct -> strong True, verdict no signal
    tools = CDWhisper({"C1_z_mageq_sc": Dd, "C2_z_mageq_sc": Cc, "D_z_mageq_sc": Dd})
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw, tools=tools)
    assert out["result"] == Sc.NO_SIGNAL
    assert out["strong_signal"] is True
    assert "b" in out["not_met"]


def test_invalid_capture_is_not_evaluated(env):
    hw, _ = fake_hw(Clock(), cap_kw={"fs": 100.0})     # rate far from 805 -> invalid
    out = run(env, plan_for(env), hw)
    assert out["result"] == "not evaluated"
    assert "reason" in out


def test_report_framing_and_stop_on_no_signal(env):
    only_z = {"C1_z": Cc}                               # z_mageq empty -> no signal
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw, tools=CDWhisper(only_z))
    text = out["report_text"]
    assert CF.DATA_LABEL in text
    assert CF.DISCLOSURE in text
    assert "supports but does not prove a general method" in text
    assert "no signal observed" in text
    assert "one session" in text.lower()
    assert "stop and report no signal observed" in text
    sm = RN.read_manifest(out["summary_dir"])
    assert sm["report"]["result"] == Sc.NO_SIGNAL


def test_report_has_strong_statement_on_signal(env):
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw)
    assert "strong signal" in out["report_text"].lower()
    assert "supports but does not prove a general method" in out["report_text"]


# ---------------------------------------------------------------- prereg written before first play (Req 10.8)
def test_prereg_written_before_first_play(env):
    seen = {}
    clock = Clock()
    hw, calls = fake_hw(clock)
    orig = hw.play

    def spy(path):
        pr = os.path.join(env["cal"], CF.PREREG_NAME)
        if "exists" not in seen:
            seen["exists"] = os.path.exists(pr)
        orig(path)
    hw.play = spy
    run(env, plan_for(env), hw)
    assert seen["exists"] is True


# ---------------------------------------------------------------- CLI (in-process; recorders raise)
@pytest.fixture
def cli(monkeypatch):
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
        self.previous_session = None
        self.__dict__.update(kw)


def test_cli_confirmatory_refuses_without_hands_off(cli):
    assert cli.cmd_confirmatory_run(Args()) == 5


def test_cli_confirmatory_refuses_placeholder(cli):
    assert cli.cmd_confirmatory_run(Args(surface="<text>", i_am_hands_off=True)) == 2


def test_cli_confirmatory_dry_run_plays_nothing(cli, env, monkeypatch):
    from vibrations import confirmatory as CFmod
    monkeypatch.setattr(CFmod, "cd_precheck_ok", lambda root=RN.ROOT: (True, env["cd"]))
    rc = cli.cmd_confirmatory_run(Args(dry_run=True, calibration_dir=env["cal"],
                                       previous_session=env["prev"]))
    assert rc == 0
    assert not os.path.exists(os.path.join(env["cal"], CF.PREREG_NAME))


def test_cli_registers_confirmatory_run(cli, monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "cmd_confirmatory_run",
                        lambda a: seen.append((a.surface, a.calibration_dir, a.previous_session)) or 0)
    monkeypatch.setattr("sys.argv", ["x", "confirmatory-run", "--surface", "s",
                                     "--calibration-dir", "d", "--previous-session", "p",
                                     "--dry-run"])
    assert cli.main() == 0
    assert seen == [("s", "d", "p")]


# ---------------------------------------------------------------- live per-capture log line
def test_live_log_line_shows_the_primary_axis(env):
    lines = []
    hw, _ = fake_hw(Clock())
    CF.run_confirmatory(plan_for(env), hw, root=env["root"], cache_dir=env["cache"],
                        run=CDWhisper(GOOD), log=lines.append, git_info=lambda: ("c", False))
    per_capture = [l for l in lines if "[real]" in l and "vad=" in l]
    assert len(per_capture) == 5
    for l in per_capture:
        assert "[real] z_mageq_sc: vad=" in l and "[real] z: vad=" not in l
    assert any("C1 [real] z_mageq_sc: vad=1" in l and Cc in l for l in per_capture)


# ---------------------------------------------------------------- confirmatory-precheck CLI (Amendment 10A)
def _stub_precheck(monkeypatch, passed=True, flipped_passed=True, tmp="x"):
    def fake(root=RN.ROOT, **kw):
        flip = {"passed": flipped_passed, "result": Sc.SIGNAL if flipped_passed else Sc.NO_SIGNAL,
                "rules": {"a": True, "b": flipped_passed, "c": flipped_passed},
                "frozen_share": {"n": 14, "total": 67}, "sc_share": {"n": 60, "total": 67}}
        return {"passed": passed, "result": Sc.SIGNAL if passed else Sc.NO_SIGNAL,
                "rules": {"a": True, "b": passed, "c": passed}, "not_met": [],
                "negative_control_met_rules": False, "label": CF.CD_PRECHECK_LABEL,
                "gate_file": f"{tmp}/cd_x.json", "unflipped": {"passed": passed}, "flipped": flip,
                "stop_before_calibration": not flipped_passed}
    monkeypatch.setattr(CF, "run_cd_precheck", fake)


def test_cli_confirmatory_precheck_registered(cli, monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "cmd_confirmatory_precheck", lambda a: seen.append(1) or 0)
    monkeypatch.setattr("sys.argv", ["x", "confirmatory-precheck"])
    assert cli.main() == 0 and seen == [1]


def test_cli_confirmatory_precheck_prints_overlap_label_and_flipped_numbers(cli, monkeypatch, capsys):
    _stub_precheck(monkeypatch)
    assert cli.cmd_confirmatory_precheck(Args()) == 0
    out = capsys.readouterr().out
    assert "SIMULATED" in out and CF.CD_PRECHECK_LABEL in out
    assert "C|D" in out and "[]" in out                       # content-word overlap printed
    assert "14/67" in out and "60/67" in out                  # flipped case: Frozen_H vs H_sc


def test_cli_confirmatory_precheck_unflipped_failure_exits_3(cli, monkeypatch):
    _stub_precheck(monkeypatch, passed=False)
    assert cli.cmd_confirmatory_precheck(Args()) == 3


def test_cli_confirmatory_precheck_flipped_failure_exits_4_and_says_stop(cli, monkeypatch, capsys):
    _stub_precheck(monkeypatch, passed=True, flipped_passed=False)
    assert cli.cmd_confirmatory_precheck(Args()) == 4
    out = capsys.readouterr().out
    assert "STOP" in out and "do not tune" in out.lower()


def test_cli_confirmatory_precheck_refuses_overlap_before_running(cli, monkeypatch):
    called = []
    monkeypatch.setattr(CF, "run_cd_precheck", lambda *a, **k: called.append(1))
    monkeypatch.setattr(CF, "check_no_overlap",
                        lambda *a, **k: (_ for _ in ()).throw(RN.PlanRefused("overlap")))
    assert cli.cmd_confirmatory_precheck(Args()) == 2
    assert not called


# ---------------------------------------------------------------- Property 14
def test_property14_confirmatory_integrity(env):
    # held-out content words disjoint; verdict z_mageq only; strong never flips verdict; prereg immutable
    rep = CF.overlap_report()
    for pair in rep["pairs"].values():
        assert pair == []
    p = plan_for(env)
    assert p.controlled.primary_axis == "z_mageq_sc"
    path, sha = CF.write_or_check_prereg(p, git_info=lambda: ("c", False))
    d = json.load(open(path))
    d["sentences"] = {"C": "different text", "D": Dd}
    json.dump(d, open(path, "w"))
    with pytest.raises(WR.PreregViolation):
        CF.verify_prereg(path, sha, p.frozen_path)


# ---------------------------------------------------------------- Amendment 10A (z_mageq_sc)
def test_10a_planned_constants_use_sc_primary_and_settings():
    rec = CF.planned_prereg_constants()
    assert rec["primary_axis"] == "z_mageq_sc"
    assert rec["signcons"] == SC.SIGNCONS and rec["despike"] == SC.DESPIKE


def test_10a_prereg_requires_sc_h_and_refuses_setting_or_hash_change(env):
    p = plan_for(env)
    path, sha = CF.write_or_check_prereg(p, git_info=lambda: ("c", False))
    d = json.load(open(path))
    assert d["frozen_h_sc_sha256"] == W.sha256_file(os.path.join(env["cal"], "frozen_h_sc.npz"))
    assert d["signcons"] == SC.SIGNCONS and d["despike"] == SC.DESPIKE
    d["signcons"] = {**SC.SIGNCONS, "window_samples": 4}
    json.dump(d, open(path, "w"))
    with pytest.raises(WR.PreregViolation):
        CF.verify_prereg(path, sha, p.frozen_path)


def test_10a_verdict_uses_sc_primary_only(env):
    # All exploratory candidates exact, primary empty: no signal observed.
    tools = CDWhisper({"C1_z_mageq": Cc, "C2_z_mageq": Cc, "D_z_mageq": Dd,
                       "C1_z_mageq_sc_despike": Cc, "C2_z_mageq_sc_despike": Cc,
                       "D_z_mageq_sc_despike": Dd, "C1_z_wiener_sc": Cc,
                       "C2_z_wiener_sc": Cc, "D_z_wiener_sc": Dd})
    hw, _ = fake_hw(Clock())
    out = run(env, plan_for(env), hw, tools=tools)
    assert out["result"] == Sc.NO_SIGNAL and out["primary_axis"] == "z_mageq_sc"
    assert "stop and report no signal observed" in out["report_text"]


def test_10a_cd_precheck_records_unflipped_hard_gate_and_flipped_report(tmp_path, noise):
    root = str(tmp_path / "loop")
    out = CF.run_cd_precheck(root=root, noise_paths=noise, cache_dir=str(tmp_path / "cache"),
                             run=CDPrecheckWhisper(True), log=lambda s: None)
    assert out["unflipped"]["passed"] is True
    assert {"rules", "transcripts", "frozen_share", "sc_share"} <= set(out["flipped"])
    assert out["passed"] is True                 # flipped does not move the gate


def test_10a_cd_precheck_flipped_failure_reports_and_stops(tmp_path, noise):
    root = str(tmp_path / "loop")
    # Main unflipped recognises sentences; flipped case's fake recognizer emits empty text.
    out = CF.run_cd_precheck(root=root, noise_paths=noise, cache_dir=str(tmp_path / "cache"),
                             run=CDPrecheckWhisper(True), flipped_run=CDPrecheckWhisper(False),
                             log=lambda s: None)
    assert out["unflipped"]["passed"] is True
    assert out["flipped"]["passed"] is False
    assert out["stop_before_calibration"] is True
    assert CF.cd_precheck_ok(root)[0] is True      # unflipped is the only hard gate


def test_10a_disclosure_mentions_seen_data_and_no_cd_transcript():
    assert "seen before adoption" in CF.SC_DISCLOSURE
    assert "A1 0.625" in CF.SC_DISCLOSURE and "A2 0.25" in CF.SC_DISCLOSURE and "B 0.0" in CF.SC_DISCLOSURE
    assert "not chosen from any C/D transcript" in CF.SC_DISCLOSURE
