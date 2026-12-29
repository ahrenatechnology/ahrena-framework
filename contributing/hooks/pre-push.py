#!/usr/bin/env python3
"""The builders' pre-push gate: the CI gate's mechanical checks, run before the push.

A Claude Code PreToolUse hook on Bash. When the command is a `git push`, it
runs over the commits that push sends, the branch against its base on the
remote (`<remote>/HEAD`, else `<remote>/main` or `<remote>/master`), the same
detectors CI runs on the pull request, and restates none of their rules:

    check-commit-message.py   rules/commit-format.md, over <base>..<ref>
    check-branch-name.py      rules/branch-naming.md, over the pushed branch
    traceability              rules/traceability.md conditions 2 and 3, with
                              check-traceability.py's own functions, for the
                              plan issue the branch is named for, its body read
                              through `gh api`
                              (or the command AHRENA_GH names)
    check-comments.py and     engineering/fundamentals, over <base>...<ref>,
    check-backstage-language.py  where the repository carries them, with the
                              paths and exclusions validate.yml gives them

A finding refuses the push, exit 2, with the detector's output on stderr, so
the builder fixes it before CI spends a run and a reviewer a round on it. A
check that cannot decide (no forge access, no base, a detector that did not
start) lets the push through with a note naming it: CI runs the same
detectors, and a gate that blocks on its own failure blocks work it has no
finding against. Any other tool, a Bash command with no `git push`, and a push
that only deletes pass untouched.

The trace reads the tests in the working tree, as CI reads them in its
checkout of the head. A command that commits and then pushes is judged before
its commit exists, so that commit is left to CI, and the gate says so.

Usage, as the plugin's hooks.json wires it:
    python3 "${CLAUDE_PLUGIN_ROOT}/hooks/pre-push.py" < event.json

From the command line, on the branch checked out in the current directory,
exiting 1 on a finding:
    python3 contributing/hooks/pre-push.py [--remote origin] [--base origin/main]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from forge import Unreachable  # noqa: E402

PUSH = re.compile(r"(?:^|[;&|(]\s*|\s)git(?:\s+-C\s+(\S+)|\s+-c\s+\S+)*\s+push(?=\s|$|[;&|)])")
COMMIT_FIRST = re.compile(r"(?:^|[;&|(]\s*|\s)git(?:\s+-C\s+\S+|\s+-c\s+\S+)*\s+commit(?=\s|$)")
TAIL_END = re.compile(r"&&|\|\||[;|)]")
VALUED = frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"})
DELETES = frozenset({"-d", "--delete"})
DETECTOR_SECONDS = 60
FORGE_SECONDS = 30
FUNDAMENTALS = Path("engineering/fundamentals/hooks")
HOOK_GLOBS = ("*/hooks/*.py", "*/*/hooks/*.py")
# The word list and the fixtures of the backstage detector are Portuguese by
# construction; validate.yml leaves them out by path, and so does this gate.
BACKSTAGE_EXCLUDES = (
    "engineering/fundamentals/hooks/check-backstage-language.py",
    "engineering/fundamentals/hooks/test-check-backstage-language.py",
)


@dataclass(frozen=True)
class Push:
    where: Path
    remote: str | None
    ref: str
    branch: str | None


@dataclass(frozen=True)
class Target:
    top: Path
    ref: str
    branch: str
    remote: str
    base: str | None


@dataclass
class Verdict:
    """What the checks found, and the notes on the checks that did not run."""

    refusals: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def refuse(verdict: Verdict, check: str, output: str) -> None:
    verdict.refusals.append(f"{check}:\n{output}")


def skip(verdict: Verdict, check: str, reason: str) -> None:
    verdict.notes.append(f"pre-push: {check} did not run: {reason}; CI runs it on the pull request.")


@dataclass(frozen=True)
class Subject:
    """What check-traceability.py's findings name as their place: here, the branch."""

    where: str


