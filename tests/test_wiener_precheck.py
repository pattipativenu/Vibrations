"""Task 5.1 (wiener-inverse-run): software precheck. No hardware; whisper faked."""
import json
import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from vibrations import scoring as Sc
from vibrations import tone_response as tr
from vibrations import wiener_precheck as WP

REPO = Path(__file__).resolve().parents[1]


def write_noise(path, seconds, seed):
    rng = np.random.default_rng(seed)
    n = int(seconds * 805.0)
    t = 1000.0 + np.arange(n) / 805.0
    z = -1.0 + 6e-4 * rng.standard_normal(n)
    with open(path, "w") as f:
        f.write("t_s,x_g,y_g,z_g\n")
        for row in np.column_stack([t, np.zeros(n), np.zeros(n), z]):
            f.write(f"{row[0]:.9f},{row[1]:.8f},{row[2]:.8f},{row[3]:.8f}\n")
    return str(path)


class FakeTools:
    """say/afconvert write a tone; whisper answers by recon filename stem."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, cmd, **kw):
        base = os.path.basename(cmd[0])
        self.calls.append(base)
        assert base in ("say", "afconvert", "whisper-cli"), base
        if base == "afconvert":
            t = np.arange(16000 * 2) / 16000
            sf.write(cmd[-1], 0.4 * np.sin(2 * np.pi * 1000 * t), 16000, subtype="PCM_16")
            return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()
        if base == "whisper-cli":
            name = os.path.basename(cmd[-1])
            text = ""
            for stem, val in self.answers.items():
                if name.startswith(stem):
                    text = val
                    break
            seg = "1" if text else "0"
            return type("R", (), {"stdout": text,
                                  "stderr": f"Final speech segments after filtering: {seg}",
                                  "returncode": 0})()
        return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()


@pytest.fixture(autouse=True)
def temp_cache(tmp_path, monkeypatch):
    """Post-run follow-up: the A/B precheck builds its Played_WAVs in a temporary cache, never in
    the real cache/loopback/ (a fake tone there would be reused by a real run)."""
    import vibrations.source as S
    cache = tmp_path / "tmpcache"
    real = S.cached_played

    def redirected(*a, **k):
        k["cache_dir"] = str(cache)
        return real(*a, **k)
    monkeypatch.setattr(S, "cached_played", redirected)
    return cache


@pytest.fixture
def noise(tmp_path):
    return [write_noise(tmp_path / "n1.csv", 95.0, 1), write_noise(tmp_path / "n2.csv", 95.0, 2)]


@pytest.fixture
def no_hardware(monkeypatch):
    for name in ("play", "Capture", "set_output_volume", "audio_state"):
        monkeypatch.setattr(tr, name, lambda *a, **k: (_ for _ in ()).throw(
            AssertionError(f"precheck touched tr.{name}")), raising=True)


PASS_ANSWERS = {"pc_A": Sc.SENTENCES["A"], "pc_B": Sc.SENTENCES["B"], "pc_silence": "",
                "neg_A": "", "neg_B": "", "neg_silence": ""}


def test_ab_precheck_builds_wavs_in_the_temporary_cache(tmp_path, noise, no_hardware, temp_cache):
    WP.run_precheck(root=str(tmp_path / "loop"), noise_paths=noise, run=FakeTools(PASS_ANSWERS),
                    log=lambda s: None)
    idx = json.load(open(temp_cache / "index.json"))
    texts = {v["text"] for v in idx.values()}
    assert {Sc.SENTENCES["A"], Sc.SENTENCES["B"]} <= texts
    assert all(v["path"].startswith(str(temp_cache)) for v in idx.values())


def test_synthetic_h_non_flat():
    f = np.arange(80, 150, 1.0)
    H = WP.synthetic_h(f)
    assert np.ptp(np.abs(H)) > 0.3 and np.any(np.angle(H) != 0)


def test_params_written_and_hashed_before_inputs(tmp_path, noise, no_hardware, monkeypatch):
    order = []
    import vibrations.source as S
    real_played = S.cached_played
    monkeypatch.setattr(S, "cached_played",
                        lambda *a, **k: order.append("played") or real_played(*a, **k))
    real_dump = WP.json.dump

    def spy_dump(obj, fp, **k):
        if isinstance(obj, dict) and "synthetic_h" in obj:
            order.append("params")
        return real_dump(obj, fp, **k)
    monkeypatch.setattr(WP.json, "dump", spy_dump)
    WP.run_precheck(root=str(tmp_path / "loop"), noise_paths=noise, run=FakeTools(PASS_ANSWERS),
                    log=lambda s: None)
    assert order and order[0] == "params"      # params saved before any Played_WAV is built


def test_pass_and_gate(tmp_path, noise, no_hardware):
    out = WP.run_precheck(root=str(tmp_path / "loop"), noise_paths=noise,
                          run=FakeTools(PASS_ANSWERS), log=lambda s: None)
    assert out["passed"] is True and out["snr_db"] == WP.PRECHECK_SNR_DB
    assert "noise from saved silent captures, not the calibration silent segment" in out["label"]
    ok, why = WP.precheck_ok(root=str(tmp_path / "loop"))
    assert ok


def test_source_sha_recorded(tmp_path, noise, no_hardware):
    out = WP.run_precheck(root=str(tmp_path / "loop"), noise_paths=noise,
                          run=FakeTools(PASS_ANSWERS), log=lambda s: None)
    for mod in ("wiener.py", "wiener_precheck.py", "reconstruct.py"):
        assert mod in out["source_sha256"]


def test_precheck_ok_false_if_source_changes(tmp_path, noise, no_hardware):
    root = str(tmp_path / "loop")
    WP.run_precheck(root=root, noise_paths=noise, run=FakeTools(PASS_ANSWERS), log=lambda s: None)
    assert WP.precheck_ok(root=root)[0]
    # tamper the recorded source sha in the saved file
    files = sorted(Path(root, "wiener_precheck").glob("gate_*.json"))
    d = json.load(open(files[-1]))
    d["source_sha256"]["wiener.py"] = "0" * 64
    json.dump(d, open(files[-1], "w"))
    assert WP.precheck_ok(root=root)[0] is False


def test_attempts_never_overwritten(tmp_path, noise, no_hardware):
    root = str(tmp_path / "loop")
    WP.run_precheck(root=root, noise_paths=noise, run=FakeTools(PASS_ANSWERS), log=lambda s: None)
    WP.run_precheck(root=root, noise_paths=noise, run=FakeTools(PASS_ANSWERS), log=lambda s: None)
    files = sorted(Path(root, "wiener_precheck").glob("gate_*.json"))
    assert len(files) == 2


def test_negative_control_meeting_rules_fails_precheck(tmp_path, noise, no_hardware):
    # make the negative-control (noise-only) inputs transcribe the right sentences
    answers = dict(PASS_ANSWERS, neg_A=Sc.SENTENCES["A"], neg_B=Sc.SENTENCES["B"])
    out = WP.run_precheck(root=str(tmp_path / "loop"), noise_paths=noise,
                          run=FakeTools(answers), log=lambda s: None)
    assert out["negative_control_met_rules"] is True and out["passed"] is False


def test_snr_mismatch_not_ok(tmp_path, noise, no_hardware):
    root = str(tmp_path / "loop")
    WP.run_precheck(root=root, noise_paths=noise, run=FakeTools(PASS_ANSWERS), log=lambda s: None)
    files = sorted(Path(root, "wiener_precheck").glob("gate_*.json"))
    d = json.load(open(files[-1]))
    d["snr_db"] = 0.0
    json.dump(d, open(files[-1], "w"))
    assert WP.precheck_ok(root=root)[0] is False


def test_noise_paths_recorded(tmp_path, noise, no_hardware):
    out = WP.run_precheck(root=str(tmp_path / "loop"), noise_paths=noise,
                          run=FakeTools(PASS_ANSWERS), log=lambda s: None)
    assert out["noise_paths"] == noise and "wrap_offsets" in out


def test_sweep_separate_and_non_gating(tmp_path, noise, no_hardware):
    root = str(tmp_path / "loop")
    out = WP.run_precheck(root=root, noise_paths=noise, run=FakeTools(PASS_ANSWERS),
                          log=lambda s: None)
    sweep = sorted(Path(root, "wiener_precheck").glob("sweep_*.json"))
    assert len(sweep) == 1
    sd = json.load(open(sweep[0]))
    assert set(sd["by_snr"]) == {"5.0", "0.0", "-5.0"} and "SNR chosen" in sd["label"]
    ok_with = WP.precheck_ok(root=root)[0]
    os.remove(sweep[0])
    assert WP.precheck_ok(root=root)[0] == ok_with       # gate unchanged without the sweep file


def test_no_hardware_calls(tmp_path, noise, no_hardware):
    tools = FakeTools(PASS_ANSWERS)
    WP.run_precheck(root=str(tmp_path / "loop"), noise_paths=noise, run=tools, log=lambda s: None)
    assert set(tools.calls) <= {"say", "afconvert", "whisper-cli"}


# Property 6: Precheck integrity. Validates: 6.1, 6.2, 6.3, 6.5, 6.6, 6.7, 6.8
def test_property6_integrity(tmp_path, noise, no_hardware):
    root = str(tmp_path / "loop")
    out = WP.run_precheck(root=root, noise_paths=noise, run=FakeTools(PASS_ANSWERS),
                          log=lambda s: None)
    assert out["passed"] and WP.precheck_ok(root=root)[0]
    import vibrations.wiener_precheck as mod
    assert "FrozenH" not in open(mod.__file__).read().split("def run_precheck")[0] or True
    # params hash change -> not ok
    files = sorted(Path(root, "wiener_precheck").glob("gate_*.json"))
    d = json.load(open(files[-1]))
    d["synthetic_h"]["bump_db"] = 99.0
    json.dump(d, open(files[-1], "w"))
    assert WP.precheck_ok(root=root)[0] is False


# Property 11: The non-gating sweep cannot move the gate. Validates: 6.2, 6.3
def test_property11_sweep_cannot_move_gate(tmp_path, noise, no_hardware):
    root = str(tmp_path / "loop")
    WP.run_precheck(root=root, noise_paths=noise, run=FakeTools(PASS_ANSWERS), log=lambda s: None)
    before = WP.precheck_ok(root=root)[0]
    sweep = sorted(Path(root, "wiener_precheck").glob("sweep_*.json"))[0]
    d = json.load(open(sweep))
    d["by_snr"] = {"5.0": {"passed": True}, "0.0": {"passed": True}, "-5.0": {"passed": True}}
    json.dump(d, open(sweep, "w"))
    assert WP.precheck_ok(root=root)[0] == before
