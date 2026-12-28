#!/usr/bin/env python3
"""Mirror a review comment into the argos/verdict commit status.

Run by a workflow on `issue_comment`, with the token of the reviewer's GitHub
App in GH_TOKEN, so the status is created by the App rather than by whoever ran
the review session. The comment stays the verdict: only its first-line marker
is read (marker.py), and the status points back at it.

`decide()` is the whole policy and makes no call; `main()` reads the event, the
pull request's commits and the commenter's permission, and posts the status.
A comment this does not accept publishes nothing, and a missing status is what
holds a required check, which is the safe direction.

Usage (in the workflow):
    GH_TOKEN=<app token> python3 verdict-status.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True
_SPEC = importlib.util.spec_from_file_location("marker", Path(__file__).resolve().parent / "marker.py")
marker = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(marker)

CONTEXT = "argos/verdict"
STATES = {"approve": "success", "request-changes": "failure"}
WORDS = {"approve": "approve", "request-changes": "request changes"}
WRITERS = {"admin", "maintain", "write"}
CARRIED = re.compile(r"\bcarried from ([0-9a-f]{7,40})\b")
COMMITS_PER_PAGE = 100
COMMIT_PAGES = 3


@dataclass(frozen=True)
class Decision:
    status: dict[str, str] | None
    reason: str


def _skip(reason: str) -> Decision:
    return Decision(status=None, reason=reason)


def decide(*, body: str, pr: int, comment_url: str, commits: list[str], permission: str) -> Decision:
    """The status a comment sets, or why it sets none."""
    found = marker.parse(body)
    if not found:
        return _skip("no review marker on the first line")
    if found["pr"] != str(pr):
        return _skip(f"marker names pull request {found['pr']}, not {pr}")
    if found["verdict"] not in STATES:
        return _skip(f"verdict {found['verdict']} is retired and sets no status")
    if permission not in WRITERS:
        return _skip("commenter has no write access")
    matches = [sha for sha in commits if sha.startswith(found["sha"])]
    if len(matches) != 1:
        return _skip(f"marker sha matches {len(matches)} commits of the pull request")
    sha = matches[0]
    carried = CARRIED.search(body)
    description = (
        f"carried from {carried.group(1)[:7]}"
        if carried
        else f"{WORDS[found['verdict']]} at {sha[:7]}"
    )
    return Decision(
        status={
            "sha": sha,
            "state": STATES[found["verdict"]],
            "target_url": comment_url,
            "description": description,
            "context": CONTEXT,
        },
        reason="marker accepted",
    )


def _call(method: str, url: str, token: str, payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def _commits(api: str, repo: str, pr: int, token: str) -> list[str]:
    shas: list[str] = []
    for page in range(1, COMMIT_PAGES + 1):
        url = f"{api}/repos/{repo}/pulls/{pr}/commits?per_page={COMMITS_PER_PAGE}&page={page}"
        batch = _call("GET", url, token)
        shas.extend(item["sha"] for item in batch)
        if len(batch) < COMMITS_PER_PAGE:
            break
    return shas


def main() -> int:
    token = os.environ["GH_TOKEN"]
    repo = os.environ["GITHUB_REPOSITORY"]
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    comment, issue = event["comment"], event["issue"]
    pr = int(issue["number"])
    login = comment["user"]["login"]
    permission = _call("GET", f"{api}/repos/{repo}/collaborators/{login}/permission", token)
    decision = decide(
        body=comment.get("body") or "",
        pr=pr,
        comment_url=comment["html_url"],
        commits=_commits(api, repo, pr, token),
        permission=permission.get("permission", ""),
    )
    if decision.status is None:
        print(f"pull_request={pr} status=none reason={decision.reason}")
        return 0
    status = dict(decision.status)
    sha = status.pop("sha")
    created = _call("POST", f"{api}/repos/{repo}/statuses/{sha}", token, status)
    creator = (created.get("creator") or {}).get("login", "unknown")
    print(f"pull_request={pr} sha={sha[:7]} state={status['state']} creator={creator}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
