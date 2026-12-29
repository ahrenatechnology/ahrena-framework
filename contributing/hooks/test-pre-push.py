#!/usr/bin/env python3
"""Tests for pre-push.py, the builders' gate that runs CI's detectors before a push.

Each case builds a scratch repository: a trunk commit that `origin/main` and
`origin/HEAD` point at, standing in for the remote, and a working branch with
the commits the push would send. The commits are written with `git
hash-object`, as test-check-commit-message.py writes them, so a signature
header is under the test's control and no key is needed.

The forge is a stub: a `gh` script that AHRENA_GH names, run by this
interpreter rather than executed, so a temp directory mounted noexec still runs
it. It answers `gh api
repos/{owner}/{repo}/issues/<n>` from a directory of issue bodies, or fails as
an offline machine does. Nothing reaches the network.

Every criterion token for the scratch issues is built by `ac()`, so the literal
never appears in this file for the traceability detector to read. The tokens
of the issue this gate was built for are written out in each test's docstring.

Usage:
    python3 contributing/hooks/test-pre-push.py
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = HERE / "pre-push.py"
FUNDAMENTALS = HERE.parent.parent / "engineering" / "fundamentals" / "hooks"

SIGNATURE = (
    "gpgsig -----BEGIN SSH SIGNATURE-----\n"
    " U1NIU0lHAAAAAQAAADMAAAALc3NoLWVkMjU1MTkAAAAgrLzsfFISF4by8Q+FKz27\n"
    " -----END SSH SIGNATURE-----"
)
BRANCH = "feat/7-widget"

FAKE_GH = """import json, os, sys
from pathlib import Path
if os.environ.get("FAKE_GH_OFFLINE"):
    print("error connecting to api.github.com", file=sys.stderr)
    sys.exit(1)
number = sys.argv[-1].rsplit("/", 1)[-1]
issue = Path(os.environ["FAKE_GH_ISSUES"]) / (number + ".json")
if not issue.exists():
    print("gh: Not Found (HTTP 404)", file=sys.stderr)
    sys.exit(1)
print(issue.read_text())
"""


def ac(issue: int, n: int) -> str:
    """A criterion token, built so the literal never appears in this file."""
    return f"#{issue}/AC-{n}"


def criteria(*texts: str) -> str:
    items = "".join(f"- AC-{i}: {text}\n" for i, text in enumerate(texts, start=1))
    return f"### Why\n\nBecause.\n\n### Acceptance criteria\n\n{items}"


def git(root: Path, *args: str, stdin: str | None = None) -> str:
    done = subprocess.run(["git", *args], cwd=root, input=stdin, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def commit(root: Path, message: str, files: dict[str, str]) -> str:
    """One signed commit on the checked-out branch, with `files` written and staged."""
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    git(root, "add", "-A")
    tree = git(root, "write-tree")
    parent = git(root, "rev-parse", "HEAD")
    person = "t <t@example.com> 1700000000 +0000"
    body = f"tree {tree}\nparent {parent}\nauthor {person}\ncommitter {person}\n{SIGNATURE}\n\n{message}\n"
    sha = git(root, "hash-object", "-t", "commit", "-w", "--stdin", stdin=body)
    git(root, "update-ref", "HEAD", sha)
    return sha


def repo(base: dict[str, str] | None = None, branch: str = BRANCH) -> Path:
    """A repository on `branch`, one trunk commit behind it, with `origin`'s trunk fetched."""
    root = Path(tempfile.mkdtemp())
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    for name, text in {"README.md": "widgets\n", **(base or {})}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "chore: start")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    git(root, "switch", "-qc", branch)
    return root


def forget_remote(root: Path) -> None:
    """Leave nothing of `origin` fetched, so there is no base to diff against."""
    git(root, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    git(root, "update-ref", "-d", "refs/remotes/origin/main")


def forge(issues: dict[int, str]) -> dict[str, str]:
    """The environment that names the stub `gh`, serving `issues`."""
    where = Path(tempfile.mkdtemp())
    stub = where / "gh.py"
    stub.write_text(FAKE_GH)
    (where / "issues").mkdir()
    for number, body in issues.items():
        (where / "issues" / f"{number}.json").write_text(json.dumps({"number": number, "body": body}))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "GH_"))}
    env["AHRENA_GH"] = shlex.join([sys.executable, str(stub)])
    env["FAKE_GH_ISSUES"] = str(where / "issues")
    return env


