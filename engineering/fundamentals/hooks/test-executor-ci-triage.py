#!/usr/bin/env python3
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SKILL = "ahrena-engineering-fundamentals:triaging-ci-failures"
EXECUTORS = {
    "apollo": "engineering/backend/agents/apollo.md",
    "iris": "engineering/frontend/agents/iris.md",
    "daedalus": "engineering/frontend/agents/daedalus.md",
    "chronos": "engineering/database/agents/chronos.md",
    "clio": "engineering/data/agents/clio.md",
    "mnemosyne": "engineering/data/agents/mnemosyne.md",
    "helios": "engineering/devops/agents/helios.md",
}
STEP_CLAUSES = {
    "the findings input": "`findings`",
    "only on a failed check": "carry a failed check, and only then",
    "before the first edit": "before the first edit of this run",
    "a fix only for the change's own failure": "only when its cause is `change`",
    "BLOCKED for any other cause": "return `BLOCKED`",
}


def problems(root: Path) -> list[str]:
    found = []
    for relative in EXECUTORS.values():
        text = (root / relative).read_text(encoding="utf-8")
        inputs = re.findall(r"^- `findings`:.*$", text, re.MULTILINE)
        if len(inputs) != 1 or "failed check" not in inputs[0]:
            found.append(f"{relative}: the `findings` input does not cover a failed check")
        naming = [line for line in text.splitlines() if SKILL in line]
        if len(naming) != 1 or not re.match(r"\d+\. ", naming[0]):
            found.append(f"{relative}: {SKILL} is not named in exactly one procedure step")
            continue
        found += [f"{relative}: the triage step does not state {clause}"
                  for clause, words in STEP_CLAUSES.items() if words not in naming[0]]
        blocked = re.findall(r"^Blocked is: .*$", text, re.MULTILINE)
        if len(blocked) != 1 or "a failed check the plan's change did not cause" not in blocked[0]:
            found.append(f"{relative}: `When blocked` does not list a failure the change did not cause")
    return found


class ExecutorCiTriage(unittest.TestCase):
    def test_every_executor_triages_a_failed_check_before_editing(self) -> None:
        self.assertEqual(problems(REPO), [], "#571/AC-1")

    def test_the_artifact_gate_passes_on_the_executors(self) -> None:
        gate = subprocess.run([sys.executable, "foundation/hooks/validate-artifacts.py"],
                              cwd=REPO, capture_output=True, text=True)
        self.assertEqual(gate.returncode, 0, f"#571/AC-2\n{gate.stdout}{gate.stderr}")


class Detector(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for relative in EXECUTORS.values():
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / relative, target)

    def edit(self, old: str, new: str) -> None:
        path = self.root / EXECUTORS["clio"]
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def test_a_step_without_the_skill_fails(self) -> None:
        self.edit(SKILL, "ahrena-engineering-fundamentals:other")
        self.assertEqual(problems(self.root), [
            f"{EXECUTORS['clio']}: {SKILL} is not named in exactly one procedure step"])

    def test_a_skill_loaded_on_every_run_fails(self) -> None:
        self.edit("carry a failed check, and only then", "are present")
        self.assertEqual(problems(self.root), [
            f"{EXECUTORS['clio']}: the triage step does not state only on a failed check"])


if __name__ == "__main__":
    unittest.main()
