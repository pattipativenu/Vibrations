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
