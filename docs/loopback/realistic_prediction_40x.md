# Realistic-model prediction for the 40x controlled run (written before the run)

Recorded on 2026-12-03, before the hands-off 40x controlled run, so the prediction cannot be
adjusted after the fact.

## Prediction

**The realistic model predicts "no signal observed" on the z axis for the 40x controlled run.**

At every chosen SNR (+10, +5, 0, -5 dB) and at the +40/+20 dB probe, the z transcript was
empty or junk and rules (b) and (c) were not met (`docs/loopback/factor_and_realistic_compute.md`).

## Basis and caveats

- The model shapes the played signal by the z-axis response from the 0.9 sweep (`snr_base_dB`,
  linear interpolation in dB), adds real silent-run noise, reconstructs with band-limit and the
  inverse shift only (no response inversion), and transcribes.
- Self-test: the response filter applied forward then inverse recovers the signal to 7e-15
  relative RMS, so the filter math and the 10^(dB/20) amplitude convention are correct
  (`docs/loopback`, step 2). The "no signal" prediction is a property of the uncorrected
  response tilt (-16 dB across 81-149 Hz, peak near 130 Hz), not a code error.
- The model assumes a linear response and uses `snr_base_dB` (peak over baseline, which mixes
  the driven response with the noise floor) as a stand-in for the transfer function. Both are
  UNVERIFIED. A measured transfer function with a Wiener inverse (proposed spec) would test
  whether inverting the response recovers speech.
- The clean software control (no response filter) transcribed both sentences and met all rules
  on z (`factor_and_realistic_compute.md`, step 2d). So the model's pessimism comes entirely
  from the response shaping.

## What the controlled run will show against this prediction

- If the real run is **no signal** on z: consistent with the realistic model; the response tilt
  and noise are the likely causes, and the transfer-function + inverse spec is the next step.
- If the real run is **signal observed** on z: the realistic model was too pessimistic (its
  response proxy or linearity assumption is wrong); keep the result and revise the model.
- Either way the controlled run is the decision test; this model prediction is not.
