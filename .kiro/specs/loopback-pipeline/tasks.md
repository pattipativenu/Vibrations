# Implementation Plan: loopback-pipeline

40x fixed, 16 kHz, no microphone, resampling only, `afplay` only. No playback until the software control (task 6) meets the signal rules for the same settings. Tone-sweep results are never described as pass/fail. Deadline: Dec 4, 2026, 2:00 PM PT.

Property-based tests use `hypothesis` (dev dependency, approved). Each one is written with the module it tests.

- [x] 1. Source, slowing, band-limit, shift and cache (evidence: subtasks 1.1-1.2)
  - [x] 1.1 Implement `src/vibrations/source.py` (evidence: `5031a96`; `src/vibrations/source.py`; `tests/test_source.py`)
    - `make_source` (say -r wpm, afconvert to 16 kHz mono), 12-word cap before any audio
    - `slow` (resample_poly x40, no time-stretch), `bandlimit` (7.5-75 Hz, D1), `make_played` (shift +s via `freqmap.freq_shift`, peak 0.9)
    - `s` computed with `freqmap.band_shift` from Shift_Params; a hard-coded `s` that differs is refused; recompute when either band changes; `require_factor_approval` for F != 40
    - Caches: Slowed_WAV by text/wpm/factor; Played_WAV by text/wpm/factor/s with SHA-256 recorded and checked on reuse
    - `estimate_runtime_s`
    - Unit tests with a fake `say`/`afconvert` runner
    - No-microphone scan covers the new module
    - _Requirements: 1.1, 1.2, 1.4, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 3.1, 3.2, 3.4, 3.5, 3.6, 3.7_
  - [x] 1.2 Property tests: slow length, slow divides frequency, no clipping of Played_WAV (evidence: `test_p1_slow_length`, `test_p2_slow_divides_frequency`, `test_p4_played_never_clips`)
    - **Property 1: Slow length**
    - **Validates: Requirements 2.2**
    - **Property 2: Slow divides frequency**
    - **Validates: Requirements 2.3, 2.4**
    - **Property 4: No clipping** (Played_WAV part)
    - **Validates: Requirements 3.4**

- [x] 2. Reconstruction (evidence: subtasks 2.1-2.4)
  - [x] 2.1 Implement `src/vibrations/reconstruct.py` (evidence: `cde4bbc`; `src/vibrations/reconstruct.py`)
    - `ReconParams` (s, f_lo, f_hi, `sweep_bandlimit` default on, speech edges default 7.5-75 Hz)
    - `reconstruct`: regrid, DC removal, band-limit [f_lo, f_hi], shift -s, speech band-limit, pc1, cubic resample, x40 relabel, peak 0.9
    - `write_recon`: one WAV per candidate (x, y, z, pc1), each with SHA-256 in the Run_Dir manifest
    - _Requirements: 5.1, 5.2, 5.3, 5.5, 5.7, 5.8, 5.9_
  - [x] 2.2 Example test: shift and exact inverse (Property 3) (evidence: `test_p3_recon_peak_at_40g`, `test_p3_wrong_inverse_falls_outside_tolerance`)
    - 90 s clean simulated capture at 804.9 Hz; recon peak at 40 g within one Recon_WAV bin for g = 10, 37.3, 60 Hz
    - Wrong inverse with d = +-0.1, +-0.5 Hz and a sign error must fall outside the tolerance
    - **Property 3: Shift and exact inverse**
    - **Validates: Requirements 3.5, 5.2, 5.3, 5.4**
  - [x] 2.3 Example test: regression against `scripts/slice.py` (evidence: `test_p8_matches_slice_reconstruct` (`cde4bbc`))
    - s = 0, `sweep_bandlimit` off, speech edges 3-190 Hz, on `runs/slice/A1/sensor_raw.npy`; max abs difference <= 1e-6; skip if the file is absent
    - **Property 8: Regression against slice.py**
    - **Validates: Requirements 5.6, 5.8, 5.9**
  - [x] 2.4 Property test: no clipping of Recon_WAV (evidence: `test_p4_recon_never_clips`)
    - **Property 4: No clipping** (Recon_WAV part)
    - **Validates: Requirements 5.5**

- [x] 3. Transcription and provenance (evidence: subtasks 3.1-3.2)
  - [x] 3.1 Implement `src/vibrations/transcribe.py` (evidence: `b5cce71`; `src/vibrations/transcribe.py`)
    - Flags as in `tech.md`; raw text saved, no correction; VAD count from "Final speech segments after filtering"; missing line -> None and noted; VAD-off labelled "diagnostic"
    - Provenance: path inside `run_dir/recon/`, listed in the manifest with matching SHA-256; otherwise `ProvenanceError` before any subprocess
    - Tests with a fake runner
    - _Requirements: 6.1, 6.2, 7.1, 7.2, 7.3, 7.4_
  - [x] 3.2 Property test: provenance (evidence: `test_p6_any_unlisted_file_is_rejected` (`b5cce71`))
    - **Property 6: Provenance**
    - **Validates: Requirements 6.1, 6.2**

