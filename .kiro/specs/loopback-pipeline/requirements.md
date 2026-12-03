# Requirements Document

## Introduction

This spec builds the end-to-end loopback pipeline on one MacBook Air (Apple M4, Mac16,13, macOS 26.7.4): typed text, `say`, slow 40x by resampling, a constant frequency shift up, playback through the built-in speakers, accelerometer capture, reconstruction with the exact inverse shift, speed-up to 16 kHz, whisper.cpp, and scoring. It adds a software-only shifted control that must succeed before any playback, and silent and different-sentence controls on the device.

The shift is new compared with the earlier 40x thin slice, which played the slowed band (7.5-75 Hz) unshifted, mostly below the frequencies that visibly responded in the tone sweep. The shift is derived from one sweep per amplitude (`docs/phase0/tone_sweep_report.md`): run `run_20261202_185643_a0.9`, axis z, band 50-180 Hz measured on a 10 Hz grid, `s_center = +73.75 Hz`, which places the slowed band at 81.25-148.75 Hz. The factor stays at the fixed 40x.

The real-device controlled run (Requirement 11) is the project's decision test. Tone-sweep labels, bands and the shift are descriptions of one sweep and are never presented as pass/fail results. Deadline: Dec 4, 2026, 2:00 PM PT.

## Glossary

- **Pipeline**: The components in `src/vibrations/` that run the steps of this spec, driven by a CLI script.
- **Fixed_Factor**: 40x, a fixed constant (`.kiro/steering/tech.md`).
- **Output_Rate**: 16 kHz, a fixed constant for all WAVs given to Whisper and for the source and slowed WAVs.
- **Source_WAV**: `say` output for the typed text, mono, Output_Rate.
- **Slowed_WAV**: Source_WAV slowed by the Fixed_Factor by resampling.
- **Shift_Params**: The constant shift `s` in Hz with its provenance: sweep run ID, amplitude, axis, `f_lo`, `f_hi`, speech band. Default: `s = +73.75 Hz` from run `run_20261202_185643_a0.9`, axis z, band 50-180 Hz, speech band 300-3000 Hz (PROPOSAL). The default `s` depends on both the proposed speech band and the 0.9 sweep's z band; it is valid only while both are unchanged.
- **Played_WAV**: Slowed_WAV shifted up by `s` with `freqmap.freq_shift`, then peak-normalized to the Playback_Peak.
- **Playback_Peak**: 0.9 of full scale, the amplitude used in the 0.9 sweep.
- **Playback_Volume**: Output volume 100, the volume used in both sweeps.
- **Primary_Axis**: z, the axis the shift was derived from. Declared before any run; other candidates (x, y, pc1) are diagnostic only.
- **Reconstruction**: Regrid sensor samples onto a uniform grid from their timestamps, remove DC, band-limit to `[f_lo, f_hi]`, shift down by `-s`, band-limit to the slowed speech band, treat the result as audio sped up by the Fixed_Factor, write a WAV at Output_Rate. The steps of `scripts/slice.py` (`uniform_grid`, `band_signal`, `to_16k`, `reconstruct_to_wav`) are ported once into `src/vibrations/reconstruct.py`; `scripts/slice.py` stays unchanged.
- **Recon_WAV**: A WAV written by Reconstruction and recorded in its run manifest.
- **Sentence_Set**: Sentence A "The green bicycle leaned against the old fence" and sentence B "Seven purple umbrellas drifted across the harbor", spoken at 170 words per minute.
- **Run_Dir**: One directory per run under `runs/loopback/<timestamp>_<label>/`.
- **Normalization_Rule**: Lowercase, strip punctuation, collapse whitespace, applied identically to reference and transcript.
- **Software_Control**: The pipeline with playback and capture replaced by sampling Played_WAV at real sensor timestamps from a saved capture. No hardware.
- **Signal_Rules**: The decision rules in Requirement 11.5, judged on the Primary_Axis only and declared before the run.
- **Previous_Real_Run**: The last complete, valid real run before the planned one. Incomplete or invalid runs do not count.
- **Sweep_Bandlimit**: A switch in the Reconstruction that enables (default) or disables the band-limit to `[f_lo, f_hi]`.
- **Run_Variables**: The settings that may differ between real runs: shift `s`, sweep band, speech band, playback band-limit (D1, `[speech_lo/F, speech_hi/F]`), factor, Playback_Peak, Playback_Volume, surface and placement.
- **Factor_Exploration_Approval**: The user's approval (2026-12-02) to explore factors other than 40, recorded as "approved for exploration; 40x remains the default".

