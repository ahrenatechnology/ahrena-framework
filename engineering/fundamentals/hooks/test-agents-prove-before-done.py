#!/usr/bin/env python3
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SKILL = "ahrena-engineering-fundamentals:proving-before-done"
STEP = re.compile(r"\d+\. ")
DONE_MARKER = re.compile(
    r"[Rr]eturn `DONE` with|Report to the PM with `DONE`|Return the state reached")
DONE_STEPS = {
    "engineering/backend/agents/apollo.md": 1,
    "engineering/frontend/agents/iris.md": 1,
    "engineering/frontend/agents/daedalus.md": 1,
    "engineering/database/agents/chronos.md": 1,
    "engineering/data/agents/clio.md": 1,
    "engineering/data/agents/mnemosyne.md": 1,
    "engineering/devops/agents/helios.md": 1,
    "engineering/quality/agents/erodos.md": 1,
    "foundation/agents/claudionor.md": 1,
    "engineering/development/agents/athena.md": 2,
    "engineering/delivery/agents/themis.md": 1,
    "engineering/code-review/agents/argos.md": 1,
}


def done_marker(line: str) -> re.Match[str] | None:
    return DONE_MARKER.search(line) if STEP.match(line) else None


def agent_problems(text: str, expected: int) -> list[str]:
    lines = text.splitlines()
    done = [(line, marker) for line in lines if (marker := done_marker(line))]
    found = []
    if len(done) != expected:
        found.append(f"{len(done)} done steps, expected {expected}")
    for line, marker in done:
        number = line.split(".")[0]
        if f"`{SKILL}` with the Skill tool" not in line[:marker.start()]:
            found.append(f"step {number} does not invoke {SKILL} before its done status")
    if any(SKILL in line for line in lines if not done_marker(line)):
        found.append(f"{SKILL} is named outside the done step")
    return found


def problems(root: Path) -> list[str]:
    return [f"{relative}: {problem}"
            for relative, expected in DONE_STEPS.items()
            for problem in agent_problems((root / relative).read_text(encoding="utf-8"), expected)]


class AgentsProveBeforeDone(unittest.TestCase):
    def test_every_agent_proves_its_claims_at_its_done_step(self) -> None:
        self.assertEqual(problems(REPO), [], "#573/AC-1")

    def test_the_artifact_gate_passes_on_the_agents(self) -> None:
        gate = subprocess.run([sys.executable, "foundation/hooks/validate-artifacts.py"],
                              cwd=REPO, capture_output=True, text=True)
        self.assertEqual(gate.returncode, 0, f"#573/AC-2\n{gate.stdout}{gate.stderr}")


class Detector(unittest.TestCase):
    CLIO = "engineering/data/agents/clio.md"
    ATHENA = "engineering/development/agents/athena.md"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for relative in DONE_STEPS:
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / relative, target)

    def edit(self, relative: str, old: str, new: str) -> None:
        path = self.root / relative
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def test_a_done_step_without_the_skill_fails(self) -> None:
        self.edit(self.CLIO, SKILL, "ahrena-engineering-fundamentals:other")
        self.assertEqual(problems(self.root), [
            f"{self.CLIO}: step 11 does not invoke {SKILL} before its done status"])

    def test_a_mention_outside_the_done_step_fails(self) -> None:
        self.edit(self.CLIO, "## Before you start\n", f"## Before you start\n\nLoad `{SKILL}`.\n")
        self.assertEqual(problems(self.root), [
            f"{self.CLIO}: {SKILL} is named outside the done step"])

    def test_a_skill_moved_to_another_step_fails(self) -> None:
        self.edit(self.CLIO, SKILL, "ahrena-engineering-fundamentals:other")
        self.edit(self.CLIO, "\n1. ", f"\n1. Invoke `{SKILL}` with the Skill tool. ")
        self.assertEqual(problems(self.root), [
            f"{self.CLIO}: step 11 does not invoke {SKILL} before its done status",
            f"{self.CLIO}: {SKILL} is named outside the done step"])

    def test_one_mode_of_a_coordinator_without_the_skill_fails(self) -> None:
        self.edit(self.ATHENA, SKILL, "ahrena-engineering-fundamentals:other")
        self.assertEqual(problems(self.root), [
            f"{self.ATHENA}: step 13 does not invoke {SKILL} before its done status"])

    def test_a_done_step_that_disappears_fails(self) -> None:
        self.edit(self.ATHENA, "Report to the PM with `DONE`", "Report to the PM")
        self.assertIn(f"{self.ATHENA}: 1 done steps, expected 2", problems(self.root))


if __name__ == "__main__":
    unittest.main()
