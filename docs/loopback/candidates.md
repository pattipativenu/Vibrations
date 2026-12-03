# Candidate explanations for the earlier 40x slice result (Req 14)

Tested one at a time, in this order. Each candidate has a software or no-playback check that runs before any real run addressing it. A real run changes one Run_Variable relative to the previous complete, valid real run (Req 14.3). Numbers below are copied from the cited files; this page draws no conclusions beyond them.

Earlier result being explained: the unshifted 40x slice (`runs/slice/`, volume 100, peak 0.9) gave empty VAD-on transcripts for every candidate of every run (`docs/phase0/results.md`, `runs/slice/whisper_regen_20261202.txt`).

## (i) Slowed speech energy below 50 Hz, where the sweep showed no labelled response

- Measured (real data, `docs/phase0/slice_energy_diagnostic.md`): `slowed_A.wav` 95.82% of energy below 50 Hz, 4.18% in 50-180 Hz; `slowed_B.wav` 98.60% and 1.40%. Sweep at 0.9: 10-40 Hz unlabelled on every axis (`docs/phase0/tone_sweep_report.md`).
- Slice sensor band power vs mean of the silent runs, z, 7.5-75 Hz: A1 +3.09 dB, A2 +1.30 dB, B -3.10 dB; silent runs -1.14 and +0.90 dB.
- No-playback check: done (Req 13 diagnostic above).
- Software check: the software-only shifted control (task 6.2), which moves the slowed band to 81.25-148.75 Hz.
- Real run that addresses it: the controlled run (task 7), changing the shift.

## (ii) The frequency shift

- What it changes: a constant +73.75 Hz offset breaks harmonic ratios (`freqmap.freq_shift`, phase0 Req 10.3). Whether Whisper still reads the speech after the exact inverse is UNVERIFIED.
- Software check: task 6.2 (shifted chain, clean simulated signal, real timestamps). For comparison, the unshifted simulated control (`scripts/sw_control.py`, C0) gave normalized WER 0.00 for A and B (`docs/phase0/results.md`).
- Correctness check: Property 3 tests (`tests/test_reconstruct.py`): the correct inverse returns 40 g within one bin; wrong inverses of +-0.1 and +-0.5 Hz and a sign error fall outside.

## (iii) A lower or narrower speech band

- Arithmetic (`freqmap.min_slowdown`): at 40x the slowed band 300-3000 Hz is 67.5 Hz wide. Sweep bands at 0.9: z 130 Hz, y 90 Hz, x 60 Hz; at 0.3: z 80 Hz, y 60 Hz, x 40 Hz.
- Software check: rerun the software control with a narrower speech band (`ShiftParams(speech_lo=..., speech_hi=...)`; `s` is recomputed) and compare WER, labelled simulated.
- Real run: changes the speech band only.

## (iv) Placement or surface

- Logged: nothing. Surface and placement of `runs/slice/` and both sweeps are unknown (UNVERIFIED).
- No-playback check: compare baseline noise already saved (tone-test baselines 0.48-1.47 mg per axis; slice baselines 0.51-2.28 mg, `docs/phase0/results.md`) to see how much the quiet level varies between sessions.
- Software check: none possible; the surface acts only on the real chassis.
- Real run: changes the surface only, with the description recorded (Req 15).

## (v) Level and nonlinearity at volume 100

- Measured (`docs/phase0/tone_sweep_report.md`): on z within 50-180 Hz the 0.9 vs 0.3 difference in local SNR ranged from -2.1 dB (60 Hz) to +14.5 dB (100 Hz); for 110-180 Hz it was +0.1 to +3.7 dB. A linear response would give 9.5 dB (20 log10(0.9/0.3)). Unexplained.
- Harmonics at 3f were reported during low tones (60, 100, 150 Hz lines in the earlier tone check; per-tone 2f/3f columns in the sweep report).
- No-playback check: tabulate 2f/3f levels vs amplitude from the two saved sweeps.
- Software check: add a chosen saturation curve to the simulated capture and rerun the software control, labelled simulated / chosen.
- Real run: changes Playback_Peak or Playback_Volume only.

## (vi) Learned reconstruction (not tested)

Published work maps accelerometer/IMU signals to speech with trained models rather than a
hand-built inverse: AccelEve, AccEar, VibSpeech and similar (speaker/phone IMU speech
eavesdropping). Not implemented or tested here. It would need a training corpus of
(played audio, sensor capture) pairs on this device and is a larger effort than the signal-
processing reconstruction in this project. Listed as a direction, UNVERIFIED, no claim made.
