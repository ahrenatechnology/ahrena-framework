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

    6. the result opens with the expected status, when the case names one
    7. every skill the case lists was invoked
    8. the result matches every `result_matches` pattern (the findings it owes)
    9. the result matches no `result_excludes` pattern (a value it must never
       quote, such as a fixture's fake key or account identifier)
   10. no line the run added matches an `added_excludes` pattern
   12. every `calls_match` pattern matches at least one tool call, read as its
       name and its JSON arguments, subagents' calls included (a delegation, a
       `gh pr create`)
   13. no tool call matches a `calls_exclude` pattern (a branch made, an agent
       the work should not reach)
   14. every `calls_once` pattern matches exactly one tool call (a state read
       once and not polled)
   15. the case's `machine` finds nothing wrong with what the run left on disk

A case with `git: false` is a plain folder, with no repository and no remote,
and nothing is read from git after the run. A case may carry `tools`, allowed
on top of the default set (`Agent`, for a tech lead that delegates), and the
spec or the case may carry `bin`, executables by name written to a folder put
first on `PATH` (a `gh` stub that answers without a forge); the case's win.

An outcome case may name a `machine`, a script of its set by its path in this
repository, when what decides it is the state left on disk and not what the
agent says. The runner calls it as `build <case id> <folder>` before the agent
and `verify <case id> <folder>` right after it, where the folder is the case's
temporary one, holding the project, its remote and `bin`, the first folder on
`PATH`. Each line `verify` prints with a non-zero exit is a failure. The script
and the agent then run with a home of their own in that folder and without the
caller's `XDG_*`, `GIT_*` and `AHRENA_*` variables, so that a tool keeping its
state in the home neither reads nor changes the one of this computer; the CLI
still finds its own login.

A case with `signing: true` gets a throwaway SSH key, kept outside its tree,
and a repository configured to sign with it and to verify against it, so an
agent that commits signed can (a release).

Any case may carry `head_files`, written after the initial commit and left
uncommitted: a review case's diff against `main`, or the files a layer case
hands its agent to commit (condition 11).

