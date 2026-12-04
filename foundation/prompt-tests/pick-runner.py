#!/usr/bin/env python3
"""Name the runner a prompt-test set is written for, from the shape of its cases.json.

The prompt-tests workflow runs each set it is given through the runner this
prints (#382). The shape decides:

    a case or the set names an `agent`      -> run-agent.py
    the set or its first case names a skill -> run-skill.py
    ... names a directive                   -> run-directive.py
    otherwise (a rule and its cases)        -> run.py

Standard library only.

Usage:
    python3 foundation/prompt-tests/pick-runner.py <cases.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def pick(spec: dict) -> str:
    cases = spec.get("cases", [])
    first = cases[0] if cases else {}
    if "agent" in spec or any("agent" in case for case in cases):
        return "run-agent.py"
    if "skill" in spec or "skill" in first:
        return "run-skill.py"
    if "directive" in spec or "directive" in first:
        return "run-directive.py"
    return "run.py"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    print(pick(json.loads(Path(argv[0]).read_text())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
