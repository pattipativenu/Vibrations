# Structure

```
pyproject.toml, uv.lock   uv project
scripts/                  Throwaway experiment scripts (phase 0)
  phase0a_open_test.py    OS-level HID open test, read-only
  phase0a_read.py         Read accelerometer N s, save raw CSV
  tone_check.py           20/50/100 Hz tones vs silent baselines
  slice.py                Crude end-to-end loopback with controls
  slice_diag.py           Cross-correlation and VAD-off diagnostics
src/vibrations/           Reusable modules (create when specs are implemented)
tests/                    pytest and property-based tests
docs/phase0/              probe_raw.txt, results.md
docs/PROJECT.md           Project log and decisions
.kiro/{steering,specs,hooks}/
runs/ models/ third_party/ cache/ .venv/   git-ignored
```

## Module plan (spec `loopback-pipeline`)
`slow`, `capture`, `reconstruct`, `transcribe`, `wer`, `cli`.

## Modules added by spec `wiener-inverse-run` (all in `src/vibrations/`)
`wiener` (alignment, frozen H, lambda, Wiener inverse), `calibration` (chirp capture, plays),
`wiener_precheck` (software only), `freeze` (compute only), `wiener_run` (pre-registration, speech-run
plan, report). `controlled` gained an optional `recon_fn`. CLI: `scripts/loopback.py` subcommands
`wiener-precheck`, `calibrate`, `freeze`, `wiener-run`. Do not edit `wiener.py`, `wiener_precheck.py`
or `reconstruct.py` after a saved precheck pass: their SHA-256 are recorded in it, and an edit makes
`precheck_ok` false until the precheck is rerun as a new attempt.

## Module added for the demo (`src/vibrations/demo.py`)
`demo` (exploratory, kind "demo"): writes `runs/demo/<ts>/` only, never `runs/loopback/` or `cache/loopback/`,
reads `frozen_h.npz` and `frozen_h_sc.npz` read-only, and uses no gate, precheck or prereg. CLI:
`scripts/loopback.py demo` with `--calibration-dir`, `--text`, `--wpm`, `--silent`, `--live`, `--live-view`
and `--dry-run`. It plays audio, so only the user runs it; `guard_playback.py` blocks it, including
`--dry-run`. `source.check_text` and `make_source` take a `max_words` parameter (demo limit 20; the pipeline
`MAX_WORDS` stays 12). `runs.KINDS` gains "demo". The `--live` display sits in `# LIVE-DISPLAY BEGIN` and
`# LIVE-DISPLAY END` blocks in `demo.py`, `scripts/loopback.py` and `tests/test_demo.py`, so it can be found
and removed.

## Rules
- Extend existing modules. Do not create duplicates of a module or script.
- Port working logic from `scripts/slice.py` into `src/vibrations/` instead of rewriting it in a second place.
- Use the Kiro #Spec context to reference a spec when implementing its tasks.
