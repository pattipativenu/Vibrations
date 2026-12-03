# Silent-capture noise-floor variability (compute only)

Real data from four silent captures: `runs/slice/silent1`, `runs/slice/silent2`, and the two
quarantined silent runs in `runs/_ACCIDENTAL_controlled_DO_NOT_USE/` (uncontrolled, included
here only as extra silent samples). Playback-window band power (Welch PSD, regrid, nperseg
2048, Hann, linear detrend) summed over the band, in g^2/Hz x bins. No interpretation beyond
the stated arithmetic.

## Band power per capture

| capture | x 81-149 | x 50-180 | y 81-149 | y 50-180 | z 81-149 | z 50-180 |
|---|---|---|---|---|---|---|
| slice/silent1 | 5.36e-11 | 4.79e-08 | 5.50e-11 | 1.34e-08 | 2.86e-10 | 6.71e-07 |
| slice/silent2 | 5.06e-11 | 5.95e-08 | 5.39e-11 | 2.06e-08 | 2.90e-10 | 1.30e-06 |
| quarantined/silent1 | 5.59e-11 | 5.66e-08 | 7.17e-11 | 2.01e-08 | 2.44e-10 | 1.17e-06 |
| quarantined/silent2 | 6.44e-11 | 1.73e-08 | 3.71e-11 | 1.14e-08 | 8.27e-10 | 1.86e-08 |

## Spread across the four captures (max/min)

| axis / band | max/min | dB |
|---|---|---|
| x 81-149 | 1.3x | 1.0 |
| x 50-180 | 3.4x | 5.4 |
| y 81-149 | 1.9x | 2.9 |
| y 50-180 | 1.8x | 2.5 |
| z 81-149 | 3.4x | 5.3 |
| z 50-180 | 69.9x | 18.4 |

The 40x played band is 81-149 Hz. There the spread is about 1-5 dB (z 5.3 dB). The wider
50-180 Hz band on z varies by 18.4 dB, driven by `quarantined/silent2` sitting ~70x below the
others; the low-frequency edge near 50 Hz dominates that band and is the least stable.

## How many silent captures would make rule (a) meaningful

Rule (a) (loopback-pipeline Req 11.5) is a binary VAD check: every silent run must give 0 words
with VAD on. Two observations bear on how many silent captures are enough.

- **As a band-power baseline (if rule (a) were ever made quantitative):** with a per-capture
  spread of about 5 dB (1 sigma ~5 dB) in the played band on z, estimating the silent-mean band
  power to +-2 dB at 95% confidence needs about n = (1.96 x 5 / 2)^2 ~ 24 silent captures. To
  resolve the 18 dB swing in the 50-180 Hz band you would need more, or a tighter band.
- **As the binary VAD check it actually is:** two silent runs both giving 0 words is weak
  evidence that silence reliably gives 0 words, because Whisper's VAD-on behaviour on quiet
  reconstructed audio is itself variable (the earlier slice's VAD-off diagnostics produced
  junk like "Thank you."). A handful of silent captures (proposed 5) would make a 0-word
  outcome more convincing; a single non-zero among them would already flag hallucination.

## Proposal (not applied; the five-run protocol is unchanged)

Keep silent1, A1, A2, silent2, B as the decision run. As a separate, user-approved control run,
I propose capturing N additional silent-only runs (proposed N = 5) under the same conditions,
reporting their per-axis band power in 81-149 Hz and the count of VAD-on words per run, to
bound the silent distribution before trusting rule (a). This would be its own run with
repeat-averaging-style settings, not a change to the decision run. Awaiting approval.
