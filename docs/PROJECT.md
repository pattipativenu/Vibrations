# Vibrations: project log

One page of record. Measured facts only. Details: `docs/phase0/results.md`, `docs/phase0/probe_raw.txt`.

## Idea
Typed text -> `say` -> 16 kHz WAV -> slow 40x by resampling -> `afplay` on the built-in speakers
-> accelerometer -> rebuild -> speed up 40x -> 16 kHz -> whisper.cpp -> compare with the typed text (WER).
Scope: loopback self-test on one MacBook Air M4 (Mac16,13, macOS 26.7.4). Not eavesdropping.

## Fixed constants
40x, 16 kHz WAV, no microphone, terminal, local Apple Silicon, Python via uv. Ask before changing.

## What was done (2026-12-02), in order
1. Scaffold: uv project, `macimu==0.2.0`, MIT LICENSE, .gitignore.
2. Hardware probe: MacBook Air M4, 16 GB, macOS 26.7.4. `IMU.available()` True. `whisper-cli` was missing.
3. Sensor read, no sudo: `IOHIDDeviceOpen` succeeds as uid 501. macimu refuses unless euid==0, so scripts patch
   `macimu.os.geteuid` in-process. Rate 804.9 Hz (timestamps), intervals 1.241-1.244 ms, noise 0.48-1.47 mg std per axis (tone-test baselines; quiet phase0a reads 0.58-0.85 mg).
   macimu `decimation` just drops samples (read in `_spu.py`), so `decimation=1` is used.
4. Homebrew not installed. Built whisper.cpp v1.9.6 from source (cmake via uvx, Metal on). Models:
   ggml-large-v3 (3,095,033,483 bytes), ggml-silero-v5.1.2 (885,098 bytes). Smoke test on `say` audio worked.
5. Tone check (built-in speakers): 100 Hz clear (+22 to +30 dB). 20 Hz absent, 50 Hz marginal, even at volume 100.
   Peaks at 60/100/150 Hz during 20 and 50 Hz tones (odd multiples). Cause UNVERIFIED.
6. Thin slice at 40x, volume 100, controls silent1, A1, A2, silent2, B: Silero VAD found 0 speech segments in all
   20 reconstructed files; empty transcripts. No playback-related increase in 2-200 Hz sensor power. Cross-correlation
   of played waveform with sensor: 0.02-0.07, same for right/wrong reference and silence. VAD-off Whisper said
   "Thank you." on silent controls too (hallucination).

## Verdict so far
- 2026-12-02 pilot (items 1-6 above): no speech signal recovered at 40x.
- 2026-12-03, pre-registered verdicts: the controlled 40x run and the Wiener inverse run, both "no signal
  observed"; the confirmatory held-out session with magnitude-only equalization (`z_mageq_sc`), "signal
  observed", with the caveats in its section below. One session on one device; not proof of a general method.
- Not yet tested: a smaller slow-down factor, an external speaker, another volume, another placement.

## Decisions
- Option 1 for sensor access: patch geteuid in-process, no sudo. Replace with an own reader only if time allows.
- README must state: no sudo needed on this device (M4 MacBook Air, macOS 26.7.4).
- Pilot only, no 20x3 benchmark. Controls stay in every benchmark.
- Replay site is built from recorded sessions only. No fake live mode.

## Closed items (2026-12-02)
- "MacBook AirSpeakers": a display wrap on the user's side, not a project bug. All artifacts say "MacBook Air Speakers".
- Short tone segments (0.9: tone_80, tone_140; 0.3: tone_30, tone_110): the tone audio is full length in the
  sensor; `afplay` exited sooner after the audio ended. Cause of the varying exit delay UNVERIFIED. No effect on
  results (the 9 s analysis window lies inside the tone).
- Regridded vs raw timestamps: at most 0.28 dB difference, but only on `runs/tone/run_20261202_160757.csv`
  (12 irregular intervals). Not checked on the sweep runs (about 110-120 irregular intervals each).

## Open questions
- Hosting service for the site.
- Is a smaller factor than 40x allowed? (needs user approval; 40x is a fixed constant)
- Why the sensor shows harmonics but not the fundamentals (UNVERIFIED).

## Process notes
- The first slice parser reported VAD segments as `None` for 0 segments. Fixed afterwards. Results unaffected.
- Volume was changed to 75/100 for tests and restored to 56.

## Deadline and spec status
- Deadline: Dec 4, 2026, 2:00 PM PT.
- `phase0-feasibility`: implemented (tasks 1-7). The optional property tests were added later with
  `hypothesis` (`082a872`). Tone sweep at 0.9 and 0.3 done; report in `docs/phase0/tone_sweep_report.md`.
- `loopback-pipeline`: implemented (tasks 1-7, commits `5031a96` to `534da38`); its controlled 40x run is
  `runs/loopback/20261203_123258_703669_controlled_summary`.
