#!/usr/bin/env python3
"""Refuse a coordinator handing its own work to another instance of itself.

A PreToolUse hook. It reads the tool call Claude Code is about to make and
denies it when the agent it would start has the caller's own role:

1. Athena, through the Agent tool, in any mode.
2. Athena, through any other way of starting an agent (`start_session`,
   `delegate_task` with `agentSelection`, `ahrena_thread_launch`,
   `create_threads`), unless the caller is Athena in round mode and the
   child is briefed in issue mode on one named issue.
3. Themis, through any way of starting an agent. No exception.

The caller's role comes from, in order: `agent_type` in the hook input (a
native subagent, or a session started with `--agent`); the command that opened
the session, read from the first command in the transcript (`/issue-tl` and
`/round-tl` make the session Athena, `/round-tl` in round mode; `/round-pm`
and `/round-close` make it Themis); the `AHRENA_ACTIVE_ROLE` environment
variable, for a host that binds a role without a command. When none of the
three names a role, the hook allows the call: it cannot know whose work it is.
That gap, an Athena started through `delegate_task` by a host that exports no
role, is closed on the server side in ahrenatechnology/ahrena-code#746.

Whether the child's issue is in the Round issue's Activities table, with no
child holding it yet, is decided before the call by step 17 of Athena and
`check-dispatch.py`; this hook checks only the call's shape.

Usage (Claude Code passes the event on stdin):
    python3 check-self-delegation.py < EVENT.json

Exit status: 0 with a JSON decision on stdout (empty object to allow), 2 when
the event cannot be read. Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

GUARDED = {"athena", "themis"}
COMMAND_ROLES = {
    "issue-tl": ("athena", False),
    "round-tl": ("athena", True),
    "round-pm": ("themis", False),
    "round-close": ("themis", False),
}
COMMAND_TAG = re.compile(r"<command-name>/?(?:[\w-]+:)?([\w-]+)</command-name>")
ISSUE_MODE = re.compile(r"\bmode:\s*`?issue\b", re.IGNORECASE)
ROUND_MODE = re.compile(r"\bmode:\s*`?round\b|/round-tl\b", re.IGNORECASE)
ISSUE_REFERENCE = re.compile(
    r"github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|([\w.-]+/[\w.-]+)#(\d+)|(?<![\w/&])#(\d+)")
# A brief states the pull request already open; its number is not a second issue.
PULL_REQUEST_REFERENCE = re.compile(r"\b(?:PR|pull request)\s*:?\s*(?:[\w.-]+/[\w.-]+)?#\d+", re.IGNORECASE)
LAUNCH_TOOLS = ("__delegate_task", "__ahrena_thread_launch", "__create_threads", "__start_session")


def short(role: str) -> str:
    return role.rsplit(":", 1)[-1].strip().lower()


def user_texts(line: str) -> list[str]:
    """The texts of one transcript line when a user wrote it, otherwise none."""
    try:
        record = json.loads(line)
    except ValueError:
        return []
    message = record.get("message") or {}
    if record.get("type") != "user" and message.get("role") != "user":
        return []
    content = message.get("content", "")
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        return []
    return [part.get("text", "") for part in content
            if isinstance(part, dict) and part.get("type") == "text"]


def opening_command(transcript_path: str | None) -> str | None:
    """The first slash command a person ran in this session, or None."""
    if not transcript_path or not Path(transcript_path).is_file():
        return None
    with Path(transcript_path).open(encoding="utf-8") as stream:
        for line in stream:
            found = COMMAND_TAG.search("\n".join(user_texts(line)))
            if found:
                return found.group(1)
    return None


def caller(event: dict) -> tuple[str | None, bool]:
    """The caller's role and whether it runs in round mode."""
    if event.get("agent_type"):
        return short(event["agent_type"]), False
    command = opening_command(event.get("transcript_path"))
    if command in COMMAND_ROLES:
        return COMMAND_ROLES[command]
    bound = os.environ.get("AHRENA_ACTIVE_ROLE", "").strip()
    if bound:
        return short(bound), os.environ.get("AHRENA_ROLE_MODE", "").strip().lower() == "round"
    return None, False


def selected_roles(value: object) -> list[str]:
    """Every `agentSelection.id` anywhere in a tool input."""
    found = []
    if isinstance(value, dict):
        selection = value.get("agentSelection")
        if isinstance(selection, dict) and selection.get("id"):
            found.append(short(str(selection["id"])))
        for item in value.values():
            found.extend(selected_roles(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(selected_roles(item))
    return found


def brief_of(args: dict) -> str:
    return " ".join(str(args.get(key, "")) for key in ("prompt", "task", "message", "brief", "title"))


def named_issues(brief: str) -> set[tuple[str, str]]:
    """The distinct issues a brief names; a bare `#N` is the same issue as `owner/name#N`."""
    qualified, bare = set(), set()
    for found in ISSUE_REFERENCE.finditer(PULL_REQUEST_REFERENCE.sub(" ", brief)):
        url_repo, url_number, repo, number, bare_number = found.groups()
        if bare_number:
            bare.add(bare_number)
        else:
            qualified.add(((url_repo or repo).lower(), url_number or number))
    numbered = {number for _, number in qualified}
    return qualified | {("", number) for number in bare - numbered}


def targets(name: str, args: dict) -> list[str]:
    if name in ("Agent", "Task"):
        return [short(str(args.get("subagent_type", "")))]
    roles = selected_roles(args)
    if name.endswith("__start_session"):
        text = brief_of(args).lower()
        roles += [role for role in GUARDED if re.search(rf"\b{role}\b", text)]
    return roles


def deny(reason: str) -> dict:
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}


def evaluate(event: dict) -> dict:
    name = str(event.get("tool_name", ""))
    if name not in ("Agent", "Task") and not name.endswith(LAUNCH_TOOLS):
        return {}
    role, round_mode = caller(event)
    if role not in GUARDED:
        return {}
    args = event.get("tool_input") or {}
    if role not in targets(name, args):
        return {}
    work = f"{role}'s own work"
    if role == "themis":
        return deny(f"[self-delegation] Themis never starts another Themis: do {work} in this session.")
    if name in ("Agent", "Task"):
        return deny(f"[self-delegation] Athena never starts another Athena through the Agent tool: do {work} in this session.")
    brief = brief_of(args)
    if round_mode and ISSUE_MODE.search(brief) and len(named_issues(brief)) == 1 and not ROUND_MODE.search(brief):
        return {}
    if round_mode:
        return deny("[self-delegation] a round-mode Athena starts an Athena only in issue mode, on one named "
                    "issue of the Round's Activities table: brief it with `mode: issue` and the issue, "
                    "and never hand it the round.")
    return deny(f"[self-delegation] Athena outside round mode never starts another Athena: do {work} in this session.")


def main() -> int:
    try:
        event = json.load(sys.stdin)
        result = evaluate(event if isinstance(event, dict) else {})
    except (OSError, ValueError, TypeError) as error:
        print(f"[self-delegation] could not read the tool call: {type(error).__name__}", file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
