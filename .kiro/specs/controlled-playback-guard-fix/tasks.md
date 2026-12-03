# Implementation Plan: Controlled Playback Guard Fix

## Overview

The plan writes the bug condition and preservation tests first, applies the fix in `runs.py`, `tone_response.py`, `scripts/loopback.py`, `controlled.py` and `.kiro/steering/tech.md`, then re-runs the same tests. Tasks 4 and 5 are the two design additions and can be dropped independently. Task 6 runs the full suite.

Hardware safety rule for every task: all tests use `tmp_path` roots and fake hardware only. No task runs `scripts/loopback.py controlled` (as a command or a subprocess), runs `scripts/tone_sweep.py`, calls `run_controlled` or `run_sweep` without an injected `hw`, calls any field of a real `Hardware`, or plays audio. CLI checks call `cmd_controlled` in-process with an `argparse.Namespace`, after loading `scripts/loopback.py` with `importlib` (its `main()` is behind `if __name__ == "__main__"`). In those tests, `C.build_plan`, `C.run_controlled`, `tr.Hardware` and `tr.play` are replaced with recorders that record the call and raise `AssertionError`. New tests go in `tests/test_playback_guard.py` and run with `uv run pytest`. Hypothesis tests that use `tmp_path` or `monkeypatch` either suppress `HealthCheck.function_scoped_fixture` and reset state per example, or create a fresh `tempfile.TemporaryDirectory()` per example.

## Tasks

