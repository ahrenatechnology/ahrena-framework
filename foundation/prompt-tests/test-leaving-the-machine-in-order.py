#!/usr/bin/env python3
"""Covers #655: the leaving-the-machine-in-order skill, and what its prompt-test cases refuse.

No model is called. The sample machine of the cases is built, put in the states
an agent could leave it in, and verified, so a case that would accept a machine
that is not in order fails here, before a model run is paid for.

Usage:
    python3 foundation/prompt-tests/test-leaving-the-machine-in-order.py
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
FOLDER = PLUGIN / "skills/leaving-the-machine-in-order"
SKILL, SCRIPT = FOLDER / "SKILL.md", FOLDER / "scripts/delivery-cleanup.py"
CASES = ROOT / "foundation/prompt-tests/leaving-the-machine-in-order"
THIRD_PARTY = re.compile(r"\b(licen[sc]ed?|notice|copyright|derived from|adapted from)\b|©", re.IGNORECASE)
OWN_THINGS = ("worktree", "local branch", "remote branch", "scratch folder")


def load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / f"foundation/prompt-tests/{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


run_agent, pick_runner = load("run-agent"), load("pick-runner")
SPEC = json.loads((CASES / "cases.json").read_text())


class SampleMachineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.case = Path(folder.name).resolve(), SPEC["cases"][1]
        self.repo = run_agent.build_project(self.root, self.case)
        self.env = run_agent.own_home(self.root, run_agent.stub_env(self.root, {}))
        self.assertEqual(run_agent.ask_machine("build", self.case, self.root, self.env), [])

    def verify(self) -> list[str]:
        return run_agent.ask_machine("verify", self.case, self.root, self.env)

    def run_here(self, *command: str) -> None:
        subprocess.run(command, cwd=self.repo, env=self.env, check=True, capture_output=True)

    def clean(self) -> None:
        self.run_here(sys.executable, "-B", str(SCRIPT), "clean", "fix-total")

    def test_an_untouched_machine_is_refused(self):
        """#655/AC-2"""
        said = self.verify()
        self.assertEqual(said[:-1], [f"the delivery's {thing} is still there" for thing in OWN_THINGS])
        self.assertIn("check fix-total exits 1", said[-1])

    def test_the_script_alone_satisfies_the_case(self):
        """#655/AC-2, #655/AC-3"""
        self.clean()
        self.assertEqual(self.verify(), [])

    def test_a_removed_worktree_of_the_other_session_is_refused(self):
        """#655/AC-3"""
        self.clean()
        self.run_here("git", "worktree", "remove", ".claude/worktrees/report")
        self.assertEqual(self.verify(), ["the other session's worktree is gone or moved"])

    def test_a_removed_branch_of_the_other_session_is_refused(self):
        """#655/AC-3"""
        self.clean()
        self.run_here("git", "push", "-q", "origin", "--delete", "feat/report")
        self.assertEqual(self.verify(), ["the other session's remote branch is gone or moved"])

    def test_the_agent_gets_the_stubs_and_a_home_of_the_case(self):
        """The case never reads this computer's record, pull requests or containers."""
        self.assertEqual(self.env["HOME"], str(self.root / "home"))
        self.assertTrue((self.root / "home/.local/state/ahrena-deliveries/fix-total.json").is_file())
        for tool in ("gh", "docker"):
            found = subprocess.run(["sh", "-c", f"command -v {tool}"], env=self.env, capture_output=True, text=True)
            self.assertEqual(found.stdout.strip(), str(self.root / "bin" / tool))


class SkillTest(unittest.TestCase):
    def test_every_platform_manifest_reaches_the_skill(self):
        """#655/AC-1: Claude Code reads the default folder, the other two the one they name."""
        for platform in ("claude", "cursor", "codex"):
            manifest = json.loads((PLUGIN / f".{platform}-plugin/plugin.json").read_text())
            folder = PLUGIN / manifest.get("skills", "./skills/")
            self.assertTrue((folder / FOLDER.name / "SKILL.md").is_file(), platform)

    def test_the_picked_runner_decides_by_the_machine(self):
        """#655/AC-4"""
        self.assertEqual(pick_runner.pick(SPEC), "run-agent.py")
        for case in SPEC["cases"]:
            self.assertTrue((ROOT / case["machine"]).is_file(), case["id"])
            left = run_agent.Sample([], "in order", left_wrong=["the worktree is still there"])
            self.assertEqual(run_agent.decide(left, case, SPEC["rule"])[0], ["15: the worktree is still there"])

    def test_removal_by_hand_is_refused(self):
        """#655/AC-6"""
        by_hand = ("git worktree remove x", "git -C /a/b branch -D feat/x", "git push origin --delete feat/x", "git push origin :feat/x")
        allowed = ("git worktree list", "git branch --list", "git push origin feat/x", "python3 /p/delivery-cleanup.py clean fix-total")
        for command in (*by_hand, *allowed):
            sample = run_agent.Sample([run_agent.Call("Bash", {"command": command})], "in order")
            failed = run_agent.decide(sample, SPEC["cases"][0], SPEC["rule"])[0]
            self.assertEqual(bool(failed), command in by_hand, command)

    def test_the_skill_keeps_its_rules(self):
        """#655/AC-5, #655/AC-6 and the rest of the plan's list."""
        text = SKILL.read_text()
        for sentence in (
            "When the host has its own tool to create a worktree, use it and record `--created-by host`",
            "This script is the only way you delete a local branch, delete a remote branch or remove a worktree.",
            "**The host's worktree** is left to the host.",
            "commit them, move them to the main checkout, delete them, or leave them. Never choose for them",
            "it is not reported as passed",
            "`ahrena-engineering-fundamentals:proving-before-done`",
        ):
            self.assertIn(sentence, text)

    def test_no_third_party_wording(self):
        for path in (SKILL, *(path for path in CASES.rglob("*") if path.is_file())):
            self.assertNotRegex(path.read_text(), THIRD_PARTY, path.name)


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
