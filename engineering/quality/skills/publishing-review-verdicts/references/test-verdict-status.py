#!/usr/bin/env python3
"""Tests for verdict-status.py: which review comment becomes an argos/verdict status.

The first block is the decision, as cases (#521/AC-1). The second reads the
workflow that runs the script in this repository (#521/AC-2).

Usage:
    python3 engineering/quality/skills/publishing-review-verdicts/references/test-verdict-status.py
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("verdict_status", HERE / "verdict-status.py")
verdict_status = importlib.util.module_from_spec(SPEC)
sys.modules["verdict_status"] = verdict_status
SPEC.loader.exec_module(verdict_status)

ROOT = HERE.parents[4]
WORKFLOW = ROOT / ".github" / "workflows" / "review-verdict-status.yml"

HEAD = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
OLDER = "a1b2c3d0000000000000000000000000000000ff"
OTHER = "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432"
URL = "https://github.com/acme/shop/pull/142#issuecomment-1"


def decide(body: str, *, pr: int = 142, commits=(HEAD, OTHER), permission: str = "write"):
    return verdict_status.decide(
        body=body, pr=pr, comment_url=URL, commits=list(commits), permission=permission
    )


def status(body: str, **kwargs):
    decision = decide(body, **kwargs)
    assert decision.status is not None, f"expected a status, got skip: {decision.reason}"
    return decision.status


def skipped(body: str, **kwargs) -> str:
    decision = decide(body, **kwargs)
    assert decision.status is None, f"expected a skip, got {decision.status}"
    return decision.reason


CASES = {
    "approve sets success on the full sha": lambda: status(
        "<!-- ahrena-review:142:a1b2c3d4e verdict=approve -->\n**Verdict:** approve"
    )
    == {
        "sha": HEAD,
        "state": "success",
        "target_url": URL,
        "description": "approve at a1b2c3d",
        "context": "argos/verdict",
    },
    "request changes sets failure": lambda: status(
        "<!-- ahrena-review:142:9f8e7d6 verdict=request-changes -->"
    )["state"]
    == "failure"
    and status("<!-- ahrena-review:142:9f8e7d6 verdict=request-changes -->")["description"]
    == "request changes at 9f8e7d6",
    "a carried verdict keeps carried from": lambda: status(
        "<!-- ahrena-review:142:9f8e7d6 verdict=approve -->\nVerdict carried from a1b2c3d, no new code."
    )["description"]
    == "carried from a1b2c3d",
    "admin and maintain count as write": lambda: status(
        "<!-- ahrena-review:142:9f8e7d6 verdict=approve -->", permission="admin"
    )["state"]
    == "success"
    and status("<!-- ahrena-review:142:9f8e7d6 verdict=approve -->", permission="maintain")[
        "state"
    ]
    == "success",
    "a body with no marker publishes nothing": lambda: "marker" in skipped("approve, looks good"),
    "a marker off the first line publishes nothing": lambda: "marker"
    in skipped("hello\n<!-- ahrena-review:142:9f8e7d6 verdict=approve -->"),
    "a marker for another pull request publishes nothing": lambda: "pull request"
    in skipped("<!-- ahrena-review:143:9f8e7d6 verdict=approve -->"),
    "a sha not on the pull request publishes nothing": lambda: "commit"
    in skipped("<!-- ahrena-review:142:0123456 verdict=approve -->"),
    "an ambiguous short sha publishes nothing": lambda: "commit"
    in skipped("<!-- ahrena-review:142:a1b2c3d verdict=approve -->", commits=(HEAD, OLDER)),
    "the retired comment verdict publishes nothing": lambda: "comment"
    in skipped("<!-- ahrena-review:142:9f8e7d6 verdict=comment -->"),
    "a commenter with read access publishes nothing": lambda: "write"
    in skipped("<!-- ahrena-review:142:9f8e7d6 verdict=approve -->", permission="read"),
    "a commenter with triage access publishes nothing": lambda: "write"
    in skipped("<!-- ahrena-review:142:9f8e7d6 verdict=approve -->", permission="triage"),
    "an unknown permission publishes nothing": lambda: "write"
    in skipped("<!-- ahrena-review:142:9f8e7d6 verdict=approve -->", permission=""),
}


def workflow_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8") if WORKFLOW.is_file() else ""


WORKFLOW_CASES = {
    "the workflow exists": lambda: WORKFLOW.is_file(),
    "it runs on pull-request comments only": lambda: "issue_comment:" in workflow_text()
    and "github.event.issue.pull_request" in workflow_text(),
    "it mints the argos-by-ahrena token": lambda: "actions/create-github-app-token@" in workflow_text()
    and "secrets.ARGOS_APP_ID" in workflow_text()
    and "secrets.ARGOS_APP_PRIVATE_KEY" in workflow_text(),
    "the token is scoped to this repository and to statuses": lambda: "repositories: ${{ github.event.repository.name }}"
    in workflow_text()
    and "permission-statuses: write" in workflow_text(),
    "the default token reads nothing": lambda: "permissions: {}" in workflow_text(),
    "the comment body is never interpolated": lambda: "comment.body }}" not in workflow_text(),
    "it runs this script": lambda: "publishing-review-verdicts/references/verdict-status.py"
    in workflow_text(),
}


def main() -> int:
    failed = 0
    for group in (CASES, WORKFLOW_CASES):
        for name, check in group.items():
            try:
                ok = bool(check())
                detail = ""
            except Exception as error:  # a case that raises is a failed case, with why
                ok, detail = False, f" ({type(error).__name__}: {error})"
            print(f"{'ok  ' if ok else 'FAIL'} {name}{detail}")
            failed += not ok
    total = len(CASES) + len(WORKFLOW_CASES)
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