## Requirements

### Requirement 1: Fixed constants and hard rules

**User Story:** As the project owner, I want the fixed constants and the no-microphone rule enforced in code, so that no run silently departs from them.

#### Acceptance Criteria

1. THE Pipeline SHALL slow and speed up by the Fixed_Factor 40 and SHALL write every Source_WAV, Slowed_WAV, Played_WAV and Recon_WAV at Output_Rate 16000 Hz.
2. IF a factor other than the Fixed_Factor is requested, THEN THE Pipeline SHALL refuse to run unless explicit user approval is passed (`freqmap.require_factor_approval`).
3. THE Pipeline SHALL use `afplay` as the only audio output and SHALL NOT open any audio input stream or capture device.
4. THE Pipeline source files SHALL pass the existing no-microphone scan (`tests/test_forbidden_inputs.py`).
5. WHERE a factor other than 40 is used, THE Pipeline SHALL record the Factor_Exploration_Approval text in the Run_Dir manifest and SHALL label the run "exploration".
6. THE controlled run (Requirement 11) SHALL use the Fixed_Factor 40 and SHALL refuse any other factor.

### Requirement 2: Source and slowing

**User Story:** As the person running the pipeline, I want typed text turned into a slowed WAV by resampling, so that every frequency is divided by 40.

#### Acceptance Criteria

1. WHEN text is given, THE Pipeline SHALL generate the Source_WAV with `say -r <wpm>` and convert it to mono Output_Rate.
2. THE Pipeline SHALL slow the Source_WAV by resampling with factor 40, so that the Slowed_WAV has 40 times the number of samples of the Source_WAV within 1 sample.
3. THE Pipeline SHALL NOT use any pitch-preserving time-stretch.
4. WHEN a tone at frequency f is slowed, THE Pipeline SHALL produce a Slowed_WAV whose spectral peak is at f/40 within one FFT bin.
5. IF the text has more than 12 words, THEN THE Pipeline SHALL refuse it before generating audio.
6. WHEN a run is about to start, THE Pipeline SHALL print the estimated runtime (Slowed_WAV duration plus countdown, baseline, tail and transcription time) before any playback.
7. WHEN a Slowed_WAV for the same text, words-per-minute and factor already exists, THE Pipeline SHALL reuse it instead of regenerating it.

### Requirement 3: Frequency shift up before playback

**User Story:** As the person running the pipeline, I want the slowed speech shifted into the band where the sensor responded, so that playback uses frequencies the sweep labelled.

#### Acceptance Criteria

1. THE Pipeline SHALL create the Played_WAV by band-limiting the Slowed_WAV to `[speech_lo/F, speech_hi/F]` (7.5-75 Hz for the default speech band), applying `freqmap.freq_shift` with the Shift_Params `s`, then peak-normalizing to the Playback_Peak 0.9.
2. THE Pipeline SHALL compute `s` with `freqmap.band_shift` from the Shift_Params band and the Fixed_Factor, and SHALL NOT accept a hard-coded `s` that differs from that computation.
3. THE Pipeline SHALL record the Shift_Params, including the sweep run ID, amplitude, axis and band, in every Run_Dir and SHALL label them "derived from one sweep per amplitude".
4. THE Played_WAV SHALL have no sample with absolute value above 1.0.
5. WHEN a tone at slowed frequency g is shifted, THE Pipeline SHALL produce a Played_WAV whose spectral peak is at g + s within one FFT bin.
6. WHEN the speech band or the sweep band `[f_lo, f_hi]` in the Shift_Params differs from the default (300-3000 Hz, PROPOSAL; 50-180 Hz from the 0.9 sweep, axis z), THE Pipeline SHALL recompute `s` with `freqmap.band_shift` and SHALL NOT reuse `s = +73.75 Hz`.
7. THE Pipeline SHALL cache each Played_WAV under a key of text, words-per-minute, factor and `s`, SHALL record the SHA-256 hash of the Played_WAV when it is written, and SHALL reuse a cached Played_WAV only WHEN its current SHA-256 hash equals the recorded hash.

### Requirement 4: Playback preconditions and capture

**User Story:** As the person running the pipeline, I want playback to run only on the built-in speakers at the fixed volume, so that a run is never silently invalid.

