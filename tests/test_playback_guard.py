"""Controlled-playback guard (bugfix spec controlled-playback-guard-fix). Fake hardware only."""
import importlib.util
import json
import os
from argparse import Namespace
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vibrations import runs as RN
from vibrations import tone_response as tr

REPO = Path(__file__).resolve().parents[1]
SHIFTED = dict(s_hz=73.75, f_lo=50.0, f_hi=180.0, speech_lo=300.0, speech_hi=3000.0,
               playback_bandlimit=[7.5, 75.0], factor=40, peak=0.9, volume=100,
               surface="desk, lid open")


def load_cli():
    spec = importlib.util.spec_from_file_location("loopback_cli", REPO / "scripts/loopback.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- placeholder_surface -------------------------------------------------------------
@pytest.mark.parametrize("s", ["", "   ", "<text>", "<surface>", " <x> ", "TODO", " tbd ",
                               "Placeholder", "XXX", "...", "\u2026"])
def test_placeholder_detected(s):
    assert RN.placeholder_surface(s) is not None


@pytest.mark.parametrize("s", ["unknown", "Unknown", "desk, lid open, on its feet",
                               "desk <left>, lid open"])
def test_non_placeholder_accepted(s):
    assert RN.placeholder_surface(s) is None


def test_empty_keeps_existing_message():
    with pytest.raises(RN.PlanRefused, match="is empty"):
        RN.check_one_variable(RN.RunVariables(**SHIFTED), RN.RunVariables(**dict(SHIFTED, surface="")))


def test_placeholder_refused_by_check_one_variable():
    with pytest.raises(RN.PlanRefused, match="surface"):
        RN.check_one_variable(RN.RunVariables(**SHIFTED),
                              RN.RunVariables(**dict(SHIFTED, surface="<text>")))


@settings(max_examples=50, deadline=None)
@given(core=st.sampled_from(["todo", "tbd", "placeholder", "xxx", "...", "\u2026"]),
       pad=st.text(alphabet=" \t", max_size=3))
def test_filler_words_any_case_refused(core, pad):
    s = pad + core.upper() + pad
    with pytest.raises(RN.PlanRefused):
        RN.check_one_variable(RN.RunVariables(**SHIFTED), RN.RunVariables(**dict(SHIFTED, surface=s)))


# ---- quarantine ledger ---------------------------------------------------------------
def write_ledger(path, names):
    json.dump({"quarantined": [{"run": n, "reason": "t", "date": "2026-12-03"} for n in names]},
              open(path, "w"))


def test_quarantined_missing_file_empty(tmp_path):
    assert RN.quarantined(str(tmp_path / "none.json")) == frozenset()


def test_quarantined_basenames(tmp_path):
    p = tmp_path / "_quarantine.json"
    write_ledger(p, ["runs/loopback/X", "/abs/path/Y", "Z"])
    assert RN.quarantined(str(p)) == frozenset({"X", "Y", "Z"})


@pytest.mark.parametrize("body", ["{not json", "[]", '{"other": 1}',
                                  '{"quarantined": [{"reason": "x"}]}',
                                  '{"quarantined": [{"run": ""}]}',
                                  '{"quarantined": "X"}'])
def test_quarantined_malformed_refuses(tmp_path, body):
    p = tmp_path / "_quarantine.json"
    p.write_text(body)
    with pytest.raises(RN.PlanRefused, match="unreadable or malformed"):
        RN.quarantined(str(p))


def test_quarantined_unreadable_refuses(tmp_path):
    p = tmp_path / "_quarantine.json"
    p.write_text('{"quarantined": []}')
    os.chmod(p, 0)
    try:
        if os.access(p, os.R_OK):      # root ignores chmod; skip then
            pytest.skip("cannot make file unreadable as this user")
        with pytest.raises(RN.PlanRefused):
            RN.quarantined(str(p))
    finally:
        os.chmod(p, 0o644)


# ---- previous_real_run with ledger ---------------------------------------------------
def make_real_run(root, name, created, rv=None):
    d = Path(root) / name
    d.mkdir(parents=True)
    json.dump({"kind": "real", "status": "complete", "status_reason": None, "created": created,
               "run_variables": rv or SHIFTED}, open(d / RN.MANIFEST, "w"))
    return str(d)


def test_quarantined_newest_falls_back(tmp_path):
    loop = tmp_path / "loop"
    old = make_real_run(loop, "20260101_000000_000000_A1", "20260101_000000_000000")
    new = make_real_run(loop, "20260102_000000_000000_A2", "20260102_000000_000000")
    write_ledger(tmp_path / "_quarantine.json", ["20260102_000000_000000_A2"])
    slice_root = tmp_path / "slice"
    slice_root.mkdir()
    path, rv, _ = RN.previous_real_run(str(loop), str(slice_root))
    assert path == old


def test_all_quarantined_falls_back_to_slice(tmp_path):
    loop = tmp_path / "loop"
    make_real_run(loop, "20260101_000000_000000_A1", "20260101_000000_000000")
    write_ledger(tmp_path / "_quarantine.json", ["20260101_000000_000000_A1"])
    slice_root = tmp_path / "slice"
    slice_root.mkdir()
    path, rv, _ = RN.previous_real_run(str(loop), str(slice_root))
    assert path == str(slice_root) and rv.s_hz == 0.0


def test_malformed_ledger_refuses_lookup(tmp_path):
    loop = tmp_path / "loop"
    loop.mkdir()
    (tmp_path / "_quarantine.json").write_text("{bad")
    with pytest.raises(RN.PlanRefused):
        RN.previous_real_run(str(loop), str(tmp_path / "slice"))


def test_explicit_ledger_overrides(tmp_path):
    loop = tmp_path / "loop"
    make_real_run(loop, "20260101_000000_000000_A1", "20260101_000000_000000")
    led = tmp_path / "other.json"
    write_ledger(led, ["20260101_000000_000000_A1"])
    slice_root = tmp_path / "slice"
    slice_root.mkdir()
    path, _, _ = RN.previous_real_run(str(loop), str(slice_root), ledger=str(led))
    assert path == str(slice_root)


# ---- Hardware pytest guard -----------------------------------------------------------
def fakes():
    return dict(audio_state=lambda: {}, set_volume=lambda v: None, play=lambda p: None,
                imu_available=lambda: True, capture_factory=lambda: None, sleep=lambda s: None,
                model=lambda: "x")


def test_real_hardware_raises_under_pytest():
    with pytest.raises(tr.RealHardwareInTests):
        tr.Hardware()


@pytest.mark.parametrize("real_field", ["audio_state", "set_volume", "play", "imu_available",
                                        "capture_factory", "sleep", "model"])
def test_single_real_field_raises(real_field):
    kw = fakes()
    kw.pop(real_field)      # leave this one at its real default
    with pytest.raises(tr.RealHardwareInTests, match=real_field):
        tr.Hardware(**kw)


def test_fully_faked_builds_and_fake_reassign_ok():
    hw = tr.Hardware(**fakes())
    hw.imu_available = lambda: False      # fake-to-fake reassignment
    assert hw.imu_available() is False


def test_reassign_real_default_raises():
    hw = tr.Hardware(**fakes())
    with pytest.raises(tr.RealHardwareInTests, match="play"):
        hw.play = tr.play


def test_outside_pytest_builds_real(monkeypatch):
    monkeypatch.setattr(tr, "_under_pytest", lambda: False, raising=False)
    hw = tr.Hardware()
    assert hw.play is tr.play and hw.model is tr.model_identifier


@settings(max_examples=30, deadline=None)
@given(real=st.lists(st.sampled_from(sorted(fakes())), min_size=1, unique=True))
def test_any_real_subset_raises(real):
    kw = {k: v for k, v in fakes().items() if k not in real}
    with pytest.raises(tr.RealHardwareInTests):
        tr.Hardware(**kw)


# ---- cmd_controlled in-process -------------------------------------------------------
class Recorder:
    def __init__(self):
        self.called = False

    def __call__(self, *a, **k):
        self.called = True
        raise AssertionError("must not be called")


def guarded_cli(monkeypatch):
    cli = load_cli()
    rec = {"build_plan": Recorder(), "run_controlled": Recorder(), "Hardware": Recorder()}
    monkeypatch.setattr(cli.C, "build_plan", rec["build_plan"])
    monkeypatch.setattr(cli.C, "run_controlled", rec["run_controlled"])
    monkeypatch.setattr(cli.tr, "Hardware", rec["Hardware"])
    return cli, rec


def test_cli_no_flag_exits_5(monkeypatch, capsys):
    cli, rec = guarded_cli(monkeypatch)
    rc = cli.cmd_controlled(Namespace(surface="desk", wpm=170, i_am_hands_off=False, dry_run=False))
    assert rc == 5 and not any(r.called for r in rec.values())


@pytest.mark.parametrize("s", ["<text>", "  TBD ", "..."])
def test_cli_placeholder_exits_2_no_recorders(monkeypatch, capsys, s):
    cli, rec = guarded_cli(monkeypatch)
    rc = cli.cmd_controlled(Namespace(surface=s, wpm=170, i_am_hands_off=True, dry_run=False))
    assert rc == 2 and not any(r.called for r in rec.values())
    assert "surface" in capsys.readouterr().err


@settings(max_examples=25, deadline=None)
@given(core=st.sampled_from(["<x>", "todo", "tbd", "...", "xxx"]))
def test_cli_generated_placeholder_exits_2(core):
    with pytest.MonkeyPatch.context() as mp:
        cli, rec = guarded_cli(mp)
        rc = cli.cmd_controlled(Namespace(surface=core, wpm=170, i_am_hands_off=True,
                                          dry_run=False))
    assert rc == 2 and not any(r.called for r in rec.values())
