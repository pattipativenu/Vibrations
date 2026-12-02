# Design Document: loopback-pipeline

## Overview

One command turns typed text into a raw transcript through the laptop's own accelerometer, on one MacBook Air (Apple M4, Mac16,13, macOS 26.7.4):

typed text -> `say` -> Source_WAV (16 kHz) -> slow 40x by resampling -> band-limit 7.5-75 Hz -> shift up by `s` -> Played_WAV -> `afplay` (built-in speakers, volume 100) -> accelerometer -> regrid -> band-limit `[f_lo, f_hi]` -> shift down by `-s` -> band-limit -> speed up 40x -> Recon_WAV (16 kHz) -> whisper.cpp -> raw transcript -> WER against both sentences.

Constraints carried from steering: 40x fixed, 16 kHz WAV, no microphone, resampling only, `afplay` only, UNVERIFIED labelling, no pass/fail wording for sweep results.

The default shift is `s = +73.75 Hz`, derived from one sweep per amplitude: run `run_20261202_185643_a0.9`, axis z, band 50-180 Hz (10 Hz grid), speech band 300-3000 Hz (PROPOSAL). It is recomputed with `freqmap.band_shift` whenever either band changes.

Order of work enforced by code: Req 13 diagnostic (done, see below), then the software-only shifted control, then the controlled real run (silent1, A1, A2, silent2, B). Deadline: Dec 4, 2026, 2:00 PM PT.

### Inputs already measured (real data, read-only)

From `docs/phase0/slice_energy_diagnostic.md` (Req 13; slice at 40x unshifted, volume 100; playback window approximate, +-0.1 s):

- Slowed source energy: `slowed_A.wav` 95.82% below 50 Hz, 4.18% in 50-180 Hz, 0.0075% above 180 Hz; `slowed_B.wav` 98.60%, 1.40%, 0.0035%.
- Slice sensor band power vs mean of the two silent runs, z axis, 7.5-75 Hz: A1 +3.09 dB, A2 +1.30 dB, B -3.10 dB; silent runs -1.14 dB and +0.90 dB. 50-180 Hz: A1 +5.88, A2 +3.41, B -4.47; silent -1.66 and +1.20.

Measured while drafting this design (read-only, same two files, Welch nperseg 65536): `slowed_A.wav` has 27.59% of its energy below 7.5 Hz (below 300 Hz in the original), 71.28% in 7.5-75 Hz, 1.12% above 75 Hz; `slowed_B.wav` 14.69%, 84.72%, 0.59%. A pure DC offset passed through `freq_shift` becomes a tone at `s` (checked numerically). This drives design decision D1.

## Design decisions needing approval

- **D1 (approved; Req 3.1 updated): band-limit the Slowed_WAV to `[speech_lo/F, speech_hi/F]` = 7.5-75 Hz before the shift.** Reason: without it, the 27.59% (A) / 14.69% (B) of slowed energy below 7.5 Hz, and any DC, is shifted to `s`..`s+7.5` Hz (73.75-81.25 Hz), played, and then removed again by the reconstruction band-limit (Req 5.2). It uses playback headroom at the 0.9 peak without carrying the speech band. Req 3.1 now reads accordingly.
- **D2 (approved; Req 15.7): an "unknown" Run_Variable is not counted as a change.** The slice's surface is "unknown". The controlled run's surface text comes from the user. Comparing "unknown" with any text would always count as a change and block the controlled run. A change from "unknown" to a value is recorded in the manifest as "surface: unknown -> <value>, not counted, UNVERIFIED", and every report that says only one variable changed carries the caveat that the claim excludes this change.
- **D3 (approved): the software control is clean (no added noise).** The signal is placed on z at 1 mg peak scale (chosen; irrelevant after normalization), x = y = 0, at the real timestamps of `runs/slice/A1/sensor_raw.npy` (A and silence) and `runs/slice/B/sensor_raw.npy` (B), from 5 s after the first timestamp. Noisy variants (as in `scripts/sw_control.py` C1/C2) are diagnostic only, not part of the gate, and every output of them is labelled "simulated" with "SNR chosen".

