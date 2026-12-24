#!/usr/bin/env python3
"""Tests for check-self-delegation.py.

Each case writes a throwaway transcript when it needs one, runs the hook as a
subprocess with the event on stdin, and asserts on the exit code and whether
the decision denies. Every refusal is paired with the call it must let through:
the round-mode Athena briefing an issue-mode Athena, Themis starting Athena,
Athena starting a builder, and a session whose role the hook cannot know.

The cases decide #449/AC-2: a PreToolUse hook denies same-role starts, with
the round-mode exception.

Usage:
    python3 engineering/development/hooks/test-check-self-delegation.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "check-self-delegation.py"
DISPATCHES = (Path(__file__).resolve().parents[2]
              / "delivery/skills/dispatching-sessions/scripts/fixtures/dispatches.json")
ATHENA = "ahrena-engineering-development:athena"
THEMIS = "ahrena-engineering-delivery:themis"
ISSUE_BRIEF = "Take Athena's role. mode: issue. Deliver ahrenatechnology/ahrena-framework#512, land: off."


def transcript(directory: Path, command: str | None) -> str:
    path = directory / "transcript.jsonl"
    text = f"<command-name>/{command}</command-name> demo r#1" if command else "hello"
    path.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
    return str(path)


def run(event: dict, env: dict | None = None) -> tuple[int, dict, str]:
    full_env = {k: v for k, v in os.environ.items() if not k.startswith("AHRENA_")}
    full_env.update(env or {})
    done = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event),
                          capture_output=True, text=True, env=full_env)
    decision = json.loads(done.stdout) if done.returncode == 0 else {}
    return done.returncode, decision, done.stderr


def denied(decision: dict) -> bool:
    return decision.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


def delegate(role: str, task: str) -> tuple[str, dict]:
    return "mcp__ahrena-code__delegate_task", {"task": task, "title": "t", "agentSelection": {"id": role, "revision": "x"}}


def dispatched_brief() -> dict:
    """The tool input of the first dispatch the dispatch check lets through."""
    fixtures = json.loads(DISPATCHES.read_text(encoding="utf-8"))
    dispatch = next(f["dispatch"] for f in fixtures if f["verdict"] == "dispatch")
    return {"prompt": dispatch["brief"], "title": dispatch["title"], "model": dispatch["model"]}


def main() -> int:
    failures = []
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        for name in ("i", "r", "p", "n"):
            (tmp / name).mkdir()
        issue_tl = transcript(tmp / "i", "ahrena-engineering-development:issue-tl")
        round_tl = transcript(tmp / "r", "round-tl")
        round_pm = transcript(tmp / "p", "ahrena-engineering-delivery:round-pm")
        plain = transcript(tmp / "n", None)

        tool, args = delegate(ATHENA, "Athena: worktree auto-cleanup, same brief")
        thread_launch = ("mcp__ahrena-code__ahrena_thread_launch",
                         {"threads": [{"prompt": "same brief", "agentSelection": {"id": ATHENA}}]})
        cases = [
            # #449/AC-2: every same-role start below is denied, by each start path,
            # and the round-mode exception and the other roles are let through.
            # (label, event, env, expect_deny)
            ("issue-mode Athena via delegate_task", {"tool_name": tool, "tool_input": args, "transcript_path": issue_tl}, None, True),
            ("issue-mode Athena via Agent", {"tool_name": "Agent", "tool_input": {"subagent_type": ATHENA}, "transcript_path": issue_tl}, None, True),
            ("native Athena subagent via delegate_task", {"tool_name": tool, "tool_input": args, "agent_type": ATHENA, "transcript_path": round_tl}, None, True),
            ("issue-mode Athena via thread launch", {"tool_name": thread_launch[0], "tool_input": thread_launch[1], "transcript_path": issue_tl}, None, True),
            ("issue-mode Athena via start_session", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": ISSUE_BRIEF}, "transcript_path": issue_tl}, None, True),
            ("round-mode Athena forwarding the round", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": "Take Athena's role. mode: round, run the round r#1 for me"}, "transcript_path": round_tl}, None, True),
            ("round-mode Athena briefing with no issue", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": "Take Athena's role. mode: issue."}, "transcript_path": round_tl}, None, True),
            ("round-mode Athena naming two issues", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": "Take Athena's role. mode: issue. Deliver a/b#1 and a/b#2."}, "transcript_path": round_tl}, None, True),
            ("round-mode Athena naming two bare issues", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": "Take Athena's role. mode: issue. Deliver #1 and #2."}, "transcript_path": round_tl}, None, True),
            ("round-mode Athena via Agent", {"tool_name": "Agent", "tool_input": {"subagent_type": ATHENA, "prompt": ISSUE_BRIEF}, "transcript_path": round_tl}, None, True),
            ("Themis via delegate_task", {"tool_name": delegate(THEMIS, "open the round")[0], "tool_input": delegate(THEMIS, "open the round")[1], "transcript_path": round_pm}, None, True),
            ("Themis via start_session", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": "You are Themis, open the round"}, "transcript_path": round_pm}, None, True),
            ("role bound by the host", {"tool_name": tool, "tool_input": args, "transcript_path": plain}, {"AHRENA_ACTIVE_ROLE": ATHENA}, True),
            ("round-mode Athena briefing an issue-mode Athena", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": ISSUE_BRIEF}, "transcript_path": round_tl}, None, False),
            ("round-mode Athena via delegate_task in issue mode", {"tool_name": delegate(ATHENA, ISSUE_BRIEF)[0], "tool_input": delegate(ATHENA, ISSUE_BRIEF)[1], "transcript_path": round_tl}, None, False),
            ("the brief dispatching-sessions produces", {"tool_name": "mcp__ccd_session__start_session", "tool_input": dispatched_brief(), "transcript_path": round_tl}, None, False),
            ("one issue written twice, with its pull request", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": "Take Athena's role. mode: issue. Deliver a/b#1 (#1); PR #2 is open."}, "transcript_path": round_tl}, None, False),
            ("Themis starting Athena in round mode", {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"prompt": "Take Athena's role. /round-tl demo r#1"}, "transcript_path": round_pm}, None, False),
            ("Athena delegating to a builder", {"tool_name": "Agent", "tool_input": {"subagent_type": "ahrena-engineering-backend:apollo"}, "transcript_path": issue_tl}, None, False),
            ("unknown role", {"tool_name": tool, "tool_input": args, "transcript_path": plain}, None, False),
            ("unrelated tool", {"tool_name": "Bash", "tool_input": {"command": "ls"}, "transcript_path": issue_tl}, None, False),
        ]
        for label, event, env, expect in cases:
            code, decision, err = run(event, env)
            if code != 0 or denied(decision) != expect:
                failures.append(f"{label}: exit {code}, deny={denied(decision)}, expected deny={expect} {err}")
            elif expect and "[self-delegation]" not in decision["hookSpecificOutput"]["permissionDecisionReason"]:
                failures.append(f"{label}: the reason does not name [self-delegation]")

        bad = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True)
        if bad.returncode != 2 or "[self-delegation]" not in bad.stderr:
            failures.append(f"malformed event: exit {bad.returncode}, expected 2")

    for failure in failures:
        print(f"FAIL {failure}")
    print(f"{len(cases) + 1 - len(failures)}/{len(cases) + 1} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
