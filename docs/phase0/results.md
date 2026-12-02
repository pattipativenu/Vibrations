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