- [x] 4. Scoring and signal rules (evidence: subtasks 4.1-4.3)
  - [x] 4.1 Implement `src/vibrations/scoring.py` (evidence: `7d08ac3`; `src/vibrations/scoring.py`)
    - `norm`, `wer` (empty -> 1.0, jiwer, uncapped), `score` (own/other, raw/normalized), normalization rule logged
    - `signal_rules`: rules (a), (b) strict, (c) on the Primary_Axis only; other candidates only under "exploratory"; silent runs report word counts, no WER
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 11.3, 11.4, 11.5, 11.8_
  - [x] 4.2 Property test: WER bounds (evidence: `test_p5_identical_is_zero_and_empty_is_one`, `test_p5_insertions_uncapped`)
    - **Property 5: WER bounds**
    - **Validates: Requirements 8.3, 8.4, 8.5**
  - [x] 4.3 Property test: signal rules (ties never meet rule b, including two empty transcripts) (evidence: `test_p7_tie_never_meets_rule_b`, `test_p7_two_empty_transcripts_tie`)
    - **Property 7: Signal rules**
    - **Validates: Requirements 11.3, 11.5, 11.8, 11.10**

- [x] 5. Run directories and run variables (evidence: subtask 5.1)
  - [x] 5.1 Implement `src/vibrations/runs.py` (evidence: `2a1dd66`; `src/vibrations/runs.py`; `tests/test_runs.py`)
    - `new_run_dir` (real/simulated label), manifest writer with all Req 10.1 fields, incomplete runs kept with reason
    - `RunVariables`, `previous_real_run` (last complete valid real run, else the `runs/slice/` baseline: s 0, peak 0.9, volume 100, surface "unknown")
    - `changed_variables`, `check_one_variable`; "unknown -> value" recorded as not counted, with the caveat text (D2)
    - Empty surface text refused
    - Shift_Params with sweep run ID, amplitude, axis and band recorded in every Run_Dir, labelled "derived from one sweep per amplitude"
    - _Requirements: 3.3, 10.1, 10.2, 10.3, 14.3, 14.4, 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7_

- [x] 6. Software-only shifted control (no hardware) (evidence: subtasks 6.1-6.3)
  - [x] 6.1 Implement `src/vibrations/swcontrol.py` and `scripts/loopback.py swcontrol` (evidence: `94a86ee`; `src/vibrations/swcontrol.py`; `tests/test_swcontrol.py`)
    - Played_WAV (shifted) sampled at real timestamps of `runs/slice/A1` (A, silence) and `runs/slice/B` (B), on z, x = y = 0 (D3); capture path recorded
    - Same reconstruction, transcription and scoring as a real run; outputs labelled "simulated", files prefixed `sw_`
    - Rules (b), (c) on one A and one B run; rule (a) on one silent input; A1/A2 value skipped; report states this
    - Outcome saved under the gate key (Shift_Params, sentences, wpm, factor, Played_WAV SHA-256s, capture path)
    - Test: no `afplay`, sensor or `osascript` call
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.6, 9.7, 9.8_
  - [x] 6.2 Checkpoint: run the software control and stop (evidence: saved outcomes in `runs/loopback/sw_gate/` (signal observed); report in `docs/loopback/factor_and_realistic_compute.md` step 2d (`f9071c4`))
    - Run `uv run python scripts/loopback.py swcontrol` and report the transcripts, WERs and rules outcome, labelled simulated. Stop for the user before any playback
    - Done after task 6.3, so the candidates document is ready with the report
  - [x] 6.3 Candidate explanations document (alongside task 6.1, before the 6.2 report) (evidence: `b99b94c`; `docs/loopback/candidates.md`)
    - Write `docs/loopback/candidates.md`: the five candidates in order, each with its software or no-playback check, and the Req 13 diagnostic numbers by reference
    - Req 13 diagnostic itself already done: `scripts/slice_energy_diag.py`, output `docs/phase0/slice_energy_diagnostic.md` (commit 56a82bf)
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7, 14.1, 14.2_

- [x] 7. Controlled real run (after task 6.2 and user approval) (evidence: subtasks 7.1-7.3)
  - [x] 7.1 Implement `scripts/loopback.py controlled` (evidence: `e2670e9`, `534da38`; `cmd_controlled` in `scripts/loopback.py`)
    - Plan: Shift_Params, Run_Variables, Primary_Axis z declared before playback; `gate_ok` and `check_one_variable` required before `play`
    - Per run: preconditions, volume 100 and restore, "microphone: OFF", Do Not Disturb warning, 3 s countdown, capture with baseline, validity checks, reconstruction, transcription, scoring
    - Order silent1, A1, A2, silent2, B; silent runs play silence of sentence A's Played_WAV length
    - Summary: signal rules on z, A1/A2 normalized WER without threshold, exploratory candidates, scope statement, one-variable caveat, "not proof of a general method" if signal observed
    - Tests with fake hardware: no `play` without the gate; refused plan with two changed variables
    - _Requirements: 1.3, 4.1, 4.2, 4.3, 4.4, 4.5, 11.1, 11.2, 11.6, 11.7, 11.9, 12.1, 12.2, 12.3_
  - [x] 7.2 Example test: gate and one-variable rule (evidence: `test_gate_closed_refuses_before_any_play`, `test_build_plan_is_one_change_from_slice`)
    - **Property 9: Gate and one-variable rule**
    - **Validates: Requirements 9.5, 14.3**
  - [x] 7.3 Checkpoint: user runs the controlled run hands-off (evidence: `runs/loopback/20261203_123258_703669_controlled_summary` (real, complete, no signal observed); cited in `docs/PROJECT.md`)
    - User supplies the surface text. Report paths, validity and the summary. Stop
