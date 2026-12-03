# Requirements Document

## Introduction

This spec draft describes the next controlled experiment on one MacBook Air M4: reconstruct the
loopback captures with a coherence-gated Wiener inverse built from a separate calibration
capture, instead of the band-limit-and-shift reconstruction used so far. It is a draft only.
Nothing here runs. No audio is played and no `--i-am-hands-off` is passed until the user approves
the spec.

The motivation is the post-hoc analysis (`docs/loopback/posthoc_inverse_20261203.md`, exploratory):
on the controlled 40x run, a cross-validated Wiener inverse produced partial z-axis transcripts,
but it estimated H from one speech capture and applied it to another. This experiment removes that
circularity by estimating H only from a dedicated chirp/multisine calibration capture.

The official verdict of the controlled 40x run stays "no signal observed"; this experiment does
not change it. Playback is unchanged from that run: 40x, s = +73.75 Hz, peak 0.9, volume 100, the
same two sentences, and the same surface text (bed, soft surface, fan running). The laptop is NOT
moved to a desk in this run. Exactly one Run_Variable changes relative to the previous real run:
the reconstruction applies a coherence-gated Wiener inverse.

Rules carried from the project: 40x is fixed; no microphone; playback via `afplay` only; the agent
never passes `--i-am-hands-off` and never starts a playing command without the user's explicit
confirmation in the conversation; tests use fake hardware only; results label real vs simulated and
mark UNVERIFIED where not measured; no pass/fail wording for sweep results.

## Glossary

- **Previous_Real_Run**: the user-authorized hands-off controlled 40x run, pinned to these exact
  directories (no glob):
  - summary: `runs/loopback/20261203_123258_703669_controlled_summary`
  - silent1: `runs/loopback/20261203_122239_816656_silent1`
  - A1: `runs/loopback/20261203_122445_151074_A1`
  - A2: `runs/loopback/20261203_122645_492662_A2`
  - silent2: `runs/loopback/20261203_122844_050825_silent2`
  - B: `runs/loopback/20261203_123043_065807_B`
  Its verdict was "no signal observed". It is the baseline for the one-variable rule
  (loopback-pipeline Req 14.3). These five capture directories are the same captures the post-hoc
  analysis read; the summary directory, created last, only records the signal-rules summary.
- **Calibration_Capture**: one hands-off capture of a known stimulus (chirp or multisine) covering
  81.25-148.75 Hz, repeated N times (default N = 5) in a single run, at the same placement, volume
  and surface as the speech runs, recorded before the speech runs.
- **Frozen_H**: the transfer-function estimate `H(f) = Pxy/Pxx` and coherence
  `Cxy(f) = |Pxy|^2/(Pxx Pyy)` computed ONLY from the Calibration_Capture (x = known stimulus,
  y = z capture), then fixed. H and coherence are never estimated from A, B, or the silent runs.
- **Wiener_Reconstruction**: reconstruction of the **z axis only** that applies
  `Xhat(f) = Y(f) conj(H)/(|H|^2 + lambda(f))` using Frozen_H, only in 81.25-148.75 Hz and only
  where `Cxy(f) >= 0.5`, then the existing inverse shift (-s) and 40x speed-up. x, y and pc1 use the
  previous (band-limit-and-shift) reconstruction and are exploratory only.
- **Lambda_Rule**: `lambda(f) = (silent z noise PSD) / (PSD of the speech Played_WAV being
  reconstructed)`. The numerator SHALL be the silent segment (at least 20 s, no playback) of the
  Calibration_Capture; silent speech runs SHALL NOT supply it. It divides by the speech Played_WAV PSD, not the chirp PSD. Pre-registered and not
  retunable after transcripts.
- **Software_Precheck**: a software-only check, run and saved before any calibration or speech
  playback, that does NOT use Frozen_H. It applies a fixed non-flat synthetic H to a clean
  simulated z capture of the shifted Played_WAVs, adds saved silent-run noise at a chosen SNR, then
  inverts with the same Wiener formula, the 0.5 gate and the Lambda_Rule. It passes only if the
  Signal_Rules are met on z.
- **Wiener_Variable**: the one new Run_Variable, "reconstruction = coherence-gated Wiener inverse",
  distinguishing this run from the Previous_Real_Run.
- **Signal_Rules**: the existing rules on the primary axis z (loopback-pipeline Req 11.5): (a) both
  silent runs give 0 words with VAD on; (b) each sentence's own-sentence normalized WER strictly
  below the other; (c) each own-sentence normalized WER below 1.0.

## Requirements

### Requirement 1: Calibration capture (separate, before the speech runs)