- [x] 1. Write bug condition exploration tests
  - **Property 1: Bug Condition** - Placeholder surfaces, quarantined runs and real hardware under pytest are refused
  - **CRITICAL**: These tests MUST FAIL on unfixed code. The failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: These tests encode the expected behavior and will validate the fix when they pass after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: The bug is deterministic, so each property is scoped to concrete failing cases plus small Hypothesis generators over the same condition
  - Bug condition from design (`isBugCondition`): C1 = `i_am_hands_off AND isPlaceholder(surface) AND strip(surface) <> ""`; C2 = ledger file exists AND (ledger is malformed OR the run `previous_real_run` would select is listed); C3 = under pytest AND some `Hardware` field is its real default
  - `isPlaceholder(s)`: `lower(strip(s))` is empty, OR starts with `<` and ends with `>`, OR is one of `todo`, `tbd`, `placeholder`, `xxx`, `...`, `…`
  - C1, placeholder accepted by the one-variable check: `RN.check_one_variable(prev, RunVariables(..., surface=s))` raises `PlanRefused` with "surface" in the message, for `s` in `<text>`, `<surface>`, `" TBD "`, `todo`, `...`, `…`, and generated values (`"<" + text + ">"`, filler words in random case with random padding)
  - C1, CLI acceptance test "placeholder surface gives a non-zero exit": `cmd_controlled(Namespace(surface="<text>", wpm=170, i_am_hands_off=True))` returns non-zero (exit 2 per design), prints the reason to stderr, and none of the recorders for `C.build_plan`, `C.run_controlled`, `tr.Hardware` or `tr.play` is called. Repeat over generated placeholders
  - C2, acceptance test "quarantined run is never returned as previous run": in `tmp_path/loop`, write one complete real run manifest (`kind: real`, `status: complete`, `status_reason: None`, valid `run_variables`). List its directory name in `tmp_path/_quarantine.json` as `{"quarantined": [{"run": "<name>", "reason": "test", "date": "2026-12-03"}]}`. Call `RN.previous_real_run(str(tmp_path/"loop"), slice_root)` with a `tmp_path` slice root and expect the slice baseline, not the listed run. Use the default ledger location (sibling of the root) because the unfixed function has no `ledger=` keyword
  - C2, property: generate run sets and a valid ledger listing a random non-empty subset of the complete real runs. The returned path basename is never on the ledger
  - C2, malformed ledger: write `{not json` to `tmp_path/_quarantine.json` and expect `PlanRefused` from `previous_real_run`
  - C3, acceptance test "real Hardware under pytest raises": `tr.Hardware()` and `tr.Hardware(play=lambda p: None)` each raise `tr.RealHardwareInTests` (use `getattr(tr, "RealHardwareInTests", ...)` or `pytest.raises(Exception)` plus a type check so the unfixed module still collects). Only construct the object. Never call a field of the result or pass it anywhere
  - C3, property: generate a non-empty subset of the seven `Hardware` fields to leave at the real default, fake the rest, and expect construction to raise
  - Run the tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests FAIL. This is correct and proves the bug exists
  - Document the counterexamples found, for example: `check_one_variable` returns a change dict for `<text>`; `cmd_controlled` calls `build_plan` for `<text>`; `previous_real_run` returns the listed directory; a malformed ledger raises nothing; `tr.Hardware()` returns an instance with `play is tr.play`
  - Mark the task complete when the tests are written, run, and the failures are documented
  - _Requirements: 1.1, 1.2, 1.3, 2.1, 2.2, 2.3_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Confirmed real runs, ledger-free lookups and faked hardware behave as before
  - **IMPORTANT**: Follow observation-first methodology. Run the UNFIXED code on non-bug-condition inputs, record the outputs, then write tests that assert them
  - Non-bug condition (`NOT isBugCondition`): no `--i-am-hands-off`, or a non-placeholder surface including `unknown`; no ledger file, or a valid ledger listing none of the candidate runs; `Hardware` with every field faked; any `Hardware` construction outside pytest
  - Acceptance test "no flag gives a non-zero exit and play is never called": `cmd_controlled(Namespace(surface=s, wpm=170, i_am_hands_off=False))` returns 5 and prints the existing message, for `s` in `<text>`, `unknown`, `desk, lid open, on its feet` and generated text. None of the recorders for `C.build_plan`, `C.run_controlled`, `tr.Hardware` or `tr.play` is called
  - Surface preservation: generate non-placeholder surfaces, including `unknown`, `Unknown` and strings that contain but are not wrapped in `<` and `>` such as `desk <left>, lid open`. `check_one_variable` returns the same dict as a reference implementation in the test (original emptiness check plus `changed_variables` and `one_variable_caveat`), including the `surface of this run: unknown (UNVERIFIED)` note for `unknown`. Empty and whitespace surfaces still raise `PlanRefused` with "surface" in the message
  - Lookup preservation: generate run sets under a temp `loop` root with random `kind`, `status`, `status_reason` and `created` values. Either write no ledger, or write a valid ledger whose names are disjoint from the run names, at the default sibling location. `previous_real_run` equals the reference (original manifest filter, newest `created`, slice-baseline fallback)
  - Faked hardware preservation: build `Hardware` with all seven fields faked (reuse `fake_hw` from `tests/test_controlled.py`, by import or copy) and run the existing fake controlled run in `tmp_path` with `hw` injected. Check five plays, the gate and one-variable check before the first play, the output-device precondition abort before any play, and a last call of `("set_volume", 50)` on success and on exception paths
  - Outside-pytest preservation: `monkeypatch.setattr(tr, "_under_pytest", lambda: False, raising=False)` so the test also runs on unfixed code. Check that `tr.Hardware()` builds and every field `is` its dataclass default. No field is called
  - Fake-to-fake reassignment after construction (`hw.imu_available = lambda: False`) still works
  - Run the tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS. This confirms the baseline behavior to preserve
  - Mark the task complete when the tests are written, run, and passing on unfixed code
  - _Requirements: 2.1, 3.1, 3.2, 3.3_