#### Acceptance Criteria

1. WHEN a real run starts, THE Pipeline SHALL check playback preconditions with `tone_response.check_playback_preconditions` and SHALL abort before playback on any failure.
2. THE Pipeline SHALL set the output volume to the Playback_Volume 100 for playback and SHALL restore the previous volume on completion, error or Ctrl-C.
3. WHEN a real run starts, THE Pipeline SHALL print "microphone: OFF", warn to enable Do Not Disturb, and count down 3 seconds before capture.
4. THE Pipeline SHALL capture with `tone_response.Capture` (macimu==0.2.0, decimation 1, in-process geteuid patch, no sudo), record a baseline before playback, and save all raw timestamps and x, y, z samples in the Run_Dir.
5. IF no sensor samples arrive within 5 seconds, or the measured sample rate is outside `expected_fs_hz` (default 805 Hz) by more than `fs_tolerance` (default 0.05), or any sample interval is nonpositive, THEN THE Pipeline SHALL mark the run invalid and SHALL NOT transcribe it.

### Requirement 5: Reconstruction with the exact inverse shift

**User Story:** As the person analysing a run, I want the sensor signal turned back into 16 kHz audio with the shift undone, so that Whisper receives audio at the original frequencies.

#### Acceptance Criteria

1. THE Reconstruction SHALL regrid sensor samples onto a uniform grid at the measured sample rate using their timestamps.
2. THE Reconstruction SHALL remove DC, band-limit to `[f_lo, f_hi]` of the Shift_Params, apply `freqmap.freq_shift` with `-s`, then band-limit to `[speech_lo/40, speech_hi/40]`.
3. THE Reconstruction SHALL treat the result as audio sped up by the Fixed_Factor and write it at Output_Rate.
4. WHEN a tone at played frequency g + s is reconstructed, THE Reconstruction SHALL produce a Recon_WAV whose spectral peak is at g x 40 within the tolerance stated in the design.
5. THE Reconstruction SHALL peak-normalize each Recon_WAV to at most 0.9 and SHALL produce no sample with absolute value above 1.0.
6. WHERE `s = 0`, the Sweep_Bandlimit switch is off, and the speech band-limit edges are set to 3-190 Hz (the `band_signal` defaults of `scripts/slice.py`), THE Reconstruction SHALL produce the same output as `scripts/slice.py` `reconstruct_to_wav` on the same input, within the tolerance stated in the design.
7. THE Reconstruction SHALL write one Recon_WAV per candidate (x, y, z, pc1) and record each in the Run_Dir manifest.
8. THE Reconstruction SHALL provide a Sweep_Bandlimit switch that, when off, skips the band-limit to `[f_lo, f_hi]`; the switch SHALL default to on, and every Run_Dir manifest SHALL record its value.
9. THE Reconstruction SHALL take the speech band-limit edges as parameters, defaulting to `[speech_lo/40, speech_hi/40]`, and every Run_Dir manifest SHALL record the edges used.

### Requirement 6: Provenance

**User Story:** As the project owner, I want Whisper to receive only sensor-derived audio, so that a transcript can never come from the source audio.

#### Acceptance Criteria

1. THE Pipeline SHALL pass to Whisper only Recon_WAV files that are listed in the manifest of their Run_Dir.
2. IF any other file, including a Source_WAV, Slowed_WAV or Played_WAV, is passed to the transcribe function, THEN THE Pipeline SHALL raise a provenance error and SHALL NOT start Whisper.

### Requirement 7: Transcription

**User Story:** As the person analysing a run, I want local Whisper output kept raw, so that the score reflects what Whisper produced.

#### Acceptance Criteria

1. THE Pipeline SHALL run `whisper-cli` (whisper.cpp v1.9.6) with `ggml-large-v3`, `--vad -vm ggml-silero-v5.1.2.bin`, `-bs 5 -bo 5 -l en -nt`.
2. THE Pipeline SHALL save the raw transcript and the VAD segment count parsed from "Final speech segments after filtering" for each Recon_WAV.
3. THE Pipeline SHALL NOT correct, edit or filter the transcript text.
4. WHERE a VAD-off transcription is also run, THE Pipeline SHALL label it "diagnostic" and SHALL NOT use it in Signal_Rules.

### Requirement 8: Scoring against the right and wrong sentences

**User Story:** As the person reading results, I want each transcript scored against its own sentence and the other sentence, so that a lucky match is distinguishable from signal.

