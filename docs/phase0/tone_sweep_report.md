<!-- Generated 2026-12-02 19:53 by: uv run python scripts/tone_sweep.py --report runs/tone_sweep/run_20261202_185643_a0.9 runs/tone_sweep/run_20261202_192759_a0.3
     at commit 1876dc1. Raw artifacts are in runs/ (git-ignored). Copied unchanged below. -->

# Tone sweep report (diagnostic only)

Nothing in this report decides whether the project continues. The thin slice with controls (silent, different sentence) is the project's only decision test. Labels, bands and the 0.9 vs 0.3 differences are descriptions of these runs on this one device.

- Reporting margins (PROPOSAL): snr_local_dB >= 10 and snr_base_dB >= 6. They only label rows.
- Output-device detection (default output device name and Transport from system_profiler SPAudioDataType) is UNVERIFIED for Mac models other than Mac16,13.
- Analysis: regrid at measured fs; Welch nperseg 2048, noverlap 1024, Hann, linear detrend; 9 s per tone and 14 s per baseline after 3 s trims.

## Runs

| Run | Artifact | kind | Volume | Amplitude | fs (Hz) | Samples | Model |
|---|---|---|---|---|---|---|---|
| a0.9 | `runs/tone_sweep/run_20261202_185643_a0.9` | tone_sweep | 100 | 0.9 | 804.88 | 534348 | Mac16,13 |
| a0.3 | `runs/tone_sweep/run_20261202_192759_a0.3` | tone_sweep | 100 | 0.3 | 804.83 | 534127 | Mac16,13 |

## Bands, run a0.9

- Axis x: 60-120 Hz, W = 60 Hz (7 points: 60, 70, 80, 90, 100, 110, 120)
- Axis y: 60-150 Hz, W = 90 Hz (10 points: 60, 70, 80, 90, 100, 110, 120, 130, 140, 150)
- Axis z: 50-180 Hz, W = 130 Hz (14 points: 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 170, 180)
- Widest single-axis band: axis z, 50-180 Hz, W = 130 Hz (14 points: 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 170, 180)
- Union of labelled points across axes (would need multi-channel reconstruction): 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 170, 180
- W, f_lo, f_hi above: measured in this run only (one sweep, one device, 10 Hz grid, so each band edge is known only to +-10 Hz).
- Slowdown arithmetic per axis (speech band 300-3000 Hz is a PROPOSAL; F_min is a lower bound only, not a recommendation; the factor stays at the fixed 40x, and any other F needs user approval; whether speech is recovered is decided by the thin slice):
  - Axis x: W = 60 Hz, F_min = 45.00; at 40x: slowed speech band 67.5 Hz wide at F = 40 does not fit in a 60 Hz band; needs F >= F_min = 45
  - Axis y: W = 90 Hz, F_min = 30.00; at 40x the slowed band is 7.5-75 Hz; shift s_center = +63.75 Hz places it at 71.25-138.75 Hz (s_low = +52.50 Hz)
  - Axis z: W = 130 Hz, F_min = 20.77; at 40x the slowed band is 7.5-75 Hz; shift s_center = +73.75 Hz places it at 81.25-148.75 Hz (s_low = +42.50 Hz)
  - The shift is computed only. Whether a constant-Hz shift (which breaks harmonic ratios) is usable for speech is UNVERIFIED; check: the thin slice.
- All grid frequencies 10-300 Hz (step 10) were played and measured. Frequencies between grid points are UNVERIFIED; check: a sweep with a finer --step.

Sensitivity of the bands to the margins (PROPOSAL values +-3 dB):

- 7/3 dB -> x: 60-130 Hz, W = 70 Hz (8 points: 60, 70, 80, 90, 100, 110, 120, 130); y: 60-160 Hz, W = 100 Hz (11 points: 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160); z: 50-180 Hz, W = 130 Hz (14 points: 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 170, 180)
- 13/9 dB -> x: 80-110 Hz, W = 30 Hz (4 points: 80, 90, 100, 110); y: 60-150 Hz, W = 90 Hz (10 points: 60, 70, 80, 90, 100, 110, 120, 130, 140, 150); z: 70-170 Hz, W = 100 Hz (11 points: 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 170)

