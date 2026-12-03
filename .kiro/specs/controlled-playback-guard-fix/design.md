# Controlled Playback Guard Fix Bugfix Design

## Overview

The `controlled` subcommand of `scripts/loopback.py` plays real audio for about 8 minutes and is the decision test of the loopback-pipeline spec. Three gaps let an uncontrolled run happen and count:

1. The surface description is only checked for emptiness, so a placeholder such as `<text>` (copied from the usage text) is accepted. The `--i-am-hands-off` refusal already exists (`scripts/loopback.py:22-26`, exit 5, commit 534da38) and stays as it is.
2. Nothing records that a run is void. `previous_real_run` (`src/vibrations/runs.py:112-123`) filters on manifest kind and status only, so the only way to exclude a voided run today is to move its directory out of `runs/loopback/` by hand.
3. Nothing stops a test from reaching real hardware. `run_controlled` does `hw = hw or tr.Hardware()` (`src/vibrations/controlled.py:84`), and `tr.Hardware` (`src/vibrations/tone_response.py:296-305`) defaults every field to the real side-effecting function.

The fix is small and local:

- Add placeholder-surface detection to `runs.py`, used by `check_one_variable` and, earlier, by `cmd_controlled` in the CLI.
- Add a quarantine ledger (`runs/_quarantine.json`) that `previous_real_run` reads; absent means empty, unreadable or malformed means refuse.
- Make `tr.Hardware` raise under pytest when any field is set to its real default.
- Tighten the wording of `.kiro/steering/tech.md:11-13`.

The gate, the one-variable rule, volume restore, the output-device checks and `swcontrol` are not touched.

## Glossary

- **Bug_Condition (C)**: An input that, on the unfixed code, lets playback proceed with a placeholder surface, lets a quarantined run be the previous real run, or lets a test build real hardware.
- **Property (P)**: The required behavior for inputs in C. The run is refused before hardware access, the quarantined run is never returned, and building real hardware under pytest raises before anything runs.
- **Preservation**: Behavior for inputs outside C that must stay identical. This covers the gate and one-variable check before the first `hw.play`, volume restore on every exit path, the output-device aborts, `swcontrol`, and the 259 existing tests.
- **F / F'**: The original and the fixed code.
- **Placeholder surface**: A `--surface` value that is empty or whitespace only, is wrapped in angle brackets after stripping (`<text>`, `<surface>`), or is one of the filler words `todo`, `tbd`, `placeholder`, `xxx`, `...`, `…` (case-insensitive, surrounding whitespace ignored). `unknown` is not a placeholder.
- **Quarantine ledger**: The JSON file `_quarantine.json` in the parent directory of the runs root. For the default root `runs/loopback` this is `runs/_quarantine.json`.
- **Real default**: A `Hardware` field whose value is the dataclass default from `tone_response.py:299-305`. These defaults are `audio_state`, `set_output_volume`, `play`, `imu_available`, `Capture`, `time.sleep` and `model_identifier`.
- **`check_one_variable`**: `src/vibrations/runs.py:169-182`. Refuses an empty surface or more than one counted change. It receives `prev` from `previous_real_run`.
- **`previous_real_run`**: `src/vibrations/runs.py:112-123`. Returns the last complete, valid real run under `root`, or the slice baseline.
- **`build_plan` / `run_controlled`**: `src/vibrations/controlled.py:56-65` and `81-111`. Both call `previous_real_run` and `check_one_variable`. `run_controlled` repeats both checks plus the gate before the first `hw.play`.
- **`cmd_controlled`**: `scripts/loopback.py:21-53`. Refuses without `--i-am-hands-off` (exit 5), maps `PlanRefused` from `build_plan` to exit 2, and maps run-time refusals to exits 3 and 4.

## Bug Details

### Bug Condition

The bug has three parts, one per defect clause in bugfix.md.

- **C1 (clause 1.1)**: `controlled` is confirmed with `--i-am-hands-off`, but the surface is a non-empty placeholder. `check_one_variable` only tests `str(new.surface).strip()`, so `build_plan` accepts the plan and `run_controlled` proceeds to `tr.Hardware()`, the gate and playback.
- **C2 (clause 1.2)**: A real run under the runs root has been voided, but its manifest still reads `kind: real`, `status: complete`. No ledger is consulted, so `previous_real_run` can return it, and `check_one_variable` then compares against it. A ledger file that exists but is unreadable is not an error today because nothing reads it.
- **C3 (clause 1.3)**: Code running under pytest builds a `Hardware` with one or more fields at the real default, either directly or through `run_controlled(plan)` / `run_sweep(cfg, prefix)` without `hw`. Nothing raises. Monkeypatching `tr.play` or `tr.Capture`, as the `no_hardware` fixture in `tests/test_swcontrol.py:44-49` does, does not help. The dataclass defaults were bound when the class was defined, so `Hardware()` still gets the real `afplay` wrapper.

