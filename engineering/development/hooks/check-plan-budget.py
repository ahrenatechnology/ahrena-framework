#!/usr/bin/env python3
"""Stop a builder agent at its plan's time budget.

A PreToolUse hook on every tool. It keeps one clock per builder invocation,
started at the builder's first tool call, and once the budget has passed it
refuses the builder's next write, telling it to commit and push what is done,
then stop and return `NEEDS_APPROVAL` with a split of what remains into plans
of under 30 minutes each, or `BLOCKED` when only the person can clear the
cause, naming in either what is done, what remains and why it overran. What
is done can still be kept: `git add`, `git commit`, `git push` and read-only
commands go through.

1. A builder is a subagent whose `agent_type` ends in one of BUILDERS. Claude
   Code passes `agent_type` and `agent_id` in a subagent's hook input; a call
   with no `agent_id` is the main session, and is never timed.
2. A write is Edit, Write, MultiEdit, NotebookEdit, or a Bash command with any
   part that is not read-only, a `git add`, a `git commit` or a `git push`.
3. The budget is AHRENA_PLAN_BUDGET_MINUTES, else 30 minutes.

State, per machine: one file per `agent_id` in $AHRENA_PLAN_BUDGET_DIR, else
<config>/state/plan-budget/, <config> being $CLAUDE_CONFIG_DIR or ~/.claude.
A hook that cannot read its input or its state lets the call through.

Usage (Claude Code passes the event on stdin):
    python3 check-plan-budget.py < EVENT.json

Exit status: 0 with a JSON decision on stdout (empty object to allow).
Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

BUILDERS = ("apollo", "iris", "daedalus", "chronos", "clio", "mnemosyne", "helios")
DEFAULT_MINUTES = 30.0
STALE_SECONDS = 2 * 24 * 3600
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
READ_COMMANDS = {
    "ls", "cat", "head", "tail", "grep", "egrep", "fgrep", "rg", "wc", "pwd", "echo", "printf",
    "which", "file", "stat", "du", "df", "tree", "diff", "cmp", "sort", "uniq", "cut", "tr",
    "jq", "true", "test", "[", "date", "basename", "dirname", "realpath", "readlink", "cd", "awk",
}
READ_GIT = {
    "status", "log", "diff", "show", "rev-parse", "rev-list", "ls-files", "ls-tree", "cat-file",
    "blame", "grep", "describe", "merge-base", "shortlog", "fetch", "branch",
}
KEEP_GIT = {"add", "commit", "push"}
READ_GH = {"view", "list", "status", "diff", "checks"}
UNSAFE_FLAGS = {
    "find": {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls"},
    "sed": {"-i", "--in-place"},
    "branch": {"-d", "-D", "-m", "-M", "-c", "-C", "-f", "--delete", "--move", "--copy", "--force"},
}
SEPARATORS = {";", "&&", "||", "|", "&", "\n", "(", ")", "|&", ";;"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1")
ASSIGNMENT = re.compile(r"^\w+=")


def state_root(env: Mapping[str, str]) -> Path:
    if env.get("AHRENA_PLAN_BUDGET_DIR"):
        return Path(env["AHRENA_PLAN_BUDGET_DIR"])
    config = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return config / "state" / "plan-budget"


def budget_seconds(env: Mapping[str, str]) -> float:
    try:
        minutes = float(env.get("AHRENA_PLAN_BUDGET_MINUTES", ""))
    except ValueError:
        return DEFAULT_MINUTES * 60
    return minutes * 60 if minutes > 0 else DEFAULT_MINUTES * 60


def is_builder(agent_type: str) -> bool:
    return agent_type.rsplit(":", 1)[-1].strip().lower() in BUILDERS


def without_heredocs(command: str) -> str:
    """The command with each here-document's body cut out, its marker kept."""
    found = HEREDOC.search(command)
    while found:
        end = re.compile(rf"\n[ \t]*{re.escape(found.group(2))}[ \t]*(?=\n|$)").search(command, found.end())
        body_end = end.end() if end else len(command)
        command = command[:found.end()] + command[body_end:]
        found = HEREDOC.search(command, found.end())
    return command


