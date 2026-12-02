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


# ---------------------------------------------------------------------------
# Task 3: labelling on seeded synthetic data (no hardware)
# ---------------------------------------------------------------------------
NOISE_G = 0.7e-3   # 0.7 mg std, inside the 0.48-1.47 mg reference range


def synth_run(tmp_path, tone_amp_g, freqs=(50.0, 100.0), harmonic3_g=0.0, axis=2,
              jitter=0.0, seed=1):
    """Write a valid synthetic run artifact laid out like run_sweep's segments."""
    rng = np.random.default_rng(seed)
    cfg = tr.SweepConfig(freqs_hz=list(freqs))
    plan = [("baseline_before", cfg.baseline_s, None)]
    for f in freqs:
        plan += [("lead", cfg.lead_s, None), (f"tone_{f:g}", cfg.dwell_s + 0.8, f),
                 ("tail", cfg.tail_s, None)]
    plan += [("baseline_after", cfg.baseline_s, None)]
    total = sum(d for _, d, _ in plan)
    n = int(total * FS)
    t = 500.0 + np.arange(n) / FS + rng.uniform(-jitter, jitter, n) / FS
    xyz = rng.normal(0.0, NOISE_G, (n, 3))
    xyz[:, 2] -= 1.0
    segs, t_cur = {}, t[0]
    for name, dur, f in plan:
        a = int(np.searchsorted(t, t_cur))
        b = int(np.searchsorted(t, t_cur + dur))
        if f is not None:
            tt = t[a:b] - t[a]
            on = (tt >= 0.8)   # tone starts 0.8 s after the segment start (afplay lag)
            xyz[a:b, axis] += on * (tone_amp_g * np.sin(2 * np.pi * f * tt) +
                                    harmonic3_g * np.sin(2 * np.pi * 3 * f * tt))
        if name not in ("lead", "tail"):
            segs[name] = [a, b]
        t_cur += dur
    prefix = str(tmp_path / "synth")
    meta = {k: None for k in tr.METADATA_FIELDS}
    meta.update(kind=tr.KIND_OK, dwell_s=cfg.dwell_s, freqs=list(freqs), segs=segs,
                n=n, sensor_fs_hz=FS)
    tr.write_artifacts(prefix, np.column_stack([t, xyz]), meta)
    return prefix


def _by(results, f, ax):
    return next(r for r in results if r.f_hz == f and r.axis == ax)


def test_analysis_window_lengths():
    t = _t(int(40 * FS))
    i0, i1 = tr.analysis_window(t, (0, int(15.8 * FS)), 3.0, 9.0)
    assert abs((t[i1 - 1] - t[i0]) - 9.0) < 2 / FS and abs(t[i0] - t[0] - 3.0) < 2 / FS
    i0, i1 = tr.analysis_window(t, (0, int(20 * FS)), 3.0, 14.0)
    assert abs((t[i1 - 1] - t[i0]) - 14.0) < 2 / FS


def test_analysis_window_too_short_raises():
    t = _t(int(10 * FS))
    with pytest.raises(tr.SensorDataError):
        tr.analysis_window(t, (0, len(t)), 3.0, 9.0)


def test_window_psd_uses_req_6_1_parameters(monkeypatch):
    import scipy.signal
    seen = {}
    real = scipy.signal.welch

    def spy(x, **kw):
        seen.update(kw)
        return real(x, **kw)

    monkeypatch.setattr(scipy.signal, "welch", spy)
    t = _t(int(9 * FS))
    f, p = tr.window_psd(t, np.zeros((len(t), 3)) + 1e-9 * np.arange(len(t))[:, None],
                         FS, 2048)
    assert seen == {"fs": FS, "window": "hann", "nperseg": 2048, "noverlap": 1024,
                    "detrend": "linear"}
    assert p.shape[0] == 3 and abs(f[1] - FS / 2048) < 1e-9


