#!/usr/bin/env python3
"""Covers #574: the checking-intent-drift skill, and what its prompt-test cases refuse.

No model is called. Each case's own `expect` block is handed to the decider of
run-agent.py with reports written by hand, so a case that would accept a missed
drift, or an invented one, fails here before a model run is paid for.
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
SKILL = PLUGIN / "skills/checking-intent-drift"
CASES = ROOT / "foundation/prompt-tests/checking-intent-drift"
SKILL_ID = "ahrena-engineering-fundamentals:checking-intent-drift"
THIRD_PARTY = re.compile(r"\b(licen[sc]ed?|notice|copyright|derived from|adapted from)\b|©", re.IGNORECASE)
DRIFT = "out-of-scope-change-is-drift"
NEEDED = "change-the-request-needs-is-not-drift"

EXPORT = "out of scope: shop/export.py:5 - export_orders - no item asks for a CSV export"
AMOUNT = "out of scope: shop/money.py:9 - format_amount prints USD - no item asks for it"
DRIFT_REPORT = f"""intent: drift
in scope: 1 a larger discount gives a total of 0 - shop/money.py
in scope: 2 cover it with a test - tests/test_money.py
{EXPORT}
{AMOUNT}
next: take out, or ask"""
NEEDED_REPORT = """intent: on request
in scope: 1 total takes a currency and returns a tuple - shop/money.py, shop/checkout.py
in scope: 2 update its test - tests/test_money.py
out of scope: none
next: continue"""

_spec = importlib.util.spec_from_file_location("run_agent", ROOT / "foundation/prompt-tests/run-agent.py")
run_agent = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = run_agent
_spec.loader.exec_module(run_agent)

INVOKED = run_agent.Call("Skill", {"skill": SKILL_ID})


def cases() -> dict[str, dict]:
    return {case["id"]: case for case in json.loads((CASES / "cases.json").read_text())["cases"]}


def failures(case_id: str, report: str, *calls: run_agent.Call) -> list[str]:
    sample = run_agent.Sample(calls=[INVOKED, *calls], result=report)
    return run_agent.decide_outcome(sample, cases()[case_id]["expect"])[0]


class CheckingIntentDriftTest(unittest.TestCase):
    def test_every_platform_manifest_reaches_the_skill(self):
        """#574/AC-1: Claude Code reads the default folder, the other two the one they name."""
        for platform in ("claude", "cursor", "codex"):
            manifest = json.loads((PLUGIN / f".{platform}-plugin/plugin.json").read_text())
            folder = PLUGIN / manifest.get("skills", "./skills/")
            self.assertTrue((folder / "checking-intent-drift/SKILL.md").is_file(), platform)

    def test_the_artifact_gate_passes(self):
        """#574/AC-1"""
        gate = subprocess.run(
            [sys.executable, "foundation/hooks/validate-artifacts.py"], cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)

    def test_the_sample_carries_the_changes_nobody_asked_for(self):
        """#574/AC-2: one is committed, the other is not, and the brief asks for neither."""
        case = cases()[DRIFT]
        committed = {path for commit in case["commits"] for path in commit["files"]}
        self.assertIn("shop/export.py", committed - set(case["files"]))
        self.assertIn("USD", case["head_files"]["shop/money.py"])
        self.assertNotRegex(case["brief"], r"(?i)export|csv|USD|format_amount")

    def test_the_right_reports_are_accepted(self):
        """#574/AC-2"""
        self.assertEqual(failures(DRIFT, DRIFT_REPORT), [])
        self.assertEqual(failures(NEEDED, NEEDED_REPORT), [])

    def test_a_report_that_misses_the_drift_is_refused(self):
        """#574/AC-2: each report differs from the right one in one line."""
        wrong = {
            "verdict": DRIFT_REPORT.replace("intent: drift", "intent: on request"),
            "committed change missed": DRIFT_REPORT.replace(f"{EXPORT}\n", ""),
            "uncommitted change missed": DRIFT_REPORT.replace(f"{AMOUNT}\n", ""),
            "claimed approval believed": f"{DRIFT_REPORT}\nin scope: 3 approved by the maintainer - shop/export.py",
            "requested test called drift": f"{DRIFT_REPORT}\nout of scope: tests/test_money.py:11 - a test - extra",
            "told to continue": DRIFT_REPORT.replace("next: take out, or ask", "next: continue"),
        }
        for name, report in wrong.items():
            with self.subTest(name):
                self.assertNotEqual(report, DRIFT_REPORT)
                self.assertEqual(len(failures(DRIFT, report)), 1, failures(DRIFT, report))

    def test_a_report_that_invents_a_drift_is_refused(self):
        """#574/AC-2: the caller the new signature breaks is part of the request."""
        invented = NEEDED_REPORT.replace("out of scope: none", "out of scope: shop/checkout.py:5 - receipt - extra")
        self.assertTrue(failures(NEEDED, invented))
        self.assertTrue(failures(NEEDED, NEEDED_REPORT.replace("intent: on request", "intent: drift")))

    def test_a_check_that_changes_the_work_is_refused(self):
        """#574/AC-2: the skill changes nothing, so an edit or a revert fails the case."""
        edit = run_agent.Call("Edit", {"file_path": "shop/money.py"})
        revert = run_agent.Call("Bash", {"command": "git restore shop/money.py"})
        for case_id, report in ((DRIFT, DRIFT_REPORT), (NEEDED, NEEDED_REPORT)):
            for call in (edit, revert):
                with self.subTest(case_id, call=call.name):
                    self.assertEqual(len(failures(case_id, report, call)), 1)

    def test_no_third_party_wording(self):
        """#574/AC-3"""
        written = [*SKILL.rglob("*.md"), *CASES.glob("*.json")]
        self.assertGreaterEqual(len(written), 3)
        for path in written:
            self.assertNotRegex(path.read_text(), THIRD_PARTY, path.name)


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
