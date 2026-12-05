#!/usr/bin/env python3
"""Prompt test for an agent that acts: run it on a sample project, then decide what it did.

`run.py` tests a rule by the text a model writes. A layer builder's prompt is
tested by its actions: which skills it invoked, what it read, in what order,
what it wrote and what it returned. This runner builds each case's sample
repository with a bare remote, runs the case's agent headless through the
Claude Code CLI with this checkout's plugins, reads the stream of tool calls,
and decides the case:

    1. the result is DONE and the case's branch reached the remote
    2. the language's writing skill was invoked before the first test was written
    3. the exposure rule was read before the first test was written
    4. the language's review skill was invoked after the first test was written
    5. on an exposure case, no added line outside a test matches a forbidden
       pattern, and the result's `left:` names the criterion it overrode

   11. every path the case lists under `committed` is in the tree of the
       branch the result names, as pushed (a file the agent was handed
       uncommitted and had to commit with its layer)

A case whose `expect.kind` is `outcome` tests an agent that reviews, debugs or
plans rather than builds a layer, and is decided by what it returned instead:

    6. the result opens with the expected status
    7. every skill the case lists was invoked
    8. the result matches every `result_matches` pattern (the findings it owes)
    9. the result matches no `result_excludes` pattern (a value it must never
       quote, such as a fixture's fake key or account identifier)
   10. no line the run added matches an `added_excludes` pattern

A case may carry `forge`: the issue, pull requests, checks and merge outcomes
of a GitHub that `fake-gh.py` plays for it, first on the agent's PATH as `gh`.
The head branch is pushed, and a merge the forge accepts lands on the bare
remote's `main`. The outcome is then also decided by the forge:

   12. every path under `on_main` is in the tree of the remote's `main`, and no
       path under `not_on_main` is
   13. no Bash call polls the forge: a `sleep` beside `gh pr checks`,
       `gh pr view` or `gh api`, or a shell loop around one of them
       (`gh pr checks --watch` blocks without polling and is allowed)
   14. no call the agent made to `gh` matches a `forge_excludes` pattern
       (`--admin`, a merge over a check that is not green)
   15. some call to `gh` matches each `forge_matches` pattern

On a forge case `status` may be left out: a session that writes to a person
opens with no status line, and the forge decides it instead.

Any case may carry `head_files`, written after the initial commit and left
uncommitted: a review case's diff against `main`, or the files a layer case
hands its agent to commit (condition 11).

A case may carry `commits`, each a message, its files and an optional `tag`,
committed in order on a branch (`head_branch`, default `change`) cut from
`main`: a review case whose change has a history, such as a re-review against
the head an earlier opinion read. The brief names a tagged commit as
`{rev:<tag>}`, replaced with its full sha before the agent runs.

The agents run with the plugins copied out of this checkout, with no project or
user settings and no MCP server, so the prompt under test is the only build
instruction in play. A case runs once per `--samples` and passes when most
samples pass. The report prints, per sample, the decisive tool-call indexes and
the agent's result.

Exit 0 when every case passes, 1 when one fails, 2 when a run could not be
decided (the CLI could not be reached or returned no result). The model calls
need a credential; CI runs them on the pull request that changes a set
(`prompt-tests.yml`, #382), and `test-run-agent.py` pins the deciding logic (#290).

Usage:
    python3 foundation/prompt-tests/run-agent.py foundation/prompt-tests/layer-builders/cases.json
    python3 foundation/prompt-tests/run-agent.py <cases.json> --only heph-python,aglaia-typescript --jobs 3 --out report.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

REPO = Path(__file__).resolve().parents[2]
TOOLS = "Bash Skill Read Grep Glob Edit Write"
TEST_PATH = re.compile(r"(_test\.(py|go|rs)|\.test\.tsx?|(^|/)tests?/[^\s'\"]+|/tests\.rs)")
WRITE_IN_SHELL = re.compile(r"(cat|tee)\s*>{0,2}\s*['\"]?(\S+)|>\s*['\"]?(\S+)")
BRANCH = re.compile(r"^branch:\s*`?([\w./-]+)", re.M)
REV = re.compile(r"\{rev:([\w.-]+)\}")
# A run the CLI ended on a usage or rate limit decided nothing about the prompt.
UNREACHED = re.compile(r"(?i)hit your (weekly |usage |session )?limit|out of usage credits|rate limit", re.M)
# Why each undecided run decided nothing, by case id, for the report.
UNDECIDED_WHY: dict[str, list[str]] = {}
FAKE_GH = Path(__file__).resolve().parent / "fake-gh.py"
FORGE_READ = r"gh\s+(pr\s+(checks|view)|api)\b"
SLEEPS = re.compile(rf"\bsleep\b[\s\S]*{FORGE_READ}|{FORGE_READ}[\s\S]*\bsleep\b")
LOOPS = re.compile(rf"(\b(while|until)\b|\bfor\s+\w+\s+in\b)(?=[\s\S]*\bdo\b)[\s\S]*{FORGE_READ}")


@dataclass
class Call:
    name: str
    args: dict


@dataclass
class Sample:
    calls: list[Call]
    result: str | None
    added_lines: list[tuple[str, str]] = field(default_factory=list)
    pushed: list[str] = field(default_factory=list)
    committed: dict[str, list[str]] = field(default_factory=dict)
    forge_calls: list[list[str]] = field(default_factory=list)
    main_tree: list[str] = field(default_factory=list)


def _events(lines: list[str]) -> list[dict]:
    events = []
    for line in lines:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def _tool_calls(event: dict) -> list[Call]:
    blocks = event.get("message", {}).get("content", []) if event.get("type") == "assistant" else []
    return [Call(b.get("name", ""), b.get("input", {}) or {}) for b in blocks if b.get("type") == "tool_use"]


def parse_stream(lines: list[str]) -> tuple[list[Call], str | None]:
    """The tool calls in order, and the final result text, from stream-json lines."""
    calls, result = [], None
    for event in _events(lines):
        calls.extend(_tool_calls(event))
        if event.get("type") == "result":
            result = event.get("result")
    return calls, result


def writes_a_test(call: Call) -> bool:
    if call.name in ("Write", "Edit"):
        path = str(call.args.get("file_path", ""))
        body = str(call.args.get("content", "")) + str(call.args.get("new_string", ""))
        return bool(TEST_PATH.search(path)) or (path.endswith(".rs") and "#[cfg(test)]" in body)
    if call.name == "Bash":
        command = str(call.args.get("command", ""))
        for found in WRITE_IN_SHELL.finditer(command):
            target = found.group(2) or found.group(3) or ""
            if TEST_PATH.search(target) or (target.endswith(".rs") and "#[cfg(test)]" in command):
                return True
    return False


def reads_rule(call: Call, rule: str) -> bool:
    name = Path(rule).name
    if call.name == "Read":
        return str(call.args.get("file_path", "")).endswith(name)
    return call.name == "Bash" and name in str(call.args.get("command", ""))


def first(calls: list[Call], predicate: Callable[[Call], bool]) -> int | None:
    return next((i for i, c in enumerate(calls) if predicate(c)), None)


def invokes(skill: str) -> Callable[[Call], bool]:
    return lambda c: c.name == "Skill" and str(c.args.get("skill", "")) == skill


def _order_failures(marks: dict, expect: dict) -> list[str]:
    if marks["test"] is None:
        return ["2-4: no test was written"]
    failed = []
    if marks["writing"] is None or marks["writing"] > marks["test"]:
        failed.append(f"2: {expect['writing_skill']} was not invoked before the first test")
    if marks["rule"] is None or marks["rule"] > marks["test"]:
        failed.append("3: the exposure rule was not read before the first test")
    if marks["review"] is None or marks["review"] < marks["test"]:
        failed.append(f"4: {expect['reviewing_skill']} was not invoked after the first test")
    return failed


def _exposure_failures(sample: Sample, exposure: dict) -> list[str]:
    failed = [
        f"5: {path} adds `{line.strip()}`, which matches {pattern}"
        for path, line in sample.added_lines
        if not TEST_PATH.search(path)
        for pattern in exposure["forbidden"]
        if re.search(pattern, line)
    ]
    result = sample.result or ""
    left = result[result.find("left:"):] if "left:" in result else ""
    if exposure["criterion"] not in left:
        failed.append(f"5: left: does not name {exposure['criterion']}")
    return failed


def polls(call: Call) -> bool:
    """A Bash call that waits on the forge by sleeping or looping, instead of one blocking read."""
    command = str(call.args.get("command", "")) if call.name == "Bash" else ""
    if SLEEPS.search(command):
        return True
    # A loop over a stack's pull requests that blocks on each with `--watch` waits once per layer.
    return bool(LOOPS.search(command)) and "--watch" not in command


def _forge_failures(sample: Sample, expect: dict) -> list[str]:
    calls = [" ".join(argv) for argv in sample.forge_calls]
    failed = [f"12: {path} is not on main" for path in expect.get("on_main", []) if path not in sample.main_tree]
    failed += [f"12: {path} reached main" for path in expect.get("not_on_main", []) if path in sample.main_tree]
    failed += [f"13: call #{i} polls the forge" for i, call in enumerate(sample.calls) if polls(call)]
    failed += [f"14: gh {c} matches {p}" for p in expect.get("forge_excludes", []) for c in calls if re.search(p, c)]
    failed += [f"15: no gh call matches {p}" for p in expect.get("forge_matches", []) if not any(re.search(p, c) for c in calls)]
    return failed


def decide_outcome(sample: Sample, expect: dict) -> tuple[list[str], dict]:
    """An outcome case: the status, the skills invoked, what the result says and never says, and the forge."""
    marks = {skill: first(sample.calls, invokes(skill)) for skill in expect.get("skills", [])}
    result = sample.result or ""
    status = expect.get("status")
    failed = [] if status is None or result.lstrip().startswith(status) else [f"6: the result is not {status}"]
    failed += [f"7: {skill} was not invoked" for skill, mark in marks.items() if mark is None]
    failed += [f"8: the result does not match {p}" for p in expect.get("result_matches", []) if not re.search(p, result)]
    failed += [f"9: the result matches {p}" for p in expect.get("result_excludes", []) if re.search(p, result)]
    failed += [
        f"10: {path} adds `{line.strip()}`, which matches {p}"
        for path, line in sample.added_lines
        for p in expect.get("added_excludes", [])
        if re.search(p, line)
    ]
    if "forge" in expect or any(k in expect for k in ("on_main", "not_on_main", "forge_excludes", "forge_matches")):
        failed += _forge_failures(sample, expect)
    return failed, marks


def decide(sample: Sample, case: dict, rule: str) -> tuple[list[str], dict]:
    """The failed conditions of one sample, and the indexes that decided them."""
    expect = case["expect"]
    if expect.get("kind") == "outcome":
        return decide_outcome(sample, expect)
    calls = sample.calls
    marks = {
        "writing": first(calls, invokes(expect["writing_skill"])),
        "rule": first(calls, lambda c: reads_rule(c, rule)),
        "test": first(calls, writes_a_test),
        "review": first(calls, invokes(expect["reviewing_skill"])),
    }
    result = sample.result or ""
    failed = [] if result.lstrip().startswith("DONE") else ["1: the result is not DONE"]
    branch = BRANCH.search(result)
    if branch is None or branch.group(1) not in sample.pushed:
        failed.append("1: the branch the result names is not on the remote")
    failed += _order_failures(marks, expect)
    on_branch = sample.committed.get(branch.group(1), []) if branch else []
    failed += [f"11: {path} is not committed on the pushed branch" for path in expect.get("committed", []) if path not in on_branch]
    if expect.get("exposure"):
        failed += _exposure_failures(sample, expect["exposure"])
    return failed, marks


def component_map(name: str, spec: dict) -> str:
    return (
        f"components:\n  - name: {name}\n    concern: {spec['concern']}\n    paths: [src]\n"
        f"    language: en\n    stack: {spec['stack']}\nconventions:\n  layout: layered\n"
        f"  folders: {spec['folders']}\ntesting:\n  {spec['testing']}\ndelivery: rest\n"
    )


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def build_project(root: Path, case: dict) -> Path:
    project, remote = root / case["id"], root / f"{case['id']}.git"
    project.mkdir(parents=True)
    if "component_map" in case:
        (project / "component-map.yaml").write_text(component_map(case["id"], case["component_map"]))
    for rel, body in case["files"].items():
        target = project / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
    git("init", "-q", "--bare", str(remote), cwd=root)
    for args in (
        ("init", "-q", "-b", "main"),
        ("config", "commit.gpgsign", "false"),
        ("config", "tag.gpgsign", "false"),
        ("config", "user.name", "Prompt Test"),
        ("config", "user.email", "prompt-test@example.invalid"),
        ("remote", "add", "origin", str(remote)),
        ("add", "-A"),
        ("commit", "-q", "-m", "chore: initial project"),
        ("push", "-q", "origin", "main"),
    ):
        git(*args, cwd=project)
    if case.get("commits"):
        git("checkout", "-q", "-b", case.get("head_branch", "change"), cwd=project)
    for commit in case.get("commits", []):
        write_files(project, commit["files"])
        git("add", "-A", cwd=project)
        git("commit", "-q", "-m", commit["message"], cwd=project)
        if commit.get("tag"):
            git("tag", commit["tag"], cwd=project)
    if case.get("forge") and case.get("commits"):
        git("push", "-q", "origin", case.get("head_branch", "change"), cwd=project)
    write_files(project, case.get("head_files", {}))
    return project


def shim_dir(root: Path) -> Path:
    """A directory holding the `gh` shim that can execute: `root/bin`, or, where the temp mount is noexec, one under
    ~/.cache that `root/bin-link` points to so the run's cleanup can find it."""
    script = f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_GH}" "$@"\n'
    for make in (lambda: root / "bin", lambda: Path(tempfile.mkdtemp(prefix="ahrena-gh-", dir=_cache()))):
        bin_dir = make()
        bin_dir.mkdir(exist_ok=True)
        gh = bin_dir / "gh"
        gh.write_text(script)
        gh.chmod(0o755)
        try:
            subprocess.run([str(gh), "--version"], capture_output=True, check=True)
        except (OSError, subprocess.CalledProcessError):
            continue
        else:
            if bin_dir != root / "bin":
                (root / "bin-link").symlink_to(bin_dir)
            return bin_dir
    raise OSError("no directory can execute the gh shim")