## Architecture

```mermaid
flowchart LR
  T[typed text] --> SRC[source.make_source: say + afconvert]
  SRC --> SL[source.slow: resample_poly x40]
  SL --> BL[source.bandlimit 7.5-75 Hz, D1]
  BL --> SH[source.make_played: freq_shift +s, peak 0.9, SHA-256]
  SH -->|software control| SIM[swcontrol.simulate: sample at real timestamps]
  SH -->|real run, gate checked| PLAY[tone_response.play: afplay]
  PLAY -. chassis .-> CAP[tone_response.Capture]
  CAP --> REC[reconstruct.reconstruct]
  SIM --> REC
  REC --> W[reconstruct.write_recon + manifest]
  W --> TR[transcribe.transcribe: provenance check, whisper-cli]
  TR --> SC[scoring: WER own/other, raw/norm, signal rules]
  SC --> RD[(runs/loopback/run_dir)]
```

Reused unchanged: `tone_response` (`audio_state`, `check_playback_preconditions`, `Capture`, `set_output_volume`, `play`, `validity_problem`, `regrid`, `measured_fs`, `Hardware`), `freqmap` (`freq_shift`, `band_shift`, `require_factor_approval`). `scripts/slice.py` stays unchanged; its reconstruction is ported once into `reconstruct.py` (Req 5.6 regression test).

## Sequence: controlled run

```mermaid
sequenceDiagram
  actor U as User
  participant CLI as scripts/loopback.py
  participant RUNS as runs.py
  participant SW as swcontrol.py
  participant HW as tone_response
  participant REC as reconstruct.py
  participant WH as whisper-cli
  U->>CLI: controlled --surface "<text>"
  CLI->>RUNS: build plan (Shift_Params, Run_Variables, Primary_Axis z)
  RUNS->>RUNS: previous real run; one-variable rule (Req 14.3)
  CLI->>SW: gate_ok(plan)? (Req 9.5)
  SW-->>CLI: matching saved outcome with signal rules met, or refuse
  CLI->>U: runtime estimate, "microphone: OFF", Do Not Disturb warning
  loop silent1, A1, A2, silent2, B
    CLI->>HW: check_playback_preconditions; set volume 100
    CLI->>HW: countdown 3 s; Capture.start; baseline 5 s
    CLI->>HW: play(Played_WAV or silence)
    CLI->>HW: tail 3 s; Capture.stop; restore volume (finally)
    CLI->>HW: validity_problem -> invalid runs are not transcribed
    CLI->>REC: reconstruct(window, params) -> x, y, z, pc1
    REC->>RUNS: write Recon_WAVs, manifest
    CLI->>WH: transcribe(each Recon_WAV listed in manifest)
    CLI->>RUNS: save transcripts, VAD counts, WER, status
  end
  CLI->>U: signal rules on z only; x/y/pc1 exploratory; scope statement
```

## Components and Interfaces

### `src/vibrations/source.py`

```python
FACTOR = 40            # fixed
OUT_SR = 16000         # fixed
MAX_WORDS = 12

def make_source(text: str, wpm: int, out_path: str) -> np.ndarray: ...   # say -r wpm, afconvert LEI16@16000 mono
def slow(x: np.ndarray, factor: int = FACTOR) -> np.ndarray: ...         # resample_poly(x, factor, 1)
def bandlimit(x: np.ndarray, lo: float, hi: float, sr: int = OUT_SR) -> np.ndarray: ...   # D1
def make_played(slowed: np.ndarray, s_hz: float, lo: float, hi: float,
                peak: float = 0.9) -> np.ndarray: ...
def cached_played(text, wpm, factor, s_hz, cache_dir="cache/loopback") -> tuple[str, str]: ...  # (path, sha256)
def estimate_runtime_s(played_s: float, n_candidates: int = 4) -> float: ...
```