def test_strong_tone_labelled_on_its_axis_only(tmp_path):
    prefix = synth_run(tmp_path, tone_amp_g=5e-3)
    res = tr.analyse_run(prefix)
    labels = tr.label_responses(res)
    assert labels["z"] == {50.0: True, 100.0: True}
    assert labels["x"] == {50.0: False, 100.0: False}
    assert labels["y"] == {50.0: False, 100.0: False}
    r = _by(res, 50.0, "z")
    assert abs(r.peak_f_hz - 50.0) <= FS / 2048 and r.snr_local_db > 20


def test_noise_alone_is_about_zero_db(tmp_path):
    prefix = synth_run(tmp_path, tone_amp_g=0.0)
    res = tr.analyse_run(prefix)
    assert all(abs(r.snr_local_db) < 6 for r in res)
    assert not any(v for ax in tr.label_responses(res).values() for v in ax.values())


def test_third_harmonic_reported_separately(tmp_path):
    prefix = synth_run(tmp_path, tone_amp_g=0.0, harmonic3_g=5e-3, freqs=(50.0,))
    res = tr.analyse_run(prefix)
    r = _by(res, 50.0, "z")
    assert r.harmonics[3][0] > 20 and r.harmonics[3][1] > 6
    assert abs(r.snr_local_db) < 6
    assert tr.label_responses(res)["z"][50.0] is False


def test_harmonics_omitted_above_090_nyquist(tmp_path):
    prefix = synth_run(tmp_path, tone_amp_g=5e-3, freqs=(150.0,))
    r = _by(tr.analyse_run(prefix), 150.0, "z")
    assert 2 in r.harmonics and 3 not in r.harmonics   # 450 Hz > 0.9 * 402.5 Hz


def test_jittered_timestamps_still_labelled(tmp_path):
    prefix = synth_run(tmp_path, tone_amp_g=5e-3, jitter=0.3)
    assert tr.label_responses(tr.analyse_run(prefix))["z"] == {50.0: True, 100.0: True}


def test_margin_boundaries_are_inclusive():
    mk = lambda l, b: tr.ToneResult(10.0, "z", 10.0, l, b, {})
    m = tr.ReportingMargins()
    assert tr.label_responses([mk(10.0, 6.0)], m)["z"][10.0] is True
    assert tr.label_responses([mk(9.99, 6.0)], m)["z"][10.0] is False
    assert tr.label_responses([mk(10.0, 5.99)], m)["z"][10.0] is False


def test_unmet_margins_do_not_raise(tmp_path):
    prefix = synth_run(tmp_path, tone_amp_g=0.0)
    labels = tr.label_responses(tr.analyse_run(prefix), tr.ReportingMargins(99.0, 99.0))
    assert set(labels) == {"x", "y", "z"}


@pytest.mark.parametrize("kind", [tr.KIND_INCOMPLETE, tr.KIND_INVALID])
def test_incomplete_or_invalid_runs_are_not_analysed(tmp_path, kind):
    prefix = synth_run(tmp_path, tone_amp_g=5e-3)
    meta = json.load(open(prefix + ".json"))
    meta["kind"] = kind
    json.dump(meta, open(prefix + ".json", "w"))
    with pytest.raises(tr.SensorDataError, match="not analysed"):
        tr.analyse_run(prefix)


# ---------------------------------------------------------------------------
# Task 4: bands and report
# ---------------------------------------------------------------------------
import re  # noqa: E402

GRID = [float(f) for f in range(10, 301, 10)]


def labels_from(points):
    return {f: f in points for f in GRID}


def test_find_band_longest_run():
    b = tr.find_band(labels_from({50, 60, 70, 100, 110, 120, 130}), "z")
    assert (b.f_lo, b.f_hi, b.width) == (100.0, 130.0, 30.0)


def test_find_band_gaps_not_bridged():
    b = tr.find_band(labels_from({60, 70, 90, 100}), "y")
    assert (b.f_lo, b.f_hi) == (60.0, 70.0)   # tie: lower run kept


def test_find_band_single_point_and_empty():
    b = tr.find_band(labels_from({150}), "x")
    assert (b.f_lo, b.f_hi, b.width) == (150.0, 150.0, 0.0)
    assert tr.find_band(labels_from(set()), "x") is None


