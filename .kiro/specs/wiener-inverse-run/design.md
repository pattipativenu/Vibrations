# Design Document: wiener-inverse-run

## Overview

One new Run_Variable is tested on one MacBook Air M4: the z-axis reconstruction applies a
coherence-gated Wiener inverse whose transfer function H comes from a separate calibration capture.
Playback is identical to the Previous_Real_Run (40x, s = +73.75 Hz, peak 0.9, volume 100, same two
sentences, same bed/fan surface text, laptop not moved). The official verdict of that run stays
"no signal observed"; this run is its own result.

Order of work, enforced by code (each arrow is a refusal if the earlier step is missing):

```
Software_Precheck (simulated, no hardware)  ->  Calibration_Capture (plays, user-confirmed)
  ->  freeze H + pre-register  ->  speech runs silent1, A1, A2, silent2, B (plays, user-confirmed)
  ->  align -> Wiener on z -> transcribe (VAD on) -> Signal_Rules on z -> report
```

Both playing steps are run by the user with `--i-am-hands-off`. The agent never passes that flag and
runs no playing command (`.kiro/steering/tech.md`). Every command that plays has a `--dry-run`.

Reused unchanged: `tone_response` (`Capture`, `Hardware`, `audio_state`, `check_playback_preconditions`,
`validity_problem`, `regrid`), `freqmap`, `source` (Played_WAV cache and SHA-256), `scoring`,
`transcribe` (provenance), `swcontrol.gate_ok`. Extended, not duplicated: `reconstruct`, `runs`,
`controlled`. New: `wiener.py`, `calibration.py`, `wiener_precheck.py`. The exploratory post-hoc script
`scripts/posthoc_controlled_analysis.py` stays unchanged as a record; its matched-filter and spectra
logic is ported once into `wiener.py`.

## Decisions (D1-D9 approved; D7, D8 and R1 amended by the user)

- **D1 (clarifies Req 6.1): the precheck simulates its own calibration.** The 0.5 gate needs
  coherence values, and "does not use Frozen_H" leaves none. The precheck therefore passes a simulated
  chirp through the synthetic H with the same noise, estimates `H_hat` and `Cxy` with the same
  `estimate_frozen_h` code, and inverts the simulated speech captures with that `H_hat`. This tests the
  estimator, the gate and the inverse together. Alternative: invert with the exact synthetic H and
  coherence 1 everywhere, which tests only the inverse arithmetic and makes the gate trivial.
- **D2: the inverse runs in the STFT domain on the same grid as H.** `scipy.signal.stft/istft`, Hann,
  nperseg 805, noverlap 402. H, Cxy and lambda are then used bin for bin with no interpolation. The
  post-hoc analysis instead used one whole-capture FFT with real/imaginary interpolation of H, which
  mixes a 1 Hz grid with a ~0.011 Hz grid. D2 is a different procedure from the post-hoc one, so the
  precheck is what validates it. Alternative: reproduce the post-hoc procedure exactly.
- **D3: the calibration stimulus is one slow linear chirp per repeat, not a multisine.** A 1 Hz-spaced
  multisine is periodic with period 1 s, so the +-3000 ms lag search (Req 2.5) would have seven equal
  peaks. Chirp: 78 -> 152 Hz (covers 81.25-148.75 Hz with 3 Hz margin), 20 s, 0.5 s ramps, peak 0.9,
  16 kHz float WAV like the speech Played_WAVs, 5 repeats (one `afplay` each).
- **D4: the lag is the peak of the absolute normalized correlation, pre-registered.** This is the rule
  the post-hoc analysis used. The signed correlation, the lag of the correlation envelope (Hilbert
  magnitude) and the 95% peak width are recorded as diagnostics only. Integer-sample alignment leaves a
  phase error of up to `pi f / fs` = 0.58 rad (33 deg) at 148.75 Hz (arithmetic), and a lag one carrier
  cycle off (~8.7 ms at 115 Hz) is possible. A2's flipped sign (-0.80391) in the post-hoc run is
  consistent with that, but its cause is UNVERIFIED.
- **D5: silent runs use sentence A's Played_WAV for lambda as well as for timing.** Silent runs play
  digital silence, so their own Played_WAV PSD is zero and `lambda = Pnn / Pxx` is undefined. Using A's
  PSD gives the silent runs exactly the inverse that A1 gets. The numerator stays the calibration
  silence (Req 4.7).
- **D6: the precheck noise is a wrapped stream.** silent1 and silent2 playback windows are ~92 s each
  (~184 s), but A, B and silence need 91.3 + 102.0 + 91.3 s plus the negative-control inputs. Each input
  takes a contiguous segment of the concatenated stream (silent1 then silent2) at a recorded offset,
  wrapping around when it runs out. Reused noise is disclosed in the precheck file.
- **D7: one chosen gating precheck SNR, fixed in code: +10 dB in the 81.25-148.75 Hz band** (a chosen
  value, not a measured one). The gate accepts a saved pass only if its SNR equals this constant.
  Changing it is a design change, not a rerun. Every precheck attempt is saved, so a failed attempt
  cannot be silently replaced. **Non-gating sweep:** the same precheck also runs at +5, 0 and -5 dB,
  saved in a separate file labelled "simulated, SNR chosen". The sweep is reported only. It cannot
  change the plan, cannot satisfy or block the gate, and `precheck_ok` never reads it.
- **D8 (accepted; Req 3.3 and 8.5 edited): the surface of the Previous_Real_Run was logged.** Its
  manifests record "On a bed in my bedroom, on a soft surface; lid open; fan running in the room; setup
  details not otherwise logged (unknown)". The disclosure is a fixed string: "A Calibration_Capture was
  taken before the speech runs. The surface text is identical to the Previous_Real_Run's recorded text;
  placement beyond that text was not logged, so unchanged placement is the user's statement,
  UNVERIFIED."