- [x] 3. Fix the controlled playback guard

  - [x] 3.1 Add placeholder detection and the quarantine ledger to `src/vibrations/runs.py`
    - Add `FILLER_SURFACES = ("todo", "tbd", "placeholder", "xxx", "...", "…")` and `placeholder_surface(surface) -> str | None` following `isPlaceholder`. Reasons: "is empty", "is a placeholder (<...>)", "is a placeholder (filler word)". `unknown` returns `None`
    - In `check_one_variable`, replace the emptiness test with `why = placeholder_surface(new.surface)` and raise `PlanRefused(f"surface and placement description {why}; enter it before the run")`. The empty case keeps the exact existing message
    - Add `QUARANTINE_NAME = "_quarantine.json"` and `quarantine_path(root)` that returns the file in the parent directory of `os.path.abspath(root)`
    - Add `quarantined(ledger_path) -> frozenset[str]`. A missing file gives an empty set. Otherwise parse `{"quarantined": [{"run": ..., "reason": ..., "date": ...}]}` and return `basename(normpath(entry["run"]))`. Raise `PlanRefused(f"quarantine ledger {ledger_path} unreadable or malformed: {detail}; fix or remove it before the run")` on `OSError`, JSON decode error, non-object top level, missing or non-list `quarantined`, or an entry without a non-empty string `run`
    - Add keyword `ledger: str | None = None` to `previous_real_run`, defaulting to `quarantine_path(root)`. Read the names once before the glob and skip manifests whose run directory basename is listed. Keep the existing kind and status filters
    - _Bug_Condition: C1 and C2 of isBugCondition(X) from design_
    - _Expected_Behavior: Property 1 (a) and (b) from design_
    - _Preservation: Preservation Requirements from design (same `check_one_variable` result for real surfaces and `unknown`; same `previous_real_run` result with no ledger)_
    - _Requirements: 2.1, 2.2, 3.1_

  - [x] 3.2 Add the pytest guard to `Hardware` in `src/vibrations/tone_response.py`
    - Add `class RealHardwareInTests(RuntimeError)` with a docstring saying tests must inject fakes for every `Hardware` field
    - Add `_under_pytest()` returning `"PYTEST_CURRENT_TEST" in os.environ or "pytest" in sys.modules`
    - Add `__setattr__` to `Hardware`: under pytest, if `value is _REAL_DEFAULTS.get(name)`, raise `RealHardwareInTests(f"Hardware.{name} is the real default under pytest; inject a fake")`. Define `_REAL_DEFAULTS = {f.name: f.default for f in fields(Hardware)}` right after the class
    - Confirm that no existing test builds a partially faked `Hardware`. If one does, stop and report it instead of weakening the guard
    - _Bug_Condition: C3 of isBugCondition(X) from design_
    - _Expected_Behavior: Property 1 (c) from design; construction raises before any field is usable_
    - _Preservation: fully faked construction, fake-to-fake reassignment, and `Hardware()` outside pytest are unchanged_
    - _Requirements: 2.3, 3.3_

  - [x] 3.3 Refuse placeholder surfaces early in `cmd_controlled` in `scripts/loopback.py`
    - After the `--i-am-hands-off` check (exit 5, unchanged) and before `C.build_plan`, call `why = RN.placeholder_surface(args.surface)`. If set, print `plan refused: surface and placement description {why}; describe the real surface and placement` to stderr and return 2
    - Nothing under `runs/` is read and no hardware is built on this path
    - _Bug_Condition: C1 of isBugCondition(X) from design_
    - _Expected_Behavior: non-zero exit, reason printed, `build_plan`, `run_controlled`, `tr.Hardware` and play never called_
    - _Preservation: exit 5 without the flag; exit codes 2, 3, 4 for real surfaces unchanged_
    - _Requirements: 2.1, 3.1_

  - [x] 3.4 Add the guard comment in `run_controlled` in `src/vibrations/controlled.py`
    - Keep `hw = hw or tr.Hardware()` and add one comment sentence saying it raises `RealHardwareInTests` under pytest before the factor check, the gate or any hardware call
    - Keep calling `RN.previous_real_run(root, ...)` with the default ledger so the quarantine applies at the run-time recheck
    - _Bug_Condition: C2 and C3 of isBugCondition(X) from design_
    - _Expected_Behavior: Property 1 (b) and (c) from design_
    - _Preservation: gate and one-variable check before the first play; volume restore on every exit path_
    - _Requirements: 2.2, 2.3, 3.1, 3.2_

  - [x] 3.5 Tighten the steering in `.kiro/steering/tech.md` (lines 11-13)
    - Line 12: the agent never runs a command that can play audio without the user's explicit confirmation in the current conversation. Name any `afplay` path, `scripts/loopback.py controlled` and `scripts/tone_sweep.py`. The agent does not pass `--i-am-hands-off` on the user's behalf. Smoke tests and all tests use fake hardware (every `Hardware` field injected), and a real `Hardware` raises under pytest
    - Line 13: keep the `_ACCIDENTAL_controlled_DO_NOT_USE/` rule. Add that voided runs are listed in `runs/_quarantine.json`, are never a previous real run, and that a malformed ledger refuses the plan
    - _Requirements: 2.4_

  - [x] 3.6 Add the unit and integration tests from the design to `tests/test_playback_guard.py`
    - `placeholder_surface`: empty, whitespace, `<text>`, `<>`, `TODO`, `tbd`, `Placeholder`, `XXX`, `...`, `…` with surrounding whitespace return a reason. `unknown`, `Unknown`, `desk, lid open, on its feet` and `desk <left>` return `None`
    - `quarantined`: missing file gives an empty set; a valid file gives basenames (`runs/loopback/X`, an absolute path and `X` are equivalent); bad JSON, a top-level list, a missing `quarantined` key, an entry without `run`, an empty `run`, and an unreadable file (`chmod 000` on a `tmp_path` file, restored in teardown) each raise `PlanRefused` naming the path
    - `previous_real_run`: a quarantined newest run falls back to the next newest valid run; all real runs quarantined falls back to the slice; an explicit `ledger=` overrides the default path
    - `Hardware` guard: `Hardware()`, each single field left real, and `hw.play = tr.play` after a fully faked construction each raise and name the field
    - Integration: a full fake-hardware controlled run in `tmp_path` with a ledger listing an unrelated name matches `test_controlled_run_signal_observed`. Quarantining the B run of a completed fake run makes `build_plan` choose a different previous run, and a malformed ledger makes `build_plan` raise `PlanRefused`. `C.run_controlled(plan)` without `hw` raises `RealHardwareInTests` and creates no run directory under the `tmp_path` root. Plan building in these tests uses `tmp_path` roots only, never the default `runs/` tree
    - _Requirements: 2.1, 2.2, 2.3, 3.1, 3.2_

  - [x] 3.7 Verify bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - Placeholder surfaces, quarantined runs and real hardware under pytest are refused
    - **IMPORTANT**: Re-run the SAME tests from task 1. Do NOT write new tests
    - The tests from task 1 encode the expected behavior. When they pass, the expected behavior is satisfied
    - Run `uv run pytest tests/test_playback_guard.py -k "bug_condition"` (or the names chosen in task 1)
    - **EXPECTED OUTCOME**: Tests PASS. This confirms the bug is fixed
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.8 Verify preservation tests still pass
    - **Property 2: Preservation** - Confirmed real runs, ledger-free lookups and faked hardware behave as before
    - **IMPORTANT**: Re-run the SAME tests from task 2. Do NOT write new tests
    - Run the preservation property tests from task 2
    - **EXPECTED OUTCOME**: Tests PASS. This confirms no regressions
    - _Requirements: 3.1, 3.2, 3.3_

