"""Tests for vibrations.controlled (loopback-pipeline task 7). Fake hardware only, no playback."""
import json
import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from vibrations import controlled as C
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import source as S
from vibrations import swcontrol as SW
from vibrations import tone_response as tr

REPO = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    not all((REPO / p).exists() for p in SW.CAPTURES.values()),
    reason="runs/slice captures not present")
FS = 804.9
SURFACE = "desk, lid open, on its feet"


class FakeTools:
    """say/afconvert write a tone; whisper answers from the recon file's label."""

    def __init__(self, answers=None):
        self.answers = answers or {"silent1": "", "silent2": "", "sw_silence": "",
                                   "A1": Sc.SENTENCES["A"], "A2": Sc.SENTENCES["A"],
                                   "sw_A": Sc.SENTENCES["A"],
                                   "B": Sc.SENTENCES["B"], "sw_B": Sc.SENTENCES["B"]}

    def __call__(self, cmd, **kw):
        base = os.path.basename(cmd[0])
        assert base in ("say", "afconvert", "whisper-cli"), base
        if base == "afconvert":
            t = np.arange(16000) / 16000
            sf.write(cmd[-1], 0.5 * np.sin(2 * np.pi * 1000 * t), 16000, subtype="PCM_16")
            return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()
        if base == "whisper-cli":
            stem = os.path.basename(cmd[-1]).rsplit("_", 1)[0]  # drop _<cand>.wav
            text = self.answers.get(stem, "")
            seg = "1" if text else "0"
            return type("R", (), {"stdout": text,
                                  "stderr": f"Final speech segments after filtering: {seg}",
                                  "returncode": 0})()
        return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()


class Clock:
    def __init__(self):
        self.now = 0.0


class FakeCapture:
    def __init__(self, clock, fs=FS, deliver=True):
        self.clock, self.fs, self.deliver = clock, fs, deliver
        self.t0 = None
        self.stopped = False

    def start(self, timeout_s):
        self.t0 = self.clock.now
        return self.deliver

    def mark(self):
        return 0 if self.t0 is None else int((self.clock.now - self.t0) * self.fs)

    def stop(self):
        self.stopped = True

    def array(self):
        n = self.mark()
        t = 1000.0 + np.arange(n) / self.fs
        z = -1.0 + 1e-3 * np.sin(2 * np.pi * 100.0 * t)
        return np.column_stack([t, np.zeros(n), np.zeros(n), z])


def fake_hw(clock, state=None, cap_kw=None, calls=None):
    calls = calls if calls is not None else []
    st = dict(state or {"device": "MacBook Air Speakers", "transport": "Built-in",
                        "volume": 50, "muted": False})

    def play(path):
        calls.append(("play", os.path.basename(path)))
        clock.now += 2.0

    def setv(v):
        calls.append(("set_volume", v))
        st["volume"] = v

    def sleep(sec):
        clock.now += sec

    return tr.Hardware(audio_state=lambda: dict(st), set_volume=setv, play=play,
                       imu_available=lambda: True,
                       capture_factory=lambda: FakeCapture(clock, **(cap_kw or {})),
                       sleep=sleep, model=lambda: "Mac16,13"), calls


def seed_gate(tmp_path, run, result="signal"):
    """Create a software-control gate outcome under tmp_path for SW.Plan()."""
    answers = None if result == "signal" else {"sw_A": "", "sw_B": "", "sw_silence": "x"}
    SW.run_software_control(SW.Plan(), root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                            run=FakeTools(answers), log=lambda s: None)


# --- plan building (no hardware, no playback) -----------------------------------------
def test_build_plan_is_one_change_from_slice(tmp_path):
    p = C.build_plan(SURFACE, root=str(tmp_path / "loop"), slice_root=str(REPO / "runs/slice"))
    assert p.change["groups"] == [["s_hz", "playback_bandlimit"]]
    assert p.run_variables.factor == 40 and p.run_variables.volume == 100
    assert "provenance of s" in p.change["one_variable_caveat"]


def test_build_plan_refuses_non_40_factor(tmp_path):
    with pytest.raises(RN.PlanRefused, match="40"):
        C.build_plan(SURFACE, SW.Plan(factor=20, factor_approved=True),
                     root=str(tmp_path / "loop"), slice_root=str(REPO / "runs/slice"))


def test_build_plan_refuses_empty_surface(tmp_path):
    with pytest.raises(RN.PlanRefused, match="surface"):
        C.build_plan("  ", root=str(tmp_path / "loop"), slice_root=str(REPO / "runs/slice"))


# --- Property 9: no play without gate_ok and check_one_variable ------------------------
def test_gate_closed_refuses_before_any_play(tmp_path):
    run = FakeTools()
    clock = Clock()
    hw, calls = fake_hw(clock)
    plan = C.build_plan(SURFACE, root=str(tmp_path), slice_root=str(REPO / "runs/slice"))
    # no gate seeded
    with pytest.raises(C.GateClosed):
        C.run_controlled(plan, hw, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                         run=run, log=lambda s: None)
    assert ("play",) not in [(c[0],) for c in calls]
    assert not any(c[0] == "play" for c in calls)


def test_failing_gate_refuses_before_any_play(tmp_path):
    run = FakeTools()
    clock = Clock()
    hw, calls = fake_hw(clock)
    seed_gate(tmp_path, run, result="nosignal")
    plan = C.build_plan(SURFACE, root=str(tmp_path), slice_root=str(REPO / "runs/slice"))
    with pytest.raises(C.GateClosed):
        C.run_controlled(plan, hw, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                         run=run, log=lambda s: None)
    assert not any(c[0] == "play" for c in calls)


