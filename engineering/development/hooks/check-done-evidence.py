#!/usr/bin/env python3
"""Refuse a done report that claims a merge without the merge's evidence.

A Stop and SubagentStop hook. Every agent's `## Done when` says implementation
work is done when it is on main, and that a done report carries the evidence:
the pull request, the check results and the merge commit (#490). This hook
decides that for the `DONE` protocol block, the only report a script can read
without guessing at prose.

The final message is checked when its first line is `DONE` and its `landed:`
field claims a merge, that is, its value does not start with `none`, `no` or
`auto-merge`. Such a report must carry:

1. a pull request reference anywhere in the block (`owner/repo#N`, `#N`, or a
   `/pull/N` URL);
2. a `checks:` field whose value is not empty and does not start with `none`;
3. a commit SHA, seven to forty hex digits, in the `landed:` field.

A missing item blocks the stop and names what is missing, so the agent adds
the evidence or reports what it does not have. When the stop is already being
retried because of a stop hook (`stop_hook_active`), the hook allows it: it
blocks once and never loops.

The final message comes from `last_assistant_message` in the hook input, or
else from the last assistant text in the transcript (`agent_transcript_path`
for a subagent, `transcript_path` otherwise).

Usage (Claude Code passes the event on stdin):
    python3 check-done-evidence.py < EVENT.json

Exit status: always 0, with a JSON decision on stdout (empty object to allow).
When the event or the transcript cannot be read, the hook allows the stop and
prints the reason to stderr. Standard library only.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

FIELD = re.compile(r"^([a-z][a-z-]*):[ \t]?(.*)$")
NO_MERGE = re.compile(r"^(none|no\b|auto-merge)", re.IGNORECASE)
PULL_REQUEST = re.compile(r"/pull/\d+|(?:[\w.-]+/[\w.-]+)?#\d+")
SHA = re.compile(r"\b[0-9a-f]{7,40}\b")


def assistant_text(line: str) -> str | None:
    """The text of one transcript line when the assistant wrote it, otherwise None."""
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    message = record.get("message") or {}
    if not isinstance(message, dict):
        return None
    if record.get("type") != "assistant" and message.get("role") != "assistant":
        return None
    content = message.get("content", "")
    if isinstance(content, str):
        return content or None
    if not isinstance(content, list):
        return None
    text = "\n".join(part.get("text", "") for part in content
                     if isinstance(part, dict) and part.get("type") == "text")
    return text or None


def final_message(event: dict) -> str:
    if isinstance(event.get("last_assistant_message"), str):
        return event["last_assistant_message"]
    path = event.get("agent_transcript_path") or event.get("transcript_path")
    if not path or not Path(path).is_file():
        return ""
    last = ""
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            text = assistant_text(line)
            if text:
                last = text
    return last


def fields(lines: list[str]) -> dict[str, str]:
    """Each `name: value` field of the block, with continuation lines joined to it."""
    found: dict[str, str] = {}
    current = None
    for line in lines:
        match = FIELD.match(line)
        if match:
            current = match.group(1)
            found[current] = match.group(2).strip()
        elif current:
            found[current] = f"{found[current]} {line.strip()}".strip()
    return found


def missing(message: str) -> list[str]:
    lines = message.strip().splitlines()
    if not lines or lines[0].strip() != "DONE":
        return []
    block = fields(lines[1:])
    landed = block.get("landed", "")
    if not landed or NO_MERGE.match(landed):
        return []
    gaps = []
    if not PULL_REQUEST.search(message):
        gaps.append("the pull request (owner/repo#N, #N or its URL)")
    checks = block.get("checks", "")
    if not checks or NO_MERGE.match(checks):
        gaps.append("a `checks:` field with the required checks on the merged head and their result")
    if not SHA.search(landed):
        gaps.append("the merge commit's SHA in `landed:`")
    return gaps


def evaluate(event: dict) -> dict:
    if event.get("stop_hook_active"):
        return {}
    gaps = missing(final_message(event))
    if not gaps:
        return {}
    return {"decision": "block", "reason": (
        "[done-evidence] this DONE claims a merge in `landed:` without its evidence: missing "
        + "; ".join(gaps)
        + ". Add it from the forge, or report under `landed:` what did not land. "
        "Definition of done in every agent's `## Done when` (ahrenatechnology/ahrena-framework#490).")}


def main() -> int:
    try:
        event = json.load(sys.stdin)
        result = evaluate(event if isinstance(event, dict) else {})
    except (OSError, ValueError, TypeError) as error:
        print(f"[done-evidence] could not read the stop event: {type(error).__name__}", file=sys.stderr)
        result = {}
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