def segments(command: str) -> list[list[str]]:
    """The simple commands of a shell line, split on its operators and newlines."""
    lexer = shlex.shlex(without_heredocs(command), posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    found: list[list[str]] = [[]]
    for token in lexer:
        if token in SEPARATORS:
            found.append([])
        else:
            found[-1].append(token)
    return [words for words in found if words]


def git_subcommand(words: list[str]) -> str:
    rest = iter(words[1:])
    for word in rest:
        if word in GIT_VALUE_OPTIONS:
            next(rest, None)
        elif not word.startswith("-"):
            return word
    return ""


def redirects_to_file(words: list[str]) -> bool:
    for index, word in enumerate(words):
        target = words[index + 1] if index + 1 < len(words) else ""
        if word in REDIRECTS and target != "/dev/null":
            return True
    return False


def keeps_or_reads(words: list[str]) -> bool:
    """Whether one simple command only reads, or keeps what is done in git."""
    while words and (ASSIGNMENT.match(words[0]) or words[0] in ("time", "command")):
        words = words[1:]
    if not words or redirects_to_file(words):
        return not words
    name = Path(words[0]).name
    if name == "git":
        sub = git_subcommand(words)
        flags = set(words[words.index(sub) + 1:]) if sub else set()
        return sub in READ_GIT | KEEP_GIT and not UNSAFE_FLAGS.get(sub, set()) & flags
    if any("$(" in word or "`" in word for word in words):
        return False
    if name == "gh":
        return len(words) > 2 and words[2] in READ_GH
    return name in READ_COMMANDS and not UNSAFE_FLAGS.get(name, set()) & set(words)


# Any: the tool input is decoded JSON from the harness.
def is_write(tool: str, tool_input: dict[str, Any]) -> bool:
    if tool in WRITE_TOOLS:
        return True
    if tool != "Bash":
        return False
    try:
        return not all(keeps_or_reads(words) for words in segments(str(tool_input.get("command", ""))))
    except ValueError:
        return False


def prune(root: Path, now: float) -> None:
    for state in root.glob("*.json"):
        if now - state.stat().st_mtime > STALE_SECONDS:
            state.unlink(missing_ok=True)


def started_at(root: Path, agent_id: str, now: float) -> float | None:
    """When this invocation's clock started, starting it now on its first call."""
    path = root / (re.sub(r"[^\w.-]", "_", agent_id) + ".json")
    if path.exists():
        started = json.loads(path.read_text(encoding="utf-8")).get("started")
        return float(started) if isinstance(started, (int, float)) else None
    root.mkdir(parents=True, exist_ok=True)
    prune(root, now)
    path.write_text(json.dumps({"started": now}), encoding="utf-8")
    return now


def refusal(minutes: float, budget: float) -> dict[str, Any]:  # Any: the hook's JSON reply
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"[plan-budget] This plan has run {minutes:.0f} minutes, past its {budget:.0f}-minute "
            "budget, so no more writes. Commit and push what is done, then stop. Return "
            "NEEDS_APPROVAL with a split of what remains into plans of under 30 minutes each, or "
            "BLOCKED when only the person can clear the cause. In either, name what is done, what "
            "remains, and why it overran: plan bigger than it looked, slow test, or missing input. "
            "The coordinator decides; do not continue this plan."),
    }}


# Any: the hook event and reply are decoded JSON for the harness.
def evaluate(event: dict[str, Any], env: Mapping[str, str], root: Path, now: float) -> dict[str, Any]:
    agent_id = str(event.get("agent_id") or "")
    if not agent_id or not is_builder(str(event.get("agent_type") or "")):
        return {}
    try:
        started = started_at(root, agent_id, now)
    except (OSError, ValueError, TypeError, AttributeError):
        return {}
    budget = budget_seconds(env)
    if started is None or now - started < budget:
        return {}
    if not is_write(str(event.get("tool_name", "")), event.get("tool_input") or {}):
        return {}
    return refusal((now - started) / 60, budget / 60)


def main() -> int:
    try:
        event = json.load(sys.stdin)
        result = evaluate(event if isinstance(event, dict) else {}, os.environ, state_root(os.environ), time.time())
    except (OSError, ValueError, TypeError, AttributeError) as error:
        print(f"[plan-budget] could not read the tool call, letting it through: {type(error).__name__}",
              file=sys.stderr)
        result = {}
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
