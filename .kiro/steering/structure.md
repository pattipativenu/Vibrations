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

## Rules
- Extend existing modules. Do not create duplicates of a module or script.
- Port working logic from `scripts/slice.py` into `src/vibrations/` instead of rewriting it in a second place.
- Use the Kiro #Spec context to reference a spec when implementing its tasks.
