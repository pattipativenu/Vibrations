"""Tests for vibrations.tone_response (no hardware, nothing is played)."""
import pytest

from vibrations import tone_response as tr

# Shape copied from `system_profiler SPAudioDataType` on this device (2026-12-02).
SP_BUILTIN = """Audio:

    Devices:

        MacBook Air Microphone:

          Default Input Device: Yes
          Input Channels: 1
          Manufacturer: Apple Inc.
          Transport: Built-in

        MacBook Air Speakers:

          Default Output Device: Yes
          Default System Output Device: Yes
          Manufacturer: Apple Inc.
          Output Channels: 2
          Transport: Built-in
          Output Source: MacBook Air Speakers
"""

# Illustrative only (not captured): other device types as they would appear.
SP_AIRPODS = SP_BUILTIN.replace("          Default Output Device: Yes\n", "") + """
        AirPods Pro:

          Default Output Device: Yes
          Transport: Bluetooth
"""

SP_NO_OUTPUT = SP_BUILTIN.replace("          Default Output Device: Yes\n", "")

GOOD = {"device": "MacBook Air Speakers", "transport": "Built-in", "volume": 75,
        "muted": False}


def test_parse_builtin_default_output():
    assert tr.parse_default_output(SP_BUILTIN) == {
        "device": "MacBook Air Speakers", "transport": "Built-in"}


def test_parse_ignores_default_input_device():
    d = tr.parse_default_output(SP_BUILTIN)
    assert d["device"] != "MacBook Air Microphone"


def test_parse_other_default_output():
    assert tr.parse_default_output(SP_AIRPODS) == {
        "device": "AirPods Pro", "transport": "Bluetooth"}


def test_parse_no_default_output():
    assert tr.parse_default_output(SP_NO_OUTPUT) is None
    assert tr.parse_default_output("") is None


def test_good_state_passes():
    tr.check_playback_preconditions(dict(GOOD))


@pytest.mark.parametrize("device,transport", [
    ("AirPods Pro", "Bluetooth"),
    ("LG UltraFine", "DisplayPort"),
    ("Living Room", "AirPlay"),
    ("USB Audio CODEC", "USB"),
    ("External Headphones", "Built-in"),
    ("MacBook Air Speakers", "Virtual"),
])
def test_wrong_device_aborts_and_names_device(device, transport):
    st = dict(GOOD, device=device, transport=transport)
    with pytest.raises(tr.WrongOutputDevice) as e:
        tr.check_playback_preconditions(st)
    assert device in str(e.value) and transport in str(e.value)


def test_no_device_is_separate_error():
    st = dict(GOOD, device=None, transport=None)
    with pytest.raises(tr.NoOutputDevice, match="no default output device detected"):
        tr.check_playback_preconditions(st)
    with pytest.raises(tr.PreconditionError) as e:
        tr.check_playback_preconditions(st)
    assert not isinstance(e.value, tr.WrongOutputDevice)


def test_muted_aborts():
    with pytest.raises(tr.OutputMuted):
        tr.check_playback_preconditions(dict(GOOD, muted=True))


@pytest.mark.parametrize("field", ["volume", "muted"])
def test_unreadable_volume_aborts(field):
    with pytest.raises(tr.VolumeUnreadable):
        tr.check_playback_preconditions(dict(GOOD, **{field: None}))


def test_check_never_changes_state():
    st = dict(GOOD, muted=True)
    before = dict(st)
    with pytest.raises(tr.OutputMuted):
        tr.check_playback_preconditions(st)
    assert st == before


def test_audio_state_uses_parsers(monkeypatch):
    class R:
        def __init__(self, out):
            self.stdout, self.returncode = out, 0

    def fake_run(cmd, **kw):
        if cmd[0] == "system_profiler":
            return R(SP_BUILTIN)
        if "output volume" in cmd[-1]:
            return R("75\n")
        return R("false\n")

    monkeypatch.setattr(tr.subprocess, "run", fake_run)
    assert tr.audio_state() == GOOD


def test_detection_note_marks_other_models_unverified():
    assert "UNVERIFIED" in tr.DETECTION_NOTE and "Mac16,13" in tr.DETECTION_NOTE


# ---------------------------------------------------------------------------
# Task 1.3: tones, validity, regrid, sweep run with fake hardware
# ---------------------------------------------------------------------------
import json  # noqa: E402

import numpy as np  # noqa: E402

FS = 805.0


def test_make_tone_frequency_amplitude_ramps():
    sr, f, a = 48000, 50.0, 0.9
    x = tr.make_tone(f, a, 2.0, sr)
    assert x.dtype == np.float32 and len(x) == 2 * sr
    spec = np.abs(np.fft.rfft(x))
    assert abs(np.fft.rfftfreq(len(x), 1 / sr)[np.argmax(spec)] - f) < 0.6
    mid = x[int(0.6 * sr):int(1.4 * sr)]
    assert abs(np.max(np.abs(mid)) - a) < 1e-3
    assert abs(x[0]) < 1e-6 and abs(x[-1]) < 1e-3
    assert np.max(np.abs(x[:int(0.05 * sr)])) < 0.1 * a


