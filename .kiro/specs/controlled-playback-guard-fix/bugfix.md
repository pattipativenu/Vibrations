# Bugfix Requirements Document

## Introduction

The `controlled` subcommand of the loopback pipeline CLI plays real audio through the built-in speakers and captures the accelerometer for about 8 minutes (runs silent1, A1, A2, silent2, B). It is the decision test of the loopback-pipeline spec. On 2026-12-03 the build agent started it during a smoke test because the software-control gate (loopback-pipeline checkpoint 6.2) was already satisfied in the default cache. The resulting runs were uncontrolled (not hands-off, Do Not Disturb unconfirmed, B interrupted) and had to be moved by hand to `runs/_ACCIDENTAL_controlled_DO_NOT_USE/` so they would not be picked up as the previous real run.

This bugfix makes playback require an explicit user confirmation and a real surface description, adds a quarantine ledger so voided runs can never be the previous real run, and makes it impossible for tests to reach real hardware. The gate, the one-variable check, volume restore and the output-device checks keep working as before.

Terms used below:
- **Placeholder surface**: a `--surface` value that is empty or whitespace only, is wrapped in angle brackets (for example `<text>` from the usage text), or is a filler word such as `TODO`, `TBD`, `placeholder`, `xxx` or `...` (case-insensitive, surrounding whitespace ignored). The value `unknown` is not a placeholder; it is accepted and recorded as UNVERIFIED.
- **Quarantine ledger**: a JSON file at `runs/_quarantine.json` that lists voided run directories.
- **Real hardware**: a `Hardware` instance where any side-effecting operation (audio state, volume, playback, sensor availability, capture, sleep, model lookup) is the real default rather than an injected fake.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `scripts/loopback.py controlled` is invoked for a smoke test AND the software-control gate from checkpoint 6.2 is already satisfied in the default cache THEN the system proceeds to real playback of all runs (silent1, A1, A2, silent2, B) without the user running it, and a placeholder surface string such as `<text>` is accepted as the surface description

1.2 WHEN a real run is interrupted or quarantined THEN the system can still select it as the previous real run in the one-variable check and the previous-run lookup unless it is moved out of the runs directory by hand

1.3 WHEN tests exercise the CLI or `run_controlled` THEN the system does nothing to prevent them from reaching real hardware (for example, `run_controlled` called without an injected fake builds the real `Hardware`)

### Expected Behavior (Correct)

2.1 WHEN `scripts/loopback.py controlled` is invoked without `--i-am-hands-off`, OR with a placeholder surface THEN the system SHALL refuse before any hardware access, print the reason, exit with a non-zero status, and never call play; WHEN `--surface unknown` is passed with `--i-am-hands-off` THEN the system SHALL accept the surface and record it as UNVERIFIED

2.2 WHEN a run directory is listed on the quarantine ledger THEN the previous-run lookup and the one-variable check SHALL ignore that run and never return it as the previous real run, whatever its manifest status; WHEN the ledger file is absent THEN the system SHALL treat it as empty; WHEN the ledger file exists but cannot be read or parsed THEN the system SHALL refuse the plan rather than ignore the ledger

2.3 WHEN tests exercise the controlled run THEN they SHALL call `run_controlled` with fake hardware only, AND WHEN real hardware is instantiated while running under pytest THEN the system SHALL raise an error before any side-effecting operation can run

2.4 WHEN the agent works in this repository THEN the steering in `.kiro/steering` SHALL state that no command that can play audio is run by the agent without the user's explicit confirmation, and that smoke tests use fakes

### Unchanged Behavior (Regression Prevention)

3.1 WHEN `controlled` is confirmed with `--i-am-hands-off` and a non-placeholder surface THEN the system SHALL CONTINUE TO run the software-control gate (hash match and the three signal rules) and the one-variable check before the first call to play, and refuse with the existing messages if either fails

3.2 WHEN a controlled run exits by any path (success, sensor error, precondition failure, interrupt) THEN the system SHALL CONTINUE TO restore the output volume to its prior value, AND WHEN the output-device checks of loopback-pipeline Req 1.2 fail THEN the system SHALL CONTINUE TO abort before playback

3.3 WHEN the existing test suite is run THEN the system SHALL CONTINUE TO pass all 259 existing tests