## Bands, run a0.3

- Axis x: 90-130 Hz, W = 40 Hz (5 points: 90, 100, 110, 120, 130)
- Axis y: 90-150 Hz, W = 60 Hz (7 points: 90, 100, 110, 120, 130, 140, 150)
- Axis z: 100-180 Hz, W = 80 Hz (9 points: 100, 110, 120, 130, 140, 150, 160, 170, 180)
- Widest single-axis band: axis z, 100-180 Hz, W = 80 Hz (9 points: 100, 110, 120, 130, 140, 150, 160, 170, 180)
- Union of labelled points across axes (would need multi-channel reconstruction): 60, 70, 90, 100, 110, 120, 130, 140, 150, 160, 170, 180
- W, f_lo, f_hi above: measured in this run only (one sweep, one device, 10 Hz grid, so each band edge is known only to +-10 Hz).
- Slowdown arithmetic per axis (speech band 300-3000 Hz is a PROPOSAL; F_min is a lower bound only, not a recommendation; the factor stays at the fixed 40x, and any other F needs user approval; whether speech is recovered is decided by the thin slice):
  - Axis x: W = 40 Hz, F_min = 67.50; at 40x: slowed speech band 67.5 Hz wide at F = 40 does not fit in a 40 Hz band; needs F >= F_min = 67.5
  - Axis y: W = 60 Hz, F_min = 45.00; at 40x: slowed speech band 67.5 Hz wide at F = 40 does not fit in a 60 Hz band; needs F >= F_min = 45
  - Axis z: W = 80 Hz, F_min = 33.75; at 40x the slowed band is 7.5-75 Hz; shift s_center = +98.75 Hz places it at 106.25-173.75 Hz (s_low = +92.50 Hz)
  - The shift is computed only. Whether a constant-Hz shift (which breaks harmonic ratios) is usable for speech is UNVERIFIED; check: the thin slice.
- All grid frequencies 10-300 Hz (step 10) were played and measured. Frequencies between grid points are UNVERIFIED; check: a sweep with a finer --step.

Sensitivity of the bands to the margins (PROPOSAL values +-3 dB):

- 7/3 dB -> x: 90-140 Hz, W = 50 Hz (6 points: 90, 100, 110, 120, 130, 140); y: 60-150 Hz, W = 90 Hz (10 points: 60, 70, 80, 90, 100, 110, 120, 130, 140, 150); z: 100-180 Hz, W = 80 Hz (9 points: 100, 110, 120, 130, 140, 150, 160, 170, 180)
- 13/9 dB -> x: 90-120 Hz, W = 30 Hz (4 points: 90, 100, 110, 120); y: 110-140 Hz, W = 30 Hz (4 points: 110, 120, 130, 140); z: 110-170 Hz, W = 60 Hz (7 points: 110, 120, 130, 140, 150, 160, 170)

## Amplitude 0.9 vs 0.3 (diagnostic information only)

snr_local_dB at each amplitude and the difference (0.9 minus 0.3). `*` marks a labelled row. Arithmetic reference: a linear response would change the tone's PSD peak by 20 log10(0.9/0.3) = 9.5 dB.

