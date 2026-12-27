#!/usr/bin/env python3
"""Tests for pick-runner.py and the prompt-tests workflow that uses it.

The picker is pinned against every set in the tree, each of which was written
for one runner, and against a minimal set of each shape. The workflow is read
as text: it must run on a change to a set, by hand for a named set, keep the
reports, and refuse to pass silently without the credential. Its job `run` is
a required check, so it must report on every pull request (#473).

Usage:
    python3 foundation/prompt-tests/test-pick-runner.py
"""

from __future__ import annotations

import importlib.util
import json
import os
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
check("the workflow picks the changed sets", "-- 'foundation/prompt-tests/**/cases.json'" in WORKFLOW)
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


def step_script(name: str) -> str:
    """The `run: |` block of the step called `name`, dedented; empty when there is no such step."""
    lines = WORKFLOW.splitlines()
    if f"      - name: {name}" not in lines:
        return ""
    start = lines.index(f"      - name: {name}")
    at = next(i for i in range(start, len(lines)) if lines[i].strip() == "run: |")
    body = []
    for line in lines[at + 1:]:
        if line.strip() and not line.startswith(" " * 10):
            break
        body.append(line[10:])
    return "\n".join(body) + "\n"


def picked(files: dict[str, str]) -> str:
    """The sets the pick step chooses for a pull request that writes `files`."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        git = ["git", "-C", tmp, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git[:3], "init", "-q"], check=True)
        (repo / "README.md").write_text("base\n")
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "base"], check=True)
        base = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        for rel, text in files.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "head"], check=True)
        head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        output = repo / "github-output"
        env = {"PATH": os.environ["PATH"], "INPUT_CASES": "", "BASE": base, "HEAD": head, "GITHUB_OUTPUT": str(output)}
        subprocess.run(["bash", "-e", "-c", step_script("Pick the sets to run")], cwd=tmp, env=env, check=True, capture_output=True)
        return output.read_text().split("sets=", 1)[1].strip()


# #473/AC-1: the job reports on every pull request, and passes at once, saying so, when no set changed.
on_block = WORKFLOW.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
pull_request = on_block.split("pull_request:", 1)[1].split("workflow_dispatch:", 1)[0]
check("#473/AC-1: pull_request has no paths filter", "paths:" not in pull_request and "paths-ignore:" not in pull_request)
check("#473/AC-1: the required job is still named run", "\njobs:\n  run:\n" in WORKFLOW)
check("#473/AC-1: the job has no condition that would leave it skipped", "\n    if:" not in WORKFLOW.split("\n  run:\n", 1)[1])
check("#473/AC-1: a pull request that changes no set picks none", picked({"docs/notes.md": "x\n"}) == "")
no_set = step_script("Pass when no set changed")
check("#473/AC-1: with no set the run says no set changed",
      "if: steps.sets.outputs.sets == ''" in WORKFLOW and "No prompt-test set changed" in no_set and "exit 1" not in no_set)
check("#473/AC-1: with no set nothing calls the model",
      all("steps.sets.outputs.sets != ''" in WORKFLOW.split(f"      - name: {step}", 1)[1].split("\n      - ", 1)[0]
          for step in ("Skip without the credential", "Install the Claude Code CLI", "Run the sets")))
# A pull request that changes a set still runs it, as before (#473, checked by review).
check("a pull request that changes a set picks it",
      picked({"foundation/prompt-tests/x/cases.json": "{}\n", "docs/notes.md": "x\n"}) == "foundation/prompt-tests/x/cases.json")

for name, ok in results:
    print(("ok   " if ok else "FAIL ") + name)
failures = [name for name, ok in results if not ok]
print(f"{len(failures)} failure(s).")
sys.exit(1 if failures else 0)
