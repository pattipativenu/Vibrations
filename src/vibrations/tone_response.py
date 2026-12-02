"""Tone-response diagnostic (spec: phase0-feasibility).

Diagnostic only: nothing here stops the project. No microphone is used.
Playback is via `afplay` only. Output-device state is read with
`system_profiler SPAudioDataType` and `osascript`.

audio_state() is ported from scripts/tone_check.py (which stays unchanged),
extended with the device Transport and explicit failure cases.
"""
from __future__ import annotations

import csv
import importlib.metadata
import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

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


# ---------------------------------------------------------------------------
# Task 1.3: sensor capture, tones, validity checks, sweep run, artifacts
# ---------------------------------------------------------------------------
FIRST_SAMPLE_TIMEOUT_S = 5.0
METADATA_FIELDS = ("kind", "audio_before", "audio_used", "volume", "tone_sr", "amplitude",
                   "dwell_s", "freqs", "segs", "n", "sensor_fs_hz", "macimu", "decimation",
                   "model", "status_reason")
# `kind` carries the run status; `status_reason` is None only for a complete, valid run.
KIND_OK = "tone_sweep"
KIND_INCOMPLETE = "tone_sweep_incomplete"
KIND_INVALID = "tone_sweep_invalid"


class SensorMissing(RuntimeError):
    """The SPU accelerometer is not available on this machine."""


class SensorDataError(RuntimeError):
    """Sensor data cannot be analysed (e.g. nonpositive sample interval)."""


@dataclass(frozen=True)
class SweepConfig:
    freqs_hz: list[float] = field(default_factory=lambda: [float(f) for f in range(10, 301, 10)])
    amplitude: float = 0.9
    dwell_s: float = 15.0
    lead_s: float = 2.0
    tail_s: float = 3.0
    baseline_s: float = 20.0
    trim_s: float = 3.0
    volume: int = 75
    nperseg: int = 2048
    expected_device: str = EXPECTED_DEVICE
    tone_sr: int = 48000
    expected_fs_hz: float = 805.0   # default only; ~804.9 Hz measured on this device
    fs_tolerance: float = 0.05      # fraction of expected_fs_hz