```pascal
ALGORITHM makePlayed(slowed, s, lo, hi, peak)
BEGIN
  y <- butterworth_bandpass(slowed, lo, hi, order 8, zero phase)     // D1
  y <- freq_shift(y, OUT_SR, s)
  RETURN peak * y / max(|y|)                                           // |y| <= peak < 1
END
```

Cache key: SHA-256 of `"{text}|{wpm}|{factor}|{s:.6f}|{lo:g}|{hi:g}"`. The cache index stores the Played_WAV SHA-256 at write time; a cached file is reused only if its current SHA-256 matches (Req 3.7). Slowed_WAV cache key omits `s` (Req 2.7).

Runtime estimate = played duration + 3 s countdown + 5 s baseline + 3 s tail + 4 candidates x 4.0 s transcription. The 4.0 s figure is from the earlier slice (3.65-3.94 s per file in `runs/slice/*/result.json`); labelled an estimate.

### `src/vibrations/reconstruct.py`

```python
@dataclass(frozen=True)
class ReconParams:
    s_hz: float
    f_lo: float
    f_hi: float
    sweep_bandlimit: bool = True          # Req 5.8
    speech_lo_hz: float = 7.5             # Req 5.9, default speech_lo / 40
    speech_hi_hz: float = 75.0            # default speech_hi / 40
    factor: int = 40

def reconstruct(t: np.ndarray, xyz: np.ndarray, p: ReconParams) -> tuple[dict[str, np.ndarray], float]: ...
def write_recon(run_dir: str, stem: str, cands: dict[str, np.ndarray]) -> dict[str, str]: ...  # updates manifest
```

```pascal
ALGORITHM reconstruct(t, xyz, p)
BEGIN
  u, fs <- regrid(t, xyz)                                    // uniform grid from timestamps
  FOR each axis k DO
    v <- u[:, k] - mean(u[:, k])
    IF p.sweep_bandlimit THEN v <- butter4_bandpass(v, p.f_lo, p.f_hi, fs)
    IF p.s_hz != 0 THEN v <- freq_shift(v, fs, -p.s_hz)
    v <- butter4_bandpass(v, p.speech_lo_hz, p.speech_hi_hz, fs)   // slice.py band_signal
    band[k] <- v
  END FOR
  pc1 <- band @ first right singular vector of (band - mean)        // as slice.py
  FOR each candidate c IN x, y, z, pc1 DO
    a <- cubic_spline_resample(c, fs -> OUT_SR / factor)            // slice.py to_16k
    out[c] <- 0.9 * a / max(|a|)                                     // written at OUT_SR = x40 speed-up
  END FOR
  RETURN out, fs
END
```

With `s_hz = 0`, `sweep_bandlimit = False`, speech edges 3-190 Hz, the steps equal `slice.reconstruct_to_wav` (Req 5.6). Filter order 4 and zero phase match `slice.band_signal`. The band-limit `[f_lo, f_hi]` uses the same filter.

### `src/vibrations/transcribe.py`

```python
WHISPER = "third_party/whisper.cpp/build/bin/whisper-cli"
MODEL = "models/ggml-large-v3.bin"
VAD = "models/ggml-silero-v5.1.2.bin"

class ProvenanceError(RuntimeError): ...
def transcribe(path: str, run_dir: str, vad: bool = True) -> dict: ...   # {"text", "vad_segments", "seconds", "returncode", "label"}
```

Provenance (Req 6): `path` must resolve inside `run_dir/recon/` AND be listed in `run_dir/manifest.json["recon"]` with a matching SHA-256. Otherwise `ProvenanceError` before any subprocess. VAD-off calls are labelled "diagnostic" (Req 7.4). VAD count parsed from "Final speech segments after filtering: N"; missing line -> `None` and the run note says so (the earlier slice parser bug is not repeated).

