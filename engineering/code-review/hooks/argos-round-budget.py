#!/usr/bin/env python3
"""One review budget per change: at most MAX_ROUNDS requests for changes in a row per branch.

A caller's brief may set a lower bound with a "max_rounds: N" line; the hook keeps
the lower of the two, so a brief can tighten the budget and never widen it.

A round is a review that requests changes: a blocking finding the author has to
fix. An approving review, a delta review of the commits after an approval, a
verdict carried to a head, or a reply that is not ready spends nothing. An
approval ends the run of requests for changes, so the next one starts again at
round 1. The builder loop, Athena's review of the pull request and Argos's own
loop with Erodos all add to the one run, keyed by the head branch.

PreToolUse  (Agent -> argos): deny once MAX_ROUNDS requests for changes ran in a
            row, and tell the caller to escalate the open findings to a person;
            otherwise tell Argos which round a request for changes would be.
PostToolUse (Agent -> argos): settle from the verdict Argos returned. Each head
            the reply judged is counted once per branch. The heads its "loop:"
            line lists can only add requests for changes; the "verdict:" head
            adds one on request changes, and only an approve there ends the run.

Shipped by ahrena-engineering-code-review through hooks/hooks.json, on the Agent tool.
CLI: argos-round-budget.py status | reset <branch>. reset is a manual escape
hatch; nothing in the flow waits for it.
State, per machine: $ARGOS_ROUNDS_DIR, else <config>/state/argos-rounds/, <config>
being $CLAUDE_CONFIG_DIR or ~/.claude. A file written by the
earlier hook, which counted approvals too, has no "requests" key and starts at 0.
"""
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

ARGOS = "ahrena-engineering-code-review:argos"
MAX_ROUNDS = 3
TTL = 7 * 24 * 3600
CONFIG = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
STATE = Path(os.environ.get("ARGOS_ROUNDS_DIR") or CONFIG / "state" / "argos-rounds")
BRANCH = re.compile(r"\b(?:feat|fix|chore|docs|refactor|test|ci|perf|build|style)/\d+-[a-z0-9][a-z0-9-]*")
PR_TARGET = re.compile(r"target:\s*([\w.-]+/[\w.-]+)#(\d+)")
BASE_OF_TARGET = re.compile(r"target:\s*(\S+?)\.\.\.")
VERDICT_LINE = re.compile(r"^[ \t>*_`-]*verdict[*_`]*:[*_` \t]*"
                          r"(?:approve|comment|request[ -]changes)\b.*$", re.I | re.M)
MARKER_HEAD = re.compile(r"ahrena-review:[^\s:]+:([0-9a-f]{7,40})\b", re.I)
TARGET_HEAD = re.compile(r"^[ \t>*_`-]*target[*_`]*:.*?\bhead\s+`?([0-9a-f]{7,40})\b", re.I | re.M)
LOOP_LINE = re.compile(r"^[ \t>*_`-]*loop[*_`]*:.*$", re.I | re.M)
LOOP_HEAD = re.compile(r"\bround\s+\d+(?:\s+of\s+\d+)?\s+(full review|request(?:ed)?[ -]changes|"
                       r"comment|approved?)\s+at\s+`?([0-9a-f]{7,40})\b", re.I)
BRIEF_BOUND = re.compile(r"^[ \t]*max_rounds:[ \t]*(\d{1,3})\b", re.M)
HEADER = re.compile(r"^\[argos-round-budget\].*?\n\n", re.S)
VERDICT_KIND = re.compile(r"verdict[*_`]*:[*_` \t]*(approve|comment|request[ -]changes)", re.I)


def pr_branch(repo: str, number: str, cache: Path = STATE / "pr-heads.json") -> str | None:
    key = f"{repo}#{number}"
    try:
        heads = json.loads(cache.read_text())
    except (OSError, ValueError):
        heads = {}
    if key in heads:
        return heads[key]
    try:
        out = subprocess.run(["gh", "pr", "view", number, "-R", repo, "--json", "headRefName",
                              "-q", ".headRefName"], capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return None
    branch = out.stdout.strip() if out.returncode == 0 else ""
    if not branch:
        return None
    heads[key] = branch
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(heads))
    return branch


