# Implementation Plan: phase0-feasibility

Diagnostic only. Nothing in these tasks stops the project; the thin slice with controls is the only pass/fail test. 40x stays fixed. Deadline: Dec 4, 2026, 2:00 PM PT.

Tasks marked `*` are optional property-based tests. They need `hypothesis` as a dev dependency (`uv add --dev hypothesis`), added only when the first one is implemented.

- [x] 1. Sweep run (evidence: subtasks 1.1-1.4)
  - [x] 1.1 Create `src/vibrations/` package and `forbidden_inputs.py` (evidence: `48bc820`; `src/vibrations/forbidden_inputs.py`; `tests/test_forbidden_inputs.py`)
    - Package skeleton (`__init__.py`), `forbidden_inputs.py` with the forbidden input API names
    - Add a no-microphone scan test over `src/` and `scripts/` with `SCAN_EXCLUDE = ("src/vibrations/forbidden_inputs.py",)`, plus a test that a forbidden name in any other file is flagged
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_
  - [x] 1.2 Implement playback preconditions in `tone_response.py` (evidence: `70513c1`; `check_playback_preconditions` in `tone_response.py`)
    - Port `audio_state()` from `scripts/tone_check.py`; add device Transport; `check_playback_preconditions()` raises `PreconditionError`
    - Cases: wrong device or Transport (message names both), no default output device detected, muted, volume unreadable; never auto-switch or unmute
    - Unit tests with mocked `audio_state`; nothing played
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_
  - [x] 1.3 Implement sensor capture and the sweep run (evidence: `bb51ceb`; `Capture`, sweep run and `regrid` in `tone_response.py`)
    - Capture ported from `scripts/tone_check.py`, `decimation=1`, in-process `macimu.os.geteuid` patch documented in the docstring; `SensorMissing` before any tone; `PermissionError` reported without suggesting sudo
    - `make_tone`, `SweepConfig`, `run_sweep`: baselines before/after, tones 10-300 Hz step 10, named segments, volume restored on completion, error or Ctrl-C (partial run marked incomplete)
    - Validity checks: no samples in 5 s, fs outside `expected_fs_hz` +- `fs_tolerance`, nonpositive dt -> run invalid, not analysed
    - Write CSV `t_s,x_g,y_g,z_g` and JSON with exactly the Metadata_Fields under `runs/tone_sweep/`
    - Unit tests: `make_tone` frequency/amplitude/ramps; JSON field set equals Metadata_Fields; validity checks on synthetic timestamps
    - _Requirements: 3.1, 3.3, 3.4, 4.1, 4.2, 4.3, 4.4, 4.5, 5.1, 5.2, 5.3, 12.1, 12.2, 12.3_
  - [x] 1.4 Add `scripts/tone_sweep.py` and the README note (evidence: `2b369cb`; `scripts/tone_sweep.py`; README tone sweep section)
    - argparse wrapper (`--amplitude`, `--volume`), docstring with side effects, `main()`
    - `README.md`: no sudo needed on this device (MacBook Air M4, macOS 26.7.4); `macimu==0.2.0` checks `geteuid`; the in-process patch
    - _Requirements: 3.2_

- [x] 2. Checkpoint: run the real sweep on the device (evidence: `runs/tone_sweep/run_20261202_185643_a0.9` and `run_20261202_192759_a0.3` (csv, json, labels))
  - Run `scripts/tone_sweep.py` at amplitude 0.9, then 0.3 (about 22 min, hands off, Do Not Disturb). Save both artifacts. Restore the volume
  - Stop and report the raw artifact paths and validity status to the user before analysis

- [x] 3. Labelling (evidence: subtasks 3.1-3.2)
  - [x] 3.1 Implement `regrid` and `tone_snr` (evidence: `regrid` (`bb51ceb`) and `tone_snr` (`e1e008c`) in `tone_response.py`)
    - Uniform grid from timestamps; Welch with nperseg 2048, overlap 1024, Hann, linear detrend; 9 s tone and 14 s baseline windows after 3 s trims
    - `snr_local_dB`, `snr_base_dB` per tone and axis; harmonics 2f and 3f reported separately; axes never averaged
    - Unit tests: jittered timestamps recover a known sine; seeded synthetic series at 805 Hz with 0.7 mg noise (strong tone labelled, noise alone about 0 dB, 3f harmonic separate)
    - _Requirements: 6.1, 6.2, 6.3, 6.5, 6.6_
  - [x] 3.2 Implement `label_responses` with `ReportingMargins` (10 dB / 6 dB, PROPOSAL) (evidence: `e1e008c`; `label_responses` and `ReportingMargins` in `tone_response.py`)
    - Labels only; an unmet margin never stops the sweep or any other step
    - _Requirements: 6.4, 6.7_