- `wiener-inverse-run`: implemented (tasks 1-10 and Amendment 10A); only checkpoint 5a.4 is open.
- `replay-dashboard`: no spec exists; not started.
- Pass/fail now comes from each session's pre-registered signal rules, not from the thin slice.
- Tests: `uv run pytest` exit 0, 791 passed, 0 skipped (commit `5564c10`, 2026-12-04).

## wiener-inverse-run (2026-12-03)
One new variable: z reconstruction by a coherence-gated Wiener inverse, H from a separate chirp calibration.
Playback otherwise identical to the pinned controlled run (`runs/loopback/20261203_123258_703669_controlled_summary`,
verdict "no signal observed", unchanged by this work). Spec: `.kiro/specs/wiener-inverse-run/`.
- Status: tasks 1-6 done with fake hardware only; no task ran `calibrate`, `wiener-run` or any playback.
- Software precheck: one attempt, `runs/loopback/wiener_precheck/gate_20261203_135435_354455.json`, passed at +10 dB
  and in the non-gating sweep at +5, 0, -5 dB. Simulated: a code-path check, not evidence about the real channel.
- Pre-registered constants: gate 0.5; band 81.25-148.75 Hz; Welch/STFT Hann 805/402, linear detrend; lag window +-3000 ms;
  lambda = calibration silent PSD (>= 20 s) / Played_WAV PSD; precheck SNR +10 dB; `MIN_REPEAT_Z` = 8 (raised from 5 on fake
  data before any real calibration data), at least 3 usable repeats.
- Run order (user, `--i-am-hands-off`): `calibrate`, then `freeze <dir>` (compute only; user decides), then `wiener-run`.
- Open: `MIN_REPEAT_Z` and `MIN_USABLE_REPEATS` comments in `wiener.py` still say "proposed"; editing the file would
  invalidate the precheck hash, so the comment stays until a deliberate precheck rerun.