# Any: the tool input is decoded JSON from the harness.
def change_key(args: dict[str, Any], resolve_pr: Callable[[str, str], str | None] = pr_branch) -> str | None:
    prompt = args.get("prompt", "")
    pr = PR_TARGET.search(prompt)
    if pr:
        branch = resolve_pr(pr.group(1), pr.group(2))
        if branch:
            return branch
    bases = {b for m in BASE_OF_TARGET.finditer(prompt) for b in BRANCH.findall(m.group(1))}
    found = []
    for branch in BRANCH.findall(prompt):
        branch = branch.rstrip("-")
        if branch not in bases and branch not in found:
            found.append(branch)
    if len(found) == 1:
        return found[0]
    numbers = set(re.findall(r"\d{2,}", args.get("description", "")))
    preferred = [b for b in found if re.search(r"/(\d+)-", b).group(1) in numbers]
    return preferred[0] if len(preferred) == 1 else None


def path_for(key: str, root: Path) -> Path:
    return root / (re.sub(r"[^\w.-]", "_", key) + ".json")


# Any: the state file is decoded JSON, with mixed value types.
def load(key: str, root: Path = STATE, now: float | None = None) -> dict[str, Any]:
    now = now or time.time()
    try:
        data = json.loads(path_for(key, root).read_text())
    except (OSError, ValueError):
        return {"requests": 0, "judged": {}, "updated": now}
    if now - data.get("updated", 0) > TTL or "requests" not in data:
        return {"requests": 0, "judged": {}, "updated": now}
    data.setdefault("judged", {})
    return data


# Any: the state file is decoded JSON, with mixed value types.
def save(key: str, data: dict[str, Any], root: Path = STATE, now: float | None = None) -> None:
    data["updated"] = now or time.time()
    root.mkdir(parents=True, exist_ok=True)
    path_for(key, root).write_text(json.dumps(data))


# Any: the hook event is decoded JSON from the harness.
def is_argos(event: dict[str, Any]) -> bool:
    args = event.get("tool_input") or {}
    return event.get("tool_name") == "Agent" and args.get("subagent_type") == ARGOS


# Any: the hook event is decoded JSON from the harness.
def pre(event: dict[str, Any], root: Path = STATE,
        resolve_pr: Callable[[str, str], str | None] = pr_branch) -> dict[str, Any]:  # Any: the hook's JSON reply
    if not is_argos(event):
        return {}
    args = event["tool_input"]
    key = change_key(args, resolve_pr)
    if not key:
        return {}
    # The key may come from a PR author's branch name; only a well-formed one reaches the caller.
    label = key if BRANCH.fullmatch(key) else "this change"
    brief = HEADER.sub("", args.get("prompt", ""))
    asked = BRIEF_BOUND.search(brief)
    bound = min(MAX_ROUNDS, int(asked.group(1))) if asked and int(asked.group(1)) >= 1 else MAX_ROUNDS
    data = load(key, root)
    if data["requests"] >= bound:
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"Review loop exhausted for {label}: Argos requested changes {data['requests']} "
                f"times in a row ({bound} is the bound). Do not review again and do not ask "
                "for a reset. Escalate to a person with the open blocking findings and propose to "
                "re-slice, re-route or drop the plan (orchestrating-development step 9)."),
        }}
    nxt = data["requests"] + 1
    data.setdefault("passes", []).append({"at": int(time.time()), "round": nxt,
                                          "by": event.get("agent_type") or "main",
                                          "description": args.get("description", "")})
    save(key, data, root)
    header = (f"[argos-round-budget] Review budget for {label}: a request for changes from this pass "
              f"is round {nxt} of {bound}. Use round: {nxt} and max_rounds: {bound}; they "
              "override any round or max_rounds below. Only a request for changes spends a round; an "
              "approval, a delta review after one, a carried verdict or not ready spends none.\n\n")
    updated = dict(args)
    updated["prompt"] = header + brief
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": updated}}


