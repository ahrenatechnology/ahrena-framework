#!/usr/bin/env python3
"""Tests for marker.py: the contract of the review marker, as cases.

Each case is a marker a reader may meet: first the accepted grammar, then the
markers a reader must refuse, then the free prose around a valid marker.

Usage:
    python3 engineering/quality/skills/publishing-review-verdicts/references/test-marker.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location("marker", Path(__file__).resolve().parent / "marker.py")
marker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(marker)

FULL = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"

ACCEPTED = [
    ("<!-- ahrena-review:142:a1b2c3d verdict=approve -->", "approve"),
    (f"<!-- ahrena-review:142:{FULL} verdict=request-changes -->", "request-changes"),
    ("<!-- ahrena-review:7:a1b2c3d verdict=comment -->", "comment"),
]

REFUSED = [
    "<!-- ahrena-review:142:a1b2c3d -->",
    "<!-- ahrena-review:142:a1b2c3 verdict=approve -->",
    f"<!-- ahrena-review:142:{FULL}0 verdict=approve -->",
    "<!-- ahrena-review:142:A1B2C3D verdict=approve -->",
    "<!-- ahrena-review:142:a1b2c3d verdict=request_changes -->",
    "<!-- ahrena-review:142:a1b2c3d verdict=APPROVE -->",
    "<!-- ahrena-review:142:a1b2c3d verdict=approved -->",
    "<!-- ahrena-review:0142:a1b2c3d verdict=approve -->",
    "<!-- ahrena-review:142:a1b2c3d  verdict=approve -->",
    "## Argos review of a1b2c3d4: REQUEST CHANGES",
    "## Argos: approve (0 blocking)",
    "",
]


def check(name: str, ok: bool) -> bool:
    print(("ok   " if ok else "FAIL ") + name)
    return ok


def main() -> int:
    results = []
    for body, verdict in ACCEPTED:
        parsed = marker.parse(body)
        results.append(check(f"accepts {body}", bool(parsed) and parsed["verdict"] == verdict))
    for body in REFUSED:
        results.append(check(f"refuses {body!r}", marker.parse(body) is None))
    prose = "<!-- ahrena-review:142:a1b2c3d verdict=comment -->\n\n## Whatever title\n**Verdict:** approve"
    results.append(check("the prose below does not change the verdict", marker.parse(prose)["verdict"] == "comment"))
    results.append(check("a marker not on the first line is not read", marker.parse("title\n" + ACCEPTED[0][0]) is None))
    results.append(check("approves() matches the head by prefix", marker.approves(ACCEPTED[0][0], FULL)))
    results.append(check("approves() refuses another head", not marker.approves(ACCEPTED[0][0], "ffffffff" + FULL[8:])))
    results.append(check("approves() refuses a comment verdict", not marker.approves(ACCEPTED[2][0], FULL)))
    results.extend(test_previous())
    return 0 if all(results) else 1


def test_previous() -> list[bool]:
    """#380/AC-1: a re-review finds the head the previous opinion reviewed."""
    first = "<!-- ahrena-review:142:1111111 verdict=request-changes -->\nround 1"
    second = "<!-- ahrena-review:142:2222222 verdict=comment -->\nround 2"
    rerun = f"<!-- ahrena-review:142:{FULL[:7]} verdict=approve -->\nthis head, edited in place"
    other_pr = "<!-- ahrena-review:7:3333333 verdict=approve -->"
    prose = "LGTM, ship it"
    bodies = [first, prose, second, other_pr, rerun]
    found = marker.previous(bodies, 142, FULL)
    results = [
        check("previous() takes the latest opinion on another head", bool(found) and found["sha"] == "2222222"),
        check("previous() skips the opinion on the head under review", marker.previous([rerun], 142, FULL) is None),
        check("previous() skips another pull request's marker", marker.previous([other_pr], 142, FULL) is None),
        check("previous() is None on a first review", marker.previous([prose], "142", FULL) is None),
    ]
    script = Path(__file__).resolve().parent / "marker.py"
    for stdin, expected in ((bodies, "2222222 comment"), ([prose], "none")):
        out = subprocess.run([sys.executable, str(script), "--previous", "142", FULL], input=json.dumps(stdin),
                             capture_output=True, text=True)
        results.append(check(f"--previous prints {expected!r}", out.returncode == 0 and out.stdout.strip() == expected))
    return results


if __name__ == "__main__":
    sys.exit(main())