def test_find_band_run_reaching_end_of_grid():
    b = tr.find_band(labels_from({280, 290, 300}), "z")
    assert (b.f_lo, b.f_hi) == (280.0, 300.0)


def test_union_and_widest():
    labels = {"x": labels_from({60, 70}), "y": labels_from(set()),
              "z": labels_from({100, 110, 120})}
    assert tr.union_points(labels) == [60.0, 70.0, 100.0, 110.0, 120.0]
    bands = {ax: tr.find_band(labels[ax], ax) for ax in tr.AXES}
    assert tr.widest_band(bands).axis == "z" and bands["y"] is None


def _fake_run(name, amp, points_by_axis, freqs=GRID):
    res = []
    for f in freqs:
        for ax in tr.AXES:
            on = f in points_by_axis.get(ax, set())
            res.append(tr.ToneResult(f, ax, f, 20.0 if on else 1.0, 12.0 if on else 0.0,
                                     {2: (0.0, 0.0)}))
    meta = {"kind": tr.KIND_OK, "volume": 100, "amplitude": amp, "sensor_fs_hz": 804.9,
            "n": 1, "model": "Mac16,13"}
    return tr.RunAnalysis(name, f"runs/x_{name}", meta, res)


def test_report_bands_and_no_band():
    rep = tr.render_report([_fake_run("a0.9", 0.9, {"z": {100, 110, 120}})])
    assert "Axis z: 100-120 Hz, W = 20 Hz" in rep
    assert "Axis x: no band" in rep and "Axis y: no band" in rep
    assert tr.NONE_RESPONDS not in rep


def test_report_nothing_responds():
    rep = tr.render_report([_fake_run("a0.9", 0.9, {})])
    assert tr.NONE_RESPONDS in rep and "No F_min or shift is computed" in rep


def test_report_marks_unplayed_frequencies_unverified():
    rep = tr.render_report([_fake_run("a0.9", 0.9, {"z": {50}}, freqs=[50.0, 100.0])])
    line = next(l for l in rep.splitlines() if "not played in this run" in l)
    assert "UNVERIFIED" in line and "10, 20, 30, 40, 60" in line and "Check:" in line


def test_report_per_axis_factor_lines():
    rep = tr.render_report([_fake_run("a0.9", 0.9, {"z": set(range(50, 181, 10)),
                                                     "x": {60, 70, 80, 90, 100, 110, 120},
                                                     "y": {150}})])
    z = next(l for l in rep.splitlines() if l.strip().startswith("- Axis z: W ="))
    assert "F_min = 20.77" in z and "s_center = +73.75 Hz" in z and "81.25-148.75 Hz" in z
    x = next(l for l in rep.splitlines() if l.strip().startswith("- Axis x: W ="))
    assert "F_min = 45.00" in x and "does not fit" in x and "s_center" not in x
    y = next(l for l in rep.splitlines() if l.strip().startswith("- Axis y: W ="))
    assert "undefined (W = 0)" in y
    assert "PROPOSAL" in rep and "lower bound only" in rep


def test_report_factor_lines_mark_missing_axes_no_band():
    rep = tr.render_report([_fake_run("a0.9", 0.9, {"z": {100, 110, 120}})])
    lines = [l.strip() for l in rep.splitlines()]
    assert "- Axis x: no band" in lines and "- Axis y: no band" in lines
    assert sum(1 for l in lines if l.startswith("- Axis z: W =")) == 1


def test_report_amplitude_table():
    rep = tr.render_report([_fake_run("a0.9", 0.9, {"z": {100}}),
                            _fake_run("a0.3", 0.3, {})])
    row = next(l for l in rep.splitlines() if l.startswith("| 100 |"))
    assert "+20.0*" in row and "+19.0" in row   # z: 20.0 vs 1.0 -> diff +19.0
    assert "diagnostic information only" in rep


def test_report_never_uses_pass_fail_wording():
    for runs in ([_fake_run("a0.9", 0.9, {"z": {100, 110}})], [_fake_run("a0.9", 0.9, {})]):
        rep = tr.render_report(runs)
        assert not re.search(r"\b(pass|passed|fail|failed|gate|verdict:)\b", rep, re.I)