- UNVERIFIED: placement unchanged from the previous run (user's statement); H stable between calibration and speech runs;
  cause of A2's sign flip in the post-hoc analysis; STFT-domain inverse vs the post-hoc whole-FFT results.
## wiener-inverse-run: completed real session (2026-12-03)
- Calibration: `runs/loopback/20261203_163416_110278_calibration`; five chirp repeats were usable
  (matched-filter z-scores 24.8-27.0), with no exclusions. `frozen_h.npz` SHA-256:
  `366e05421e6245443f1329087dcc96ca784a6d6c16e949df1151d63885590b83`.
- Calibration coherence reached the fixed C >= 0.5 gate in 14 of 67 1 Hz bins (0.209 share), chiefly
  103-115 Hz plus 117 Hz. The gate, band and all other pre-registered constants stayed unchanged.
- The official, pre-registered Wiener z result is **no signal observed**. Both silent z transcripts
  were empty; A1, A2 and B z transcripts were empty, so rules (b) and (c) were not met. This result
  does not change the pinned controlled 40x verdict, also "no signal observed".
- Exploratory `z_mageq` (magnitude-only equalization, 5-bin RMS |Frozen_H| smoothing, 0 to +20 dB,
  no coherence gate, no phase correction) did not meet its rules: rule (b) failed for A1. Its silent
  transcripts were empty. B transcribed exactly: "Seven purple umbrellas drifted across the harbor."
  A2 transcribed a partial correct phrase: "against the old fence." A1 transcribed the wrong text:
  "That's the point." It is exploratory, not the pre-registered z, and never changes the verdict.
- The `z_mageq` gain ranged from +0.0 to +20.0 dB; 11 of 67 calibration-grid bins were at the cap.
  Its |Frozen_H| input can be biased low where chirp repeats align poorly, raising gain up to the cap:
  UNVERIFIED.
- Diagnostics: speech A2's matched-filter correlation sign was negative while A1 and B were positive.
  Calibration repeat 5 was positive while repeats 1-4 were negative. Causes of both sign flips are
  UNVERIFIED. A1-vs-A2 z coherence averaged 0.156 over 81.25-148.75 Hz. Whether H stayed stable from
  the calibration to the speech captures, and whether the placement was unchanged beyond its recorded
  surface text, are UNVERIFIED.
- `prereg.json` was written at clean commit `e6ef48a`; it and every listed `z_mageq` WAV verified
  against their manifest SHA-256. Whisper received only listed reconstruction WAVs, with no prompt.
  This is one session on one MacBook Air M4 with bed and fan not varied; it is not proof of a general
  method.
## Confirmatory held-out session, z_mageq_sc primary (2026-12-03, Requirement 10 + Amendment 10A)
- Order: C/D code-path precheck `runs/loopback/confirmatory_precheck/cd_20261203_191714_164846.json`
  (simulated, code-path only: unflipped gate passed, negative control empty, flipped case also met the
  rules); calibration `runs/loopback/20261203_192909_411943_calibration` (created 715 s after the precheck
  pass); `freeze`; then `confirmatory-run`. Summary: `runs/loopback/20261203_195129_320835_confirmatory_summary`.
- Pre-registration: `prereg.json` written before the first play at clean commit `6858f50`; it, both
  H files (`frozen_h.npz` 4e4de086..., `frozen_h_sc.npz` 6e57807c...), the C/D precheck and both Played_WAV
  hashes verified after the run. Held-out C/D content words share none with each other or with A/B.
- Calibration (real): five usable repeats (z 18.7-22.2); matched-filter signs split 3-2 (repeats 1 and 3
  positive), so the pre-registered sign rule moved repeats 1 and 3 by +4 samples. Share of 1 Hz bins with
  C >= 0.5: 0/67 with Frozen_H, 60/67 with H_sc. H_sc gain: 41/67 bins at the +20 dB cap. Report-only; not
  used to accept or reject the calibration.
- **Pre-registered result on z_mageq_sc (real, confirmatory on held-out C/D text): signal observed.**
  Rules (a)(b)(c) all met; strong-signal tier true. Silent runs played no audio and transcribed empty
  (0 VAD segments). C1 "The copper lanterns glowed beside Quiet Garden after the evening rain." (own norm
  WER 0.200, other 1.222); C2 "The lanterns glowed beside quiet gardens after the evening rain." (0.100,
  1.111); D "Three Silver Kites circled above distant river zones." (0.333, 1.000). C1/C2 repeat
  agreement 0.182 (no threshold).
- Exploratory only, never the verdict: z_wiener_sc (mean own WER 0.074), z_mageq_sc_despike (0.107) and
  z_mageq with the original Frozen_H (0.311) also met the rules; gated Wiener z, z_prev, z_fixedlag, x, y and
  pc1 were empty on every capture (the 0.5 gate zeroed all bins of Frozen_H).
- Caveats: one session on one MacBook Air M4, bed and fan not varied; supports but does not prove a general
  method. The sign rule and the choice of z_mageq_sc as primary were made from already-seen A/B data
  (disclosed in the prereg); no C/D data existed when they were fixed. Alignment is supervised (matched filter
  on the known Played_WAV). C2's matched-filter sign was negative while C1 and D were positive; cause
  UNVERIFIED. Unchanged placement and H stability between calibration and run are UNVERIFIED. Whisper's
  language model may fill gaps from partial audio; empty silent runs and other-sentence WER >= 1.0 argue
  against pure guessing but do not rule it out.
- Prior verdicts unchanged: the pinned controlled 40x run and the 20261203 Wiener z run stay
  "no signal observed".
- Code follow-ups after the run (not part of the measured session): the per-capture live log line now shows
  the primary axis (it printed the gated Wiener z, which was empty, during this run); the A/B precheck tests
  build their WAVs in a temporary cache.

## Demo runs (2026-12-04, exploratory)
Not pre-registered; the demo never changes a verdict, and the prior verdicts above are unchanged. The `demo`
subcommand (commit `e3e2ec9`) takes a typed sentence of at most 20 words through the same 40x chain, primary
`z_mageq_sc`, VAD on. It writes `runs/demo/<ts>/` (kind "demo") and reads a calibration folder read-only.
The opt-in `--live` display (commit `5564c10`) is display only, post-hoc and exploratory. The full table is
in README "Demo results (2026-12-04)".
- All four runs: calibration `runs/loopback/20261203_192909_411943_calibration`; bed, lid open, fan running;
  no silent control in any run.
- `20261204_180509_221217`: "Orange tigers sleep quietly" -> "Try to be quiet.", normalized WER 1.000 (the
  first run failed).
- `20261204_195311_970405`: "Vibration transcribes sound waves without a microphone or audio file." ->
  "Vibration transcribed sound waves without a microphone or audio file.", WER 0.100.
- `20261204_231339_887046` (no `--live`) and `20261204_231856_603043` (`--live`): the same 14-word sentence,
  the same transcript "Electric back into the flies and mosquitoes. I need to charge it frequently.",
  WER 0.214 (raw 0.286).
- Runs 3 and 4: samples 135,457 and 135,467; gaps over 1.5x the median interval 2 and 2 (1 inside playback in
  each); 200-380 Hz noise during playback 0.0028 mg in both. In-band z SNR +9.8 dB without `--live` and
  +5.1 dB with it: cause UNKNOWN (single pair, not repeated; the baseline in-band z noise also differed,
  0.0038 and 0.0059 mg).
- Matched-filter sign, runs 1 to 4: -0.674, +0.755, +0.666, -0.680. Cause UNKNOWN.
- The live display's own figures for run 4 (614 frames, slowest frame 46.1 ms) were printed only and are not
  saved.
