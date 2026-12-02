# Requirements Document

## Introduction

This spec covers three diagnostic, non-hardware-deciding pieces of Phase 0 feasibility work for the vibrations project: (1) a tone-response sweep that labels which frequencies in 10-300 Hz visibly reach the accelerometer on this device, (2) arithmetic that computes a minimum slowdown factor and a frequency shift from a measured band, and (3) a software-only test that a frequency shift and its inverse round-trip on audio. None of this decides whether the project continues; that decision belongs to the thin slice with controls, which is outside this spec. Deadline: Dec 4, 2026, 2:00 PM PT.

## Glossary

- **Tone_Sweep**: The component that runs preconditions, plays tones via `afplay`, captures sensor data, and writes run artifacts (`src/vibrations/tone_response.py`, `scripts/tone_sweep.py`).
- **Freqmap**: The component that computes `min_slowdown`, `band_shift`, and performs `freq_shift` (`src/vibrations/freqmap.py`).
- **Labelling_Margins**: The reporting margins (`snr_local_dB >= 10` and `snr_base_dB >= 6`, PROPOSAL) used only to mark a frequency as "visibly responds" in the report.
- **Sensor_Capture**: The in-process accelerometer capture built on `macimu==0.2.0` with `decimation=1`.
- **Run_Artifact**: The CSV (`t_s,x_g,y_g,z_g`) and JSON metadata file written for one sweep run.
- **Fixed_Factor**: The slowdown factor 40x, defined as a fixed constant in `.kiro/steering/tech.md`.
- **Speech_Band**: The input band `[speech_lo, speech_hi]` in Hz used by the F computation. The default 300-3000 Hz is a PROPOSAL, not a fact.
- **Metadata_Fields**: The JSON field list defined once in Acceptance Criterion 12.2.
- **Band**: `[f_lo, f_hi]`, the longest run of consecutive labelled grid points for one axis, with width `W = f_hi - f_lo`.

## Requirements

### Requirement 1: Playback precondition checks

**User Story:** As the person running the tone sweep, I want the sweep to refuse to play tones under the wrong audio conditions, so that a run is never silently invalid.

#### Acceptance Criteria

1. THE Tone_Sweep SHALL detect the output device as the default output device reported by `system_profiler SPAudioDataType`, using its device name and its Transport value.
2. WHEN a default output device is detected AND it does not have Transport "Built-in" and the device name `expected_device` (default "MacBook Air Speakers"), THE Tone_Sweep SHALL abort before any playback with an error that names the detected device name and Transport, including for external displays, AirPlay, Bluetooth, USB, and headphones.
3. WHEN the output is muted, THE Tone_Sweep SHALL abort before playing any tone.
4. WHEN the output volume cannot be read, THE Tone_Sweep SHALL abort before playing any tone.
5. IF a precondition check fails, THEN THE Tone_Sweep SHALL NOT switch the output device or unmute automatically.
6. THE Tone_Sweep report SHALL label the device detection of Acceptance Criterion 1.1 as UNVERIFIED for Mac models other than Mac16,13.
7. IF no default output device is detected, THEN THE Tone_Sweep SHALL abort before any playback with the error "no default output device detected", and SHALL NOT report it as a transport mismatch.

### Requirement 2: No microphone or input capture

**User Story:** As the project owner, I want a hard guarantee that no microphone or audio input stream is ever opened, so that the hard rule in `tech.md` cannot be violated by accident.

#### Acceptance Criteria

1. THE Tone_Sweep SHALL use `afplay` as the only mechanism for audio output.
2. THE Tone_Sweep SHALL NOT open any audio input stream or capture device, including `sounddevice`, `pyaudio`, `AVCaptureDevice`, or `ffmpeg -f avfoundation`.
3. THE Freqmap SHALL NOT open any audio input stream or capture device.
4. WHERE an automated check of `src/` and `scripts/` is run, THE Tone_Sweep test suite SHALL verify that none of the known input APIs listed in Acceptance Criterion 2.2 appear in those directories, excluding only the definition file `src/vibrations/forbidden_inputs.py`, which lists the forbidden API names.
5. THE Tone_Sweep test suite SHALL specify the scan exclusion as the explicit path constant `SCAN_EXCLUDE = ("src/vibrations/forbidden_inputs.py",)` and SHALL verify that a forbidden API name placed in any other file under `src/` or `scripts/` is flagged.

