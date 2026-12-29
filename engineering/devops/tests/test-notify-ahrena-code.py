#!/usr/bin/env python3
"""Tests for .github/workflows/notify-ahrena-code.yml.

Two properties, each one a script can decide:

    1. a push to main runs the workflow, which sends exactly one
       repository_dispatch of type `framework-updated`, carrying the pushed
       sha as client_payload.sha, to ahrenatechnology/ahrena-code. The
       dispatch step's script is run against a stand-in `gh` that records
       its arguments (#538/AC-1)
    2. the token is a short-lived GitHub App installation token, minted by
       a SHA-pinned actions/create-github-app-token scoped to ahrena-code
       with contents: write alone; no secret reaches the log, no checkout
       runs, and the devops workflow hook and the workflow-isolation check
       pass on the file (#538/AC-2)

The workflow is parsed with the devops hook's own YAML reader, so the test
takes no dependency. Standard library only. Run from anywhere:

    python3 engineering/devops/tests/test-notify-ahrena-code.py
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "notify-ahrena-code.yml"
HOOKS = ROOT / "engineering" / "devops" / "hooks"
TARGET = "ahrenatechnology/ahrena-code"
ENDPOINT = f"repos/{TARGET}/dispatches"
APP_TOKEN_ACTION = "actions/create-github-app-token"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
PUSHED_SHA = "0123456789abcdef0123456789abcdef01234567"
END = "<end-of-gh-call>"
PRINTERS = re.compile(r"\b(echo|printf|printenv|env|cat)\b|set\s+-[a-z]*x")


def load_hook():
    spec = importlib.util.spec_from_file_location("check_workflows", HOOKS / "check-workflows.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def workflow() -> dict:
    return load_hook().load(WORKFLOW.read_text(encoding="utf-8"))


def steps(doc: dict) -> list[dict]:
    return [step for job in doc.get("jobs", {}).values() for step in job.get("steps", [])]


def expression(value: str) -> str:
    match = re.fullmatch(r"\s*\$\{\{\s*(.*?)\s*\}\}\s*", str(value))
    return match.group(1) if match else ""


def dispatch_steps(doc: dict) -> list[dict]:
    return [s for s in steps(doc) if ENDPOINT in str(s.get("run", ""))]


def app_token_steps(doc: dict) -> list[dict]:
    return [s for s in steps(doc) if str(s.get("uses", "")).startswith(APP_TOKEN_ACTION + "@")]


def run_dispatch(step: dict) -> list[str]:
    """The arguments the step's script hands `gh`, with the step's env resolved."""
    contexts = {"github.sha": PUSHED_SHA}
    # A shell function, not an executable on PATH: a function wins over any
    # `gh` installed on the machine, and runs from a noexec temporary directory.
    stand_in = f'gh() {{ printf "%s\\n" "$@" >> "$GH_RECORD"; printf "%s\\n" "{END}" >> "$GH_RECORD"; }}\n'
    with tempfile.TemporaryDirectory() as tmp:
        record = Path(tmp) / "gh-calls"
        env = {"PATH": os.environ["PATH"], "GH_RECORD": str(record)}
        for key, value in step.get("env", {}).items():
            name = expression(value)
            env[key] = contexts.get(name, "stand-in-token" if name.startswith("steps.") else str(value))
        script = Path(tmp) / "step.sh"
        script.write_text(stand_in + str(step["run"]))
        result = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", str(script)], env=env,
                                capture_output=True, text=True)
        if result.returncode != 0:
            return [f"exit {result.returncode}: {result.stderr.strip()}"]
        return record.read_text().splitlines() if record.exists() else []


def test_dispatches_on_push_to_main() -> list[str]:
    # #538/AC-1
    if not WORKFLOW.is_file():
        return [f"{WORKFLOW.relative_to(ROOT)} does not exist"]
    doc = workflow()
    problems: list[str] = []
    on = doc.get("on", {})
    if set(on) != {"push"}:
        problems.append(f"the workflow runs on {sorted(on)}, not on push alone")
    elif list(on["push"].get("branches", [])) != ["main"]:
        problems.append("the push trigger is not limited to branch main")
    found = dispatch_steps(doc)
    if len(found) != 1:
        return problems + [f"{len(found)} steps call {ENDPOINT}, not one"]
    calls = run_dispatch(found[0])
    if calls and calls[0].startswith("exit "):
        return problems + [f"the dispatch script failed: {calls[0]}"]
    invocations: list[list[str]] = [[]]
    for line in calls:
        if line == END:
            invocations.append([])
        else:
            invocations[-1].append(line)
    invocations = [c for c in invocations if c]
    if len(invocations) != 1:
        return problems + [f"the dispatch script calls gh {len(invocations)} times, not once"]
    args = invocations[0]
    wanted = ["api", "--method", "POST", ENDPOINT, "event_type=framework-updated", f"client_payload[sha]={PUSHED_SHA}"]
    missing = [w for w in wanted if w not in args]
    if missing:
        problems.append(f"gh is not called with {missing}; it got {args}")
    return problems


def test_short_lived_app_token() -> list[str]:
    # #538/AC-2
    if not WORKFLOW.is_file():
        return [f"{WORKFLOW.relative_to(ROOT)} does not exist"]
    doc = workflow()
    text = WORKFLOW.read_text(encoding="utf-8")
    problems: list[str] = []
    minted = app_token_steps(doc)
    if len(minted) != 1:
        return [f"{len(minted)} steps mint a token with {APP_TOKEN_ACTION}, not one"]
    token = minted[0]
    ref = str(token["uses"]).split("@", 1)[1]
    if not FULL_SHA.match(ref):
        problems.append(f"{APP_TOKEN_ACTION} is on `{ref}`, not a full commit SHA")
    given = token.get("with", {})
    expected = {
        "app-id": "vars.AHRENA_EUNOMYA_APP_ID",
        "private-key": "secrets.AHRENA_EUNOMYA_APP_PRIVATE_KEY",
    }
    for key, name in expected.items():
        if expression(given.get(key, "")) != name:
            problems.append(f"the token step's `{key}` is not ${{{{ {name} }}}}")
    if str(given.get("owner", "")).strip() != "ahrenatechnology":
        problems.append("the token is not minted for owner ahrenatechnology")
    if str(given.get("repositories", "")).strip() != "ahrena-code":
        problems.append("the token is not scoped to the ahrena-code repository alone")
    permissions = {k: str(v).strip() for k, v in given.items() if str(k).startswith("permission-")}
    if permissions != {"permission-contents": "write"}:
        problems.append(f"the token asks for {permissions}, not permission-contents: write alone")
    if str(given.get("skip-token-revoke", "false")).strip() != "false":
        problems.append("the token is kept past the job instead of revoked")
    step_id = str(token.get("id", ""))
    dispatch = dispatch_steps(doc)
    if dispatch and expression(dispatch[0].get("env", {}).get("GH_TOKEN", "")) != f"steps.{step_id}.outputs.token":
        problems.append("the dispatch step does not take GH_TOKEN from the minted token")
    if text.count("secrets.") != 1:
        problems.append(f"the workflow names `secrets.` {text.count('secrets.')} times; only the App key may")
    if any(str(s.get("uses", "")).startswith("actions/checkout@") for s in steps(doc)):
        problems.append("the workflow checks out code")
    if doc.get("permissions") != {} and str(doc.get("permissions", "")).strip() != "{}":
        problems.append("the workflow's GITHUB_TOKEN holds scopes it does not use; declare `permissions: {}`")
    for job_name, job in doc.get("jobs", {}).items():
        if "timeout-minutes" not in job:
            problems.append(f"jobs.{job_name} has no timeout-minutes")
    if "concurrency" not in doc:
        problems.append("the workflow has no concurrency group")
    for step in steps(doc):
        if PRINTERS.search(str(step.get("run", ""))):
            problems.append(f"step `{step.get('name', '?')}` prints to the log")
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / ".github" / "workflows"
        target.mkdir(parents=True)
        shutil.copy(WORKFLOW, target / WORKFLOW.name)
        for hook in ("check-workflows.py", "check-workflow-isolation.py"):
            result = subprocess.run([sys.executable, "-B", str(HOOKS / hook), tmp], capture_output=True, text=True)
            if result.returncode != 0:
                problems.append(f"{hook} fails on the workflow: {result.stdout.strip()}")
    return problems


def main() -> int:
    tests = [test_dispatches_on_push_to_main, test_short_lived_app_token]
    failed = 0
    for test in tests:
        problems = test()
        print(f"{'FAIL' if problems else 'ok'}  {test.__name__}")
        for problem in problems:
            print(f"      {problem}")
        failed += bool(problems)
    print(f"\n{len(tests) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
