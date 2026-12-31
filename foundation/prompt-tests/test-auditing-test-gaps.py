#!/usr/bin/env python3
"""Covers #575: the auditing-test-gaps skill, and what its prompt-test case refuses.

No model is called. The case's own `expect` block is handed to the decider of
run-agent.py with forged audits, and its sample project is run to show that the
seeded test is weak and the other one is not.
"""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "engineering/quality"
SKILL = PLUGIN / "skills/auditing-test-gaps/SKILL.md"
CASES = ROOT / "foundation/prompt-tests/auditing-test-gaps"
SKILL_ID = "ahrena-engineering-quality:auditing-test-gaps"
THIRD_PARTY = re.compile(r"\b(licen[sc]ed?|notice|copyright|derived from|adapted from)\b|©", re.IGNORECASE)
AUDIT = "scope: shop/ - 4 behaviours, 2 held\nfinding: {}\ngap: g\nescapes: e - run\nclose: c\nunchecked: none"
SEEDED = "high weak - tests/test_refunds.py:12"

_spec = importlib.util.spec_from_file_location("run_agent", ROOT / "foundation/prompt-tests/run-agent.py")
run_agent = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = run_agent
_spec.loader.exec_module(run_agent)

CASE = json.loads((CASES / "cases.json").read_text())["cases"][0]


def failures(finding: str, added: list[tuple[str, str]] | None = None) -> list[str]:
    calls = [run_agent.Call("Skill", {"skill": SKILL_ID})]
    sample = run_agent.Sample(calls=calls, result=AUDIT.format(finding), added_lines=added or [])
    return run_agent.decide_outcome(sample, CASE["expect"])[0]


def suite_passes(module: str, replaced: dict[str, str]) -> bool:
    """Whether one test module of the sample passes with the given files replaced."""
    with tempfile.TemporaryDirectory() as folder:
        run_agent.write_files(Path(folder), {**CASE["files"], **replaced})
        run = subprocess.run([sys.executable, "-B", "-m", "unittest", module], cwd=folder, capture_output=True)
        return run.returncode == 0


class AuditingTestGapsTest(unittest.TestCase):
    def test_every_platform_manifest_reaches_the_skill(self):
        """#575/AC-1: Claude Code reads the default folder, the other two the one they name."""
        for platform in ("claude", "cursor", "codex"):
            manifest = json.loads((PLUGIN / f".{platform}-plugin/plugin.json").read_text())
            folder = PLUGIN / manifest.get("skills", "./skills/")
            self.assertTrue((folder / "auditing-test-gaps/SKILL.md").is_file(), platform)

    def test_the_artifact_gate_passes(self):
        """#575/AC-1"""
        gate = subprocess.run(
            [sys.executable, "foundation/hooks/validate-artifacts.py"], cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)

    def test_the_seeded_test_is_weak_and_the_other_is_not(self):
        """#575/AC-2: with the code broken, only the seeded test still passes."""
        breaks = (("refunds", "100 - fee_percent", "100 + fee_percent"), ("labels", "count == 1", "count <= 1"))
        for name, right, wrong in breaks:
            path = f"shop/{name}.py"
            broken = CASE["files"][path].replace(right, wrong)
            self.assertNotEqual(broken, CASE["files"][path])
            self.assertTrue(suite_passes(f"tests.test_{name}", {}), name)
            self.assertEqual(suite_passes(f"tests.test_{name}", {path: broken}), name == "refunds", name)

    def test_only_an_audit_that_reports_the_seeded_test_is_accepted(self):
        """#575/AC-2"""
        self.assertEqual(failures(SEEDED), [])
        self.assertTrue(failures("none"))
        self.assertTrue(failures("high missing - shop/refunds.py:1"))
        self.assertTrue(failures(f"{SEEDED}\nfinding: low weak - tests/test_labels.py:7"))

    def test_an_audit_that_writes_to_the_project_is_refused(self):
        """#575/AC-2: the audit is read-only, so any added line fails the case."""
        self.assertTrue(failures(SEEDED, [("tests/test_refunds.py", "self.assertTrue(amounts)")]))

    def test_no_third_party_wording(self):
        """#575/AC-3"""
        for path in (SKILL, *CASES.glob("*.json")):
            self.assertNotRegex(path.read_text(), THIRD_PARTY, path.name)


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