def load(name: str, file: str) -> ModuleType:
    """A sibling detector as a module, the way check-traceability.py loads check-pull-request.py."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    if spec is None or spec.loader is None:
        raise ImportError(file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def git(where: Path, *args: str) -> str | None:
    """git's output, or None when the command fails."""
    try:
        done = subprocess.run(["git", *args], cwd=where, capture_output=True, text=True, timeout=DETECTOR_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def positionals(args: list[str]) -> tuple[list[str], bool]:
    """The push's remote and refspecs, and whether it deletes."""
    found: list[str] = []
    deleting = False
    value_next = False
    for arg in args:
        if value_next:
            value_next = False
        elif arg in DELETES:
            deleting = True
        elif arg in VALUED:
            value_next = True
        elif not arg.startswith("-"):
            found.append(arg)
    return found, deleting


def unquote(word: str) -> str:
    """A `-C` directory as the shell hands it to git, quotes removed."""
    try:
        return (shlex.split(word) or [word])[0]
    except ValueError:
        return word


def parse_push(command: str, cwd: Path) -> Push | None:
    """The push a command makes, or None when it makes none that sends commits."""
    match = PUSH.search(command)
    if match is None:
        return None
    where = cwd / unquote(match.group(1)) if match.group(1) else cwd
    tail = TAIL_END.split(command[match.end():])[0]
    try:
        args = shlex.split(tail)
    except ValueError:
        args = tail.split()
    found, deleting = positionals(args)
    if deleting:
        return None
    if len(found) < 2:
        return Push(where, found[0] if found else None, "HEAD", None)
    source, colon, destination = found[1].lstrip("+").partition(":")
    if not source:
        return None
    return Push(where, found[0], source, destination if colon else source)


def short(ref: str) -> str:
    return ref.removeprefix("refs/heads/")


def default_base(top: Path, remote: str) -> str | None:
    """The remote's default branch as fetched here, or None when nothing of the remote is."""
    head = git(top, "symbolic-ref", "-q", f"refs/remotes/{remote}/HEAD")
    if head:
        return head
    for name in ("main", "master"):
        if git(top, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{name}"):
            return f"refs/remotes/{remote}/{name}"
    return None


def resolve(push: Push, base: str | None = None) -> Target | None:
    """Where the push runs and what it sends, or None outside a repository."""
    top = git(push.where, "rev-parse", "--show-toplevel")
    if top is None:
        return None
    root = Path(top)
    current = git(root, "symbolic-ref", "--short", "-q", "HEAD") or "HEAD"
    branch = current if push.branch in (None, "HEAD") else short(push.branch)
    remote = push.remote or git(root, "config", f"branch.{current}.remote") or "origin"
    return Target(root, push.ref, branch, remote, base or default_base(root, remote))


def detector(verdict: Verdict, target: Target, script: Path, args: list[str]) -> None:
    """Run one detector from the repository's root and record what it decided."""
    try:
        done = subprocess.run(
            [sys.executable, str(script), *args],
            cwd=target.top, capture_output=True, text=True, timeout=DETECTOR_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as error:
        skip(verdict, script.name, f"it did not start ({type(error).__name__})")
        return
    if done.returncode == 1:
        refuse(verdict, script.name, (done.stdout + done.stderr).strip())
    elif done.returncode != 0:
        skip(verdict, script.name, f"it could not decide (exit {done.returncode})")


def check_commits(verdict: Verdict, target: Target) -> None:
    if target.base is None:
        skip(verdict, "check-commit-message.py", f"no base on {target.remote} to diff against")
        return
    detector(verdict, target, HERE / "check-commit-message.py", [f"{target.base}..{target.ref}"])


def check_branch(verdict: Verdict, target: Target) -> None:
    detector(verdict, target, HERE / "check-branch-name.py", [target.branch])


def hook_sources(top: Path) -> list[str]:
    """The paths validate.yml hands the comment check: every hook that is not a test."""
    found = {str(path.relative_to(top)) for pattern in HOOK_GLOBS for path in top.glob(pattern)}
    return sorted(path for path in found if "/test-" not in path)


def check_fundamentals(verdict: Verdict, target: Target) -> None:
    """The comment and backstage-language checks, where the repository carries them."""
    comments = target.top / FUNDAMENTALS / "check-comments.py"
    backstage = target.top / FUNDAMENTALS / "check-backstage-language.py"
    present = [script for script in (comments, backstage) if script.exists()]
    if target.base is None:
        for script in present:
            skip(verdict, script.name, f"no base on {target.remote} to diff against")
        return
    spec = ["--changed", f"{target.base}...{target.ref}"]
    sources = hook_sources(target.top)
    if comments.exists() and sources:
        detector(verdict, target, comments, [*spec, *sources])
    if backstage.exists():
        excludes = [arg for path in BACKSTAGE_EXCLUDES for arg in ("--exclude", path)]
        detector(verdict, target, backstage, [*spec, *excludes, "."])


def gh_command() -> list[str]:
    """`gh`, or the command AHRENA_GH names for it: a gh outside PATH, or the suite's stub."""
    try:
        return shlex.split(os.environ.get("AHRENA_GH", "")) or ["gh"]
    except ValueError:
        return ["gh"]


@dataclass(frozen=True)
class GhForge:
    """check-traceability.py's forge, answered by `gh api` from the repository's own remote."""

    top: Path

    def get(self, path: str) -> dict[str, object] | list[object] | None:
        """One REST resource under this repository, or None when it does not exist."""
        try:
            done = subprocess.run(
                [*gh_command(), "api", f"repos/{{owner}}/{{repo}}/{path}"],
                cwd=self.top, capture_output=True, text=True, timeout=FORGE_SECONDS,
            )
        except FileNotFoundError as error:
            raise Unreachable("gh is not installed, so the forge was not asked") from error
        except (OSError, subprocess.SubprocessError) as error:
            raise Unreachable(f"gh did not answer ({type(error).__name__})") from error
        if done.returncode != 0:
            if "HTTP 404" in done.stderr:
                return None
            raise Unreachable(f"gh could not read {path} from the forge (exit {done.returncode})")
        try:
            answer = json.loads(done.stdout)
        except json.JSONDecodeError as error:
            raise Unreachable(f"gh returned no JSON for {path}") from error
        return answer if isinstance(answer, (dict, list)) else None


def plan_number(branch: str) -> int | None:
    match = load("check_branch_name", "check-branch-name.py").BRANCH.match(branch)
    return int(match.group("issue")) if match else None


def trace(verdict: Verdict, target: Target, number: int) -> list[object]:
    """check-traceability.py's conditions 2 and 3 for the branch's plan; may raise Unreachable."""
    tracer = load("check_traceability", "check-traceability.py")
    os.chdir(target.top)
    issues = tracer.Issues(GhForge(target.top))
    subject = Subject(f"branch {target.branch}")
    found = tracer.tokens_in((git(target.top, "ls-files") or "").splitlines())
    named = set().union(*found.values()) if found else set()
    plan = issues.criteria(number)
    findings: list[object] = []
    if plan is None:
        skip(verdict, "traceability condition 2", f"#{number} lists no acceptance criteria the gate could read")
    else:
        findings.extend(tracer.untraced(subject, {number: plan}, named))
    if target.base is None:
        skip(verdict, "traceability condition 3", f"no base on {target.remote} to diff against")
        return findings
    changed = set((git(target.top, "diff", "--name-only", f"{target.base}...{target.ref}") or "").splitlines())
    findings.extend(tracer.dangling(subject, {p: t for p, t in found.items() if p in changed}, issues))
    return findings


def check_traceability(verdict: Verdict, target: Target) -> None:
    number = plan_number(target.branch)
    if number is None:
        return
    try:
        findings = trace(verdict, target, number)
    except Unreachable as error:
        skip(verdict, "traceability", str(error))
        return
    if findings:
        refuse(verdict, "traceability", "\n".join(str(finding) for finding in findings))


def judge(target: Target) -> Verdict:
    verdict = Verdict()
    for check in (check_commits, check_branch, check_traceability, check_fundamentals):
        check(verdict, target)
    return verdict


def report(verdict: Verdict, refused: int) -> int:
    for note in verdict.notes:
        print(note, file=sys.stderr)
    if not verdict.refusals:
        return 0
    print("The push is refused: the pre-push gate found what CI would.", file=sys.stderr)
    for refusal in verdict.refusals:
        print(refusal, file=sys.stderr)
    print("Fix what is named above, then push again.", file=sys.stderr)
    return refused


def commits_first(command: str) -> bool:
    """Whether the command makes a commit before its push, which the gate then cannot see."""
    push = PUSH.search(command)
    return push is not None and COMMIT_FIRST.search(command[: push.start()]) is not None


def on_event(event: dict[str, object]) -> int:
    if event.get("tool_name") != "Bash":
        return 0
    tool_input = event.get("tool_input")
    command = str(tool_input.get("command", "")) if isinstance(tool_input, dict) else ""
    push = parse_push(command, Path(str(event.get("cwd") or Path.cwd())))
    target = None if push is None else resolve(push)
    if target is None:
        return 0
    verdict = judge(target)
    if commits_first(command):
        verdict.notes.append("pre-push: the command commits before it pushes, so that commit is judged by CI, not here.")
    return report(verdict, 2)


def command_line(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run the CI gate's mechanical checks on this branch before a push.")
    parser.add_argument("--remote", help="the remote the push goes to (default: the branch's, else origin)")
    parser.add_argument("--base", help="the ref the commits are judged against (default: the remote's default branch)")
    options = parser.parse_args(argv)
    target = resolve(Push(Path.cwd(), options.remote, "HEAD", None), options.base)
    if target is None:
        print("pre-push: not inside a git repository, nothing to judge.", file=sys.stderr)
        return 0
    return report(judge(target), 1)


def main(argv: list[str]) -> int:
    if argv[1:] or sys.stdin.isatty():
        return command_line(argv[1:])
    try:
        event = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    return on_event(event) if isinstance(event, dict) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
