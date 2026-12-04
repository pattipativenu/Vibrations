# Product

**Vibrations** is a terminal-only research project. It tests whether speech survives a loopback through the built-in accelerometer of one MacBook Air (Apple M4, macOS 26.7.4). Typed text goes through `say`, is slowed 40x by resampling, and plays through the built-in speakers. The accelerometer records the chassis motion. The motion is rebuilt into audio, sped up 40x to 16 kHz, and transcribed by whisper.cpp.

## Honest scope
- This is a loopback self-test on one device. It does not show eavesdropping on live human speech.
- Current status: the 2026-12-02 pilot at 40x recovered no speech (`docs/phase0/results.md`). On 2026-12-03 one confirmatory session on held-out sentences, with magnitude-only equalization, gave "signal observed" under its pre-registered rules; one session on one device, not proof of a general method. See `docs/PROJECT.md`.
- Never claim a result that was not measured. Compare against silent controls before claiming signal.

## Rules
- The microphone is never used.
- Whisper receives only audio reconstructed from sensor data, never the source or slowed audio.
- The transcript is raw. No post-correction.
