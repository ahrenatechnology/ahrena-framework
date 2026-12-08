#!/usr/bin/env python3
"""Tests for the ahrena-engineering-frontend plugin's design-specialist wiring.

Each property is one a script can decide, named by the criterion of #392 it
covers; together with the contrast script's suite and the review router's
#392/AC-6 case they are the trace of #393/AC-1:

    1. Harmonia is the design specialist with a design and a review mode, loads
       both skills, and states that it writes no production code, approves no
       design and publishes no review verdict (#392/AC-1)
    2. the design skill ships its contrast script and the script's test, and
       that test passes (#392/AC-2)
    3. every review condition names a rule condition, a WCAG 2.2 success
       criterion or a usability heuristic, and the review skill covers every
       area it was asked for (#392/AC-3)
    4. Athena's worked route table routes a design-system concern to the
       frontend, Iris builds a change with no screen from Harmonia's approved
       design spec, and wireframe-first states that case (#392/AC-4)
    5. the artifact gate passes, the plugin's three manifests and its
       marketplace entry carry one version, and the README lists Harmonia
       (#392/AC-7)

Standard library only. Run from anywhere:

    python3 engineering/frontend/tests/test-plugin.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
ROOT = PLUGIN.parent.parent
NAME = "ahrena-engineering-frontend"
AGENT = f"{NAME}:harmonia"
DESIGN = PLUGIN / "skills/designing-visual-systems"
REVIEW = PLUGIN / "skills/reviewing-design"
AREAS = ("HIE", "TYP", "LAY", "FLO", "STA", "CPY", "HEU", "ACC", "DSC")


def test_agent() -> list[str]:
    """#392/AC-1"""
    failures = []
    body = (PLUGIN / "agents/harmonia.md").read_text(encoding="utf-8")
    if "\nrole: design-specialist\n" not in body:
        failures.append("harmonia does not declare role design-specialist")
    if "- `mode`: `design` or `review`." not in body:
        failures.append("harmonia does not take a design and a review mode")
    for skill in ("designing-visual-systems", "reviewing-design"):
        if f"  - {NAME}:{skill}\n" not in body:
            failures.append(f"harmonia does not load {skill}")
    for claim in ("You write no production code", "never approve a design", "publish no review verdict"):
        if claim not in body:
            failures.append(f"harmonia does not state: {claim}")
    return failures


def test_contrast_script() -> list[str]:
    """#392/AC-2"""
    failures = []
    skill = (DESIGN / "SKILL.md").read_text(encoding="utf-8")
    for script in ("contrast.py", "test-contrast.py"):
        if not (DESIGN / "scripts" / script).is_file():
            failures.append(f"designing-visual-systems ships no scripts/{script}")
        if script not in skill:
            failures.append(f"designing-visual-systems names no {script}")
    if "both themes" not in skill:
        failures.append("designing-visual-systems does not compute the pairs in both themes")
    run = subprocess.run([sys.executable, str(DESIGN / "scripts/test-contrast.py")], capture_output=True, text=True)
    if run.returncode != 0:
        failures.append(f"the contrast script's test failed:\n{run.stdout}{run.stderr}")
    return failures


def test_review_conditions() -> list[str]:
    """#392/AC-3"""
    failures = []
    text = (REVIEW / "references/conditions.md").read_text(encoding="utf-8")
    blocks = re.split(r"\n(?=### )", text)
    conditions = [block for block in blocks if block.startswith("### ")]
    seen = {re.match(r"### ([A-Z]+)-\d+", block).group(1) for block in conditions}
    for area in AREAS:
        if area not in seen:
            failures.append(f"reviewing-design has no {area} condition")
    for block in conditions:
        source = re.search(r"\*\*Source:\*\* (.+)", block)
        head = block.splitlines()[0]
        if not source or not re.search(r"rules/[a-z-]+\.md|WCAG 2\.2 SC \d|heuristic \d", source.group(1)):
            failures.append(f"{head} names no rule condition, success criterion or heuristic")
    skill = (REVIEW / "SKILL.md").read_text(encoding="utf-8")
    if "ahrena-engineering-quality:docs/review-findings.md" not in skill:
        failures.append("reviewing-design does not shape findings per review-findings.md")
    return failures


def test_design_system_route() -> list[str]:
    """#392/AC-4"""
    failures = []
    table = (ROOT / "engineering/development/skills/routing-concern/references/route-table.example.yaml").read_text(encoding="utf-8")
    row = re.search(r"- id: design-system-by-kind\n(?:    .*\n|      .*\n)+", table)
    if not row:
        failures.append("the worked route table has no design-system-by-kind row")
    else:
        for needed in ('"design-token"', '"theme"', '"palette"', '"visual-library"', "route: frontend", "Harmonia"):
            if needed not in row.group(0):
                failures.append(f"the design-system-by-kind row lacks {needed}")
    iris = (PLUGIN / "agents/iris.md").read_text(encoding="utf-8")
    if "it is a design-system build" not in iris or f"`{AGENT}` in `design` mode" not in iris:
        failures.append("iris does not build a change with no screen from harmonia's design spec")
    rows = [line for line in iris.splitlines() if line.startswith("| ") and f"`{AGENT}`" in line]
    if not any("`mode: design`" in line for line in rows) or not any("`mode: review`" in line for line in rows):
        failures.append("iris has no delegation rows to harmonia in design and review mode")
    rule = (PLUGIN / "rules/wireframe-first.md").read_text(encoding="utf-8")
    if "A design-system change with no screen opens its gate with a design spec instead." not in rule:
        failures.append("wireframe-first does not state the design-spec gate")
    return failures


def test_gate_versions_readme() -> list[str]:
    """#392/AC-7"""
    failures = []
    run = subprocess.run(
        [sys.executable, str(ROOT / "foundation/hooks/validate-artifacts.py"), str(ROOT)],
        capture_output=True,
        text=True,
    )
    if run.returncode != 0 or "no failures" not in run.stdout:
        failures.append(f"the artifact gate failed:\n{run.stdout}{run.stderr}")
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    entries = [p for p in market["plugins"] if p["name"] == NAME]
    versions = {entry["version"] for entry in entries}
    for platform in (".claude-plugin", ".codex-plugin", ".cursor-plugin"):
        versions.add(json.loads((PLUGIN / platform / "plugin.json").read_text(encoding="utf-8"))["version"])
    if len(entries) != 1 or len(versions) != 1:
        failures.append(f"the manifests and the marketplace disagree on the version: {sorted(versions)}")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    row = next((line for line in readme.splitlines() if line.startswith(f"| `{NAME}` |")), "")
    if "Harmonia" not in row:
        failures.append("the README's frontend row does not list Harmonia")
    return failures


def main() -> int:
    failures = []
    for test in (test_agent, test_contrast_script, test_review_conditions, test_design_system_route, test_gate_versions_readme):
        found = test()
        print(f"{'FAIL' if found else 'ok':4}  {test.__name__} ({test.__doc__})")
        failures.extend(found)
    for failure in failures:
        print(f"  {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