def offline() -> dict[str, str]:
    env = forge({})
    env["FAKE_GH_OFFLINE"] = "1"
    return env


def hook(root: Path, command: str, env: dict[str, str], tool: str = "Bash") -> subprocess.CompletedProcess:
    event = json.dumps({"tool_name": tool, "tool_input": {"command": command}, "cwd": str(root)})
    return subprocess.run([sys.executable, str(GATE)], input=event, cwd=root, env=env, capture_output=True, text=True)


def cli(root: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GATE), *args], cwd=root, env=env, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)


TRACED = criteria("It works.", "It is documented. (checked by review)")
COVERED = {"tests/test_widget.py": f"def test_it_works():\n    '''{ac(7, 1)}'''\n"}

RESULTS: list[tuple[bool, str, str]] = []


def check(condition: bool, label: str, done: subprocess.CompletedProcess | None = None) -> None:
    """Record one assertion; the suite reports them all at the end."""
    detail = "" if done is None else f"\n    exit {done.returncode}\n    stderr: {done.stderr}\n    stdout: {done.stdout}"
    RESULTS.append((condition, label, detail))


# ----------------------------------------------------------------------------


def test_commit_messages() -> None:
    """#519/AC-1: a commit over 72 characters, or not conventional, refuses the push."""
    root = repo()
    long = commit(root, "feat: " + "a" * 67, COVERED)
    done = hook(root, "git push -u origin feat/7-widget", forge({7: TRACED}))
    check(done.returncode == 2 and long in done.stderr and "condition 3" in done.stderr,
          "a subject of 73 characters is refused, naming the commit and condition 3", done)
    root = repo()
    loose = commit(root, "added the widget", COVERED)
    done = hook(root, "git push", forge({7: TRACED}))
    check(done.returncode == 2 and loose in done.stderr and "condition 1" in done.stderr,
          "a subject not in Conventional Commits form is refused, naming the commit and condition 1", done)


def test_branch_name() -> None:
    """A branch whose name breaks branch-naming refuses the push, as CI would."""
    root = repo(branch="widget-work")
    commit(root, "feat: add the widget", COVERED)
    done = hook(root, "git push origin widget-work", forge({}))
    check(done.returncode == 2 and "branch-naming" in done.stderr, "a branch not named type/N-slug is refused", done)


def test_traceability() -> None:
    """#519/AC-2: a live criterion of the branch's plan that no test names refuses the push."""
    root = repo()
    commit(root, "feat: add the widget", COVERED)
    done = hook(root, "git push", forge({7: criteria("It works.", "It is fast.")}))
    check(done.returncode == 2 and ac(7, 2) in done.stderr and "named by no test" in done.stderr,
          "an untraced live criterion is refused, naming the criterion", done)
    root = repo()
    commit(root, "test: name a criterion that is not there", {**COVERED, "tests/test_more.py": f"# {ac(7, 9)}\n"})
    done = hook(root, "git push", forge({7: TRACED}))
    check(done.returncode == 2 and ac(7, 9) in done.stderr and "does not list" in done.stderr,
          "a changed test naming a criterion the issue does not list is refused", done)


def test_traceability_reads_added_lines() -> None:
    """#544/AC-1: a name already on the base of a test the branch changes is not the branch's."""
    old = f"# {ac(7, 9)}\n"
    root = repo(base={"tests/test_old.py": old})
    commit(root, "test: add a case to an old test", {**COVERED, "tests/test_old.py": old + "def test_new():\n    pass\n"})
    done = hook(root, "git push", forge({7: TRACED}))
    check(done.returncode == 0, "an old test's pre-existing name does not refuse the push", done)


