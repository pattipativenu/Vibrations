"""Task 4.1 (wiener-inverse-run): calibration capture. Fake hardware only, no playback."""
import json
import os

import numpy as np
import pytest

from vibrations import calibration as CAL
from vibrations import runs as RN
from vibrations import tone_response as tr

FS = 805.0
GOOD = {"device": "MacBook Air Speakers", "transport": "Built-in", "volume": 50, "muted": False}
SURFACE = "On a bed in my bedroom, on a soft surface; lid open; fan running in the room"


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
        z = -1.0 + 1e-3 * np.sin(2 * np.pi * 110 * t)
        return np.column_stack([t, np.zeros(n), np.zeros(n), z])


def fake_hw(clock, state=None, cap_kw=None, calls=None, fail_on_play=None):
    calls = calls if calls is not None else []
    st = dict(state or GOOD)

    def play(path):
        calls.append(("play", os.path.basename(path)))
        if fail_on_play is not None and sum(c[0] == "play" for c in calls) == fail_on_play:
            raise KeyboardInterrupt()
        clock.now += 20.0

    def setv(v):
        calls.append(("set_volume", v))
        st["volume"] = v

    def sleep(s):
        clock.now += s

    hw = tr.Hardware(audio_state=lambda: dict(st), set_volume=setv, play=play,
                     imu_available=lambda: True,
                     capture_factory=lambda: FakeCapture(clock, **(cap_kw or {})),
                     sleep=sleep, model=lambda: "Mac16,13")
    return hw, calls


OK = lambda: (True, "precheck ok")


def test_make_chirp_sweep_and_not_periodic():
    x = CAL.make_chirp()
    assert x.dtype == np.float32 and abs(np.max(np.abs(x)) - 0.9) < 1e-3
    sr = 16000
    assert abs(len(x) / sr - 20.0) < 0.01
    # dominant autocorrelation peak only at lag 0 within +-3000 ms (not periodic like a multisine)
    xb = x - x.mean()
    ac = np.correlate(xb, xb, "full")
    mid = len(ac) // 2
    w = int(3.0 * sr)
    seg = np.abs(ac[mid - w:mid + w + 1])
    peak0 = seg[w]
    guard = int(0.1 * sr)                 # exclude the main lobe near lag 0
    side = np.concatenate([seg[:w - guard], seg[w + guard + 1:]])
    assert side.max() < 0.5 * peak0       # no periodic side-peak (a multisine would have one)


def test_run_calibration_segments_and_manifest(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock)
    d = CAL.run_calibration(hw, SURFACE, n_repeats=5, root=str(tmp_path / "loop"),
                            precheck_ok=OK, log=lambda s: None)
    m = json.load(open(os.path.join(d, "manifest.json")))
    assert m["kind"] == "calibration" and m["status"] == "complete"
    assert list(m["segments"]) == ["silent", "repeat_1", "repeat_2", "repeat_3", "repeat_4",
                                   "repeat_5"]
    a, b = m["segments"]["silent"]
    arr = np.loadtxt(os.path.join(d, "sensor.csv"), delimiter=",", skiprows=1)
    assert (arr[b - 1, 0] - arr[a, 0]) >= CAL.MIN_SILENT_S
    assert [c for c in calls if c[0] == "play"].__len__() == 5
    assert m["run_variables"]["surface"] == SURFACE and m["run_variables"]["volume"] == 100
    assert m["run_variables"]["peak"] == 0.9
    assert os.path.exists(os.path.join(d, m["stimulus"]["path"]))


def test_silent_segment_has_no_play(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock)
    # record the clock time of the first play and of the silent-segment end
    d = CAL.run_calibration(hw, SURFACE, root=str(tmp_path / "loop"), precheck_ok=OK,
                            log=lambda s: None)
    m = json.load(open(os.path.join(d, "manifest.json")))
    arr = np.loadtxt(os.path.join(d, "sensor.csv"), delimiter=",", skiprows=1)
    a, b = m["segments"]["silent"]
    r1a, _ = m["segments"]["repeat_1"]
    assert b <= r1a                      # silent ends before the first repeat begins


def test_volume_restored_on_success(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock, state=dict(GOOD, volume=50))
    CAL.run_calibration(hw, SURFACE, root=str(tmp_path / "loop"), precheck_ok=OK,
                        log=lambda s: None)
    assert calls[0] == ("set_volume", 100) and calls[-1] == ("set_volume", 50)


def test_volume_restored_on_interrupt(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock, state=dict(GOOD, volume=50), fail_on_play=2)
    with pytest.raises(KeyboardInterrupt):
        CAL.run_calibration(hw, SURFACE, root=str(tmp_path / "loop"), precheck_ok=OK,
                            log=lambda s: None)
    assert calls[-1] == ("set_volume", 50)


def test_wrong_device_aborts_before_play(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock, state={"device": "AirPods Pro", "transport": "Bluetooth",
                                      "volume": 50, "muted": False})
    with pytest.raises(tr.WrongOutputDevice):
        CAL.run_calibration(hw, SURFACE, root=str(tmp_path / "loop"), precheck_ok=OK,
                            log=lambda s: None)
    assert not any(c[0] == "play" for c in calls)


def test_invalid_capture_marked(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock, cap_kw={"fs": 100.0})     # rate far from 805
    d = CAL.run_calibration(hw, SURFACE, root=str(tmp_path / "loop"), precheck_ok=OK,
                            log=lambda s: None)
    assert json.load(open(os.path.join(d, "manifest.json")))["status"] == "invalid"


def test_calibration_never_chosen_as_previous(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock)
    loop = str(tmp_path / "loop")
    d = CAL.run_calibration(hw, SURFACE, root=loop, precheck_ok=OK, log=lambda s: None)
    sl = tmp_path / "slice"
    sl.mkdir()
    path, _, _ = RN.previous_real_run(loop, str(sl))
    assert path != d


# Property 8 (calibration part): no play without a saved precheck pass.
# Validates: Requirements 1.3, 2.4, 6.3
def test_property8_no_play_without_precheck(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock)
    with pytest.raises(CAL.PrecheckMissing):
        CAL.run_calibration(hw, SURFACE, root=str(tmp_path / "loop"),
                            precheck_ok=lambda: (False, "no pass"), log=lambda s: None)
    assert not any(c[0] == "play" for c in calls)


def test_check_calibration_matches(tmp_path):
    clock = Clock()
    hw, calls = fake_hw(clock)
    d = CAL.run_calibration(hw, SURFACE, root=str(tmp_path / "loop"), precheck_ok=OK,
                            log=lambda s: None)
    CAL.check_calibration_matches(d, surface=SURFACE, volume=100, peak=0.9)   # ok
    with pytest.raises(RN.PlanRefused):
        CAL.check_calibration_matches(d, surface="desk", volume=100, peak=0.9)
    with pytest.raises(RN.PlanRefused):
        CAL.check_calibration_matches(d, surface=SURFACE, volume=50, peak=0.9)


def test_no_microphone_in_calibration_module():
    from vibrations.forbidden_inputs import scan
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    assert not [h for h in scan(root, ("src/vibrations/forbidden_inputs.py",))
                if h[0] == "src/vibrations/calibration.py"]