- **R1 (resolved): the alignment keeps the matched-filter lag on the known Played_WAV (D4,
  pre-registered).** Every speech-run manifest records `alignment: "supervised (matched filter on the
  known Played_WAV; would not exist for an unknown source)"`, and the report repeats it. One extra
  candidate, **`z_fixedlag`**, is reconstructed with the same Wiener inverse but aligned by the saved
  `play_start` marker plus the median calibration lag (the median of the five chirp repeat lags
  relative to their own `play_start` marks), which uses no speech information. `z_fixedlag` is
  exploratory only, is labelled "exploratory only", is listed in the manifest, and never enters the
  verdict. The verdict stays on `z` (matched-filter lag).

- **D9 (approved): exploratory magnitude-only candidate `z_mageq` (Requirement 9).** |H_s| is the
  centred 5-bin RMS of |Frozen_H| on its own grid (bins about 1.0 Hz at the measured rate, so about
  5 Hz), computed on the full grid so band-edge bins use neighbours inside the 78-152 Hz chirp range.
  G = min(H_ref/|H_s|, 10) in 81.25-148.75 Hz, 0 outside; H_ref = max of |H_s| in the band, so the
  strongest bin gets 0 dB and no bin gets more than +20 dB. H_ref is taken on the frozen-H grid;
  G is floored at 0 dB, which only matters for STFT bins that fall between grid bins at the band
  edges. Output is renormalized to peak 0.9, so
  only the shape of G matters. G is real, so STFT phase is unchanged. It uses no coherence, no lambda,
  no H phase and no speech-run spectrum. Cut: the same `z0 = max(0, lag)` as z. Alternatives
  considered: (a) |H|/sqrt(C) = sqrt(Pyy/Pxx), which does not depend on how well the chirp repeats
  align with each other but is inflated where noise dominates; (b) a median reference, which allows
  attenuation below 0 dB and moves where the cap acts. Chosen: |Frozen_H| itself, so z and z_mageq
  share the same |H| and differ only in gate, lambda and phase.
  - **Where lag error enters.** In the speech runs the matched-filter lag only sets where the z cut
    starts; `wiener_z` and the z_mageq gain are fixed filters built from Frozen_H, so a speech-run
    lag error does not change either filter. Lag error does affect the estimation of H: each chirp
    repeat is aligned by an integer-sample lag before `Pxy` and `Pxx` are averaged, so a phase error
    of up to `pi f / fs` (about 33 degrees at 148.75 Hz) and a misalignment-driven low `|Pxy|` can
    enter H and its coherence.
  - **Bias disclosure.** |Frozen_H| = |mean Pxy| / mean Pxx can be biased low where the repeats are
    poorly aligned with each other (their cross-spectra partly cancel). A low |H_s| raises z_mageq's
    gain at that bin, up to the +20 dB cap. This is one more reason z_mageq is exploratory only.
  - **Tone-sweep wording.** The phase-0 tone-sweep values (`docs/phase0/tone_sweep_report.md`) are
    SNR above the local noise floor, not |H|. Read that way, the z column at peak 0.9 spans about
    25.9 dB from 60 Hz (+11.4) to 100 Hz (+37.3), about 8.5 dB over the 80-140 Hz tones, and about
    18.4 dB if the 150 Hz tone (+18.9) is included. No statement here treats them as a measured
    transfer-function tilt; the first measured |H| is the one `freeze` reports.

## D10 (approved): confirmatory held-out z_mageq session (Requirement 10)

The completed 20261203 session established only an exploratory result for z_mageq (B exact, A2
partial, A1 wrong, rule (b) failed). The confirmatory session freezes z_mageq as the primary axis,
with the unchanged D9 constants, before any fresh calibration or C/D transcript exists. It uses
held-out source text so its evaluation is independent of the A/B transcripts already seen.

New module `src/vibrations/confirmatory.py`, built on the existing pieces and touching no frozen
file:

- `SENTENCES = {"C": "Copper lanterns glowed beside quiet gardens after the evening rain.",
  "D": "Three silver kites circled above distant rivers at dawn."}`; capture order
  `silent1, C1, C2, silent2, D` (keys `None, C, C, None, D`).
- `FUNCTION_WORDS` is the fixed 25-word set in Req 10.4. `content_words(text)` lowercases, keeps
  `[a-z]+` tokens and removes the function words. `overlap_report({A,B,C,D})` returns the content
  sets and the five pairwise intersections; `check_no_overlap` raises `PlanRefused` if any is
  nonempty. This runs before any playback.
- Silent runs make no play call and reuse C's Played_WAV only as the timing and lambda-denominator
  reference (`ref_key = "C" if key is None else key`), the same silence handling the Wiener run uses
  for sentence A. `confirmatory` builds its own `played` dict ({C, D, silence-of-C-length}) and never
  calls `swcontrol.played_files` (which assumes A/B), so no frozen or A/B-specific code changes.
- Per-capture work reuses `controlled._one_run` with `primary_axis = "z_mageq"`, so z_mageq gets the
  `primary` transcript label and every other candidate is labelled exploratory. The one edit in
  `controlled._one_run` picks the other sentence generically (`next(k for k in sentences if k != key)`),
  which is unchanged for A/B and now also serves C/D. `confirmatory` orchestrates the capture loop and
  its own summary rather than `run_controlled`, because the order, the primary axis, the prerequisites
  (no software-control gate; a C/D code-path precheck instead) and the summary all differ.