def make_tone(f_hz: float, amplitude: float, dur_s: float, sr: int) -> np.ndarray:
    """Sine at f_hz with 0.5 s linear fade in/out (as scripts/tone_check.py). float32."""
    n = int(round(sr * dur_s))
    t = np.arange(n) / sr
    x = amplitude * np.sin(2 * np.pi * f_hz * t)
    r = min(int(0.5 * sr), n // 2)
    if r > 0:
        ramp = np.linspace(0.0, 1.0, r)
        x[:r] *= ramp
        x[n - r:] *= ramp[::-1]
    return x.astype(np.float32)


def measured_fs(t: np.ndarray) -> float:
    t = np.asarray(t, dtype=float)
    if len(t) < 2 or t[-1] <= t[0]:
        return 0.0
    return (len(t) - 1) / (t[-1] - t[0])


def validity_problem(t: np.ndarray, cfg: SweepConfig) -> str | None:
    """Return a reason the run is invalid, or None. Raises SensorDataError on dt <= 0."""
    t = np.asarray(t, dtype=float)
    if len(t) == 0:
        return "no sensor samples"
    if len(t) > 1 and np.any(np.diff(t) <= 0):
        raise SensorDataError("nonpositive sample interval in sensor timestamps")
    fs = measured_fs(t)
    if abs(fs - cfg.expected_fs_hz) > cfg.fs_tolerance * cfg.expected_fs_hz:
        return (f"measured sample rate {fs:.1f} Hz is outside {cfg.expected_fs_hz} Hz "
                f"+- {cfg.fs_tolerance:.0%}")
    return None


def regrid(t: np.ndarray, x: np.ndarray, fs: float | None = None) -> tuple[np.ndarray, float]:
    """Linear interpolation of x (n,) or (n, k) onto a uniform grid from timestamps t.

    Ported from uniform_grid() in scripts/slice.py. fs defaults to the measured rate.
    Raises SensorDataError on nonpositive dt.
    """
    t = np.asarray(t, dtype=float)
    x = np.asarray(x, dtype=float)
    if len(t) < 2:
        raise SensorDataError("need at least 2 samples to regrid")
    if np.any(np.diff(t) <= 0):
        raise SensorDataError("nonpositive sample interval in sensor timestamps")
    fs = measured_fs(t) if fs is None else float(fs)
    n = int(np.floor((t[-1] - t[0]) * fs)) + 1
    tu = t[0] + np.arange(n) / fs
    if x.ndim == 1:
        return np.interp(tu, t, x), fs
    return np.stack([np.interp(tu, t, x[:, k]) for k in range(x.shape[1])], axis=1), fs


class Capture:
    """Background accelerometer capture (macimu, decimation=1). Ported from tone_check.py.

    Sensor access without sudo: macimu==0.2.0 refuses to start unless euid == 0,
    although the OS allows the HID open as a normal user on this device. We patch
    macimu.os.geteuid in this process only; nothing changes on disk and no
    privileges are gained. See README.md.
    """

    def __init__(self) -> None:
        self.samples: list = []
        self.error: BaseException | None = None
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        import macimu
        from macimu import IMU
        macimu.os.geteuid = lambda: 0   # in-process only
        try:
            with IMU(accel=True, gyro=False, decimation=1) as imu:
                while not self._stop.is_set():
                    self.samples.extend(imu.read_accel_timed())
                    time.sleep(0.05)
                self.samples.extend(imu.read_accel_timed())
        except PermissionError as e:
            self.error = PermissionError(
                f"the in-process macimu.os.geteuid patch did not apply ({e})")
        except BaseException as e:  # reported by start()/stop()
            self.error = e

    def start(self, timeout_s: float = FIRST_SAMPLE_TIMEOUT_S) -> bool:
        """Start; return True once samples arrive, False if none within timeout_s."""
        self._th.start()
        t0 = time.monotonic()
        while not self.samples and self.error is None and time.monotonic() - t0 < timeout_s:
            time.sleep(0.05)
        if self.error is not None:
            raise self.error
        return bool(self.samples)

    def mark(self) -> int:
        return len(self.samples)

    def stop(self) -> None:
        self._stop.set()
        if self._th.is_alive():
            self._th.join(timeout=5)

    def array(self) -> np.ndarray:
        if not self.samples:
            return np.zeros((0, 4))
        return np.array([(s.t, s.x, s.y, s.z) for s in self.samples], dtype=float)


def imu_available() -> bool:
    from macimu import IMU
    return bool(IMU.available())


def set_output_volume(volume: int) -> None:
    subprocess.run(["osascript", "-e", f"set volume output volume {int(volume)}"],
                   check=True, capture_output=True)


def play(path: str) -> None:
    subprocess.run(["afplay", path], check=True)


def model_identifier() -> str | None:
    r = subprocess.run(["sysctl", "-n", "hw.model"], capture_output=True, text=True)
    return r.stdout.strip() or None


@dataclass
class Hardware:
    """Side-effecting operations, injectable for tests."""
    audio_state: Callable[[], dict] = audio_state
    set_volume: Callable[[int], None] = set_output_volume
    play: Callable[[str], None] = play
    imu_available: Callable[[], bool] = imu_available
    capture_factory: Callable[[], Capture] = Capture
    sleep: Callable[[float], None] = time.sleep
    model: Callable[[], str | None] = model_identifier


def write_artifacts(prefix: str, arr: np.ndarray, meta: dict) -> None:
    """CSV t_s,x_g,y_g,z_g and JSON with exactly METADATA_FIELDS."""
    assert tuple(meta) == METADATA_FIELDS, f"metadata fields {tuple(meta)}"
    os.makedirs(os.path.dirname(prefix) or ".", exist_ok=True)
    with open(prefix + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "x_g", "y_g", "z_g"])
        for r in arr:
            w.writerow([f"{r[0]:.9f}", f"{r[1]:.8f}", f"{r[2]:.8f}", f"{r[3]:.8f}"])
    with open(prefix + ".json", "w") as f:
        json.dump(meta, f, indent=1)


def _macimu_version() -> str | None:
    try:
        return importlib.metadata.version("macimu")
    except importlib.metadata.PackageNotFoundError:
        return None


