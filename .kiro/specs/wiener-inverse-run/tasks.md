# Implementation Plan: wiener-inverse-run

One new Run_Variable: z reconstruction by a coherence-gated Wiener inverse with H from a separate
calibration capture. Playback is identical to the pinned controlled run (40x, s = +73.75 Hz, peak 0.9,
volume 100, same sentences, same bed/fan surface text, laptop not moved). The controlled-run verdict
"no signal observed" is not changed by anything here.

## Hardware and safety rules (every task)

- **Fake hardware only.** Every `Hardware` field is injected; a real `Hardware` raises under pytest.
  No task plays audio, opens the sensor or passes `--i-am-hands-off`.
- **`scripts/loopback.py calibrate` and `scripts/loopback.py wiener-run` are never run by any task, in
  any form** (no command, no subprocess, with or without `--dry-run`). Both are run by the user with
  `--i-am-hands-off`. Their behaviour is tested only by calling the command functions in-process with
  every playing, `Hardware`-building and sensor function replaced by a recorder that raises.
- `wiener-precheck` is the only new subcommand a task runs as a command. It is software-only (`say`,
  `afconvert`, `whisper-cli`), and its tests assert no call to `play`, `Capture`, `osascript` or `afplay`.
- Pre-registered values (gate 0.5, band 81.25-148.75 Hz, Welch 805/402 Hann linear, lag window +-3000 ms,
  lambda rule, precheck SNR +10 dB, STFT grid) are constants in code. Changing one after a transcript
  has been seen is not allowed; changing one at all is a design edit.
- **Commit only when `uv run pytest` exits 0** (check the exit code, not the summary line). Tests that
  encode new behaviour are written first and must be seen failing before the code that satisfies them.
- Property tests use `hypothesis` (already a dev dependency) over seeded synthetic signals.
- Run directories, caches and captures stay git-ignored.

## Tasks

- [x] 1. Pinned previous run and the one-variable plumbing (`src/vibrations/runs.py`)
  - [x] 1.1 Write the failing tests first (`tests/test_wiener_runs.py`)
    - `RunVariables` gains `reconstruction`, default `"band-limit-and-shift"`; the five pinned manifests (copied as fixtures with `run_variables` lacking the field) still load
    - `KINDS` accepts `"calibration"`; `previous_real_run` never returns a `calibration` run, even if complete
    - `pinned_previous_run(dirs)` refuses a missing directory, `kind` not real, `status` not complete, a wrong `created` stamp, `s_hz` other than 73.75, or inconsistent `run_variables`; it never globs
    - A plan that changes only `reconstruction` counts one change; a plan that also changes surface, volume or peak is refused; the unknown-to-value rule is unchanged
    - The manifest carries the Req 3.3 disclosure string exactly as in the requirements
    - Run them and record that they fail
    - _Requirements: 3.3, 6.4, 8.5_
  - [x] 1.2 Implement the `runs.py` changes
    - `RunVariables.reconstruction`, `KINDS`, `pinned_previous_run`, the disclosure constant and its use in `check_one_variable`'s result
    - The pinned directories are constants listed in the requirements glossary
    - _Requirements: 3.3, 6.4, 8.5_
  - [x] 1.3 Example test for Property 7 (one counted variable, pin mismatch refuses, disclosure present)
    - **Property 7: One counted variable**
    - **Validates: Requirements 3.3, 6.4, 8.5**
  - [x] 1.4 Run the full suite; commit only if pytest exits 0

