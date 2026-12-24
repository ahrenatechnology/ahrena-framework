#!/usr/bin/env python3
"""Tests for pick-runner.py and the prompt-tests workflow that uses it.

The picker is pinned against every set in the tree, each of which was written
for one runner, and against a minimal set of each shape. The workflow is read
as text: it must run on a change to a set, by hand for a named set, keep the
reports, and refuse to pass silently without the credential.

Usage:
    python3 foundation/prompt-tests/test-pick-runner.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
spec = importlib.util.spec_from_file_location("pick_runner", HERE / "pick-runner.py")
pick_runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pick_runner)

WORKFLOW = (ROOT / ".github/workflows/prompt-tests.yml").read_text()

# Each set in the tree and the runner it was written for (#382).
WRITTEN_FOR = {
    "agency-directive": "run-directive.py",
    "database": "run-agent.py",
    "devops": "run-agent.py",
    "layer-builders": "run-agent.py",
    "person-facing-text": "run.py",
    "rewriting-ai-prose": "run-skill.py",
    "self-delegation-athena": "run-agent.py",
    "self-delegation-themis": "run-agent.py",
}

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool) -> None:
    results.append((name, ok))


# #382/AC-1: each changed set goes to the runner its shape calls for, and the job fails when a run fails.
for path in sorted(HERE.glob("*/cases.json")):
    want = WRITTEN_FOR.get(path.parent.name)
    if want is None:
        continue
    check(f"{path.parent.name} -> {want}", pick_runner.pick(json.loads(path.read_text())) == want)
for shape, want in [
    ({"rule": "r", "cases": [{"id": "a", "agent": "x:y"}]}, "run-agent.py"),
    ({"kind": "k", "skill": "x:y", "cases": [{"id": "a"}]}, "run-skill.py"),
    ({"kind": "k", "directive": "d", "cases": [{"id": "a"}]}, "run-directive.py"),
    ({"rule": "r", "cases": [{"id": "a"}]}, "run.py"),
    ({"rule": "r", "cases": []}, "run.py"),
]:
    check(f"shape {sorted(shape)} -> {want}", pick_runner.pick(shape) == want)
with tempfile.TemporaryDirectory() as tmp:
    f = Path(tmp) / "cases.json"
    f.write_text(json.dumps({"rule": "r", "cases": [{"id": "a", "agent": "x:y"}]}))
    out = subprocess.run([sys.executable, str(HERE / "pick-runner.py"), str(f)], capture_output=True, text=True)
    check("the CLI prints the runner", out.returncode == 0 and out.stdout.strip() == "run-agent.py")
check("the workflow runs on a change to a set", '"foundation/prompt-tests/**/cases.json"' in WORKFLOW)
check("the workflow picks with pick-runner.py", "pick-runner.py" in WORKFLOW)
check("a failed run fails the job", "|| status=1" in WORKFLOW and "exit $status" in WORKFLOW)

# #382/AC-2: the run can be started by hand for a named set.
check("workflow_dispatch with a cases input", "workflow_dispatch:" in WORKFLOW and "cases:" in WORKFLOW and "inputs.cases" in WORKFLOW)

# #382/AC-3: the report of each run is uploaded as a job artifact.
check("reports uploaded", "actions/upload-artifact@" in WORKFLOW and "path: reports/" in WORKFLOW and "--out \"reports/" in WORKFLOW)

# #382/AC-4: the credential is the org secret; a run without it is skipped and says so.
check("the org secret is the credential", "secrets.CLAUDE_CODE_OAUTH_TOKEN" in WORKFLOW)
check("without it the run warns", "if: steps.cred.outputs.present != 'true'" in WORKFLOW and "::warning::" in WORKFLOW)
check("without it nothing runs", WORKFLOW.count("steps.cred.outputs.present == 'true'") >= 4)
check("only the run and the leak check hold the token", WORKFLOW.count("CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.") == 2)
check("the CLI is pinned", "@anthropic-ai/claude-code@2." in WORKFLOW)
check("a report holding the token is refused", 'grep -rqF -- "$CLAUDE_CODE_OAUTH_TOKEN" reports/' in WORKFLOW and "retention-days: 7" in WORKFLOW)

for name, ok in results:
    print(("ok   " if ok else "FAIL ") + name)
failures = [name for name, ok in results if not ok]
print(f"{len(failures)} failure(s).")
sys.exit(1 if failures else 0)
