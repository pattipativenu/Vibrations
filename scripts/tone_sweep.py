"""Tone sweep (spec phase0-feasibility): play 10-300 Hz tones, record the accelerometer.

Diagnostic only. Nothing here decides whether the project continues.

Usage:
  uv run python scripts/tone_sweep.py --amplitude 0.9
  uv run python scripts/tone_sweep.py --amplitude 0.3
  uv run python scripts/tone_sweep.py --report runs/tone_sweep/run_..._a0.9 runs/tone_sweep/run_..._a0.3
    (no playback, no sensor: analyses saved runs and writes runs/tone_sweep/report.md)

Side effects:
  - Plays tones through the built-in speakers with `afplay` (no microphone is used).
  - Sets the output volume to --volume for the run and restores the previous volume
    on completion, error, or Ctrl-C.
  - Reads the accelerometer with macimu==0.2.0 without sudo (macimu.os.geteuid is
    patched in this process only; see README.md).
  - Writes runs/tone_sweep/run_<timestamp>_a<amplitude>.csv/.json and cached tone WAVs
    in runs/tone_sweep/tones/.

About 11 minutes per sweep at the defaults. Hands off the laptop, Do Not Disturb on.
"""
import argparse
import sys
import time

from vibrations.tone_response import (DETECTION_NOTE, PreconditionError, RunAnalysis,
                                      SensorDataError, SensorMissing, SweepConfig, analyse_run,
                                      load_run, render_report, run_sweep)

OUT_DIR = "runs/tone_sweep"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--amplitude", type=float, default=0.9)
    ap.add_argument("--volume", type=int, default=75)
    ap.add_argument("--fmin", type=int, default=10)
    ap.add_argument("--fmax", type=int, default=300)
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--report", nargs="+", metavar="PREFIX",
                    help="no playback: analyse saved run(s) and write runs/tone_sweep/report.md")
    args = ap.parse_args()

    if args.report:
        runs = []
        for p in args.report:
            _, meta = load_run(p)
            runs.append(RunAnalysis(f"a{meta['amplitude']:g}", p, meta, analyse_run(p)))
        out = f"{OUT_DIR}/report.md"
        with open(out, "w") as f:
            f.write(render_report(runs))
        print(f"wrote {out}")
        return 0

    cfg = SweepConfig(freqs_hz=[float(f) for f in range(args.fmin, args.fmax + 1, args.step)],
                      amplitude=args.amplitude, volume=args.volume)
    per_tone = cfg.lead_s + cfg.dwell_s + cfg.tail_s
    est = len(cfg.freqs_hz) * per_tone + 2 * cfg.baseline_s
    prefix = f"{OUT_DIR}/run_{time.strftime('%Y%m%d_%H%M%S')}_a{cfg.amplitude:g}"
    print(f"microphone: OFF (never used). playback: afplay. {DETECTION_NOTE}")
    print(f"{len(cfg.freqs_hz)} tones {cfg.freqs_hz[0]:g}-{cfg.freqs_hz[-1]:g} Hz, "
          f"amplitude {cfg.amplitude:g}, volume {cfg.volume}, estimated {est / 60:.1f} min")
    print("Hands off the laptop. Do Not Disturb on.")
    for i in (3, 2, 1):
        print(f"starting in {i} ...", flush=True)
        time.sleep(1)
    try:
        _, reason = run_sweep(cfg, prefix)
    except (PreconditionError, SensorMissing, PermissionError) as e:
        print(f"ABORTED before playback: {e}", file=sys.stderr)
        return 2
    except SensorDataError as e:
        print(f"INVALID run (saved, not to be analysed): {e}", file=sys.stderr)
        return 3
    if reason:
        print(f"INVALID run (saved, not to be analysed): {reason}", file=sys.stderr)
        return 3
    print(f"OK: {prefix}.csv / .json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
