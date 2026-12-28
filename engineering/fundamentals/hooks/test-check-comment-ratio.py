#!/usr/bin/env python3
"""Tests for check-comment-ratio.py and the pre-commit-comments.py gate that runs it.

Each case builds a throwaway git repository, stages a change and runs the hook
as a subprocess, asserting on the exit code and the message. The ratio is pinned
on both sides of 0.10 and of the 20-line floor, for Python and TypeScript, with
the carve-outs the rule names: an exempt comment and an import count as
neither, a trailing comment counts as both, and a docstring is not a comment.
The gate cases feed a PreToolUse event on stdin and assert that a commit with a
finding is refused with exit 2 and that anything else passes.

This file carries no bare prose `#` or `//` comment, only word-free separators,
and all rationale sits in docstrings. The comment markers inside the fixture
strings are data the hooks read, not comments on this file.

Usage:
    python3 engineering/fundamentals/hooks/test-check-comment-ratio.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RATIO = HERE / "check-comment-ratio.py"
GATE = HERE / "pre-commit-comments.py"


def code(n: int, prefix: str = "value") -> str:
    return "".join(f"{prefix}_{i} = {i}\n" for i in range(n))


def ts_code(n: int) -> str:
    return "".join(f"export const value{i} = {i};\n" for i in range(n))


def repo(files: dict[str, str], staged: dict[str, str]) -> Path:
    root = Path(tempfile.mkdtemp())
    run = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True)
    run("init", "-q")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "t")
    for name, text in {"README.md": "x\n", **files}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    run("add", "-A")
    run("commit", "-qm", "base")
    for name, text in staged.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    run("add", "-A")
    return root


def ratio(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(RATIO), "--changed", "--cached"], cwd=root, capture_output=True, text=True)


def gate(root: Path, command: str, tool: str = "Bash") -> subprocess.CompletedProcess:
    event = json.dumps({"tool_name": tool, "tool_input": {"command": command}, "cwd": str(root)})
    return subprocess.run([sys.executable, str(GATE)], input=event, cwd=root, capture_output=True, text=True)


FAILURES: list[str] = []


def check(condition: bool, label: str, detail: str = "") -> None:
    print(("ok   " if condition else "FAIL ") + label)
    if not condition:
        FAILURES.append(label + ("\n" + detail if detail else ""))


# ----------------------------------------------------------------------------


def test_python_ratio() -> None:
    commented = "".join(f"# the reason for value {i} is spelled out here\nvalue_{i} = {i}\n" for i in range(3))
    over = repo({}, {"a.py": commented + code(20, "other")})
    done = ratio(over)
    check(done.returncode == 1 and "CLN-9" in done.stdout, "3 comments over 23 code lines fails", done.stdout + done.stderr)
    under = repo({}, {"a.py": "# one reason, in words\n" + code(20)})
    done = ratio(under)
    check(done.returncode == 0, "1 comment over 20 code lines passes", done.stdout + done.stderr)
    small = repo({}, {"a.py": "# a\n# b\n# c\n" + code(5)})
    done = ratio(small)
    check(done.returncode == 0 and "not decided" in done.stdout, "below 20 code lines is reported, not decided", done.stdout)


def test_python_carve_outs() -> None:
    exempt = "#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n# noqa\n# ------\n"
    imports = "import os\nfrom pathlib import Path\n"
    doc = '"""A docstring is a string, not a comment."""\n'
    clean = repo({}, {"a.py": exempt + imports + doc + code(20)})
    done = ratio(clean)
    check(done.returncode == 0 and "0 comment lines" in done.stdout, "exempt comments and docstrings are not comments", done.stdout)
    trailing = "".join(f"value_{i} = {i}  # trailing reason {i}\n" for i in range(3)) + code(18, "other")
    done = ratio(repo({}, {"a.py": trailing}))
    check(done.returncode == 1 and "3 comment lines / 21 code lines" in done.stdout, "a trailing comment counts as code and as comment", done.stdout)
    only_imports = repo({}, {"a.py": "# why these imports\n" + "import os\n" * 30})
    done = ratio(only_imports)
    check(done.returncode == 0, "imports are not code lines", done.stdout)


def test_change_scope() -> None:
    old = "".join(f"# old reason {i}\n" for i in range(10)) + code(5)
    root = repo({"a.py": old}, {"a.py": old + code(25, "added")})
    done = ratio(root)
    check(done.returncode == 0 and "0 comment lines / 25 code lines" in done.stdout, "only the lines the change adds count", done.stdout)


def test_typescript() -> None:
    block = "/**\n * Explains the module.\n * In three lines.\n */\n"
    root = repo({}, {"a.ts": block + ts_code(21)})
    done = ratio(root)
    check(done.returncode == 1, "a documentation block counts as comment lines in TypeScript", done.stdout + done.stderr)
    root = repo({}, {"a.ts": "// eslint-disable-next-line\n" + ts_code(21)})
    done = ratio(root)
    check(done.returncode == 0, "a directive is not a comment line", done.stdout)


def test_needs_changed() -> None:
    root = repo({}, {"a.py": code(3)})
    done = subprocess.run([sys.executable, str(RATIO)], cwd=root, capture_output=True, text=True)
    check(done.returncode == 2, "without --changed the run exits 2", done.stderr)


def test_unresolved_range() -> None:
    root = repo({}, {"a.py": code(3)})
    done = subprocess.run([sys.executable, str(RATIO), "--changed", "nosuchref..HEAD"], cwd=root, capture_output=True, text=True)
    named = "could not resolve the range nosuchref..HEAD" in done.stderr
    check(done.returncode == 2 and named and "fatal" not in done.stderr, "an unresolved range exits 2 and keeps git's stderr out", done.stderr)


def test_gate() -> None:
    pointer = repo({}, {"a.py": "def f():\n    return 1  # see #172\n"})
    done = gate(pointer, "git commit -m 'feat: f'")
    check(done.returncode == 2 and "check-comments.py" in done.stderr, "a commit adding an issue-number comment is refused", done.stderr)
    heavy = repo({}, {"a.py": "".join(f"# reason {i}\nvalue_{i} = {i}\n" for i in range(22))})
    done = gate(heavy, f"git -C {heavy} commit -m x")
    check(done.returncode == 2 and "CLN-9" in done.stderr, "a commit over the ratio is refused", done.stderr)
    clean = repo({}, {"a.py": code(3)})
    check(gate(clean, "git commit -m x").returncode == 0, "a clean commit passes")
    check(gate(pointer, "git status").returncode == 0, "a command with no commit passes")
    check(gate(pointer, "git commit -m x", tool="Read").returncode == 0, "another tool passes")
    unstaged = repo({"a.py": code(2)}, {})
    (unstaged / "a.py").write_text(code(2) + "value = 3  # see #9\n")
    check(gate(unstaged, "git commit -m x").returncode == 0, "an unstaged edit is outside a plain commit")
    check(gate(unstaged, "git commit -am x").returncode == 2, "git commit -a takes the tracked edit, and is refused")


if __name__ == "__main__":
    test_python_ratio()
    test_python_carve_outs()
    test_change_scope()
    test_typescript()
    test_needs_changed()
    test_unresolved_range()
    test_gate()
    if FAILURES:
        print(f"\n{len(FAILURES)} failed:\n" + "\n".join(FAILURES))
        sys.exit(1)
    print("\nall passed")