def reply_text(response: object) -> str | None:
    """What Argos answered, or None while it has not. The echoed prompt is not read."""
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        if response.get("status", "completed") != "completed":
            return None
        response = response.get("content")
        if isinstance(response, str):
            return response
    if not isinstance(response, list):
        return None
    return "\n".join(str(block.get("text", "")) for block in response if isinstance(block, dict))


def kind(word: str) -> str:
    word = word.lower()
    if word.startswith("request"):
        return "request changes"
    if word.startswith("approve"):
        return "approve"
    return "comment" if word == "comment" else "review"


def reviewed_heads(text: str) -> list[tuple[str, str]] | None:
    """(head, verdict) pairs the reply holds, oldest first; None with no verdict line."""
    # The last verdict line is the reply's own; an earlier one may be quoted text.
    verdicts = list(VERDICT_LINE.finditer(text))
    if not verdicts:
        return None
    verdict = verdicts[-1]
    # Earlier rounds in the loop only add requests for changes; only the final verdict can end the run.
    heads = [(head.lower(), kind(word)) for line in LOOP_LINE.findall(text)
             for word, head in LOOP_HEAD.findall(line) if kind(word) == "request changes"]
    final = MARKER_HEAD.search(verdict.group()) or TARGET_HEAD.search(text)
    if final:
        heads.append((final.group(1).lower(), kind(VERDICT_KIND.search(verdict.group()).group(1))))
    return heads


def same_head(one: str, other: str) -> bool:
    """A short sha and the full one name the same commit."""
    return one.startswith(other) or other.startswith(one)


# Any: the state file is decoded JSON, with mixed value types.
def settle(data: dict[str, Any], heads: list[tuple[str, str]] | None) -> None:
    """Count each head judged for the first time: request changes adds a round, approve ends the run.

    Only those two verdicts mark a head as judged, so a head first seen as a full review or a
    comment is still counted when its verdict arrives.
    """
    judged = data.setdefault("judged", {})
    for head, verdict in heads or []:
        if verdict not in ("request changes", "approve"):
            continue
        if any(same_head(head, seen) for seen in judged):
            continue
        judged[head] = verdict
        if verdict == "request changes":
            data["requests"] = data.get("requests", 0) + 1
        elif verdict == "approve":
            data["requests"] = 0


# Any: the hook event is decoded JSON from the harness.
def post(event: dict[str, Any], root: Path = STATE,
         resolve_pr: Callable[[str, str], str | None] = pr_branch) -> dict[str, Any]:  # Any: the hook's JSON reply
    if not is_argos(event):
        return {}
    key = change_key(event["tool_input"], resolve_pr)
    if not key:
        return {}
    text = reply_text(event.get("tool_response"))
    if text is None:
        return {}
    data = load(key, root)
    settle(data, reviewed_heads(text))
    save(key, data, root)
    return {}


def main(argv: list[str]) -> int:
    if len(argv) > 1 and argv[1] == "status":
        for path in sorted(STATE.glob("*.json")):
            if path.name != "pr-heads.json":
                print(path.stem, json.loads(path.read_text()).get("requests", 0))
        return 0
    if len(argv) > 2 and argv[1] == "reset":
        path_for(argv[2], STATE).unlink(missing_ok=True)
        print(f"reset {argv[2]}")
        return 0
    event = json.load(sys.stdin)
    handler = post if event.get("hook_event_name") == "PostToolUse" else pre
    print(json.dumps(handler(event)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        print(f"Argos round budget could not evaluate the call: {type(error).__name__} "
              f"errno={getattr(error, 'errno', None)}", file=sys.stderr)
        print("{}")
        sys.exit(0)
