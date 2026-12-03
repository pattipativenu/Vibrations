"""Post-hoc read-only analysis of the authorized 40x controlled run.

Reads saved controlled-run CSVs, manifests and Played_WAVs only. It never calls afplay,
osascript, the accelerometer or --i-am-hands-off. Cross-validated inverse reconstructions
are written only to a temporary directory under /tmp for Whisper, then deleted.

Output sections:
  1. Matched-filter lag scan, including A/B nulls for both silent runs.
  2. A1/A2 coherence in 1 Hz bins over 81-149 Hz.
  3. Cross-validated coherence-gated Wiener inverses (H_A1 -> B/A2; H_B -> A1/A2).

Labels are intentionally conservative: exploratory, post-hoc, simulated reconstruction of
real captured data. This analysis cannot change the controlled-run verdict.
"""
from __future__ import annotations

import glob
import json
import os
import tempfile
from dataclasses import replace

import numpy as np
import soundfile as sf
from scipy import signal

from vibrations import reconstruct as R
from vibrations import scoring as Sc
from vibrations import source as S
from vibrations import transcribe as T
from vibrations import runs as RN

ROOT = "runs/loopback"
LABELS = ("silent1", "A1", "A2", "silent2", "B")
SILENTS = ("silent1", "silent2")
SHIFTED_BAND = (81.25, 148.75)
SENSOR_BAND = (50.0, 180.0)
FS_BIN_HZ = 1.0
NPERSEG = 805                         # ~1 Hz at ~805 Hz sample rate
NOVERLAP = 402                        # approximately 50%
WINDOW = "hann"
DETREND = "linear"
COHERENCE_GATE = 0.5                  # PROPOSAL from probe-experiments requirements
LAG_SEARCH_S = 3.0


def latest_dir(label: str) -> str:
    candidates = []
    for d in glob.glob(f"{ROOT}/*_{label}"):
        if "_sw_" in d or "controlled_summary" in d:
            continue
        mpath = os.path.join(d, "manifest.json")
        if os.path.exists(mpath):
            m = json.load(open(mpath))
            # Keep the actual controlled run, not an earlier accidental run (quarantined elsewhere).
            if m.get("kind") == "real" and m.get("status") == "complete":
                candidates.append(d)
    if not candidates:
        raise FileNotFoundError(f"no complete real run for {label}")
    return sorted(candidates)[-1]


def load(label: str) -> dict:
    d = latest_dir(label)
    m = json.load(open(os.path.join(d, "manifest.json")))
    a = np.loadtxt(os.path.join(d, m["sensor"]["csv"]), delimiter=",", skiprows=1)
    marks = m["sensor"]["marks"]
    x, sr = sf.read(m["played_wav"]["path"])
    assert sr == S.OUT_SR
    return {"label": label, "dir": d, "manifest": m, "arr": a,
            "start": marks["play_start"], "end": marks["play_end"], "played": x}


def fs(t: np.ndarray) -> float:
    return (len(t) - 1) / (t[-1] - t[0])


def uniform_z(run: dict) -> tuple[np.ndarray, np.ndarray, float]:
    """Uniform time and z for full captured trace."""
    a = run["arr"]
    t, z = a[:, 0], a[:, 3]
    rate = fs(t)
    tu = t[0] + np.arange(len(t)) / rate
    return tu, np.interp(tu, t, z), rate


def band(x: np.ndarray, rate: float, lo=SHIFTED_BAND[0], hi=SHIFTED_BAND[1]) -> np.ndarray:
    sos = signal.butter(4, [lo, hi], btype="band", fs=rate, output="sos")
    return signal.sosfiltfilt(sos, x - x.mean())


def played_at_rate(x: np.ndarray, rate: float) -> np.ndarray:
    n = int(round(len(x) / S.OUT_SR * rate))
    return signal.resample_poly(x, n, len(x))