| f (Hz) | x 0.9 | x 0.3 | x diff | y 0.9 | y 0.3 | y diff | z 0.9 | z 0.3 | z diff |
|---|---|---|---|---|---|---|---|---|---|
| 10 | +0.9 | +1.0 | -0.1 | +3.1 | +0.1 | +3.1 | -0.9 | -0.1 | -0.7 |
| 20 | +2.6 | +1.5 | +1.1 | +1.0 | +2.3 | -1.2 | +1.3 | +3.0 | -1.7 |
| 30 | -0.7 | +1.6 | -2.3 | +3.4 | +1.8 | +1.5 | +3.5 | -0.3 | +3.8 |
| 40 | +1.3 | +3.6 | -2.3 | +0.8 | +3.3 | -2.5 | -1.2 | +2.7 | -3.9 |
| 50 | +6.4 | +2.8 | +3.6 | +2.5 | +1.9 | +0.6 | +22.0* | +15.1 | +7.0 |
| 60 | +11.7* | +16.1 | -4.4 | +15.1* | +13.9* | +1.2 | +11.4* | +13.5 | -2.1 |
| 70 | +10.1* | +16.1* | -6.0 | +21.1* | +20.0* | +1.0 | +25.1* | +22.1* | +3.0 |
| 80 | +14.5* | +6.8 | +7.7 | +20.6* | +18.1 | +2.5 | +28.8* | +17.3 | +11.5 |
| 90 | +17.0* | +15.8* | +1.2 | +20.7* | +22.8* | -2.1 | +31.9* | +22.2 | +9.7 |
| 100 | +21.4* | +14.3* | +7.1 | +23.7* | +15.8* | +7.9 | +37.3* | +22.9* | +14.5 |
| 110 | +17.5* | +20.4* | -2.9 | +20.4* | +25.5* | -5.2 | +32.3* | +32.2* | +0.1 |
| 120 | +11.9* | +17.4* | -5.5 | +23.8* | +26.6* | -2.8 | +34.4* | +31.7* | +2.7 |
| 130 | +8.6 | +12.9* | -4.3 | +23.5* | +23.9* | -0.4 | +34.3* | +30.7* | +3.7 |
| 140 | +3.5 | +10.0 | -6.5 | +17.6* | +17.3* | +0.3 | +27.0* | +23.4* | +3.6 |
| 150 | +1.0 | +0.5 | +0.5 | +13.3* | +12.5* | +0.8 | +18.9* | +17.3* | +1.5 |
| 160 | +1.2 | +0.9 | +0.3 | +8.4 | +3.1 | +5.3 | +15.1* | +14.7* | +0.3 |
| 170 | +2.1 | +3.4 | -1.4 | +1.1 | -0.5 | +1.7 | +15.6* | +14.6* | +1.0 |
| 180 | -0.4 | +0.1 | -0.5 | +1.6 | +0.8 | +0.8 | +12.2* | +11.4* | +0.8 |
| 190 | -0.7 | +1.4 | -2.1 | +1.6 | +1.9 | -0.3 | +4.2 | +6.1 | -1.9 |
| 200 | +0.3 | +3.5 | -3.2 | +2.9 | -0.6 | +3.5 | +3.8 | +6.1 | -2.3 |
| 210 | +2.4 | -0.6 | +3.0 | +0.6 | +0.3 | +0.4 | +0.9 | +2.4 | -1.5 |
| 220 | +0.2 | +0.4 | -0.2 | +3.7 | +1.7 | +2.0 | +1.2 | +1.6 | -0.4 |
| 230 | +1.7 | +1.5 | +0.2 | +1.3 | -1.3 | +2.6 | -0.2 | -1.9 | +1.7 |
| 240 | +0.3 | +1.7 | -1.4 | +3.3 | +2.2 | +1.1 | +2.1 | -1.2 | +3.4 |
| 250 | +0.6 | +0.3 | +0.3 | +4.4 | +2.0 | +2.4 | +3.3 | +1.3 | +2.1 |
| 260 | -0.5 | +1.8 | -2.3 | -0.9 | -0.2 | -0.7 | +2.4 | -2.3 | +4.7 |
| 270 | -0.6 | +1.3 | -2.0 | +3.1 | +1.6 | +1.4 | -0.7 | +3.5 | -4.3 |
| 280 | -0.5 | -0.2 | -0.2 | +3.4 | +3.5 | -0.1 | +1.1 | +2.5 | -1.5 |
| 290 | +0.8 | -0.2 | +0.9 | +2.9 | +2.5 | +0.3 | +0.7 | +0.3 | +0.4 |
| 300 | -1.0 | +2.4 | -3.4 | +1.2 | -0.4 | +1.6 | +3.0 | +4.5 | -1.5 |

## Per-tone values

Run a0.9: snr_local / snr_base dB; harmonics 2f, 3f as local/base (reported separately, never counted as a response at f).