#### Acceptance Criteria

1. FOR ALL Recon_WAV transcripts of sentence runs, THE Pipeline SHALL compute WER with `jiwer` against the run's own sentence and against the other sentence of the Sentence_Set.
2. THE Pipeline SHALL report each WER both raw and after the Normalization_Rule, and SHALL log the Normalization_Rule in the Run_Dir.
3. WHEN the transcript is empty, THE Pipeline SHALL score WER as 1.0.
4. THE Pipeline SHALL NOT cap WER, so values above 1.0 from insertions are reported as computed.
5. WHEN the transcript equals the reference, THE Pipeline SHALL report WER 0.
6. FOR ALL silent-control transcripts, THE Pipeline SHALL report the word count and SHALL NOT compute a WER.

### Requirement 9: Software-only shifted control

**User Story:** As the project owner, I want the shifted chain checked in software first, so that playback time is not spent on a chain that cannot work even with a clean signal.

#### Acceptance Criteria

1. THE Software_Control SHALL take the Played_WAV, sample it at the real timestamps of a saved capture from this device, place it on the Primary_Axis, and pass the result through the same Reconstruction, transcription and scoring code as a real run.
2. THE Software_Control SHALL run sentence A, sentence B and a silent input of the same length as sentence A.
3. THE Software_Control SHALL label every output "simulated" and SHALL write its files with the prefix `sw_`.
4. THE Software_Control SHALL apply Signal_Rules (b) and (c) to its one run of sentence A and its one run of sentence B, and rule (a) to its one silent input, on the Primary_Axis, SHALL skip the A1/A2 repeat-agreement value, and SHALL save the outcome with the Shift_Params.
5. IF no saved Software_Control outcome satisfying the Signal_Rules exists for the same Shift_Params, Sentence_Set, words-per-minute, Fixed_Factor, Played_WAV content (identified by a SHA-256 hash of each Played_WAV) and real-timestamp source file, THEN THE Pipeline SHALL refuse to start any playback.
6. THE Software_Control SHALL NOT call `afplay`, the sensor, or any subprocess other than `say`, `afconvert` and `whisper-cli`.
7. THE Software_Control SHALL use the shifted Played_WAV, never the unshifted Slowed_WAV, and SHALL use timestamps read from a saved real capture file, never a synthetic time grid; it SHALL record the path of that capture file.
8. THE Software_Control report SHALL state that rule (a) was applied to one silent input instead of two and that the A1/A2 repeat-agreement value was not computed.

### Requirement 10: Run directories

**User Story:** As the person analysing results later, I want each run saved on its own, so that a crash does not lose earlier runs.

#### Acceptance Criteria

1. THE Pipeline SHALL write each run to its own Run_Dir containing: the typed text and words-per-minute, the Shift_Params, audio state before and during the run, raw sensor CSV (`t_s,x_g,y_g,z_g`), sample count, duration, measured sample rate, per-axis baseline noise (standard deviation in mg), the manifest of Recon_WAVs, transcripts, VAD segment counts, WERs, timings, model identifier, the Run_Variables record (Requirement 15), and the run status with its reason.
2. WHEN a run fails or is interrupted, THE Pipeline SHALL keep the Run_Dir with the status "incomplete" and the reason.
3. THE Pipeline SHALL label each Run_Dir "real" or "simulated".

### Requirement 11: Controlled real-device run (decision test)

**User Story:** As the project owner, I want one controlled run on the device with the shift, so that I can tell signal from Whisper hallucination.

#### Acceptance Criteria