def norm_xcorr_lags(y: np.ndarray, x: np.ndarray, center: int, search: int):
    """Signed normalized correlation for candidate delay lag, local overlap normalization.

    lag > 0 means the sensor trace y is delayed relative to x. x at sensor rate starts at the
    recorded `play_start` marker. The scan is intentionally limited to +- LAG_SEARCH_S.
    """
    lags = np.arange(center - search, center + search + 1)
    r = []
    for lag in lags:
        # y index = marker + lag + x index. Clip to the recorded trace.
        y0 = max(0, lag)
        x0 = max(0, -lag)
        n = min(len(y) - y0, len(x) - x0)
        if n < 1000:
            r.append(np.nan)
            continue
        yy = y[y0:y0+n]
        xx = x[x0:x0+n]
        den = np.linalg.norm(yy) * np.linalg.norm(xx)
        r.append(float(np.dot(yy, xx) / den) if den else np.nan)
    return lags, np.array(r)


def matched(run: dict, wav: np.ndarray) -> dict:
    tu, z, rate = uniform_z(run)
    start_t = tu[run["start"]]
    x = band(played_at_rate(wav, rate), rate)
    # Sensor trace from the recorded marker to enough trailing samples for the lag scan.
    y = band(z[run["start"]:], rate)
    lag_samples, corr = norm_xcorr_lags(y, x, 0, int(round(LAG_SEARCH_S * rate)))
    # peak by absolute value; signed height remains reported.
    i = int(np.nanargmax(np.abs(corr)))
    peak = float(corr[i])
    noise = np.delete(corr[np.isfinite(corr)], i)
    zscore = (abs(peak) - np.mean(np.abs(noise))) / np.std(np.abs(noise), ddof=1)
    # Width of the lags within 95% of peak magnitude, a nonparametric timing width.
    near = lag_samples[np.abs(corr) >= 0.95 * abs(peak)]
    width_ms = (near.max() - near.min() + 1) / rate * 1e3 if len(near) else float("nan")
    return {"rate": rate, "marker_time_s": float(start_t), "search_s": LAG_SEARCH_S,
            "peak_lag_samples": int(lag_samples[i]), "peak_lag_ms": lag_samples[i] / rate * 1e3,
            "peak_corr_signed": peak, "peak_corr_abs": abs(peak), "peak_z_abs": float(zscore),
            "lag_distribution_abs_mean": float(np.mean(np.abs(noise))),
            "lag_distribution_abs_std": float(np.std(np.abs(noise), ddof=1)),
            "peak_95pct_width_ms": float(width_ms), "sample_period_ms": 1e3 / rate}


def aligned_pair(run: dict, wav: np.ndarray, m: dict):
    """Known input and z output on a common uniform sensor-time grid, using matched lag."""
    _, z, rate = uniform_z(run)
    x = band(played_at_rate(wav, rate), rate)
    y = band(z[run["start"]:], rate)
    lag = m["peak_lag_samples"]
    y0, x0 = max(0, lag), max(0, -lag)
    n = min(len(y) - y0, len(x) - x0)
    return x[x0:x0+n], y[y0:y0+n], rate


def spectra_h(x: np.ndarray, y: np.ndarray, rate: float):
    f, pxx = signal.welch(x, rate, window=WINDOW, nperseg=NPERSEG, noverlap=NOVERLAP,
                          detrend=DETREND)
    _, pxy = signal.csd(x, y, rate, window=WINDOW, nperseg=NPERSEG, noverlap=NOVERLAP,
                        detrend=DETREND)
    _, cxy = signal.coherence(x, y, rate, window=WINDOW, nperseg=NPERSEG,
                              noverlap=NOVERLAP, detrend=DETREND)
    return f, pxy / np.maximum(pxx, 1e-30), cxy, pxx


def coherence(a: dict, b: dict, ma: dict, mb: dict):
    xa, ya, ra = aligned_pair(a, a["played"], ma)
    xb, yb, rb = aligned_pair(b, b["played"], mb)
    # Align A1/A2 to their own played waveforms then compare the output segments in their common
    # sample count. Both use the same A WAV and nearly same fs.
    n = min(len(ya), len(yb))
    f, c = signal.coherence(ya[:n], yb[:n], fs=(ra + rb) / 2, window=WINDOW,
                            nperseg=NPERSEG, noverlap=NOVERLAP, detrend=DETREND)
    q = (f >= SHIFTED_BAND[0]) & (f <= SHIFTED_BAND[1])
    return f, c, float(np.mean(c[q]))