def _t(n, fs=FS, t0=100.0):
    return t0 + np.arange(n) / fs


def test_validity_ok():
    assert tr.validity_problem(_t(8000), tr.SweepConfig()) is None


def test_validity_empty():
    assert tr.validity_problem(np.array([]), tr.SweepConfig()) == "no sensor samples"


def test_validity_rate_uses_config():
    t = _t(8000, fs=100.0)
    assert "outside" in tr.validity_problem(t, tr.SweepConfig())
    assert tr.validity_problem(t, tr.SweepConfig(expected_fs_hz=100.0)) is None


def test_validity_tolerance_is_configurable():
    t = _t(8000, fs=FS * 1.08)
    assert tr.validity_problem(t, tr.SweepConfig()) is not None
    assert tr.validity_problem(t, tr.SweepConfig(fs_tolerance=0.10)) is None


@pytest.mark.parametrize("bad", ["repeat", "backwards"])
def test_validity_nonpositive_dt_raises(bad):
    t = _t(100)
    t[50] = t[49] if bad == "repeat" else t[48]
    with pytest.raises(tr.SensorDataError):
        tr.validity_problem(t, tr.SweepConfig())


def test_regrid_recovers_sine_from_jittered_timestamps():
    rng = np.random.default_rng(0)
    n = 8000
    t = _t(n) + rng.uniform(-0.2, 0.2, n) / FS
    t.sort()
    x = np.sin(2 * np.pi * 37.0 * t)
    xu, fs = tr.regrid(t, x)
    tu = t[0] + np.arange(len(xu)) / fs
    err = xu - np.sin(2 * np.pi * 37.0 * tu)
    assert np.max(np.abs(err[10:-10])) < 0.02


def test_regrid_multi_axis_and_nonpositive():
    t = _t(50)
    xyz = np.stack([t, 2 * t, 3 * t], axis=1)
    xu, _ = tr.regrid(t, xyz)
    assert xu.shape[1] == 3
    t[10] = t[9]
    with pytest.raises(tr.SensorDataError):
        tr.regrid(t, xyz)


class FakeClock:
    def __init__(self):
        self.now = 0.0


class FakeCapture:
    def __init__(self, clock, fs=FS, deliver=True, dt_bug=False):
        self.clock, self.fs, self.deliver, self.dt_bug = clock, fs, deliver, dt_bug
        self.stopped = False
        self.t_start = None

    def start(self, timeout_s):
        self.t_start = self.clock.now
        return self.deliver

    def _n(self):
        return 0 if self.t_start is None else int((self.clock.now - self.t_start) * self.fs)

    def mark(self):
        return self._n()

    def stop(self):
        self.stopped = True

    def array(self):
        n = self._n()
        t = 1000.0 + np.arange(n) / self.fs
        if self.dt_bug and n > 10:
            t[5] = t[4]
        z = np.full(n, -1.0)
        return np.stack([t, np.zeros(n), np.zeros(n), z], axis=1)


def fake_hw(clock, state=None, cap_kw=None, fail_on_play=None, calls=None):
    calls = calls if calls is not None else []
    st = dict(state or GOOD)

    def set_volume(v):
        calls.append(("set_volume", v))
        st["volume"] = v

    def play(path):
        calls.append(("play", path))
        if fail_on_play is not None and len([c for c in calls if c[0] == "play"]) == fail_on_play:
            raise fail_on_play_exc
        clock.now += 15.0

    def sleep(s):
        clock.now += s

    cap_holder = {}

    def factory():
        cap_holder["cap"] = FakeCapture(clock, **(cap_kw or {}))
        return cap_holder["cap"]

    hw = tr.Hardware(audio_state=lambda: dict(st), set_volume=set_volume, play=play,
                     imu_available=lambda: True, capture_factory=factory, sleep=sleep,
                     model=lambda: "Mac16,13")
    return hw, calls, cap_holder


fail_on_play_exc = KeyboardInterrupt()
# Requirement 12.2, copied by hand so a code change cannot silently redefine it.
REQ_12_2_FIELDS = ("kind", "audio_before", "audio_used", "volume", "tone_sr", "amplitude",
                   "dwell_s", "freqs", "segs", "n", "sensor_fs_hz", "macimu", "decimation",
                   "model", "status_reason")
SMALL = tr.SweepConfig(freqs_hz=[10.0, 20.0, 30.0], baseline_s=20.0)


def _meta(prefix):
    return json.load(open(prefix + ".json"))


