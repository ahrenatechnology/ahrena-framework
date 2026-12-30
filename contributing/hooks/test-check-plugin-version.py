#!/usr/bin/env python3
"""Tests for check-plugin-version.py.

Each case builds a throwaway git repository with a marketplace and one or two
plugins, commits a base, applies a change, commits a head, and runs the hook as
a subprocess over the two commits, asserting on the exit code and the message.
The last case runs the hook over this repository itself, from origin/main to
HEAD, which is the check this pull request has to pass.

Usage:
    python3 contributing/hooks/test-check-plugin-version.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "check-plugin-version.py"
REPOSITORY = HOOK.parents[2]
MANIFESTS = (".claude-plugin", ".cursor-plugin", ".codex-plugin")

Files = dict[str, str]
Plugins = dict[str, tuple[str, tuple[str, ...], str]]


def manifest(name: str, version: str) -> str:
    return json.dumps({"name": name, "version": version}, indent=2) + "\n"


def marketplace(plugins: dict[str, tuple[str, str]]) -> str:
    entries = [
        {"name": name, "version": version, "source": {"source": "git-subdir", "path": path}}
        for name, (path, version) in plugins.items()
    ]
    return json.dumps({"name": "market", "version": "9.9.9", "plugins": entries}, indent=2) + "\n"


def plugin(name: str, path: str, versions: tuple[str, ...]) -> Files:
    """The plugin's manifests, one version per manifest directory, plus a skill file."""
    files = {f"{path}/{folder}/plugin.json": manifest(name, version) for folder, version in zip(MANIFESTS, versions)}
    files[f"{path}/skills/a/SKILL.md"] = "the skill\n"
    return files


def tree(plugins: Plugins) -> Files:
    """A whole tree: name -> (path, manifest versions, marketplace version)."""
    files: Files = {".claude-plugin/marketplace.json": marketplace({n: (p, m) for n, (p, _, m) in plugins.items()})}
    files["README.md"] = "the repository\n"
    for name, (path, versions, _) in plugins.items():
        files.update(plugin(name, path, versions))
    return files


ONE: Plugins = {"alpha": ("plugins/alpha", ("0.1.0", "0.1.0", "0.1.0"), "0.1.0")}
BASE = tree(ONE)
SKILL = "plugins/alpha/skills/a/SKILL.md"