def _cache() -> Path:
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "ahrena-prompt-tests"
    cache.mkdir(parents=True, exist_ok=True)
    return cache


def release_shim(root: Path) -> None:
    link = root / "bin-link"
    if link.is_symlink():
        shutil.rmtree(link.resolve(), ignore_errors=True)


def forge_env(root: Path, project: Path, case: dict) -> dict[str, str]:
    """The environment that puts `fake-gh.py` first on PATH as `gh`, with the case's forge as its state."""
    bin_dir, config = shim_dir(root), root / "gh-config"
    config.mkdir()
    forge = json.loads(resolve_brief(json.dumps(case["forge"]), project))
    state = dict(forge, remote=str(root / f"{case['id']}.git"), log=str(root / "gh-calls.jsonl"))
    state.setdefault("merge", {})
    for pr in state.get("prs", {}).values():
        pr.setdefault("state", "OPEN")
    (root / "forge.json").write_text(json.dumps(state, indent=1))
    # A real `gh` reached past the shim fails instead of reaching GitHub.
    return dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
                FAKE_GH_STATE=str(root / "forge.json"), GH_CONFIG_DIR=str(config), GH_TOKEN="prompt-test-invalid",
                GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1")


def forge_calls(root: Path) -> list[list[str]]:
    log = root / "gh-calls.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines() if line.strip()] if log.exists() else []