| f (Hz) | axis | peak f (Hz) | local | base | label | 2f | 3f |
|---|---|---|---|---|---|---|---|
| 10 | x | 10.22 | +0.9 | +0.0 | - | +0.3/-2.5 | +1.5/-0.4 |
| 10 | y | 9.83 | +3.1 | -0.6 | - | +0.3/-3.5 | +2.0/-0.9 |
| 10 | z | 9.43 | -0.9 | -0.6 | - | +2.5/+1.4 | +2.7/+0.3 |
| 20 | x | 19.65 | +2.6 | -0.4 | - | +2.9/+1.4 | +10.7/+9.1 |
| 20 | y | 20.44 | +1.0 | -1.4 | - | +1.4/-2.9 | +15.1/+11.2 |
| 20 | z | 19.65 | +1.3 | -0.1 | - | +1.5/-1.0 | +8.5/+2.9 |
| 30 | x | 29.48 | -0.7 | -1.6 | - | +1.9/-0.7 | +18.2/+15.7 |
| 30 | y | 29.87 | +3.4 | +1.9 | - | -3.4/-5.5 | +26.5/+21.8 |
| 30 | z | 30.26 | +3.5 | +0.5 | - | +0.8/-6.4 | +37.2/+28.3 |
| 40 | x | 39.69 | +1.3 | +1.0 | - | +2.0/-2.4 | +13.6/+11.5 |
| 40 | y | 39.69 | +0.8 | -3.8 | - | -0.3/-4.6 | +24.1/+22.6 |
| 40 | z | 40.48 | -1.2 | -1.5 | - | +1.2/-4.0 | +34.4/+31.6 |
| 50 | x | 49.91 | +6.4 | +5.5 | - | -0.3/-1.1 | +2.8/-0.4 |
| 50 | y | 49.91 | +2.5 | +1.6 | - | +1.4/-1.9 | +12.1/+9.8 |
| 50 | z | 49.91 | +22.0 | +7.9 | visibly responds | +7.9/-3.5 | +16.6/+15.0 |
| 60 | x | 60.13 | +11.7 | +10.2 | visibly responds | +0.4/-1.4 | +2.1/+1.4 |
| 60 | y | 60.13 | +15.1 | +13.6 | visibly responds | -0.4/-2.2 | -0.0/-2.7 |
| 60 | z | 60.13 | +11.4 | +6.2 | visibly responds | +1.1/-1.5 | +3.1/+0.6 |
| 70 | x | 69.95 | +10.1 | +9.4 | visibly responds | +2.5/+2.5 | +1.1/-1.4 |
| 70 | y | 69.95 | +21.1 | +17.8 | visibly responds | -0.2/-1.6 | +3.4/+1.5 |
| 70 | z | 69.95 | +25.1 | +19.2 | visibly responds | -2.7/-4.6 | +2.2/+0.1 |
| 80 | x | 80.17 | +14.5 | +10.7 | visibly responds | +3.8/+1.9 | +2.7/-0.0 |
| 80 | y | 80.17 | +20.6 | +15.4 | visibly responds | +3.7/-0.7 | -1.9/-3.9 |
| 80 | z | 80.17 | +28.8 | +23.3 | visibly responds | +1.9/-0.1 | +1.0/-3.2 |
| 90 | x | 90.00 | +17.0 | +15.5 | visibly responds | +1.7/+0.8 | +2.6/+0.9 |
| 90 | y | 90.00 | +20.7 | +19.2 | visibly responds | -1.4/-4.4 | +1.0/+0.0 |
| 90 | z | 90.00 | +31.9 | +26.0 | visibly responds | +2.9/+0.3 | -3.4/-5.2 |
| 100 | x | 99.82 | +21.4 | +19.5 | visibly responds | +2.5/+1.2 | +1.8/-0.5 |
| 100 | y | 99.82 | +23.7 | +20.7 | visibly responds | +1.6/+0.6 | +0.1/-2.4 |
| 100 | z | 99.82 | +37.3 | +25.8 | visibly responds | -1.3/-2.1 | +4.6/+3.3 |
| 110 | x | 110.04 | +17.5 | +17.3 | visibly responds | +5.7/+1.6 | +3.6/-1.2 |
| 110 | y | 110.04 | +20.4 | +19.8 | visibly responds | +2.5/+3.5 | +2.3/-1.2 |
| 110 | z | 110.04 | +32.3 | +25.4 | visibly responds | +0.6/-1.1 | +0.7/-0.3 |
| 120 | x | 119.87 | +11.9 | +10.3 | visibly responds | +2.5/+0.5 | -2.4/-2.9 |
| 120 | y | 119.87 | +23.8 | +22.2 | visibly responds | +0.5/-2.6 | +0.9/-1.8 |
| 120 | z | 119.87 | +34.4 | +31.0 | visibly responds | +1.8/-1.0 | -0.8/-2.0 |
| 130 | x | 130.08 | +8.6 | +6.9 | - | +1.1/-1.0 | n/a |
| 130 | y | 130.08 | +23.5 | +22.6 | visibly responds | +2.1/+0.1 | n/a |
| 130 | z | 130.08 | +34.3 | +34.2 | visibly responds | -0.3/-2.2 | n/a |
| 140 | x | 139.91 | +3.5 | +3.7 | - | +0.8/-0.3 | n/a |
| 140 | y | 139.91 | +17.6 | +16.4 | visibly responds | +3.7/+0.9 | n/a |
| 140 | z | 139.91 | +27.0 | +24.2 | visibly responds | +2.0/+0.8 | n/a |
| 150 | x | 150.52 | +1.0 | -1.8 | - | +2.3/+2.0 | n/a |
| 150 | y | 150.13 | +13.3 | +10.4 | visibly responds | +1.1/-1.4 | n/a |
| 150 | z | 150.13 | +18.9 | +17.4 | visibly responds | +0.5/-1.8 | n/a |
| 160 | x | 159.56 | +1.2 | +0.9 | - | +1.6/-0.2 | n/a |
| 160 | y | 159.95 | +8.4 | +4.1 | - | +0.6/-0.6 | n/a |
| 160 | z | 159.95 | +15.1 | +12.9 | visibly responds | +1.2/+0.2 | n/a |
| 170 | x | 170.56 | +2.1 | -0.0 | - | +0.2/-0.8 | n/a |
| 170 | y | 169.78 | +1.1 | +0.2 | - | +1.4/+0.5 | n/a |
| 170 | z | 170.17 | +15.6 | +12.9 | visibly responds | -1.2/-2.2 | n/a |
| 180 | x | 179.60 | -0.4 | -1.0 | - | +2.2/+1.6 | n/a |
| 180 | y | 180.00 | +1.6 | -1.1 | - | +2.2/-0.5 | n/a |
| 180 | z | 180.00 | +12.2 | +9.3 | visibly responds | +2.1/+0.5 | n/a |
| 190 | x | 189.43 | -0.7 | -2.8 | - | n/a | n/a |
| 190 | y | 189.43 | +1.6 | -1.2 | - | n/a | n/a |
| 190 | z | 189.82 | +4.2 | +3.3 | - | n/a | n/a |
| 200 | x | 199.65 | +0.3 | -1.0 | - | n/a | n/a |
| 200 | y | 200.04 | +2.9 | +1.6 | - | n/a | n/a |
| 200 | z | 200.43 | +3.8 | +1.8 | - | n/a | n/a |
| 210 | x | 210.26 | +2.4 | -0.9 | - | n/a | n/a |
| 210 | y | 209.47 | +0.6 | -1.2 | - | n/a | n/a |
| 210 | z | 209.47 | +0.9 | -1.1 | - | n/a | n/a |
| 220 | x | 220.08 | +0.2 | -2.8 | - | n/a | n/a |
| 220 | y | 219.69 | +3.7 | +5.0 | - | n/a | n/a |
| 220 | z | 219.69 | +1.2 | -0.5 | - | n/a | n/a |
| 230 | x | 229.91 | +1.7 | +1.0 | - | n/a | n/a |
| 230 | y | 229.52 | +1.3 | -0.9 | - | n/a | n/a |
| 230 | z | 230.30 | -0.2 | -1.5 | - | n/a | n/a |
| 240 | x | 239.73 | +0.3 | -1.6 | - | n/a | n/a |
| 240 | y | 239.73 | +3.3 | +0.9 | - | n/a | n/a |
| 240 | z | 239.73 | +2.1 | -0.4 | - | n/a | n/a |
| 250 | x | 249.56 | +0.6 | -1.8 | - | n/a | n/a |
| 250 | y | 249.56 | +4.4 | +2.3 | - | n/a | n/a |
| 250 | z | 249.95 | +3.3 | +2.8 | - | n/a | n/a |
| 260 | x | 260.56 | -0.5 | -3.1 | - | n/a | n/a |
| 260 | y | 260.17 | -0.9 | -1.9 | - | n/a | n/a |
| 260 | z | 260.56 | +2.4 | +0.9 | - | n/a | n/a |
| 270 | x | 269.99 | -0.6 | -1.4 | - | n/a | n/a |
| 270 | y | 270.39 | +3.1 | +2.4 | - | n/a | n/a |
| 270 | z | 269.60 | -0.7 | -2.3 | - | n/a | n/a |
| 280 | x | 279.43 | -0.5 | -2.2 | - | n/a | n/a |
| 280 | y | 279.43 | +3.4 | +0.1 | - | n/a | n/a |
| 280 | z | 279.82 | +1.1 | -0.1 | - | n/a | n/a |
| 290 | x | 290.43 | +0.8 | -0.7 | - | n/a | n/a |
| 290 | y | 290.43 | +2.9 | +1.4 | - | n/a | n/a |
| 290 | z | 290.43 | +0.7 | -3.2 | - | n/a | n/a |
| 300 | x | 300.26 | -1.0 | -1.6 | - | n/a | n/a |
| 300 | y | 299.47 | +1.2 | -0.5 | - | n/a | n/a |
| 300 | z | 300.26 | +3.0 | +0.7 | - | n/a | n/a |