- [x] 4. Report (evidence: subtasks 4.1-4.3)
  - [x] 4.1 Implement `find_band` and the report (evidence: `c53fe3e`; `find_band` in `tone_response.py`)
    - Longest run of consecutive labelled grid points per axis; "no band" per axis without one, no default values
    - Widest single-axis band and union of labelled points; "no frequency visibly responds at these margins" when nothing is labelled
    - UNVERIFIED labels for unmeasured frequencies and for W, f_lo, f_hi, F_min, s until a band exists, with how to check
    - 0.9 vs 0.3 table: `snr_local_dB` at both and the difference in dB; no pass/fail wording for labels, bands or factors
    - _Requirements: 6.8, 7.1, 7.2, 7.3, 7.4, 11.1, 11.2, 11.3, 11.4, 11.5, 11.6_
  - [x]* 4.2 Property test: band comes from labelled points (evidence: `test_p4_band_is_longest_consecutive_labelled_run` (`082a872`))
    - **Property 4: Band comes from labelled points**
    - **Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5**
  - [x]* 4.3 Property test: no unmeasured output (evidence: `test_p5_report_never_invents_values_or_verdicts` (`082a872`, fixed in `b5a2094`))
    - **Property 5: No unmeasured output**
    - **Validates: Requirements 6.7, 7.2, 7.3, 7.5, 8.3, 8.4, 11.2, 11.4, 11.5, 11.6**

- [x] 5. Shift round trip (software only) (evidence: subtasks 5.1-5.2)
  - [x] 5.1 Implement `freq_shift` in `freqmap.py` (evidence: `1dda0e1`; `freq_shift` in `freqmap.py`)
    - Single-sideband shift via the analytic signal; inverse is `-s_hz`
    - Tests on synthetic sines, a 2:1 pair and `runs/slice/source_A.wav`: peak moves by `s`; round trip matches within the test tolerance, edges excluded; 2:1 ratio broken after a nonzero shift; no hardware, microphone or `afplay`
    - _Requirements: 10.1, 10.2, 10.3, 10.4_
  - [x]* 5.2 Property test: shift round trip (evidence: `test_p3_shift_round_trip` (`082a872`))
    - **Property 3: Shift round trip**
    - **Validates: Requirements 10.1, 10.2, 10.3, 10.4**

- [x] 6. F arithmetic (evidence: subtasks 6.1-6.3)
  - [x] 6.1 Implement `min_slowdown` and `band_shift` in `freqmap.py` (evidence: `1876dc1`; `min_slowdown` and `band_shift` in `freqmap.py`)
    - `F_min = (speech_hi - speech_lo) / W`, speech band as a parameter (300-3000 Hz default is a PROPOSAL); `W <= 0` raises
    - `band_shift`: `InvalidFactor` (F not finite or <= 0) and `InvalidBand` checked first; `BandTooNarrow` with `F_min`; modes "center" and "low"
    - Compute per axis that has a band; axes without one report "no band". `F_min` is a lower bound only; any F other than 40 needs user approval
    - Unit tests: exact values, F = 0, -1, inf, NaN, invalid bands, partial axes
    - _Requirements: 7.5, 8.1, 8.2, 8.3, 8.4, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7_
  - [x]* 6.2 Property test: F_min formula (evidence: `test_p1_min_factor_identity` (`082a872`))
    - **Property 1: Minimum factor identity**
    - **Validates: Requirements 8.1, 8.2**
  - [x]* 6.3 Property test: shifted band fits (evidence: `test_p2_shifted_band_fits_or_raises` (`082a872`))
    - **Property 2: Shifted band fits**
    - **Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7**

- [x] 7. Final checkpoint (evidence: `33bee54`; `docs/phase0/tone_sweep_report.md`)
  - Run `uv run pytest`. Analyse the two saved sweep artifacts and write the report to `docs/phase0/`
  - Stop for user review. Do not change 40x