- `recon_fn` reuses `wiener.reconstruct_wiener` (x, y, pc1, z, z_prev, z_fixedlag) and adds
  `mageq.reconstruct_mageq` as `z_mageq`, exactly as the Wiener run's recon_fn does, and re-verifies
  the confirmatory prereg before each reconstruction.
- Verdict: rules (a)(b)(c) on VAD-on z_mageq only (`scoring.evaluate(runs, "z_mageq")`). The strong-
  signal tier is `sum(own_norm <= 0.5 for C1, C2, D) >= 2`, computed separately and reported beside
  the verdict; it never replaces it. Any invalid capture makes the session `not evaluated`.

### C/D code-path precheck

`confirmatory.run_cd_precheck` reuses the frozen `wiener_precheck` building blocks (`synthetic_h`,
`_apply_synth`, `_sim_capture`, `_sim_calibration`, `_load_noise`, `SYNTH`, `FS`, the +10 dB SNR and
the saved silent1/silent2 noise paths) without editing `wiener_precheck.py`. It simulates
`silent1, C1, C2, silent2, D`, reconstructs with `mageq.reconstruct_mageq` through the simulated
`estimate_frozen_h`, applies the C/D rules and a pure-noise negative control, and saves to
`runs/loopback/confirmatory_precheck/cd_<stamp>.json`, separate from the A/B `wiener_precheck/`
attempt. It records the same source SHA-256 (`wiener.py`, `wiener_precheck.py`, `reconstruct.py`)
plus `mageq.py`, and is labelled "simulated, z_mageq code-path only; not evidence about the real
channel." `cd_precheck_ok(root)` is true only when a saved attempt passed with SNR == 10, the params
and source hashes still match, and its negative control did not meet the rules. It never reads a
sweep file and never touches the A/B attempt.

### Pre-registration and one-variable disclosure

`confirmatory_prereg` extends the Wiener prereg constants with `session_type:
"confirmatory-held-out"`, `primary_axis: "z_mageq"`, the C/D text, content sets, overlap result and
Played_WAV SHA-256, the C/D precheck path and hash, the pinned 20261203 Wiener session, and the
strong-signal tier settings. It is written before the first play and re-verified before each
reconstruction; a change to any z_mageq setting, the gate, band, lambda rule, lag window, C/D text or
`mageq.MAGEQ` refuses reconstruction (`PreregViolation`).

The formal `RunVariables` change against the Wiener session is only `reconstruction`
("coherence-gated Wiener inverse" -> "magnitude-only equalization (z_mageq) primary"). This is not a
single-variable causal comparison: the session also changes the source text (held out on purpose) and
requires a fresh calibration. Both are disclosed. The required statement:

"Against the completed 20261203 Wiener session, the formal RunVariables change only the primary
reconstruction from the coherence-gated Wiener z to z_mageq. This confirmatory session also uses
held-out C/D source text and a fresh required calibration; it is therefore not a one-variable causal
comparison across sessions. The surface text is identical to the prior session's recorded text;
placement beyond that text was not logged, so unchanged placement is the user's statement, UNVERIFIED."

### Report framing

Sections: (1) the primary z_mageq result and the pre-registered rules, labelled real and confirmatory
on held-out C/D text; (2) the strong-signal tier beside it; (3) diagnostics (calibration lags, signs,
coherence, gain range, C1/C2 agreement, supervised lags); (4) exploratory candidates (Wiener z,
z_prev, z_fixedlag, x, y, pc1). The report states that a signal-observed result supports but does not
prove a general method, that this is one session, that the prior Wiener verdict and its exploratory
z_mageq outcome are unchanged, and that a no-signal result ends the plan (stop and report), not a new
session.

### Property 14: confirmatory held-out integrity
The C/D content-word sets share no word with each other or with A or B; a nonempty overlap refuses the
plan before any capture; the verdict uses z_mageq only; the strong-signal tier is reported but never
changes the verdict; editing any C/D prereg field refuses reconstruction.

**Validates: Requirements 10.1, 10.2, 10.4, 10.8, 10.9, 10.10**

## D10A (approved): sign-consistent primary z_mageq_sc (Amendment 10A)

New module `src/vibrations/signcons.py`. It imports wiener's helpers (`to_sensor_grid`, `_bandpass`,
`_welch`, `_csd`, `_measured_fs`, `match_lag`, `MIN_REPEAT_Z`, `LAG_SEARCH_S`, the Welch constants)
and mageq's `reconstruct_mageq`; it edits neither file.

    SIGNCONS = {"window_samples": 5,
                "majority": "more common sign of the usable repeats' absolute-peak correlations",
                "tie": "sign of the usable repeat with the largest |corr|",
                "selection": "largest |corr| among lags within +-5 samples whose sign equals the
                              majority sign",
                "fallback": "keep the absolute-peak lag and flag the repeat",
                "no_op": "H_sc equals Frozen_H when all signs agree"}
    DESPIKE = {"k": 5.0, "scale": 1.4826, "centre": "median", "spread": "MAD",
               "signal": "band-passed z (81.25-148.75 Hz) over the analysis window",
               "use": "the clipped band-passed z replaces z as the reconstruction input",
               "applies_to": "z_mageq_sc_despike only"}

- `corr_at_lags(z, x, rate, lags)`: the same signed, locally normalized correlation `match_lag` uses,
  at given lags; a test checks it equals `match_lag`'s `corr_signed` at the peak.
- `choose_lags(peaks, curves)`: the rule of 10.14 on per-repeat correlation values, returning chosen
  lags, signs, changed/flagged flags and the majority sign.