def noise_psd(rate: float):
    p = []
    for lab in SILENTS:
        r = load(lab)
        _, z, rr = uniform_z(r)
        f, yy = signal.welch(band(z, rr), rr, window=WINDOW, nperseg=NPERSEG,
                             noverlap=NOVERLAP, detrend=DETREND)
        p.append(yy)
    return f, np.mean(p, axis=0)


def wiener_inverse(y: np.ndarray, rate: float, f_h: np.ndarray, H: np.ndarray,
                   C: np.ndarray, Pxx: np.ndarray, Pnn_f: np.ndarray, Pnn: np.ndarray):
    """Coherence-gated Wiener inversion, only in 81.25-148.75 Hz."""
    n = len(y)
    ff = np.fft.rfftfreq(n, 1 / rate)
    Hr = np.interp(ff, f_h, H.real) + 1j * np.interp(ff, f_h, H.imag)
    Cr = np.interp(ff, f_h, C)
    xx = np.interp(ff, f_h, Pxx)
    nn = np.interp(ff, Pnn_f, Pnn)
    lam = nn / np.maximum(xx, 1e-30)
    mask = (ff >= SHIFTED_BAND[0]) & (ff <= SHIFTED_BAND[1]) & (Cr >= COHERENCE_GATE)
    Y = np.fft.rfft(y)
    Xhat = np.zeros_like(Y)
    Xhat[mask] = Y[mask] * np.conj(Hr[mask]) / (np.abs(Hr[mask]) ** 2 + lam[mask])
    return np.fft.irfft(Xhat, n=n), mask, lam


def cross_validated(train: dict, target: dict, mt: dict, my: dict):
    x_train, y_train, rate = aligned_pair(train, train["played"], mt)
    f, H, C, Pxx = spectra_h(x_train, y_train, rate)
    _, Pnn = noise_psd(rate)
    # Target y aligned to its own known playback, then inverse learned only from train.
    _, y_tar, rr = aligned_pair(target, target["played"], my)
    xhat, mask, lam = wiener_inverse(y_tar, rr, f, H, C, Pxx, f, Pnn)
    # lambda on the H / coherence grid for reporting; `lam` itself is on the target FFT grid.
    lam_h = Pnn / np.maximum(Pxx, 1e-30)
    # Reuse existing inverse shift and speed-up. Temporary provenance manifest only.
    with tempfile.TemporaryDirectory(prefix="vibrations_posthoc_") as td:
        t = np.arange(len(xhat)) / rr
        xyz = np.column_stack([np.zeros_like(xhat), np.zeros_like(xhat), xhat])
        p = R.ReconParams(s_hz=target["manifest"]["shift_params"]["s_hz"],
                          f_lo=50.0, f_hi=180.0, speech_lo_hz=7.5, speech_hi_hz=75.0)
        cands, _ = R.reconstruct(t, xyz, p)
        R.write_recon(td, "posthoc", cands, p)
        mp = os.path.join(td, "recon", "posthoc_z.wav")
        tx = T.transcribe(mp, td, vad=True)
    key = target["manifest"].get("text")
    ref_key = "A" if key == Sc.SENTENCES["A"] else "B"
    other = "B" if ref_key == "A" else "A"
    wer = Sc.score(tx["text"], Sc.SENTENCES[ref_key], Sc.SENTENCES[other])
    q = (f >= SHIFTED_BAND[0]) & (f <= SHIFTED_BAND[1])
    return {"train": train["label"], "target": target["label"], "label":
            "exploratory, post-hoc, simulated reconstruction of real captured data",
            "coherence_gate": COHERENCE_GATE, "coherence_mean": float(np.mean(C[q])),
            "coherence_gate_h_bins_kept": int(np.count_nonzero(C[q] >= COHERENCE_GATE)),
            "coherence_h_bins_total": int(np.count_nonzero(q)),
            "target_fft_bins_kept": int(np.count_nonzero(mask)),
            "lambda_median": float(np.median(lam_h[q])), "vad_segments": tx["vad_segments"],
            "transcript": tx["text"], "wer": wer}


