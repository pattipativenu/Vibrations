"""No-microphone scan (Requirements 2.1-2.5)."""
from pathlib import Path

import pytest

from vibrations.forbidden_inputs import FORBIDDEN_PATTERNS, scan

REPO = Path(__file__).resolve().parents[1]
SCAN_EXCLUDE = ("src/vibrations/forbidden_inputs.py",)

# Lines that must be flagged, built so this test file holds no literal API call.
BAD_LINES = {
    "sounddevice": "import " + "sounddevice as sd",
    "pyaudio": "from " + "pyaudio import PyAudio",
    "AVCaptureDevice": "dev = " + "AVCaptureDevice" + ".default()",
    "AVAudioRecorder": "r = " + "AVAudioRecorder" + "()",
    "AVAudioEngine.inputNode": "n = engine." + "inputNode",
    "AudioQueueNewInput": "AudioQueue" + "NewInput(fmt)",
    "ffmpeg avfoundation input": 'cmd = "ffmpeg -f ' + 'avfoundation -i :0"',
    "sox default input": 'subprocess.run(["sox", ' + '"-d", "out.wav"])',
    "rec command": 'subprocess.run([' + '"rec", "out.wav"])',
}

ALLOWED_LINES = [
    'subprocess.run(["afplay", path], check=True)',
    "recorded = True  # bare word 'rec' and 'record' are fine",
    "x = precondition_check()",
    "import soundfile as sf",
]


def test_repository_has_no_forbidden_inputs():
    assert scan(REPO, SCAN_EXCLUDE) == []


def test_definition_file_is_the_only_exclusion():
    hits = scan(REPO, ())
    assert hits, "definition file should match its own patterns when not excluded"
    assert {h[0] for h in hits} == set(SCAN_EXCLUDE)


def test_bad_lines_cover_every_pattern():
    assert set(BAD_LINES) == set(FORBIDDEN_PATTERNS)


@pytest.mark.parametrize("subdir", ["src/vibrations", "scripts"])
@pytest.mark.parametrize("name", sorted(BAD_LINES))
def test_forbidden_name_in_other_file_is_flagged(tmp_path, subdir, name):
    d = tmp_path / subdir
    d.mkdir(parents=True)
    (d / "other.py").write_text(BAD_LINES[name] + "\n")
    hits = scan(tmp_path, SCAN_EXCLUDE)
    assert (f"{subdir}/other.py", 1, name) in hits


def test_excluded_path_is_skipped_in_tmp_tree(tmp_path):
    d = tmp_path / "src/vibrations"
    d.mkdir(parents=True)
    (d / "forbidden_inputs.py").write_text(BAD_LINES["pyaudio"] + "\n")
    assert scan(tmp_path, SCAN_EXCLUDE) == []


def test_output_only_lines_are_allowed(tmp_path):
    d = tmp_path / "scripts"
    d.mkdir()
    (d / "ok.py").write_text("\n".join(ALLOWED_LINES) + "\n")
    assert scan(tmp_path, SCAN_EXCLUDE) == []
