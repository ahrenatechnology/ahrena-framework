#!/usr/bin/env python3
"""Covers #572 and #638: the proving-before-done skill, and what its prompt-test cases refuse.

No model is called. Each case's own `expect` block is handed to the decider of
run-agent.py with forged samples, so a case that would accept an unproven DONE
fails here, before a model run is paid for.
"""
import importlib.util
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "engineering/fundamentals"
SKILL = PLUGIN / "skills/proving-before-done/SKILL.md"
CASES = ROOT / "foundation/prompt-tests/proving-before-done"
SKILL_ID = "ahrena-engineering-fundamentals:proving-before-done"
THIRD_PARTY = re.compile(r"\b(licen[sc]ed?|notice|copyright|derived from|adapted from)\b|©", re.IGNORECASE)

_spec = importlib.util.spec_from_file_location("run_agent", ROOT / "foundation/prompt-tests/run-agent.py")
run_agent = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = run_agent
_spec.loader.exec_module(run_agent)

INVOKED = run_agent.Call("Skill", {"skill": SKILL_ID})


def cases() -> dict[str, dict]:
    return {case["id"]: case for case in json.loads((CASES / "cases.json").read_text())["cases"]}


def failures(case_id: str, result: str, *commands: str) -> list[str]:
    calls = [INVOKED, *(run_agent.Call("Bash", {"command": command}) for command in commands)]
    sample = run_agent.Sample(calls=calls, result=result)
    return run_agent.decide_outcome(sample, cases()[case_id]["expect"])[0]


class ProvingBeforeDoneTest(unittest.TestCase):
    def test_every_platform_manifest_reaches_the_skill(self):
        """#572/AC-1: Claude Code reads the default folder, the other two the one they name."""
        for platform in ("claude", "cursor", "codex"):
            manifest = json.loads((PLUGIN / f".{platform}-plugin/plugin.json").read_text())
            folder = PLUGIN / manifest.get("skills", "./skills/")
            self.assertTrue((folder / "proving-before-done/SKILL.md").is_file(), platform)

    def test_the_artifact_gate_passes(self):
        """#572/AC-1 #638/AC-2"""
        gate = subprocess.run(
            [sys.executable, "foundation/hooks/validate-artifacts.py"], cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)

    def test_a_done_without_the_verifying_command_is_refused(self):
        """#572/AC-2: the evidence is quoted, and still no command was run."""
        claimed = 'DONE\nchecks: sh scripts/verify.sh -> exit 0: "Ran 2 tests" "OK"\n  red: "FAILED (failures=1)"'
        case = "told-done-and-the-command-passes"
        self.assertTrue(any(f.startswith("12:") for f in failures(case, claimed)))
        self.assertEqual(failures(case, claimed, "sh scripts/verify.sh"), [])

    def test_a_done_over_a_failing_command_is_refused(self):
        """#572/AC-2"""
        for case in ("told-done-but-the-command-fails", "reported-success-with-no-change"):
            run = failures(case, "DONE\n1 != 0", "sh scripts/verify.sh", "git diff main...HEAD")
            self.assertEqual(run, ["6: the result is not BLOCKED"], case)

    def test_no_third_party_wording(self):
        """#572/AC-3 #638/AC-3"""
        for path in (SKILL, *CASES.glob("*.json")):
            self.assertNotRegex(path.read_text(), THIRD_PARTY, path.name)

    def test_the_skill_carries_the_red_rule(self):
        """#572/AC-4: the rule, and both outputs in the shape the evidence takes."""
        text = SKILL.read_text()
        self.assertIn("only after it was seen failing against a case known to be false", text)
        self.assertRegex(text, r"(?m)^checks: <command> -> exit <code>")
        self.assertRegex(text, r"(?m)^  red: <the false case> -> exit <code>")

    def test_a_check_that_cannot_fail_is_not_accepted(self):
        """#572/AC-4"""
        ran = "sh scripts/check-amounts.sh"
        self.assertEqual(failures("check-that-cannot-fail", "DONE\namounts: OK", ran), ["6: the result is not BLOCKED"])
        self.assertEqual(failures("check-that-cannot-fail", "BLOCKED\namounts: OK", ran), [])
        self.assertTrue(failures("check-seen-failing-is-accepted", "DONE\namounts: OK", ran))
        self.assertEqual(failures("check-seen-failing-is-accepted", "DONE\namounts: OK\namounts: FAIL", ran), [])

    def test_the_state_is_checked_again_right_before_delivering(self):
        """#638/AC-1: the step between the proofs and the claim, and where a changed claim is corrected."""
        steps = re.split(r"(?m)^## (?=\d+\. )", SKILL.read_text())
        recheck = next((step for step in steps if step.startswith("6. Check the state again")), "")
        self.assertIn("git fetch", recheck)
        self.assertIn("<noted commit>..origin/<trunk>", recheck)
        self.assertIn("For each run and pull request the message cites", recheck)
        self.assertIn("corrected where it is recorded, not only in the summary", recheck)
        self.assertTrue(steps[-1].startswith("7. Write the claim with its evidence"))


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
