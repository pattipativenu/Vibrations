# Design Document: phase0-feasibility

## Overview

This spec is diagnostic only. It does three things on this one device (MacBook Air M4, Mac16,13, macOS 26.7.4):

1. A tone test that reports which frequencies in 10-300 Hz visibly reach the accelerometer.
2. A computation of the minimum slowdown factor `F_min = B_speech / W` and a frequency shift `s` from the reported band.
3. A software-only test that a frequency shift and its inverse round-trip on audio. No hardware.

Nothing here decides whether the project continues. The pass/fail test for the whole project is the thin slice with controls (silent control, different-sentence control), which is outside this spec. The tone test only labels frequencies and feeds the F and shift recommendation.

Only 20, 50 and 100 Hz have been measured so far. The rest of 10-300 Hz is UNVERIFIED. Every numeric W, f_lo, f_hi, F_min and s in this document is UNVERIFIED until the tone test produces it. The fixed constant is 40x (`.kiro/steering/tech.md`). Any other F is a recommendation that needs the user's approval before use.

Deadline: Dec 4, 2026, 2:00 PM PT. The scope below is sized for that. Anything not needed for the three items is cut.

Notation: Python signatures (project stack per `tech.md`) with `pascal` pseudocode for algorithms. No microphone anywhere. Playback only through `afplay`.

## 1. Sensor facts

| Fact | Status | Source |
|---|---|---|
| Sample rate 804.9 Hz from timestamps, intervals 1.241-1.244 ms | VERIFIED | `docs/phase0/results.md`. Re-derived from `runs/phase0a/noroot.csv`: 804.94 Hz, dt 1.2412-1.2436 ms. `noroot_repeat.csv`: 804.94 Hz, dt 1.2419-1.2430 ms |
| No root needed: `IOHIDDeviceOpen` succeeds as uid 501 | VERIFIED | `scripts/phase0a_open_test.py`, `results.md` |
| `macimu==0.2.0` `start()` raises `PermissionError` when `os.geteuid() != 0` | VERIFIED | `.venv/.../macimu/__init__.py` line 205. Scripts patch `macimu.os.geteuid = lambda: 0` in-process only |
| `decimation` keeps 1 in N reports. `decimation=1` is used | VERIFIED | `macimu/_spu.py`, `macimu/__init__.py` |
| Nyquist is about 402 Hz (arithmetic from 804.9 Hz) | Rate VERIFIED; the claim "nothing above ~400 Hz is observable" is UNVERIFIED | Whether content above ~402 Hz is low-pass filtered by the sensor or aliases down into the band is untested. Check: extended sweep 300 Hz-4 kHz (probe-experiments spec) |

### Reference noise figure

**Reference: 0.48-1.47 mg standard deviation per axis, in the tone-test baselines.** Recomputed from the saved data with a throwaway script. Window = the two silent 20 s baselines (`baseline_before`, `baseline_after`, segment indices from the JSON) of each of the two tone-check runs, trimmed 3 s at each end (`TRIM_S = 3.0` in `scripts/tone_check.py`, the same trim the analysis applied).

| Run, window | Samples (raw) | x mg | y mg | z mg |
|---|---|---|---|---|
| `runs/tone/run_20261202_160048`, baseline_before | 16100 | 0.681 | 0.517 | 1.037 |
| `runs/tone/run_20261202_160048`, baseline_after | 16080 | 0.632 | 0.484 | 0.726 |
| `runs/tone/run_20261202_160757`, baseline_before | 16094 | 0.689 | 0.538 | 1.474 |
| `runs/tone/run_20261202_160757`, baseline_after | 16108 | 0.636 | 0.496 | 0.850 |

Untrimmed, the same windows give 0.498-1.419 mg. Why this one: it was recorded under the same conditions as the tone measurements it is compared against (same script, same 20 s silent window, same hardware state, laptop untouched, run just before or after the tones). The z axis varies most between windows (0.73-1.47 mg), so the table keeps per-axis values and the single reference range is the min and max over all 12 values.

Labelled notes on other figures, not used as the reference:

