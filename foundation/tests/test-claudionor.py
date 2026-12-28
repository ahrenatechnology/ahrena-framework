#!/usr/bin/env python3
"""Tests for Claudionor's catalog metadata.

Each property is one a script can decide:

    1. Claudionor's role names skill and agent development, not the
       artifact-author label routers misread as "writes documents" (#454/AC-1)
    2. the artifact gate passes over the whole marketplace (#454/AC-3)

Standard library only. Run from anywhere:

    python3 -B foundation/tests/test-claudionor.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
AGENT = ROOT / "foundation/agents/claudionor.md"
ROLE = re.compile(r"^role:\s*(\S+)\s*$", re.MULTILINE)


def test_role_names_skill_and_agent_development() -> list[str]:
    """#454/AC-1"""
    frontmatter = AGENT.read_text(encoding="utf-8").split("---", 2)[1]
    match = ROLE.search(frontmatter)
    role = match.group(1) if match else None
    if role != "skill-and-agent-developer":
        return [f"claudionor.md role is {role!r}, expected 'skill-and-agent-developer'"]
    return []


def test_gate_passes() -> list[str]:
    """#454/AC-3"""
    run = subprocess.run(
        [sys.executable, "-B", str(ROOT / "foundation/hooks/validate-artifacts.py"), str(ROOT)],
        capture_output=True,
        text=True,
    )
    if run.returncode != 0 or "no failures" not in run.stdout:
        return [f"the artifact gate failed:\n{run.stdout}{run.stderr}"]
    return []


if __name__ == "__main__":
    failures = []
    for test in (test_role_names_skill_and_agent_development, test_gate_passes):
        errors = test()
        print(f"{'ok  ' if not errors else 'FAIL'}  {test.__name__}")
        failures += errors
    for error in failures:
        print(f"  {error}")
    sys.exit(1 if failures else 0)
