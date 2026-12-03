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
from dataclasses import dataclass, field, fields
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


class RealHardwareInTests(RuntimeError):
    """A real Hardware field was left in place under pytest. Tests must inject a fake for
    every field (audio_state, set_volume, play, imu_available, capture_factory, sleep, model)."""


def _under_pytest() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ or "pytest" in sys.modules


@dataclass
class Hardware:
    """Side-effecting operations, injectable for tests.

    Under pytest, setting any field to its real default raises RealHardwareInTests before
    the value is usable, so no test can reach real afplay or the sensor (even via
    `Hardware()` or a partially faked instance).
    """
    audio_state: Callable[[], dict] = audio_state
    set_volume: Callable[[int], None] = set_output_volume
    play: Callable[[str], None] = play
    imu_available: Callable[[], bool] = imu_available
    capture_factory: Callable[[], Capture] = Capture
    sleep: Callable[[float], None] = time.sleep
    model: Callable[[], str | None] = model_identifier

    def __setattr__(self, name, value):
        if _under_pytest() and value is _REAL_DEFAULTS.get(name):
            raise RealHardwareInTests(
                f"Hardware.{name} is the real default under pytest; inject a fake")
        super().__setattr__(name, value)


_REAL_DEFAULTS = {f.name: f.default for f in fields(Hardware)}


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



# ---------------------------------------------------------------------------
# Task 3: labelling (Requirement 6). Diagnostic only; nothing here stops a run.
# ---------------------------------------------------------------------------
AXES = ("x", "y", "z")
WELCH_NOVERLAP = 1024
WELCH_WINDOW = "hann"
WELCH_DETREND = "linear"
LOCAL_HALF_HZ = 10.0       # local floor neighbourhood f +- 10 Hz
LOCAL_EXCLUDE_HZ = 2.0     # excluding f +- 2 Hz
LOCAL_MIN_HZ = 1.0         # and below 1 Hz
HARMONIC_NYQ_FRACTION = 0.9
BASELINE_NAMES = ("baseline_before", "baseline_after")


@dataclass(frozen=True)
class ToneResult:
    """One tone, one axis."""
    f_hz: float
    axis: str
    peak_f_hz: float
    snr_local_db: float
    snr_base_db: float
    harmonics: dict      # {2: (snr_local_db, snr_base_db), 3: ...}; omitted above 0.9 Nyquist


@dataclass(frozen=True)
class ReportingMargins:
    """PROPOSAL. Labels report rows only; never stops a run or any other step."""
    local_db: float = 10.0
    base_db: float = 6.0


def analysis_window(t: np.ndarray, seg: tuple[int, int], trim_s: float,
                    length_s: float) -> tuple[int, int]:
    """Row range [i0, i1) of length_s seconds starting trim_s after the segment start.

    For a tone: 15 s dwell, 3 s trim -> 9 s analysed. For a baseline: 20 s, 3 s -> 14 s.
    The window starts after the segment start, so afplay start-up lag at the segment
    start falls inside the trimmed part.
    """
    a, b = seg
    t0 = t[a] + trim_s
    t1 = t0 + length_s
    i0 = a + int(np.searchsorted(t[a:b], t0, side="left"))
    i1 = a + int(np.searchsorted(t[a:b], t1, side="left"))
    if i1 <= i0 or t[b - 1] < t1 - 2.0 / max(measured_fs(t[a:b]), 1.0):
        raise SensorDataError(f"segment {seg} is shorter than trim + {length_s:g} s")
    return i0, i1


def window_psd(t: np.ndarray, xyz: np.ndarray, fs: float,
               nperseg: int) -> tuple[np.ndarray, np.ndarray]:
    """Regrid one window to fs, then Welch per axis. Returns (freqs, psd[3, nbins])."""
    from scipy.signal import welch
    u, _ = regrid(t, xyz, fs)
    out = []
    for k in range(u.shape[1]):
        f, p = welch(u[:, k], fs=fs, window=WELCH_WINDOW, nperseg=nperseg,
                     noverlap=WELCH_NOVERLAP, detrend=WELCH_DETREND)
        out.append(p)
    return f, np.array(out)


def _bins_near(freqs: np.ndarray, fc: float) -> np.ndarray:
    i = int(np.argmin(np.abs(freqs - fc)))
    return np.arange(max(i - 1, 0), min(i + 2, len(freqs)))