### `src/vibrations/scoring.py`

```python
NORMALIZATION_RULE = "lowercase; strip punctuation [^\\w\\s]; collapse whitespace; both sides"
def norm(s: str) -> str: ...
def wer(ref: str, hyp: str) -> float: ...          # 1.0 if hyp empty; jiwer otherwise; uncapped
def score(text: str, own: str, other: str) -> dict: ...   # own_raw, own_norm, other_raw, other_norm
def signal_rules(results: dict, primary: str = "z", n_silent: int = 2) -> dict: ...
```

`signal_rules` returns `{"result": "signal observed" | "no signal observed", "rules": {"a": bool, "b": bool, "c": bool}, "not_met": [...], "exploratory": [...]}`. Rule (b) uses strict `<`. Candidates other than `primary` are evaluated only into `exploratory` (Req 11.8).

### `src/vibrations/runs.py`

```python
@dataclass(frozen=True)
class RunVariables:
    s_hz: float; f_lo: float; f_hi: float; speech_lo: float; speech_hi: float
    peak: float; volume: int; surface: str          # "unknown" allowed only for earlier runs

def new_run_dir(label: str, kind: str) -> str: ...          # runs/loopback/<ts>_<label>/, kind real|simulated
def previous_real_run() -> tuple[str, RunVariables]: ...    # last complete valid real run, else runs/slice baseline
def changed_variables(prev: RunVariables, new: RunVariables) -> list[str]: ...   # D2 for "unknown"
def check_one_variable(prev, new) -> None: ...              # raises PlanRefused
```

The `runs/slice/` baseline record: `s = 0`, sweep band none, speech band none (slice used 3-190 Hz), peak 0.9, volume 100 (from its `result.json`), surface "unknown" (UNVERIFIED).

### `src/vibrations/swcontrol.py`

```python
def simulate(played: np.ndarray, capture_path: str, start_s: float = 5.0) -> np.ndarray: ...  # t,x,y,z
def run_software_control(plan) -> dict: ...                 # A, B, silence; saves outcome
def gate_ok(plan) -> bool: ...                              # Req 9.5 match
```

Gate match key: Shift_Params, Sentence_Set, wpm, factor, SHA-256 of each Played_WAV, capture file path. Saved outcome in `runs/loopback/sw_gate/<key>.json` with `"label": "simulated"`. Rule application per Req 9.4: (b), (c) on one A and one B run; (a) on one silent input; report states this (Req 9.8).

### `scripts/loopback.py`

```
uv run python scripts/loopback.py swcontrol              # software control, no hardware
uv run python scripts/loopback.py controlled --surface "<text>"   # refuses without a matching gate
uv run python scripts/loopback.py report <run_dir>...
```

## Data Models

`runs/loopback/<ts>_<label>/manifest.json`:

```json
{
  "label": "A1", "kind": "real", "status": "complete", "status_reason": null,
  "text": "The green bicycle leaned against the old fence", "wpm": 170, "factor": 40,
  "shift_params": {"s_hz": 73.75, "sweep_run": "run_20261202_185643_a0.9", "amplitude": 0.9,
                   "axis": "z", "f_lo": 50.0, "f_hi": 180.0, "speech_band": [300.0, 3000.0],
                   "note": "derived from one sweep per amplitude; speech band is a PROPOSAL"},
  "recon_params": {"sweep_bandlimit": true, "speech_edges_hz": [7.5, 75.0]},
  "run_variables": {"s_hz": 73.75, "f_lo": 50.0, "f_hi": 180.0, "speech_lo": 300.0,
                    "speech_hi": 3000.0, "peak": 0.9, "volume": 100, "surface": "<user text>"},
  "previous_real_run": "runs/slice", "changed_variables": ["s_hz"],
  "uncounted_changes": ["surface: unknown -> <user text>, not counted, UNVERIFIED"],
  "one_variable_caveat": "only s_hz changed, excluding the surface change from unknown",
  "unverified": ["surface of previous run: unknown"],
  "audio_before": {}, "audio_used": {},
  "played_wav": {"path": "cache/loopback/<key>.wav", "sha256": "..."},
  "sensor": {"csv": "sensor.csv", "n": 0, "duration_s": 0.0, "fs_hz": 0.0,
             "baseline_std_mg": {"x": 0.0, "y": 0.0, "z": 0.0}},
  "recon": {"z": {"path": "recon/A1_z.wav", "sha256": "..."}},
  "transcripts": {"z": {"text": "", "vad_segments": 0, "seconds": 0.0, "label": "primary"}},
  "wer": {"z": {"own_raw": 1.0, "own_norm": 1.0, "other_raw": 1.0, "other_norm": 1.0}},
  "normalization_rule": "...", "timings_s": {}, "model": "Mac16,13", "primary_axis": "z",
  "scope": "loopback self-test, one MacBook Air M4, one sentence pair, one speaking rate, shift derived from one sweep per amplitude"
}
```

