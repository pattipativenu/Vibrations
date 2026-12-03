"""Task 1.1 (wiener-inverse-run): pinned previous run and one-variable plumbing. No hardware.

Uses committed fixtures (manifest JSON only, no sensor data, no audio) copied from the
user-authorized controlled run, so these tests never skip.
"""
import json
import os
import shutil
from pathlib import Path

import pytest

from vibrations import runs as RN

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "tests/fixtures/pinned_run"
PINNED_NAMES = {
    "summary": "20261203_123258_703669_controlled_summary",
    "silent1": "20261203_122239_816656_silent1",
    "A1": "20261203_122445_151074_A1",
    "A2": "20261203_122645_492662_A2",
    "silent2": "20261203_122844_050825_silent2",
    "B": "20261203_123043_065807_B",
}
CAPTURES = ("silent1", "A1", "A2", "silent2", "B")


DISCLOSURE = ("A Calibration_Capture was taken before the speech runs. The surface text is identical "
              "to the Previous_Real_Run's recorded text; placement beyond that text was not logged, "
              "so unchanged placement is the user's statement, UNVERIFIED.")


def copy_pinned(tmp_path):
    """Copy the fixture manifests into tmp_path/runs/loopback/<name>/ and return label -> dir."""
    out = {}
    for k, name in PINNED_NAMES.items():
        d = tmp_path / "runs/loopback" / name
        d.mkdir(parents=True)
        shutil.copy(FIX / name / "manifest.json", d / "manifest.json")
        out[k] = str(d)
    return out


def pinned_rv():
    return json.load(open(FIX / PINNED_NAMES["A1"] / "manifest.json"))["run_variables"]


def test_fixtures_present_and_json_only():
    for name in PINNED_NAMES.values():
        files = sorted(p.name for p in (FIX / name).iterdir())
        assert files == ["manifest.json"], files


def test_pinned_constant_matches_fixture_names():
    assert {k: os.path.basename(v) for k, v in RN.PINNED_PREVIOUS_RUN.items()} == PINNED_NAMES
    assert all(v.startswith("runs/loopback/") for v in RN.PINNED_PREVIOUS_RUN.values())


def test_run_variables_has_reconstruction_default():
    rv = RN.RunVariables(**pinned_rv())          # manifests lack the field
    assert rv.reconstruction == "band-limit-and-shift"


def test_calibration_kind_accepted_and_never_previous(tmp_path):
    assert "calibration" in RN.KINDS
    loop = tmp_path / "loop"
    d = RN.new_run_dir("cal", "calibration", root=str(loop))
    RN.update_manifest(d, run_variables=pinned_rv())
    RN.set_status(d, "complete")
    sl = tmp_path / "slice"
    sl.mkdir()
    path, _, _ = RN.previous_real_run(str(loop), str(sl))
    assert path != d and path == str(sl)


def test_pinned_previous_run_loads_exact_dirs(tmp_path):
    dirs = copy_pinned(tmp_path)
    path, rv, notes = RN.pinned_previous_run(dirs)
    assert path == dirs["summary"]
    assert rv.s_hz == 73.75 and rv.reconstruction == "band-limit-and-shift"


@pytest.mark.parametrize("breakage", ["missing", "kind", "status", "created", "shift", "variables"])
def test_pinned_previous_run_refuses_mismatch(tmp_path, breakage):
    dirs = copy_pinned(tmp_path)
    mp = Path(dirs["A2"]) / "manifest.json"
    m = json.load(open(mp))
    if breakage == "missing":
        shutil.rmtree(dirs["A2"])
    else:
        if breakage == "kind":
            m["kind"] = "simulated"
        elif breakage == "status":
            m["status"] = "incomplete"
        elif breakage == "created":
            m["created"] = "20260101_000000_000000"
        elif breakage == "shift":
            m["shift_params"]["s_hz"] = 80.0
        elif breakage == "variables":
            m["run_variables"]["volume"] = 50
        json.dump(m, open(mp, "w"))
    with pytest.raises(RN.PlanRefused):
        RN.pinned_previous_run(dirs)


def test_pinned_previous_run_does_not_glob(tmp_path, monkeypatch):
    dirs = copy_pinned(tmp_path)
    import glob as g

    def boom(*a, **k):
        raise AssertionError("pinned_previous_run must not glob")
    monkeypatch.setattr(g, "glob", boom)
    monkeypatch.setattr(RN.glob, "glob", boom)
    RN.pinned_previous_run(dirs)


def test_only_reconstruction_change_counts_once():
    prev = RN.RunVariables(**pinned_rv())
    new = RN.RunVariables(**dict(pinned_rv(), reconstruction="coherence-gated Wiener inverse"))
    out = RN.check_one_variable(prev, new)
    assert out["groups"] == [["reconstruction"]]


@pytest.mark.parametrize("field,value", [("surface", "desk"), ("volume", 50), ("peak", 0.5)])
def test_second_change_refused(field, value):
    prev = RN.RunVariables(**pinned_rv())
    new = RN.RunVariables(**dict(pinned_rv(), reconstruction="coherence-gated Wiener inverse",
                                 **{field: value}))
    with pytest.raises(RN.PlanRefused):
        RN.check_one_variable(prev, new)


def test_disclosure_constant_matches_requirements():
    assert RN.WIENER_DISCLOSURE == DISCLOSURE
    req = (REPO / ".kiro/specs/wiener-inverse-run/requirements.md").read_text()
    assert DISCLOSURE in " ".join(req.split())


def test_disclosure_in_check_result():
    prev = RN.RunVariables(**pinned_rv())
    new = RN.RunVariables(**dict(pinned_rv(), reconstruction="coherence-gated Wiener inverse"))
    out = RN.check_one_variable(prev, new)
    assert out["disclosure"] == DISCLOSURE


def test_unknown_to_value_rule_unchanged():
    base = dict(pinned_rv(), surface="unknown")
    prev = RN.RunVariables(**base)
    new = RN.RunVariables(**dict(base, surface="desk"))
    out = RN.check_one_variable(prev, new)
    assert out["groups"] == [] and out["uncounted_changes"]


# Property 7: One counted variable. Validates: Requirements 3.3, 6.4, 8.5
def test_property7_pinned_plan_one_counted_change_with_disclosure(tmp_path):
    dirs = copy_pinned(tmp_path)
    path, prev, _ = RN.pinned_previous_run(dirs)
    new = RN.RunVariables(**dict(prev.record(), reconstruction=RN.WIENER_RECONSTRUCTION))
    out = RN.check_one_variable(prev, new)
    assert out["groups"] == [["reconstruction"]]
    assert out["disclosure"] == DISCLOSURE
    # a calibration capture is not a run variable: RunVariables has no calibration field
    assert "calibration" not in RN.RunVariables.__dataclass_fields__
    # a mismatched pin refuses the plan
    json.dump(dict(json.load(open(Path(dirs["B"]) / "manifest.json")), kind="simulated"),
              open(Path(dirs["B"]) / "manifest.json", "w"))
    with pytest.raises(RN.PlanRefused):
        RN.pinned_previous_run(dirs)
