#!/usr/bin/env python3
"""Reference reader for the review marker.

The contract is in step 1 of ../SKILL.md. Reads a comment body on stdin and
prints the verdict, or `unknown` when the body has no valid marker.

With `--previous <pr> <head>`, reads a JSON list of comment bodies on stdin,
oldest first, and prints the sha and verdict of the latest opinion on that pull
request about a commit other than `head`, or `none`. That is the head a
re-review compares against.

Usage:
    python3 marker.py < comment-body.txt
    gh api repos/{owner}/{repo}/issues/<pr>/comments --paginate --jq '[.[].body]' \
        | python3 marker.py --previous <pr> <head>
"""

from __future__ import annotations

import json
import re
import sys

MARKER = re.compile(
    r"<!-- ahrena-review:(?P<pr>[1-9][0-9]*):(?P<sha>[0-9a-f]{7,40})"
    r" verdict=(?P<verdict>approve|request-changes|comment) -->"
)


def parse(body: str) -> dict[str, str] | None:
    """The marker on the first line of the body, or None."""
    lines = body.splitlines()
    first = lines[0].strip() if lines else ""
    found = MARKER.fullmatch(first)
    return found.groupdict() if found else None


def approves(body: str, head: str) -> bool:
    """True when the body is an approval whose sha is a prefix of head."""
    marker = parse(body)
    return bool(marker) and marker["verdict"] == "approve" and head.startswith(marker["sha"])


def previous(bodies: list[str], pr: int | str, head: str) -> dict[str, str] | None:
    """The marker of the latest body about pull request `pr` whose sha is not a prefix of `head`.

    A body whose sha is a prefix of `head` is a review of the head now under
    review, edited in place on a re-run, so it is not the previous opinion.
    """
    for body in reversed(bodies):
        marker = parse(body)
        if marker and marker["pr"] == str(pr) and not head.startswith(marker["sha"]):
            return marker
    return None


def main() -> int:
    if sys.argv[1:2] == ["--previous"] and len(sys.argv) == 4:
        bodies = json.loads(sys.stdin.read())
        found = previous([b for b in bodies if isinstance(b, str)], sys.argv[2], sys.argv[3])
        print(f"{found['sha']} {found['verdict']}" if found else "none")
        return 0
    marker = parse(sys.stdin.read())
    print(marker["verdict"] if marker else "unknown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