- `estimate_frozen_h_sc(cal_dir)`: the same steps as `wiener.estimate_frozen_h` (usable set, overlap
  trimming, averaging Pxy, Pxx and Pyy across repeats, never time series) at the chosen lags. Returns
  (FrozenH, report). With no changed repeat its H, C and Pnn equal Frozen_H's.
- `despike(zb)`: clip to median +- 5 x 1.4826 x MAD. In `z_mageq_sc_despike` the clipped band-passed
  z replaces the raw z column as the input to the same `reconstruct_mageq` call with H_sc, so it
  changes the reconstruction input, not only a bound. A test checks that the despiked candidate
  equals `reconstruct_mageq` applied to the clipped band-passed z.
- `sc_candidates(t, xyz, ref, fh, fh_sc, p, marks)`: the existing Wiener set (x, y, pc1, z, z_prev,
  z_fixedlag) and `z_mageq` from Frozen_H, plus `z_mageq_sc`, `z_mageq_sc_despike` and `z_wiener_sc`
  (the Wiener `z` from `reconstruct_wiener` with H_sc). All are cut at the same matched-filter lag.

What the rule can fix (arithmetic; UNVERIFIED on real data): the chirp matched-filter peak is about
sinc(74 Hz tau) cos(2 pi 115 Hz tau), with opposite-sign lobes about +-4.35 ms from the main lobe at
about 84% of its height. A wrong-lobe pick is fixed exactly. A true polarity inversion is corrected
exactly near 115 Hz, with residual phase error up to about +-0.3 pi at the band edges, so coherence
recovers mostly but not fully. A full-cycle (8.7 ms) disagreement between repeats is not detected.
In a calibration whose signs already agree, z_mageq_sc equals z_mageq. On the saved 20261203
calibration (read-only recomputation), repeat 5 moves from +209 to +213 samples (corr +0.569 to
-0.531) and the share of bins with C >= 0.5 goes from 14/67 with Frozen_H to 60/67 with H_sc.

`freeze` computes both H in memory, refuses if either file already exists, then writes frozen_h.npz
and frozen_h_sc.npz. It prints the sign-consistency report and the share of bins with C >= 0.5 for
both, never rewrites an existing file, and makes no continue/abort decision.

The C/D precheck builds two simulated calibrations: the existing one (unflipped) and the same one
with repeat 5's z polarity-inverted about its segment mean (flipped), made by post-processing the
saved simulated sensor.csv so wiener_precheck.py is untouched. The unflipped case is the hard gate
(signal on z_mageq_sc, negative control not meeting the rules). The flipped case always runs; its
rules, transcripts and both C >= 0.5 shares are saved and printed. It does not enter `cd_precheck_ok`.
If it fails, the precheck command prints a STOP line, exits non-zero (4), and the user's plan stops
before calibration; nothing is tuned.

Prereg additions: `primary_axis: "z_mageq_sc"`, `signcons: SIGNCONS`, `despike: DESPIKE`,
`frozen_h_sc_sha256`, the 10.16 disclosure, and a RunVariables reconstruction value of
"magnitude-only equalization, sign-consistent |H| (z_mageq_sc) primary". Against the 20261203 Wiener
session the formal one-variable change stays `reconstruction` only; the D10 held-out-text and
fresh-calibration disclosure is unchanged.

Run order (enforced by the freshness rule and the precheck source hashes): commit all 10A code; run
the C/D precheck; then calibrate (created after the precheck pass); then freeze; then
confirmatory-run. Any later edit to a hashed file invalidates the precheck.

### Property 15: sign consistency
With all signs agreeing, H_sc equals Frozen_H. A polarity-inverted or wrong-lobe repeat is realigned
to the majority sign within +-5 samples. frozen_h.npz is never modified. Any change to SIGNCONS,
DESPIKE, either H hash or the primary axis refuses reconstruction.

**Validates: Amendment 10A criteria 10.1, 10.6, 10.8, 10.14, 10.15**

## Architecture

```mermaid
flowchart TD
  PC[wiener_precheck: synthetic H + chirp + saved silent noise] --> PK[(wiener_precheck/key.json)]
  PK -->|pass, SNR = +10 dB| CAL
  CAL[calibration.run_calibration: >=20 s silence, then 5 chirp repeats] --> CD[(calibration run dir, kind=calibration)]
  CD --> FH[wiener.estimate_frozen_h: align each repeat, average Pxy and Pxx, H and Cxy]
  FH --> FZ[(frozen_h.npz + sha256)]
  FZ --> PR[(prereg.json written before first speech playback)]
  PR --> RUN[controlled.run_controlled with Wiener reconstruction]
  RUN --> AL[wiener.match_lag per capture, lags recorded]
  AL --> WZ[wiener.wiener_z on z only, gate 0.5, lambda from calibration silence]
  WZ --> RC[reconstruct: inverse shift -s, speech band-limit, x40, 16 kHz; z_fixedlag exploratory]
  RC --> TR[transcribe: provenance, VAD on]
  TR --> SC[scoring.signal_rules on z; x, y, pc1 exploratory]
```

## Sequence: speech run

```mermaid
sequenceDiagram
  actor U as User
  participant CLI as scripts/loopback.py wiener-run
  participant R as runs.py
  participant W as wiener.py
  participant C as controlled.py
  U->>CLI: wiener-run --surface "<same bed/fan text>" --i-am-hands-off
  CLI->>R: pinned previous run (exact dirs), one-variable check on reconstruction
  CLI->>W: precheck pass present? frozen H present and matches surface, volume, peak?
  CLI->>W: write prereg.json (gate, band, lambda rule, lag window, hashes, commit)
  loop silent1, A1, A2, silent2, B
    CLI->>C: preconditions, volume 100, countdown, capture, play, restore volume
    C->>W: match_lag(z, Played_WAV) then wiener_z with frozen H and lambda
    C->>C: reconstruct, transcribe (VAD on), score
  end
  C-->>U: Signal_Rules on z, diagnostics, disclosures
```