Run a0.3: snr_local / snr_base dB; harmonics 2f, 3f as local/base (reported separately, never counted as a response at f).

| f (Hz) | axis | peak f (Hz) | local | base | label | 2f | 3f |
|---|---|---|---|---|---|---|---|
| 10 | x | 9.82 | +1.0 | +0.8 | - | +1.0/+0.8 | -0.6/-2.3 |
| 10 | y | 9.82 | +0.1 | -0.8 | - | +2.7/+1.6 | +1.2/+0.4 |
| 10 | z | 9.43 | -0.1 | -0.6 | - | +3.5/+2.6 | +2.3/-1.7 |
| 20 | x | 20.04 | +1.5 | +0.7 | - | +3.5/+1.2 | +13.6/-1.1 |
| 20 | y | 20.44 | +2.3 | -0.2 | - | +0.4/-1.1 | +10.0/+3.3 |
| 20 | z | 20.44 | +3.0 | +2.4 | - | +0.0/-9.1 | +20.0/+2.1 |
| 30 | x | 30.26 | +1.6 | -0.7 | - | +2.7/-11.0 | +8.2/+3.3 |
| 30 | y | 30.26 | +1.8 | +0.4 | - | +3.7/-3.0 | +21.9/+10.9 |
| 30 | z | 30.26 | -0.3 | -4.7 | - | -0.3/-18.6 | +31.4/+13.8 |
| 40 | x | 39.69 | +3.6 | +1.3 | - | +2.7/-5.1 | +12.6/+9.6 |
| 40 | y | 40.48 | +3.3 | +0.4 | - | -0.1/-14.3 | +24.1/+22.9 |
| 40 | z | 39.69 | +2.7 | -8.3 | - | +2.1/-12.7 | +30.6/+19.7 |
| 50 | x | 50.30 | +2.8 | -4.1 | - | +2.3/-1.4 | +1.2/-3.2 |
| 50 | y | 49.91 | +1.9 | -0.3 | - | +2.8/-6.8 | +6.2/+6.0 |
| 50 | z | 49.91 | +15.1 | -4.8 | - | +4.6/-13.3 | +11.3/+9.1 |
| 60 | x | 60.13 | +16.1 | +4.1 | - | +1.6/-0.8 | +1.6/-0.7 |
| 60 | y | 60.13 | +13.9 | +9.1 | visibly responds | +1.5/-0.6 | +4.4/+2.1 |
| 60 | z | 60.13 | +13.5 | +2.1 | - | +1.5/-7.2 | +2.2/-0.2 |
| 70 | x | 69.95 | +16.1 | +10.9 | visibly responds | +2.9/-1.4 | -0.5/-4.5 |
| 70 | y | 69.95 | +20.0 | +9.1 | visibly responds | -1.1/-2.8 | +1.8/-2.3 |
| 70 | z | 69.95 | +22.1 | +6.2 | visibly responds | -1.5/-3.6 | +3.1/+2.0 |
| 80 | x | 80.17 | +6.8 | +1.6 | - | +3.0/+1.3 | -0.9/-3.1 |
| 80 | y | 80.17 | +18.1 | +5.5 | - | +0.1/-0.4 | +1.9/-1.6 |
| 80 | z | 80.17 | +17.3 | +4.7 | - | +0.0/-3.3 | +0.2/-1.0 |
| 90 | x | 89.99 | +15.8 | +10.7 | visibly responds | -0.1/-2.3 | +2.9/-1.5 |
| 90 | y | 89.99 | +22.8 | +11.0 | visibly responds | +3.0/+1.4 | +3.3/-0.0 |
| 90 | z | 89.99 | +22.2 | +2.6 | - | +0.9/-2.2 | -0.2/-3.4 |
| 100 | x | 99.82 | +14.3 | +11.0 | visibly responds | +3.4/-0.7 | +1.8/-1.9 |
| 100 | y | 99.82 | +15.8 | +6.2 | visibly responds | +1.8/+0.6 | +1.7/-1.3 |
| 100 | z | 99.82 | +22.9 | +7.8 | visibly responds | +1.6/-0.6 | +2.4/-1.7 |
| 110 | x | 110.04 | +20.4 | +18.5 | visibly responds | -0.1/-2.0 | -1.0/-5.3 |
| 110 | y | 110.04 | +25.5 | +19.1 | visibly responds | -2.1/-4.6 | +2.5/-1.0 |
| 110 | z | 110.04 | +32.2 | +22.0 | visibly responds | +3.5/+0.2 | +3.4/-0.4 |
| 120 | x | 119.86 | +17.4 | +14.9 | visibly responds | +2.6/-0.4 | +3.2/-1.2 |
| 120 | y | 119.86 | +26.6 | +24.5 | visibly responds | +3.0/-0.8 | +0.7/-1.3 |
| 120 | z | 119.86 | +31.7 | +21.4 | visibly responds | +1.9/+1.3 | +1.4/-3.4 |
| 130 | x | 130.08 | +12.9 | +10.9 | visibly responds | +1.0/-2.0 | n/a |
| 130 | y | 130.08 | +23.9 | +19.7 | visibly responds | +0.8/-2.6 | n/a |
| 130 | z | 130.08 | +30.7 | +25.3 | visibly responds | +2.4/-1.5 | n/a |
| 140 | x | 139.90 | +10.0 | +5.0 | - | +0.1/-3.1 | n/a |
| 140 | y | 139.90 | +17.3 | +15.8 | visibly responds | +1.6/-2.0 | n/a |
| 140 | z | 139.90 | +23.4 | +21.1 | visibly responds | +1.3/-1.8 | n/a |
| 150 | x | 149.73 | +0.5 | -3.1 | - | +5.0/+0.6 | n/a |
| 150 | y | 150.12 | +12.5 | +12.3 | visibly responds | +2.2/-1.3 | n/a |
| 150 | z | 150.12 | +17.3 | +15.9 | visibly responds | +3.0/-1.0 | n/a |
| 160 | x | 159.94 | +0.9 | -0.4 | - | +1.0/-4.2 | n/a |
| 160 | y | 159.94 | +3.1 | +2.2 | - | -0.5/-3.1 | n/a |
| 160 | z | 159.94 | +14.7 | +12.0 | visibly responds | +3.0/-2.0 | n/a |
| 170 | x | 170.16 | +3.4 | -0.8 | - | +1.5/-1.8 | n/a |
| 170 | y | 169.77 | -0.5 | -2.0 | - | +0.3/-2.2 | n/a |
| 170 | z | 170.16 | +14.6 | +13.4 | visibly responds | +0.7/-2.3 | n/a |
| 180 | x | 179.59 | +0.1 | -3.5 | - | -1.0/-6.1 | n/a |
| 180 | y | 179.59 | +0.8 | -1.3 | - | +1.4/+0.5 | n/a |
| 180 | z | 179.99 | +11.4 | +8.1 | visibly responds | -2.0/-5.4 | n/a |
| 190 | x | 189.42 | +1.4 | +0.3 | - | n/a | n/a |
| 190 | y | 189.81 | +1.9 | +0.2 | - | n/a | n/a |
| 190 | z | 189.81 | +6.1 | +4.0 | - | n/a | n/a |
| 200 | x | 199.64 | +3.5 | -0.1 | - | n/a | n/a |
| 200 | y | 200.42 | -0.6 | -2.6 | - | n/a | n/a |
| 200 | z | 200.03 | +6.1 | +2.9 | - | n/a | n/a |
| 210 | x | 209.46 | -0.6 | -5.5 | - | n/a | n/a |
| 210 | y | 210.25 | +0.3 | -4.0 | - | n/a | n/a |
| 210 | z | 210.25 | +2.4 | +1.6 | - | n/a | n/a |
| 220 | x | 219.68 | +0.4 | -1.4 | - | n/a | n/a |
| 220 | y | 219.68 | +1.7 | -2.2 | - | n/a | n/a |
| 220 | z | 219.68 | +1.6 | -1.1 | - | n/a | n/a |
| 230 | x | 229.90 | +1.5 | -3.0 | - | n/a | n/a |
| 230 | y | 230.29 | -1.3 | -3.9 | - | n/a | n/a |
| 230 | z | 229.50 | -1.9 | -4.4 | - | n/a | n/a |
| 240 | x | 239.72 | +1.7 | -1.0 | - | n/a | n/a |
| 240 | y | 240.51 | +2.2 | -1.4 | - | n/a | n/a |
| 240 | z | 240.51 | -1.2 | -2.5 | - | n/a | n/a |
| 250 | x | 250.33 | +0.3 | -2.8 | - | n/a | n/a |
| 250 | y | 249.94 | +2.0 | +0.4 | - | n/a | n/a |
| 250 | z | 249.54 | +1.3 | -0.3 | - | n/a | n/a |
| 260 | x | 259.76 | +1.8 | -2.3 | - | n/a | n/a |
| 260 | y | 260.55 | -0.2 | -3.6 | - | n/a | n/a |
| 260 | z | 259.76 | -2.3 | -5.7 | - | n/a | n/a |
| 270 | x | 270.37 | +1.3 | -3.2 | - | n/a | n/a |
| 270 | y | 269.98 | +1.6 | -2.0 | - | n/a | n/a |
| 270 | z | 270.37 | +3.5 | +0.2 | - | n/a | n/a |
| 280 | x | 280.20 | -0.2 | -3.3 | - | n/a | n/a |
| 280 | y | 280.20 | +3.5 | -0.8 | - | n/a | n/a |
| 280 | z | 280.20 | +2.5 | -0.8 | - | n/a | n/a |
| 290 | x | 290.41 | -0.2 | -4.0 | - | n/a | n/a |
| 290 | y | 290.41 | +2.5 | -0.8 | - | n/a | n/a |
| 290 | z | 290.41 | +0.3 | +0.1 | - | n/a | n/a |
| 300 | x | 300.24 | +2.4 | -2.2 | - | n/a | n/a |
| 300 | y | 299.85 | -0.4 | -3.8 | - | n/a | n/a |
| 300 | z | 299.45 | +4.5 | +0.3 | - | n/a | n/a |

