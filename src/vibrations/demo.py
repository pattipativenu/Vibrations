"""Live demo: typed sentence -> `say` -> slow 40x -> built-in speakers -> accelerometer ->
z_mageq_sc reconstruction -> whisper.cpp (VAD on). Label: "demo, exploratory, not pre-registered".

A demo never changes a verdict. It writes only under runs/demo/<ts>/ with kind "demo" (never
"real", never runs/loopback/, never cache/loopback/). It reads frozen_h.npz and frozen_h_sc.npz
from a calibration directory read-only. It never reads or writes prereg.json and calls no
software-control gate, precheck, freshness or overlap check.

No microphone is used. The only sensor is the accelerometer (tone_response.Capture, macimu
accel=True, gyro=False); playback is afplay through tone_response.play; `say` and `afconvert`
only write files (source.make_source).

Side effects of run_demo (run by the user only, guarded by guard-playback): sets the output
volume to 100 and restores it, plays one Played_WAV, records the accelerometer, runs whisper-cli.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import asdict, dataclass
from typing import Callable

import numpy as np
import soundfile as sf

# LIVE-DISPLAY BEGIN (post-hoc and exploratory; opt-in via --live; remove these blocks to revert)
import shutil
import sys
import threading

from scipy import signal
# LIVE-DISPLAY END

from vibrations import confirmatory as CF
from vibrations import controlled as C
from vibrations import reconstruct as R
from vibrations import runs as RN
from vibrations import scoring as Sc
from vibrations import signcons as SC
from vibrations import source as S
from vibrations import tone_response as tr
from vibrations import transcribe as T
from vibrations import wiener as W

LABEL = "demo, exploratory, not pre-registered"
KIND = "demo"
ROOT = os.path.join("runs", "demo")
MAX_WORDS = 20                       # demo only; the pipeline keeps source.MAX_WORDS = 12
CAP_MESSAGE = f"{MAX_WORDS}-word cap reached."
PRIMARY = SC.PRIMARY                 # z_mageq_sc
FACTOR = S.FACTOR                    # 40x, fixed
STEM, SILENT_STEM = "demo", "silent"
FROZEN_NAME, FROZEN_SC_NAME = "frozen_h.npz", "frozen_h_sc.npz"

# Runtime estimate (seconds); an estimate, not a measurement of this demo.
# FIXED_PER_CAPTURE_S: capture C1 of the 2026-12-03 confirmatory session, wall time 211.6 s minus
# playback 147.2 s, reconstruct 2.1 s and transcribe 49.2 s. It covers the 3 s countdown, 5 s
# baseline, 3 s tail, afplay start/stop and the audio-state reads.
# RECON_EST_S: 3.6 s measured compute-only on a simulated 292 s capture (2026-12-04).
# TRANSCRIBE_EST_S: one whisper-cli call; 49.2 s / 11 calls = 4.5 s in that session.
FIXED_PER_CAPTURE_S, RECON_EST_S, TRANSCRIBE_EST_S = 13.0, 4.0, 5.0
# Dry-run only: slowest `say` rate measured at 170 wpm on the four cached sentences (s per word).
SOURCE_S_PER_WORD_170 = 0.365

# LIVE-DISPLAY BEGIN (post-hoc and exploratory; opt-in via --live; display only, nothing saved)
LIVE_WINDOW_S, LIVE_HZ = 5.0, 4.0
LIVE_BLOCKS = "▁▂▃▄▅▆▇█"
LIVE_COLORS = {"X": "31", "Y": "32", "Z": "36"}          # red, green, cyan (plain ANSI)
LIVE_VIEWS = ("raw", "band")                               # band: 81.25-148.75 Hz |x|, display only
LIVE_FS_GUESS = 805                                        # only sizes the 5 s window
LIVE_VALUE_COLS = 36        # "X " + " " + longest value text; the trace gets the rest of the line


def live_trace(v, width: int) -> tuple[str, float]:
    """Pure: values -> (blocks, min-to-max range). One block per column (column mean)."""
    v = np.asarray(v, dtype=float)
    if len(v) == 0 or width < 1:
        return "", 0.0
    cols = np.array([c.mean() for c in np.array_split(v, min(width, len(v)))])
    lo, hi = float(cols.min()), float(cols.max())
    if hi <= lo:
        return LIVE_BLOCKS[0] * len(cols), 0.0
    idx = ((cols - lo) / (hi - lo) * 7.999).astype(int)
    return "".join(LIVE_BLOCKS[i] for i in idx), hi - lo


def _mss(s: float) -> str:
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


class LiveView:
    """Opt-in display while the audio plays. Reads only cap.samples (copied slices); never touches
    macimu, the marks, the manifest or sensor.csv. Idle until go(). Its first error stops the display
    only; no method raises into the capture. Every visible line is cut to the terminal width - 1,
    so no line wraps and the cursor-up count stays right."""

    def __init__(self, cap, played_s, view="raw", out=None, hz=LIVE_HZ, color=True):
        self.cap, self.total, self.view, self.hz, self.color = cap, float(played_s), view, hz, color
        self.out = out if out is not None else sys.stdout
        self._go, self._halt = threading.Event(), threading.Event()
        self._drawn, self._t0, self.error = 0, None, None
        self.frame_ms: list = []
        self._th = threading.Thread(target=self._run, daemon=True)

    def start(self):
        try:
            self._th.start()
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"

    def go(self):
        self._t0 = time.monotonic()
        self._go.set()

    def stop(self):
        self._halt.set()
        self._go.set()
        try:
            if self._th.is_alive():
                self._th.join(timeout=2.0)
            if self._drawn:
                self._write(f"\x1b[{self._drawn}A\r\x1b[J")
                self._drawn = 0
        except Exception as e:
            self.error = self.error or f"{type(e).__name__}: {e}"

    def _run(self):
        self._go.wait()
        while not self._halt.is_set():
            t = time.perf_counter()
            try:
                self._draw()
            except Exception as e:                     # never reaches the capture
                self.error = f"{type(e).__name__}: {e}"
                return
            self.frame_ms.append((time.perf_counter() - t) * 1e3)
            self._halt.wait(1.0 / self.hz)

    def _draw(self):
        rows = getattr(self.cap, "samples", None)
        if not rows or self._t0 is None:
            return
        a = np.array([(s.t, s.x, s.y, s.z) for s in rows[-int(LIVE_WINDOW_S * LIVE_FS_GUESS):]],
                     dtype=float)
        el = min(time.monotonic() - self._t0, self.total)      # clamp: afplay runs ~1 s past the file
        cols = max(shutil.get_terminal_size((80, 24)).columns, 4)
        room = cols - 1                                         # visible characters allowed per line
        width = max(10, room - LIVE_VALUE_COLS)
        tag = (f"raw, autoscaled, {LIVE_WINDOW_S:g} s" if self.view == "raw"
               else f"FILTERED 81.25-148.75 Hz |x|, {LIVE_WINDOW_S:g} s")
        header = (f"elapsed {_mss(el)} / total {_mss(self.total)} "
                  f"({el:.0f} s / {self.total:.0f} s) [{tag}]")
        lines = [header[:room]]
        fs = (len(a) - 1) / (a[-1, 0] - a[0, 0]) if len(a) > 1 and a[-1, 0] > a[0, 0] else 0.0
        for k, ax in enumerate("XYZ", start=1):
            v = a[:, k]
            if self.view == "band" and len(v) > 200 and fs > 300:
                sos = signal.butter(4, [81.25, 148.75], btype="band", fs=fs, output="sos")
                v = np.abs(signal.sosfiltfilt(sos, v - v.mean()))
            trace, rng = live_trace(v, width)
            value = f" {a[-1, k]:+.5f} g raw  range {rng * 1e3:.3f} mg"
            shown = trace[:max(0, room - 2)]                    # "X " takes two columns
            tail = value[:max(0, room - 2 - len(shown))]
            c = LIVE_COLORS[ax]
            lines.append(f"\x1b[{c}m{ax}\x1b[0m \x1b[{c}m{shown}\x1b[0m{tail}" if self.color
                         else f"{ax} {shown}{tail}")
        up = f"\x1b[{self._drawn}A\r" if self._drawn else ""
        self._write(up + "".join(f"\x1b[K{l}\n" for l in lines))
        self._drawn = len(lines)

    def _write(self, s):
        self.out.write(s)
        self.out.flush()
# LIVE-DISPLAY END


class DemoRefused(RuntimeError):
    """A check failed; nothing was played."""


@dataclass(frozen=True)
class Prepared:
    """Result of the checks run before the prompt."""
    cal_dir: str
    surface: str
    frozen_path: str
    frozen_sc_path: str
    frozen_sha: str
    frozen_sc_sha: str
    audio_state: dict


# ---------------------------------------------------------------- text and input
def check_text(text: str) -> str:
    """At most MAX_WORDS words; refuses a leading '-' (`say` could read it as an option)."""
    t = S.check_text(text, MAX_WORDS)
    if t.startswith("-"):
        raise S.TextRejected("text starts with '-'; `say` could read it as an option")
    if not Sc.norm(t):
        raise S.TextRejected("text has no letters or digits, so WER is undefined")
    return t


def _at_cap(buf: str, max_words: int) -> bool:
    """The last allowed word is finished (followed by whitespace)."""
    return len(buf.split()) >= max_words and buf[-1:].isspace()


def read_live(read_char: Callable[[], str], write: Callable[[str], None],
              max_words: int = MAX_WORDS) -> str:
    """Line editor with a live word counter. Once word `max_words` is finished, further words
    are refused and CAP_MESSAGE is printed (once until the user deletes back below the cap).
    Enter on non-empty text returns it. Ctrl-C raises KeyboardInterrupt; Ctrl-D or end of
    input raises EOFError. Escape sequences (arrow keys) are dropped; tab counts as a space."""
    buf, noted = "", False

    def render():
        write(f"\r\x1b[K[{len(buf.split())}/{max_words}] > {buf}")

    render()
    while True:
        ch = read_char()
        if ch == "" or ch == "\x04":
            write("\n")
            raise EOFError("input ended before Enter")
        if ch == "\x03":
            write("\n")
            raise KeyboardInterrupt
        if ch in "\r\n":
            if buf.strip():
                write("\n")
                return buf.strip()
            continue
        if ch == "\x1b":
            nxt = read_char()
            if nxt in ("[", "O"):
                while True:
                    c = read_char()
                    if c == "" or 0x40 <= ord(c) <= 0x7E:
                        break
            continue
        if ch in ("\x7f", "\x08"):
            buf = buf[:-1]
            if not _at_cap(buf, max_words):
                noted = False
            render()
            continue
        if ch == "\t":
            ch = " "
        if ord(ch) < 0x20:
            continue
        if _at_cap(buf, max_words) and not ch.isspace():
            if not noted:
                write(f"\n{CAP_MESSAGE}\n")
                noted = True
                render()
            continue
        buf += ch
        if _at_cap(buf, max_words) and not noted:
            write(f"\n{CAP_MESSAGE}\n")
            noted = True
        render()


def read_sentence(stdin, out, max_words: int = MAX_WORDS) -> str:
    """Live capped input in a real terminal; one line from a pipe, refused if over the cap."""
    if stdin.isatty():
        import termios
        import tty
        fd = stdin.fileno()
        old = termios.tcgetattr(fd)

        def write(s):
            out.write(s)
            out.flush()
        try:
            tty.setcbreak(fd)          # keystrokes one by one; Ctrl-C still raises
            text = read_live(lambda: stdin.read(1), write, max_words)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    else:
        text = stdin.readline()
    return check_text(text)


# ---------------------------------------------------------------- checks before the prompt
def load_calibration(cal_dir: str) -> dict:
    """Read-only. The calibration must be complete, at volume 100 and peak 0.9, with both H files."""
    if not os.path.isdir(cal_dir):
        raise DemoRefused(f"calibration directory {cal_dir} does not exist")
    mp = RN.manifest_path(cal_dir)
    if not os.path.exists(mp):
        raise DemoRefused(f"{mp} is missing")
    try:
        with open(mp) as f:
            m = json.load(f)
    except ValueError as e:
        raise DemoRefused(f"{mp} is not valid JSON ({e})") from None
    if m.get("kind") != "calibration" or m.get("status") != RN.STATUS_COMPLETE:
        raise DemoRefused(f"{cal_dir} is not a complete calibration "
                          f"(kind={m.get('kind')}, status={m.get('status')})")
    rv = m.get("run_variables") or {}
    surface = rv.get("surface")
    if not surface:
        raise DemoRefused(f"{cal_dir} records no surface text")
    if rv.get("volume") != C.VOLUME or rv.get("peak") != S.PLAYBACK_PEAK:
        raise DemoRefused(f"calibration volume/peak {rv.get('volume')}/{rv.get('peak')} differ "
                          f"from the demo's {C.VOLUME}/{S.PLAYBACK_PEAK}")
    out = {"surface": surface}
    for key, name in (("frozen", FROZEN_NAME), ("frozen_sc", FROZEN_SC_NAME)):
        p = os.path.join(cal_dir, name)
        if not os.path.exists(p):
            raise DemoRefused(f"{p} is missing; run freeze on this calibration first")
        try:
            fh = W.load_frozen_h(p)
        except Exception as e:
            raise DemoRefused(f"{p} cannot be loaded ({type(e).__name__}: {e})") from None
        out[key + "_path"], out[key + "_sha"] = p, fh.sha256
    return out


def preflight(cal_dir: str, hw: tr.Hardware,
              whisper_check: Callable[[], None] = T.check_whisper) -> Prepared:
    """whisper.cpp and models, calibration, speakers, volume and sensor; plays nothing."""
    try:
        whisper_check()
    except T.WhisperMissing as e:
        raise DemoRefused(f"whisper.cpp or a model is missing: {e}") from None
    cal = load_calibration(cal_dir)
    state = hw.audio_state()
    tr.check_playback_preconditions(state)
    if not hw.imu_available():
        raise tr.SensorMissing("SPU accelerometer not available; nothing played")
    return Prepared(cal_dir, cal["surface"], cal["frozen_path"], cal["frozen_sc_path"],
                    cal["frozen_sha"], cal["frozen_sc_sha"], state)


def consent_lines(prep: Prepared, silent: bool, text: str | None = None) -> list:
    st = prep.audio_state
    lines = [
        f"[{LABEL}]",
        f"calibration: {prep.cal_dir}",
        f"calibration surface and placement: {prep.surface}",
        "WARNING: the laptop must stay untouched and in exactly that placement from Enter until "
        "the run ends. In another placement this calibration does not apply.",
        f"speakers: {st.get('device')} (Transport {st.get('transport')}); volume {st.get('volume')} "
        f"now, {C.VOLUME} during playback, restored after",
        f"silent control: {'on' if silent else 'off (pass --silent to add one)'}",
        "microphone: not used",
    ]
    if text is None:
        lines.append(f"Type a sentence of at most {MAX_WORDS} words. Enter starts the run at once "
                     "and is your hands-off consent. Ctrl-C cancels.")
    else:
        lines.append(f"sentence: {text}")
        lines.append("Press Enter to start; Enter is your hands-off consent. Ctrl-C cancels.")
    return lines


def estimate_total_s(played_s: float, silent: bool) -> float:
    per = FIXED_PER_CAPTURE_S + played_s + RECON_EST_S + TRANSCRIBE_EST_S
    return per * (2 if silent else 1)


def dry_run_lines(cal_dir: str, text: str | None, wpm: int, silent: bool,
                  audio_state: Callable[[], dict] = tr.audio_state,
                  whisper_check: Callable[[], None] = T.check_whisper) -> list:
    """Plan only: no play, no volume change, no sensor, no Hardware."""
    L = ["DRY RUN: nothing is played, the volume is not touched, no sensor, no Hardware is built.",
         f"[{LABEL}]"]
    try:
        whisper_check()
        L.append("whisper.cpp and models: present")
    except T.WhisperMissing as e:
        L.append(f"whisper.cpp or a model: MISSING ({e})")
    try:
        cal = load_calibration(cal_dir)
        L += [f"calibration: {cal_dir}", f"calibration surface and placement: {cal['surface']}",
              f"{FROZEN_NAME} sha256 {cal['frozen_sha']}", f"{FROZEN_SC_NAME} sha256 {cal['frozen_sc_sha']}"]
    except DemoRefused as e:
        L.append(f"calibration: REFUSED ({e})")
    try:
        st = audio_state()
        tr.check_playback_preconditions(st)
        L.append(f"speakers: {st['device']} (Transport {st.get('transport')}), volume {st['volume']}")
    except tr.PreconditionError as e:
        L.append(f"speakers: REFUSED ({e})")
    L.append(f"silent control: {'on' if silent else 'off'}")
    n = None
    if text is not None:
        try:
            n = len(check_text(text).split())
        except S.TextRejected as e:
            L.append(f"sentence: REFUSED ({e})")
    words = n if n is not None else MAX_WORDS
    played = words * SOURCE_S_PER_WORD_170 * 170.0 / wpm * FACTOR
    L.append(f"estimate for {words} words at {wpm} wpm: played about {played:.0f} s; total about "
             f"{estimate_total_s(played, silent) / 60:.1f} min (upper end of the measured "
             "170 wpm say rate)")
    L.append("files it would write: runs/demo/<ts>/ (source.wav, slowed.wav, played.wav, sensor.csv, "
             "recon/demo_<candidate>.wav, manifest.json, transcript.txt)"
             + ("; runs/demo/<ts>/silent/" if silent else ""))
    return L


# ---------------------------------------------------------------- the run
def _new_dir(path: str, label: str) -> str:
    if KIND not in RN.KINDS:
        raise RuntimeError(f"kind {KIND!r} is not in runs.KINDS")
    os.makedirs(path, exist_ok=False)
    RN.update_manifest(path, label=label, kind=KIND, data_label=LABEL, created=_stamp(),
                       status=RN.STATUS_INCOMPLETE, status_reason="not finished")
    return path


def _stamp() -> str:
    return time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1e6) % 1000000:06d}"


def _capture(rd, hw, played_path, played_s, play, log, live=None):  # LIVE-DISPLAY: live=None
    """Same sequence as controlled._one_run: preconditions, volume 100, 3 s countdown, capture,
    5 s baseline, playback (or a silent window of the same length), 3 s tail, volume restored."""
    before = hw.audio_state()
    tr.check_playback_preconditions(before)
    if not hw.imu_available():
        raise tr.SensorMissing("SPU accelerometer not available; nothing played")
    cap, marks, timings = None, {}, {}
    # LIVE-DISPLAY BEGIN
    view = None
    # LIVE-DISPLAY END
    try:
        hw.set_volume(C.VOLUME)
        used = hw.audio_state()
        tr.check_playback_preconditions(used)
        RN.update_manifest(rd, audio_before=before, audio_used=used)
        for i in range(int(C.COUNTDOWN_S), 0, -1):
            log(f"  hands off... {i}")
            hw.sleep(1.0)
        cap = hw.capture_factory()
        if not cap.start(tr.FIRST_SAMPLE_TIMEOUT_S):
            raise tr.SensorDataError("no sensor samples within 5 s of capture start")
        # LIVE-DISPLAY BEGIN
        if live is not None and play:
            view = live(cap, played_s)
            view.start()                   # idle until go(): nothing drawn during the baseline
        # LIVE-DISPLAY END
        log(f"  baseline {C.BASELINE_S:g} s")
        hw.sleep(C.BASELINE_S)
        marks["play_start"] = cap.mark()
        # LIVE-DISPLAY BEGIN
        if view is not None:
            view.go()
        # LIVE-DISPLAY END
        t0 = time.time()
        if play:
            log(f"  playing {played_s:.0f} s at 40x (ends about "
                f"{time.strftime('%H:%M:%S', time.localtime(t0 + played_s))})")
            hw.play(played_path)
        else:
            log(f"  silent window {played_s:.0f} s; nothing is played")
            hw.sleep(played_s)
        timings["playback_s"] = round(time.time() - t0, 2)
        marks["play_end"] = cap.mark()
        # LIVE-DISPLAY BEGIN
        if view is not None:
            view.stop()                    # after the mark: play_end unchanged; lines cleared
        # LIVE-DISPLAY END
        log(f"  tail {C.TAIL_S:g} s")
        hw.sleep(C.TAIL_S)
    except BaseException as e:
        # LIVE-DISPLAY BEGIN
        if view is not None:
            view.stop()
        # LIVE-DISPLAY END
        if cap is not None:
            cap.stop()
        C._restore(hw, before)
        arr = cap.array() if cap is not None else np.zeros((0, 4))
        C._save_sensor(rd, arr, marks)
        RN.set_status(rd, RN.STATUS_INCOMPLETE, f"{type(e).__name__}: {e}")
        raise
    cap.stop()
    C._restore(hw, before)
    log(f"  volume restored to {before.get('volume')}")
    arr = cap.array()
    sensor = C._save_sensor(rd, arr, marks)
    try:
        problem = tr.validity_problem(arr[:, 0], tr.SweepConfig())
    except tr.SensorDataError as e:
        problem = str(e)
    if problem:
        RN.set_status(rd, RN.STATUS_INVALID, problem)
        raise tr.SensorDataError(f"capture invalid: {problem}")
    RN.update_manifest(rd, timings_s=timings)
    return arr, marks, sensor


def _load_checked(path: str, sha: str):
    fh = W.load_frozen_h(path)
    if fh.sha256 != sha:
        raise DemoRefused(f"{os.path.basename(path)} changed since the checks before the prompt")
    return fh


def _reconstruct(rd, stem, arr, marks, played_ref, prep, params):
    fh = _load_checked(prep.frozen_path, prep.frozen_sha)
    fh_sc = _load_checked(prep.frozen_sc_path, prep.frozen_sc_sha)
    a, b = marks["play_start"], marks["play_end"]
    t0 = time.time()
    cands, lags, fs = CF.mageq_candidates(arr[a:b, 0], arr[a:b, 1:4], played_ref, fh, fh_sc,
                                          params, marks)
    R.write_recon(rd, stem, cands, params)
    m = RN.read_manifest(rd)
    RN.update_manifest(rd, lag=asdict(lags[0]), sensor=dict(m.get("sensor", {}), fs_hz=fs),
                       timings_s=dict(m.get("timings_s", {}), reconstruct_s=round(time.time() - t0, 2)))


def _transcribe(rd, stem, run):
    m = RN.read_manifest(rd)
    path = os.path.join(rd, m["recon"][f"{stem}_{PRIMARY}"]["path"])
    t0 = time.time()
    tx = T.transcribe(path, rd, vad=True, run=run)
    tx["label"] = LABEL
    RN.update_manifest(rd, transcript=tx, transcripts={PRIMARY: tx},
                       timings_s=dict(m.get("timings_s", {}), transcribe_s=round(time.time() - t0, 2)))
    with open(os.path.join(rd, "transcript.txt"), "w") as f:
        f.write(f"# {LABEL}. Raw whisper.cpp output (VAD on) for "
                f"{m['recon'][f'{stem}_{PRIMARY}']['path']}; not corrected.\n{tx['text']}\n")
    return tx


def run_demo(prep: Prepared, text: str, wpm: int = 170, silent: bool = False,
             hw: tr.Hardware | None = None, root: str = ROOT, run: Callable = subprocess.run,
             log: Callable[[str], None] = print,
             live: str | None = None) -> dict:  # LIVE-DISPLAY: live=None (off)
    text = check_text(text)                  # before any folder or audio
    hw = hw or tr.Hardware()                 # raises RealHardwareInTests under pytest
    if run is subprocess.run:
        T.check_whisper()
    n = 8 if silent else 5
    rd = _new_dir(os.path.join(root, _stamp()), STEM)
    sd = None
    try:
        log(f"[{LABEL}] run folder {rd}")
        sp = S.ShiftParams()
        s = sp.s_hz(FACTOR)
        lo, hi = sp.slowed_band(FACTOR)
        params = R.ReconParams(s_hz=s, f_lo=sp.f_lo, f_hi=sp.f_hi, speech_lo_hz=sp.speech_lo / FACTOR,
                               speech_hi_hz=sp.speech_hi / FACTOR)
        RN.update_manifest(
            rd, text=text, wpm=wpm, factor=FACTOR, shift_params=sp.record(FACTOR),
            primary=PRIMARY, reconstruction=CF.RECONSTRUCTION, microphone="not used",
            calibration={"dir": prep.cal_dir, "surface": prep.surface,
                         "frozen_h_sha256": prep.frozen_sha, "frozen_h_sc_sha256": prep.frozen_sc_sha},
            silent_control_enabled=silent, silent_control=None, model=hw.model(),
            normalization_rule=Sc.NORMALIZATION_RULE, played=True)

        log(f"[1/{n}] speech audio: say -r {wpm} -> source.wav")
        paths = {k: os.path.join(rd, f"{k}.wav") for k in ("source", "slowed", "played")}
        x = S.make_source(text, wpm, paths["source"], run=run, max_words=MAX_WORDS)
        log(f"[2/{n}] slow {FACTOR}x by resampling, band-limit and shift -> slowed.wav, played.wav")
        sf.write(paths["slowed"], S.slow(x, FACTOR).astype(np.float32), S.OUT_SR, subtype="FLOAT")
        slowed, _ = sf.read(paths["slowed"])
        sf.write(paths["played"], S.make_played(slowed, s, lo, hi).astype(np.float32), S.OUT_SR,
                 subtype="FLOAT")
        played_ref, _ = sf.read(paths["played"])
        played_s = sf.info(paths["played"]).duration
        RN.update_manifest(rd, wavs={k: {"path": os.path.basename(p), "sha256": S.sha256_file(p),
                                         "duration_s": sf.info(p).duration}
                                     for k, p in paths.items()})
        est = estimate_total_s(played_s, silent)
        log(f"Estimated total {est / 60:.1f} min from now (estimate; played audio {played_s:.0f} s, "
            f"silent control {'on' if silent else 'off'})")

        log(f"[3/{n}] speech capture")
        # LIVE-DISPLAY BEGIN
        views = []
        factory = ((lambda c, p: views.append(LiveView(c, p, view=live)) or views[-1])
                   if live in LIVE_VIEWS else None)
        # LIVE-DISPLAY END
        arr, marks, _ = _capture(rd, hw, paths["played"], played_s, True, log,
                                 factory)  # LIVE-DISPLAY: factory is None when off
        # LIVE-DISPLAY BEGIN
        live_out = None
        if views:
            v = views[0]
            live_out = {"n": int(len(arr)),
                        "duration_s": float(arr[-1, 0] - arr[0, 0]) if len(arr) > 1 else 0.0,
                        "first": arr[:3].tolist(), "last": arr[-3:].tolist(),
                        "frames": len(v.frame_ms), "frame_ms_max": max(v.frame_ms, default=0.0),
                        "error": v.error}
        # LIVE-DISPLAY END
        log(f"[4/{n}] reconstruct ({PRIMARY} and the other candidates)")
        _reconstruct(rd, STEM, arr, marks, played_ref, prep, params)
        log(f"[5/{n}] transcribe {PRIMARY} (whisper.cpp, VAD on)")
        tx = _transcribe(rd, STEM, run)
        wer = {"own_raw": Sc.wer(text, tx["text"]),
               "own_norm": Sc.wer(Sc.norm(text), Sc.norm(tx["text"]))}
        RN.update_manifest(rd, wer=wer)
        log(f"  {PRIMARY}: vad={tx['vad_segments']} text={tx['text']!r}")

        silent_out = None
        if silent:
            sd = _new_dir(os.path.join(rd, SILENT_STEM), SILENT_STEM)
            RN.update_manifest(sd, text="(silence)", played=False, factor=FACTOR, wpm=wpm,
                               shift_params=sp.record(FACTOR), primary=PRIMARY,
                               reference_played_wav={"path": paths["played"],
                                                     "sha256": S.sha256_file(paths["played"])},
                               calibration=RN.read_manifest(rd)["calibration"], microphone="not used",
                               model=hw.model())
            log(f"[6/{n}] silent control capture (nothing played)")
            arr, marks, _ = _capture(sd, hw, paths["played"], played_s, False, log)
            log(f"[7/{n}] reconstruct silent control")
            _reconstruct(sd, SILENT_STEM, arr, marks, played_ref, prep, params)
            log(f"[8/{n}] transcribe silent control (whisper.cpp, VAD on)")
            stx = _transcribe(sd, SILENT_STEM, run)
            silent_out = {"run_dir": sd, "transcript": stx["text"],
                          "words": Sc.word_count(stx["text"]), "vad_segments": stx["vad_segments"]}
            RN.update_manifest(sd, silent_words=silent_out["words"])
            RN.set_status(sd, RN.STATUS_COMPLETE)
            RN.update_manifest(rd, silent_control=silent_out)
            log(f"  silent control: vad={stx['vad_segments']} text={stx['text']!r}")
        RN.set_status(rd, RN.STATUS_COMPLETE)
    except BaseException as e:
        for d in (sd, rd):
            if d and RN.read_manifest(d).get("status_reason") == "not finished":
                RN.set_status(d, RN.STATUS_INCOMPLETE, f"{type(e).__name__}: {e}")
        raise
    result = {"run_dir": rd, "transcript": tx["text"], "wer": wer, "silent": silent_out,
              "label": LABEL, "primary": PRIMARY}
    # LIVE-DISPLAY BEGIN
    if live_out is not None:
        result["live"] = live_out          # returned only; not written to the manifest
    # LIVE-DISPLAY END
    return result
