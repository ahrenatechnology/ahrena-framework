"""Tests for added_lines.py, beside it as rules/test-placement.md asks.

Each test is a plain function, so pytest collects the file as it stands, and
the script runs them itself under `python3`, so it needs nothing installed.

Usage:
    python3 engineering/security/hooks/added_lines_test.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

sys.dont_write_bytecode = True

from added_lines import Unavailable, changed_lines, parse_diff, split_argv  # noqa: E402


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args], cwd=repo, capture_output=True)


def _commit(repo: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        (repo / name).write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "change")


@contextmanager
def _repo() -> Iterator[Path]:
    """A scratch repository with one commit, as the working directory."""
    before = Path.cwd()
    with tempfile.TemporaryDirectory() as root:
        repo = Path(root).resolve()
        _git(repo, "init", "-q", "-b", "main")
        _commit(repo, {"base.txt": "base\n"})
        os.chdir(repo)
        try:
            yield repo
        finally:
            os.chdir(before)


def _lines_of(name: str) -> frozenset[int]:
    with _repo() as repo:
        _commit(repo, {name: "one\ntwo\n"})
        return changed_lines("HEAD~1...HEAD")[repo / name]


def test_plain_path_gives_its_added_lines() -> None:
    assert _lines_of("a.yml") == {1, 2}


def test_path_with_a_space_is_read_without_the_tab_git_adds() -> None:
    assert _lines_of("with space.yml") == {1, 2}


def test_path_with_a_non_ascii_character_is_unquoted() -> None:
    assert _lines_of("configuração.yml") == {1, 2}


def test_path_with_a_double_quote_is_unquoted() -> None:
    assert _lines_of('a"b.yml') == {1, 2}


def test_only_the_lines_a_change_adds_are_given() -> None:
    with _repo() as repo:
        _commit(repo, {"a.yml": "one\ntwo\n"})
        _commit(repo, {"a.yml": "one\ntwo\nthree\n"})
        assert changed_lines("HEAD~1...HEAD") == {repo / "a.yml": frozenset({3})}


def test_deleted_file_gives_no_lines() -> None:
    with _repo() as repo:
        _commit(repo, {"a.yml": "one\n"})
        (repo / "a.yml").unlink()
        _commit(repo, {})
        assert not changed_lines("HEAD~1...HEAD").get(repo / "a.yml")


def test_unresolved_merge_is_unavailable() -> None:
    with _repo() as repo:
        _git(repo, "checkout", "-q", "-b", "other")
        _commit(repo, {"a.yml": "other\n"})
        _git(repo, "checkout", "-q", "main")
        _commit(repo, {"a.yml": "main\n"})
        _git(repo, "merge", "other")
        try:
            changed_lines("--cached")
        except Unavailable:
            return
        raise AssertionError("an unresolved merge was read as a clean diff")


def test_header_git_quoting_cannot_be_read_is_unavailable() -> None:
    diff = '--- a/x.yml\n+++ "b/x\\"\n@@ -0,0 +1 @@\n+k\n'
    try:
        parse_diff(diff, Path("/repo"))
    except Unavailable:
        return
    raise AssertionError("a header that cannot be read was skipped")


def test_header_without_the_pinned_prefix_is_unavailable() -> None:
    diff = "--- a/x.yml\n+++ c/x.yml\n@@ -0,0 +1 @@\n+k\n"
    try:
        parse_diff(diff, Path("/repo"))
    except Unavailable:
        return
    raise AssertionError("a header without the b/ prefix was read")


def test_option_as_the_spec_is_unavailable() -> None:
    try:
        changed_lines("--name-only")
    except Unavailable:
        return
    raise AssertionError("an option was passed to the diff")


def test_split_argv_separates_the_spec_from_the_paths() -> None:
    assert split_argv(["a", "--changed", "x...y", "b"]) == (["a", "b"], "x...y")
    assert split_argv(["a"]) == (["a"], None)


def main() -> int:
    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith("test_") and callable(fn)]
    failed = []
    for name, fn in tests:
        try:
            fn()
        except Exception as error:
            failed.append(name)
            print(f"FAIL {name}: {type(error).__name__}: {error}")
    print(f"{len(tests) - len(failed)} of {len(tests)} passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
