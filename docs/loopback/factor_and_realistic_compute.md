# Factor arithmetic and software checks (compute only, no playback)

All numbers below are computed or simulated on one MacBook Air M4. No playback and no sensor
were used to produce them. The 40x controlled run (the decision test) is the only playback
step and is not run here. Bands and shifts are derived from one sweep per amplitude; they are
not pass/fail results.

## Step 2c: minimum factor and shift (compute only)

0.9 sweep z band 50-180 Hz (W = 130 Hz); speech band 300-3000 Hz (PROPOSAL); F_min = 20.77
(`freqmap.min_slowdown`). `band_shift` centre mode:

| F | fits | s_center (Hz) | shifted speech band (Hz) | slowed width (Hz) |
|---|---|---|---|---|
| 20 | no | - | - | 135.0 (needs F >= 20.77) |
| 25 | yes | +49.00 | 61.00-169.00 | 108.0 |
| 30 | yes | +60.00 | 70.00-160.00 | 90.0 |
| 40 | yes | +73.75 | 81.25-148.75 | 67.5 |

## Step 2d: clean software control (simulated, whisper only)

Shifted Played_WAV sampled at the real timestamps of `runs/slice/A1` (A, silence) and
`runs/slice/B` (B), on z, no noise. Same reconstruction, transcription and scoring as a real
run. Signal rules on z.

| F | s (Hz) | result | A own-norm WER | B own-norm WER | silent words |
|---|---|---|---|---|---|
| 25 | +49.00 | signal observed | 0.125 | 0.143 | 0 |
| 30 | +60.00 | signal observed | 0.125 | 0.143 | 0 |
| 40 | +73.75 | signal observed | 0.125 | 0.143 | 0 |

Transcripts (z), identical across factors: A "green bicycle leaned against the old fence."
(drops "The"); B "Seven purple umbrellas drifted across the harbour." ("harbour" spelling).

## Step 3: realistic software check (simulated / SNR chosen, diagnostic only, never a gate)

Played_WAV shaped by the z-axis response from the 0.9 sweep (`snr_base_dB`, linear
interpolation in dB between grid points; **assumes a linear response, UNVERIFIED**), mixed
with noise from `runs/slice/silent1` at chosen in-band SNRs. Signal rules on z.

| F | +10 dB | +5 dB | 0 dB | -5 dB |
|---|---|---|---|---|
| 25 | no signal | no signal | no signal | no signal |
| 30 | no signal | no signal | no signal | no signal |
| 40 | no signal | no signal | no signal | no signal |

Transcripts were empty or junk ("Oh.", "") on z at every SNR and factor. Silent inputs gave
0 words throughout (rule a held; rules b and c did not).

Probe to separate shaping from noise (factor 40, near-clean): at +40 dB and +20 dB SNR the
shaped signal still did not transcribe (A "Oh.", B ""). So in this model the response shaping,
not the added noise, is what breaks transcription. This is a property of the linear-response
model applied as a spectral filter (it attenuates the speech spectrum to the response peak
near 100 Hz); it is UNVERIFIED against a real shifted playback, which only the controlled run
and later real runs can test.

Artifacts: `runs/loopback/realistic/F{25,30,40}.json` and per-run dirs under
`runs/loopback/` (git-ignored), all labelled "simulated" / "SNR chosen".
