#!/usr/bin/env python3
"""Tests for check-workflow-isolation.py.

Each fixture case builds a throwaway tree with files under
`.github/workflows/`, runs the check against it as a subprocess, and asserts
on the exit code and on the `path:line:` it prints. The repository cases run
the same check over this checkout and read the workflows that wire it in.

Criteria covered: #534/AC-1 (no workflow of this repository outside its own
mentions the reviewer), #534/AC-2 (the check fails with file and line, and
passes a clean workflow, an `argos-x.yml` and the `.yaml` extension) and
#534/AC-3 (the artifact gate runs the check and its test, and the reusable
workflow is callable and runs the same script).

Usage:
    python3 engineering/devops/hooks/test-check-workflow-isolation.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECK = Path(__file__).resolve().parent / "check-workflow-isolation.py"
REPOSITORY = Path(__file__).resolve().parents[3]
WORKFLOWS = REPOSITORY / ".github" / "workflows"
SCRIPT = "engineering/devops/hooks/check-workflow-isolation.py"

CLEAN = "name: ci\non: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make test\n"
MENTION = "name: ci\non: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo Argos\n"


def run(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-B", str(CHECK), str(root)], capture_output=True, text=True)


class Fixtures(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".github" / "workflows").mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def put(self, name: str, body: str) -> None:
        (self.root / ".github" / "workflows" / name).write_text(body, encoding="utf-8")

    # Covers #534/AC-2.
    def test_a_mention_in_another_workflow_fails_with_file_and_line(self) -> None:
        self.put("ci.yml", MENTION)
        result = run(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(".github/workflows/ci.yml:7:", result.stdout)

    # Covers #534/AC-2.
    def test_every_mentioning_line_is_reported(self) -> None:
        self.put("ci.yml", "name: ARGOS gate\n" + MENTION)
        result = run(self.root)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".github/workflows/ci.yml:1:", result.stdout)
        self.assertIn(".github/workflows/ci.yml:8:", result.stdout)

    # Covers #534/AC-2.
    def test_a_clean_workflow_passes(self) -> None:
        self.put("ci.yml", CLEAN)
        result = run(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    # Covers #534/AC-2.
    def test_the_reviewers_own_workflow_passes(self) -> None:
        self.put("argos-x.yml", MENTION)
        self.put("Argos-review.yaml", MENTION)
        self.put("ci.yml", CLEAN)
        result = run(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    # Covers #534/AC-2.
    def test_the_yaml_extension_is_read(self) -> None:
        self.put("ci.yaml", MENTION)
        result = run(self.root)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".github/workflows/ci.yaml:7:", result.stdout)

    # Covers #534/AC-2.
    def test_a_tree_with_no_workflows_passes(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(run(Path(empty)).returncode, 0)


class Repository(unittest.TestCase):
    def holds(self, text: str, line: str) -> None:
        self.assertTrue(line in text, f"missing: {line!r}")

    # Covers #534/AC-1.
    def test_this_repository_passes(self) -> None:
        result = run(REPOSITORY)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    # Covers #534/AC-3.
    def test_the_artifact_gate_runs_the_check_and_its_test(self) -> None:
        validate = (WORKFLOWS / "validate.yml").read_text(encoding="utf-8")
        self.holds(validate, "name: artifact gate (${{ matrix.os }})")
        self.holds(validate, f"run: python3 -B {SCRIPT}\n")
        self.holds(validate, "run: python3 -B engineering/devops/hooks/test-check-workflow-isolation.py\n")

    # Covers #534/AC-3.
    def test_the_reusable_workflow_is_callable_and_runs_the_script(self) -> None:
        reusable = (WORKFLOWS / "workflow-isolation.yml").read_text(encoding="utf-8")
        for line in ("  workflow_call:\n", "      framework-ref:\n", "        required: true\n",
                     "  workflow-isolation:\n", "repository: ahrenatechnology/ahrena-framework\n",
                     "ref: ${{ inputs.framework-ref }}\n", "persist-credentials: false\n", SCRIPT):
            self.holds(reusable, line)


if __name__ == "__main__":
    unittest.main()
