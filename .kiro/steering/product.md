# Product

**Vibrations** is a terminal-only research project. It tests whether speech survives a loopback through the built-in accelerometer of one MacBook Air (Apple M4, macOS 26.7.4). Typed text goes through `say`, is slowed 40x by resampling, and plays through the built-in speakers. The accelerometer records the chassis motion. The motion is rebuilt into audio, sped up 40x to 16 kHz, and transcribed by whisper.cpp.

## Honest scope
- This is a loopback self-test on one device. It does not show eavesdropping on live human speech.
- Current status: a pilot at 40x (5 runs, 1 sentence rate) recovered no speech. See `docs/phase0/results.md`.
- Never claim a result that was not measured. Compare against silent controls before claiming signal.

## Rules
- The microphone is never used.
- Whisper receives only audio reconstructed from sensor data, never the source or slowed audio.
- The transcript is raw. No post-correction.