### Requirement 3: Sensor access without sudo

**User Story:** As the person running the tone sweep, I want sensor access to work without elevated privileges, so that the sweep runs the same way as the earlier Phase 0 scripts.

#### Acceptance Criteria

1. WHEN Sensor_Capture starts, THE Tone_Sweep SHALL attempt sensor access without sudo first.
2. WHERE the in-process patch of `macimu.os.geteuid` is applied, THE Tone_Sweep SHALL apply it only within the running process, SHALL document the patch in code comments or docstring, and SHALL document it in `README.md`, stating that no sudo is needed on this device (MacBook Air M4, macOS 26.7.4) and that `macimu==0.2.0` checks `geteuid`.
3. IF `macimu` raises `PermissionError` after the patch is applied, THEN THE Tone_Sweep SHALL report that the in-process patch did not apply and SHALL NOT suggest running with sudo.
4. IF the sensor is unavailable, THEN THE Tone_Sweep SHALL raise a sensor-missing error before any tone is played.

### Requirement 4: Tone sweep execution and capture

**User Story:** As the person running the tone sweep, I want a repeatable sweep over 10-300 Hz with silent baselines, so that the response can be measured consistently.

#### Acceptance Criteria

1. WHEN a sweep run starts, THE Tone_Sweep SHALL record a silent baseline segment before playing any tone and a silent baseline segment after playing the last tone.
2. FOR ALL frequencies in the configured sweep list, THE Tone_Sweep SHALL play one tone per frequency, in order, and SHALL record the sensor data captured during each tone's playback window as a distinct named segment.
3. WHEN a sweep run completes or is interrupted, THE Tone_Sweep SHALL restore the output volume to its value before the run.
4. IF `afplay` fails, or the run is interrupted, or any exception occurs during the sweep, THEN THE Tone_Sweep SHALL stop the sensor capture, restore the previous output volume, and mark the partial run artifact as incomplete.
5. WHEN a sweep run completes, THE Tone_Sweep SHALL write a Run_Artifact containing a CSV with columns `t_s,x_g,y_g,z_g` and a JSON file containing the Metadata_Fields.

### Requirement 5: Sensor data validity checks

**User Story:** As the person analyzing a sweep run, I want invalid sensor data to be flagged instead of analyzed, so that labels are never computed from bad data.

#### Acceptance Criteria

1. IF no sensor samples arrive within 5 seconds of capture start, THEN THE Tone_Sweep SHALL mark the run invalid and SHALL NOT analyze it.
2. IF the measured sample rate differs from the configured `expected_fs_hz` (default 805 Hz) by more than the configured `fs_tolerance` (default 0.05, a fraction of `expected_fs_hz`), THEN THE Tone_Sweep SHALL mark the run invalid and SHALL NOT analyze it. The default reflects a rate of about 804.9 Hz measured on this device only.
3. IF any computed sample interval is nonpositive, THEN THE Tone_Sweep SHALL raise a sensor-data error and SHALL NOT analyze the run.

### Requirement 6: Per-tone, per-axis response labelling

**User Story:** As the person reading the sweep report, I want each tone and axis labelled by measured response, so that I can see which frequencies visibly reach the sensor.

#### Acceptance Criteria