**User Story:** As the project owner, I want the transfer function measured from a dedicated
calibration capture, so that the inverse is not trained on the speech it reconstructs.

#### Acceptance Criteria

1. THE Calibration_Capture SHALL play a known chirp or multisine covering 81.25-148.75 Hz through
   `afplay` on the built-in speakers at peak 0.9 and volume 100, and capture the accelerometer with
   the existing capture code, at the same placement and surface as the speech runs.
2. THE Calibration_Capture SHALL repeat the stimulus a configured number of times (default 5) in one
   run and SHALL record each repeat's raw capture (`t_s,x_g,y_g,z_g`) and the known stimulus WAV.
3. THE Calibration_Capture SHALL be a hands-off run requiring the user's explicit confirmation, and
   SHALL restore the output volume on every exit path.
4. THE Calibration_Capture SHALL record its surface text (bed, soft surface, fan running) and
   placement in its manifest, matching the speech runs.
5. THE Calibration_Capture SHALL include a silent segment of at least 20 s with no playback,
   recorded before the first chirp repeat, at the same placement and surface.

### Requirement 2: Frozen transfer function

**User Story:** As the project owner, I want H and coherence fixed from the calibration data alone,
so that the inverse cannot borrow information from A or B.

#### Acceptance Criteria

1. THE Frozen_H SHALL be computed only from the Calibration_Capture (x = known stimulus, y = z
   capture) with SciPy `csd`, Hann window, nperseg for ~1 Hz bins at the measured rate, 50%
   overlap, linear detrend.
2. THE Frozen_H SHALL be saved (H magnitude and phase, and coherence per 1 Hz bin over
   81.25-148.75 Hz) in the Calibration_Capture run directory before any speech reconstruction.
3. THE system SHALL NOT estimate or update H or coherence from silent1, A1, A2, silent2 or B.
4. IF the Calibration_Capture is missing, invalid, or from a different surface/placement/volume than
   the speech runs, THEN THE system SHALL refuse to run the Wiener_Reconstruction.
5. THE repeat rule SHALL be pre-registered: each chirp repeat SHALL be matched-filter aligned to
   the known stimulus (integer-sample lag, search +-3000 ms) and its lag recorded; THE system SHALL
   average `Pxy` and `Pxx` across the aligned repeats, then compute `H = Pxy_avg / Pxx_avg` and
   `Cxy` from those averaged spectra. THE system SHALL NOT average the repeat time series into any
   speech result.

### Requirement 3: Speech runs with identical playback

**User Story:** As the project owner, I want the playback unchanged from the controlled run, so that
the only difference is the reconstruction.

#### Acceptance Criteria

1. THE speech runs SHALL be silent1, A1, A2, silent2, B at 40x, s = +73.75 Hz, peak 0.9, volume 100,
   the same two sentences, and the same surface text as the Previous_Real_Run.
2. THE system SHALL NOT move the laptop to a desk or change the surface for this run.
3. THE one-variable check SHALL confirm that the only counted change from the Previous_Real_Run is
   the Wiener_Variable, and SHALL refuse the plan otherwise (loopback-pipeline Req 14.3). THE
   one-variable statement SHALL read: "A Calibration_Capture was taken before the speech runs. The surface text is identical to the Previous_Real_Run's recorded text; placement beyond that text was not logged, so unchanged placement is the user's statement, UNVERIFIED."
4. THE playback preconditions, volume restore, capture validity checks and provenance SHALL behave
   as in the controlled run.

### Requirement 4: Coherence-gated Wiener reconstruction

**User Story:** As the project owner, I want the captures reconstructed with the frozen inverse, so
that the speech runs are scored under a pre-registered procedure.

#### Acceptance Criteria

1. THE Wiener_Reconstruction SHALL apply `Xhat(f) = Y(f) conj(H)/(|H|^2 + lambda(f))` with Frozen_H
   to the **z axis only**, in 81.25-148.75 Hz and only where `Cxy(f) >= 0.5`, then the existing
   inverse shift and 40x speed-up.
2. THE x, y and pc1 candidates SHALL use the previous (band-limit-and-shift) reconstruction,
   unchanged, and SHALL be labelled exploratory only.
3. THE Lambda_Rule SHALL be `lambda(f) = (silent z capture PSD) / (speech Played_WAV PSD being
   reconstructed)`, dividing by the speech Played_WAV PSD and not the chirp PSD, fixed before the
   run and NOT retuned after transcripts are seen.
4. THE gate (0.5), the band (81.25-148.75 Hz), the Lambda_Rule and the lag window SHALL be
   pre-registered in the run manifest before transcription and SHALL NOT be changed afterward.