**Formal Specification:**
```
FUNCTION isPlaceholder(surface)
  INPUT: surface of type str
  OUTPUT: boolean
  s := lower(strip(surface))
  RETURN s = ""
         OR (startsWith(s, "<") AND endsWith(s, ">"))
         OR s IN {"todo", "tbd", "placeholder", "xxx", "...", "…"}
END FUNCTION

FUNCTION isBugCondition(X)
  INPUT: X = (kind, args, runs_root, ledger_file, under_pytest, hw_fields)
  OUTPUT: boolean

  C1 := X.kind = "cli_controlled"
        AND X.args.i_am_hands_off
        AND isPlaceholder(X.args.surface)
        AND strip(X.args.surface) <> ""            // empty is already refused today

  C2 := X.kind = "previous_run_lookup"
        AND ledger_file exists
        AND ( NOT parsesAsValidLedger(X.ledger_file)
              OR latestCompleteValidReal(X.runs_root) IN ledgerNames(X.ledger_file) )

  C3 := X.kind = "hardware_construction"
        AND X.under_pytest
        AND EXISTS f IN X.hw_fields : f.value IS realDefault(f.name)

  RETURN C1 OR C2 OR C3
END FUNCTION
```

`latestCompleteValidReal(root)` is the run the unfixed `previous_real_run` selects. `ledgerNames` is the set of run directory basenames listed in the ledger.

### Examples

- `loopback.py controlled --surface "<text>" --i-am-hands-off`. Expected: `plan refused: surface ... is a placeholder`, exit 2, no `Hardware` built, no play. Actual: the plan is accepted, `run_controlled` builds `tr.Hardware()` and reaches playback if the cached gate passes.
- `--surface " TBD "`, `--surface "todo"`, `--surface "..."` with `--i-am-hands-off`. Expected: refused, exit 2. Actual: accepted.
- `runs/loopback/20261203_111943_342735_B/` has a `complete` real manifest, and `runs/_quarantine.json` lists `20261203_111943_342735_B`. Expected: `previous_real_run` returns the next newest valid real run, or the slice baseline. Actual: returns the B run.
- `runs/_quarantine.json` contains `{not json`. Expected: `PlanRefused("quarantine ledger ... unreadable ...")`, which the CLI prints with exit 2. Actual: the file is ignored.
- In a test, `C.run_controlled(plan)` without `hw`. Expected: `tr.RealHardwareInTests` raised on the first line, before the gate or any hardware call. Actual: real `Hardware` is built, and with a seeded gate the code would reach `afplay`.
- In a test, `tr.Hardware(play=fake)`. Expected: raises and names the six fields left real. Actual: builds silently.
- Edge case, not a bug: `--surface unknown --i-am-hands-off`. The surface is accepted and the note `surface of this run: unknown (UNVERIFIED)` is recorded, as today.

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Without `--i-am-hands-off`, `cmd_controlled` prints the existing message and returns 5 before anything else (`loopback.py:22-26`).
- With a confirmed, non-placeholder surface, `run_controlled` still checks factor 40, `previous_real_run` + `check_one_variable` and `SW.gate_ok` (hash match and the three signal rules) before the first `hw.play`, and raises the same exceptions with the same messages (`PlanRefused`, `GateClosed`). The CLI exit codes 2, 3 and 4 are unchanged.
- `_one_run` restores the prior volume on success and on every exception path (`controlled.py:158-165` and the success path, `_restore`). `check_playback_preconditions` still aborts before playback on a wrong device, transport, mute or volume.
- `check_one_variable` returns the same dict for non-placeholder surfaces: groups, caveat, uncounted and provenance lists, and the UNVERIFIED note for `unknown`. Empty and whitespace surfaces are still refused with a message containing "surface" (`tests/test_runs.py:107-112`, `tests/test_controlled.py:123-125`).
- With no ledger file, `previous_real_run` returns exactly what it returns today, including the slice-baseline fallback.
- `tr.Hardware(...)` with all seven fields injected, as in `tests/test_controlled.py:95-98` and `tests/test_tone_response.py:261-264`, builds without error. Assigning a fake after construction (`hw.imu_available = lambda: False`, `tests/test_tone_response.py:324`) still works.
- Outside pytest, `tr.Hardware()` builds with the real defaults, so `scripts/tone_sweep.py` and the real `controlled` run are unaffected.
- `swcontrol` does not call `previous_real_run` or build `Hardware`, so it is unaffected even by a malformed ledger.
- All 259 existing tests pass.