def git(where: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=where,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def commit(where: Path, files: Files) -> str:
    for path in list(git(where, "ls-files").splitlines()):
        if path not in files:
            (where / path).unlink()
    for path, text in files.items():
        target = where / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    git(where, "add", "-A")
    git(where, "commit", "-q", "--allow-empty", "-m", "change")
    return git(where, "rev-parse", "HEAD")


def run_pair(base: Files | None, head: Files) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as temp:
        where = Path(temp)
        git(where, "init", "-q")
        base_sha = commit(where, base if base is not None else {"README.md": "empty\n"})
        head_sha = commit(where, head)
        result = subprocess.run(
            [sys.executable, str(HOOK), base_sha, head_sha], cwd=where, capture_output=True, text=True
        )
    return result.returncode, result.stdout + result.stderr


def run_diverged() -> tuple[int, str]:
    """Trunk raises alpha after the branch forked; the branch only edits the README."""
    with tempfile.TemporaryDirectory() as temp:
        where = Path(temp)
        git(where, "init", "-q")
        fork = commit(where, BASE)
        trunk = commit(where, bumped(("0.1.1", "0.1.1", "0.1.1"), "0.1.1"))
        git(where, "checkout", "-q", fork)
        head = commit(where, {**BASE, "README.md": "the repository, changed\n"})
        result = subprocess.run(
            [sys.executable, str(HOOK), trunk, head], cwd=where, capture_output=True, text=True
        )
    return result.returncode, result.stdout + result.stderr


def edit_skill(files: Files) -> Files:
    head = dict(files)
    head[SKILL] = "the skill, changed\n"
    return head


def bumped(versions: tuple[str, ...], market: str) -> Files:
    return edit_skill(tree({"alpha": ("plugins/alpha", versions, market)}))


CASES: list[tuple[str, Callable[[], tuple[int, str]], list[str], bool]] = [
    (
        "#555/AC-1 a change under a plugin with its version unchanged fails, naming the plugin and the version",
        lambda: run_pair(BASE, edit_skill(BASE)),
        ["alpha", "plugins/alpha", "0.1.0", "raise its patch version in all its manifests", "1 plugin(s), 1 failure(s)"],
        False,
    ),
    (
        "#555/AC-2 the same change with the version raised in every manifest passes",
        lambda: run_pair(BASE, bumped(("0.1.1", "0.1.1", "0.1.1"), "0.1.1")),
        ["1 plugin(s), 0 failure(s)"],
        True,
    ),
    (
        "#555/AC-3 a version raised in only some manifests fails, naming the manifest that disagrees",
        lambda: run_pair(BASE, bumped(("0.1.1", "0.1.0", "0.1.1"), "0.1.1")),
        ["plugins/alpha/.cursor-plugin/plugin.json", "0.1.0", "1 plugin(s), 1 failure(s)"],
        False,
    ),
    (
        "#555/AC-3 a marketplace entry left behind fails, naming the marketplace",
        lambda: run_pair(BASE, bumped(("0.1.1", "0.1.1", "0.1.1"), "0.1.0")),
        [".claude-plugin/marketplace.json", "0.1.0", "1 plugin(s), 1 failure(s)"],
        False,
    ),
    (
        "#555/AC-4 a change outside every plugin's directory passes without a bump",
        lambda: run_pair(BASE, {**BASE, "README.md": "the repository, changed\n"}),
        ["1 plugin(s), 0 failure(s)"],
        True,
    ),
    (
        "#555/AC-4 a plugin raised on trunk after the branch forked is not the branch's change",
        run_diverged,
        ["1 plugin(s), 0 failure(s)"],
        True,
    ),
    (
        "a plugin new at the head only needs its manifests to agree",
        lambda: run_pair(
            BASE,
            tree({**ONE, "beta": ("plugins/beta", ("0.0.1", "0.0.1", "0.0.1"), "0.0.1")}),
        ),
        ["2 plugin(s), 0 failure(s)"],
        True,
    ),
    (
        "a new plugin whose manifests disagree fails",
        lambda: run_pair(
            BASE,
            tree({**ONE, "beta": ("plugins/beta", ("0.0.1", "0.0.2", "0.0.1"), "0.0.1")}),
        ),
        ["plugins/beta/.cursor-plugin/plugin.json", "0.0.2", "2 plugin(s), 1 failure(s)"],
        False,
    ),
    (
        "a lowered version fails",
        lambda: run_pair(
            tree({"alpha": ("plugins/alpha", ("0.2.0",) * 3, "0.2.0")}),
            bumped(("0.1.9", "0.1.9", "0.1.9"), "0.1.9"),
        ),
        ["alpha", "0.1.9", "0.2.0", "1 plugin(s), 1 failure(s)"],
        False,
    ),
    (
        "versions compare as numbers, not text: 0.2.10 is above 0.2.9",
        lambda: run_pair(
            tree({"alpha": ("plugins/alpha", ("0.2.9",) * 3, "0.2.9")}),
            bumped(("0.2.10", "0.2.10", "0.2.10"), "0.2.10"),
        ),
        ["1 plugin(s), 0 failure(s)"],
        True,
    ),
    (
        "a plugin with only some of the three manifests is judged on those it has",
        lambda: run_pair(
            tree({"alpha": ("plugins/alpha", ("0.1.0",), "0.1.0")}),
            bumped(("0.1.1",), "0.1.1"),
        ),
        ["1 plugin(s), 0 failure(s)"],
        True,
    ),
    (
        "a version that is not dotted integers fails rather than being compared",
        lambda: run_pair(BASE, bumped(("next", "next", "next"), "next")),
        ["'next'", "1 plugin(s), 1 failure(s)"],
        False,
    ),
]


def problems_for(expect: list[str], ok: bool, code: int, output: str) -> list[str]:
    found = []
    if ok and code != 0:
        found.append("expected the hook to pass, it failed")
    if not ok and code == 0:
        found.append("expected the hook to fail, it passed")
    found.extend(f"expected {fragment!r} in the output" for fragment in expect if fragment not in output)
    return found


def this_repository() -> tuple[int, str] | None:
    """#555/AC-5: the hook over this repository, origin/main to HEAD, or None when origin/main is absent."""
    known = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "origin/main"], cwd=REPOSITORY, capture_output=True
    )
    if known.returncode != 0:
        return None
    result = subprocess.run(
        [sys.executable, str(HOOK), "origin/main", "HEAD"], cwd=REPOSITORY, capture_output=True, text=True
    )
    return result.returncode, result.stdout + result.stderr


def report(name: str, problems: list[str], output: str) -> bool:
    if not problems:
        print(f"ok    {name}")
        return True
    print(f"FAIL  {name}")
    for problem in problems:
        print(f"        {problem}")
    print("      --- hook output ---")
    for line in output.splitlines():
        print(f"      {line}")
    return False


def main() -> int:
    failed = 0
    for name, scenario, expect, ok in CASES:
        code, output = scenario()
        failed += not report(name, problems_for(expect, ok, code, output), output)

    total = len(CASES) + 1
    name = "#555/AC-5 this repository passes from origin/main to HEAD, every manifest agreeing"
    outcome = this_repository()
    if outcome is None:
        print(f"skip  {name}: origin/main is not a known revision here")
        total -= 1
    else:
        code, output = outcome
        failed += not report(name, problems_for([" 0 failure(s)"], True, code, output), output)

    print()
    if failed:
        print(f"{failed} of {total} cases failed.")
        return 1
    print(f"{total} cases passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
