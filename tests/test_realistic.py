"""Light tests for vibrations.realistic (loopback-pipeline Req 16). No hardware."""
from pathlib import Path

import numpy as np
import pytest

from vibrations import realistic as RC

REPO = Path(__file__).resolve().parents[1]


def test_flat_response_is_near_identity():
    sr = 16000
    t = np.arange(sr) / sr
    x = np.sin(2 * np.pi * 100 * t) + 0.5 * np.sin(2 * np.pi * 130 * t)
    grid = np.array([10.0, 300.0])
    y = RC.shape_by_response(x, sr, grid, np.array([0.0, 0.0]))
    assert np.max(np.abs(y - x)) < 1e-6


def test_shaping_attenuates_off_peak():
    sr = 16000
    t = np.arange(sr) / sr
    x = np.sin(2 * np.pi * 100 * t) + np.sin(2 * np.pi * 150 * t)
    grid = np.array([100.0, 150.0])
    gain = np.array([20.0, 0.0])          # 100 Hz 20 dB above 150 Hz
    y = RC.shape_by_response(x, sr, grid, gain)
    X = np.abs(np.fft.rfft(y))
    f = np.fft.rfftfreq(len(y), 1 / sr)
    a100 = X[np.argmin(np.abs(f - 100))]
    a150 = X[np.argmin(np.abs(f - 150))]
    assert a150 / a100 < 0.2             # 150 Hz attenuated ~20 dB relative to 100 Hz


def test_pinned_amplitude_convention_is_db_over_20():
    """Pinned: a +20 dB (power) response point multiplies that bin's amplitude by 10 (=10^(20/20)),
    not 100 (=10^(20/10)). Self-test confirmed the forward/inverse is exact; this pins /20."""
    sr = 16000
    t = np.arange(sr) / sr
    x = np.sin(2 * np.pi * 100 * t) + np.sin(2 * np.pi * 150 * t)
    grid = np.array([100.0, 150.0])
    gain_db = np.array([20.0, 0.0])          # 100 Hz is +20 dB over 150 Hz
    y = RC.shape_by_response(x, sr, grid, gain_db)
    X0 = np.abs(np.fft.rfft(x))
    X1 = np.abs(np.fft.rfft(y))
    f = np.fft.rfftfreq(len(x), 1 / sr)
    i100, i150 = np.argmin(np.abs(f - 100)), np.argmin(np.abs(f - 150))
    # relative to max (100 Hz), so 100 Hz unchanged and 150 Hz scaled by 10^(-20/20)=0.1
    assert X1[i100] / X0[i100] == pytest.approx(1.0, abs=1e-6)
    assert X1[i150] / X0[i150] == pytest.approx(0.1, rel=1e-3)
    assert X1[i150] / X0[i150] > 0.05        # would be 0.01 if the /10 bug were present


def test_response_note_label():
    assert "10 Hz tone sweep" in RC.RESPONSE_NOTE and "UNVERIFIED against the real path" in RC.RESPONSE_NOTE
    assert "10^(dB/20)" in RC.RESPONSE_NOTE


def test_no_microphone_in_realistic_module():
    from vibrations.forbidden_inputs import scan
    assert not [h for h in scan(REPO, ("src/vibrations/forbidden_inputs.py",))
                if h[0] == "src/vibrations/realistic.py"]