## Components and Interfaces

### `src/vibrations/wiener.py` (new)

```python
BAND = (81.25, 148.75)
NPERSEG, NOVERLAP, WINDOW, DETREND = 805, 402, "hann", "linear"
GATE = 0.5                       # pre-registered
LAG_SEARCH_S = 3.0               # pre-registered
MIN_SILENT_S = 20.0              # Req 1.5

@dataclass(frozen=True)
class Lag:
    samples: int; ms: float; corr_signed: float; corr_abs: float
    z_score: float; width95_ms: float; envelope_lag_ms: float

@dataclass(frozen=True)
class FrozenH:
    f: np.ndarray; H: np.ndarray; C: np.ndarray        # 1 Hz grid, complex H
    Pnn_silent: np.ndarray                              # calibration silent segment PSD
    lags: list[Lag]; source_dir: str; sha256: str

def to_sensor_grid(played: np.ndarray, t: np.ndarray, t0: float, lag_samples: int = 0) -> np.ndarray: ...
def match_lag(z: np.ndarray, x: np.ndarray, rate: float, search_s: float = LAG_SEARCH_S) -> Lag: ...
def estimate_frozen_h(cal_dir: str) -> FrozenH: ...          # refuses any dir that is not kind=calibration
def lambda_of(Pnn: np.ndarray, Pxx_speech: np.ndarray) -> np.ndarray: ...
def wiener_z(y: np.ndarray, rate: float, fh: FrozenH, lam: np.ndarray, gate: float = GATE) -> np.ndarray: ...
def fixed_lag_samples(fh: FrozenH, marks: dict) -> int: ...      # play_start marker + median calibration lag
def reconstruct_wiener(t, xyz, played_ref, fh, p: ReconParams) -> tuple[dict, list[Lag], float]: ...
# returns candidates x, y, pc1 (previous reconstruction), z (Wiener, matched-filter lag),
# z_fixedlag (Wiener, fixed lag; exploratory only), z_prev (previous z; diagnostic)
```

```pascal
ALGORITHM estimateFrozenH(calDir)
BEGIN
  ASSERT manifest(calDir).kind = "calibration" AND silent segment >= 20 s
  Pnn <- welch(silent z segment)                         // same Welch settings everywhere
  FOR each repeat r DO
    x_r <- to_sensor_grid(chirp WAV)                     // band-limit, np.interp onto sensor time
    lag_r <- match_lag(z_r, x_r, +-3000 ms) ; record lag_r
    (x_r, y_r) <- overlap of x_r and z_r shifted by lag_r
    Pxx_r <- welch(x_r) ; Pxy_r <- csd(x_r, y_r) ; Pyy_r <- welch(y_r)
  END FOR
  Pxx <- mean(Pxx_r) ; Pxy <- mean(Pxy_r) ; Pyy <- mean(Pyy_r)    // average spectra, never time series
  H <- Pxy / Pxx ; C <- |Pxy|^2 / (Pxx * Pyy)
  RETURN FrozenH(H, C, Pnn, lags, calDir, sha256)
END

ALGORITHM wienerZ(y, fh, lam, gate)                       // y: z aligned by its own lag, band-limited
BEGIN
  Y <- stft(y, hann, 805, 402)                            // bins on the same 1 Hz grid as H
  FOR each bin k in BAND DO
    IF fh.C[k] >= gate THEN Xhat[k] <- Y[k] * conj(fh.H[k]) / (|fh.H[k]|^2 + lam[k])
    ELSE Xhat[k] <- 0
  END FOR
  RETURN istft(Xhat)
END
```

`lam[k] = fh.Pnn_silent[k] / Pxx_speech[k]`, where `Pxx_speech` is the Welch PSD (same settings) of the
Played_WAV on the sensor grid, as stored (float32, peak 0.9, not renormalized), so `lam`, `|H|^2`
and the chirp share one amplitude scale. For silent runs the Played_WAV is sentence A's (D5).

### `src/vibrations/calibration.py` (new)

```python
def make_chirp(f0=78.0, f1=152.0, dur_s=20.0, sr=16000, peak=0.9, ramp_s=0.5) -> np.ndarray: ...
def run_calibration(hw: tr.Hardware, surface: str, n_repeats: int = 5, root=RN.ROOT, log=print) -> str: ...
```

Run order inside one capture: 3 s countdown, 5 s baseline, **>= 20 s silent segment with no playback**,
then 5 x (`afplay` chirp, 3 s tail). Segment marks are saved (`silent`, `repeat_1` ... `repeat_5`) with
raw `sensor.csv`. Manifest `kind = "calibration"`, so `runs.previous_real_run` never selects it.
Preconditions, volume restore on every exit path and validity checks are the controlled run's.

### `src/vibrations/wiener_precheck.py` (new)

```python
PRECHECK_SNR_DB = 10.0           # chosen (D7)
def synthetic_h(f: np.ndarray) -> np.ndarray: ...     # fixed, non-flat
SWEEP_SNRS_DB = (5.0, 0.0, -5.0)   # non-gating, reported only
def run_precheck(root=RN.ROOT, run=subprocess.run, log=print) -> dict: ...   # gating +10 dB, then the sweep
def precheck_ok(root=RN.ROOT) -> tuple[bool, str]: ...
```

`synthetic_h` is magnitude 1 with a +6 dB bump at 100 Hz, a -9 dB dip at 125 Hz and a gentle tilt of
-3 dB across the band, with phase `-2 pi f 0.012 s` plus a fixed second-order all-pass. These numbers
are chosen and are written to the precheck file first.