1. FOR ALL tone frequencies and FOR ALL axes (x, y, z), THE Tone_Sweep SHALL estimate the PSD with `scipy.signal.welch` on the series regridded to the measured sample rate, using segment length 2048 samples, overlap 1024 samples, a Hann window, and linear detrend, and SHALL compute `pk` as the maximum PSD within ±1 PSD bin of the bin nearest the tone frequency, `local` as the median PSD in the f±10 Hz neighborhood excluding f±2 Hz and below 1 Hz, and `base_max` as the maximum PSD at the same bins across both baseline windows.
2. THE Tone_Sweep SHALL analyze, for each tone, the 15 s dwell segment with 3 s trimmed at each end (9 s analyzed), and, for each baseline, the 20 s baseline segment with 3 s trimmed at each end (14 s analyzed).
3. FOR ALL tone frequencies and FOR ALL axes, THE Tone_Sweep SHALL compute `snr_local_dB = 10 log10(pk / local)` and `snr_base_dB = 10 log10(pk / base_max)`.
4. FOR ALL tone frequencies and FOR ALL axes, THE Tone_Sweep SHALL label the frequency as "visibly responds" on that axis WHEN `snr_local_dB >= 10` AND `snr_base_dB >= 6` (Labelling_Margins), and SHALL NOT label it as responding otherwise.
5. THE Tone_Sweep SHALL report harmonics at 2f and 3f separately from the response label at f, and SHALL NOT count a harmonic as a response at f.
6. THE Tone_Sweep SHALL report x, y, and z axes separately and SHALL NOT average across axes.
7. IF a reporting margin is not met for a frequency or for the whole sweep, THEN THE Tone_Sweep SHALL continue to completion and SHALL NOT treat the unmet margin as a failure that stops the sweep or any other step in the project.
8. WHEN the extra run at amplitude 0.3 completes, THE Tone_Sweep SHALL record it as its own Run_Artifact and SHALL report, for each frequency and axis, `snr_local_dB` at amplitude 0.9, `snr_local_dB` at amplitude 0.3, and their difference (0.9 minus 0.3) in dB, as diagnostic information only and never as a gate.

### Requirement 7: Band identification from labelled points

**User Story:** As the person reading the sweep report, I want the responding band identified from the labels, so that the width W can feed the slowdown-factor computation.

#### Acceptance Criteria

1. FOR ALL per-axis label sequences, THE Tone_Sweep SHALL identify the band for that axis as the longest run of consecutive labelled grid points, with `f_lo` and `f_hi` set to the first and last frequency of that run.
2. IF no frequency is labelled as responding on an axis, THEN THE Tone_Sweep SHALL return no band for that axis and SHALL NOT substitute a default value for `W`, `f_lo`, or `f_hi`.
3. WHEN no frequency is labelled as responding on any axis, THE Tone_Sweep SHALL report "no frequency visibly responds at these margins" and SHALL NOT compute `F_min` or a shift.
4. THE Tone_Sweep SHALL report the widest single-axis band and, separately, the union of labelled points across axes.
5. FOR ALL axes with a band, THE Tone_Sweep SHALL compute `F_min` and the shift `s` from that axis's own band, and FOR ALL axes without a band SHALL report "no band" and SHALL NOT compute or substitute any value for that axis.


### Requirement 8: Minimum slowdown factor computation

**User Story:** As the person planning the thin slice, I want the minimum slowdown factor computed arithmetically from a measured band, so that I know whether the fixed 40x factor is sufficient.

#### Acceptance Criteria

1. WHEN a band width `W > 0` and a Speech_Band `[speech_lo, speech_hi]` are given as input parameters, THE Freqmap SHALL compute `F_min = (speech_hi - speech_lo) / W` from those parameters, and SHALL use the default 300-3000 Hz (PROPOSAL) only when no Speech_Band is given.
2. IF `W <= 0` is given to the minimum-slowdown computation, THEN THE Freqmap SHALL raise a validation error.
3. THE Freqmap SHALL treat `F_min` as a lower bound only, and SHALL NOT present it as a recommendation to change the Fixed_Factor.
4. IF a computed or requested factor other than the Fixed_Factor is to be used, THEN THE Freqmap SHALL require explicit user approval before that factor is used, per `tech.md`.

### Requirement 9: Frequency shift computation

**User Story:** As the person planning the thin slice, I want a frequency-shift offset computed from the measured band and a chosen factor, so that the slowed speech band can be mapped inside the responding band.

#### Acceptance Criteria

