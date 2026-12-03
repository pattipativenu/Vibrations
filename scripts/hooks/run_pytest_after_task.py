"""test-after-task (PostTaskExec): run the test suite after a spec task and record the result.

Purpose: enforce "commit only when pytest exits 0" after every spec task.
Usage: Kiro runs `python3 scripts/hooks/run_pytest_after_task.py` (hook timeout 600 s).
Runs `uv run pytest -q` in the project root, writes runs/audit/pytest_last.json
(ts, exit_code, passed, failed, errors, skipped, timed_out, summary_line) and prints one line.
Exit 0 silently, without running anything, while runs/.capture_lock exists.
Test hooks: HOOK_PYTEST_CMD replaces the command, HOOK_PYTEST_TIMEOUT sets seconds (default 570).
Side effects: the pytest run itself, and the JSON file under runs/audit/.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time

from hooklib import lock_path, project_root, read_payload, utc_stamp

DEFAULT_CMD = ["uv", "run", "pytest", "-q"]
DEFAULT_TIMEOUT = 570.0
COUNT = re.compile(r"(\d+) (passed|failed|errors?|skipped)")


def parse_counts(output: str) -> dict:
    """Counts from the last pytest summary line (a line with 'in <n>s')."""
    lines = [line for line in output.splitlines() if line.strip()]
    summary = next((l for l in reversed(lines) if re.search(r" in [0-9.]+s", l)), lines[-1] if lines else "")
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    for number, word in COUNT.findall(summary):
        counts["errors" if word.startswith("error") else word] = int(number)
    counts["summary_line"] = summary.strip("= ").strip()
    return counts


def run(cmd: list, cwd, timeout: float):
    """Return (exit_code or None, output, timed_out, error text)."""
    try:
        proc = subprocess.Popen(
            cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, start_new_session=True,
        )
    except OSError as exc:
        return None, "", False, str(exc)
    try:
        out, _ = proc.communicate(timeout=timeout)
        return proc.returncode, out or "", False, ""
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        out, _ = proc.communicate()
        return None, out or "", True, ""


def main() -> int:
    root = project_root()
    if lock_path(root).exists():
        return 0
    read_payload()
    cmd = shlex.split(os.environ["HOOK_PYTEST_CMD"]) if os.environ.get("HOOK_PYTEST_CMD") else DEFAULT_CMD
    try:
        timeout = float(os.environ.get("HOOK_PYTEST_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    started = time.time()
    code, output, timed_out, error = run(cmd, root, timeout)
    result = {"ts": utc_stamp(), "command": cmd, "exit_code": code, "timed_out": timed_out,
              "duration_s": round(time.time() - started, 2)}
    result.update(parse_counts(output))
    if error:
        result["error"] = error
    try:
        out_path = root / "runs" / "audit" / "pytest_last.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass
    counts = (f"{result['passed']} passed, {result['failed']} failed, "
              f"{result['errors']} errors, {result['skipped']} skipped")
    if timed_out:
        line = f"pytest TIMEOUT after {timeout:g}s, no exit code. Do not commit."
    elif code is None:
        line = f"pytest could not run: {error}. Do not commit."
    elif code == 0:
        line = f"pytest exit 0: {counts}"
    else:
        line = f"pytest FAILED (exit {code}): {counts}. Do not commit."
    sys.stdout.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
