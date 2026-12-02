"""Tone-response diagnostic (spec: phase0-feasibility).

Diagnostic only: nothing here stops the project. No microphone is used.
Playback is via `afplay` only. Output-device state is read with
`system_profiler SPAudioDataType` and `osascript`.

audio_state() is ported from scripts/tone_check.py (which stays unchanged),
extended with the device Transport and explicit failure cases.
"""
from __future__ import annotations

import subprocess

EXPECTED_DEVICE = "MacBook Air Speakers"
EXPECTED_TRANSPORT = "Built-in"
# Requirement 1.6: how the device is detected is only checked on this model.
DETECTION_NOTE = ("Output-device detection (default output device name and Transport "
                  "from system_profiler SPAudioDataType) is UNVERIFIED for Mac models "
                  "other than Mac16,13.")


class PreconditionError(RuntimeError):
    """A playback precondition failed. Nothing has been played."""


class NoOutputDevice(PreconditionError):
    pass


class WrongOutputDevice(PreconditionError):
    pass


class OutputMuted(PreconditionError):
    pass


class VolumeUnreadable(PreconditionError):
    pass


def parse_default_output(sp_text: str) -> dict | None:
    """Return {"device", "transport"} of the default output device, or None.

    Parses the indented `system_profiler SPAudioDataType` text: a device block
    starts with a line "<name>:" and holds "Key: Value" lines.
    """
    devices: list[dict] = []
    cur: dict | None = None
    dev_indent: int | None = None
    for raw in sp_text.splitlines():
        if not raw.strip():
            continue
        indent = len(raw) - len(raw.lstrip())
        s = raw.strip()
        if s.endswith(":") and ": " not in s:
            if s in ("Audio:", "Devices:"):
                continue
            if dev_indent is None or indent <= dev_indent:
                dev_indent = indent
                cur = {"device": s[:-1], "props": {}}
                devices.append(cur)
            continue
        if cur is not None and ": " in s:
            k, v = s.split(": ", 1)
            cur["props"][k.strip()] = v.strip()
    for d in devices:
        if d["props"].get("Default Output Device") == "Yes":
            return {"device": d["device"], "transport": d["props"].get("Transport")}
    return None


def _osascript(expr: str) -> str | None:
    try:
        r = subprocess.run(["osascript", "-e", expr], capture_output=True, text=True,
                           timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = r.stdout.strip()
    return out if r.returncode == 0 and out and out != "missing value" else None


def audio_state() -> dict:
    """Current output state: device, transport, volume (int or None), muted (bool or None)."""
    try:
        sp = subprocess.run(["system_profiler", "SPAudioDataType"], capture_output=True,
                            text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        sp = ""
    dev = parse_default_output(sp) or {"device": None, "transport": None}
    vol = _osascript("output volume of (get volume settings)")
    muted = _osascript("output muted of (get volume settings)")
    return {
        "device": dev["device"],
        "transport": dev["transport"],
        "volume": int(vol) if vol is not None and vol.isdigit() else None,
        "muted": {"true": True, "false": False}.get(muted) if muted else None,
    }


def check_playback_preconditions(state: dict, expected_device: str = EXPECTED_DEVICE) -> None:
    """Raise a PreconditionError subclass if playback must not start.

    Never switches the output device and never unmutes (Requirement 1.5).
    """
    if not state.get("device"):
        raise NoOutputDevice("no default output device detected")
    if state.get("transport") != EXPECTED_TRANSPORT or state["device"] != expected_device:
        raise WrongOutputDevice(
            f"default output device is {state['device']!r} (Transport "
            f"{state.get('transport')!r}); expected {expected_device!r} with Transport "
            f"{EXPECTED_TRANSPORT!r}. Switch to the built-in speakers and retry.")
    if state.get("muted") is None or state.get("volume") is None:
        raise VolumeUnreadable("output volume or mute state cannot be read")
    if state["muted"]:
        raise OutputMuted("output is muted; unmute it yourself and retry")