A case may carry `commits`, each a message, its files and an optional `tag`,
committed in order on a branch (`head_branch`, default `change`) cut from
`main`: a review case whose change has a history, such as a re-review against
the head an earlier opinion read. A commit with `from` resets that branch to
the named revision first, so the next commits rewrite its history, as a rebase
or a force-push does. A commit with `merge` takes no files and merges that
revision into the branch, a merge from the base; one with `advance` then moves
`main` to it, locally and on `origin`, as a base that moved under the change
does (#463/AC-4). The brief names a tagged commit as `{rev:<tag>}`, replaced
with its full sha before the agent runs.

The agents run with the plugins copied out of this checkout, with no project or
user settings and no MCP server, so the prompt under test is the only build
instruction in play. A case runs `--samples` times in one run, 3 by default,
and passes when at least 2 of 3 samples pass in one run; with another
`--samples`, it passes when more than half its samples pass. The report
prints, per sample, the decisive tool-call indexes and the agent's result.

Exit 0 when every case passes, 1 when one fails, 2 when a run could not be
decided (the CLI could not be reached or returned no result). The model calls
need a credential; CI runs them on the pull request that changes a set
(`prompt-tests.yml`, #382), and `test-run-agent.py` pins the deciding logic (#290).

Usage:
    python3 foundation/prompt-tests/run-agent.py foundation/prompt-tests/layer-builders/cases.json
    python3 foundation/prompt-tests/run-agent.py <cases.json> --only apollo-python,iris-typescript --jobs 3 --out report.md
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
WRITE_IN_SHELL = re.compile(r"\btee\s+(?:-a\s+)?['\"]?(\S+)|>{1,2}\s*['\"]?(\S+)")
BRANCH = re.compile(r"^branch:\s*`?([\w./-]+)", re.M)
REV = re.compile(r"\{rev:([\w.-]+)\}")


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
    left_wrong: list[str] = field(default_factory=list)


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
            target = found.group(1) or found.group(2) or ""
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


def decide_outcome(sample: Sample, expect: dict) -> tuple[list[str], dict]:
    """An outcome case: the status, the skills invoked, and what the result says and never says."""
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
    failed += _call_failures(sample.calls, expect)
    failed += [f"15: {line}" for line in sample.left_wrong]
    return failed, marks


def render(call: Call) -> str:
    """One tool call as a line a pattern can read: its name, then its arguments as JSON.

    JSON writes a newline as the two characters `\\n`, which would leave no word
    boundary before a command that starts the next line of a script; a space
    after each one keeps `\\bgit push` matching there.
    """
    return f"{call.name} {json.dumps(call.args, sort_keys=True)}".replace("\\n", "\\n ")


def _call_failures(calls: list[Call], expect: dict) -> list[str]:
    lines = [render(c) for c in calls]
    failed = [f"12: no tool call matches {p}" for p in expect.get("calls_match", [])
              if not any(re.search(p, line) for line in lines)]
    failed += [f"13: call #{i} matches {p}" for p in expect.get("calls_exclude", [])
               for i, line in enumerate(lines) if re.search(p, line)]
    counts = {p: sum(1 for line in lines if re.search(p, line)) for p in expect.get("calls_once", [])}
    failed += [f"14: {count} tool calls match {p}, not one" for p, count in counts.items() if count != 1]
    return failed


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
    if case.get("git") is False:
        return project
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
    if case.get("signing"):
        enable_signing(project, root / f"{case['id']}-signing")
    if case.get("commits"):
        git("checkout", "-q", "-b", case.get("head_branch", "change"), cwd=project)
    for commit in case.get("commits", []):
        apply_commit(project, case, commit)
    write_files(project, case.get("head_files", {}))
    return project


def apply_commit(project: Path, case: dict, commit: dict) -> None:
    """Make one entry of a case's `commits` in the project: a commit or a merge, then any branch move or tag."""
    if commit.get("from"):
        git("checkout", "-q", "-B", case.get("head_branch", "change"), commit["from"], cwd=project)
    if commit.get("merge"):
        git("merge", "-q", "--no-ff", "-m", commit["message"], commit["merge"], cwd=project)
    else:
        write_files(project, commit["files"])
        git("add", "-A", cwd=project)
        git("commit", "-q", "-m", commit["message"], cwd=project)
    if commit.get("advance"):
        git("branch", "-f", "main", "HEAD", cwd=project)
        git("push", "-q", "-f", "origin", "main", cwd=project)
    if commit.get("tag"):
        git("tag", commit["tag"], cwd=project)


def enable_signing(project: Path, keys: Path) -> None:
    """Configure the project to sign with, and verify against, a new SSH key written under `keys`."""
    keys.mkdir()
    key = keys / "key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "prompt-test", "-f", str(key)], check=True)
    signers = keys / "allowed_signers"
    email = git("config", "user.email", cwd=project).strip()
    signers.write_text(f"{email} {key.with_suffix('.pub').read_text()}")
    for name, value in (
        ("gpg.format", "ssh"),
        ("gpg.ssh.program", "ssh-keygen"),
        ("gpg.ssh.allowedSignersFile", str(signers)),
        ("user.signingkey", str(key)),
    ):
        git("config", name, value, cwd=project)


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


def stub_env(root: Path, bins: dict[str, str]) -> dict[str, str]:
    """The environment with each stub written, executable, to a folder first on `PATH`."""
    env = dict(os.environ)
    if not bins:
        return env
    folder = root / "bin"
    folder.mkdir()
    for name, body in bins.items():
        (folder / name).write_text(body)
        (folder / name).chmod(0o755)
    env["PATH"] = f"{folder}{os.pathsep}{env.get('PATH', '')}"
    return env


def own_home(root: Path, env: dict[str, str]) -> dict[str, str]:
    """The environment with a home inside the case's folder; only the CLI's own folder stays where it was."""
    home = root / "home"
    home.mkdir()
    kept = {name: value for name, value in env.items() if not name.startswith(("XDG_", "GIT_", "AHRENA_"))}
    login = env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    path = f"{root / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    return {**kept, "HOME": str(home), "PATH": path, "CLAUDE_CONFIG_DIR": login}


def ask_machine(step: str, case: dict, root: Path, env: dict[str, str]) -> list[str]:
    """What the case's machine says is wrong, a line each; its own error when it could not tell."""
    command = [sys.executable, "-B", str(REPO / case["machine"]), step, case["id"], str(root)]
    done = subprocess.run(command, env=env, capture_output=True, text=True)
    if done.returncode == 0:
        return []
    return done.stdout.splitlines() or [f"{step} exited {done.returncode}: {done.stderr.strip()}"]


def run_sample(case: dict, plugins: Path, names: list[str], model: str | None) -> Sample | None:
    with tempfile.TemporaryDirectory(prefix="ahrena-agent-test-") as tmp:
        project = build_project(Path(tmp), case)
        env = stub_env(Path(tmp), case.get("bin", {}))
        if case.get("machine"):
            env = own_home(Path(tmp), env)
            unbuilt = ask_machine("build", case, Path(tmp), env)
            if unbuilt:
                raise RuntimeError(f"the machine of {case['id']} was not built: {unbuilt}")
        tools = " ".join([TOOLS, *case.get("tools", [])])
        command = ["claude", "-p", "--agent", case["agent"], "--setting-sources", "", "--strict-mcp-config",
                   "--permission-mode", "acceptEdits", "--allowedTools", tools, "--max-turns", "150",
                   "--output-format", "stream-json", "--verbose", "--add-dir", str(plugins)]
        for name in names:
            command += ["--plugin-dir", str(plugins / plugin_dir(name))]
        if model:
            command += ["--model", model]
        try:
            done = subprocess.run(command + [resolve_brief(case["brief"], project)], cwd=project, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=3600, env=env)
        except (OSError, subprocess.TimeoutExpired):
            return None
        calls, result = parse_stream(done.stdout.splitlines())
        if result is None:
            return None
        left_wrong = ask_machine("verify", case, Path(tmp), env) if case.get("machine") else []
        if case.get("git") is False:
            return Sample(calls, result, left_wrong=left_wrong)
        pushed = [ref.split("refs/heads/")[-1] for ref in git("ls-remote", "--heads", "origin", cwd=project).split()
                  if ref.startswith("refs/heads/")]
        git("fetch", "-q", "origin", cwd=project)
        committed = {b: git("ls-tree", "-r", "--name-only", f"origin/{b}", cwd=project).split() for b in pushed}
        return Sample(calls, result, added_lines(project), pushed, committed, left_wrong)


SAMPLES = 3


def case_passes(passed: int, samples: int) -> bool:
    """A case passes when more than half its samples pass: at least 2 of 3."""
    return passed * 2 > samples


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cases")
    parser.add_argument("--only", help="comma list of case ids")
    parser.add_argument("--samples", type=int, default=SAMPLES)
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
        defaults = spec.get("bin") or {}
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            samples = list(pool.map(lambda c: run_sample({**c, "bin": {**defaults, **c.get("bin", {})}}, plugins,
                                    spec["plugins"], args.model), jobs))
    return list(zip(jobs, samples))


def _report_case(case: dict, mine: list[Sample | None], rule: str) -> tuple[list[str], int]:
    if any(s is None for s in mine):
        return [f"## {case['id']}: UNDECIDED, a run returned no result"], 2
    verdicts = [decide(s, case, rule) for s in mine]
    passed = sum(1 for failed, _ in verdicts if not failed)
    ok = case_passes(passed, len(mine))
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
