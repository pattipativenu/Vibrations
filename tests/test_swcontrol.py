"""Tests for vibrations.swcontrol (loopback-pipeline task 6). say and whisper are faked."""
import json
import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from vibrations import scoring as Sc
from vibrations import swcontrol as SW
from vibrations import tone_response as tr

REPO = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    not all((REPO / p).exists() for p in SW.CAPTURES.values()),
    reason="runs/slice captures not present")


class FakeTools:
    """say/afconvert write a short tone; whisper answers from the file name."""

    def __init__(self, answers=None):
        self.answers = answers or {"sw_A": Sc.SENTENCES["A"], "sw_B": Sc.SENTENCES["B"],
                                   "sw_silence": ""}
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd[0])
        assert os.path.basename(cmd[0]) in ("say", "afconvert", "whisper-cli"), cmd[0]
        if cmd[0] == "afconvert":
            t = np.arange(16000 * 2) / 16000
            sf.write(cmd[-1], 0.5 * np.sin(2 * np.pi * 1000.0 * t), 16000, subtype="PCM_16")
        out = ""
        if os.path.basename(cmd[0]) == "whisper-cli":
            name = os.path.basename(cmd[-1])
            out = next(v for k, v in self.answers.items() if name.startswith(k + "_"))
        err = "Final speech segments after filtering: 1" if out else \
            "Final speech segments after filtering: 0"
        return type("R", (), {"stdout": out, "stderr": err, "returncode": 0})()


@pytest.fixture
def no_hardware(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("software control touched hardware")
    monkeypatch.setattr(tr, "play", boom)
    monkeypatch.setattr(tr, "Capture", boom)
    monkeypatch.setattr(tr, "set_output_volume", boom)
    monkeypatch.setattr(tr, "audio_state", boom)


def test_simulate_uses_real_timestamps():
    played = np.sin(2 * np.pi * 100.0 * np.arange(16000 * 10) / 16000)
    arr = SW.simulate(played, SW.CAPTURES["A"])
    t = np.load(REPO / SW.CAPTURES["A"])[:, 0]
    assert np.all(np.isin(arr[:, 0], t))
    assert arr[0, 0] >= t[0] + 5.0 and (arr[:, 1] == 0).all() and (arr[:, 2] == 0).all()


def test_simulate_refuses_too_short_capture():
    with pytest.raises(ValueError):
        SW.simulate(np.zeros(16000 * 500), SW.CAPTURES["A"])


def test_control_outcome_and_gate(tmp_path, no_hardware):
    run = FakeTools()
    plan = SW.Plan()
    o = SW.run_software_control(plan, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                                run=run, log=lambda s: None)
    assert o["label"] == "simulated" and o["result"] == Sc.SIGNAL
    assert "one silent input" in o["rule_note"] and "not computed" in o["rule_note"]
    assert set(run.calls) <= {"say", "afconvert",
                              "third_party/whisper.cpp/build/bin/whisper-cli"}
    for lab in ("silence", "A", "B"):
        m = json.load(open(Path(o["details"][lab]["run_dir"]) / "manifest.json"))
        assert m["kind"] == "simulated" and m["status"] == "complete"
        assert all(os.path.basename(e["path"]).startswith("sw_") for e in m["recon"].values())
        assert m["sensor"]["timestamps_from"] == SW.CAPTURES[lab]
        assert m["played_wav"]["sha256"]
    ok, key = SW.gate_ok(plan, root=str(tmp_path), cache_dir=str(tmp_path / "c"), run=run)
    assert ok and key == o["gate_key"]


def test_gate_closed_for_other_settings_or_changed_file(tmp_path, no_hardware):
    run = FakeTools()
    plan = SW.Plan()
    SW.run_software_control(plan, root=str(tmp_path), cache_dir=str(tmp_path / "c"), run=run,
                            log=lambda s: None)
    other = SW.Plan(wpm=150)
    assert SW.gate_ok(other, root=str(tmp_path), cache_dir=str(tmp_path / "c"), run=run)[0] is False
    from vibrations import source as S
    shifted = SW.Plan(shift=S.ShiftParams(f_lo=100.0))
    assert SW.gate_ok(shifted, root=str(tmp_path), cache_dir=str(tmp_path / "c"), run=run)[0] is False


def test_gate_closed_when_rules_not_met(tmp_path, no_hardware):
    run = FakeTools({"sw_A": "", "sw_B": "", "sw_silence": "Thank you."})
    plan = SW.Plan()
    o = SW.run_software_control(plan, root=str(tmp_path), cache_dir=str(tmp_path / "c"),
                                run=run, log=lambda s: None)
    assert o["result"] == Sc.NO_SIGNAL and set(o["not_met"]) == {"a", "b", "c"}
    ok, why = SW.gate_ok(plan, root=str(tmp_path), cache_dir=str(tmp_path / "c"), run=run)
    assert not ok and "no signal" in why