**Scope:**
All inputs that do NOT satisfy isBugCondition should be completely unaffected by this fix. This includes:
- CLI invocations without `--i-am-hands-off`, or with a real surface description or `unknown`
- Previous-run lookups with no ledger file, or with a valid ledger that lists none of the candidate runs
- `Hardware` construction with every field faked, and any construction outside pytest

## Hypothesized Root Cause

1. **Surface validation checks emptiness only**: `check_one_variable` (`runs.py:169-174`) refuses `not str(new.surface).strip()` and nothing else. The usage text in `loopback.py:8` shows `--surface "<text>"`, which is easy to copy as-is.
   - The hands-off flag closes the "no confirmation" half of 1.1. The flag is self-asserted, though, so an agent can still pass it. Code cannot tell the agent apart from the user, so the steering rule (2.4) is the control for that case. The placeholder check stops a confirmation that comes with no real description.

2. **Voided runs have no representation**: A run's validity lives only in its own manifest. `previous_real_run` trusts `kind`, `status` and `status_reason`. An interrupted run is marked `incomplete` by `_one_run`, but a run that completed under uncontrolled conditions (silent1, A1, A2, silent2 on 2026-12-03) looks valid. Only its location kept it out, after the manual move to `runs/_ACCIDENTAL_controlled_DO_NOT_USE/`.

3. **The real-hardware default is silent**: `run_controlled` and `run_sweep` (`tone_response.py:336`) fall back to `Hardware()`, and `Hardware` has no idea it is running under pytest. Test safety depends on every caller remembering to pass `hw`.

4. **Module monkeypatching does not reach dataclass defaults**: The `no_hardware` fixture in `test_swcontrol.py` patches `tr.play` and `tr.Capture`. `Hardware.play` and `Hardware.capture_factory` were bound at class creation, so the patch gives a false sense of safety for any code path that builds `Hardware()`.

## Correctness Properties

Property 1: Bug Condition - Placeholder surfaces, quarantined runs and real hardware under pytest are refused

_For any_ input where isBugCondition holds, the fixed code SHALL refuse or exclude as follows. (a) For C1, `check_one_variable` raises `PlanRefused` with a message containing "surface", and `cmd_controlled` with `--i-am-hands-off` returns a non-zero status after printing the reason, without calling `build_plan`, `run_controlled` or `tr.Hardware`, so play is never called. (b) For C2, `previous_real_run` never returns a run directory whose basename is on the ledger, whatever its manifest status. If the ledger file exists but cannot be read or parsed as a valid ledger, it raises `PlanRefused`, and `build_plan` and `run_controlled` refuse before any play. (c) For C3, constructing `tr.Hardware`, or assigning to one of its fields, raises `tr.RealHardwareInTests`, naming the real-default fields, before any field is usable. `run_controlled(plan)` without `hw` therefore raises on its first line.

**Validates: Requirements 2.1, 2.2, 2.3**

Property 2: Preservation - Confirmed real runs, ledger-free lookups and faked hardware behave as before

_For any_ input where isBugCondition does NOT hold, the fixed code SHALL produce the same result as the original code. A non-placeholder surface, including `unknown`, gets the same `check_one_variable` result and the same UNVERIFIED note. A missing ledger, or a valid ledger listing none of the candidates, gets the same `previous_real_run` result. A fully faked `Hardware` gets the same `run_controlled` call sequence: gate and one-variable check before the first `play`, output-device aborts before `play`, and volume restored to its prior value on every exit path. Outside pytest, `Hardware()` builds with the real defaults.

**Validates: Requirements 3.1, 3.2, 3.3**

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct:

**File**: `src/vibrations/runs.py`

**Functions**: new `placeholder_surface`, new `quarantine_path`, new `quarantined`, `previous_real_run`, `check_one_variable`