1. WHEN `f_lo`, `f_hi`, a factor `F`, and a speech band `[speech_lo, speech_hi]` are given AND `(speech_hi - speech_lo) / F <= f_hi - f_lo`, THE Freqmap SHALL compute a shift `s` such that `[speech_lo/F + s, speech_hi/F + s]` lies inside `[f_lo, f_hi]`.
2. IF `(speech_hi - speech_lo) / F > f_hi - f_lo`, THEN THE Freqmap SHALL raise a band-too-narrow error reporting the required `F_min`.
3. WHERE the shift mode is "center", THE Freqmap SHALL compute `s = (f_lo + f_hi)/2 - (speech_lo + speech_hi) / (2F)`.
4. WHERE the shift mode is "low", THE Freqmap SHALL compute `s = f_lo - speech_lo / F`.
5. IF the factor `F` is not finite or `F <= 0`, THEN THE Freqmap SHALL raise an invalid-factor error and SHALL NOT compute a shift.
6. IF `speech_lo <= 0` or `speech_hi <= 0` or `speech_lo >= speech_hi`, THEN THE Freqmap SHALL raise an invalid-band error and SHALL NOT compute a shift.
7. THE Freqmap SHALL perform the validations of Acceptance Criteria 9.5 and 9.6 before any shift computation.


### Requirement 10: Frequency-shift round-trip correctness

**User Story:** As the person validating the shift implementation, I want a software-only test that a shift and its inverse round-trip, so that I can trust the shift before it is used on real audio.

#### Acceptance Criteria

1. WHEN `freq_shift` is applied to a signal `x` at sample rate `fs` with offset `s_hz`, THE Freqmap SHALL produce a signal whose spectral peak is moved by `s_hz` relative to the peak of `x`.
2. WHEN `freq_shift` is applied with offset `s_hz` and the result is shifted again with offset `-s_hz`, THE Freqmap SHALL produce a signal matching the original `x` within a stated tolerance, excluding edge samples, for content that remains inside `(0, fs/2)` before and after shifting.
3. WHEN a two-tone input with components at `f1` and `2*f1` is shifted by a nonzero `s_hz`, THE Freqmap SHALL produce a result in which the two components are no longer in a 2:1 ratio.
4. THE Freqmap round-trip test SHALL run without any hardware, microphone, or `afplay` call.

### Requirement 11: Verified-versus-unverified labelling

**User Story:** As a reader of the sweep report, I want every reported number labelled by how it was obtained, so that nothing is claimed beyond what was measured on this device.

#### Acceptance Criteria

1. THE Tone_Sweep SHALL label every frequency in 10-300 Hz that was not played and measured in the current run as UNVERIFIED in the report.
2. THE Tone_Sweep SHALL label `W`, `f_lo`, `f_hi`, `F_min`, and `s` as UNVERIFIED until a band is produced by a sweep run.
3. THE Tone_Sweep report SHALL state how an UNVERIFIED item can be checked.
4. THE Tone_Sweep SHALL NOT present any reporting-margin label as a pass/fail result for the project.
5. THE Tone_Sweep SHALL NOT present any band as a pass/fail result for the project.
6. THE Tone_Sweep SHALL NOT present any factor recommendation as a pass/fail result for the project.

### Requirement 12: Run artifact format

**User Story:** As the person analyzing sweep results later, I want run artifacts saved in a consistent format, so that later tooling can read them.

#### Acceptance Criteria

1. THE Tone_Sweep SHALL write the per-sample CSV with columns `t_s,x_g,y_g,z_g`, with `t_s` as the sensor timestamp in seconds.
2. THE Tone_Sweep SHALL write a JSON metadata file for each run containing exactly these Metadata_Fields: `kind`, `audio_before`, `audio_used`, `volume`, `tone_sr`, `amplitude`, `dwell_s`, `freqs`, `segs` (segment name to start and end index), `n`, `sensor_fs_hz`, `macimu`, `decimation`, `model`, and `status_reason` (null for a complete, valid run; otherwise the text reason the run is incomplete or invalid). The run status is carried by `kind`: `tone_sweep` (complete and valid), `tone_sweep_incomplete`, or `tone_sweep_invalid`.
3. THE Tone_Sweep SHALL write both the CSV and JSON files to a run-specific location under `runs/`.