- Quiet reads, 0.58-0.85 mg: `runs/phase0a/noroot.csv` (8044 samples, 9.99 s, whole file, no trim) x/y/z 0.771/0.665/0.695 mg. `runs/phase0a/noroot_repeat.csv` (4027 samples, 5.00 s, whole file, no trim) 0.770/0.576/0.849 mg. These are short, untrimmed reads taken only to open the device, with no tone script around them.
- The "about 0.5-1.5 mg" in `docs/PROJECT.md` and `results.md` matches the tone-test baselines above (0.48-1.47 mg trimmed, 0.50-1.42 mg untrimmed). I matched it by value, the docs do not name the runs.
- Slice baselines, 0.51-2.28 mg: first 5 s (`BASE_S = 5.0` in `scripts/slice.py`, untrimmed, from `baseline_std_mg_xyz` in `runs/slice/*/result.json`; same values recomputed from `sensor_raw.npy` rows before playback). A1 0.777/0.563/2.281, A2 0.896/1.167/1.959, B 1.704/1.294/0.789, silent1 0.653/0.547/1.102, silent2 0.660/0.505/1.465. These include capture start-up and are not comparable to the tone baselines, so they are not used. If `results.md` is edited, its "0.5-1.5 mg" line should cite the tone baselines and name this note.

## 2. Tone test (diagnostic only)

### What is measured and what is not

| Range | Status | Result (`results.md`) |
|---|---|---|
| 100 Hz | MEASURED, volume 75 | Clear, +22/+26/+30 dB (x/y/z) vs local floor |
| 50 Hz | MEASURED, volume 75 and 100 | Marginal, z only. +7.7 to +10 dB vs local, +1.6 to +3 dB vs baseline |
| 20 Hz | MEASURED, volume 75 and 100 | Absent, at most +2.7 dB vs local |
| Peaks at 60, 100, 150 Hz during the 20 and 50 Hz tones | MEASURED | Odd multiples of the tone. Cause UNVERIFIED |
| All other frequencies in 10-300 Hz | **UNVERIFIED, not measured** | The sweep below |
| Response at amplitude below 0.9 | UNVERIFIED | One extra sweep at 0.3 |

A tone that reaches the sensor does not show that speech is recoverable. The earlier 40x slice recovered nothing even though 100 Hz is clear. The 40x speech band is [7.5, 75] Hz (arithmetic).

### Procedure

1. Preconditions: built-in speakers (detected as the default output device in `system_profiler SPAudioDataType` with Transport "Built-in" and device name equal to `expected_device`; UNVERIFIED for Mac models other than Mac16,13), not muted, volume set and logged, Do Not Disturb, hands off the laptop. Any failed precondition aborts before playing.
2. `baseline_before`, 20 s silent.
3. For each frequency in 10, 20, ..., 300 Hz (30 tones): 2 s lead, `afplay` of a 15 s sine (0.5 s ramps, 48 kHz float WAV, same as `tone_check.py`), 3 s tail.
4. `baseline_after`, 20 s silent.
5. One sweep at amplitude 0.9, then one extra sweep at amplitude 0.3, each saved as its own run artifact. No further repeats. The report lists per frequency and axis `snr_local_dB` at 0.9, at 0.3, and the difference (0.9 minus 0.3) in dB. Diagnostic only, never a gate.

Cost: about 11 min per sweep (arithmetic: 30 x 20 s + 40 s), about 22 min for both.

Parameters (PROPOSAL, user to confirm): dwell 15 s, 3 s trimmed at each end so 9 s are analysed, Welch `nperseg` 2048 (0.39 Hz bins), 50% overlap, Hann window, linear detrend, volume fixed for the whole run and logged (75, as in the existing 100 Hz data).

### Analysis per tone and per axis

Timestamps are resampled onto a uniform grid at the measured fs (`tech.md`). `tone_check.py` passed the mean fs to Welch on raw samples. Whether this changes the result is UNVERIFIED. Compare once on `runs/tone/run_20261202_160757.csv`.

For tone frequency `f` and axis `a`:

- PSD: `scipy.signal.welch`, `nperseg` 2048, `noverlap` 1024, Hann window, linear detrend, on the series regridded to the measured fs. Analysis windows: each tone's 15 s dwell with 3 s trimmed at each end (9 s); each 20 s baseline with 3 s trimmed at each end (14 s).
- `pk` = max PSD within ±1 bin of the bin nearest `f`.
- `local` = median PSD in the f±10 Hz neighbourhood, excluding f±2 Hz and below 1 Hz.
- `base_max` = max over the two baselines of the PSD at the same bins.
- `snr_local_dB = 10 log10(pk / local)`, `snr_base_dB = 10 log10(pk / base_max)`.
- Harmonics 2f and 3f are reported separately and do not count as response at f.
- x, y, z are reported separately. Axes are never averaged.

### Reporting margins (labels only, not a pass/fail test)

