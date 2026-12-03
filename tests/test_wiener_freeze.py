"""Task 5a.1 (wiener-inverse-run): compute-only `freeze`. Simulated calibration dirs only."""
import importlib.util
import json
import os
from pathlib import Path
import numpy as np
import pytest
from test_wiener_h import make_cal_dir
from vibrations import tone_response as tr
from vibrations import wiener as W

REPO = Path(__file__).resolve().parents[1]


def load_cli():
    spec = importlib.util.spec_from_file_location("loopback_cli", REPO / "scripts/loopback.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def no_hardware(monkeypatch):
    def boom(name):
        def f(*a, **k):
            raise AssertionError(f"freeze touched {name}")
        return f
    for name in ("play", "Capture", "set_output_volume", "audio_state", "Hardware"):
        if hasattr(tr, name):
            monkeypatch.setattr(tr, name, boom(f"tr.{name}"))
    import subprocess
    monkeypatch.setattr(subprocess, "run", boom("subprocess.run"))
    monkeypatch.setattr(subprocess, "Popen", boom("subprocess.Popen"))


def run_cli(cal_dir, capsys):
    cli = load_cli()

    class A:
        calibration_dir = cal_dir
    rc = cli.cmd_freeze(A())
    return rc, capsys.readouterr().out


def test_freeze_saves_h_and_prints_report(tmp_path, capsys, no_hardware):
    d, lags = make_cal_dir(tmp_path)
    rc, out = run_cli(d, capsys)
    assert rc == 0
    npz = os.path.join(d, "frozen_h.npz")
    assert os.path.exists(npz)
    fh = W.load_frozen_h(npz)
    assert fh.sha256 and fh.sha256 in out
    for r in range(1, 6):
        assert f"repeat_{r}" in out
    assert "share of bins with C >= 0.5" in out
    # one coherence line per 1 Hz bin over 81.25-148.75 Hz (82..148)
    bins = [ln for ln in out.splitlines() if ln.startswith("bin ")]
    assert len(bins) == 67
    assert bins[0].startswith("bin  82 Hz") and bins[-1].startswith("bin 148 Hz")
    assert "gate stays 0.5" in out
    assert "wiener-run" in out and "You decide whether to continue" in out


def test_freeze_reports_excluded_repeats_with_reason(tmp_path, capsys, no_hardware):
    d, _ = make_cal_dir(tmp_path, bad_repeat=2)
    rc, out = run_cli(d, capsys)
    assert rc == 0
    assert "excluded" in out and "repeat_3" in out and "z=" in out


def test_share_matches_coherence(tmp_path, capsys, no_hardware):
    d, _ = make_cal_dir(tmp_path)
    rc, out = run_cli(d, capsys)
    fh = W.load_frozen_h(os.path.join(d, "frozen_h.npz"))
    m = (fh.f >= W.BAND[0]) & (fh.f <= W.BAND[1])
    share = float(np.mean(fh.C[m] >= 0.5))
    assert f"{share:.3f}" in out


def test_no_threshold_aborts_low_coherence(tmp_path, capsys, no_hardware):
    # very noisy but still above the repeat z floor is hard to build; make the chirp weak instead
    d, _ = make_cal_dir(tmp_path, noise=2e-3)
    rc, out = run_cli(d, capsys)
    assert rc in (0, 3)
    if rc == 0:
        assert "gate stays 0.5" in out


def test_does_not_start_wiener_run(tmp_path, capsys, no_hardware, monkeypatch):
    cli = load_cli()
    called = []
    monkeypatch.setattr(cli, "cmd_wiener_run", lambda a: called.append(1), raising=False)
    d, _ = make_cal_dir(tmp_path)

    class A:
        calibration_dir = d
    assert cli.cmd_freeze(A()) == 0
    assert not called
    assert not os.path.exists(os.path.join(d, "prereg.json"))


def test_refuses_non_calibration_dir(tmp_path, capsys, no_hardware):
    d, _ = make_cal_dir(tmp_path, kind="speech")
    rc, out = run_cli(d, capsys)
    assert rc == 2
    assert not os.path.exists(os.path.join(d, "frozen_h.npz"))


def test_too_few_repeats_prints_lags_and_saves_nothing(tmp_path, capsys, no_hardware):
    d, _ = make_cal_dir(tmp_path, n_repeats=2)
    rc, out = run_cli(d, capsys)
    assert rc == 3
    assert "repeat_1" in out and "repeat_2" in out
    assert not os.path.exists(os.path.join(d, "frozen_h.npz"))


def test_refuses_to_overwrite_existing_frozen_h(tmp_path, capsys, no_hardware):
    d, _ = make_cal_dir(tmp_path)
    assert run_cli(d, capsys)[0] == 0
    first = (Path(d) / "frozen_h.npz").read_bytes()
    rc, out = run_cli(d, capsys)
    assert rc == 2 and "already exists" in out
    assert (Path(d) / "frozen_h.npz").read_bytes() == first


def test_cli_registers_freeze_subcommand(monkeypatch):
    cli = load_cli()
    monkeypatch.setattr("sys.argv", ["loopback.py", "freeze", "/nonexistent"])
    seen = []
    monkeypatch.setattr(cli, "cmd_freeze", lambda a: seen.append(a.calibration_dir) or 0)
    assert cli.main() == 0 and seen == ["/nonexistent"]


def test_min_repeat_z_is_8():
    assert W.MIN_REPEAT_Z == 8.0 and W.MIN_USABLE_REPEATS == 3 and W.GATE == 0.5


def test_freeze_prints_z_mageq_gain_range_report_only(tmp_path, capsys, no_hardware):
    from vibrations import mageq as M
    d, _ = make_cal_dir(tmp_path)
    rc, out = run_cli(d, capsys)
    assert rc == 0
    fh = W.load_frozen_h(os.path.join(d, "frozen_h.npz"))
    s = M.gain_summary(fh)
    line = [ln for ln in out.splitlines() if ln.startswith("z_mageq gain")]
    assert len(line) == 1
    ln = line[0]
    assert f"min {s['min_db']:+.1f} dB" in ln and f"max {s['max_db']:+.1f} dB" in ln
    assert f"{s['n_at_cap']} of {s['n_bins']} bins at the +20 dB cap" in ln
    assert "report-only" in ln and "exploratory" in ln


# Amendment 10A: both H files are report-only, immutable calibration artifacts.
def test_freeze_saves_both_h_files_and_sign_report(tmp_path, capsys, no_hardware):
    d, _ = make_cal_dir(tmp_path)
    rc, out = run_cli(d, capsys)
    assert rc == 0
    p0, psc = Path(d) / "frozen_h.npz", Path(d) / "frozen_h_sc.npz"
    assert p0.exists() and psc.exists()
    assert "sign-consistent H_sc" in out
    assert "absolute peak" in out and "chosen" in out
    assert out.count("share of bins with C >= 0.5") == 2


def test_freeze_never_overwrites_either_h_file(tmp_path, capsys, no_hardware):
    d, _ = make_cal_dir(tmp_path)
    assert run_cli(d, capsys)[0] == 0
    p0, psc = Path(d) / "frozen_h.npz", Path(d) / "frozen_h_sc.npz"
    h0, hsc = p0.read_bytes(), psc.read_bytes()
    rc, out = run_cli(d, capsys)
    assert rc == 2 and "already exists" in out
    assert p0.read_bytes() == h0 and psc.read_bytes() == hsc