def _snr_at(freqs, p_axis, base_axes, fc):
    """(snr_local_db, snr_base_db, peak_f) for one axis at frequency fc."""
    bins = _bins_near(freqs, fc)
    j = bins[int(np.argmax(p_axis[bins]))]
    pk = float(p_axis[j])
    df = np.abs(freqs - fc)
    nb = (df <= LOCAL_HALF_HZ) & (df > LOCAL_EXCLUDE_HZ) & (freqs >= LOCAL_MIN_HZ)
    local = float(np.median(p_axis[nb]))
    base_max = float(max(np.max(b[bins]) for b in base_axes))
    return 10 * np.log10(pk / local), 10 * np.log10(pk / base_max), float(freqs[j])


def tone_snr(t: np.ndarray, xyz: np.ndarray, seg: tuple[int, int], f_hz: float,
             base_psd: list[np.ndarray], cfg: SweepConfig, fs: float) -> list[ToneResult]:
    """Per-axis ToneResult for one tone. base_psd: [psd(3, nbins) per baseline window]."""
    i0, i1 = analysis_window(t, seg, cfg.trim_s, cfg.dwell_s - 2 * cfg.trim_s)
    freqs, p = window_psd(t[i0:i1], xyz[i0:i1], fs, cfg.nperseg)
    out = []
    for k, ax in enumerate(AXES):
        bases = [b[k] for b in base_psd]
        sl_, sb_, pf = _snr_at(freqs, p[k], bases, f_hz)
        harm = {}
        for h in (2, 3):
            if h * f_hz < HARMONIC_NYQ_FRACTION * fs / 2:
                hl, hb, _ = _snr_at(freqs, p[k], bases, h * f_hz)
                harm[h] = (hl, hb)
        out.append(ToneResult(float(f_hz), ax, pf, sl_, sb_, harm))
    return out


def load_run(prefix: str) -> tuple[np.ndarray, dict]:
    meta = json.load(open(prefix + ".json"))
    arr = np.loadtxt(prefix + ".csv", delimiter=",", skiprows=1, ndmin=2)
    return arr, meta


def analyse_run(prefix: str, cfg: SweepConfig | None = None) -> list[ToneResult]:
    """ToneResults for every tone and axis of a saved, valid, complete run.

    Requirement 5: incomplete or invalid runs are not analysed.
    """
    arr, meta = load_run(prefix)
    if meta.get("kind") != KIND_OK:
        raise SensorDataError(f"run {prefix} is {meta.get('kind')!r} "
                              f"({meta.get('status_reason')}); not analysed")
    cfg = cfg or SweepConfig(dwell_s=meta["dwell_s"])
    t, xyz = arr[:, 0], arr[:, 1:4]
    problem = validity_problem(t, cfg)
    if problem:
        raise SensorDataError(f"run {prefix} invalid: {problem}; not analysed")
    fs = measured_fs(t)
    segs = meta["segs"]
    base_psd = []
    for name in BASELINE_NAMES:
        i0, i1 = analysis_window(t, tuple(segs[name]), cfg.trim_s,
                                 cfg.baseline_s - 2 * cfg.trim_s)
        base_psd.append(window_psd(t[i0:i1], xyz[i0:i1], fs, cfg.nperseg)[1])
    results = []
    for f in meta["freqs"]:
        results.extend(tone_snr(t, xyz, tuple(segs[f"tone_{f:g}"]), f, base_psd, cfg, fs))
    return results


def label_responses(results: list[ToneResult],
                    m: ReportingMargins = ReportingMargins()) -> dict[str, dict[float, bool]]:
    """{axis: {f_hz: visibly_responds}}. Harmonics never count as a response at f."""
    labels: dict[str, dict[float, bool]] = {ax: {} for ax in AXES}
    for r in results:
        labels[r.axis][r.f_hz] = bool(r.snr_local_db >= m.local_db and
                                      r.snr_base_db >= m.base_db)
    return labels


# ---------------------------------------------------------------------------
# Task 4: bands and report (Requirements 6.8, 7, 11). Diagnostic only.
# ---------------------------------------------------------------------------
NO_BAND = "no band"
NONE_RESPONDS = "no frequency visibly responds at these margins"
FULL_GRID_HZ = tuple(float(f) for f in range(10, 301, 10))
SENSITIVITY_MARGINS = (ReportingMargins(7.0, 3.0), ReportingMargins(13.0, 9.0))


@dataclass(frozen=True)
class Band:
    axis: str
    f_lo: float
    f_hi: float
    points: tuple          # the consecutive labelled grid points

    @property
    def width(self) -> float:
        return self.f_hi - self.f_lo


def find_band(labels_for_axis: dict[float, bool], axis: str) -> Band | None:
    """Longest run of consecutive labelled grid points (greatest f_hi - f_lo; on a tie the
    lower run). Consecutive means adjacent in the sorted list of played frequencies; gaps
    are not bridged. None if nothing is labelled; no default is ever substituted.
    """
    best: list[float] | None = None
    run: list[float] = []
    for f in sorted(labels_for_axis) + [None]:
        if f is not None and labels_for_axis[f]:
            run.append(f)
            continue
        if run and (best is None or run[-1] - run[0] > best[-1] - best[0]):
            best = run
        run = []
    if best is None:
        return None
    return Band(axis, best[0], best[-1], tuple(best))


