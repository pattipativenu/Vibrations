# Vibrations

Terminal-only research project: does speech survive a loopback through a MacBook's built-in accelerometer? Typed text goes through `say`, is slowed by resampling, plays through the built-in speakers, and the accelerometer records the chassis motion. The motion is rebuilt into audio and transcribed locally with whisper.cpp.

Scope: a loopback self-test on one MacBook Air (Apple M4, Mac16,13, macOS 26.7.4). It does not show eavesdropping on live speech. The microphone is never used. Current results are in `docs/phase0/results.md`; so far no speech has been recovered at 40x.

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

## Credits

Accelerometer access uses [macimu / apple-silicon-accelerometer](https://github.com/olvvier/apple-silicon-accelerometer) by olvvier (MIT).

## License

MIT