def test_comment_checks() -> None:
    """The fundamentals comment check runs over the range where the repository carries it."""
    carried = {f"engineering/fundamentals/hooks/{name}": (FUNDAMENTALS / name).read_text()
               for name in ("changes.py", "check-comments.py", "check-backstage-language.py")}
    root = repo(base=carried)
    commit(root, "feat: add the widget hook", {**COVERED, "widgets/hooks/widget.py": "def f():\n    return 1  # see #172\n"})
    done = hook(root, "git push", forge({7: TRACED}))
    check(done.returncode == 2 and "check-comments.py" in done.stderr, "a hook comment carrying an issue number is refused", done)
    root = repo(base=carried)
    commit(root, "feat: add the widget hook", {**COVERED, "widgets/hooks/widget.py": "def f():\n    return 1\n"})
    check(hook(root, "git push", forge({7: TRACED})).returncode == 0, "a clean hook passes the comment checks")


def test_passes() -> None:
    """#519/AC-3: a push whose commits and trace pass goes through; no push passes untouched."""
    root = repo()
    commit(root, "feat: add the widget", COVERED)
    env = forge({7: TRACED})
    done = hook(root, "git push -u origin feat/7-widget", env)
    check(done.returncode == 0 and done.stderr == "", "a clean push goes through with every check run", done)
    done = hook(root, "git commit -qm 'feat: more' && git push", env)
    check(done.returncode == 0 and "commits before it pushes" in done.stderr,
          "a command that commits and then pushes says its new commit is left to CI", done)
    done = hook(root.parent, f"git -C {root} push", env)
    check(done.returncode == 0, "git -C <dir> push judges the repository it names", done)
    bad = repo()
    commit(bad, "added the widget", COVERED)
    check(hook(bad.parent, f"git -C {bad} push", env).returncode == 2, "git -C <dir> push refuses for the repository it names")
    check(hook(bad.parent, f"git -C '{bad}' push origin HEAD", env).returncode == 2, "a quoted -C directory is unquoted")
    for command in ("git status", "git commit -m 'added the widget'", "ls -la", "echo git push-later"):
        done = hook(bad, command, env)
        check(done.returncode == 0 and done.stderr == "", f"{command!r} passes untouched", done)
    done = hook(bad, "git push", env, tool="Read")
    check(done.returncode == 0 and done.stderr == "", "another tool passes untouched", done)


def test_undecidable() -> None:
    """#519/AC-4: a check that cannot decide lets the push through and names itself."""
    root = repo()
    commit(root, "feat: add the widget", COVERED)
    done = hook(root, "git push", offline())
    check(done.returncode == 0 and "traceability" in done.stderr and "did not run" in done.stderr,
          "with no forge access the push goes through, naming traceability", done)
    root = repo()
    forget_remote(root)
    commit(root, "feat: add the widget", COVERED)
    done = hook(root, "git push", forge({7: TRACED}))
    check(done.returncode == 0 and "check-commit-message.py" in done.stderr and "did not run" in done.stderr,
          "with no base to diff against the push goes through, naming the commit check", done)


def test_command_line() -> None:
    """A person runs the same gate from the command line, before a push."""
    root = repo()
    commit(root, "feat: " + "a" * 67, COVERED)
    done = cli(root, forge({7: TRACED}), "--base", "origin/main")
    check(done.returncode == 1 and "condition 3" in done.stderr, "the command line reports a finding and exits 1", done)
    root = repo()
    commit(root, "feat: add the widget", COVERED)
    done = cli(root, forge({7: TRACED}), "--remote", "origin")
    check(done.returncode == 0, "the command line passes a clean branch against origin's default branch", done)


if __name__ == "__main__":
    if shutil.which("git") is None:
        sys.exit("git is required to run this suite")
    test_commit_messages()
    test_branch_name()
    test_traceability()
    test_traceability_reads_added_lines()
    test_comment_checks()
    test_passes()
    test_undecidable()
    test_command_line()
    for passed, label, _ in RESULTS:
        print(("ok   " if passed else "FAIL ") + label)
    failures = [label + detail for passed, label, detail in RESULTS if not passed]
    if failures:
        print(f"\n{len(failures)} failed:\n" + "\n".join(failures))
        sys.exit(1)
    print(f"\nall {len(RESULTS)} passed")