```pascal
ALGORITHM runPrecheck()
BEGIN
  params <- {synthetic H spec, SNR = +10 dB, noise files by exact path, wrap offsets, seeds}
  WRITE params to wiener_precheck/<key>.json ; record sha256(params)      // before anything runs
  FOR input IN {A, B, silence} DO
    x <- shifted Played_WAV ; y_clean <- applyH(x, synthetic H) ; y <- y_clean + noise at +10 dB (band)
  END FOR
  chirp_y <- applyH(chirp) + noise ; fh_hat <- estimate_frozen_h(simulated calibration)      // D1
  lambda numerator <- precheck noise PSD (precheck only; Req 6.8)
  results <- inverse(A, B, silence) -> reconstruct -> transcribe -> signal_rules on z
  negative <- inverse(noise only for A, B, silence) -> reconstruct -> transcribe -> signal_rules on z
  passed <- results meet signal rules AND negative control does NOT meet them
  APPEND outcome, label "simulated; noise from saved silent captures, not the calibration silent segment"
  FOR snr IN {+5, 0, -5} DO                         // non-gating sweep, separate file
    run the same chain at snr ; SAVE to wiener_precheck/<key>_sweep.json, label "simulated, SNR chosen"
  END FOR
END
```

`precheck_ok` is true only if a saved file exists whose SNR equals `PRECHECK_SNR_DB`, whose params hash
still matches the hash recorded before the run, and whose outcome is a pass. It never reads the sweep
file.

### `src/vibrations/mageq.py` (new; exploratory, Requirement 9)

```python
MAGEQ = {"name": "z_mageq", "smoothing_bins": 5,
         "smoothing": "centred RMS of |H| on the frozen-H grid (~5 Hz)",
         "reference": "max of smoothed |H| over the band", "cap_db": 20.0,
         "band_hz": [81.25, 148.75], "coherence_gate": None, "lambda": None,
         "phase": "unchanged", "alignment": "same matched-filter lag as z",
         "label": "exploratory, magnitude-only; not the pre-registered z"}
def smoothed_mag(fh: W.FrozenH) -> np.ndarray: ...
def mageq_gain(fh: W.FrozenH, f: np.ndarray) -> np.ndarray: ...   # real; 0 outside band, 1..10 inside
def gain_summary(fh: W.FrozenH) -> dict: ...   # min/max dB over the band, bins at the cap (freeze report)
def mageq_z(y: np.ndarray, fs: float, fh: W.FrozenH) -> np.ndarray: ...
def reconstruct_mageq(t, xyz, fh, p: R.ReconParams, lag_samples: int) -> np.ndarray: ...
```

The band comes from `W.BAND` and the STFT from wiener.py's own helpers (imported, not edited), so the
settings match z by construction. The same Butterworth pre-filter as `wiener_z` is applied before the
STFT. The shift and speed-up call `R.reconstruct` on a z-only column with `sweep_bandlimit=False`, as
`reconstruct_wiener` does for z. wiener.py, wiener_precheck.py and reconstruct.py are not edited, so
the precheck source hashes and `precheck_ok` are unchanged. The precheck does not cover z_mageq; it
gates z only.

Wiring: `wiener_run.recon_fn` adds `cands["z_mageq"]` using the lag returned by `reconstruct_wiener`.
`controlled.run_controlled` already writes, hashes and transcribes every candidate that `recon_fn`
returns, so controlled.py needs no change. `freeze` also prints the z_mageq gain range (min and max dB
over the band, and the number of bins at the +20 dB cap), report-only.

prereg.json gains `"exploratory": {"z_mageq": MAGEQ}`; `verify_prereg` compares it with
`mageq.MAGEQ` and raises `PreregViolation` on any difference.

Report: a new table "z variants (only z decides the verdict)", rows capture x {z (pre-registered),
z_prev, z_fixedlag, z_mageq}, columns VAD segments, transcript, own/other WER raw and normalized
(sentence runs) or word count (silent runs), plus rules (a)(b)(c) per variant labelled exploratory.
Before this change x, y, pc1, z_fixedlag and z_prev transcripts were only in each capture's manifest
and the report named them in one line.

### Extensions to existing modules

- `runs.py`: `RunVariables` gains `reconstruction: str = "band-limit-and-shift"` (last field, defaulted,
  so the pinned manifests still load). `KINDS` gains `"calibration"`. New
  `pinned_previous_run(dirs: dict) -> tuple[str, RunVariables, list[str]]` takes the exact directories
  of the pinned run (listed in the glossary of the requirements), checks each exists with `kind` real,
  `status` complete, the expected `created` stamp, `shift_params.s_hz` 73.75 and identical
  `run_variables`, and refuses otherwise. No glob.
- `reconstruct.py`: `write_recon` iterates `cands` instead of `CANDIDATES`, so a diagnostic
  `z_prev` (the previous z) can be written beside x, y, z (Wiener), pc1. `ReconParams` is unchanged.
- `controlled.py`: `ControlledPlan` gains `reconstruction`; `run_controlled` takes an optional
  `recon_fn` (default: the existing call). `build_plan` takes `previous=` from `pinned_previous_run`.
  The disclosure strings (D8) are added to the manifest and to the one-variable caveat.
- `scripts/loopback.py`: subcommands `wiener-precheck` (software only), `calibrate` and `wiener-run`
  (play; require `--i-am-hands-off`, support `--dry-run`, refuse placeholder surfaces).

## Data Models