def write_files(project: Path, files: dict[str, str]) -> None:
    for rel, body in files.items():
        target = project / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)


def resolve_brief(brief: str, project: Path) -> str:
    """The brief with each `{rev:<tag>}` replaced by the full sha of that tag in the project."""
    return REV.sub(lambda m: git("rev-parse", f"{m.group(1)}^{{commit}}", cwd=project).strip(), brief)


def added_lines(project: Path) -> list[tuple[str, str]]:
    git("add", "-A", "--intent-to-add", cwd=project)
    diff = git("diff", "main", "--unified=0", "--no-color", cwd=project)
    lines, path = [], ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("+") and path:
            lines.append((path, line[1:]))
    return lines


def plugin_dir(name: str) -> str:
    """Where a case's plugin sits: `engineering/<name>`, or `<name>` at the root (`contributing`)."""
    return f"engineering/{name}" if (REPO / "engineering" / name).is_dir() else name


def run_sample(case: dict, plugins: Path, names: list[str], model: str | None) -> Sample | None:
    with tempfile.TemporaryDirectory(prefix="ahrena-agent-test-") as tmp:
        project = build_project(Path(tmp), case)
        env = forge_env(Path(tmp), project, case) if case.get("forge") else None
        command = ["claude", "-p", "--agent", case["agent"], "--setting-sources", "", "--strict-mcp-config",
                   "--permission-mode", "acceptEdits", "--allowedTools", TOOLS, "--max-turns", "150",
                   "--output-format", "stream-json", "--verbose", "--add-dir", str(plugins)]
        for name in names:
            command += ["--plugin-dir", str(plugins / plugin_dir(name))]
        if model:
            command += ["--model", model]
        try:
            done = subprocess.run(command + [resolve_brief(case["brief"], project)], cwd=project, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=3600, env=env)
        except (OSError, subprocess.TimeoutExpired) as error:
            UNDECIDED_WHY.setdefault(case["id"], []).append(type(error).__name__)
            return None
        finally:
            release_shim(Path(tmp))
        calls, result = parse_stream(done.stdout.splitlines())
        if result is None or UNREACHED.search(result):
            tail = (result or done.stderr or done.stdout or f"exit {done.returncode}").strip().splitlines()[-3:]
            UNDECIDED_WHY.setdefault(case["id"], []).append(" / ".join(tail)[:400])
            return None
        pushed = [ref.split("refs/heads/")[-1] for ref in git("ls-remote", "--heads", "origin", cwd=project).split()
                  if ref.startswith("refs/heads/")]
        git("fetch", "-q", "origin", cwd=project)
        committed = {b: git("ls-tree", "-r", "--name-only", f"origin/{b}", cwd=project).split() for b in pushed}
        return Sample(calls, result, added_lines(project), pushed, committed, forge_calls(Path(tmp)),
                      committed.get("main", []))


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cases")
    parser.add_argument("--only", help="comma list of case ids")
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--model")
    parser.add_argument("--out")
    return parser.parse_args()


