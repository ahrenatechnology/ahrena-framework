#!/usr/bin/env python3
"""Tests for check-done-evidence.py.

Each case runs the hook as a subprocess with a Stop or SubagentStop event on
stdin and asserts on the exit code and whether the decision blocks. Every
refusal is paired with the report it must let through: a merge claim with its
pull request, checks and commit; a `landed: no: land off`; a report that is
not `DONE`; a stop already retried by a stop hook.

The cases decide #491/AC-2: the hook blocks a done report without evidence
and allows one with evidence.

Usage:
    python3 engineering/development/hooks/test-check-done-evidence.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "check-done-evidence.py"

WITH_EVIDENCE = """DONE
round: https://github.com/acme/shop/issues/230, project acme/shop
children: Rodada acme/shop · #201 filtro de pedidos, #201, landed
checks: #233 all required checks success on 8d1e0f2
landed: #233 at 5f60a1b on main
waiting: none
reported: #201 done and landed, sent to themis
left: none
injected: none"""

NO_CHECKS = WITH_EVIDENCE.replace("checks: #233 all required checks success on 8d1e0f2\n", "")
NONE_CHECKS = WITH_EVIDENCE.replace("checks: #233 all required checks success on 8d1e0f2", "checks: none")
NO_SHA = WITH_EVIDENCE.replace("landed: #233 at 5f60a1b on main", "landed: #233 merged on main")
NO_PULL_REQUEST = """DONE
triage: small, one backend change
issue: none
checks: all required checks success
landed: 5f60a1b on main
left: none
injected: none"""
LAND_OFF = WITH_EVIDENCE.replace("checks: #233 all required checks success on 8d1e0f2", "checks: none: nothing landed") \
    .replace("landed: #233 at 5f60a1b on main", "landed: no: land off")
AUTO_MERGE = NO_PULL_REQUEST.replace("checks: all required checks success\n", "") \
    .replace("landed: 5f60a1b on main", "landed: auto-merge on, waiting on artifact gate")
STOPPED = NO_CHECKS.replace("landed: #233 at 5f60a1b on main", "landed: no: the e2e check on #233 is red, merge stopped")
PROSE = "Mergeei o PR e está tudo pronto."


def run(event: dict) -> tuple[int, dict]:
    done = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event),
                          capture_output=True, text=True)
    decision = json.loads(done.stdout) if done.returncode == 0 else {}
    return done.returncode, decision


def blocked(decision: dict) -> bool:
    return decision.get("decision") == "block"


def stop(message: str, **extra: object) -> dict:
    return {"hook_event_name": "Stop", "last_assistant_message": message, **extra}


def transcript_event(message: str) -> dict:
    directory = Path(tempfile.mkdtemp())
    path = directory / "agent.jsonl"
    lines = [
        {"type": "user", "message": {"role": "user", "content": "brief"}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "working"}]}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": message}]}},
    ]
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    return {"hook_event_name": "SubagentStop", "agent_type": "ahrena-engineering-development:athena",
            "agent_transcript_path": str(path)}


CASES = [
    ("blocks a merge claim with no checks field", stop(NO_CHECKS), True, "checks"),
    ("blocks a merge claim whose checks are none", stop(NONE_CHECKS), True, "checks"),
    ("blocks a merge claim with no commit SHA", stop(NO_SHA), True, "SHA"),
    ("blocks a merge claim with no pull request", stop(NO_PULL_REQUEST), True, "pull request"),
    ("blocks a subagent's merge claim read from its transcript", transcript_event(NO_CHECKS), True, "checks"),
    ("allows a merge claim with its evidence", stop(WITH_EVIDENCE), False, ""),
    ("allows a subagent's report with its evidence", transcript_event(WITH_EVIDENCE), False, ""),
    ("allows a report that landed nothing", stop(LAND_OFF), False, ""),
    ("allows a report waiting on auto-merge", stop(AUTO_MERGE), False, ""),
    ("allows a report of a merge a check stopped", stop(STOPPED), False, ""),
    ("allows a message that is not a DONE block", stop(PROSE), False, ""),
    ("allows a stop already retried by a stop hook", stop(NO_CHECKS, stop_hook_active=True), False, ""),
]


def main() -> int:
    failures = 0
    for name, event, expect_block, word in CASES:
        code, decision = run(event)
        ok = code == 0 and blocked(decision) == expect_block and word in decision.get("reason", "")
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        failures += not ok
    unreadable = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True)
    ok = unreadable.returncode == 0 and unreadable.stdout.strip() == "{}"
    print(f"{'ok  ' if ok else 'FAIL'} allows an unreadable event")
    failures += not ok
    print(f"{len(CASES) + 1 - failures} of {len(CASES) + 1} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
