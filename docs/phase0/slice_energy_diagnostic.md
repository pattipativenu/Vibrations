# Slice band-energy diagnostic (Req 13, loopback-pipeline)

Real data. Read-only: saved files only, no playback, no sensor. Numbers only, no interpretation.

- Source files: `runs/slice/{silent1,A1,A2,silent2,B}/sensor_raw.npy` and `result.json`; `runs/slice/slowed_A.wav`, `runs/slice/slowed_B.wav`.
- Playback window: from 5 s after the first timestamp, lasting `playback_s` from `result.json`. **Approximate, +-0.1 s** (`scripts/slice.py` did not save playback indices).
- Band power: Welch PSD (regrid at measured fs, nperseg 2048, noverlap 1024, Hann, linear detrend; `tone_response.window_psd`) summed over the band, in g^2/Hz x bins.
- Reference: mean of the two silent runs' band power for the same axis and band. Values are 10 log10(run / silent mean) in dB.
- Conditions of the slice (from `result.json`): volume 100, unshifted 40x, peak 0.9. Surface and placement: unknown (UNVERIFIED, not logged).

## Windows

| Run | fs (Hz) | playback_s | samples in window |
|---|---|---|---|
| silent1 | 804.93 | 92.15 | 74173 |
| A1 | 804.92 | 92.29 | 74288 |
| A2 | 804.92 | 92.15 | 74172 |
| silent2 | 804.92 | 92.26 | 74265 |
| B | 804.92 | 102.83 | 82774 |

## Band power relative to the mean of the silent runs (dB)

| Run | x 7.5-75 | x 7.5-85 | x 50-180 | y 7.5-75 | y 7.5-85 | y 50-180 | z 7.5-75 | z 7.5-85 | z 50-180 |
|---|---|---|---|---|---|---|---|---|---|
| silent1 (silent) | -0.96 | -0.96 | -0.51 | -1.31 | -1.31 | -1.06 | -1.14 | -1.14 | -1.66 |
| A1 | -2.08 | -2.08 | +4.39 | -2.37 | -2.37 | +2.90 | +3.09 | +3.09 | +5.88 |
| A2 | +0.65 | +0.65 | +2.82 | +2.17 | +2.17 | +1.23 | +1.30 | +1.30 | +3.41 |
| silent2 (silent) | +0.79 | +0.79 | +0.46 | +1.00 | +1.00 | +0.85 | +0.90 | +0.90 | +1.20 |
| B | -2.40 | -2.40 | -2.93 | -2.64 | -2.64 | -1.50 | -3.10 | -3.10 | -4.47 |

Absolute band power of the silent mean (g^2/Hz summed over bins), for scale:

| | x 7.5-75 | x 7.5-85 | x 50-180 | y 7.5-75 | y 7.5-85 | y 50-180 | z 7.5-75 | z 7.5-85 | z 50-180 |
|---|---|---|---|---|---|---|---|---|---|
| silent mean | 1.582e-06 | 1.582e-06 | 5.410e-08 | 9.678e-07 | 9.679e-07 | 1.710e-08 | 2.632e-06 | 2.633e-06 | 9.931e-07 |

## Energy split of the slowed source files

PSD (Welch, nperseg 65536, Hann, linear detrend) above DC up to Nyquist; percent of total.

| File | sr (Hz) | duration (s) | bin (Hz) | below 50 Hz | 50-180 Hz | above 180 Hz | sum |
|---|---|---|---|---|---|---|---|
| `runs/slice/slowed_A.wav` | 16000 | 91.28 | 0.2441 | 95.82% | 4.18% | 0.0075% | 100.00% |
| `runs/slice/slowed_B.wav` | 16000 | 102.03 | 0.2441 | 98.60% | 1.40% | 0.0035% | 100.00% |
