"""guard-playback (PreToolUse, matcher shell): block commands that can play audio or start a capture.

Purpose: enforce "the agent never plays audio" and "nothing runs during a capture".
Usage: Kiro runs `python3 scripts/hooks/guard_playback.py` with the tool call as JSON on stdin.
Exit 2 (reason on stderr) blocks the call; exit 0 allows it.
Blocks:
  - any shell call while runs/.capture_lock exists;
  - `scripts/loopback.py calibrate`, `wiener-run`, `confirmatory-run` or `demo` (any flags,
    including --dry-run, any launcher);
  - a standalone --i-am-hands-off argument;
  - afplay or osascript at command position (after wrappers such as sudo, env, uv run, xargs, bash -c).
Patterns are anchored to command position, so `grep afplay src/` and reading files pass.
Limits: it parses the command text only. A script that plays audio internally is not seen.
Side effects: none (reads the lock file only).
"""
from __future__ import annotations

import os
import re
import shlex
import sys

from hooklib import lock_path, project_root, read_payload, tool_input

BLOCKED_SUBCOMMANDS = ("calibrate", "wiener-run", "confirmatory-run", "demo")
BLOCKED_PROGRAMS = ("afplay", "osascript")
HANDS_OFF = "--i-am-hands-off"

WRAPPERS = {
    "sudo", "env", "command", "exec", "nohup", "time", "nice", "builtin", "caffeinate",
    "xargs", "timeout", "stdbuf", "do", "then", "else", "!",
}
WRAPPER_OPTIONS_WITH_VALUE = {"-n", "-I", "-P", "-L", "-d", "-E", "-s", "-u", "-C", "-k"}
UV_OPTIONS_WITH_VALUE = {
    "--with", "--project", "-p", "--python", "--directory", "--env-file", "--extra",
    "--group", "--package", "-w", "--with-requirements", "--with-editable", "--index",
}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
# Programs that only read or print. A --i-am-hands-off argument to these is not a launch.
READ_ONLY = {
    "grep", "egrep", "fgrep", "rg", "ag", "cat", "head", "tail", "less", "more", "sed", "awk",
    "echo", "printf", "git", "ls", "wc", "diff", "find", "man", "which", "type", "file", "stat",
}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
DOLLAR_PAREN = re.compile(r"\$\(([^()]*)\)")
BACKTICK = re.compile(r"`([^`]*)`")
MAX_DEPTH = 4


def base(word: str) -> str:
    return os.path.basename(word)


def split_segments(command: str) -> list:
    """Split on unquoted ; & | newline ( ) ` { }. Quotes and backslash escapes keep text together."""
    segments, current, quote, i = [], [], None, 0
    while i < len(command):
        c = command[i]
        if quote:
            current.append(c)
            if c == "\\" and quote == '"' and i + 1 < len(command):
                current.append(command[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
        elif c == "\\" and i + 1 < len(command):
            current.append(c)
            current.append(command[i + 1])
            i += 2
            continue
        elif c in "'\"":
            quote = c
            current.append(c)
        elif c in ";&|\n()`{}":
            segments.append("".join(current))
            current = []
        else:
            current.append(c)
        i += 1
    segments.append("".join(current))
    return [s for s in segments if s.strip()]


def tokenize(segment: str) -> list:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def skip_options(tokens: list, i: int, with_value: set) -> int:
    while i < len(tokens) and tokens[i].startswith("-") and tokens[i] != "--":
        i += 2 if tokens[i] in with_value else 1
    return i


def strip_launchers(tokens: list, depth: int):
    """Drop env assignments and wrappers. Return (reason, remaining tokens)."""
    i = 0
    while i < len(tokens):
        word = tokens[i]
        name = base(word)
        if ASSIGNMENT.match(word):
            i += 1
        elif name in WRAPPERS:
            i = skip_options(tokens, i + 1, WRAPPER_OPTIONS_WITH_VALUE)
            if name == "timeout" and i < len(tokens) and re.match(r"^[0-9.]+[smhd]?$", tokens[i]):
                i += 1
        elif name == "uv" and i + 1 < len(tokens) and tokens[i + 1] == "run":
            i = skip_options(tokens, i + 2, UV_OPTIONS_WITH_VALUE)
        elif name == "uvx":
            i = skip_options(tokens, i + 1, UV_OPTIONS_WITH_VALUE)
        elif name in SHELLS or name == "eval":
            inner = shell_string(tokens, i, name)
            if inner is None:
                break
            return check_command(inner, depth + 1), []
        else:
            break
    return None, tokens[i:]


def shell_string(tokens: list, i: int, name: str):
    """The command string given to `bash -c ...` or `eval ...`, if any."""
    if name == "eval":
        return " ".join(tokens[i + 1:]) or None
    for j in range(i + 1, len(tokens) - 1):
        if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", tokens[j]):
            return tokens[j + 1]
    return None


def check_tokens(tokens: list, depth: int):
    reason, rest = strip_launchers(tokens, depth)
    if reason or not rest:
        return reason
    head = base(rest[0])

    if head in BLOCKED_PROGRAMS:
        return f"`{head}` can play audio or script the machine."

    is_python = re.match(r"^python[0-9.]*$", head) is not None
    if is_python or head == "loopback.py":
        args = rest[1:] if is_python else rest
        for j, arg in enumerate(args):
            if base(arg) == "loopback.py":
                for later in args[j + 1:]:
                    if later in BLOCKED_SUBCOMMANDS:
                        return f"`loopback.py {later}` plays audio and drives the sensor."

    if head not in READ_ONLY:
        for arg in rest[1:]:
            if arg == HANDS_OFF or arg.startswith(HANDS_OFF + "="):
                return f"the {HANDS_OFF} flag is only for the user."

    if head == "find":
        for j, arg in enumerate(rest):
            if arg in ("-exec", "-execdir", "-ok", "-okdir"):
                inner = check_tokens(rest[j + 1:], depth + 1)
                if inner:
                    return inner
    return None


def check_command(command: str, depth: int = 0):
    """Return a reason string when the command must be blocked, else None."""
    if depth > MAX_DEPTH or not command.strip():
        return None
    for pattern in (DOLLAR_PAREN, BACKTICK):
        for match in pattern.finditer(command):
            reason = check_command(match.group(1), depth + 1)
            if reason:
                return reason
    for segment in split_segments(command):
        reason = check_tokens(tokenize(segment), depth)
        if reason:
            return reason
    return None


def main() -> int:
    root = project_root()
    if lock_path(root).exists():
        sys.stderr.write(
            "BLOCKED by guard-playback: runs/.capture_lock exists, so a capture is running "
            "and no shell command may run (CPU load and fan noise disturb the sensor). "
            "The user removes it with: rm runs/.capture_lock\n"
        )
        return 2
    try:
        command = tool_input(read_payload()).get("command")
        reason = check_command(command) if isinstance(command, str) else None
    except Exception:
        return 0
    if reason:
        sys.stderr.write(
            f"BLOCKED by guard-playback: {reason} The agent never runs this. "
            "Ask the user to run it in their own terminal. "
            "For a deliberate exception, the user disables the guard-playback hook.\n"
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