- [x] 2. Alignment and the frozen transfer function (`src/vibrations/wiener.py`, new)
  - [x] 2.1 Write the failing tests first (`tests/test_wiener_h.py`)
    - `to_sensor_grid`: a 16 kHz band-limited WAV lands on the sensor grid within 1e-3 relative error; the lag shifts it by whole samples
    - `match_lag`: recovers a known integer delay within the +-3000 ms window; returns `Lag` with signed correlation, absolute correlation, z-score, 95% peak width and envelope lag; a pure-noise input gives a low z-score; a sign-flipped copy reports the negative signed correlation at the same lag
    - `estimate_frozen_h` on simulated repeats through a known H with integer delays and jittered start lags recovers `|H|` within 0.5 dB and phase within 5 degrees on bins with `C >= 0.9`; with non-integer delays the phase error is within `pi f / fs`
    - It averages `Pxy`, `Pxx` and `Pyy` across repeats, never time series (test: scrambling repeat order leaves H unchanged; a time-series average would not)
    - It refuses a directory whose manifest is not `kind: calibration`, and any speech or silent capture
    - Repeats whose lag is at the +-3000 ms edge or whose z-score is below `MIN_REPEAT_Z` (8; raised from 5 before any real calibration data, see design.md) are excluded with the exclusion recorded; fewer than 3 usable repeats refuse the freeze
    - Every repeat's lag is recorded; the lag of a speech capture never changes H
    - `frozen_h.npz` saves and reloads with the same sha256
    - Run them and record that they fail
    - _Requirements: 2.1, 2.2, 2.3, 2.5, 4.6_
  - [x] 2.2 Implement `to_sensor_grid`, `match_lag`, `estimate_frozen_h`, `save_frozen_h`, `load_frozen_h`
    - Port the matched-filter and spectra logic from `scripts/posthoc_controlled_analysis.py` once; that script stays unchanged
    - Welch/CSD/coherence settings: Hann, nperseg 805, noverlap 402, linear detrend
    - _Requirements: 2.1, 2.2, 2.3, 2.5, 4.6_
  - [x] 2.3 Property tests (hypothesis, seeded)
    - **Property 1: Calibration recovers a known H**
    - **Validates: Requirements 2.1, 2.5**
    - **Property 4: Speech lag never reaches H**
    - **Validates: Requirements 2.1, 2.3, 4.6**
  - [x] 2.4 Run the full suite; commit only if pytest exits 0

- [x] 3. Lambda, the inverse, and the candidates (`wiener.py`, `reconstruct.py`)
  - [x] 3.1 Write the failing tests first (`tests/test_wiener_inverse.py`)
    - `lambda_of`: numerator is the calibration silent-segment PSD, denominator the speech Played_WAV PSD as stored (peak 0.9, not renormalized); a silent segment under 20 s, a missing segment, or a numerator taken from a speech or silent run raises; silent runs use sentence A's PSD for the denominator
    - `wiener_z`: noiseless `y = H x` with lambda near 0 and the gate open returns `x` in the band within 1e-2 relative RMS; every bin with `C < 0.5` contributes exactly zero; output is zero outside 81.25-148.75 Hz
    - `reconstruct_wiener` returns `x`, `y`, `pc1` (previous reconstruction, unchanged), `z` (Wiener, matched-filter lag), `z_fixedlag` (Wiener, saved `play_start` marker plus the median calibration lag) and `z_prev`; peak at most 0.9; the inverse shift and 40x speed-up are the existing ones
    - `fixed_lag_samples` uses no speech information (test: independent of the Played_WAV content)
    - `write_recon` accepts extra candidate keys and lists each file with its SHA-256 in the manifest; existing `test_reconstruct.py` still passes
    - Run them and record that they fail
    - _Requirements: 1.5, 4.1, 4.2, 4.3, 4.4, 4.7_
  - [x] 3.2 Implement `lambda_of`, `wiener_z` (STFT domain on the H grid), `fixed_lag_samples`, `reconstruct_wiener`; change `write_recon` to iterate `cands`
    - _Requirements: 4.1, 4.2, 4.3, 4.7_
  - [x] 3.3 Property tests (hypothesis, seeded)
    - **Property 2: Noiseless inverse recovers the input**
    - **Validates: Requirements 4.1**
    - **Property 3: The gate zeroes low-coherence bins**
    - **Validates: Requirements 4.1, 4.4**
    - **Property 5: Lambda numerator provenance**
    - **Validates: Requirements 1.5, 4.7**
  - [x] 3.4 Run the full suite; commit only if pytest exits 0