1. WHEN the controlled run is started, THE Pipeline SHALL run, in this order: silent1, A1, A2, silent2, B, at the Playback_Peak 0.9 and the Playback_Volume 100, with the same Shift_Params for all five.
2. THE silent runs SHALL play digital silence of the same duration as the Played_WAV of sentence A through the same steps.
3. THE Pipeline SHALL declare the Primary_Axis z in the run plan before the first playback and SHALL apply the Signal_Rules to the Primary_Axis only.
4. THE Pipeline SHALL report x, y and pc1 results as diagnostic only.
5. THE Pipeline SHALL report "signal observed" only WHEN all of these hold on the Primary_Axis (Signal_Rules): (a) both silent runs give 0 words with VAD on; (b) for each of A1, A2 and B, the normalized WER against its own sentence is strictly lower than against the other sentence, so a tie does not meet rule (b); (c) for each of A1, A2 and B, the normalized WER against its own sentence is below 1.0. Otherwise THE Pipeline SHALL report "no signal observed" and list which rule did not hold.
6. THE Pipeline SHALL report the normalized WER between the A1 and A2 transcripts as a repeat-agreement value, without a threshold.
7. THE Pipeline SHALL state the scope with every result: loopback self-test, one MacBook Air M4, one sentence pair, one speaking rate, shift derived from one sweep per amplitude.
8. IF a non-primary candidate (x, y or pc1) meets the Signal_Rules or scores better than the Primary_Axis after the run, THEN THE Pipeline SHALL report it as "exploratory only" and SHALL NOT report it as the result of the run.
9. WHEN the result is "signal observed", THE Pipeline SHALL state that it covers one device, one session and one sweep per amplitude, and that it is not proof of a general method.
10. THE Pipeline test suite SHALL include a case where the own-sentence and other-sentence normalized WERs are equal (including two empty transcripts, both scored 1.0) and SHALL verify that rule (b) is not met.

### Requirement 12: Wording about sweep results

**User Story:** As a reader, I want sweep-derived inputs described as measurements of one sweep, so that they are not mistaken for test outcomes.

#### Acceptance Criteria

1. THE Pipeline SHALL NOT describe any tone-sweep label, band or shift as passing, failing, or a gate.
2. THE Pipeline SHALL label every number derived from the sweep with its run ID and as "derived from one sweep per amplitude".
3. THE Pipeline SHALL label every item not measured on this device as UNVERIFIED with how to check it.

### Requirement 13: No-playback diagnostic of the earlier slice

**User Story:** As the project owner, I want the saved recordings measured before any new playback, so that the next run is chosen from data instead of guesses.

#### Acceptance Criteria

1. WHEN the diagnostic is run, THE Pipeline SHALL read only saved files (`runs/slice/{silent1,A1,A2,silent2,B}/sensor_raw.npy`, `runs/slice/slowed_A.wav`, `runs/slice/slowed_B.wav`, and the sweep artifacts in `runs/tone_sweep/`) and SHALL NOT call `afplay`, the sensor or `osascript`.
2. THE Pipeline SHALL define the playback window of each slice recording as starting 5 s after its first timestamp (the `BASE_S` baseline of `scripts/slice.py`) and lasting the `playback_s` value in its `result.json`, and SHALL label this window "approximate, +-0.1 s" because `scripts/slice.py` did not save playback indices.
3. FOR ALL five slice recordings and FOR ALL axes, THE Pipeline SHALL compute band power as the Welch PSD (settings of `tone_response.window_psd`) summed over each of 7.5-75 Hz, 7.5-85 Hz and 50-180 Hz in the playback window.
4. FOR ALL played slice runs (A1, A2, B), THE Pipeline SHALL report each band power in dB relative to the mean of the two silent runs (silent1, silent2) for the same axis and band, and SHALL also report the two silent runs' values relative to their mean.
5. FOR the slowed A and B files, THE Pipeline SHALL compute signal energy from the PSD over all frequencies above DC up to the Nyquist frequency, split into below 50 Hz, 50-180 Hz and above 180 Hz, as percentages that sum to 100% within rounding.
6. THE Pipeline SHALL label every number in the diagnostic "real data" with its source file, and SHALL report the numbers without interpretation.
7. THE Pipeline SHALL run the diagnostic and save its output in `docs/` before the first new real playback.

### Requirement 14: Ordered candidate explanations

**User Story:** As the project owner, I want candidate explanations tested one at a time in a fixed order, so that each real run answers one question.

#### Acceptance Criteria

1. THE Pipeline documentation SHALL list these candidate explanations in this order: (i) slowed speech energy below 50 Hz, where the sweep showed no labelled response; (ii) the frequency shift; (iii) a lower or narrower speech band; (iv) placement or surface; (v) level and nonlinearity at volume 100 (the 0.9 vs 0.3 differences were mostly below the linear 9.5 dB, unexplained).
2. FOR ALL candidate explanations, THE Pipeline documentation SHALL name a software or no-playback check that is run before any real run addressing that candidate.
3. WHEN a real run is planned, including the controlled run, THE Pipeline SHALL refuse the plan IF it changes more than one Run_Variable relative to the Previous_Real_Run.
4. THE Pipeline SHALL treat the earlier unshifted 40x slice (`runs/slice/`, shift 0, no playback band-limit, Playback_Peak 0.9, Playback_Volume 100 as logged in its `result.json`) as the Previous_Real_Run of the first controlled run, so that the controlled run changes the shift and the playback band-limit together, counted as one change.
5. WHEN the Previous_Real_Run has `s = 0`, THE Pipeline SHALL record changes of `f_lo`, `f_hi`, `speech_lo` and `speech_hi` as provenance of `s` and SHALL NOT count them; WHEN `s` is nonzero in both runs, THE Pipeline SHALL count them.
6. WHEN `s` changes from 0 to a nonzero value, THE Pipeline SHALL list the playback band-limit as changed together with `s` and count both as one change; otherwise a playback band-limit change SHALL count on its own.