5. THE transcription SHALL be VAD-on and SHALL receive only reconstruction output (provenance).
6. BEFORE Wiener_Reconstruction, each speech and silent capture SHALL be matched-filter aligned to
   its Played_WAV (integer-sample lag, search +-3000 ms), with silent runs using sentence A's
   Played_WAV as the timing reference only. THE system SHALL record every lag, and that lag SHALL
   NOT update H or coherence.
7. THE numerator of the Lambda_Rule SHALL be the silent segment of the Calibration_Capture
   (Requirement 1.5). IF that segment is missing, THEN THE system SHALL refuse the
   Wiener_Reconstruction. Silent speech runs SHALL NOT supply the lambda numerator. THE
   Lambda_Rule, the 0.5 gate and the band SHALL NOT be retuned after transcripts.

### Requirement 5: Pre-registered verdict on z

**User Story:** As the project owner, I want the existing signal rules applied on z after the Wiener
reconstruction, decided by a procedure fixed in advance.

#### Acceptance Criteria

1. THE system SHALL apply the Signal_Rules on the primary axis z after the Wiener_Reconstruction and
   SHALL report "signal observed" or "no signal observed" per those rules.
2. THE primary axis z and the Signal_Rules SHALL be declared in the run plan before the first
   playback.
3. Non-primary candidates (x, y, pc1), which use the previous reconstruction, SHALL be reported as
   exploratory only.
4. THE report SHALL compute own-vs-other normalized WER for A1, A2 and B, and the A1/A2 repeat
   agreement without a threshold.

### Requirement 6: Software-only pre-check before any playback

**User Story:** As the project owner, I want the Wiener chain validated in software before any
audio is played, so that playback time is not spent on an inverse that fails even on clean data.

#### Acceptance Criteria

1. BEFORE any calibration or speech playback, THE system SHALL run a Software_Precheck that does
   NOT use Frozen_H: it SHALL apply a fixed non-flat synthetic H to a clean simulated z capture of
   the shifted Played_WAVs, add saved silent-run noise at a chosen SNR, then invert with the same
   Wiener formula, the 0.5 coherence gate and the Lambda_Rule. It passes only if the Signal_Rules
   are met on z.
2. THE Software_Precheck SHALL save its inputs, settings, chosen SNR and outcome, labelled
   simulated.
3. IF no saved Software_Precheck pass exists for these settings, THEN THE system SHALL refuse all
   calibration and speech playback.
4. THE Calibration_Capture SHALL be a prerequisite of the speech runs, NOT a second changed
   Run_Variable: the speech plan SHALL change only the Wiener_Variable relative to the pinned
   Previous_Real_Run, SHALL keep the bed/fan surface text, and SHALL NOT move the laptop.
5. THE synthetic H, the chosen SNR and the noise source SHALL be written to the saved precheck file
   before the Software_Precheck runs, and SHALL NOT be changed after its outcome is seen.
6. THE Software_Precheck SHALL include a negative control: pure noise passed through the same
   inverse, gate and Lambda_Rule SHALL NOT meet the Signal_Rules on z.
7. IF the negative control meets the Signal_Rules, THEN THE Software_Precheck SHALL count as failed.
8. THE Software_Precheck noise source SHALL be the silent1 and silent2 z traces of the
   Previous_Real_Run, listed by exact path in the saved precheck file before the precheck runs. In
   the Software_Precheck only, THE Lambda_Rule numerator SHALL be that precheck noise; the real
   run's Lambda_Rule numerator remains the Calibration_Capture silent segment (Requirements 1.5
   and 4.7). THE Software_Precheck output SHALL be labelled "simulated; noise from saved silent
   captures, not the calibration silent segment".

### Requirement 7: Diagnostics (not gates)

**User Story:** As the project owner, I want the alignment and coherence diagnostics recorded, so
that the result can be read with its timing and stability caveats.

#### Acceptance Criteria

1. THE report SHALL record, as diagnostics only, the matched-filter peak lag and signed correlation
   for A1, A2 and B against their known shifted WAVs, with the A1/B WAVs as nulls on the silent runs.
2. THE report SHALL record coherence by 1 Hz bin over 81.25-148.75 Hz for the calibration capture and
   the A1-vs-A2 coherence.
3. THE report SHALL record whether A2's matched-filter correlation sign stays flipped relative to A1
   and B (it was negative in the post-hoc analysis).
4. THE diagnostics SHALL NOT change the pre-registered verdict.

### Requirement 8: Honest framing