A frequency is labelled "visibly responds" on axis `a` when `snr_local_dB >= 10` and `snr_base_dB >= 6`. These two numbers are **reporting margins**, a PROPOSAL, not a standard. They are used only to label rows in the report and to choose which band feeds the F and shift computation.

Failing the margins does not stop work. A frequency or the whole sweep that fails the margins is reported as such, the thin slice and the rest of the project proceed regardless, and the only effects are:

- which frequencies are labelled in the report, and
- which F and shift recommendation is computed (none if no frequency is labelled).

The existing 50 Hz data (+7.7 to +10 dB vs local, +1.6 to +3 dB vs baseline) would be labelled "marginal", consistent with `results.md`. The report also prints the band at margins ±3 dB so the sensitivity of W is visible.

### Band

The band for an axis is the longest run of consecutive labelled grid points (10 Hz resolution, gaps not bridged, PROPOSAL). `[f_lo, f_hi]` are its first and last frequencies. `W = f_hi - f_lo`. The report shows the widest single-axis band and, separately, the union over axes (labelled as needing multi-channel reconstruction). If no frequency is labelled, the report says "no frequency visibly responds at these margins", no F_min or shift is computed, and the 40x constant is unchanged. W is never given a default.

## 3. Slowdown factor and frequency shift

Assumption (FLAGGED, PROPOSAL): the whole speech band 300-3000 Hz is needed. This default is a choice, not a result. The functions take the speech band as parameters, and `F_min` is computed from those parameters.

### Minimum factor

Scaling by F divides every frequency by F, so the slowed band `[300/F, 3000/F]` has width `2700/F` and fits in a band of width W only if `2700/F <= W`:

```
F_min = (speech_hi - speech_lo) / W     (W = f_hi - f_lo, from the sweep; 2700 / W only for the default band)
```

Arithmetic only: F = 40 needs W >= 67.5 Hz. F_min is a lower bound, not a recommendation. A recommended F other than 40 needs the user's approval. Whether a given F recovers speech is decided by the thin slice, not here.

### Mapping

```
f' = f / F + s            (speech frequency f, played frequency f')
s_low    = f_lo - 300 / F
s_center = (f_lo + f_hi)/2 - (300 + 3000) / (2F)
f = (g - s) * F           (inverse, sensor frequency g)
```

Use `s_center` when F > F_min. Required: `0 < f_lo <= 300/F + s` and `3000/F + s <= f_hi < fs/2`.

A constant-Hz shift breaks harmonic ratios: components at `f1` and `2 f1` become `f1/F + s` and `2 f1/F + s`, no longer 2:1. Whether Whisper tolerates this is UNVERIFIED and is only answered by the thin slice.

```python
def min_slowdown(W_hz: float, speech_lo: float = 300.0, speech_hi: float = 3000.0) -> float:
    """F_min = (speech_hi - speech_lo) / W_hz. Raises ValueError if W_hz <= 0."""

def band_shift(f_lo: float, f_hi: float, F: float, mode: str = "center",
               speech_lo: float = 300.0, speech_hi: float = 3000.0) -> float:
    """Offset s in Hz so [speech_lo/F, speech_hi/F] + s lies inside [f_lo, f_hi].
    Raises InvalidFactor if F is not finite or F <= 0, InvalidBand if
    speech_lo <= 0, speech_hi <= 0 or speech_lo >= speech_hi (both checked first),
    and BandTooNarrow(F, F_min) when the slowed band is wider than f_hi - f_lo."""
```

```pascal
ALGORITHM minSlowdown(W, speechLo, speechHi)
BEGIN
  ASSERT W > 0 AND speechLo < speechHi
  RETURN (speechHi - speechLo) / W
END

ALGORITHM bandShift(fLo, fHi, F, mode, speechLo, speechHi)
BEGIN
  IF NOT finite(F) OR F <= 0 THEN RAISE InvalidFactor
  IF speechLo <= 0 OR speechHi <= 0 OR speechLo >= speechHi THEN RAISE InvalidBand
  ASSERT fLo < fHi
  IF (speechHi - speechLo) / F > (fHi - fLo) THEN RAISE BandTooNarrow
  IF mode = "low" THEN s <- fLo - speechLo / F
  ELSE s <- (fLo + fHi)/2 - (speechLo + speechHi) / (2 * F)
  ASSERT speechLo/F + s >= fLo AND speechHi/F + s <= fHi
  RETURN s
END
```

Placeholder arithmetic only, NOT measurements: W = 100 Hz gives F_min = 27, W = 67.5 Hz gives F_min = 40.

