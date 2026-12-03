# Phase 0 results (one MacBook Air M4, Mac16,13, macOS 26.7.4)

Pilot measurements. Raw data is under `runs/` (not committed). Scripts: `scripts/`.

## Sensor access (VERIFIED on this device)
- No sudo needed. `IOHIDDeviceOpen` on the accelerometer succeeds as a normal user.
- `macimu==0.2.0` refuses to start unless euid == 0, so our scripts patch `macimu.os.geteuid`
  in-process. The process still runs as the normal user.
- `decimation=1`: 804.9 Hz measured from timestamps, intervals 1.241-1.244 ms.
- Baseline noise: 0.48-1.47 mg standard deviation per axis (four 20 s tone-test baselines, trimmed 3 s each end; see design of phase0-feasibility). Quiet reads in phase0a: 0.58-0.85 mg (whole file, untrimmed).

## Tone check (built-in speakers, `afplay`)
| Tone | Volume | Fundamental in sensor | Other peaks |
|---|---|---|---|
| 20 Hz | 75 and 100 | none (<= +2.7 dB vs local floor) | 60 Hz (3x) +9 to +15 dB, 100 Hz +9 to +22 dB |
| 50 Hz | 75 and 100 | marginal, z only (+7.7 to +10 dB vs local, +1.6 to +3 dB vs baseline) | 150 Hz (3x) +10 to +21 dB |
| 100 Hz | 75 | clear, x/y/z +22/+26/+30 dB vs local | none at 200/300 Hz |

The strong lines at 60, 100, 150 Hz during the 20 and 50 Hz tones sit at odd multiples of the tone
frequency. Cause is UNVERIFIED (consistent with speaker or amplifier distortion).

## Thin slice at volume 100, 40x, `say -r 170`, one run each unless noted
Order: silent1, A1, A2, silent2, B. A = "The green bicycle leaned against the old fence",
B = "Seven purple umbrellas drifted across the harbor".

- Whisper large-v3 with Silero VAD v5.1.2 found 0 speech segments in all 20 reconstructed files
  (5 runs x 4 candidates: x, y, z, PCA first component). All transcripts empty.
- 2-200 Hz sensor power during playback relative to the pre-playback baseline of the same run:
  A1 -1.4/-0.3/-4.0 dB, A2 -1.5/-2.1/-7.3 dB, B -11.3/-10.8/-1.5 dB (x/y/z),
  silent controls +1.5/+0.8/-0.6 and +2.9/+3.1/-2.0 dB. No playback-related power increase.
- Cross-correlation of the played slow waveform with the sensor (5-75 Hz, lags within 3 s):
  peaks 0.02-0.07, same size for the right reference, the wrong reference, and silence.
- Diagnostic only: Whisper with VAD off returned "Thank you." and similar on silent controls too.
  This is hallucination from noise and shows why the controls matter.

Verdict: no speech signal recovered in this slice.

## Tested range and limits (standing note)

- The sensor response is **tested only over 10-300 Hz** (the tone sweep grid). Behaviour above
  300 Hz is **untested**. Any statement about the sensor "band" here refers to 10-300 Hz.
- The sample rate is ~804.9 Hz (VERIFIED), so Nyquist is ~402 Hz (arithmetic). Whether the
  sensor low-pass filters content above Nyquist or **aliases** it down into the measured band is
  **UNVERIFIED**; the extended sweep 300 Hz-4 kHz (probe-experiments spec) would test it.
- `macimu` decimation drops samples with no anti-alias filter (read from `_spu.py`), so
  `decimation=1` is used; any aliasing claim for other decimation settings is UNVERIFIED.
- The 60/100/150 Hz lines seen during the 20 and 50 Hz tones are at odd multiples of the tone;
  whether they are speaker/amplifier harmonics or a sensor effect is UNVERIFIED.

## Tone sweep 10-300 Hz (spec phase0-feasibility, diagnostic only)
Full report: `docs/phase0/tone_sweep_report.md`. Runs `run_20261202_185643_a0.9` and
`run_20261202_192759_a0.3`, both valid, volume 100, built-in speakers, 804.8-804.9 Hz.
Margins 10/6 dB are a PROPOSAL and only label rows.

| Axis | Band at 0.9 | Band at 0.3 |
|---|---|---|
| x | 60-120 Hz (W 60) | 90-130 Hz (W 40) |
| y | 60-150 Hz (W 90) | 90-150 Hz (W 60) |
| z | 50-180 Hz (W 130) | 100-180 Hz (W 80) |

10-40 Hz and 190-300 Hz are unlabelled on every axis in both runs. Arithmetic at the fixed 40x
(speech band 300-3000 Hz, PROPOSAL): the slowed band 7.5-75 Hz fits the z band of both runs and
the y band of the 0.9 run only after a constant shift (z at 0.9: +73.75 Hz, to 81.25-148.75 Hz).
Whether a shifted band carries readable speech is UNVERIFIED; only the thin slice can show it.

## Software-only control (simulated, `scripts/sw_control.py`)
Slowed A/B sampled at real sensor timestamps and rebuilt with the unchanged `scripts/slice.py`:
both sentences transcribed with normalized WER 0.00 when clean, and at chosen SNRs of +20/+10 dB;
silence gave no words with VAD on. Simulated only; it does not show the real signal level.