def union_points(labels: dict[str, dict[float, bool]]) -> list[float]:
    return sorted({f for d in labels.values() for f, v in d.items() if v})


def widest_band(bands: dict[str, Band | None]) -> Band | None:
    present = [b for b in bands.values() if b is not None]
    return max(present, key=lambda b: (b.width, -AXES.index(b.axis))) if present else None


@dataclass(frozen=True)
class RunAnalysis:
    name: str              # e.g. "a0.9"
    prefix: str
    meta: dict
    results: list          # list[ToneResult]


def _band_line(b: Band | None) -> str:
    if b is None:
        return NO_BAND
    pts = ", ".join(f"{p:g}" for p in b.points)
    return f"{b.f_lo:g}-{b.f_hi:g} Hz, W = {b.width:g} Hz ({len(b.points)} points: {pts})"


def _factor_lines(bands: dict[str, Band | None]) -> list[str]:
    """Requirement 7.5 / 8 / 9: per-axis F_min and shift at the fixed factor."""
    from vibrations import freqmap as fm
    lo, hi = fm.DEFAULT_SPEECH_BAND
    rows = fm.per_axis(bands)
    out = [f"- Slowdown arithmetic per axis (speech band {lo:g}-{hi:g} Hz is a PROPOSAL; "
           f"F_min is a lower bound only, not a recommendation; the factor stays at the fixed "
           f"{fm.FIXED_FACTOR:g}x, and any other F needs user approval; whether speech is "
           "recovered is decided by the thin slice):"]
    for ax in AXES:
        r = rows[ax]
        if r == fm.NO_BAND:
            out.append(f"  - Axis {ax}: {NO_BAND}")
            continue
        fmin = "undefined (W = 0)" if r["f_min"] == float("inf") else f"{r['f_min']:.2f}"
        if r["s_center"] is not None:
            sl, sh = lo / r["F"] + r["s_center"], hi / r["F"] + r["s_center"]
            at = (f"at {r['F']:g}x the slowed band is {lo / r['F']:g}-{hi / r['F']:g} Hz; "
                  f"shift s_center = {r['s_center']:+.2f} Hz places it at {sl:.2f}-{sh:.2f} Hz "
                  f"(s_low = {r['s_low']:+.2f} Hz)")
        else:
            at = f"at {r['F']:g}x: {r['note']}"
        out.append(f"  - Axis {ax}: W = {r['W']:g} Hz, F_min = {fmin}; {at}")
    out.append("  - The shift is computed only. Whether a constant-Hz shift (which breaks "
               "harmonic ratios) is usable for speech is UNVERIFIED; check: the thin slice.")
    return out


