# Post-hoc inverse analysis of the controlled 40x run

**Label: exploratory, post-hoc, one session, bed and fan not varied.**

The official verdict of the controlled 40x run is **"no signal observed"** on z and is unchanged.
This analysis is exploratory and does not replace it. It reads saved files only; no audio was
played and the sensor was not used. The gate (Cxy >= 0.5), the lambda rule, the band
(81.25-148.75 Hz) and the lag window (+-3000 ms) were fixed before the transcripts were seen and
were not retuned afterward.

- Script: `scripts/posthoc_controlled_analysis.py` (reads saved files; cannot play audio).
- Saved inputs: `runs/loopback/20261203_122239_816656_silent1/`, `..._122445..._A1/`,
  `..._122645..._A2/`, `..._122844..._silent2/`, `..._123043..._B/`, and the cached shifted
  Played_WAVs named in their manifests.
- Temporary reconstructions existed only under `/tmp/vibrations_posthoc_*` during Whisper calls
  and were deleted. No pipeline code, manifest, requirement or verdict was changed.

## 1. Matched filter, z axis, 81.25-148.75 Hz

z and the known shifted Played_WAV band-limited to 81.25-148.75 Hz; sensor trace from the saved
`play_start` marker; integer-lag search over +-3000 ms; z-score is the absolute peak correlation
against the absolute-correlation distribution over the other lags.

| Run / WAV | Search | Peak lag | Corr signed / abs | Peak z | 95% width | Sample period |
|---|---:|---:|---:|---:|---:|---:|
| A1 / A1 | +-3000 ms | +299.40 ms | +0.73907 / 0.73907 | 10.67 | 12.42 ms | 1.242 ms |
| A2 / A1 | +-3000 ms | +285.75 ms | -0.80391 / 0.80391 | 10.73 | 12.42 ms | 1.242 ms |
| B / B | +-3000 ms | +306.87 ms | +0.83534 / 0.83534 | 11.04 | 12.42 ms | 1.242 ms |
| silent1 / A1 null | +-3000 ms | -1621.10 ms | -0.07749 / 0.07749 | 4.85 | 1346.57 ms | 1.242 ms |
| silent1 / B null | +-3000 ms | -2942.83 ms | +0.05452 / 0.05452 | 5.81 | 17.39 ms | 1.242 ms |
| silent2 / A1 null | +-3000 ms | -1620.07 ms | +0.07554 / 0.07554 | 3.81 | 364.02 ms | 1.242 ms |
| silent2 / B null | +-3000 ms | +2887.31 ms | -0.04688 / 0.04688 | 4.49 | 1472.23 ms | 1.242 ms |

`+` lag means the z trace is delayed relative to the known shifted WAV under this convention.
A2's peak correlation sign is flipped (negative) relative to A1 and B.

## 2. A1 versus A2 coherence, z axis

Welch: window Hann, nperseg 805, noverlap 402, detrend linear, 1.000 Hz bins, band
81.25-148.75 Hz. **Band-average coherence: 0.324077.**

| Hz | Cxy | Hz | Cxy | Hz | Cxy | Hz | Cxy |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 82 | 0.763 | 83 | 0.751 | 84 | 0.725 | 85 | 0.714 |
| 86 | 0.735 | 87 | 0.794 | 88 | 0.694 | 89 | 0.583 |
| 90 | 0.347 | 91 | 0.559 | 92 | 0.810 | 93 | 0.654 |
| 94 | 0.264 | 95 | 0.452 | 96 | 0.414 | 97 | 0.242 |
| 98 | 0.274 | 99 | 0.429 | 100 | 0.420 | 101 | 0.331 |
| 102 | 0.601 | 103 | 0.716 | 104 | 0.431 | 105 | 0.368 |
| 106 | 0.536 | 107 | 0.645 | 108 | 0.321 | 109 | 0.119 |
| 110 | 0.163 | 111 | 0.310 | 112 | 0.236 | 113 | 0.111 |
| 114 | 0.091 | 115 | 0.071 | 116 | 0.095 | 117 | 0.077 |
| 118 | 0.036 | 119 | 0.034 | 120 | 0.038 | 121 | 0.023 |
| 122 | 0.006 | 123 | 0.025 | 124 | 0.130 | 125 | 0.099 |
| 126 | 0.160 | 127 | 0.149 | 128 | 0.159 | 129 | 0.284 |
| 130 | 0.395 | 131 | 0.416 | 132 | 0.357 | 133 | 0.369 |
| 134 | 0.336 | 135 | 0.415 | 136 | 0.500 | 137 | 0.605 |
| 138 | 0.434 | 139 | 0.250 | 140 | 0.195 | 141 | 0.149 |
| 142 | 0.051 | 143 | 0.032 | 144 | 0.068 | 145 | 0.063 |
| 146 | 0.056 | 147 | 0.026 | 148 | 0.005 |  |  |