**Specific Changes**:
1. **Placeholder detection**: Add `FILLER_SURFACES = ("todo", "tbd", "placeholder", "xxx", "...", "…")` and `placeholder_surface(surface) -> str | None`. It returns a reason string for a placeholder and `None` otherwise, following `isPlaceholder` above. The reasons are "is empty" or "is a placeholder (<...>)" / "is a placeholder (filler word)".
2. **check_one_variable**: Replace the emptiness test with `why = placeholder_surface(new.surface)`. If `why` is set, raise `PlanRefused(f"surface and placement description {why}; enter it before the run")`. Keep the existing wording for the empty case, "surface and placement description is empty; enter it before the run", so existing tests and messages are unchanged. Everything after this check stays as it is.
3. **Ledger location**: Add `QUARANTINE_NAME = "_quarantine.json"` and `quarantine_path(root) = os.path.join(os.path.dirname(os.path.abspath(root)), QUARANTINE_NAME)`. For the default root `runs/loopback` this gives `runs/_quarantine.json`. It follows the existing sibling convention `os.path.join(root, "..", "slice")` in `controlled.py:89-90`.
4. **Ledger reader**: Add `quarantined(ledger_path) -> frozenset[str]`.
   - If the file is missing, return an empty set.
   - Otherwise it must parse as JSON of the form `{"quarantined": [{"run": "<dir name or path>", "reason": "...", "date": "..."}, ...]}`.
   - Return the set of `os.path.basename(os.path.normpath(entry["run"]))`. Only `run` is required.
   - On `OSError`, a JSON decode error, a non-object top level, a missing or non-list `quarantined`, or an entry without a non-empty string `run`, raise `PlanRefused(f"quarantine ledger {ledger_path} unreadable or malformed: {detail}; fix or remove it before the run")`.
   - Matching on basename makes `runs/loopback/X`, an absolute path and `X` equivalent. Run names carry a microsecond stamp, so collisions are not a practical concern.
5. **previous_real_run**: Add a keyword parameter `ledger: str | None = None` that defaults to `quarantine_path(root)`. Read `names = quarantined(ledger)` once before the glob, and skip any manifest whose `os.path.basename(os.path.dirname(p))` is in `names`. The existing kind and status filters stay. `check_one_variable` takes `prev` from this function in both `build_plan` and `run_controlled`, so it inherits the exclusion without a signature change.

**File**: `src/vibrations/tone_response.py`

**Class**: `Hardware` (lines 296-305, fields 299-305), new `RealHardwareInTests`, new `_under_pytest`

**Specific Changes**:
1. **Exception**: Add `class RealHardwareInTests(RuntimeError)` with a docstring saying that tests must inject fakes for every `Hardware` field.
2. **Detection**: Add `_under_pytest()`, which returns `"PYTEST_CURRENT_TEST" in os.environ or "pytest" in sys.modules`. The environment variable is inherited by subprocesses, so a CLI started from a test is also covered. The `sys.modules` check covers collection time, before the variable is set. Both `os` and `sys` are already imported.
3. **Guard**: Add `__setattr__` to `Hardware`. If `_under_pytest()` is true and `value is _REAL_DEFAULTS.get(name)`, raise `RealHardwareInTests(f"Hardware.{name} is the real default under pytest; inject a fake")`. Define `_REAL_DEFAULTS = {f.name: f.default for f in fields(Hardware)}` right after the class. The non-frozen dataclass `__init__` assigns each field through `__setattr__`. That one hook therefore covers `Hardware()`, partial fakes, and later reassignment to a real default, and it raises before the instance is returned. Fully faked construction and fake-to-fake reassignment pass through unchanged.

**File**: `src/vibrations/controlled.py`

**Function**: `run_controlled`

**Specific Changes**:
1. **No code change needed for the guard**: Line 84 stays `hw = hw or tr.Hardware()`. Under pytest that line now raises before the factor check, the gate or any hardware call. Add one comment sentence noting this. The function keeps calling `RN.previous_real_run(root, ...)` with the default ledger, so the quarantine applies at the run-time recheck as well.

**File**: `scripts/loopback.py`

**Function**: `cmd_controlled`, module docstring

**Specific Changes**:
1. **Early surface refusal**: After the hands-off check and before `C.build_plan`, call `why = RN.placeholder_surface(args.surface)`. If `why` is set, print `plan refused: surface and placement description {why}; describe the real surface and placement` to stderr and return 2. Nothing under `runs/` is read and no hardware is built. `check_one_variable` repeats the check for any non-CLI caller.
2. **Docstring**: Replace the stale `controlled --surface "<text>"` / "Not implemented yet; refuses" lines with `controlled --surface "desk, lid open, on its feet" --i-am-hands-off`. Add a note that this plays audio for about 8 minutes, is run by the user only, and refuses placeholder surfaces.

