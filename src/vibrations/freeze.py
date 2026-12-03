"""Compute-only `freeze` (spec wiener-inverse-run, task 5a). No hardware, no playback.

Reads a calibration run directory, estimates the frozen transfer function, saves `frozen_h.npz`
next to the capture and reports lags, exclusions and coherence. No threshold aborts or alters the
result: the gate stays at wiener.GATE. The only refusals are the existing structural ones
(not a calibration run, fewer than MIN_USABLE_REPEATS usable repeats, file already exists).
"""
from __future__ import annotations
import os
import numpy as np
import soundfile as sf
from vibrations import wiener as W

FROZEN_NAME = "frozen_h.npz"


def _lag_line(lg) -> str:
    return (f"  {lg.repeat}: lag {lg.samples:+d} samples ({lg.ms:+.1f} ms), signed corr "
            f"{lg.corr_signed:+.3f}, z-score {lg.z_score:.1f}, 95% width {lg.width95_ms:.1f} ms")


def _diagnose_repeats(cal_dir: str, log) -> None:
    """Print every repeat's lag when the freeze refuses, using the same matched filter."""
    m, arr = W._load_capture(cal_dir)
    t, z = arr[:, 0], arr[:, 3]
    fs = W._measured_fs(t)
    stim = m["stimulus"]["path"]
    chirp, _ = sf.read(stim if os.path.isabs(stim) else os.path.join(cal_dir, stim))
    for r in sorted((k for k in m["segments"] if k.startswith("repeat_")),
                    key=lambda s: int(s.split("_")[1])):
        a, b = m["segments"][r]
        x = W.to_sensor_grid(chirp, t[a:b], t[a])
        lg = W.match_lag(z[a:b], x, fs)
        used = lg.z_score >= W.MIN_REPEAT_Z and abs(lg.samples) < int(round(W.LAG_SEARCH_S * fs))
        log(f"  {r}: lag {lg.samples:+d} samples ({lg.ms:+.1f} ms), z-score {lg.z_score:.1f}, "
            f"{'usable' if used else 'EXCLUDED (z < ' + str(W.MIN_REPEAT_Z) + ' or lag at the window edge)'}")


def run_freeze(cal_dir: str, log=print) -> int:
    """Return 0 on success, 2 for a structural refusal, 3 when too few repeats were usable."""
    out_path = os.path.join(cal_dir, FROZEN_NAME)
    if os.path.exists(out_path):
        log(f"refused: {out_path} already exists and is never overwritten; "
            f"sha256 {W.sha256_file(out_path)}")
        return 2
    try:
        fh = W.estimate_frozen_h(cal_dir)
    except W.TooFewRepeats as e:
        log(f"freeze refused: {e}. Nothing saved. Per-repeat lags:")
        _diagnose_repeats(cal_dir, log)
        return 3
    except (ValueError, OSError, KeyError) as e:
        log(f"freeze refused: {e}")
        return 2
    sha = W.save_frozen_h(fh, out_path)
    log(f"frozen H from {cal_dir}")
    log(f"saved {out_path}\nsha256 {sha}")
    log(f"usable repeats ({len(fh.lags)}), matched-filter lag per repeat:")
    for lg in fh.lags:
        log(_lag_line(lg))
    if fh.excluded:
        log(f"excluded repeats ({len(fh.excluded)}):")
        for e in fh.excluded:
            log(f"  {e['repeat']}: {e['reason']} (rule: z >= {W.MIN_REPEAT_Z}, lag inside the "
                f"+-{W.LAG_SEARCH_S * 1e3:.0f} ms window)")
    else:
        log("excluded repeats: none")
    m = (fh.f >= W.BAND[0]) & (fh.f <= W.BAND[1])
    log(f"coherence per bin, {W.BAND[0]}-{W.BAND[1]} Hz:")
    for f, c in zip(fh.f[m], fh.C[m]):
        log(f"bin {f:3.0f} Hz  C {c:.3f}{'  (>= gate)' if c >= W.GATE else ''}")
    share = float(np.mean(fh.C[m] >= W.GATE))
    log(f"share of bins with C >= 0.5: {share:.3f} ({int((fh.C[m] >= W.GATE).sum())} of {int(m.sum())})")
    from vibrations import mageq as M
    g = M.gain_summary(fh)
    log(f"z_mageq gain (exploratory, report-only): min {g['min_db']:+.1f} dB, max "
        f"{g['max_db']:+.1f} dB, {g['n_at_cap']} of {g['n_bins']} bins at the "
        f"+{g['cap_db']:g} dB cap")
    log(f"gate stays {W.GATE}; nothing here is tuned. You decide whether to continue; "
        "wiener-run is not started by freeze.")
    return 0