Repeat-averaging, proposal only (equal-signal, independent-noise model):
`single-capture power SNR = sqrt(C)/(1-sqrt(C)) = 1.3217`; `N repeats -> N x 1.3217`; ideal gain
`10 log10(N)` dB (N=2 -> 3.01 dB, N=5 -> 6.99 dB, N=10 -> 10.00 dB). No captures were averaged
into a result.

## 3. Cross-validated inverse

Every row is **exploratory, post-hoc, simulated reconstruction of real captured data**.
`H = Pxy/Pxx` and `Cxy = |Pxy|^2/(Pxx Pyy)` from the training run only (SciPy csd/coherence, Hann,
nperseg 805, noverlap 402, linear detrend, 1 Hz bins). Inverse
`Xhat = Y conj(H) / (|H|^2 + lambda)` applied only in 81.25-148.75 Hz where `Cxy >= 0.5`; lambda =
silent-run PSD / played-WAV PSD. Training capture is never the target. Existing inverse shift and
40x speed-up applied afterward; VAD on.

| H -> target | H-band mean Cxy | H bins >= 0.5 / 67 | target FFT bins kept | lambda median | VAD | Transcript | Own raw/norm | Other raw/norm |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| A1 -> B | 0.4310 | 26 / 67 | 2649 | 8.311e-09 | 1 | "Seven powerful umbrellas drifted across the harbor." | 0.286 / 0.143 | 0.875 / 0.875 |
| A1 -> A2 | 0.4310 | 26 / 67 | 2371 | 8.311e-09 | 1 | "green bicycle leaned against the old fence." | 0.250 / 0.125 | 1.000 / 1.000 |
| B -> A1 | 0.4263 | 32 / 67 | 2953 | 2.107e-08 | 1 | "bicycle hand against the old fence." | 0.500 / 0.375 | 1.000 / 1.000 |
| B -> A2 | 0.4263 | 32 / 67 | 2953 | 2.107e-08 | 1 | "bicycle hand against the O-State." | 0.625 / 0.625 | 0.857 / 0.857 |

This inverse used H estimated from one speech capture applied to another speech capture of the
same session. The pre-registered next experiment estimates H from a separate chirp/multisine
capture instead, so H never comes from A or B.

## 4. Timing

Alignment: the saved `play_start` marker (set immediately before afplay) plus the matched-filter
lag over +-3000 ms, on the integer sensor-sample grid. The saved files contain no calibrated
playback-start timestamp, no sub-sample delay estimate, and no residual-delay uncertainty.

Sensor sample period ~1.242 ms; one tenth of a 100 Hz cycle is 1.000 ms; matched-filter 95%-peak
widths were 12.42 ms for A1, A2 and B. **Phase is coarse.** Residual timing uncertainty is
UNVERIFIED and the available resolution already exceeds a tenth of a 100 Hz cycle, so the phase of
H is not usable as a calibrated physical phase estimate.

## Conditions not varied

Surface (bed, soft surface) and fan-on were not varied and remain possible causes (UNVERIFIED).
Success on one session is not proof of a general method.
