"""Tests for vibrations.runs (loopback-pipeline task 5)."""
import json
import os

import pytest

from vibrations import runs as RN

SHIFTED = dict(s_hz=73.75, f_lo=50.0, f_hi=180.0, speech_lo=300.0, speech_hi=3000.0,
               peak=0.9, volume=100, surface="desk, lid open")


def fake_slice(root, volume=100):
    for lab in ("silent1", "A1"):
        d = os.path.join(root, lab)
        os.makedirs(d)
        json.dump({"audio_state": {"volume": volume}}, open(os.path.join(d, "result.json"), "w"))


def test_new_run_dir_starts_incomplete(tmp_path):
    d = RN.new_run_dir("A1", "real", root=str(tmp_path))
    m = RN.read_manifest(d)
    assert m["status"] == "incomplete" and m["status_reason"] and m["kind"] == "real"
    assert os.path.basename(d).endswith("_A1")


def test_kind_must_be_real_or_simulated(tmp_path):
    with pytest.raises(ValueError):
        RN.new_run_dir("A1", "pretend", root=str(tmp_path))


def test_status_needs_reason_unless_complete(tmp_path):
    d = RN.new_run_dir("A1", "real", root=str(tmp_path))
    with pytest.raises(ValueError):
        RN.set_status(d, "incomplete")
    RN.set_status(d, "incomplete", "KeyboardInterrupt")
    RN.set_status(d, "complete")
    assert RN.read_manifest(d)["status_reason"] is None


def test_missing_fields_lists_req_10_1():
    assert "shift_params" in RN.missing_fields({"label": "A1"})
    assert RN.missing_fields({f: 1 for f in RN.REQUIRED_FIELDS}) == []


def test_slice_baseline(tmp_path):
    fake_slice(str(tmp_path))
    path, rv, notes = RN.slice_baseline(str(tmp_path))
    assert rv.s_hz == 0.0 and rv.volume == 100 and rv.surface == "unknown" and rv.peak == 0.9
    assert any("UNVERIFIED" in n for n in notes)


def test_slice_baseline_volume_unknown_if_inconsistent(tmp_path):
    fake_slice(str(tmp_path / "s"))
    d = tmp_path / "s" / "B"
    d.mkdir()
    json.dump({"audio_state": {"volume": 75}}, open(d / "result.json", "w"))
    _, rv, notes = RN.slice_baseline(str(tmp_path / "s"))
    assert rv.volume == "unknown"


def test_previous_real_run_prefers_last_complete_valid(tmp_path):
    root = str(tmp_path / "loop")
    fake_slice(str(tmp_path / "slice"))
    good = RN.new_run_dir("A1", "real", root=root)
    RN.update_manifest(good, run_variables=SHIFTED)
    RN.set_status(good, "complete")
    later_bad = RN.new_run_dir("A2", "real", root=root)
    RN.update_manifest(later_bad, run_variables=dict(SHIFTED, volume=50))
    RN.set_status(later_bad, "invalid", "fs out of tolerance")
    sim = RN.new_run_dir("sw", "simulated", root=root)
    RN.update_manifest(sim, run_variables=SHIFTED)
    RN.set_status(sim, "complete")
    path, rv, _ = RN.previous_real_run(root, str(tmp_path / "slice"))
    assert path == good and rv.volume == 100


def test_previous_real_run_falls_back_to_slice(tmp_path):
    fake_slice(str(tmp_path / "slice"))
    path, rv, _ = RN.previous_real_run(str(tmp_path / "none"), str(tmp_path / "slice"))
    assert path == str(tmp_path / "slice") and rv.s_hz == 0.0


def test_unknown_to_value_not_counted_with_caveat():
    prev = RN.RunVariables(**dict(SHIFTED, surface="unknown"))
    new = RN.RunVariables(**dict(SHIFTED, s_hz=80.0))
    out = RN.check_one_variable(prev, new)
    assert out["changed_variables"] == ["s_hz"]
    assert out["uncounted_changes"] == ["surface: unknown -> desk, lid open, not counted, UNVERIFIED"]
    assert "excluding the change of surface from unknown" in out["one_variable_caveat"]


def test_two_counted_changes_refused():
    prev = RN.RunVariables(**SHIFTED)
    with pytest.raises(RN.PlanRefused, match="more than one"):
        RN.check_one_variable(prev, RN.RunVariables(**dict(SHIFTED, s_hz=80.0, volume=90)))


@pytest.mark.parametrize("surface", ["", "   ", "unknown"])
def test_empty_surface_refused(surface):
    prev = RN.RunVariables(**SHIFTED)
    with pytest.raises(RN.PlanRefused, match="surface"):
        RN.check_one_variable(prev, RN.RunVariables(**dict(SHIFTED, surface=surface)))


def test_slice_to_shifted_run_counts_band_fields(tmp_path):
    """Documents the strict count: the first shifted run differs from the slice in s_hz and
    in the sweep and speech band fields, which the slice did not have. Decision pending."""
    fake_slice(str(tmp_path))
    _, prev, _ = RN.slice_baseline(str(tmp_path))
    counted, uncounted = RN.changed_variables(prev, RN.RunVariables(**SHIFTED))
    assert counted == ["s_hz", "f_lo", "f_hi", "speech_lo", "speech_hi"]
    assert uncounted and uncounted[0].startswith("surface: unknown ->")