- [x] 4. Update the stale CLI docstring in `scripts/loopback.py` (design addition; drop this task if not wanted)
  - Replace the `controlled --surface "<text>"` and "Not implemented yet; refuses" lines with `controlled --surface "desk, lid open, on its feet" --i-am-hands-off`
  - Add a note that this plays audio for about 8 minutes, is run by the user only, and refuses placeholder surfaces
  - Verify by reading the file. Do not run the command
  - _Requirements: 2.1, 2.4_

- [x] 5. Create `runs/_quarantine.json` for the accidental runs (design addition; drop this task if not wanted)
  - Create the new git-ignored file `runs/_quarantine.json` listing the five run names in `runs/_ACCIDENTAL_controlled_DO_NOT_USE/`: `20261203_111138_364950_silent1`, `20261203_111343_969725_A1`, `20261203_111545_374763_A2`, `20261203_111743_919435_silent2`, `20261203_111943_342735_B`, each with reason "uncontrolled, accidental, 2026-12-03" and date "2026-12-03"
  - Do not move, edit or delete anything in `runs/_ACCIDENTAL_controlled_DO_NOT_USE/` or `runs/loopback/`
  - Verify read-only: `uv run python -c "from vibrations import runs as RN; print(sorted(RN.quarantined('runs/_quarantine.json')))"` prints the five names and raises nothing. This reads files only and touches no hardware
  - Depends on task 3.1
  - _Requirements: 2.2_

- [x] 6. Checkpoint - Ensure all tests pass
  - Run the full suite once, non-watch: `uv run pytest`
  - Confirm the 259 existing tests pass plus all new tests in `tests/test_playback_guard.py`, and report the total count
  - Confirm no test ran real hardware: the suite must not play audio, and no `RealHardwareInTests` is raised outside the tests that expect it
  - Ensure all tests pass, ask the user if questions arise
  - _Requirements: 3.3_

## Notes

- Tasks 4 and 5 are optional design additions. Dropping either leaves the fix and all tests intact. Task 5 depends on task 3.1 for its verification command.
- The no-flag refusal (exit 5) already exists, so its acceptance test sits in task 2 (preservation) and passes on unfixed code. The placeholder, quarantine and real-Hardware acceptance tests sit in task 1 and fail on unfixed code.
- The `tr._under_pytest` monkeypatch in task 2 uses `raising=False` so the test runs on unfixed code, where that function does not exist yet.
