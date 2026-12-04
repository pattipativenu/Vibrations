# Kiro features used: evidence table

Every row cites a file, commit or log line in this repository. `runs/` is git-ignored, so the two audit
logs (`runs/audit/commands.jsonl`, `runs/audit/prompts.jsonl`) exist only in the local working copy.
A feature is credited only for what the repo shows it did. Times are IST (+05:30), 2026-12-03.

## Specs (`.kiro/specs/`)

| Spec | What the repo shows | Concrete example |
|---|---|---|
| `phase0-feasibility` | requirements, design and tasks; implemented first | Probe and tone-sweep work recorded in `docs/phase0/` |
| `loopback-pipeline` | requirements, design and tasks; commits named by task (for example `7d08ac3` "loopback task 4: scoring and signal rules") | The signal rules (a)(b)(c) of Req 11.5 are reused unchanged as the verdict rule of later runs |
| `probe-experiments` | requirements only (a draft) | `.kiro/specs/probe-experiments/requirements.md` |
| `controlled-playback-guard-fix` | a bugfix spec: `bugfix.md`, design, tasks | `.kiro/specs/controlled-playback-guard-fix/bugfix.md` |
| `wiener-inverse-run` | 10 requirements plus Amendment 10A; design decisions D1-D10 and D10A with 15 correctness properties; tasks 1-10; 22 commits touch the spec, most named "task N" (`483a504` task 1 to `6858f50` task 10) | Req 10.4 (held-out content words must share nothing with each other or with A/B) became `check_no_overlap` in `src/vibrations/confirmatory.py`, the tests `test_all_pairwise_overlaps_empty` and `test_check_no_overlap_refuses_planted_overlap`, and the `overlap` field of the real preregistration, whose five pairs are all empty |

How the spec drove the work: requirements and design were committed before code (`b2d88db` approved
design, `bd06ee2` Amendment 10A text alone), and tasks were ticked only after a full-suite pass
(task 10.5 records "exit 0, 688 passed, 0 skipped").

## Steering (`.kiro/steering/`)

| File | Added | What the repo shows | Concrete example |
|---|---|---|---|
| `product.md` | `ac540b7` | Project scope and honesty rules ("Compare against silent controls before claiming signal") | Every session includes two silent captures; both confirmatory silent runs transcribed empty |
| `tech.md` | `ac540b7`, edited 3 times since | Fixed constants and the Whisper command line | It states the flags `--vad -vm <vad> -bs 5 -bo 5 -l en -nt -f <wav>`; `src/vibrations/transcribe.py` line 56 builds exactly those flags, with no prompt flag |
| `structure.md` | `ac540b7`, edited in `a3fbb56` | Module layout | `a3fbb56` (task 7.1) added the module list for `wiener`, `calibration`, `wiener_precheck`, `freeze` and `wiener_run`, with the rule not to edit the three precheck-hashed files |
| `safety-rules.md` | `b95eb41`, edited in `71da72e` | Always-included hard rules (no playback by the agent, capture lock, tests first, frozen files) | `71da72e` added `frozen_h_sc.npz` to the frozen-files rule in the same commit as the matching hook change |

Steering text is guidance to the agent. The repo shows the rules and code that matches them; it does not
log how the agent used them.

## Hooks (`.kiro/hooks/`, scripts in `scripts/hooks/`, documented in `docs/hooks.md`)

Installed in `b95eb41` (17:18), extended in `1fb0e3b` (guard-playback also blocks `confirmatory-run`)
and `71da72e` (guard-frozen-files also protects `frozen_h_sc.npz`). 167 hook tests in
`tests/test_hook_*.py` (12 of them check the hook files and docs) feed fake JSON on stdin; none runs a
real command. Audit counts below stop at 20:00, after both sessions; the logs keep growing.

| Hook | Trigger | What the repo shows it did | Concrete example |
|---|---|---|---|
| `audit-commands` | PostToolUse, shell (18 audit tests cover this and audit-prompts) | Logged 97 agent shell commands from 17:23:52 to 20:00 | No agent shell command is logged between 19:28:04 and 19:33:42 (calibration 19:29:09-19:31:49) or between 19:33:42 and 19:53:34 (confirmatory capture 19:34:39-19:51:29). No logged agent command ran playback: none ran `afplay`, `osascript`, a playing `loopback.py` subcommand or `--i-am-hands-off`. The logged commands that mention those words are `ps`/`grep` filters, a `git add` and commit, inline Python that reads data or edits a doc, or a doc append |
| `audit-prompts` | UserPromptSubmit | Logged 19 user prompts from 17:23:36 to 20:00 | It holds the user's pasted terminal with the exact confirmatory command lines (19:32:37: `calibrate`, `freeze`; 19:54:25: `confirmatory-run` and the lock), which `docs/loopback/runbook_20261203.md` cites |
| `guard-playback` | PreToolUse, shell | 58 tests: blocks playing commands and every shell call while `runs/.capture_lock` exists | Its test list includes `uv run python scripts/loopback.py confirmatory-run --i-am-hands-off`. The guard writes no log, so no repo file records a live block |
| `guard-frozen-files` | PreToolUse, write | 55 tests: blocks writes to `frozen_h.npz`, `frozen_h_sc.npz`, any `prereg.json`, `runs/` and the three precheck-hashed sources | Both preregistrations and all H files are unchanged: they still verify against their recorded SHA-256 after the sessions. The guard writes no log |
| `load-project-context` | SessionStart | 6 tests | No saved output; not credited beyond its tests |
| `restore-rules-after-compaction` | PostCompact | 6 tests | No saved output; not credited beyond its tests |
| `snapshot-tasks-before-compaction` | PreCompact | 5 tests | Would write `runs/audit/tasks_*.md`; none exists, so it never fired |
| `test-after-task` | PostTaskExec | 7 tests | Would write `runs/audit/pytest_last.json`; none exists, so it never fired. Full-suite runs were started by hand |

### The hooks were switched off once by accident and then restored

- Commit `37a3065` (19:01, "record enabled=true as written by the Kiro hooks panel") records the restored
  state: all eight hook files are identical to `b95eb41` except for an added `"enabled": true` and a
  removed trailing newline.
- `runs/audit/prompts.jsonl` holds the user's message at 19:00:31: "Okay, hooks are now turned on."
- `runs/audit/commands.jsonl` has no entry between 18:49:17 and 19:00:46. Prompts were still logged at
  18:55:09 and 18:56:03, so the repo does not show exactly which hooks were off or for how long.
- The disabled hook files were never committed; no repo file contains them.