**User Story:** As a reader, I want the limits stated with the result.

#### Acceptance Criteria

1. THE report SHALL state that phase is coarse: the matched-filter 95% peak width was 12.42 ms and
   the sensor sample period ~1.242 ms exceeds a tenth of a 100 Hz cycle, so H phase is not a
   calibrated physical phase estimate.
2. THE report SHALL state that this is one session, bed and fan not varied, and that success on one
   session is not proof of a general method.
3. THE report SHALL label every item real vs simulated and UNVERIFIED where not measured, and SHALL
   NOT use pass/fail wording for any tone-sweep or calibration quantity.
4. THE result of this run SHALL NOT retroactively change the controlled 40x verdict ("no signal
   observed"); it stands as its own run.
5. THE report SHALL state, with the one-variable statement: "A Calibration_Capture was taken before the speech runs. The surface text is identical to the Previous_Real_Run's recorded text; placement beyond that text was not logged, so unchanged placement is the user's statement, UNVERIFIED."

### Requirement 9: Exploratory magnitude-only candidate z_mageq

**User Story:** As the project owner, I want a magnitude-only equalized z reported beside the
pre-registered z, so that the effect of equalization can be seen without changing the verdict.

#### Acceptance Criteria

1. THE system SHALL produce an exploratory candidate `z_mageq` from the same z segment as z (cut at
   the same matched-filter lag; supervised alignment, as disclosed). In 81.25-148.75 Hz its STFT
   (Hann, nperseg 805, noverlap 402) SHALL be multiplied by a real, non-negative gain G(f). Outside
   that band the STFT SHALL be set to zero. The phase SHALL NOT be changed. No coherence gate and no
   Lambda_Rule SHALL be applied. The existing inverse shift (-s) and 40x speed-up SHALL follow.
2. G(f) SHALL be min(H_ref / |H_s(f)|, 10), where |H_s| is the magnitude of Frozen_H smoothed by a
   centred 5-bin RMS on the Frozen_H grid (about 5 Hz), and H_ref is the maximum of |H_s| over
   81.25-148.75 Hz. G therefore lies between 0 dB and +20 dB in the band. Bins with low coherence
   SHALL receive this gain, not zero.
3. THE z_mageq settings (smoothing, cap, reference, band, no gate, no lambda, phase unchanged,
   alignment, label) SHALL be written to prereg.json before the first speech playback. IF any of
   them differs at reconstruction, THEN THE system SHALL refuse reconstruction (as Requirement 4.4).
4. z_mageq SHALL be labelled "exploratory, magnitude-only; not the pre-registered z" and SHALL NOT
   enter the verdict, which SHALL use z (Wiener) only.
5. THE report SHALL show z_mageq in one table with z (primary, for reference), z_prev and z_fixedlag:
   per capture, the VAD-on transcript, VAD segment count, own and other WER (raw and normalized) for
   sentence runs, and word count for silent runs.
6. THE z_mageq settings SHALL NOT be retuned after transcripts are seen, and Frozen_H SHALL NOT be
   re-estimated for it.

### Requirement 10: Confirmatory held-out session with z_mageq primary

**User Story:** As the project owner, I want one pre-registered, held-out sentence session that uses
z_mageq as the primary reconstruction, so that its result can be evaluated independently of the A/B
transcripts already seen.

#### Acceptance Criteria

1. THE Confirmatory_Session SHALL use `z_mageq` as its only primary axis, with the unchanged D9
   settings (|Frozen_H| magnitude, centred 5-bin RMS smoothing, maximum-in-band reference, 0 to
   +20 dB gain, no coherence gate, no lambda, phase unchanged, supervised matched-filter lag, the
   existing -73.75 Hz inverse shift and 40x speed-up). No setting SHALL be tuned after calibration,
   freeze output or transcripts are seen.
2. THE Confirmatory_Session SHALL use exactly these held-out source sentences, used in neither the
   Previous_Real_Run nor the 20261203 Wiener session:
   - C: "Copper lanterns glowed beside quiet gardens after the evening rain."
   - D: "Three silver kites circled above distant rivers at dawn."
   The capture order SHALL be `silent1`, `C1`, `C2`, `silent2`, `D`.
3. `silent1` and `silent2` SHALL play no audio at all. Each silent capture SHALL keep a playback-
   length analysis window equal to C's Played_WAV duration from its saved play-start marker, and
   SHALL make no audio-playing call. C's Played_WAV SHALL be the known timing and lambda-denominator
   reference only; it SHALL NOT be played in either silent run.
4. Before any playback, THE system SHALL normalize A, B, C and D to lowercase alphabetic tokens and
   form content-word sets by excluding the fixed function-word set {a, an, and, as, at, be, beside,
   but, by, for, from, in, into, is, it, of, on, or, over, the, to, under, with, above, across,
   against, after}. It SHALL report the content-word sets and the pairwise intersections of C with D,
   C with A, C with B, D with A, and D with B, and SHALL refuse the plan before playback if any of
   those intersections is nonempty.
5. THE Confirmatory_Session SHALL take a fresh Calibration_Capture before the speech captures with
   the same chirp, repeats, silent segment, peak 0.9, volume 100, 40x, +73.75 Hz, 81.25-148.75 Hz
   band, Welch/STFT Hann 805/402 linear detrend and MIN_REPEAT_Z = 8. The same bed/fan surface text
   SHALL be used; unchanged placement remains the user's statement, UNVERIFIED.
6. THE system SHALL run and save a separate simulated z_mageq code-path precheck for C/D before the
   fresh calibration or any speech playback, using the fixed synthetic H, the saved silent-run noise
   source, the +10 dB gating SNR, the gate, the band, the lambda procedure and a pure-noise negative
   control. It SHALL simulate silent1, C1, C2, silent2, D, apply the C/D rules of Criteria 9 and 10
   to simulated z_mageq, and be labelled "simulated, z_mageq code-path only; not evidence about the
   real channel." The existing A/B Wiener precheck attempt SHALL NOT be overwritten, relabelled or
   reused as the C/D precheck.
7. THE system SHALL refuse the speech run before playback if the fresh calibration is incomplete,
   has fewer than three usable repeats, differs in recorded surface, volume or peak, lacks
   frozen_h.npz, lacks an immutable preregistration, lacks a valid saved C/D z_mageq code-path
   precheck, or fails the content-word-overlap check. Calibration coherence and the z_mageq gain
   range SHALL be reported but SHALL NOT select, reject, replace or tune a calibration.
8. THE preregistration SHALL be written before the first speech playback and SHALL record: the exact
   C/D text, the normalized content-word sets and the pairwise-overlap result; the SHA-256 of each
   C/D Played_WAV; all primary z_mageq settings; all unchanged capture, alignment, Welch/STFT, band,
   lag, calibration-repeat and signal-rule constants; the fresh calibration and frozen-H hashes; the
   C/D code-path precheck path and hash; the pinned 20261203 Wiener session; and the git commit and
   dirty state. It SHALL be re-verified before every reconstruction, which SHALL refuse on any change.
9. THE Confirmatory_Session SHALL call the primary result **signal observed** only if, on VAD-on
   z_mageq: (a) both silent transcripts have zero normalized words; (b) each of C1, C2 and D has
   own-sentence normalized WER strictly below its other-sentence normalized WER; and (c) each own
   normalized WER is strictly below 1.0. Otherwise the primary result SHALL be **no signal observed**.
10. THE report SHALL also state a separately computed tier, **strong signal**, true when own-sentence
    normalized WER is at most 0.5 for at least two of C1, C2 and D. This tier SHALL be reported beside
    the primary result and SHALL NOT replace it; it MAY be true even when the primary result is no
    signal observed because another rule failed.
11. IF any capture is invalid or cannot be reconstructed under the immutable preregistration, THEN the
    Confirmatory_Session SHALL be **not evaluated**, retain all saved artifacts and state the reason.
12. C1/C2 normalized repeat agreement SHALL be reported without a threshold and SHALL NOT alter the
    result. Calibration coherence, chirp-repeat signs, lags, z_mageq gain, x/y/pc1, Wiener z, z_prev
    and z_fixedlag are diagnostic only.
13. THE report SHALL label this result as real and confirmatory on held-out C/D text, state that a
    signal-observed result (including the strong-signal tier) supports but does not prove a general
    method, and retain the prior 20261203 Wiener z verdict of "no signal observed" and its exploratory
    z_mageq outcome unchanged. IF the primary result is no signal observed, THEN the plan SHALL be to
    stop and report no signal observed, not to start or propose another session.

## Out of scope (to confirm)

- Moving the laptop to a rigid desk: a separate future run, one variable at a time.
- Averaging repeats into a single reconstructed result: the repeats calibrate H and its coherence;
  per-repeat captures may be reported, but averaging into a "result" is out of scope here.
- Learned reconstruction (AccelEve / AccEar / VibSpeech style): noted in
  `docs/loopback/candidates.md`, not part of this spec.
- Changing 40x, the shift, the peak or the volume: out of scope; this run changes only the
  reconstruction.