def test_two_variable_plan_refused_before_play(tmp_path, monkeypatch):
    run = FakeTools()
    clock = Clock()
    hw, calls = fake_hw(clock)
    seed_gate(tmp_path, run)
    plan = C.build_plan(SURFACE, root=str(tmp_path), slice_root=str(REPO / "runs/slice"))
    # previous real run already shifted (s nonzero) but at a different volume and peak,
    # so the controlled plan changes two counted variables (volume and peak)
    prev = C.run_variables_for(SW.Plan(), SURFACE)
    monkeypatch.setattr(RN, "previous_real_run",
                        lambda *a, **k: ("fake", RN.RunVariables(
                            **dict(prev.record(), volume=50, peak=0.5)), []))
    with pytest.raises(RN.PlanRefused):
        C.run_controlled(plan, hw, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                         run=run, log=lambda s: None)
    assert not any(c[0] == "play" for c in calls)


# --- full controlled run with fake hardware -------------------------------------------
def test_controlled_run_signal_observed(tmp_path):
    run = FakeTools()
    clock = Clock()
    calls = []
    hw, calls = fake_hw(clock)
    seed_gate(tmp_path, run)
    plan = C.build_plan(SURFACE, root=str(tmp_path), slice_root=str(REPO / "runs/slice"))
    out = C.run_controlled(plan, hw, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                           run=run, log=lambda s: None)
    # order: gate check happens before the first play
    play_calls = [c[1] for c in calls if c[0] == "play"]
    assert len(play_calls) == 5
    assert out["result"] == Sc.SIGNAL and out["rules"] == {"a": True, "b": True, "c": True}
    assert out["repeat_agreement_a1_a2_norm_wer"] == 0.0
    assert out["limits"].startswith("covers one device")
    # five run dirs + a summary, all complete
    for lab in ("silent1", "A1", "A2", "silent2", "B"):
        m = json.load(open(Path(out["run_dirs"][lab]) / "manifest.json"))
        assert m["status"] == "complete" and m["kind"] == "real"
        assert m["run_variables"]["factor"] == 40
        assert "s_hz and playback_bandlimit" in m["one_variable_caveat"]
        assert m["sensor"]["n"] > 0 and "baseline_std_mg" in m["sensor"]
    # volume restored to 50 after each run
    assert calls[-1] == ("set_volume", 50)


def test_controlled_live_log_line_unchanged_for_z_primary(tmp_path):
    run = FakeTools()
    hw, _ = fake_hw(Clock())
    seed_gate(tmp_path, run)
    plan = C.build_plan(SURFACE, root=str(tmp_path), slice_root=str(REPO / "runs/slice"))
    lines = []
    C.run_controlled(plan, hw, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                     run=run, log=lines.append)
    per_capture = [l for l in lines if "[real] z: vad=" in l]
    assert len(per_capture) == 5
    assert any(l.startswith("  A1 [real] z: vad=1") for l in per_capture)


def test_controlled_run_no_signal_when_silence_speaks(tmp_path):
    run = FakeTools({"silent1": "", "silent2": "Thank you.", "A1": Sc.SENTENCES["A"],
                     "A2": Sc.SENTENCES["A"], "B": Sc.SENTENCES["B"],
                     "sw_silence": "", "sw_A": Sc.SENTENCES["A"], "sw_B": Sc.SENTENCES["B"]})
    clock = Clock()
    hw, calls = fake_hw(clock)
    seed_gate(tmp_path, run)
    plan = C.build_plan(SURFACE, root=str(tmp_path), slice_root=str(REPO / "runs/slice"))
    out = C.run_controlled(plan, hw, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                           run=run, log=lambda s: None)
    assert out["result"] == Sc.NO_SIGNAL and "a" in out["not_met"] and "limits" not in out


def test_invalid_capture_not_transcribed(tmp_path):
    run = FakeTools()
    clock = Clock()
    hw, calls = fake_hw(clock, cap_kw={"fs": 100.0})   # far from 805 Hz
    seed_gate(tmp_path, run)
    plan = C.build_plan(SURFACE, root=str(tmp_path), slice_root=str(REPO / "runs/slice"))
    out = C.run_controlled(plan, hw, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                           run=run, log=lambda s: None)
    assert out["result"] == "not evaluated"
    m = json.load(open(Path(out["run_dirs"]["silent1"]) / "manifest.json"))
    assert m["status"] == "invalid" and not m["recon"]


def test_wrong_output_device_aborts_before_play(tmp_path):
    run = FakeTools()
    clock = Clock()
    hw, calls = fake_hw(clock, state={"device": "AirPods Pro", "transport": "Bluetooth",
                                      "volume": 50, "muted": False})
    seed_gate(tmp_path, run)
    plan = C.build_plan(SURFACE, root=str(tmp_path), slice_root=str(REPO / "runs/slice"))
    with pytest.raises(tr.WrongOutputDevice):
        C.run_controlled(plan, hw, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                         run=run, log=lambda s: None)
    assert not any(c[0] == "play" for c in calls)


def test_no_microphone_in_controlled_module():
    from vibrations.forbidden_inputs import scan
    assert not [h for h in scan(REPO, ("src/vibrations/forbidden_inputs.py",))
                if h[0] == "src/vibrations/controlled.py"]
