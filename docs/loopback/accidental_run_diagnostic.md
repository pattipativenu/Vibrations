# Band power of the quarantined accidental run (diagnostic only)

Real data from `runs/_ACCIDENTAL_controlled_DO_NOT_USE/` (uncontrolled, accidental; NOT the
decision test, NOT a previous real run). silent1, A1, A2, silent2; B was interrupted and is
omitted. Playback window from the saved marks. Method as Req 13: Welch PSD (regrid, nperseg
2048, Hann, linear detrend) summed over the band; dB vs the mean of silent1 and silent2 for
the same axis and band. No interpretation.

| run | x 81-149 | x 50-180 | y 81-149 | y 50-180 | z 81-149 | z 50-180 |
|---|---|---|---|---|---|---|
| silent1 (silent) | -0.32 | +1.85 | +1.20 | +1.05 | -3.42 | +2.94 |
| A1 | +1.05 | +4.47 | +7.18 | +5.32 | +3.97 | +8.28 |
| A2 | +2.33 | +2.50 | +2.21 | +6.27 | +10.40 | -4.02 |
| silent2 (silent) | +0.29 | -3.30 | -1.66 | -1.39 | +1.89 | -15.06 |

dB vs mean of silent1+silent2. Window ~74,200 samples per run at ~804.95 Hz.