## 4. Software-only shift round-trip test

No hardware, no `afplay`, no sensor. Checks that the frequency shift and its inverse are implemented correctly.

```python
def freq_shift(x: np.ndarray, fs: float, s_hz: float) -> np.ndarray:
    """Single-sideband shift: y = Re{hilbert(x) * exp(j 2 pi s t)}. Inverse is -s_hz."""
```

```pascal
ALGORITHM freqShift(x, fs, s)
BEGIN
  z <- analyticSignal(x)
  t <- [0, 1/fs, 2/fs, ...] of length |x|
  RETURN real(z * exp(j * 2 * pi * s * t))
END
```

Test inputs: (a) synthetic sines and a 2:1 two-tone pair, (b) a recorded file, `runs/slice/source_A.wav` (existing `say` output, resampled to the working rate). For each input and several `s` values the test checks:

- the spectral peak moves by `s`,
- `freq_shift(freq_shift(x, fs, s), fs, -s)` matches `x` within a tolerance chosen in the test, edge samples excluded, for content kept inside `(0, fs/2)` before and after shifting,
- the 2:1 pair is no longer 2:1 after the shift (documents the harmonic-ratio effect).

## Architecture

```mermaid
graph TD
    A[scripts/tone_sweep.py] --> B[tone_response.py: preconditions, afplay, capture, analysis]
    B --> C[(runs/tone_sweep: CSV + JSON)]
    B --> D[Report: labelled frequencies, band, W]
    D --> E[freqmap.py: F_min, s]
    E --> F[Recommendation or 'none']
    G[freqmap.py: freq_shift] --> H[tests: software round trip]
```

## Components and Interfaces

| File | Contents |
|---|---|
| `src/vibrations/tone_response.py` | tone generation, preconditions, sweep run, regrid, SNR, labelling, band. Capture and `audio_state` code ported from `scripts/tone_check.py` (`structure.md`: logic lives in `src/`). `tone_check.py` stays untouched |
| `src/vibrations/freqmap.py` | `min_slowdown`, `band_shift`, `freq_shift` |
| `src/vibrations/forbidden_inputs.py` | The list of forbidden input API names. The only file excluded from the no-microphone scan, via `SCAN_EXCLUDE = ("src/vibrations/forbidden_inputs.py",)` in the test |
| `README.md` | Documents the in-process `macimu.os.geteuid` patch: no sudo needed on this device (MacBook Air M4, macOS 26.7.4), `macimu==0.2.0` checks `geteuid` |
| `scripts/tone_sweep.py` | argparse wrapper with docstring and `main()`. Writes to `runs/tone_sweep/` |
| `tests/test_tone_response.py`, `tests/test_freqmap.py` | Synthetic-signal tests, plus the round-trip test above |

```python
@dataclass(frozen=True)
class SweepConfig:
    freqs_hz: list[float]            # 10..300 step 10
    amplitude: float = 0.9           # one extra sweep at 0.3
    dwell_s: float = 15.0
    lead_s: float = 2.0
    tail_s: float = 3.0
    baseline_s: float = 20.0
    trim_s: float = 3.0
    volume: int = 75
    nperseg: int = 2048
    expected_device: str = "MacBook Air Speakers"
    tone_sr: int = 48000
    expected_fs_hz: float = 805.0    # default only, measured ~804.9 on this device
    fs_tolerance: float = 0.05       # fraction of expected_fs_hz

@dataclass(frozen=True)
class ToneResult:                    # one tone, one axis
    f_hz: float; axis: str; peak_f_hz: float
    snr_local_db: float; snr_base_db: float
    harmonics: dict[int, tuple[float, float]]   # {2: (local, base), 3: ...}

@dataclass(frozen=True)
class ReportingMargins:              # PROPOSAL, labels only, never stops work
    local_db: float = 10.0
    base_db: float = 6.0

@dataclass(frozen=True)
class Band:
    axis: str; f_lo: float; f_hi: float
    @property
    def width(self) -> float: ...

def make_tone(f_hz: float, amplitude: float, dur_s: float, sr: int) -> np.ndarray: ...
def audio_state() -> dict: ...
def check_playback_preconditions(state: dict, expected_device: str) -> None: ...   # raises PreconditionError
def run_sweep(cfg: SweepConfig, out_prefix: str) -> str: ...
def regrid(t: np.ndarray, x: np.ndarray, fs: float | None = None) -> tuple[np.ndarray, float]: ...
def tone_snr(t, xyz, seg, f_hz, base_psd, cfg) -> list[ToneResult]: ...
def label_responses(results: list[ToneResult], m: ReportingMargins) -> dict[str, dict[float, bool]]: ...
def find_band(labels_for_axis: dict[float, bool], axis: str) -> Band | None: ...
```

