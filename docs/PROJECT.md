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
No speech signal recovered at 40x on this device. Not yet tested: smaller slow-down factor, equalization,
external speaker, different volume/placement.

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
- `phase0-feasibility`: implemented (tasks 1-7; optional property tests skipped, `hypothesis`
  not approved). Tone sweep at 0.9 and 0.3 done; report in `docs/phase0/tone_sweep_report.md`.
  The thin slice with controls is still the only pass/fail test. 153 tests pass.
- `loopback-pipeline` and `replay-dashboard`: not started.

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