Calibration manifest (`kind: "calibration"`): `stimulus` (path, sha256, f0, f1, dur_s, peak),
`segments` (`silent`, `repeat_1`..`repeat_5` as `[start_idx, end_idx]`), `lags` (one `Lag` per repeat),
`audio_before`, `audio_used`, `run_variables` (volume, peak, surface), `sensor`, `status`,
`status_reason`. `frozen_h.npz`: `f`, `H`, `C`, `Pnn_silent`, Welch settings, `source_dir`, `sha256`.

`prereg.json`, written before the first speech playback and re-verified before every reconstruction:

```json
{
  "primary_axis": "z", "signal_rules": "loopback-pipeline Req 11.5 (a)(b)(c)",
  "gate": 0.5, "band_hz": [81.25, 148.75], "lag_search_s": 3.0,
  "min_repeat_z": 8, "min_usable_repeats": 3,
  "exploratory": {"z_mageq": {"smoothing_bins": 5, "cap_db": 20.0, "...": "mageq.MAGEQ, all fields"}},
  "welch": {"window": "hann", "nperseg": 805, "noverlap": 402, "detrend": "linear"},
  "lambda_rule": "silent calibration segment PSD / Played_WAV PSD; silent runs use sentence A's",
  "inverse": "STFT-domain Wiener on z only; x, y, pc1 previous reconstruction",
  "frozen_h_sha256": "...", "precheck_file": "...", "precheck_sha256": "...",
  "previous_real_run": {"summary": "runs/loopback/20261203_123258_703669_controlled_summary", "dirs": {}},
  "git_commit": "...", "git_dirty": false, "written_before_first_playback": true
}
```

Speech-run manifests add `reconstruction`, `alignment` (the supervised-alignment statement above),
`lag` (every field of `Lag`), `fixed_lag_samples`, `prereg_sha256`,
`frozen_h_sha256`, `calibration_dir`, `disclosures`, and the real/simulated label. Fields are format
placeholders until a run writes them.

## Error Handling

| Condition | Response |
|---|---|
| Precheck missing, SNR differs from the constant, params hash changed, outcome not a pass, or negative control met the signal rules | `PlanRefused`; no calibration or speech playback (Req 6.3, 6.7) |
| Calibration silent segment missing or under 20 s | Refuse `wiener_z` (Req 4.7) |
| A speech or silent run supplied as the lambda numerator source | `ValueError` before any computation (Req 4.7) |
| `estimate_frozen_h` called on a dir that is not `kind: calibration`, or on a speech capture | `ValueError` (Req 2.1, 2.3) |
| Calibration surface, volume or peak differs from the speech plan | Refuse `wiener-run` (Req 2.4) |
| Pinned previous-run directory missing, not complete real, or variables inconsistent | `PlanRefused`, no fallback to a glob (Req 3.3) |
| More than one counted Run_Variable change | `PlanRefused` (loopback-pipeline Req 14.3) |
| `prereg.json` missing, or gate, band, lambda rule or lag window differs from it at reconstruction | Refuse reconstruction and transcription (Req 4.4) |
| Chirp repeat lag at the edge of +-3000 ms, or repeat correlation z-score below `MIN_REPEAT_Z` (8) | Repeat flagged in the manifest and excluded from the average, with the exclusion recorded; fewer than 3 usable repeats refuse the freeze |
| Wrong output device, muted, volume unreadable, no sensor samples, rate out of tolerance | Same aborts as the controlled run; capture stopped, volume restored |
| Real `Hardware` under pytest | `RealHardwareInTests` (existing guard) |
| Smoothed |H| is 0 at a bin (z_mageq) | Gain takes the cap (+20 dB); no division by zero |
| z_mageq settings in `prereg.json` differ from `mageq.MAGEQ` at reconstruction | `PreregViolation`; reconstruction refused (Req 9.3) |

**Design edit (MIN_REPEAT_Z 5 -> 8).** The z-score floor is 8, raised from the first proposal of 5 on
fake data, before any real calibration data existed. Reason: the earlier matched-filter z-scores were
10.7-11.0 for speech runs and 3.8-5.8 for nulls, so a floor of 5 sat inside the null range. The value 8
is in `wiener.MIN_REPEAT_Z` (committed in task 2, `401c3fa`, so the precheck's `wiener.py` hash already
covers it) and is pre-registered in `prereg.json` as `min_repeat_z`. The 3-repeat minimum
(`MIN_USABLE_REPEATS`) is unchanged and is pre-registered as `min_usable_repeats`. Neither is tuned
after a real capture.

## Correctness Properties

### Property 1: Calibration recovers a known H
For a simulated chirp through a known H with integer-sample delays and jittered start lags,
`estimate_frozen_h` returns `|H|` within 0.5 dB and phase within 5 degrees on bins with `C >= 0.9`.
With non-integer delays the phase error is bounded by `pi f / fs`.

**Validates: Requirements 2.1, 2.5**

### Property 2: Noiseless inverse recovers the input
With `lambda -> 0`, the gate open and a noiseless `y = H x`, `wiener_z` returns `x` in 81.25-148.75 Hz
within 1e-2 relative RMS (chosen).

**Validates: Requirements 4.1**

### Property 3: The gate zeroes low-coherence bins
Every bin with `C < 0.5` contributes exactly zero to the output spectrum.

**Validates: Requirements 4.1, 4.4**

### Property 4: Speech lag never reaches H
`estimate_frozen_h` accepts only a calibration directory, and its output is unchanged by any speech
or silent lag.

**Validates: Requirements 2.1, 2.3, 4.6**

### Property 5: Lambda numerator provenance
The numerator is the calibration silent segment, at least 20 s; any other source or a shorter segment
is refused; silent speech runs never supply it.

**Validates: Requirements 1.5, 4.7**