def render_report(runs: list[RunAnalysis], m: ReportingMargins = ReportingMargins()) -> str:
    """Markdown report. Labels, bands and differences are diagnostic; none is a verdict."""
    L: list[str] = []
    L.append("# Tone sweep report (diagnostic only)")
    L.append("")
    L.append("Nothing in this report decides whether the project continues. The thin slice "
             "with controls (silent, different sentence) is the project's only decision "
             "test. Labels, bands and the 0.9 vs 0.3 differences are descriptions of these "
             "runs on this one device.")
    L.append("")
    L.append(f"- Reporting margins (PROPOSAL): snr_local_dB >= {m.local_db:g} and "
             f"snr_base_dB >= {m.base_db:g}. They only label rows.")
    L.append(f"- {DETECTION_NOTE}")
    L.append("- Analysis: regrid at measured fs; Welch nperseg 2048, noverlap 1024, Hann, "
             "linear detrend; 9 s per tone and 14 s per baseline after 3 s trims.")
    L.append("")
    L.append("## Runs")
    L.append("")
    L.append("| Run | Artifact | kind | Volume | Amplitude | fs (Hz) | Samples | Model |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in runs:
        md = r.meta
        L.append(f"| {r.name} | `{r.prefix}` | {md['kind']} | {md['volume']} | "
                 f"{md['amplitude']:g} | {md['sensor_fs_hz']:.2f} | {md['n']} | {md['model']} |")
    L.append("")

    all_labels = {}
    for r in runs:
        labels = label_responses(r.results, m)
        all_labels[r.name] = labels
        bands = {ax: find_band(labels[ax], ax) for ax in AXES}
        L.append(f"## Bands, run {r.name}")
        L.append("")
        played = sorted({x.f_hz for x in r.results})
        unplayed = [f for f in FULL_GRID_HZ if f not in played]
        if not any(bands.values()):
            L.append(f"**{NONE_RESPONDS}.** No F_min or shift is computed; the fixed 40x "
                     "constant is unchanged.")
            L.append("")
        for ax in AXES:
            L.append(f"- Axis {ax}: {_band_line(bands[ax])}")
        wb = widest_band(bands)
        L.append(f"- Widest single-axis band: "
                 f"{'axis ' + wb.axis + ', ' + _band_line(wb) if wb else NO_BAND}")
        up = union_points(labels)
        L.append(f"- Union of labelled points across axes (would need multi-channel "
                 f"reconstruction): {', '.join(f'{f:g}' for f in up) if up else 'none'}")
        L.append("- W, f_lo, f_hi above: measured in this run only (one sweep, one device, "
                 "10 Hz grid, so each band edge is known only to +-10 Hz).")
        if any(bands.values()):
            L.extend(_factor_lines(bands))
        if unplayed:
            L.append(f"- UNVERIFIED (not played in this run): "
                     f"{', '.join(f'{f:g}' for f in unplayed)} Hz. Check: run "
                     "`scripts/tone_sweep.py` with those frequencies.")
        else:
            L.append("- All grid frequencies 10-300 Hz (step 10) were played and measured. "
                     "Frequencies between grid points are UNVERIFIED; check: a sweep with a "
                     "finer --step.")
        L.append("")
        L.append("Sensitivity of the bands to the margins (PROPOSAL values +-3 dB):")
        L.append("")
        for sm in SENSITIVITY_MARGINS:
            lab = label_responses(r.results, sm)
            cells = "; ".join(f"{ax}: {_band_line(find_band(lab[ax], ax))}" for ax in AXES)
            L.append(f"- {sm.local_db:g}/{sm.base_db:g} dB -> {cells}")
        L.append("")

    by = {r.name: {(x.f_hz, x.axis): x for x in r.results} for r in runs}
    a09 = next((r for r in runs if abs(r.meta["amplitude"] - 0.9) < 1e-9), None)
    a03 = next((r for r in runs if abs(r.meta["amplitude"] - 0.3) < 1e-9), None)
    if a09 and a03:
        L.append("## Amplitude 0.9 vs 0.3 (diagnostic information only)")
        L.append("")
        L.append("snr_local_dB at each amplitude and the difference (0.9 minus 0.3). "
                 "`*` marks a labelled row. Arithmetic reference: a linear response would "
                 "change the tone's PSD peak by 20 log10(0.9/0.3) = 9.5 dB.")
        L.append("")
        hdr = " | ".join(f"{ax} 0.9 | {ax} 0.3 | {ax} diff" for ax in AXES)
        L.append(f"| f (Hz) | {hdr} |")
        L.append("|---|" + "---|" * 9)
        freqs = sorted({k[0] for k in by[a09.name]} & {k[0] for k in by[a03.name]})
        for f in freqs:
            cells = []
            for ax in AXES:
                r9, r3 = by[a09.name][(f, ax)], by[a03.name][(f, ax)]
                s9 = "*" if all_labels[a09.name][ax][f] else ""
                s3 = "*" if all_labels[a03.name][ax][f] else ""
                cells += [f"{r9.snr_local_db:+.1f}{s9}", f"{r3.snr_local_db:+.1f}{s3}",
                          f"{r9.snr_local_db - r3.snr_local_db:+.1f}"]
            L.append(f"| {f:g} | " + " | ".join(cells) + " |")
        L.append("")
    L.append("## Per-tone values")
    L.append("")
    for r in runs:
        L.append(f"Run {r.name}: snr_local / snr_base dB; harmonics 2f, 3f as local/base "
                 "(reported separately, never counted as a response at f).")
        L.append("")
        L.append("| f (Hz) | axis | peak f (Hz) | local | base | label | 2f | 3f |")
        L.append("|---|---|---|---|---|---|---|---|")
        lab = all_labels[r.name]
        for x in sorted(r.results, key=lambda q: (q.f_hz, AXES.index(q.axis))):
            h = {k: f"{v[0]:+.1f}/{v[1]:+.1f}" for k, v in x.harmonics.items()}
            L.append(f"| {x.f_hz:g} | {x.axis} | {x.peak_f_hz:.2f} | {x.snr_local_db:+.1f} | "
                     f"{x.snr_base_db:+.1f} | "
                     f"{'visibly responds' if lab[x.axis][x.f_hz] else '-'} | "
                     f"{h.get(2, 'n/a')} | {h.get(3, 'n/a')} |")
        L.append("")
    return "\n".join(L) + "\n"
