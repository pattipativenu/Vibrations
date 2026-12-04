"""Tests for vibrations.demo and the `demo` CLI subcommand. Fake hardware only, no playback."""
import importlib.util
import io
import json
import os
import stat
from argparse import Namespace
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from vibrations import confirmatory as CF
from vibrations import demo as D
from vibrations import runs as RN
from vibrations import signcons as SC
from vibrations import source as S
from vibrations import swcontrol as SW
from vibrations import tone_response as tr
from vibrations import wiener as W
from vibrations import wiener_precheck as WP
from vibrations.forbidden_inputs import scan

REPO = Path(__file__).resolve().parents[1]
FS = 804.9
SURFACE = "desk in the study, lid open, on its feet"
TEXT = "copper kites drift over the quiet harbor tonight"
SOURCE_S = 0.25            # fake `say` output length; played = 40 x this = 10 s


def load_cli():
    spec = importlib.util.spec_from_file_location("loopback_cli", REPO / "scripts/loopback.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- fakes
class FakeTools:
    """say/afconvert write a short tone; whisper answers by recon stem (demo / silent)."""

    def __init__(self, answers=None):
        self.answers = answers if answers is not None else {"demo": TEXT, "silent": ""}
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(list(cmd))
        base = os.path.basename(cmd[0])
        assert base in ("say", "afconvert", "whisper-cli"), base
        if base == "afconvert":
            t = np.arange(int(SOURCE_S * 16000)) / 16000
            sf.write(cmd[-1], 0.5 * np.sin(2 * np.pi * 1000 * t), 16000, subtype="PCM_16")
        if base == "whisper-cli":
            stem = os.path.basename(cmd[-1]).split("_", 1)[0]
            text = self.answers.get(stem, "")
            return type("R", (), {"stdout": text, "returncode": 0,
                                  "stderr": f"Final speech segments after filtering: {int(bool(text))}"})()
        return type("R", (), {"stdout": "", "stderr": "", "returncode": 0})()

    def whisper_inputs(self):
        return [c[-1] for c in self.calls if os.path.basename(c[0]) == "whisper-cli"]


class Clock:
    def __init__(self):
        self.now = 0.0


class FakeCapture:
    def __init__(self, clock):
        self.clock, self.t0, self.stopped = clock, None, False

    def start(self, timeout_s):
        self.t0 = self.clock.now
        return True

    def mark(self):
        return 0 if self.t0 is None else int((self.clock.now - self.t0) * FS)

    def stop(self):
        self.stopped = True

    def array(self):
        n = self.mark()
        t = 1000.0 + np.arange(n) / FS
        z = -1.0 + 1e-3 * np.sin(2 * np.pi * 98.75 * t)
        return np.column_stack([t, np.zeros(n), np.zeros(n), z])


def fake_hw(clock, calls, state=None, on_play=None):
    st = dict(state or {"device": "MacBook Air Speakers", "transport": "Built-in",
                        "volume": 40, "muted": False})

    def play(path):
        calls.append(("play", path))
        if on_play:
            on_play(path)
        clock.now += sf.info(path).duration

    def setv(v):
        calls.append(("set_volume", v))
        st["volume"] = v

    def sleep(sec):
        calls.append(("sleep", sec))
        clock.now += sec

    def capture():
        calls.append(("capture",))
        return FakeCapture(clock)

    hw = tr.Hardware(audio_state=lambda: dict(st), set_volume=setv, play=play,
                     imu_available=lambda: True, capture_factory=capture, sleep=sleep,
                     model=lambda: "Mac16,13")
    return hw, st


def frozen():
    f = np.arange(W.NPERSEG // 2 + 1) * FS / W.NPERSEG
    H = np.full(len(f), 1e-3, dtype=complex)
    return W.FrozenH(f, H, np.full(len(f), 0.6), np.full(len(f), 1e-12), [], [], "cal")


def make_cal(tmp_path, surface=SURFACE, volume=100, peak=0.9, status="complete",
             kind="calibration", sc=True):
    d = tmp_path / "cal"
    d.mkdir()
    json.dump({"label": "calibration", "kind": kind, "status": status, "status_reason": None,
               "run_variables": {"surface": surface, "volume": volume, "peak": peak}},
              open(d / "manifest.json", "w"))
    W.save_frozen_h(frozen(), str(d / "frozen_h.npz"))
    if sc:
        SC.save_frozen_h_sc(frozen(), str(d / "frozen_h_sc.npz"))
    pr = d / "prereg.json"
    pr.write_text('{"untouchable": true}')
    os.chmod(pr, 0)          # any read of prereg.json fails
    return str(d)


@pytest.fixture()
def forbid_prereg_and_gates(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("demo must not call gates, prechecks or prereg functions")
    for mod, name in ((SW, "gate_ok"), (WP, "precheck_ok"), (CF, "cd_precheck_ok"),
                      (CF, "check_fresh"), (CF, "check_no_overlap"),
                      (CF, "write_or_check_prereg"), (CF, "verify_prereg")):
        monkeypatch.setattr(mod, name, boom)


@pytest.fixture()
def env(tmp_path, monkeypatch, forbid_prereg_and_gates):
    monkeypatch.chdir(tmp_path)        # relative cache/ or runs/loopback writes would land here
    cal = make_cal(tmp_path)
    clock, calls = Clock(), []
    hw, st = fake_hw(clock, calls)
    yield {"tmp": tmp_path, "cal": cal, "clock": clock, "calls": calls, "hw": hw, "st": st}
    os.chmod(Path(cal) / "prereg.json", stat.S_IRUSR | stat.S_IWUSR)


def prep(env, **kw):
    return D.preflight(env["cal"], env["hw"], whisper_check=lambda: None, **kw)


def run(env, text=TEXT, silent=False, tools=None, log=None):
    tools = tools or FakeTools()
    lines = [] if log is None else log
    out = D.run_demo(prep(env), text, wpm=170, silent=silent, hw=env["hw"], run=tools,
                     log=lines.append)
    return out, tools, lines


# ---------------------------------------------------------------- constants and text
def test_constants():
    assert D.MAX_WORDS == 20 and S.MAX_WORDS == 12
    assert D.KIND == "demo" and "demo" in RN.KINDS and D.KIND != "real"
    assert D.ROOT == os.path.join("runs", "demo")
    assert D.LABEL == "demo, exploratory, not pre-registered"
    assert D.CAP_MESSAGE == "20-word cap reached."
    assert D.PRIMARY == "z_mageq_sc"
    assert D.FACTOR == 40


def test_check_text_cap_20():
    assert D.check_text("  a  b ") == "a b"
    assert D.check_text(" ".join(["w"] * 20)).count("w") == 20
    with pytest.raises(S.TextRejected, match="limit is 20"):
        D.check_text(" ".join(["w"] * 21))
    with pytest.raises(S.TextRejected):
        D.check_text("   ")


@pytest.mark.parametrize("text", ["-r 500 hello", "--help me", "-o x.aiff hi"])
def test_check_text_refuses_leading_dash(text):
    with pytest.raises(S.TextRejected, match="-"):
        D.check_text(text)


# ---------------------------------------------------------------- live editor
def feed(chars, max_words=20):
    out = io.StringIO()
    it = iter(chars)
    text = D.read_live(lambda: next(it, ""), out.write, max_words)
    return text, out.getvalue()


def test_live_counter_and_enter():
    text, shown = feed("hello world\r")
    assert text == "hello world"
    assert "[1/20]" in shown and "[2/20]" in shown


def test_live_cap_blocks_word_21_and_prints_message_once():
    words = " ".join(f"w{i}" for i in range(25))
    text, shown = feed(words + "\r")
    assert text.split() == [f"w{i}" for i in range(20)]
    assert shown.count(D.CAP_MESSAGE) == 1
    assert "[20/20]" in shown and "[21/20]" not in shown


def test_live_cap_message_when_20th_word_is_finished():
    _, shown = feed(" ".join(["w"] * 20) + " \r")
    assert D.CAP_MESSAGE in shown


def test_live_20th_word_can_be_completed():
    text, _ = feed(" ".join(["w"] * 19) + " harbor\r")
    assert text.split()[-1] == "harbor" and len(text.split()) == 20


def test_live_backspace_reopens_cap():
    s = " ".join(["w"] * 20) + " x"          # cap message on the space; x is blocked
    text, shown = feed(s + "\x7f\x7fq z\r")   # remove space and w20, type q, then z is blocked
    assert text.split() == ["w"] * 19 + ["q"]
    assert shown.count(D.CAP_MESSAGE) == 2


def test_live_backspace_edits():
    text, _ = feed("helx\x7flo\r")
    assert text == "hello"


def test_live_enter_on_empty_is_ignored():
    text, _ = feed("\r  \rhi\r")
    assert text == "hi"


def test_live_ctrl_c_and_eof():
    with pytest.raises(KeyboardInterrupt):
        feed("ab\x03")
    with pytest.raises(EOFError):
        feed("ab")                        # stream ends without Enter
    with pytest.raises(EOFError):
        feed("\x04")


def test_live_escape_sequences_dropped():
    text, _ = feed("ab\x1b[Dc\r")
    assert text == "abc"


def test_live_tab_is_a_space_and_counts_like_check_text():
    text, shown = feed("a\tb  c\r")
    assert D.check_text(text) == "a b c" and "[3/20]" in shown


def test_live_cap_in_a_real_pseudo_terminal():
    """read_sentence on a real pty (cbreak mode): 25 pasted words -> 20 kept, message once."""
    import pty
    import select
    import subprocess
    import sys
    import time
    master, slave = pty.openpty()
    code = ("import sys; from vibrations import demo as D; "
            "t = D.read_sentence(sys.stdin, sys.stdout); print('RESULT=' + repr(t))")
    p = subprocess.Popen([sys.executable, "-c", code], stdin=slave, stdout=slave, stderr=slave,
                         close_fds=True)
    os.close(slave)
    out, sent, deadline = b"", False, time.time() + 60
    try:
        while time.time() < deadline and b"RESULT=" not in out:
            r, _, _ = select.select([master], [], [], 0.2)
            if r:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                out += chunk
            if not sent and b"[0/20]" in out:
                os.write(master, (" ".join(f"w{i}" for i in range(25)) + "\r").encode())
                sent = True
        while time.time() < deadline and not out.rstrip().endswith(b"'"):
            r, _, _ = select.select([master], [], [], 0.2)
            if not r:
                break
            out += os.read(master, 4096)
    finally:
        p.wait(timeout=10)
        os.close(master)
    text = out.decode()
    result = text.split("RESULT=", 1)[1].strip()
    assert result == repr(" ".join(f"w{i}" for i in range(20)))
    assert text.count(D.CAP_MESSAGE) == 1 and "[21/20]" not in text


# ---------------------------------------------------------------- piped input
class NotATTY(io.StringIO):
    def isatty(self):
        return False


def test_piped_line_accepted():
    assert D.read_sentence(NotATTY("one two three\n"), io.StringIO()) == "one two three"


def test_piped_line_over_20_refused():
    with pytest.raises(S.TextRejected, match="limit is 20"):
        D.read_sentence(NotATTY(" ".join(["w"] * 21) + "\n"), io.StringIO())


def test_piped_empty_refused():
    with pytest.raises(S.TextRejected):
        D.read_sentence(NotATTY(""), io.StringIO())


# ---------------------------------------------------------------- preflight (before the prompt)
def test_preflight_reads_calibration(env):
    p = prep(env)
    assert p.surface == SURFACE
    assert p.frozen_sha == W.sha256_file(os.path.join(env["cal"], "frozen_h.npz"))
    assert p.frozen_sc_sha == W.sha256_file(os.path.join(env["cal"], "frozen_h_sc.npz"))
    assert p.audio_state["device"] == "MacBook Air Speakers"
    assert not any(c[0] in ("play", "set_volume", "capture") for c in env["calls"])


def test_preflight_whisper_missing(env):
    from vibrations import transcribe as T

    def missing():
        raise T.WhisperMissing("missing models/ggml-large-v3.bin")
    with pytest.raises(D.DemoRefused, match="ggml-large-v3"):
        D.preflight(env["cal"], env["hw"], whisper_check=missing)


@pytest.mark.parametrize("change", ["no_sc", "status", "kind", "volume", "peak", "no_manifest"])
def test_preflight_refuses_bad_calibration(tmp_path, forbid_prereg_and_gates, change):
    kw = {"no_sc": dict(sc=False), "status": dict(status="incomplete"),
          "kind": dict(kind="real"), "volume": dict(volume=56), "peak": dict(peak=0.5),
          "no_manifest": {}}[change]
    cal = make_cal(tmp_path, **kw)
    if change == "no_manifest":
        os.remove(os.path.join(cal, "manifest.json"))
    hw, _ = fake_hw(Clock(), [])
    try:
        with pytest.raises(D.DemoRefused):
            D.preflight(cal, hw, whisper_check=lambda: None)
    finally:
        os.chmod(Path(cal) / "prereg.json", stat.S_IRUSR | stat.S_IWUSR)


def test_preflight_refuses_missing_dir(tmp_path):
    hw, _ = fake_hw(Clock(), [])
    with pytest.raises(D.DemoRefused):
        D.preflight(str(tmp_path / "nope"), hw, whisper_check=lambda: None)


@pytest.mark.parametrize("state, exc", [
    ({"device": "AirPods", "transport": "Bluetooth", "volume": 40, "muted": False}, tr.WrongOutputDevice),
    ({"device": "MacBook Air Speakers", "transport": "Built-in", "volume": 40, "muted": True}, tr.OutputMuted),
    ({"device": "MacBook Air Speakers", "transport": "Built-in", "volume": None, "muted": False}, tr.VolumeUnreadable),
])
def test_preflight_refuses_speakers_or_volume(tmp_path, forbid_prereg_and_gates, state, exc):
    cal = make_cal(tmp_path)
    calls = []
    hw, _ = fake_hw(Clock(), calls, state=state)
    try:
        with pytest.raises(exc):
            D.preflight(cal, hw, whisper_check=lambda: None)
    finally:
        os.chmod(Path(cal) / "prereg.json", stat.S_IRUSR | stat.S_IWUSR)
    assert not any(c[0] in ("play", "set_volume") for c in calls)


def test_preflight_refuses_missing_sensor(env):
    env["hw"].imu_available = lambda: False
    with pytest.raises(tr.SensorMissing):
        prep(env)


def test_consent_lines_show_surface_and_warning(env):
    text = "\n".join(D.consent_lines(prep(env), silent=False))
    assert SURFACE in text and "untouched" in text and "Enter" in text
    assert D.LABEL in text and "--silent" in text


# ---------------------------------------------------------------- run_demo
def test_run_demo_writes_only_demo_folder(env):
    out, tools, _ = run(env)
    rd = Path(out["run_dir"])
    assert rd.resolve().parent == (env["tmp"] / "runs" / "demo").resolve()
    for f in ("source.wav", "slowed.wav", "played.wav", "sensor.csv", "manifest.json",
              "transcript.txt"):
        assert (rd / f).exists(), f
    recon = sorted(p.name for p in (rd / "recon").iterdir())
    assert "demo_z_mageq_sc.wav" in recon and all(n.startswith("demo_") for n in recon)
    assert not (env["tmp"] / "cache").exists()
    assert not (env["tmp"] / "runs" / "loopback").exists()


def test_manifest_contents(env):
    out, _, _ = run(env)
    rd = out["run_dir"]
    m = RN.read_manifest(rd)
    assert m["kind"] == "demo" and m["status"] == RN.STATUS_COMPLETE
    assert m["data_label"] == D.LABEL
    assert m["text"] == TEXT and m["factor"] == 40 and m["wpm"] == 170
    for k in ("source", "slowed", "played"):
        e = m["wavs"][k]
        assert e["sha256"] == S.sha256_file(os.path.join(rd, e["path"]))
    cal = m["calibration"]
    assert cal["surface"] == SURFACE and cal["dir"] == env["cal"]
    assert cal["frozen_h_sha256"] == W.sha256_file(os.path.join(env["cal"], "frozen_h.npz"))
    assert cal["frozen_h_sc_sha256"] == W.sha256_file(os.path.join(env["cal"], "frozen_h_sc.npz"))
    assert m["transcript"]["text"] == TEXT and m["transcript"]["vad"] is True
    assert m["wer"]["own_norm"] == 0.0 and m["wer"]["own_raw"] == 0.0
    assert m["primary"] == "z_mageq_sc" and m["microphone"] == "not used"
    assert m["shift_params"] == S.ShiftParams().record()
    assert m["silent_control"] is None
    assert m["audio_used"]["volume"] == 100


def test_transcript_txt_is_labelled_and_raw(env):
    tools = FakeTools({"demo": "  Copper kites, drift!  ", "silent": ""})
    out, _, _ = run(env, tools=tools)
    lines = (Path(out["run_dir"]) / "transcript.txt").read_text().splitlines()
    assert D.LABEL in lines[0]
    assert lines[-1] == "Copper kites, drift!"     # whisper output, only outer whitespace removed


def test_played_audio_is_40x_and_same_shift(env):
    out, _, _ = run(env)
    rd = Path(out["run_dir"])
    src, slo, pla = (sf.info(str(rd / f)) for f in ("source.wav", "slowed.wav", "played.wav"))
    assert src.samplerate == slo.samplerate == pla.samplerate == 16000
    assert slo.frames == 40 * src.frames and pla.frames == slo.frames
    x, _ = sf.read(str(rd / "slowed.wav"))
    p = S.ShiftParams()
    lo, hi = p.slowed_band()
    ref = S.make_played(x, p.s_hz(), lo, hi)
    y, _ = sf.read(str(rd / "played.wav"))
    assert np.allclose(y, ref.astype(np.float32), atol=1e-6)


def test_capture_sequence_volume_baseline_tail_not_shortened(env):
    out, _, _ = run(env)
    calls = env["calls"]
    kinds = [c[0] for c in calls]
    assert kinds.count("play") == 1 and kinds.count("capture") == 1
    assert ("set_volume", 100) in calls and calls[-1] == ("set_volume", 40)   # restored
    sleeps = [c[1] for c in calls if c[0] == "sleep"]
    assert sleeps.count(1.0) == 3            # 3 s hands-off countdown, as controlled._one_run
    assert 5.0 in sleeps and 3.0 in sleeps   # baseline and tail
    play_i = kinds.index("play")
    assert ("sleep", 5.0) in calls[:play_i] and ("sleep", 3.0) in calls[play_i:]
    assert calls[play_i][1] == os.path.join(out["run_dir"], "played.wav")
    m = RN.read_manifest(out["run_dir"])
    assert m["sensor"]["marks"]["play_end"] > m["sensor"]["marks"]["play_start"] > 0


def test_whisper_reads_only_recon_files_with_vad(env):
    out, tools, _ = run(env)
    ins = tools.whisper_inputs()
    assert ins == [os.path.join(out["run_dir"], "recon", "demo_z_mageq_sc.wav")]
    wc = [c for c in tools.calls if os.path.basename(c[0]) == "whisper-cli"][0]
    assert "--vad" in wc


def test_silent_off_by_default(env):
    out, _, lines = run(env)
    assert out["silent"] is None
    assert not (Path(out["run_dir"]) / "silent").exists()
    assert any("[5/5]" in l for l in lines) and not any("/8]" in l for l in lines)


def test_silent_on_adds_a_no_play_capture(env):
    out, tools, lines = run(env, silent=True)
    kinds = [c[0] for c in env["calls"]]
    assert kinds.count("capture") == 2 and kinds.count("play") == 1
    sd = Path(out["run_dir"]) / "silent"
    m = RN.read_manifest(str(sd))
    assert m["kind"] == "demo" and m["data_label"] == D.LABEL and m["played"] is False
    assert (sd / "sensor.csv").exists() and (sd / "recon" / "silent_z_mageq_sc.wav").exists()
    played_s = sf.info(os.path.join(out["run_dir"], "played.wav")).duration
    assert ("sleep", played_s) in env["calls"]     # waits the played length, no play call
    main = RN.read_manifest(out["run_dir"])
    assert main["silent_control"]["words"] == 0 and main["silent_control"]["transcript"] == ""
    assert any("[8/8]" in l for l in lines)
    assert os.path.join(str(sd), "recon", "silent_z_mageq_sc.wav") in tools.whisper_inputs()


def test_estimate_printed_and_formula(env):
    _, _, lines = run(env)
    assert any("Estimated total" in l for l in lines)
    one = D.estimate_total_s(292.0, silent=False)
    assert one == pytest.approx(D.FIXED_PER_CAPTURE_S + 292.0 + D.RECON_EST_S + D.TRANSCRIBE_EST_S)
    assert D.estimate_total_s(292.0, silent=True) == pytest.approx(2 * one)


def test_progress_line_per_stage(env):
    _, _, lines = run(env)
    for i in range(1, 6):
        assert any(l.startswith(f"[{i}/5]") for l in lines), i
    assert any("baseline 5 s" in l for l in lines) and any("tail 3 s" in l for l in lines)
    assert any("playing" in l for l in lines)


def test_labels_everywhere(env):
    out, _, lines = run(env)
    assert any(D.LABEL in l for l in lines)
    assert out["label"] == D.LABEL


def test_rechecks_speakers_before_play(env):
    p = prep(env)
    env["st"]["muted"] = True                 # changed after the prompt
    with pytest.raises(tr.OutputMuted):
        D.run_demo(p, TEXT, hw=env["hw"], run=FakeTools(), log=lambda s: None)
    assert not any(c[0] in ("play", "capture") for c in env["calls"])


def test_ctrl_c_during_play_restores_volume_and_saves(tmp_path, monkeypatch, forbid_prereg_and_gates):
    monkeypatch.chdir(tmp_path)
    cal = make_cal(tmp_path)
    clock, calls = Clock(), []

    def interrupt(path):
        clock.now += 2.0
        raise KeyboardInterrupt
    hw, _ = fake_hw(clock, calls, on_play=interrupt)
    try:
        p = D.preflight(cal, hw, whisper_check=lambda: None)
        with pytest.raises(KeyboardInterrupt):
            D.run_demo(p, TEXT, hw=hw, run=FakeTools(), log=lambda s: None)
    finally:
        os.chmod(Path(cal) / "prereg.json", stat.S_IRUSR | stat.S_IWUSR)
    assert calls[-1] == ("set_volume", 40)
    (rd,) = list((tmp_path / "runs" / "demo").iterdir())
    m = RN.read_manifest(str(rd))
    assert m["status"] == RN.STATUS_INCOMPLETE and (rd / "sensor.csv").exists()


def test_changed_h_file_refuses_reconstruction(tmp_path, monkeypatch, forbid_prereg_and_gates):
    monkeypatch.chdir(tmp_path)
    cal = make_cal(tmp_path)
    clock, calls = Clock(), []

    def tamper(path):
        p = os.path.join(cal, "frozen_h_sc.npz")
        os.remove(p)
        fh = frozen()
        W.save_frozen_h(W.FrozenH(fh.f, fh.H * 2, fh.C, fh.Pnn_silent, [], [], "x"), p)
    hw, _ = fake_hw(clock, calls, on_play=tamper)
    tools = FakeTools()
    try:
        p = D.preflight(cal, hw, whisper_check=lambda: None)
        with pytest.raises(D.DemoRefused, match="frozen_h_sc"):
            D.run_demo(p, TEXT, hw=hw, run=tools, log=lambda s: None)
    finally:
        os.chmod(Path(cal) / "prereg.json", stat.S_IRUSR | stat.S_IWUSR)
    assert tools.whisper_inputs() == []


def test_demo_runs_never_count_as_previous_real_run(env, tmp_path):
    out, _, _ = run(env)
    root = tmp_path / "runs" / "demo"
    slice_root = tmp_path / "slice"
    slice_root.mkdir()
    path, _, _ = RN.previous_real_run(str(root), str(slice_root))
    assert path == str(slice_root)


def test_over_long_text_refused_before_any_audio(env):
    tools = FakeTools()
    with pytest.raises(S.TextRejected):
        D.run_demo(prep(env), " ".join(["w"] * 21), hw=env["hw"], run=tools, log=lambda s: None)
    assert tools.calls == [] and not (env["tmp"] / "runs" / "demo").exists()


# ---------------------------------------------------------------- dry run
def test_dry_run_lines_play_nothing(env):
    lines = D.dry_run_lines(env["cal"], TEXT, 170, silent=True,
                            audio_state=lambda: dict(env["st"]), whisper_check=lambda: None)
    text = "\n".join(lines)
    assert "DRY RUN" in text and SURFACE in text and D.LABEL in text
    assert "silent control: on" in text and "estimate" in text.lower()
    assert env["calls"] == []


# ---------------------------------------------------------------- no microphone
def test_demo_module_has_no_audio_input():
    hits = [h for h in scan(REPO, ("src/vibrations/forbidden_inputs.py",))
            if h[0] in ("src/vibrations/demo.py", "scripts/loopback.py")]
    assert hits == []
    assert (REPO / "src/vibrations/demo.py").exists()


# ---------------------------------------------------------------- CLI
class Recorder:
    def __init__(self, ret=None, exc=None):
        self.calls, self.ret, self.exc = [], ret, exc

    def __call__(self, *a, **k):
        self.calls.append((a, k))
        if self.exc:
            raise self.exc
        return self.ret


class ExplodingStdin:
    def isatty(self):
        return False

    def readline(self):
        raise AssertionError("stdin must not be read")

    read = readline


def args(**kw):
    base = dict(text=None, calibration_dir="cal", wpm=170, silent=False, dry_run=False)
    base.update(kw)
    return Namespace(**base)


def test_cli_parses_demo(monkeypatch):
    cli = load_cli()
    rec = Recorder(ret=0)
    monkeypatch.setattr(cli, "cmd_demo", rec)
    monkeypatch.setattr("sys.argv", ["loopback.py", "demo", "--text", "hi there",
                                     "--calibration-dir", "c", "--silent", "--dry-run"])
    assert cli.main() == 0
    a = rec.calls[0][0][0]
    assert (a.text, a.calibration_dir, a.wpm, a.silent, a.dry_run) == ("hi there", "c", 170, True, True)
    monkeypatch.setattr("sys.argv", ["loopback.py", "demo", "--calibration-dir", "c"])
    cli.main()
    a = rec.calls[1][0][0]
    assert a.text is None and a.silent is False and a.dry_run is False


def test_cli_over_long_text_exits_2_before_hardware(monkeypatch, capsys):
    cli = load_cli()
    hw = Recorder(exc=AssertionError("no Hardware"))
    monkeypatch.setattr(cli.tr, "Hardware", hw)
    rc = cli.cmd_demo(args(text=" ".join(["w"] * 21)), stdin=ExplodingStdin())
    assert rc == 2 and hw.calls == [] and "limit is 20" in capsys.readouterr().err


def test_cli_checks_fail_before_prompt(monkeypatch, capsys):
    cli = load_cli()
    monkeypatch.setattr(cli.tr, "Hardware", lambda: "hw")
    monkeypatch.setattr(cli.D, "preflight", Recorder(exc=D.DemoRefused("no frozen_h_sc.npz")))
    run_rec = Recorder()
    monkeypatch.setattr(cli.D, "run_demo", run_rec)
    rc = cli.cmd_demo(args(), stdin=ExplodingStdin())
    assert rc == 3 and run_rec.calls == [] and "frozen_h_sc" in capsys.readouterr().err


def test_cli_piped_over_long_refused(monkeypatch, capsys):
    cli = load_cli()
    order = []
    monkeypatch.setattr(cli.tr, "Hardware", lambda: "hw")
    monkeypatch.setattr(cli.D, "preflight", lambda *a, **k: order.append("preflight") or "prep")
    monkeypatch.setattr(cli.D, "consent_lines", lambda *a, **k: ["surface: x"])
    run_rec = Recorder()
    monkeypatch.setattr(cli.D, "run_demo", run_rec)
    rc = cli.cmd_demo(args(), stdin=NotATTY(" ".join(["w"] * 21) + "\n"))
    assert rc == 2 and run_rec.calls == [] and order == ["preflight"]


def test_cli_checks_then_prompt_then_run(monkeypatch, capsys):
    cli = load_cli()
    order = []
    monkeypatch.setattr(cli.tr, "Hardware", lambda: "hw")
    monkeypatch.setattr(cli.D, "preflight", lambda *a, **k: order.append("preflight") or "prep")
    monkeypatch.setattr(cli.D, "consent_lines", lambda *a, **k: order.append("consent") or ["x"])

    def fake_read(stdin, out, max_words=20):
        order.append("read")
        return "hello there"
    monkeypatch.setattr(cli.D, "read_sentence", fake_read)

    def fake_run(p, text, wpm, silent, hw, **k):
        order.append(("run", p, text, wpm, silent, hw))
        return {"run_dir": "runs/demo/x", "transcript": "hello there",
                "wer": {"own_raw": 0.0, "own_norm": 0.0}, "silent": None, "label": D.LABEL}
    monkeypatch.setattr(cli.D, "run_demo", fake_run)
    rc = cli.cmd_demo(args(), stdin=NotATTY(""))
    assert rc == 0
    assert order == ["preflight", "consent", "read", ("run", "prep", "hello there", 170, False, "hw")]
    out = capsys.readouterr().out
    assert "hello there" in out and D.LABEL in out


def test_cli_with_text_waits_for_enter(monkeypatch, capsys):
    cli = load_cli()
    monkeypatch.setattr(cli.tr, "Hardware", lambda: "hw")
    monkeypatch.setattr(cli.D, "preflight", lambda *a, **k: "prep")
    monkeypatch.setattr(cli.D, "consent_lines", lambda *a, **k: ["x"])
    run_rec = Recorder(ret={"run_dir": "d", "transcript": "", "wer": {"own_raw": 1.0, "own_norm": 1.0},
                            "silent": None, "label": D.LABEL})
    monkeypatch.setattr(cli.D, "run_demo", run_rec)
    rc = cli.cmd_demo(args(text="hello there"), stdin=NotATTY(""))     # no Enter: EOF
    assert rc == 1 and run_rec.calls == []
    rc = cli.cmd_demo(args(text="hello there"), stdin=NotATTY("\n"))
    assert rc == 0 and run_rec.calls[0][0][1] == "hello there"


def test_cli_dry_run_builds_no_hardware(monkeypatch, capsys):
    cli = load_cli()
    hw = Recorder(exc=AssertionError("no Hardware"))
    monkeypatch.setattr(cli.tr, "Hardware", hw)
    monkeypatch.setattr(cli.D, "dry_run_lines", lambda *a, **k: ["DRY RUN: plan"])
    rc = cli.cmd_demo(args(dry_run=True, text="hi"), stdin=ExplodingStdin())
    assert rc == 0 and hw.calls == [] and "DRY RUN" in capsys.readouterr().out


# LIVE-DISPLAY BEGIN (tests for the opt-in --live display; post-hoc and exploratory)
import re as _re
import time as _time
from collections import namedtuple as _namedtuple

_TS = _namedtuple("_TS", ["t", "x", "y", "z"])
_ANSI = _re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_PLAYING_TIME = _re.compile(r"\(ends about \d{2}:\d{2}:\d{2}\)")


def _wait_for(cond, timeout=10.0, step=0.005):
    """Poll until cond() is true. True on success, False after the deadline. No fixed sleeps."""
    end = _time.monotonic() + timeout
    while _time.monotonic() < end:
        if cond():
            return True
        _time.sleep(step)
    return bool(cond())


@pytest.fixture()
def cols100(monkeypatch):
    """Pin the terminal width the display reads (shutil.get_terminal_size honours COLUMNS)."""
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setenv("LINES", "40")


def _samples(n, fs=805.0, t0=1000.0):
    t = t0 + np.arange(n) / fs
    return [_TS(float(a), -0.02, -0.03, -1.0 + 1e-3 * np.sin(2 * np.pi * 100 * a)) for a in t]


class _ListCap:
    def __init__(self, rows):
        self.samples = rows


class _SampledCapture(FakeCapture):
    """FakeCapture that also exposes `samples` like tone_response.Capture."""
    @property
    def samples(self):
        a = self.array()
        return [_TS(*r) for r in a.tolist()]


class _SpyView:
    def __init__(self, calls, cap, played_s, view):
        self.calls, self.cap, self.played_s, self.view = calls, cap, played_s, view
        self.frame_ms, self.error = [], None

    def start(self):
        self.calls.append(("view", "start"))

    def go(self):
        self.calls.append(("view", "go"))

    def stop(self):
        self.calls.append(("view", "stop"))


def _norm(calls):
    return [(c[0], os.path.basename(c[1])) if c[0] == "play" else c for c in calls]


def _mask_lines(lines):
    """Drop the run-folder line and mask the wall-clock end time. Returns (lines, masked count)."""
    out, n = [], 0
    for l in lines:
        if "run folder" in l:
            continue
        m, k = _PLAYING_TIME.subn("(ends about HH:MM:SS)", l)
        out.append(m)
        n += k
    return out, n


def _run_fresh(env, live=None, silent=False, on_play=None, sampled=False):
    clock, calls = Clock(), []
    hw, _ = fake_hw(clock, calls, on_play=on_play)
    if sampled:
        hw.capture_factory = lambda: (calls.append(("capture",)), _SampledCapture(clock))[1]
    lines = []
    kw = {} if live is None else {"live": live}
    out = D.run_demo(prep(env), TEXT, wpm=170, silent=silent, hw=hw, run=FakeTools(),
                     log=lines.append, **kw)
    return out, calls, lines


def test_livedisplay_trace_glyphs():
    assert D.live_trace(list(range(8)), 8) == ("▁▂▃▄▅▆▇█", 7.0)
    assert D.live_trace([2.0] * 5, 5) == ("▁▁▁▁▁", 0.0)
    assert D.live_trace([], 10) == ("", 0.0)
    trace, rng = D.live_trace(np.arange(1000.0), 50)
    assert len(trace) == 50 and trace[0] == "▁" and trace[-1] == "█" and rng > 0


def test_livedisplay_mask_hides_only_the_clock_time():
    a, na = _mask_lines(["x", "[demo] run folder runs/demo/1", "  playing 10 s at 40x (ends about 22:16:20)"])
    b, nb = _mask_lines(["x", "[demo] run folder runs/demo/2", "  playing 10 s at 40x (ends about 22:16:21)"])
    assert na == nb == 1 and a == b == ["x", "  playing 10 s at 40x (ends about HH:MM:SS)"]
    c, _ = _mask_lines(["x", "  playing 11 s at 40x (ends about 22:16:21)"])     # a real difference
    assert c != a
    d, nd = _mask_lines(["x", "  playing 10 s at 40x (ends soon)"])                # format change: not masked
    assert nd == 0 and d != a


def test_livedisplay_off_never_builds_a_view(env, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("LiveView must not be built without --live")
    monkeypatch.setattr(D, "LiveView", boom)
    out, calls, lines = _run_fresh(env)
    assert "live" not in out
    assert not any("\x1b" in l for l in lines)
    out2, calls2, lines2 = _run_fresh(env, live=None)
    assert _norm(calls) == _norm(calls2)
    a, na = _mask_lines(lines)
    b, nb = _mask_lines(lines2)
    assert na == nb == 1            # exactly one wall-clock time was masked in each list
    assert a == b


def test_livedisplay_on_same_calls_marks_csv_and_manifest_keys(env, monkeypatch):
    off, calls_off, _ = _run_fresh(env)
    views = []
    monkeypatch.setattr(D, "LiveView",
                        lambda c, p, view="raw": views.append(_SpyView([], c, p, view)) or views[-1])
    on, calls_on, _ = _run_fresh(env, live="raw")
    assert _norm(calls_off) == _norm(calls_on)                 # same hardware calls, same order
    m_off, m_on = RN.read_manifest(off["run_dir"]), RN.read_manifest(on["run_dir"])
    assert set(m_off) == set(m_on)                             # no manifest field added
    assert m_off["sensor"]["marks"] == m_on["sensor"]["marks"]
    assert m_off["sensor"]["n"] == m_on["sensor"]["n"]
    assert m_off["lag"] == m_on["lag"]
    assert (Path(off["run_dir"]) / "sensor.csv").read_bytes() == \
        (Path(on["run_dir"]) / "sensor.csv").read_bytes()
    assert len(views) == 1 and on["live"]["n"] == m_on["sensor"]["n"]


def test_livedisplay_runs_only_between_play_start_and_play_end(env, monkeypatch):
    calls_ref = {}

    def factory(c, p, view="raw"):
        return _SpyView(calls_ref["calls"], c, p, view)
    monkeypatch.setattr(D, "LiveView", factory)
    clock, calls = Clock(), []
    calls_ref["calls"] = calls
    hw, _ = fake_hw(clock, calls)
    D.run_demo(prep(env), TEXT, hw=hw, run=FakeTools(), log=lambda s: None, live="raw")
    k = calls
    i_cap, i_start = k.index(("capture",)), k.index(("view", "start"))
    i_go, i_stop = k.index(("view", "go")), k.index(("view", "stop"))
    i_play = next(i for i, c in enumerate(k) if c[0] == "play")
    assert i_cap < i_start < i_go < i_play < i_stop
    assert ("sleep", 5.0) in k[i_start:i_go]                   # baseline: view idle
    assert ("sleep", 3.0) in k[i_stop:]                        # tail: view already stopped
    assert [c for c in k if c[0] == "view"] == [("view", "start"), ("view", "go"), ("view", "stop")]


def test_livedisplay_not_used_for_silent_capture(env, monkeypatch):
    views = []
    monkeypatch.setattr(D, "LiveView",
                        lambda c, p, view="raw": views.append(_SpyView([], c, p, view)) or views[-1])
    _run_fresh(env, live="raw", silent=True)
    assert len(views) == 1                                      # speech capture only


def test_livedisplay_stopped_on_exception_during_play(env, monkeypatch):
    calls_ref = {}
    monkeypatch.setattr(D, "LiveView", lambda c, p, view="raw": _SpyView(calls_ref["calls"], c, p, view))
    clock, calls = Clock(), []
    calls_ref["calls"] = calls

    def interrupt(path):
        raise KeyboardInterrupt
    hw, _ = fake_hw(clock, calls, on_play=interrupt)
    with pytest.raises(KeyboardInterrupt):
        D.run_demo(prep(env), TEXT, hw=hw, run=FakeTools(), log=lambda s: None, live="raw")
    assert ("view", "stop") in calls and calls[-1] == ("set_volume", 40)


def test_livedisplay_real_view_draws_during_play_and_clears(env, capsys, cols100, monkeypatch):
    views, waited = [], []
    real = D.LiveView
    monkeypatch.setattr(D, "LiveView",
                        lambda c, p, view="raw": views.append(real(c, p, view=view)) or views[-1])

    def hold(path):                      # runs while the fake afplay "plays": wait for a real frame
        waited.append(_wait_for(lambda: bool(views) and views[0]._drawn > 0))
    out, calls, _ = _run_fresh(env, live="raw", on_play=hold, sampled=True)
    assert waited == [True]
    text = capsys.readouterr().out
    assert "elapsed" in text and "autoscaled" in text
    for ax, code in (("X", "31"), ("Y", "32"), ("Z", "36")):
        assert f"\x1b[{code}m{ax}\x1b[0m" in text
    assert "\x1b[4A\r\x1b[J" in text                            # lines cleared at stop
    assert out["live"]["frames"] >= 1 and out["live"]["error"] is None
    off, _, _ = _run_fresh(env, sampled=True)
    assert (Path(off["run_dir"]) / "sensor.csv").read_bytes() == \
        (Path(out["run_dir"]) / "sensor.csv").read_bytes()
    assert RN.read_manifest(off["run_dir"])["sensor"]["marks"] == \
        RN.read_manifest(out["run_dir"])["sensor"]["marks"]


def test_livedisplay_nothing_drawn_before_go_and_clock_clamped(cols100):
    buf = io.StringIO()
    v = D.LiveView(_ListCap(_samples(4025)), 152.0, out=buf, hz=50)
    v.start()
    assert _wait_for(v._th.is_alive)
    assert buf.getvalue() == "" and v._drawn == 0 and v.frame_ms == []     # idle until go()
    v.go()
    assert _wait_for(lambda: v._drawn > 0)                      # drawing starts only after go()
    v.stop()
    assert not v._th.is_alive() and buf.getvalue().endswith("\x1b[4A\r\x1b[J")
    buf2 = io.StringIO()
    v2 = D.LiveView(_ListCap(_samples(4025)), 152.0, out=buf2)
    v2._t0 = _time.monotonic() - 1000.0                        # far past the end of the file
    v2._draw()
    assert "elapsed 2:32 / total 2:32 (152 s / 152 s)" in buf2.getvalue()


def test_livedisplay_labels_without_color_and_band_tag(cols100):
    buf = io.StringIO()
    v = D.LiveView(_ListCap(_samples(4025)), 30.0, out=buf, color=False, view="band")
    v._t0 = _time.monotonic()
    v._draw()
    s = buf.getvalue()
    assert "\x1b[3" not in s
    lines = [l.replace("\x1b[K", "") for l in s.splitlines()]
    assert [l[:2] for l in lines[1:4]] == ["X ", "Y ", "Z "]
    assert "FILTERED 81.25-148.75 Hz |x|" in lines[0] and "g raw" in lines[3]


@pytest.mark.parametrize("view", ["raw", "band"])
@pytest.mark.parametrize("color", [True, False])
@pytest.mark.parametrize("cols", [40, 80, 100])
def test_livedisplay_lines_never_exceed_terminal_width(monkeypatch, cols, color, view):
    """Header and axis lines stay within cols - 1 visible characters (no wrap, so the cursor-up
    count stays right). Worst case: clock clamped at 152 s and a large value range."""
    monkeypatch.setenv("COLUMNS", str(cols))
    monkeypatch.setenv("LINES", "40")
    t = 1000.0 + np.arange(4025) / 805.0
    rows = [_TS(float(a), 0.2 * np.sin(2 * np.pi * 3 * a), -0.03 + 0.1 * np.sin(2 * np.pi * 100 * a),
                -1.0 + 0.1 * np.sin(2 * np.pi * 100 * a)) for a in t]
    buf = io.StringIO()
    v = D.LiveView(_ListCap(rows), 152.0, view=view, out=buf, color=color)
    v._t0 = _time.monotonic() - 1000.0
    v._draw()
    v._draw()                                                   # second frame: redraw path
    text = buf.getvalue()
    assert ("\x1b[3" in text) == color and text.count("\x1b[4A\r") == 1 and v._drawn == 4
    frames = _ANSI.sub("", text).replace("\r", "").split("\n")[:-1]     # \r is a cursor move, not visible
    assert len(frames) == 8                                     # two frames of four lines
    for l in frames:
        assert len(l) <= cols - 1, (cols, len(l), l)
    for first in (0, 4):
        header, axes = frames[first], frames[first + 1:first + 4]
        assert [l[:2] for l in axes] == ["X ", "Y ", "Z "]
        if cols >= 80:
            assert "elapsed 2:32 / total 2:32 (152 s / 152 s)" in header
            assert ("FILTERED 81.25-148.75 Hz" in header) == (view == "band")
            assert ("raw, autoscaled" in header) == (view == "raw")
            assert all("g raw" in l and "range" in l and l.endswith(" mg") for l in axes)


def test_livedisplay_never_modifies_samples(cols100):
    rows = _samples(5000)
    before = list(rows)
    cap = _ListCap(rows)
    v = D.LiveView(cap, 10.0, out=io.StringIO(), hz=100)
    v.start()
    v.go()
    assert _wait_for(lambda: len(v.frame_ms) >= 2)
    v.stop()
    assert cap.samples is rows and rows == before and v.error is None


def test_livedisplay_first_error_stops_display_only():
    class Bad:
        @property
        def samples(self):
            raise RuntimeError("boom")
    v = D.LiveView(Bad(), 10.0, out=io.StringIO(), hz=100)
    v.start()
    v.go()
    assert _wait_for(lambda: not v._th.is_alive())
    assert v.error == "RuntimeError: boom"
    v.stop()                                                     # does not raise


def test_livedisplay_no_samples_attribute_draws_nothing():
    buf = io.StringIO()
    v = D.LiveView(object(), 10.0, out=buf, hz=100)
    v.start()
    v.go()
    assert _wait_for(lambda: len(v.frame_ms) >= 2)               # the loop ran; nothing to draw
    v.stop()
    assert buf.getvalue() == "" and v.error is None


def test_livedisplay_stop_write_error_does_not_raise():
    class BadOut:
        def write(self, s):
            raise OSError("closed")

        def flush(self):
            pass
    v = D.LiveView(_ListCap(_samples(1000)), 10.0, out=BadOut(), hz=100)
    v._drawn = 4
    v.stop()
    assert v.error == "OSError: closed"


def test_livedisplay_cli_flags_and_help(monkeypatch, capsys):
    cli = load_cli()
    rec = Recorder(ret=0)
    monkeypatch.setattr(cli, "cmd_demo", rec)
    monkeypatch.setattr("sys.argv", ["loopback.py", "demo", "--calibration-dir", "c"])
    cli.main()
    a = rec.calls[0][0][0]
    assert a.live is False and a.live_view == "raw"
    monkeypatch.setattr("sys.argv", ["loopback.py", "demo", "--calibration-dir", "c", "--live",
                                     "--live-view", "band"])
    cli.main()
    a = rec.calls[1][0][0]
    assert a.live is True and a.live_view == "band"


def test_livedisplay_help_says_post_hoc_and_exploratory(monkeypatch, capsys):
    cli = load_cli()
    monkeypatch.setattr("sys.argv", ["loopback.py", "demo", "--help"])
    with pytest.raises(SystemExit):
        cli.main()
    assert "post-hoc and exploratory" in " ".join(capsys.readouterr().out.split())


def _cli_live(monkeypatch, tty, ret=None, **akw):
    cli = load_cli()
    seen = {}
    monkeypatch.setattr(cli.tr, "Hardware", lambda: "hw")
    monkeypatch.setattr(cli.D, "preflight", lambda *a, **k: "prep")
    monkeypatch.setattr(cli.D, "consent_lines", lambda *a, **k: ["x"])

    def fake_run(p, text, wpm, silent, hw, **k):
        seen.update(k)
        return ret or {"run_dir": "d", "transcript": "hi there", "silent": None, "label": D.LABEL,
                       "wer": {"own_raw": 0.0, "own_norm": 0.0}}
    monkeypatch.setattr(cli.D, "run_demo", fake_run)
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: tty, raising=False)
    rc = cli.cmd_demo(args(text="hi there", **akw), stdin=NotATTY("\n"))
    return rc, seen


def test_livedisplay_cli_off_passes_none(monkeypatch, capsys):
    rc, seen = _cli_live(monkeypatch, tty=True)
    assert rc == 0 and seen == {"live": None}
    out = capsys.readouterr().out
    assert "sensor (speech capture)" not in out and "live display" not in out


def test_livedisplay_cli_on_in_terminal(monkeypatch, capsys):
    rc, seen = _cli_live(monkeypatch, tty=True, live=True, live_view="band")
    assert rc == 0 and seen == {"live": "band"}


def test_livedisplay_cli_on_but_not_a_terminal(monkeypatch, capsys):
    rc, seen = _cli_live(monkeypatch, tty=False, live=True, live_view="raw")
    assert rc == 0 and seen == {"live": None}
    assert "live display off: stdout is not a terminal" in capsys.readouterr().err


def test_livedisplay_cli_prints_final_raw_values(monkeypatch, capsys):
    ret = {"run_dir": "d", "transcript": "hi there", "silent": None, "label": D.LABEL,
           "wer": {"own_raw": 0.0, "own_norm": 0.0},
           "live": {"n": 1234, "duration_s": 1.5, "first": [[1.0, -0.02, -0.03, -1.0]] * 3,
                    "last": [[2.0, -0.02, -0.03, -1.0]] * 3, "frames": 7, "frame_ms_max": 3.2,
                    "error": None}}
    rc, _ = _cli_live(monkeypatch, tty=True, ret=ret, live=True, live_view="raw")
    out = capsys.readouterr().out
    assert rc == 0 and "sensor (speech capture): 1234 samples, 1.50 s" in out
    assert out.count("  first  t_s") == 3 and out.count("  last   t_s") == 3
    assert "live display: 7 frames, max 3.2 ms per frame" in out
# LIVE-DISPLAY END
