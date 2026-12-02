"""Phase 0a step 2: read the accelerometer for N seconds and report raw facts.

Usage:
  uv run python scripts/phase0a_read.py --seconds 10 --bypass-root-check   # no sudo
  sudo .venv/bin/python scripts/phase0a_read.py --seconds 10               # with sudo

--bypass-root-check makes macimu believe euid==0 (patches macimu.os.geteuid in
this process only) so we can see what the OS itself allows. It changes nothing
on disk. macimu writes IORegistry properties on the SPU driver to start
reporting (SensorPropertyReportingState, SensorPropertyPowerState,
ReportInterval); without root those writes may be refused by the OS.

Saves raw timestamps and x/y/z (in g) to runs/phase0a/<tag>.csv.
No audio is played. No microphone is used.
"""
import argparse
import csv
import os
import statistics
import time

import macimu
from macimu import IMU


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--decimation", type=int, default=1)
    ap.add_argument("--bypass-root-check", action="store_true")
    ap.add_argument("--tag", default=None)
    args = ap.parse_args()

    if args.bypass_root_check:
        macimu.os.geteuid = lambda: 0  # in-process only
    tag = args.tag or ("noroot" if os.getuid() != 0 else "root")

    print(f"euid={os.geteuid()} real_uid={os.getuid()} decimation={args.decimation} "
          f"seconds={args.seconds}")
    rows = []
    try:
        with IMU(accel=True, gyro=False, decimation=args.decimation) as imu:
            t0 = time.monotonic()
            while time.monotonic() - t0 < args.seconds:
                rows.extend(imu.read_accel_timed())
                time.sleep(0.05)
            rows.extend(imu.read_accel_timed())
            eff = imu.effective_sample_rate
    except Exception as e:
        print(f"READ FAILED: {type(e).__name__}: {e}")
        return

    n = len(rows)
    print(f"samples={n}")
    if n < 2:
        print("no samples received")
        return
    ts = [r.t for r in rows]
    dts = [b - a for a, b in zip(ts, ts[1:])]
    dur = ts[-1] - ts[0]
    print(f"timestamp_span_s={dur:.3f}")
    print(f"rate_from_timestamps_hz={(n - 1) / dur:.1f}")
    print(f"macimu_effective_sample_rate_hz={eff}")
    print(f"dt_ms: median={statistics.median(dts)*1e3:.3f} "
          f"min={min(dts)*1e3:.3f} max={max(dts)*1e3:.3f}")
    print(f"nonpositive_dt_count={sum(1 for d in dts if d <= 0)}")
    for axis in "xyz":
        v = [getattr(r, axis) for r in rows]
        m = statistics.fmean(v)
        sd = statistics.pstdev(v)
        print(f"axis {axis}: mean={m:+.5f} g  std={sd*1e3:.4f} mg  "
              f"min={min(v):+.5f} max={max(v):+.5f}")

    os.makedirs("runs/phase0a", exist_ok=True)
    path = f"runs/phase0a/{tag}.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "x_g", "y_g", "z_g"])
        for r in rows:
            w.writerow([f"{r.t:.9f}", f"{r.x:.8f}", f"{r.y:.8f}", f"{r.z:.8f}"])
    # keep files owned by the invoking user when run under sudo
    su = os.environ.get("SUDO_UID")
    if su and os.getuid() == 0:
        for p in ("runs", "runs/phase0a", path):
            os.chown(p, int(su), int(os.environ.get("SUDO_GID", su)))
    print(f"saved {path}")


if __name__ == "__main__":
    main()