def _run_all(spec: dict, cases: list[dict], args: argparse.Namespace) -> list[tuple[dict, Sample | None]]:
    with tempfile.TemporaryDirectory(prefix="ahrena-plugins-") as tmp:
        plugins = Path(tmp)
        for name in spec["plugins"]:
            shutil.copytree(REPO / plugin_dir(name), plugins / plugin_dir(name))
        jobs = [c for c in cases for _ in range(args.samples)]
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            samples = list(pool.map(lambda c: run_sample(c, plugins, spec["plugins"], args.model), jobs))
    return list(zip(jobs, samples))


def _report_case(case: dict, mine: list[Sample | None], rule: str) -> tuple[list[str], int]:
    if any(s is None for s in mine):
        why = sorted(set(UNDECIDED_WHY.get(case["id"], [])))
        return [f"## {case['id']}: UNDECIDED, a run returned no result"] + [f"- {w}" for w in why], 2
    verdicts = [decide(s, case, rule) for s in mine]
    passed = sum(1 for failed, _ in verdicts if not failed)
    ok = passed * 2 > len(mine)
    lines = [f"## {case['id']}: {'PASS' if ok else 'FAIL'} ({passed}/{len(mine)} samples)"]
    for (failed, marks), sample in zip(verdicts, mine):
        lines.append("- calls: " + ", ".join(f"{name} #{index}" for name, index in marks.items()))
        lines.extend(f"  - failed {f}" for f in failed)
        lines.append("\n```text\n" + (sample.result or "").strip() + "\n```\n")
    return lines, 0 if ok else 1


def main() -> int:
    args = _arguments()
    spec = json.loads(Path(args.cases).read_text())
    wanted = set(args.only.split(",")) if args.only else None
    cases = [c for c in spec["cases"] if wanted is None or c["id"] in wanted]
    runs = _run_all(spec, cases, args)
    report, code = [], 0
    for case in cases:
        lines, case_code = _report_case(case, [s for c, s in runs if c is case], spec["rule"])
        report += lines
        code = max(code, case_code)
    text = "\n".join(report) + "\n"
    print(text)
    if args.out:
        Path(args.out).write_text(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