### Property 6: Precheck integrity
The precheck's synthetic H, SNR and noise paths are in the file and hashed before it runs; any later
change makes `precheck_ok` false; a negative control that meets the signal rules fails the precheck;
the precheck module does not import or read `FrozenH` from a real calibration.

**Validates: Requirements 6.1, 6.2, 6.3, 6.5, 6.6, 6.7, 6.8**

### Property 7: One counted variable
Against the pinned previous run, the only counted change is `reconstruction`; the calibration is not a
Run_Variable; a mismatched pin refuses the plan; the disclosure text is in the manifest.

**Validates: Requirements 3.3, 6.4, 8.5**

### Property 8: No playback without the prerequisites
No code path reaches `play` unless the precheck pass, the frozen H, the matching calibration surface,
volume and peak, the pre-registration and the one-variable check all hold.

**Validates: Requirements 1.3, 2.4, 6.3**

### Property 9: Pre-registration is immutable
Changing the gate, band, lambda rule or lag window after `prereg.json` is written makes reconstruction
refuse.

**Validates: Requirements 4.4, 5.2**

### Property 10: Provenance and scoring
Whisper receives only listed Recon_WAVs; the verdict uses z only, and x, y, pc1 and `z_fixedlag` appear
only as exploratory and never change the verdict.

**Validates: Requirements 4.2, 4.5, 5.1, 5.3, 5.4**

### Property 11: The non-gating sweep cannot move the gate
`precheck_ok` is identical with and without the sweep file present, and any sweep outcome leaves the
plan and the gate unchanged.

**Validates: Requirements 6.2, 6.3**

### Property 12: z_mageq gain bounds and phase
G is real; it is 0 outside 81.25-148.75 Hz and between 1 and 10 (0 to +20 dB) inside. With flat |H|,
an in-band multitone comes out within 1e-2 relative RMS of the input; a 117 Hz tone keeps its phase
within 1 degree and its amplitude scales by G.

**Validates: Requirements 9.1, 9.2**

### Property 13: z_mageq is exploratory only
The verdict is unchanged when only z_mageq transcripts change; editing any z_mageq field in
`prereg.json` refuses reconstruction.

**Validates: Requirements 9.3, 9.4**

## Testing Strategy

- Fake hardware only (`Hardware` guard); no `afplay`, sensor or real Whisper in unit tests. Whisper is
  faked for provenance and scoring tests.
- `hypothesis` for Properties 1, 2, 3, 5 and 9 over seeded synthetic signals; example tests for
  Properties 4, 6, 7, 8, 10 and 11.
- The precheck itself (`wiener-precheck`) runs real Whisper on simulated data, not under pytest.
- `--dry-run` prints the pinned run, the one-variable result, the precheck status, the frozen-H status
  and the files it would write, and plays nothing.
- Regression: existing 309 tests keep passing; `RunVariables` stays loadable from the pinned manifests.

## Verified vs unverified

| Item | Status | Check |
|---|---|---|
| Pinned run's five dirs match the post-hoc inputs | VERIFIED (summary lists them) | `runs/loopback/20261203_123258_703669_controlled_summary` |
| Pinned run logged its surface text | VERIFIED (manifests) | D8 |
| Matched-filter lag is stable to a carrier cycle | UNVERIFIED (A2 sign flip) | Calibration lags, envelope lag diagnostic |
| H at chirp level (peak 0.9, flat) equals H at speech level (lower per-bin power) | UNVERIFIED | 0.9 vs 0.3 sweep differences were mostly under the linear 9.5 dB |
| H is stable between the calibration and the speech runs | UNVERIFIED | No second calibration is planned |
| STFT-domain inverse matches the post-hoc whole-FFT results | UNVERIFIED (D2) | Precheck, then the run |
| Fixed-lag alignment (no speech information) reaches the matched-filter result | UNVERIFIED | `z_fixedlag`, exploratory only |
| Bed and fan effects | UNVERIFIED, not varied | A later one-variable run |
| |Frozen_H| is unbiased where chirp repeats align poorly | UNVERIFIED; can be biased low, raising z_mageq gain up to +20 dB | `freeze` repeat lags and gain range (D9) |
| Magnitude-only equalization helps transcription | UNVERIFIED | z_mageq, exploratory only |
| Success on one session | Not proof of a general method | Req 8.2 |

## Requirements covered outside the properties

| Requirement | Where the design handles it |
|---|---|
| 1.1, 1.2 | `calibration.make_chirp` and `run_calibration` (D3: 78-152 Hz chirp, peak 0.9, volume 100, 5 repeats, one `afplay` each) |
| 1.4 | Calibration manifest records surface text and placement; `wiener-run` compares them (Error Handling) |
| 2.2 | `frozen_h.npz` holds `H`, `C` on the 1 Hz grid, written before `prereg.json` |
| 3.1, 3.2 | Speech plan reuses the controlled run's Played_WAVs, volume and surface text; no desk move is a user instruction, recorded in `prereg.json` |
| 3.4 | Preconditions, volume restore, validity checks and provenance come from `controlled.run_controlled` unchanged |
| 4.3 | Lambda rule in `wiener.lambda_of` and `prereg.json` |
| 7.1-7.4 | Report section: per-capture `Lag` fields (signed correlation, lag, z-score, 95% width, envelope lag), A1/B nulls on silent runs, 1 Hz calibration coherence, A1-vs-A2 coherence, A2 sign. None of these changes the verdict |
| 9.5, 9.6 | z-variants report table; MAGEQ constants pre-registered, never retuned (D9) |
| 8.1-8.4 | Fixed report strings: coarse phase (95% width 12.42 ms, bound `pi f / fs` = 33 deg at 148.75 Hz), one session, real vs simulated labels, no change to the controlled-run verdict |