- [x] 4. Calibration capture (`src/vibrations/calibration.py`, new; fake hardware only)
  - [x] 4.1 Write the failing tests first (`tests/test_calibration.py`)
    - `make_chirp`: sweeps 78 to 152 Hz over 20 s, 0.5 s ramps, peak 0.9, 16 kHz float32; its autocorrelation has one dominant peak inside +-3000 ms (not periodic)
    - `run_calibration` with fake hardware and a fake capture: the silent segment of at least 20 s is recorded before the first chirp, with no `play` call during it; five `play` calls in order; marks `silent`, `repeat_1` to `repeat_5` saved; raw `sensor.csv` written; manifest `kind: calibration`; surface text, volume, peak and device recorded
    - Preconditions abort before any play (wrong device, muted, unreadable volume); the volume is restored on success, exception and interrupt; an invalid capture is marked invalid
    - The calibration run is never chosen by `previous_real_run`; a calibration with a different surface, volume or peak from the speech plan is refused (Req 2.4)
    - Run them and record that they fail
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.4_
  - [x] 4.2 Implement `make_chirp` and `run_calibration` using `tone_response.Hardware`, `Capture`, `check_playback_preconditions`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_
  - [x] 4.3 Example test for Property 8, calibration part: no `play` without a saved precheck pass
    - **Property 8: No playback without the prerequisites**
    - **Validates: Requirements 1.3, 2.4, 6.3**
  - [x] 4.4 Run the full suite; commit only if pytest exits 0

- [x] 5. Software precheck (`src/vibrations/wiener_precheck.py`, new; software only)
  - [x] 5.1 Write the failing tests first (`tests/test_wiener_precheck.py`)
    - The params file (synthetic H spec, SNR, noise file paths, wrap offsets, seeds) is written and its sha256 recorded before any simulated input is built (ordering checked with a spy)
    - Any later edit of the params makes `precheck_ok` false; an SNR other than the +10 dB constant makes it false; an outcome that is not a pass makes it false
    - The negative control (pure noise through the same inverse, gate and lambda) meeting the signal rules makes the precheck fail
    - The precheck uses the simulated calibration (D1) and the precheck noise as lambda numerator, labelled "simulated; noise from saved silent captures, not the calibration silent segment"; it does not import or read a real `FrozenH`
    - The noise source lists the exact paths of the pinned silent1 and silent2 z traces; the wrap offsets and reuse are recorded (D6)
    - The sweep at +5, 0 and -5 dB writes a separate file labelled "simulated, SNR chosen"; `precheck_ok` returns the same value with and without that file; no sweep outcome changes the plan
    - No `play`, `Capture`, `osascript` or `afplay` call anywhere (recorders raise)
    - The precheck file records the sha256 of `wiener.py`, `wiener_precheck.py` and `reconstruct.py`; `precheck_ok` is false if any of those files changes after a saved pass
    - Each attempt is saved as a new file; earlier attempts are kept and never overwritten (test: two runs leave two files with distinct names and the first file unchanged)
    - Run them and record that they fail
    - _Requirements: 6.1, 6.2, 6.3, 6.5, 6.6, 6.7, 6.8_
  - [x] 5.2 Implement `synthetic_h`, the noise stream, `run_precheck`, `precheck_ok`
    - Fixed non-flat synthetic H: +6 dB bump at 100 Hz, -9 dB dip at 125 Hz, -3 dB tilt across the band, delay 12 ms and a fixed second-order all-pass (chosen values, saved first)
    - Gating SNR +10 dB; non-gating sweep +5, 0, -5 dB
    - Record the source sha256 of `wiener.py`, `wiener_precheck.py`, `reconstruct.py`; save every attempt under a new name, never overwrite
    - _Requirements: 6.1, 6.2, 6.5, 6.6, 6.7, 6.8_
  - [x] 5.3 Property tests
    - **Property 6: Precheck integrity**
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.5, 6.6, 6.7, 6.8**
    - **Property 11: The non-gating sweep cannot move the gate**
    - **Validates: Requirements 6.2, 6.3**
  - [x] 5.4 Add the `wiener-precheck` subcommand to `scripts/loopback.py` (software only)
    - Prints the gating result, the negative control and the sweep; saves everything under `runs/loopback/wiener_precheck/`
    - _Requirements: 6.1, 6.2, 6.3_
  - [x] 5.5 Run the full suite; commit only if pytest exits 0
  - [x] 5.6 **Checkpoint 1: run the software precheck, then stop**
    - Run `uv run python scripts/loopback.py wiener-precheck` (`say`, `afconvert`, `whisper-cli` only; no playback, no sensor)
    - Report: the transcripts with VAD on for A, B and silence at +10 dB, own and other WER (raw and normalized) per sentence, the signal-rules outcome on z, the negative-control transcripts and outcome, and the non-gating sweep table at +5, 0 and -5 dB. Label every line "simulated"; the sweep "simulated, SNR chosen"
    - If the gating precheck fails, report that and stop. Do not change the SNR, the synthetic H, the gate, the band or the lambda rule to obtain a pass
    - A code defect found by a failing test may be fixed; the precheck is then rerun as a new saved attempt. Report every attempt, including failed ones
    - **Stop for the user before any calibration work in task 6**
    - Outcome: first and only attempt `gate_20261203_135435_354455.json` passed at +10 dB (and at +5, 0, -5 dB in the non-gating sweep). Simulated; a code-path check only, not evidence about the real channel. User accepted the checkpoint