**File**: `.kiro/steering/tech.md` (lines 11-13)

**Specific Changes**:
1. **Line 12 wording**: Change it to say the agent never runs a command that can play audio without the user's explicit confirmation in the current conversation. Name the commands: any `afplay` path, `scripts/loopback.py controlled`, `scripts/tone_sweep.py`. State that the agent does not pass `--i-am-hands-off` on the user's behalf. Then say that smoke tests and all tests use fake hardware (every `Hardware` field injected) and that a real `Hardware` raises under pytest.
2. **Line 13**: Keep the `_ACCIDENTAL_controlled_DO_NOT_USE/` rule. Add that voided runs are listed in `runs/_quarantine.json` and are never a previous real run, and that a malformed ledger refuses the plan.

**Data (git-ignored, reversible)**: Create `runs/_quarantine.json` listing the five run names in `runs/_ACCIDENTAL_controlled_DO_NOT_USE/` (`20261203_111138_364950_silent1`, `20261203_111343_969725_A1`, `20261203_111545_374763_A2`, `20261203_111743_919435_silent2`, `20261203_111943_342735_B`), with reason "uncontrolled, accidental, 2026-12-03". If the runs are ever moved back under `runs/loopback/`, they stay excluded. This creates a new file and changes nothing existing.

## Testing Strategy

### Validation Approach

The testing strategy follows a two-phase approach: first, surface counterexamples that demonstrate the bug on unfixed code, then verify the fix works correctly and preserves existing behavior. All tests use `tmp_path` roots and fake hardware. No test calls `run_controlled` without `hw`, invokes `scripts/loopback.py controlled` as a subprocess, or calls any real `Hardware` field. Tests run with `uv run pytest`.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the bug BEFORE implementing the fix. Confirm or refute the root cause analysis. If we refute, we will need to re-hypothesize.

**Test Plan**: Call the pure functions directly with bug-condition inputs on the UNFIXED code and assert the fixed behavior, so the tests fail. For C3, only construct `Hardware` and never call its fields or pass it anywhere. On unfixed code, construction succeeds and nothing is executed.

**Test Cases**:
1. **Placeholder accepted**: `RN.check_one_variable(prev, RunVariables(..., surface="<text>"))` expected to raise `PlanRefused` (will fail on unfixed code: it returns a change dict).
2. **Quarantined run returned**: In `tmp_path/loop`, write one complete real run, list its name in `tmp_path/_quarantine.json`, and call `previous_real_run(root, slice)`. Expect the slice baseline (will fail on unfixed code: the listed run is returned).
3. **Malformed ledger ignored**: Write `{not json` to the ledger and expect `PlanRefused` from `previous_real_run` (will fail on unfixed code: there is no ledger read).
4. **Real hardware under pytest**: `tr.Hardware()` and `tr.Hardware(play=lambda p: None)` expected to raise (will fail on unfixed code: both construct). Do not call any field of the result.
5. **Filler-word edge case**: `surface=" TBD "` and `surface="..."` (will fail on unfixed code).

**Expected Counterexamples**:
- `check_one_variable` returns normally for `<text>`, `TODO`, `...`.
- `previous_real_run` returns the ledger-listed directory, and a malformed ledger produces no error.
- `tr.Hardware()` returns an instance with `play is tr.play`, the real `afplay` wrapper, under pytest.
- Possible causes: emptiness-only validation, no voided-run record, no pytest awareness in `Hardware`.

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed function produces the expected behavior.

**Pseudocode:**
```
FOR ALL X WHERE isBugCondition(X) DO
  IF C1(X):
    ASSERT check_one_variable(prev, vars(surface=X.surface)) RAISES PlanRefused("surface ...")
    ASSERT cmd_controlled'(X.args) <> 0
           AND build_plan, run_controlled, tr.Hardware NOT called
  IF C2(X):
    IF ledger malformed: ASSERT previous_real_run'(root, slice) RAISES PlanRefused
    ELSE: ASSERT basename(previous_real_run'(root, slice).path) NOT IN ledgerNames
  IF C3(X):
    ASSERT tr.Hardware(**X.hw_fields) RAISES RealHardwareInTests
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, the fixed function produces the same result as the original function.

**Pseudocode:**
```
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT F(X) = F'(X)
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many test cases automatically across the input domain
- It catches edge cases that manual unit tests might miss
- It provides strong guarantees that behavior is unchanged for all non-buggy inputs