Numbers above are format placeholders. The controlled-run summary (`runs/loopback/<ts>_controlled/summary.json`) holds the signal-rules result, the A1/A2 normalized WER (no threshold), exploratory candidates, and the scope statement (Req 11.7, 11.9).

## Error Handling

| Condition | Response |
|---|---|
| Text over 12 words | Refuse before any audio (Req 2.5) |
| Factor other than 40 without approval | `FactorNotApproved` (Req 1.2) |
| Shift params differ from default bands | Recompute `s` with `band_shift`; refuse a hard-coded `s` (Req 3.2, 3.6) |
| No matching software-control outcome | Refuse all playback, print the missing key fields (Req 9.5) |
| More than one Run_Variable changed | `PlanRefused` naming the variables (Req 14.3) |
| Empty surface text | Refuse (Req 15.3) |
| Wrong or no output device, muted, volume unreadable | `PreconditionError` subclasses from `tone_response`, nothing played (Req 4.1) |
| Sensor missing, `PermissionError` | Abort before playback; no sudo suggestion (Req 4.4) |
| No samples in 5 s, fs out of tolerance, dt <= 0 | Run marked invalid, not transcribed (Req 4.5) |
| Ctrl-C, `afplay` error, any exception | Capture stopped, volume restored, Run_Dir kept as "incomplete" with reason (Req 4.2, 10.2) |
| Notifications / Do Not Disturb | Warning only. Detecting Focus state is UNVERIFIED (no checked API); check: a later probe if needed |
| Cached Played_WAV hash mismatch | Regenerate, never reuse (Req 3.7) |
| File not in manifest given to `transcribe` | `ProvenanceError`, Whisper not started (Req 6.2) |
| `whisper-cli` or model missing | Abort before playback (checked in the plan step) |
| VAD count line missing | `vad_segments = None`, noted in the manifest |

## Correctness Properties

### Property 1: Slow length
For any 1-D signal `x`, `len(slow(x)) == 40 * len(x)` within 1 sample.

**Validates: Requirements 2.2**

### Property 2: Slow divides frequency
For a tone at `f` with `f / 40` inside the spectrum, `slow` moves the spectral peak to `f / 40` within one FFT bin.

**Validates: Requirements 2.3, 2.4**

### Property 3: Shift and exact inverse
For a slowed tone at `g` in 7.5-75 Hz and `s` from `band_shift`, the Played_WAV peak is at `g + s` within one FFT bin, and reconstructing a clean capture of it gives a Recon_WAV peak at `40 g` within one Recon_WAV FFT bin (`16000 / N_recon` Hz).