def main():
    runs = {lab: load(lab) for lab in LABELS}
    print("LABEL: real data; controlled run; exploratory post-hoc analysis; no playback.")
    print("\n## 1 Matched filter, z band 81.25-148.75 Hz")
    rows = []
    for lab in ("A1", "A2", "B"):
        rows.append((lab, "own", matched(runs[lab], runs[lab]["played"])))
    for sl in SILENTS:
        for wavlab in ("A1", "B"):
            rows.append((sl, f"null_{wavlab}", matched(runs[sl], runs[wavlab]["played"])))
    print("run/null | search(ms) | peak lag(ms) | corr(signed/abs) | peak z(abs) | 95% width(ms) | sample(ms)")
    for lab, w, r in rows:
        print(f"{lab}/{w:6s} | +-{r['search_s']*1e3:.0f} | {r['peak_lag_ms']:+8.2f} | "
              f"{r['peak_corr_signed']:+.5f}/{r['peak_corr_abs']:.5f} | {r['peak_z_abs']:.2f} | "
              f"{r['peak_95pct_width_ms']:.2f} | {r['sample_period_ms']:.3f}")
    ma, ma2, mb = (next(r for l,w,r in rows if l=="A1" and w=="own"),
                   next(r for l,w,r in rows if l=="A2" and w=="own"),
                   next(r for l,w,r in rows if l=="B" and w=="own"))
    print("\n## 2 A1 vs A2 coherence")
    f, c, avg = coherence(runs["A1"], runs["A2"], ma, ma2)
    q = (f >= SHIFTED_BAND[0]) & (f <= SHIFTED_BAND[1])
    print(f"Welch: window={WINDOW}, nperseg={NPERSEG}, noverlap={NOVERLAP}, detrend={DETREND}; "
          f"bin={f[1]-f[0]:.3f} Hz")
    print(f"band 81.25-148.75 Hz mean coherence={avg:.6f}; bins:")
    print(" ".join(f"{ff:.0f}:{cc:.3f}" for ff,cc in zip(f[q],c[q])))
    r = np.sqrt(avg)
    snr = r/(1-r) if r < 1 else np.inf
    print(f"proposal only: under equal independent noise, per-capture power SNR=sqrt(C)/(1-sqrt(C))={snr:.4f}; "
          "averaging N repeats gives N*SNR (ideal gain 10log10(N) dB).")
    print("\n## 3 Cross-validated inverse")
    # H_A1 applied only to B and A2; H_B only to A1 and A2. Never self-applied.
    for trn, tgt, mt, my in (("A1","B",ma,mb),("A1","A2",ma,ma2),
                              ("B","A1",mb,ma),("B","A2",mb,ma2)):
        r = cross_validated(runs[trn], runs[tgt], mt, my)
        print(f"H_{trn}-> {tgt} | {r['label']} | Cmean={r['coherence_mean']:.4f} "
              f"Hbins>=gate={r['coherence_gate_h_bins_kept']}/{r['coherence_h_bins_total']} "
              f"targetFFTbins={r['target_fft_bins_kept']} lambda_med={r['lambda_median']:.3e} "
              f"VAD={r['vad_segments']} text={r['transcript']!r} "
              f"own raw/norm={r['wer']['own_raw']:.3f}/{r['wer']['own_norm']:.3f} "
              f"other raw/norm={r['wer']['other_raw']:.3f}/{r['wer']['other_norm']:.3f}")
    print("\n## 4 Timing")
    print("Alignment: capture marker `play_start` (set immediately before afplay) plus matched-filter peak "
          "lag over +-3.0 s, integer sensor samples. No calibrated playback-start timestamp or sub-sample "
          "delay estimator was saved.")
    print("The sensor sample period is ~1.242 ms. One tenth of a 100 Hz cycle is 1.000 ms. "
          "Marker/correlation residual timing uncertainty is UNVERIFIED; the available sample-period resolution "
          "already exceeds that fraction, so the phase of H is not usable as a calibrated physical phase estimate.")

if __name__ == "__main__":
    main()
