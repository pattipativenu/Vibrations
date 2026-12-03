# Requirements Document

## Introduction

Three diagnostic probe experiments on one MacBook Air M4, drafted after the realistic software
check predicted "no signal" for the 40x controlled run because the chassis response tilts the
played band and is not inverted. They are:

1. A chassis transfer-function measurement (chirp / multisine, 40-200 Hz, repeated, 1 Hz
   resolution) with magnitude and coherence, plus a Wiener inverse used as a diagnostic
   reconstruction.
2. An extended tone sweep 300 Hz - 4 kHz to test whether higher tones alias into the sensor's
   ~0-402 Hz band.
3. Repeat-averaging as a run variable, so several captures of the same playback can be averaged.

These are drafts only. Nothing here runs. Each is a separate real run that plays audio, so each
needs the user's explicit confirmation (`--i-am-hands-off`) and changes exactly one Run_Variable
relative to the previous complete, valid real run (loopback-pipeline Req 14.3). Factor
exploration for 25 and 30 stays "approved for exploration only"; 40x remains the default. No
pass/fail wording for sweep results; real vs simulated labelled; UNVERIFIED where not measured.

The 40x controlled decision run (loopback-pipeline Req 11) comes first and is not part of this
spec.

## Glossary

- **TF**: The chassis transfer function from played audio (speaker) to accelerometer (z axis),
  magnitude `|H(f)|` and coherence `C(f)`, estimated on this device.
- **Probe_Run**: One real run of a probe experiment, with its own Run_Dir and manifest, reusing
  the loopback-pipeline capture, run-directory, provenance and scoring code.
- **Wiener_Inverse**: A diagnostic reconstruction that divides the captured spectrum by `H(f)`
  with a noise-dependent regularizer, applied only where coherence is high.
- **Repeat_Average**: Averaging N captures of the identical playback, aligned by their
  timestamps, before reconstruction.

## Requirements

### Requirement 1: Transfer-function measurement

**User Story:** As the project owner, I want the chassis transfer function measured, so that a
reconstruction can invert the response instead of leaving it uncorrected.

#### Acceptance Criteria

1. THE TF probe SHALL play a stimulus covering 40-200 Hz at the played-signal level (a linear
   chirp or a multisine), through `afplay` on the built-in speakers at the logged volume, and
   SHALL capture the accelerometer with the loopback capture code.
2. THE TF probe SHALL repeat the stimulus a configured number of times (default 5) in one run
   and SHALL align repeats by their timestamps.
3. THE TF probe SHALL estimate `|H(f)|` and the magnitude-squared coherence `C(f)` between the
   known stimulus and the z-axis capture at 1 Hz resolution across 40-200 Hz (Welch cross- and
   auto-spectra; segment length chosen for 1 Hz bins at the measured rate), and SHALL report
   them per frequency.
4. THE TF probe SHALL write the stimulus, the raw capture (`t_s,x_g,y_g,z_g`), `|H(f)|`, `C(f)`
   and the run metadata to the Probe_Run directory.
5. THE Wiener_Inverse SHALL reconstruct a held-out speech capture by dividing by `H(f)` with a
   regularizer set from the noise floor, applied only where `C(f)` exceeds a configured
   threshold (default 0.5, PROPOSAL), and SHALL be labelled "diagnostic reconstruction".
6. THE TF probe SHALL label `|H(f)|`, `C(f)` and the Wiener_Inverse UNVERIFIED for other
   devices and SHALL NOT present them as a pass/fail result.
7. THE TF probe SHALL NOT open any audio input stream or capture device and SHALL use the
   microphone never.

### Requirement 2: Extended tone sweep for aliasing

**User Story:** As the project owner, I want tones from 300 Hz to 4 kHz played, so that I can see
whether content above the sensor's Nyquist aliases into the measured band.

#### Acceptance Criteria

1. THE extended sweep SHALL play tones from 300 Hz to 4000 Hz (configured grid) through
   `afplay` at the logged volume and capture the accelerometer, reusing the tone-response code.
2. FOR ALL played tones and FOR ALL axes, THE extended sweep SHALL report the frequency and
   level of the strongest response bin below 402 Hz, so an aliased image can be seen.
3. THE extended sweep SHALL state the expected alias frequency for each tone given the measured
   sample rate (`f_alias = |f - k*fs|` for the nearest integer k) and SHALL compare it with the
   observed strongest bin.
4. THE extended sweep SHALL be diagnostic only: it SHALL NOT change the 40x default or any
   decision, and SHALL NOT use pass/fail wording.
5. THE extended sweep SHALL label every result real data with its run ID, and UNVERIFIED for
   frequencies not played.

### Requirement 3: Repeat-averaging as a run variable

**User Story:** As the project owner, I want repeat-averaging recorded as its own run variable,
so that averaging several captures is one controlled change, not a hidden one.

#### Acceptance Criteria

1. THE Pipeline SHALL add `repeat_average` (default 1) to the Run_Variables recorded in each
   manifest.
2. WHEN `repeat_average` is N > 1, THE Pipeline SHALL play the identical playback N times in one
   run, align the captures by their timestamps onto a common grid, and average them before
   reconstruction.
3. A change of `repeat_average` SHALL count as one Run_Variable change under loopback-pipeline
   Req 14.3, so a run may change repeat-averaging or another variable, not both.
4. THE Pipeline SHALL record N, the per-repeat capture files and the alignment method in the
   manifest, and SHALL label averaged results real data.
5. THE Pipeline SHALL NOT present an averaged result as proof of a general method; the scope
   statement SHALL note the number of repeats.

## Out of scope (to confirm)

- Any claim that inverting `H(f)` recovers intelligible speech: decided only by running the
  Wiener_Inverse on real captures, not by this draft.
- Learned reconstruction (AccelEve / AccEar / VibSpeech style): noted in
  `docs/loopback/candidates.md`, not part of this spec.
- Changing the 40x default: out of scope; factor exploration stays exploration only.