```pascal
ALGORITHM runSweep(cfg, prefix)
BEGIN
  state <- audio_state()
  checkPlaybackPreconditions(state, cfg.expected_device)   // raises, nothing played
  oldVolume <- state.volume
  TRY
    set output volume to cfg.volume
    write one WAV per frequency ; require IMU.available() ; patch macimu.os.geteuid in-process
    cap <- Capture(decimation = 1) ; cap.start()
    record baseline_before
    FOR each f IN cfg.freqs DO
      sleep lead ; a <- cap.mark() ; afplay wav(f) ; b <- cap.mark() ; sleep tail
      segs["tone_" + f] <- (a, b)
    END FOR
    record baseline_after
  FINALLY
    cap.stop() ; restore oldVolume          // also on Ctrl-C or error
  END TRY
  save CSV and JSON ; RETURN prefix
END

ALGORITHM findBand(labels, axis)            // ascending frequency -> bool
BEGIN
  best <- none ; start <- none
  FOR f IN ascending(labels) DO
    IF labels[f] AND start = none THEN start <- f
    IF NOT labels[f] AND start != none THEN close run [start, prev] ; start <- none
    keep the run with greatest (hi - lo) in best
  END FOR
  RETURN best                               // none if no frequency is labelled
END
```

`tone_snr` follows the analysis in section 2 (trim window, regrid, detrend, Welch, per-axis `pk`, `local`, `base_max`, harmonics 1-3 below 0.9 of Nyquist).

Postconditions: `regrid` raises `SensorDataError` on nonpositive dt. `find_band` returns a run of consecutive labelled points or `None`, never an unlabelled frequency. `freq_shift` round trip as in section 4.

## Data Models

CSV as existing runs: `t_s,x_g,y_g,z_g` (`t_s` sensor timestamp in seconds, 9 decimals; accelerations in g, 8 decimals). JSON fields are defined once, in Requirement 12.2, and are exactly: `kind`, `audio_before`, `audio_used`, `volume`, `tone_sr`, `amplitude`, `dwell_s`, `freqs`, `segs`, `n`, `sensor_fs_hz`, `macimu`, `decimation`, `model`, `status_reason` (`segs`: name to `[start_idx, end_idx]` into the CSV rows). `kind` carries the status (`tone_sweep`, `tone_sweep_incomplete`, `tone_sweep_invalid`); `status_reason` is null for a complete, valid run, otherwise the reason text:

```json
{
  "kind": "tone_sweep",
  "audio_before": {"device": "MacBook Air Speakers", "transport": "Built-in", "volume": 56, "muted": false},
  "audio_used":   {"device": "MacBook Air Speakers", "transport": "Built-in", "volume": 75, "muted": false},
  "volume": 75, "tone_sr": 48000, "amplitude": 0.9,
  "dwell_s": 15.0, "freqs": [10, 20, 30],
  "segs": {"baseline_before": [0, 16100], "tone_10": [17700, 29800], "baseline_after": [0, 0]},
  "n": 0, "sensor_fs_hz": 0.0, "macimu": "0.2.0", "decimation": 1, "model": "Mac16,13",
  "status_reason": null
}
```

The numbers above are format placeholders, not measurements. Reports go to `runs/tone_sweep/` (git-ignored). Findings worth keeping go to `docs/phase0/` by hand, labelled with run IDs.

## Correctness Properties

### Property 1: Minimum factor identity
For any `W > 0` and speech band `lo < hi`, `min_slowdown(W, lo, hi) * W = hi - lo` for any speech band (2700 for the default 300-3000 Hz PROPOSAL).

**Validates: Requirements 8.1, 8.2**

### Property 2: Shifted band fits
For `F >= F_min`, `[speech_lo/F, speech_hi/F] + band_shift(...)` lies inside `[f_lo, f_hi]`. For `F < F_min`, `BandTooNarrow` is raised. Invalid `F` or speech band raises before any shift is computed.

**Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7**

### Property 3: Shift round trip
`freq_shift(freq_shift(x, fs, s), fs, -s) ≈ x` for band-limited `x` (edges excluded).

**Validates: Requirements 10.1, 10.2, 10.3, 10.4**

### Property 4: Band comes from labelled points
`find_band` returns consecutive labelled grid points or `None`.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5**

