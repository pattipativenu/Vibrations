---
inclusion: always
---
# Safety rules (always on)
Constants, the no-microphone rule and the full playback rule: `.kiro/steering/tech.md`. Not repeated here.

1. **No playback.** The agent never runs `scripts/loopback.py calibrate`, `wiener-run`, `confirmatory-run` or `demo`, `afplay`, `osascript`, any `--dry-run` of them, or anything that touches the sensor. It never passes `--i-am-hands-off`. The user runs those in their own terminal. The guard-playback hook enforces this.
2. **Capture lock.** While `runs/.capture_lock` exists, no shell command runs. The user creates and removes the lock.
3. **Tests first.** Write the tests first, see them fail, then write the code. Fake input only.
4. **Commit only when `uv run pytest` exits 0.** Report the exit code and the skipped count.
5. **Clean tree before a real run.** Commit all code and hook files before any calibrate or wiener-run, so `git_dirty` in prereg.json stays false. Logs and locks live under `runs/` (git-ignored).
6. **Frozen files.** Do not edit `frozen_h.npz`, `frozen_h_sc.npz`, any `prereg.json`, anything under `runs/`, or `src/vibrations/wiener.py`, `wiener_precheck.py`, `reconstruct.py`. Do not change a pre-registered value. The guard-frozen-files hook enforces this.
7. **No retuning after transcripts.** Never change a gate, band, threshold, lambda or other parameter after seeing transcripts or scores. A change needs a new pre-registration.
8. **Label results.** Mark anything not measured on this device as UNVERIFIED, and every non-pre-registered analysis as exploratory. Mark synthetic data as simulated. An exploratory or simulated result never changes a verdict.
9. **Change one counted variable per experiment.** Name it, and keep everything else identical to the pinned run.
10. **Ask before changing a fixed constant** (40x, 16 kHz WAV, built-in speakers, fixed volume).
