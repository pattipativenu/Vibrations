# Vibrations

**Category: Kiroween, Frankenstein.** One pipeline joining the MacBook accelerometer, the speaker, macOS `say`, a matched filter and whisper.cpp.

**Built during the hackathon:** all code in this repo apart from the macimu dependency. The git history starts with `ac540b7` on 2026-12-02. The new use case is a pre-registered loopback test of whether speech survives a trip through the MacBook accelerometer.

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

Python 3.12 or newer, managed with [uv](https://docs.astral.sh/uv/). Dependencies (`pyproject.toml`, pinned in `uv.lock`): `macimu==0.2.0`, `numpy`, `scipy`, `soundfile`, `jiwer`; dev: `pytest`.

### whisper.cpp and models

`third_party/` and `models/` are git-ignored, so a fresh clone has neither. The scripts expect these paths:

| What | Path |
|---|---|
| whisper.cpp v1.9.6, built from source (cmake run via `uvx`, Metal on) | `third_party/whisper.cpp/build/bin/whisper-cli` |
| Speech model, `ggml-large-v3` (3,095,033,483 bytes) | `models/ggml-large-v3.bin` |
| VAD model, `ggml-silero-v5.1.2` (885,098 bytes) | `models/ggml-silero-v5.1.2.bin` |

**The exact clone, cmake and model-download commands are not recorded in this repository.** `docs/PROJECT.md` states only the facts above. Build whisper.cpp v1.9.6 and fetch the two models yourself so the files land at those paths, then check them with a smoke test on `say` audio. Whisper is called with `--vad -vm <vad> -bs 5 -bo 5 -l en -nt -f <wav>` (`src/vibrations/transcribe.py`).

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

Confirmatory transcripts (real captures, primary `z_mageq_sc`). The played sentences were C "Copper
lanterns glowed beside quiet gardens after the evening rain." and D "Three silver kites circled above
distant rivers at dawn."

| Capture | Transcript | Own normalized WER | Other-sentence normalized WER |
|---|---|---|---|
| silent1, silent2 | (empty, 0 VAD segments) | - | - |
| C1 | "The copper lanterns glowed beside Quiet Garden after the evening rain." | 0.200 | 1.222 |
| C2 | "The lanterns glowed beside quiet gardens after the evening rain." | 0.100 | 1.111 |
| D | "Three Silver Kites circled above distant river zones." | 0.333 (weakest) | 1.000 |

- C1/C2 repeat agreement (normalized WER between the two C transcripts, no threshold): 0.18.
- D is the weakest capture: "rivers at dawn" came out as "river zones".
- Strong-signal tier, defined before the run and reported beside the verdict without replacing it: own
  normalized WER at or below 0.5 on at least two of C1, C2 and D. Here all three meet it.

Report: `docs/loopback/confirmatory_20261203_report.md`.

## Limitations

- One session, one MacBook Air M4, one placement (a bed, fan running). Bed, fan and placement were not
  varied. A pass supports but does not prove a general method.
- The sign-consistency rule and the choice of `z_mageq_sc` as the primary were made after seeing the
  earlier A/B data, including `z_mageq_sc` transcripts of the saved A/B captures (WER A1 0.625, A2 0.25,
  B 0.0, from a separate read-only audit, not reproduced here). They were fixed before any C/D data
  existed, and this is disclosed in the preregistration.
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

## Maintenance

The code and its tests are pinned (`uv.lock`), but three things outside the repo can change with time:

- **A macOS update** can change sensor access, the output device name the playback check expects
  ("MacBook Air Speakers"), or `say`. After an update, run `uv run pytest`, then the software-only
  `confirmatory-precheck`, before any real run.
- **The `say` voice and rebuilt WAVs.** Played WAVs are built from `say` and cached with their SHA-256.
  A rebuild in a later second (for example after clearing `cache/`) changes the hash, even with the
  same voice and identical samples: libsndfile 1.2.2 writes a PEAK chunk with a Unix timestamp in seconds into float
  WAVs (measured on this device, 2026-12-04). A changed voice also changes the samples. If the C/D WAV
  hashes change, rerun `confirmatory-precheck` before calibrating; the confirmatory preregistration
  records those hashes. If `cache/` is cleared and a played WAV is rebuilt, a confirmatory run on a
  calibration folder whose `prereg.json` was written before the rebuild refuses with
  `PreregViolation` (from `write_or_check_prereg`, because the new hash differs from `played_sha256`),
  and the controlled and Wiener runs refuse with `GateClosed` until `swcontrol` is rerun, because the
  gate key includes the played-WAV hashes.
- **The sensor patch.** Sensor access depends on `macimu==0.2.0` and the in-process `geteuid` patch
  described above. It is UNVERIFIED on other macOS versions. If capture fails, check sensor access with
  `scripts/phase0a_open_test.py` first.

Also: do not edit `wiener.py`, `wiener_precheck.py`, `reconstruct.py`, `mageq.py`, `signcons.py` or
`confirmatory.py` between a precheck and a real run, because the precheck records their hashes. The
real runs need the local `runs/`, `cache/`, `models/` and `third_party/` folders, which git does not
track, so back them up.

## Built with Kiro

Everything below is in `.kiro/` (30 tracked files). The evidence for each item, with commits and log lines, is in [`docs/kiro_features.md`](docs/kiro_features.md); hook details are in `docs/hooks.md`.

**Specs** (`.kiro/specs/`, 5):

| Spec | Contents |
|---|---|
| `phase0-feasibility` | requirements, design, tasks |
| `loopback-pipeline` | requirements, design, tasks |
| `wiener-inverse-run` | requirements, design, tasks |
| `controlled-playback-guard-fix` | a **bugfix spec**: `bugfix.md`, design, tasks (no `requirements.md`) |
| `probe-experiments` | **`requirements.md` only**, a draft with no design or tasks |

**Hooks** (`.kiro/hooks/`, 8, scripts in `scripts/hooks/`, 167 tests that feed fake JSON and run no real command). Credited only as far as `docs/kiro_features.md` shows:
- `audit-commands` and `audit-prompts` wrote local logs under `runs/audit/`, which is git-ignored, so the logs are not in the repo.
- `guard-playback` and `guard-frozen-files` have tests; they write no log, so no repo file records a live block.
- `load-project-context` and `restore-rules-after-compaction` are not credited beyond their tests.
- `snapshot-tasks-before-compaction` and `test-after-task` never fired; their output files do not exist.

**Steering** (`.kiro/steering/`, 4 workspace files): `product.md`, `tech.md`, `structure.md`, `safety-rules.md`. Steering is guidance to the agent. The repo shows the rules and the code that matches them, not how the agent used them.

## Credits

Accelerometer access uses [macimu / apple-silicon-accelerometer](https://github.com/olvvier/apple-silicon-accelerometer) by olvvier (MIT). The loopback test, signal processing, pre-registered analysis and everything else in this repo are this project's own work.

## License

MIT