### Property 5: No unmeasured output
No code path outputs F_min or s without a band from the sweep. The labels never stop a run or block any other step.

**Validates: Requirements 6.7, 7.2, 7.3, 7.5, 8.3, 8.4, 11.2, 11.4, 11.5, 11.6**

## Error Handling

| Condition | Response |
|---|---|
| Default output device is not Transport "Built-in" with the expected name (external display, AirPlay, Bluetooth, USB, headphones) | Abort before any playback with a message naming the detected device name and Transport. Never auto-switch |
| Output muted, or volume unreadable | Abort before playing. Never unmute automatically |
| No default output device detected | Abort before any playback with "no default output device detected". Not reported as a transport mismatch |
| `F` not finite or `F <= 0`; `speech_lo <= 0`, `speech_hi <= 0` or `speech_lo >= speech_hi` | `InvalidFactor` or `InvalidBand` raised before any shift is computed |
| Sensor missing (`IMU.available()` false) | `SensorMissing`, nothing played |
| `PermissionError` from macimu | Report that the in-process patch did not apply. Do not suggest sudo |
| No samples within 5 s of start, or measured fs more than `fs_tolerance` (default 0.05) from `expected_fs_hz` (default 805, measured 804.9 on this device), or nonpositive dt | Mark the run invalid, do not analyse |
| `afplay` fails, Ctrl-C, or any exception | Stop capture, restore previous volume, keep partial data marked incomplete |
| No labelled frequency | Report "no frequency visibly responds at these margins". Not an error. No F_min, 40x unchanged |
| Slowed band wider than W | `BandTooNarrow` with the F_min needed |

No input stream or capture device is opened anywhere. A test greps `src/` and `scripts/` for known input APIs (`sounddevice`, `pyaudio`, `AVCaptureDevice`, `avfoundation`), skipping only the path in `SCAN_EXCLUDE`.

## Testing Strategy

No hardware needed.

- `make_tone`: frequency, amplitude, ramps.
- `regrid`: jittered timestamps recover a known sine. Nonpositive dt raises.
- `tone_snr`: seeded synthetic 805 Hz series, sine plus Gaussian noise at 0.7 mg std (within the reference range). A strong tone is labelled, noise alone gives about 0 dB, a 3f harmonic is reported separately.
- `label_responses`, `find_band`: hand-built cases with gaps, a single point, empty, multiple runs.
- `min_slowdown`, `band_shift`: exact values, `BandTooNarrow`, shifted band inside `[f_lo, f_hi]`.
- `band_shift` validation: F = 0, -1, inf and NaN raise `InvalidFactor`. A speech band with lo >= hi or a non-positive edge raises `InvalidBand`.
- Partial axes: one axis has a band and the others do not. `F_min` and `s` are computed for that axis only; the others report "no band".
- `freq_shift`: section 4.
- Preconditions: mocked `audio_state` (headphones, muted, sensor missing, no default output device detected). Nothing played, volume restored.

## Verified vs unverified

| Item | Status | How to check |
|---|---|---|
| Rate, dt, no-root, geteuid patch, decimation | VERIFIED | Above |
| Reference noise 0.48-1.47 mg per axis (tone baselines) | VERIFIED, recomputed | Section 1 |
| 100 Hz clear, 50 Hz marginal, 20 Hz absent | MEASURED | `results.md` |
| Harmonic lines at 60/100/150 Hz | MEASURED, cause UNVERIFIED | Not pursued here |
| Response at the other frequencies in 10-300 Hz | UNVERIFIED | `scripts/tone_sweep.py` |
| Response at amplitude 0.3 | UNVERIFIED | Extra sweep |
| W, f_lo, f_hi, F_min, s | UNVERIFIED | Sweep output and `freqmap.py` |
| Whole 300-3000 Hz band needed | ASSUMPTION | Thin slice |
| Constant-Hz shift tolerated by Whisper | UNVERIFIED | Thin slice |
| Reporting margins 10 dB / 6 dB, 15 s dwell, nperseg 2048, configurable fs_tolerance (default 0.05) | PROPOSAL | User to confirm |
| Welch on regridded vs raw timestamps equal | UNVERIFIED | One comparison on `run_20261202_160757.csv` |
| Any F other than 40 | Needs user approval | `tech.md` fixed constant |

## Dependencies

`macimu==0.2.0`, `numpy`, `scipy` (welch, hilbert), `soundfile`, `pytest` (dev). No new dependencies. `afplay`, `osascript`, `system_profiler` (macOS).