Tolerance check (prototype, clean simulated capture at 804.9 Hz, z band 50-180 Hz, s = +73.75 Hz): the correct inverse gave 0.00 Hz error for g = 10, 37.3 and 60 Hz. The test uses a 90 s signal, the length of a real playback, where one bin is 0.44 Hz. A wrong inverse `-(s + d)` moves the peak by `-40 d`: d = +-0.1 Hz gives 4 Hz and d = +-0.5 Hz gives 20 Hz, both outside the tolerance; a sign error (`+s` instead of `-s`) put the peak at 7392 Hz. The test asserts that these wrong shifts fall outside the tolerance. Shift errors below about 0.011 Hz (one bin / 40) are below the test's resolution. A looser tolerance (`40 fs/N + one bin`, the first draft) would have missed d = 0.1 Hz on a 10 s signal, so it is not used.

**Validates: Requirements 3.5, 5.2, 5.3, 5.4**

### Property 4: No clipping
For any input, every Played_WAV and Recon_WAV sample satisfies `|v| <= 0.9 + 1e-6`.

**Validates: Requirements 3.4, 5.5**

### Property 5: WER bounds
`wer(r, r) == 0` for any non-empty `r`; `wer(r, "") == 1.0`; for `r` with n words, a hypothesis of `r` plus `k` inserted words gives `wer == k / n`, which exceeds 1.0 when `k > n`.

**Validates: Requirements 8.3, 8.4, 8.5**

### Property 6: Provenance
For any path not listed in the run manifest with a matching SHA-256 (including Source_WAV, Slowed_WAV, Played_WAV), `transcribe` raises `ProvenanceError` and starts no subprocess.

**Validates: Requirements 6.1, 6.2**

### Property 7: Signal rules
Rule (b) is not met when own and other normalized WER are equal, including two empty transcripts. Only the Primary_Axis decides the result; a better non-primary candidate appears only under `exploratory`.

**Validates: Requirements 11.3, 11.5, 11.8, 11.10**

### Property 8: Regression against slice.py
With `s = 0`, `sweep_bandlimit = False` and speech edges 3-190 Hz, `reconstruct` output equals `slice.reconstruct_to_wav` output on the same saved capture within `1e-6` absolute (both normalized to 0.9).

**Validates: Requirements 5.6, 5.8, 5.9**

### Property 9: Gate and one-variable rule
No code path reaches `play` without `gate_ok(plan)` and `check_one_variable` succeeding; changing any single Played_WAV byte makes `gate_ok` false.

**Validates: Requirements 9.5, 14.3**

## Testing Strategy

- Unit tests with injected fakes (the `tone_response.Hardware` pattern): no `afplay`, sensor or Whisper in unit tests. `transcribe` is tested with a fake runner for provenance and parsing.
- Property-based tests with `hypothesis` (dev dependency, approved): Properties 1, 2, 4, 5, 6, 7. Properties 3, 8, 9 as example-based tests (3 and 8 use saved data from `runs/slice/` and skip if absent).
- Regression: Property 8 on `runs/slice/A1/sensor_raw.npy`.
- Software control end to end with the real `whisper-cli` is run by the CLI, not by `pytest`.
- The no-microphone scan (`tests/test_forbidden_inputs.py`) covers the new modules automatically.

## Verified vs unverified

| Item | Status | How to check |
|---|---|---|
| Sensor rate 804.8-804.9 Hz, no sudo needed | VERIFIED on this device | phase 0 |
| Z band 50-180 Hz at 0.9 | Measured, one sweep, 10 Hz grid | `docs/phase0/tone_sweep_report.md` |
| `s = +73.75 Hz` | Arithmetic on that band and the PROPOSAL speech band | `freqmap.band_shift` |
| Whisper reads speech after a constant-Hz shift and inverse | UNVERIFIED | Software control (Req 9), then the controlled run |
| Shifted playback produces sensor signal above silence | UNVERIFIED | Controlled run |
| Surface and placement of earlier runs | unknown (UNVERIFIED) | Not recoverable |
| Do Not Disturb detection | UNVERIFIED | Warning only |
| 4.0 s per transcription | Estimate from the earlier slice | Measured per run |