- [x] 5a. Compute-only `freeze` subcommand (after checkpoint 1; no hardware, no playback)
  - [x] 5a.1 Write the failing tests first (`tests/test_wiener_freeze.py`), using simulated calibration run dirs only
    - `freeze <calibration_dir>` (logic in `src/vibrations/freeze.py`, so the precheck's source hashes stay valid) reads the dir, runs `estimate_frozen_h`, saves `frozen_h.npz` with its sha256, and prints every repeat's lag, the excluded repeats with reasons, coherence per 1 Hz bin over 81.25-148.75 Hz, and the share of bins with `C >= 0.5`
    - No threshold aborts or changes the result; the gate stays 0.5; the command exits 0 after printing and does not start `wiener-run`
    - No `play`, `Capture`, `osascript`, `afplay` or `Hardware` construction (recorders raise)
    - Refuses a directory that is not `kind: calibration`
    - _Requirements: 2.1, 2.2, 2.4, 2.5_
  - [x] 5a.2 Implement `freeze` in `scripts/loopback.py` on top of `wiener.estimate_frozen_h` and `save_frozen_h`
    - _Requirements: 2.1, 2.2, 2.5_
  - [x] 5a.3 Run the full suite; commit only if pytest exits 0
  - [ ] 5a.4 **Checkpoint: stop for the user after the user's calibration run and `freeze`.** The user decides whether to continue to `wiener-run`

- [x] 6. Speech-run plumbing (only after checkpoint 1 is approved; fake hardware only)
  - [x] 6.1 Write the failing tests first (`tests/test_wiener_run.py`)
    - `prereg.json` is written before the first `play`, holds gate, band, lag window, `min_repeat_z` (8), `min_usable_repeats` (3), Welch settings, lambda rule, inverse description, the frozen-H, precheck and pinned-run hashes, the git commit and dirty flag; it is re-verified before every reconstruction; changing the gate, band, lambda rule or lag window afterward makes reconstruction refuse
    - No `play` unless the precheck pass, the frozen H, a calibration with matching surface, volume and peak, the pre-registration and the one-variable check all hold
    - The one-variable plan changes only `reconstruction` against the pinned run, and the disclosure is in every manifest
    - Every speech and silent capture is matched-filter aligned to its Played_WAV (silent runs use sentence A's), every lag recorded, and the manifest states `alignment: "supervised (matched filter on the known Played_WAV; would not exist for an unknown source)"`
    - The verdict applies the Signal_Rules to `z` only; `x`, `y`, `pc1`, `z_fixedlag` and `z_prev` are labelled exploratory and never change it
    - The report contains the lags and signed correlations for A1, A2 and B with the A1 and B nulls on the silent runs, the 1 Hz calibration coherence, the A1-vs-A2 coherence, whether A2's sign stays flipped, the 95% peak widths, and the fixed strings of Req 8
    - `wiener-run --dry-run` and `calibrate --dry-run` print the plan and files and call no hardware
    - `wiener-run` refuses without a saved `frozen_h.npz` whose sha256 matches the one in `prereg.json`
    - Run them and record that they fail
    - _Requirements: 2.4, 3.1, 3.3, 3.4, 4.4, 4.6, 5.1, 5.2, 5.3, 5.4, 7.1, 7.2, 7.3, 7.4, 8.1, 8.2, 8.3, 8.4, 8.5_
  - [x] 6.2 Extend `controlled.py` (optional `recon_fn` and `extra_manifest`; the reconstruction variable lives in `RunVariables`, not a new `ControlledPlan` field) and add `src/vibrations/wiener_run.py` (pinned previous run, disclosures, `prereg`, `report`)
    - The existing controlled-run behaviour and tests are unchanged when `recon_fn` is not given
    - _Requirements: 3.1, 3.3, 3.4, 4.4, 5.1, 5.2, 5.3, 5.4, 7.1, 7.2, 7.3, 7.4_
  - [x] 6.3 Add the `calibrate` and `wiener-run` subcommands to `scripts/loopback.py`
    - Both require `--i-am-hands-off`, refuse placeholder surfaces, support `--dry-run`, and refuse without their prerequisites
    - Tested in-process only with recorders that raise on any hardware access
    - _Requirements: 1.3, 2.4, 3.2, 6.3_
  - [x] 6.4 Example tests
    - **Property 8: No playback without the prerequisites**
    - **Validates: Requirements 1.3, 2.4, 6.3**
    - **Property 9: Pre-registration is immutable**
    - **Validates: Requirements 4.4, 5.2**
    - **Property 10: Provenance and scoring**
    - **Validates: Requirements 4.2, 4.5, 5.1, 5.3, 5.4**
  - [x] 6.5 Run the full suite; commit only if pytest exits 0

- [x] 7. Final checkpoint: hand over to the user (no playback by any task) (7.1-7.3 delivered; tests run fake hardware only, and a real `Hardware` raises under pytest)
  - [x] 7.1 Update `docs/PROJECT.md` and `.kiro/steering/structure.md` (module list), record the open decisions and the order of runs
  - [x] 7.2 Run `uv run pytest`; commit only if it exits 0
- [x] 8. Exploratory magnitude-only candidate `z_mageq` (Requirement 9, D9; fake hardware only)
  - [x] 8.1 Write the failing tests first (`tests/test_mageq.py`, additions to `tests/test_wiener_run.py` and `tests/test_wiener_freeze.py`)
    - Flat |H| leaves an in-band signal unchanged (1e-2 relative RMS); gain never exceeds +20 dB and is at least 0 dB in band; phase unchanged (117 Hz tone within 1 degree); output zero outside the band
    - Smoothing is the centred 5-bin RMS of |Frozen_H|; reference is its band maximum; a zero bin takes the cap
    - `prereg.json` contains the z_mageq settings; any difference refuses reconstruction
    - z_mageq is written, hashed and transcribed in every capture, labelled exploratory; the verdict uses z only
    - The report has the z-variants table (z, z_prev, z_fixedlag, z_mageq)
    - `freeze` prints the z_mageq gain range (min, max dB over the band, bins at the cap), report-only
    - Run them and record that they fail
    - _Requirements: 9.1-9.6_
  - [x] 8.2 Implement `src/vibrations/mageq.py`, the `wiener_run.recon_fn` wiring, the prereg fields, the report table and the `freeze` gain line; wiener.py, wiener_precheck.py, reconstruct.py and controlled.py untouched
    - _Requirements: 9.1-9.6_
  - [x] 8.3 Run the full suite; commit only if pytest exits 0
    - **Property 12**, **Property 13**
  - [x] 8.4 Confirm `precheck_ok` is still true and show the planned prereg fields with z_mageq, without calibration or playback (evidence: the precheck-hashed files are unchanged since `5f6e468` and the 13:54 gate file still validates; the Wiener-session prereg.json, written at `e6ef48a`, holds `exploratory.z_mageq` and the matching precheck hash, and wiener-run refuses without a precheck pass)
- [x] 9. Confirmatory held-out z_mageq session (Requirement 10, D10; fake hardware only)
  - [x] 9.1 Write the failing tests first (`tests/test_confirmatory.py`)
    - Content-word sets for A, B, C, D match the tokenizer; all five pairwise C/D-vs-A/B and C-vs-D intersections are empty; a planted overlap refuses the plan before any capture
    - Silent runs make no play call and keep a C-length window; C's Played_WAV is the reference only
    - The C/D code-path precheck is separate from the A/B attempt, labelled code-path only, records the `mageq.py` hash, and `cd_precheck_ok` is false if a source or param changes, the SNR differs, the outcome is not a pass, or the negative control meets the rules; the A/B `wiener_precheck/` attempt is untouched
    - `prereg.json` holds `session_type`, `primary_axis: z_mageq`, the C/D text and Played_WAV hashes, the overlap result, the C/D precheck hash, the pinned Wiener session and the z_mageq settings; any change refuses reconstruction
    - A full fake run: order `silent1, C1, C2, silent2, D`; z_mageq is primary; the verdict uses z_mageq only; the strong-signal tier is reported but never changes the verdict; x, y, pc1, z, z_prev, z_fixedlag are exploratory; an invalid capture gives "not evaluated"
    - No play without the fresh calibration, the C/D precheck, the frozen H, the overlap check, the prereg and the one-variable check; `--i-am-hands-off` and `--dry-run` behave as for wiener-run
    - The report has the fixed C/D framing, the one-variable-plus-held-out disclosure, and the stop-on-no-signal statement
    - Run them and record that they fail
    - _Requirements: 10.1-10.13_
  - [x] 9.2 Implement `src/vibrations/confirmatory.py` (content words, overlap, C/D precheck, prereg, plan, run, report), the one generic-other-sentence edit in `controlled._one_run`, and a `confirmatory-run` subcommand in `scripts/loopback.py`; wiener.py, wiener_precheck.py, reconstruct.py and mageq.py untouched
    - _Requirements: 10.1-10.13_
  - [x] 9.3 Example test for Property 14
    - **Property 14: confirmatory held-out integrity**
  - [x] 9.4 Run the full suite; commit only if pytest exits 0
    - Fixes before commit: the C/D precheck tests use a temporary cache, and an autouse fixture (`tests/conftest.py`) fails any test that changes the real `cache/loopback/`; a calibration that already holds a prereg.json or predates the saved C/D precheck pass is refused, with its age reported; a mid-run prereg failure writes a "not evaluated" summary and keeps every artifact (Req 10.11)
- [x] 10. Amendment 10A: sign-consistent primary z_mageq_sc (D10A; fake hardware only)
  - [x] 10.1 Write the failing tests first (`tests/test_signcons.py`, updates to `tests/test_confirmatory.py` and `tests/test_wiener_freeze.py`)
    - A polarity-inverted synthetic repeat recovers coherence (share of C_sc >= 0.5 at least 0.8x the unflipped reference and above the flipped Frozen_H share); a wrong-lobe repeat is realigned exactly; no-op when signs agree; tie-break; fallback flag; `corr_at_lags` equals `match_lag` at the peak
    - `freeze` writes both files, never modifies frozen_h.npz, refuses if either exists, and prints the per-repeat sign report and both shares
    - Despike: in-bound samples unchanged; a spike clipped to the bound; the despiked candidate equals `reconstruct_mageq` on the clipped band-passed z
    - The prereg holds SIGNCONS, DESPIKE, frozen_h_sc_sha256, primary z_mageq_sc and the 10.16 disclosure; any change refuses reconstruction
    - The C/D precheck gates on the unflipped case only; the flipped case is saved and reported; a flipped failure is reported and does not change `cd_precheck_ok`
    - The verdict uses z_mageq_sc only; perfect exploratory candidates with an empty z_mageq_sc give no signal observed
    - Run them and record that they fail
    - _Requirements: Amendment 10A_
  - [x] 10.2 Implement `src/vibrations/signcons.py`, the `freeze.py` and `confirmatory.py` changes, and a software-only `confirmatory-precheck` subcommand in `scripts/loopback.py`; wiener.py, wiener_precheck.py, reconstruct.py and mageq.py untouched
  - [x] 10.3 Hook edit: `guard-frozen-files` protects frozen_h_sc.npz, with a test (own commit)
  - [x] 10.4 Example test for Property 15
  - [x] 10.5 Run the full suite; commit only if pytest exits 0 (exit 0, 688 passed, 0 skipped)
  - [x] 10.6 **Stop.** Do not run the C/D precheck, calibrate, freeze or confirmatory-run (no task ran them; the user ran all four; result recorded in docs/PROJECT.md)
  - [x] 7.3 (after task 8) **Stop.** Report the commands the user runs, in this order, each with `--i-am-hands-off` and the same bed/fan surface text: `calibrate`, then `wiener-run`. State that no task ran either. Do not run them (delivered: docs/loopback/runbook_20261203.md)
- [x] Post-run follow-up (not part of 10A): give the A/B Wiener precheck tests a temporary cache via a monkeypatch in the test file
