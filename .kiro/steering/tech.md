# Tech

## Fixed constants (ask the user before changing any)
- Speed factor: **40x**. Output audio: **16 kHz WAV**. Platform: local Apple Silicon Mac, terminal only.
- Other factors: approved for exploration (user, 2026-12-02); 40x remains the default. The 40x controlled run stays at 40x. Exploration runs record the approval in their manifest.
- Slow audio by **resampling** (frequencies divide by the factor). Never use pitch-preserving time-stretch.
- Playback: `afplay` only, built-in speakers, fixed output volume (logged every run).

## Hard rules
- **No microphone, ever.** No input streams or capture devices (e.g. sounddevice, pyaudio, AVCaptureDevice, `ffmpeg -f avfoundation`). Playback output APIs are fine.
- **The agent never runs a command that can play audio without the user's explicit confirmation in the current conversation.** This covers any `afplay` path, `scripts/loopback.py controlled`, `scripts/loopback.py demo` and `scripts/tone_sweep.py`. The agent does not pass `--i-am-hands-off` on the user's behalf. All tests and smoke tests use fake hardware (every `Hardware` field injected); a real `Hardware` raises `RealHardwareInTests` under pytest.
- `runs/_ACCIDENTAL_controlled_DO_NOT_USE/` is uncontrolled, accidental, diagnostic only. Voided runs are listed in `runs/_quarantine.json` and are never a previous real run; a malformed ledger refuses the plan.
- **Label anything not measured on this device as UNVERIFIED**, with how to check it.
- Whisper reads only files written by the reconstruction module. No post-correction of transcripts.
- Report WER raw and normalized (lowercase, strip punctuation, same rule on both sides).
- Try sensor access without sudo first. Sensor timestamps build a uniform time grid.

## Stack
- Python >=3.12 via **uv**. Deps: `macimu==0.2.0` (pinned), `numpy`, `scipy`, `soundfile`, `jiwer`. Dev: `pytest`.
- `macimu` checks euid==0; scripts patch `macimu.os.geteuid` in-process only. No sudo was needed on this device.
- whisper.cpp v1.9.6 built from source in `third_party/` (git-ignored): `whisper-cli`, `models/ggml-large-v3.bin`, `models/ggml-silero-v5.1.2.bin`. Flags: `--vad -vm <vad> -bs 5 -bo 5 -l en -nt -f <wav>`.

## Conventions
- Scripts: docstring (purpose, usage, side effects), `argparse`, `main()`.
- Generated data goes to `runs/` (git-ignored). Findings go to `docs/`.
- Add deps with `uv add`. Run tests with `uv run pytest`.