Hypothesis is already a dev dependency (`tests/test_properties_phase0.py`). For `check_one_variable` and `previous_real_run`, F is captured as a reference implementation in the test: the original emptiness check plus `changed_variables` / `one_variable_caveat`, and the original manifest filter without a ledger. The suite runs against the fixed code, which is then compared with that reference.

**Test Plan**: Observe behavior on UNFIXED code first for real surfaces, ledger-free lookups and fully faked hardware, then write property-based tests capturing that behavior.

**Test Cases**:
1. **Surface preservation**: Generate non-placeholder text, including `unknown` and strings containing but not wrapped in `<`/`>` such as `desk <left>, lid open`. Check that the fixed `check_one_variable` result equals the reference, including the UNVERIFIED note for `unknown`.
2. **Lookup preservation**: Generate run sets under `tmp_path/loop` (random kind, status, status_reason, created stamps). Generate either no ledger or a valid ledger whose names are disjoint from the run names. Check that the fixed `previous_real_run` equals the reference.
3. **Faked hardware preservation**: Build `Hardware` with all seven fields faked, then run the existing fake controlled run (`fake_hw` in `tests/test_controlled.py`). Check five plays, the gate before the first play, and a last call of `("set_volume", 50)`.
4. **Outside-pytest preservation**: Monkeypatch `tr._under_pytest` to return `False`. Check that `tr.Hardware()` builds and every field `is` its real default. No field is called.

### Unit Tests

- `placeholder_surface`: empty, whitespace, `<text>`, `<>`, `TODO`, `tbd`, `Placeholder`, `XXX`, `...`, `…`, all with surrounding whitespace, return a reason. `unknown`, `Unknown`, `desk, lid open, on its feet` and `desk <left>` return `None`.
- `quarantined`: a missing file gives an empty set. A valid file gives basenames. Bad JSON, a top-level list, a missing `quarantined` key, an entry without `run`, an empty `run`, and an unreadable file (`chmod 000` on a `tmp_path` file) each raise `PlanRefused` naming the path.
- `previous_real_run`: a quarantined newest run falls back to the next newest valid run. If all real runs are quarantined, it falls back to the slice. An explicit `ledger=` argument overrides the default path.
- `cmd_controlled` in-process. Load `scripts/loopback.py` with `importlib`, call it with an `argparse.Namespace`, and replace `C.build_plan`, `C.run_controlled` and `tr.Hardware` with recorders that fail if called. Expect exit 5 without the flag, exit 2 with `<text>` and the flag, and the reason printed to stderr.
- `Hardware` guard: `Hardware()`, each single field left real, and reassigning `hw.play = tr.play` after a fully faked construction each raise and name the field. Fake-to-fake reassignment succeeds.

### Property-Based Tests

- Generate placeholder surfaces (whitespace strings, `"<" + text + ">"`, filler words in random case with random padding). Check that `check_one_variable` raises `PlanRefused` and that `cmd_controlled` returns non-zero without calling the recorders (Property 1a).
- Generate run sets and a valid ledger listing a random non-empty subset. Check that `previous_real_run` never returns a listed basename. Generate random bytes or JSON values that are not valid ledgers and check that `PlanRefused` is raised (Property 1b).
- Generate a non-empty subset of `Hardware` fields to leave at the real default, with the rest faked. Check that construction raises `RealHardwareInTests` (Property 1c).
- Generate the preservation inputs from Test Cases 1, 2 and 4 above and check equality with the reference (Property 2).

### Integration Tests

- Run the full fake-hardware controlled run in `tmp_path` with a ledger that lists an unrelated name. Check that the result and manifests match the existing `test_controlled_run_signal_observed`.
- Quarantine the B run from a completed fake controlled run, then call `build_plan` again on the same root. Check that `previous_run` is not that directory, and that a malformed ledger makes `build_plan` raise `PlanRefused` before `run_controlled` is reached.
- Call `C.run_controlled(plan)` without `hw` under pytest. Check that it raises `RealHardwareInTests` and that no run directory is created under the `tmp_path` root.
- Run the whole existing suite: `uv run pytest`. Expect 259 existing tests passing plus the new ones.