### Requirement 15: Run variable record

**User Story:** As the person reconstructing the method later, I want each real run's settings recorded, so that the sequence of changes can be traced.

#### Acceptance Criteria

1. THE Pipeline SHALL record in each Run_Dir manifest the Run_Variables: shift `s`, sweep band `[f_lo, f_hi]`, speech band, playback band-limit, factor, Playback_Peak, Playback_Volume, and a free-text surface and placement description entered by the user.
2. THE Pipeline SHALL record in each Run_Dir manifest the path of the Previous_Real_Run and the names of the Run_Variables that differ from it.
3. IF the surface and placement description is empty, THEN THE Pipeline SHALL refuse to start the run. The value "unknown" is accepted and recorded as UNVERIFIED.
4. THE Pipeline SHALL take the surface and placement description from the user; for the first controlled run it SHALL be the same text the user gives for the sweep setup.
5. WHERE a Run_Variable was not logged for an earlier run (the surface and placement of `runs/slice/` and of both sweep runs), THE Pipeline SHALL record it as UNVERIFIED and SHALL record the user's later description of it as "recalled, not logged".
6. THE Pipeline SHALL record the surface and placement of `runs/slice/` and of both sweep runs as "unknown" (UNVERIFIED), because no description was logged or supplied.
7. WHEN a Run_Variable changes from "unknown" to a value, THE Pipeline SHALL NOT count it as a change for Requirement 14.3, SHALL record it in the manifest as "<name>: unknown -> <value>, not counted, UNVERIFIED", and SHALL state in every report that claims only one variable changed that this claim excludes the change from "unknown", that the shift and the playback band-limit changed together where Requirement 14.6 applies, and which fields were recorded as provenance of `s`.

### Requirement 16: Realistic software check (diagnostic only)

**User Story:** As the project owner, I want the software control repeated with a measured response shape and real noise, so that I can see how much margin the chain has before spending playback time.

#### Acceptance Criteria

1. THE Pipeline SHALL shape the Played_WAV with the z-axis amplitude response estimated from the 0.9 sweep (`run_20261202_185643_a0.9`, tone amplitude minus baseline, linear interpolation in dB between grid points), and SHALL label the response "derived from one sweep per amplitude, assumes a linear response".
2. THE Pipeline SHALL add noise taken from the real recordings `runs/slice/silent1` and `runs/slice/silent2` on all three axes, with the signal on z only.
3. FOR ALL chosen SNRs of +10, +5, 0 and -5 dB (z axis, in the shifted played band), THE Pipeline SHALL run sentence A, sentence B and silence through the same reconstruction, transcription and scoring code as a real run and SHALL report the Signal_Rules outcome per SNR.
4. THE Pipeline SHALL label every output "simulated" and "SNR chosen", and SHALL also report the SNR implied by the estimated response and the noise as an estimate (UNVERIFIED, linear assumption).
5. THE realistic check SHALL NOT be used as the gate of Requirement 9.5 and SHALL NOT write to the gate directory.
6. THE realistic check SHALL run for factor 40 first, then for each factor that fits the 0.9 z band.

## Out of scope (to confirm)

- Equalization of the playback signal to the measured sweep response. The sweep response is not flat: on z at 0.9, +37.3 dB vs the local floor at 100 Hz but +22.0 dB at 50 Hz with only +7.9 dB vs baseline. The sweep gives SNR margins, not a calibrated gain curve, so an equalizer needs a further measurement. It is the natural follow-up if the first shifted run is poor.
- Batch mode, the pilot benchmark (5 sentences, 1 rate) and the replay dashboard: later specs.
- Shift parameters from the 0.3 run or from axes x and y: reported, not used.