def run_sweep(cfg: SweepConfig, out_prefix: str, hw: Hardware | None = None,
              log: Callable[[str], None] = print) -> tuple[str, str | None]:
    """Run one sweep. Returns (out_prefix, status_reason or None).

    Order: preconditions -> sensor check -> volume -> capture -> baseline_before ->
    tones -> baseline_after. Volume is restored and capture stopped on every exit.
    Diagnostic only: no reporting margin is evaluated here.
    """
    hw = hw or Hardware()
    before = hw.audio_state()
    check_playback_preconditions(before, cfg.expected_device)
    if not hw.imu_available():
        raise SensorMissing("SPU accelerometer not available; nothing played")

    tone_dir = os.path.join(os.path.dirname(out_prefix) or ".", "tones")
    os.makedirs(tone_dir, exist_ok=True)
    import soundfile as sf
    wavs = {}
    for f in cfg.freqs_hz:
        p = os.path.join(tone_dir, f"tone_{f:g}Hz_a{cfg.amplitude:g}_{cfg.dwell_s:g}s.wav")
        if not os.path.exists(p):
            sf.write(p, make_tone(f, cfg.amplitude, cfg.dwell_s, cfg.tone_sr), cfg.tone_sr,
                     subtype="FLOAT")
        wavs[f] = p

    segs: dict[str, list[int]] = {}
    kind = KIND_INCOMPLETE
    reason: str | None = None
    used = before
    cap = None
    try:
        hw.set_volume(cfg.volume)
        used = hw.audio_state()
        check_playback_preconditions(used, cfg.expected_device)
        cap = hw.capture_factory()
        if not cap.start(FIRST_SAMPLE_TIMEOUT_S):
            kind, reason = KIND_INVALID, (
                f"no sensor samples within {FIRST_SAMPLE_TIMEOUT_S:g} s of capture start")
            log(f"INVALID: {reason}. No tones played.")
            return out_prefix, reason
        a = cap.mark()
        hw.sleep(cfg.baseline_s)
        segs["baseline_before"] = [a, cap.mark()]
        log("baseline_before done")
        for f in cfg.freqs_hz:
            hw.sleep(cfg.lead_s)
            a = cap.mark()
            hw.play(wavs[f])
            segs[f"tone_{f:g}"] = [a, cap.mark()]
            log(f"tone {f:g} Hz done")
            hw.sleep(cfg.tail_s)
        a = cap.mark()
        hw.sleep(cfg.baseline_s)
        segs["baseline_after"] = [a, cap.mark()]
        log("baseline_after done")
        kind = KIND_OK
    finally:
        if cap is not None:
            cap.stop()
        try:
            if before.get("volume") is not None:
                hw.set_volume(before["volume"])
        finally:
            arr = cap.array() if cap is not None else np.zeros((0, 4))
            if kind == KIND_OK:
                try:
                    reason = validity_problem(arr[:, 0], cfg)
                except SensorDataError as e:
                    reason = str(e)
                if reason:
                    kind = KIND_INVALID
            elif kind == KIND_INCOMPLETE:
                exc = sys.exc_info()[1]
                reason = (f"interrupted: {type(exc).__name__}" + (f": {exc}" if str(exc) else "")
                          if exc is not None else "interrupted")
            meta = {
                "kind": kind,
                "audio_before": before,
                "audio_used": used,
                "volume": cfg.volume,
                "tone_sr": cfg.tone_sr,
                "amplitude": cfg.amplitude,
                "dwell_s": cfg.dwell_s,
                "freqs": [float(f) for f in cfg.freqs_hz],
                "segs": segs,
                "n": int(len(arr)),
                "sensor_fs_hz": float(measured_fs(arr[:, 0])) if len(arr) else 0.0,
                "macimu": _macimu_version(),
                "decimation": 1,
                "model": hw.model(),
                "status_reason": reason,
            }
            write_artifacts(out_prefix, arr, meta)
            log(f"saved {out_prefix}.csv/.json kind={kind}"
                + (f" reason={reason}" if reason else ""))
    if kind == KIND_INVALID and reason and "nonpositive" in reason:
        raise SensorDataError(reason)
    return out_prefix, reason

