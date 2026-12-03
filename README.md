# Vibrations

Terminal-only research project: does speech survive a loopback through a MacBook's built-in accelerometer? Typed text goes through `say`, is slowed by resampling, plays through the built-in speakers, and the accelerometer records the chassis motion. The motion is rebuilt into audio and transcribed locally with whisper.cpp.

Scope: a loopback self-test on one MacBook Air (Apple M4, Mac16,13, macOS 26.7.4). It does not show eavesdropping on live speech. The microphone is never used. Results are summarised under "Results (2026-12-03)" below; the full record is `docs/PROJECT.md`.

## Sensor access: no sudo needed on this device

On this MacBook Air M4 (macOS 26.7.4), the OS lets a normal user open the accelerometer HID device (`IOHIDDeviceOpen` returns success as uid 501; see `scripts/phase0a_open_test.py`). No sudo is needed.

`macimu==0.2.0` checks `os.geteuid()` in `IMU.start()` and raises `PermissionError` unless it is 0, before it touches IOKit. This project patches that check **in the running Python process only**:

```python
import macimu
macimu.os.geteuid = lambda: 0   # in-process only
```

This changes nothing on disk, gains no privileges, and the process still runs as the normal user. It is applied in `src/vibrations/tone_response.py` (`Capture`) and in the phase 0 scripts. It is UNVERIFIED on other Mac models and macOS versions.

## Setup

```sh
uv sync
uv run pytest
```

whisper.cpp v1.9.6 is built from source in `third_party/` and models go in `models/` (both git-ignored). See `docs/PROJECT.md`.

## Tone sweep (diagnostic)

```sh
uv run python scripts/tone_sweep.py --amplitude 0.9   # about 11 min, hands off
```

Runs only on the built-in speakers; any other output device aborts before playback.

## What it does

1. `say` turns a short typed sentence into speech, which is slowed 40x by resampling and shifted up by
   73.75 Hz into the band the chassis carries (81.25-148.75 Hz).
2. `afplay` plays it on the built-in speakers at volume 100. The accelerometer records the chassis motion.
3. A chirp calibration measures the speaker-to-sensor transfer function H on the same placement.
4. The z axis is equalized with |H|, shifted back down, sped up 40x to 16 kHz, and transcribed by
   whisper.cpp (large-v3, VAD on, no prompt). Whisper only ever reads reconstruction output.
5. Every session has controls: two silent captures that play nothing, one sentence twice, one other
   sentence. The verdict rule is fixed before any data: silent runs give 0 words, and each sentence's
   own normalized WER is below 1.0 and below its WER against the other sentence.

## Reproduce

Run from the repository root, in your own terminal, with Do Not Disturb on and the laptop in a fixed
place. The playing steps need `--i-am-hands-off`.

```sh
uv sync && uv run pytest                                  # fake hardware only; no sound
uv run python scripts/loopback.py confirmatory-precheck   # simulated, software only, about 1-3 min
uv run python scripts/loopback.py calibrate --surface "<your placement>" --i-am-hands-off   # about 2.5 min, plays chirps
CAL=$(ls -d runs/loopback/*_calibration | tail -1)
uv run python scripts/loopback.py freeze "$CAL"           # compute only
uv run python scripts/loopback.py confirmatory-run --surface "<same text>" --calibration-dir "$CAL" \
  --previous-session <a completed Wiener session summary> --i-am-hands-off   # about 16-18 min, plays speech
```

The commands refuse to start if a prerequisite is missing: a passing precheck, a calibration newer
than that precheck with no earlier preregistration, both H files, the same surface text, and a
one-variable match against the previous session. The exact commands, outputs and SHA-256 values of
the recorded sessions are in `docs/loopback/runbook_20261203.md`.

## Results (2026-12-03)

| Session | Primary reconstruction | Pre-registered verdict |
|---|---|---|
| Controlled 40x run (A/B sentences) | band-limit and shift | no signal observed |
| Wiener inverse run (A/B sentences) | coherence-gated Wiener inverse | no signal observed |
| Confirmatory run (held-out C/D sentences) | magnitude-only equalization, sign-consistent \|H\| (`z_mageq_sc`) | **signal observed**; strong-signal tier true |

Confirmatory transcripts (real captures): both silent runs were empty. C1 "The copper lanterns glowed
beside Quiet Garden after the evening rain." (normalized WER 0.200), C2 "The lanterns glowed beside
quiet gardens after the evening rain." (0.100), D "Three Silver Kites circled above distant river
zones." (0.333). The sentences were "Copper lanterns glowed beside quiet gardens after the evening
rain." and "Three silver kites circled above distant rivers at dawn." Report:
`docs/loopback/confirmatory_20261203_report.md`.

## Limitations

- One session, one MacBook Air M4, one placement (a bed, fan running). Bed, fan and placement were not
  varied. A pass supports but does not prove a general method.
- The sign-consistency rule and the choice of `z_mageq_sc` as the primary were made after seeing the
  earlier A/B data. They were fixed before any C/D data existed, and this is disclosed in the
  preregistration.
- Alignment is supervised: the matched filter uses the known played WAV, which an unknown source would
  not provide.
- 41 of 67 frequency bins hit the +20 dB equalizer cap, so most of the band is boosted, noise included.
- Two of five calibration chirps and one of the speech repeats (C2) had an inverted correlation sign;
  the cause is UNVERIFIED.
- Unchanged placement and a stable H between calibration and run are UNVERIFIED.
- Whisper's language model may fill gaps from partial audio. Empty silent runs and other-sentence WERs
  of 1.0 or more argue against pure guessing but do not rule it out.
- This is a loopback self-test with the speaker inside the same laptop. It says nothing about recording
  people or external sound sources.

## Credits

Accelerometer access uses [macimu / apple-silicon-accelerometer](https://github.com/olvvier/apple-silicon-accelerometer) by olvvier (MIT).

## License

MIT