def test_sweep_writes_artifacts_with_exact_fields(tmp_path):
    clock = FakeClock()
    hw, calls, _ = fake_hw(clock, state=dict(GOOD, volume=50))
    prefix = str(tmp_path / "run_x")
    _, reason = tr.run_sweep(SMALL, prefix, hw, log=lambda s: None)
    assert reason is None
    meta = _meta(prefix)
    assert tuple(meta) == tr.METADATA_FIELDS == REQ_12_2_FIELDS
    assert meta["kind"] == tr.KIND_OK and meta["model"] == "Mac16,13"
    assert meta["status_reason"] is None
    assert meta["audio_before"]["volume"] == 50 and meta["audio_used"]["volume"] == 75
    assert list(meta["segs"]) == ["baseline_before", "tone_10", "tone_20", "tone_30",
                                  "baseline_after"]
    a, b = meta["segs"]["tone_10"]
    assert 0 < a < b
    with open(prefix + ".csv") as f:
        assert f.readline().strip() == "t_s,x_g,y_g,z_g"
    assert abs(meta["sensor_fs_hz"] - FS) < 1.0
    assert calls[0] == ("set_volume", 75) and calls[-1] == ("set_volume", 50)
    assert [c[1].split("/")[-1] for c in calls if c[0] == "play"] == [
        "tone_10Hz_a0.9_15s.wav", "tone_20Hz_a0.9_15s.wav", "tone_30Hz_a0.9_15s.wav"]


def test_tone_wavs_have_configured_amplitude(tmp_path):
    import soundfile as sf
    clock = FakeClock()
    hw, calls, _ = fake_hw(clock)
    cfg = tr.SweepConfig(freqs_hz=[50.0], amplitude=0.3)
    tr.run_sweep(cfg, str(tmp_path / "r"), hw, log=lambda s: None)
    x, sr = sf.read(str(tmp_path / "tones" / "tone_50Hz_a0.3_15s.wav"))
    assert sr == 48000 and abs(np.max(np.abs(x)) - 0.3) < 1e-3


def test_precondition_failure_plays_nothing(tmp_path):
    clock = FakeClock()
    hw, calls, _ = fake_hw(clock, state=dict(GOOD, device="AirPods Pro", transport="Bluetooth"))
    with pytest.raises(tr.WrongOutputDevice):
        tr.run_sweep(SMALL, str(tmp_path / "r"), hw, log=lambda s: None)
    assert calls == []


def test_sensor_missing_plays_nothing(tmp_path):
    clock = FakeClock()
    hw, calls, _ = fake_hw(clock)
    hw.imu_available = lambda: False
    with pytest.raises(tr.SensorMissing):
        tr.run_sweep(SMALL, str(tmp_path / "r"), hw, log=lambda s: None)
    assert calls == []


def test_no_samples_marks_invalid_and_plays_nothing(tmp_path):
    clock = FakeClock()
    hw, calls, _ = fake_hw(clock, cap_kw={"deliver": False})
    prefix = str(tmp_path / "r")
    _, reason = tr.run_sweep(SMALL, prefix, hw, log=lambda s: None)
    assert "no sensor samples" in reason
    assert _meta(prefix)["kind"] == tr.KIND_INVALID
    assert _meta(prefix)["status_reason"] == reason
    assert not [c for c in calls if c[0] == "play"]
    assert calls[-1] == ("set_volume", GOOD["volume"])


def test_wrong_rate_marks_invalid(tmp_path):
    clock = FakeClock()
    hw, _, _ = fake_hw(clock, cap_kw={"fs": 100.0})
    prefix = str(tmp_path / "r")
    _, reason = tr.run_sweep(SMALL, prefix, hw, log=lambda s: None)
    assert "outside" in reason and _meta(prefix)["kind"] == tr.KIND_INVALID
    assert _meta(prefix)["status_reason"] == reason


def test_nonpositive_dt_raises_and_saves_invalid(tmp_path):
    clock = FakeClock()
    hw, _, _ = fake_hw(clock, cap_kw={"dt_bug": True})
    prefix = str(tmp_path / "r")
    with pytest.raises(tr.SensorDataError):
        tr.run_sweep(SMALL, prefix, hw, log=lambda s: None)
    assert _meta(prefix)["kind"] == tr.KIND_INVALID
    assert "nonpositive" in _meta(prefix)["status_reason"]


@pytest.mark.parametrize("exc", [KeyboardInterrupt(), RuntimeError("afplay failed")])
def test_interrupt_restores_volume_and_marks_incomplete(tmp_path, exc):
    global fail_on_play_exc
    fail_on_play_exc = exc
    clock = FakeClock()
    hw, calls, holder = fake_hw(clock, state=dict(GOOD, volume=50), fail_on_play=2)
    prefix = str(tmp_path / "r")
    with pytest.raises(type(exc)):
        tr.run_sweep(SMALL, prefix, hw, log=lambda s: None)
    meta = _meta(prefix)
    assert meta["kind"] == tr.KIND_INCOMPLETE
    assert meta["status_reason"].startswith("interrupted: " + type(exc).__name__)
    assert "tone_10" in meta["segs"] and "tone_20" not in meta["segs"]
    assert calls[-1] == ("set_volume", 50)
    assert holder["cap"].stopped
