"""Tests for vibrations.transcribe (loopback-pipeline task 3). Whisper is faked."""
import os

import numpy as np
import pytest
import soundfile as sf
from hypothesis import given, settings
from hypothesis import strategies as st

from vibrations import reconstruct as R
from vibrations import transcribe as T
from vibrations.runs import update_manifest

PARAMS = R.ReconParams(73.75, 50.0, 180.0)


class FakeWhisper:
    def __init__(self, stdout=" The green bicycle.\n", stderr=None):
        self.stdout = stdout
        self.stderr = stderr if stderr is not None else \
            "whisper_vad_segments_from_probs: Final speech segments after filtering: 2\n"
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        return type("R", (), {"stdout": self.stdout, "stderr": self.stderr, "returncode": 0})()


def make_run(tmp_path):
    rd = str(tmp_path / "run")
    cands = {c: 0.5 * np.sin(np.arange(1600) / 10.0) for c in R.CANDIDATES}
    paths = R.write_recon(rd, "A1", cands, PARAMS)
    return rd, paths


def test_listed_recon_is_transcribed_raw(tmp_path):
    rd, paths = make_run(tmp_path)
    w = FakeWhisper(stdout="  the GREEN bicycle,, uh  \n")
    r = T.transcribe(paths["z"], rd, run=w)
    assert r["text"] == "the GREEN bicycle,, uh" and r["vad_segments"] == 2
    assert r["key"] == "A1_z" and r["label"] == "primary-eligible"
    assert w.calls[0] == T.whisper_cmd(paths["z"], True)
    assert "--vad" in w.calls[0] and w.calls[0][-1] == paths["z"]


def test_whisper_flags_match_tech_md():
    cmd = T.whisper_cmd("f.wav")
    assert cmd[cmd.index("-m") + 1].endswith("ggml-large-v3.bin")
    assert cmd[cmd.index("-vm") + 1].endswith("ggml-silero-v5.1.2.bin")
    for a, b in (("-bs", "5"), ("-bo", "5"), ("-l", "en")):
        assert cmd[cmd.index(a) + 1] == b
    assert "-nt" in cmd


def test_vad_off_is_diagnostic(tmp_path):
    rd, paths = make_run(tmp_path)
    w = FakeWhisper()
    r = T.transcribe(paths["z"], rd, vad=False, run=w)
    assert r["label"] == "diagnostic" and r["vad_segments"] is None and "--vad" not in w.calls[0]


def test_missing_vad_line_is_noted(tmp_path):
    rd, paths = make_run(tmp_path)
    r = T.transcribe(paths["z"], rd, run=FakeWhisper(stderr="nothing here"))
    assert r["vad_segments"] is None and "not found" in r["note"]


def test_zero_segments_parsed_as_zero(tmp_path):
    rd, paths = make_run(tmp_path)
    r = T.transcribe(paths["z"], rd, run=FakeWhisper(
        stdout="", stderr="Final speech segments after filtering: 0"))
    assert r["vad_segments"] == 0 and r["text"] == ""


@pytest.mark.parametrize("kind", ["source", "slowed", "played", "unlisted", "outside"])
def test_non_recon_files_rejected_before_whisper(tmp_path, kind):
    rd, paths = make_run(tmp_path)
    if kind == "outside":
        p = str(tmp_path / f"{kind}.wav")
    else:
        p = os.path.join(rd, "recon", f"{kind}.wav")
    sf.write(p, np.zeros(1600, dtype=np.float32), 16000, subtype="FLOAT")
    w = FakeWhisper()
    with pytest.raises(T.ProvenanceError):
        T.transcribe(p, rd, run=w)
    assert w.calls == []


def test_tampered_recon_rejected(tmp_path):
    rd, paths = make_run(tmp_path)
    with open(paths["z"], "r+b") as f:
        f.seek(-4, os.SEEK_END)
        f.write(b"\x00\x00\x00\x3f")
    w = FakeWhisper()
    with pytest.raises(T.ProvenanceError, match="SHA-256"):
        T.transcribe(paths["z"], rd, run=w)
    assert w.calls == []


def test_listed_path_pointing_outside_recon_rejected(tmp_path):
    rd, paths = make_run(tmp_path)
    src = str(tmp_path / "source_A.wav")
    sf.write(src, np.zeros(1600, dtype=np.float32), 16000, subtype="FLOAT")
    from vibrations.source import sha256_file
    update_manifest(rd, recon={"evil": {"path": os.path.relpath(src, rd),
                                        "sha256": sha256_file(src), "candidate": "z"}})
    with pytest.raises(T.ProvenanceError):
        T.transcribe(src, rd, run=FakeWhisper())


# --- Property 6: Provenance. Validates: Requirements 6.1, 6.2 --------------------------
@settings(max_examples=40, deadline=None)
@given(name=st.text(alphabet="abcdefghijklmnopqrstuvwxyz_0123456789", min_size=1, max_size=20),
       where=st.sampled_from(["recon", "run", "elsewhere"]))
def test_p6_any_unlisted_file_is_rejected(tmp_path_factory, name, where):
    tmp = tmp_path_factory.mktemp("p6")
    rd, paths = make_run(tmp)
    base = {"recon": os.path.join(rd, "recon"), "run": rd, "elsewhere": str(tmp)}[where]
    p = os.path.join(base, f"zz_{name}.wav")
    sf.write(p, np.zeros(160, dtype=np.float32), 16000, subtype="FLOAT")
    w = FakeWhisper()
    with pytest.raises(T.ProvenanceError):
        T.transcribe(p, rd, run=w)
    assert w.calls == []
