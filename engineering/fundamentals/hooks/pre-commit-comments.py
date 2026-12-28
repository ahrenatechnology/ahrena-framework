#!/usr/bin/env python3
"""The builders' pre-commit gate for comments: comment-pointers and comment-ratio.

A Claude Code PreToolUse hook on Bash. When the command is a `git commit`, it
runs the two detectors that decide comment hygiene over what that commit
records, from the directory the commit runs in:

    check-comments.py      rules/comment-pointers.md condition 1
    check-comment-ratio.py rules/comment-ratio.md condition CLN-9

The scope is the staged diff, `--changed --cached`, or with `-a`/`--all` the
working tree against HEAD, `--changed HEAD`, since that commit also takes every
tracked change. Either detector exiting 1 refuses the commit, exit 2, with the
detector's output on stderr, so the builder fixes the comment before the commit
exists and no reviewer spends a round on it. A detector that cannot decide
(exit 2, an unresolvable diff, a missing interpreter) lets the commit through
and says so: the gate in CI runs the same detectors, and a hook that blocks on
its own failure blocks work it has no finding against.

Any other tool, or a Bash command with no `git commit`, passes untouched.

Usage, as the plugin's hooks.json wires it:
    python3 "${CLAUDE_PLUGIN_ROOT}/hooks/pre-commit-comments.py" < event.json
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DETECTORS = ("check-comments.py", "check-comment-ratio.py")
COMMIT = re.compile(r"(?:^|[;&|(]\s*|\s)git(?:\s+-C\s+(\S+)|\s+-c\s+\S+)*\s+commit\b")
ALL_FLAGS = re.compile(r"\s(-[a-zA-Z]*a[a-zA-Z]*|--all)(?=\s|$)")


def commit_target(command: str, cwd: str) -> tuple[Path, str] | None:
    """Where the commit runs and the diff spec it records, or None when there is no commit."""
    match = COMMIT.search(command)
    if match is None:
        return None
    where = Path(cwd)
    if match.group(1):
        try:
            where = where / shlex.split(match.group(1))[0]
        except ValueError:
            where = where / match.group(1)
    tail = command[match.end():].split("&&")[0].split(";")[0]
    spec = "HEAD" if ALL_FLAGS.search(" " + tail) else "--cached"
    return where, spec


def run(where: Path, spec: str) -> tuple[list[str], list[str]]:
    """The refusals and the notes the detectors left on this commit."""
    refusals: list[str] = []
    notes: list[str] = []
    for name in DETECTORS:
        try:
            done = subprocess.run(
                [sys.executable, str(HERE / name), "--changed", spec],
                cwd=where, capture_output=True, text=True, timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            notes.append(f"{name} did not run ({type(exc).__name__})")
            continue
        output = (done.stdout + done.stderr).strip()
        if done.returncode == 1:
            refusals.append(f"{name}:\n{output}")
        elif done.returncode != 0:
            notes.append(f"{name} could not decide (exit {done.returncode}), the commit goes on")
    return refusals, notes


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if event.get("tool_name") != "Bash":
        return 0
    command = str((event.get("tool_input") or {}).get("command", ""))
    target = commit_target(command, str(event.get("cwd") or Path.cwd()))
    if target is None:
        return 0
    refusals, notes = run(*target)
    for note in notes:
        print(note, file=sys.stderr)
    if not refusals:
        return 0
    print("The commit is refused: the comment gate found what it decides.", file=sys.stderr)
    for refusal in refusals:
        print(refusal, file=sys.stderr)
    print("Fix the comments, stage the change and commit again.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
