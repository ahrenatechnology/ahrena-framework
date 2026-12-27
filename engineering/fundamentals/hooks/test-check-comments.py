#!/usr/bin/env python3
"""Tests for check-comments.py.

A detector that never accepts is as broken as one that never rejects, so every
behaviour below is pinned by a fixture that must fail and by the carve-out it
must not flag. Each case builds a throwaway tree, runs the hook against it as a
subprocess, and asserts on the exit code and the message. The --fix cases run
the hook with --fix and read the file back, to show it changes nothing.

The detector reads five languages, Python, TypeScript, JavaScript, shell and
SQL, so the cases below cover a finding and its carve-out for each. The
condition is the one ADR-023 states: a comment a change adds carries no
unquoted issue reference, and plain prose explaining why is clean.

This file carries no bare prose `#` or `//` comment, only word-free separators,
and all rationale sits in docstrings. The `#`, `//` and `--` sequences inside
the fixture strings are data the hook reads, not comments on this file.

Usage:
    python3 engineering/fundamentals/hooks/test-check-comments.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "check-comments.py"

CLEAN = "value = 1\n"

ISSUE_FULL = '''
def total(rows):
    # see #172 for why the rows are summed here
    return sum(rows)
'''

ISSUE_INLINE = '''
def total(rows):
    return sum(rows)  # fixes #12
'''

ISSUE_ALONE = "value = 1\n# #172\n"

PROSE_CLEAN = '''
def total(rows):
    # Prices are integer cents, so the sum never picks up float rounding.
    return sum(rows)  # an empty order totals zero, which callers rely on
'''

ADR_CLEAN = '''
# ADR-014 is why the fixer is a separate agent
y = 2  # ADR-0001 switch to the bank-specific fee table
'''

QUOTED_CLEAN = '''
# a backticked `#172` in a comment is prose about references, not one
value = 1
'''

NOT_A_REFERENCE = '''
# works around owner/repo#123 in the upstream parser
# the entity &#123; is a brace, and page.html#12 is a fragment
value = 1
'''

DOCSTRING_CLEAN = '''
def total(rows):
    """A docstring is a string, not a comment, so #172 here is never flagged."""
    return sum(rows)
'''

DEBT_MARKER = '''
def total(rows):
    # TODO(#172): switch to the bank-specific fee table once the spec arrives
    # rows = normalise(rows)  # see #12
    return sum(rows)
'''

EXEMPT = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# coding: latin-1
# SPDX-License-Identifier: MIT
# Copyright 2026 Ahrena
# Licensed under the Apache License, Version 2.0
# All rights reserved
# (c) 2026 Ahrena
# type: ignore
# noqa: E501
# pragma: no cover
# pylint: disable=invalid-name
# mypy: ignore-errors
# ruff: noqa
# fmt: off
# isort: skip
# nosec
# pyright: ignore
# flake8: noqa
# yapf: disable
# black
# ----------
# ==========
value = 1
'''

ADDS_ISSUE = CLEAN + "# added by this very change, see #172\n"

# ----------------------------------------------------------------------------

SCRIPT_ISSUE = '''export const total = 1;
// fixes #12
const value = 2;
'''

SCRIPT_CLEAN = '''// ADR-014 explains why this stays
export const total = 1;
const value = 2; // the retry budget is shared with the caller, so it stays small
// eslint-disable-next-line no-console
const noisy = 3;
/** documents the exported function */
export function compute() {}
const text = "// see #12 is all data inside a string, not a comment";
const pattern = /a\\/b/; // the slash is division, not a comment
const quoted = 4; // a backticked `#12` is prose about references
'''

SCRIPT_MARKERS = '''const x = 1; // TODO(#12) wire up the retries
const y = 2; // HACK see #12 until the client exposes a timeout
'''

SHELL_ISSUE = '''#!/usr/bin/env bash
# see #42 for the scratch directory
echo "running"
'''

SHELL_CLEAN = '''#!/usr/bin/env bash
# clean up the scratch directory, because the runner reuses the workspace
# shellcheck disable=SC2034
echo "# see #12 is data, not a comment"
unused=1
'''

SQL_ISSUE = '''-- added for #16
SELECT 1;
'''

SQL_CLEAN = '''-- the column stays nullable because the importer fills it later
SELECT '-- see #12 is data inside a string' AS note;
-- +goose Up
SELECT 1;
'''

TRACE_TOKEN = "#" + "2868/AC-2"
"""A sample criterion token, joined at runtime so this repository's traceability check never reads it as one of its own criteria."""

TRACE_PY = '''# @TOKEN: the retry stops after three attempts
def test_retry_stops():
    assert True
'''.replace("@TOKEN", TRACE_TOKEN)

TRACE_SCRIPT = '''// @TOKEN: the retry stops after three attempts
it("stops", () => {});
'''.replace("@TOKEN", TRACE_TOKEN)

TRACE_SHELL = '''#!/usr/bin/env bash
# @TOKEN: the scratch directory is removed after the run
echo "running"
'''.replace("@TOKEN", TRACE_TOKEN)

TRACE_SQL = '''-- @TOKEN: the column stays nullable until the importer fills it
SELECT 1;
'''.replace("@TOKEN", TRACE_TOKEN)

TRACE_WITH_BARE = '''# @TOKEN: the retry stops after three attempts, see #12
def test_retry_stops():
    assert True
'''.replace("@TOKEN", TRACE_TOKEN)

SCRIPT_LOST = 'const a = "abc\\\ndef";\n// see #12\n'
SQL_BACKSLASH = "SELECT 'a\\' ;\n-- see #12\n"
SQL_UNSURE = "SELECT 'an unterminated string that the reader cannot close\nSELECT 2;\n"

# ----------------------------------------------------------------------------

BASELINE = "@baseline"
ARGS = "@args"
CONFIG = "@config"
COMMITTED = "@committed"
CHECK = "@check"
RESERVED = (BASELINE, ARGS, CONFIG, COMMITTED, CHECK)

STAGED = ["--changed", "--cached", "."]

GIT_IDENTITY = ("-c", "user.email=gate@example.invalid", "-c", "user.name=gate")


# ----------------------------------------------------------------------------


def _fix_named(name: str, content: str, extra: list[str]) -> tuple[int, str, str]:
    """Write one named file, run the hook with the given arguments, read the file back."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / name).write_text(content, encoding="utf-8")
        done = subprocess.run(
            [sys.executable, str(HOOK), *extra, name], cwd=str(root), capture_output=True, text=True
        )
        return done.returncode, done.stdout + done.stderr, (root / name).read_text(encoding="utf-8")


FIX_NOTICE = "--fix changes no file"


def _fix_keeps(name: str, src: str) -> tuple[int, str]:
    """--fix leaves the file as it was, reports the finding and exits non-zero."""
    code, out, after = _fix_named(name, src, ["--fix"])
    if after != src:
        return 1, f"--fix changed {name}: {after!r}"
    if code == 0 or "[comment-pointers] condition 1" not in out or FIX_NOTICE not in out:
        return 1, f"expected the finding, the notice and a non-zero exit, got {code}: {out!r}"
    return 0, f"left {name} unchanged and reported the finding"


def fix_keeps_python_prose() -> tuple[int, str]:
    """A Python comment with an issue number keeps its words under --fix."""
    return _fix_keeps("a.py", ISSUE_FULL)


def fix_keeps_script_prose() -> tuple[int, str]:
    """A TypeScript comment with an issue number keeps its words under --fix."""
    return _fix_keeps("a.ts", "export const a = 1; // see #12 for why this is exported\n")


def fix_keeps_clean_prose() -> tuple[int, str]:
    """A clean prose comment survives --fix, and the run passes."""
    code, out, after = _fix_named("a.py", PROSE_CLEAN, ["--fix"])
    if after != PROSE_CLEAN or code != 0:
        return 1, f"--fix changed clean prose or failed, got {code}: {after!r} {out!r}"
    return 0, "left the prose and passed"


OPT_OUT_FILE = ".ahrena-opt-out"
OPT_OUT_MESSAGE = "opted out of comment-pointers via .ahrena-opt-out"
OPT_OUT_TREE = {"a.ts": SCRIPT_ISSUE, "a.py": ISSUE_FULL}


def _opt_out_run(listing: str | None, extra: list[str]) -> tuple[int, str, dict[str, str]]:
    """Run the hook over a git repository holding an issue number in a comment of a .ts and a .py file.

    `listing` is the text of the root `.ahrena-opt-out`, or None for no such file.
    Returns the exit code, the output and each file read back after the run.
    """
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        git(root, "init", "-q")
        write(root, OPT_OUT_TREE)
        if listing is not None:
            (root / OPT_OUT_FILE).write_text(listing, encoding="utf-8")
        code, output = invoke(root, [*extra, "."])
        return code, output, {rel: (root / rel).read_text(encoding="utf-8") for rel in OPT_OUT_TREE}


def opt_out_passes_and_says_so() -> tuple[int, str]:
    """A repository listing comment-pointers passes with one line saying it opted out."""
    listing = "# the repository's own lint owns comments\n\n  comment-pointers  \n"
    code, output, _after = _opt_out_run(listing, [])
    if code != 0 or OPT_OUT_MESSAGE not in output:
        return 1, f"expected exit 0 and the opt-out message, got {code}: {output!r}"
    if "[comment-pointers]" in output:
        return 1, f"a finding was reported in an opted-out repository: {output!r}"
    return 0, "passed and said the repository opted out"


def opt_out_fix_removes_nothing() -> tuple[int, str]:
    """With --fix an opted-out repository keeps every comment and says why."""
    code, output, after = _opt_out_run("comment-pointers\n", ["--fix"])
    if code != 0 or OPT_OUT_MESSAGE not in output:
        return 1, f"expected exit 0 and the opt-out message, got {code}: {output!r}"
    if after != OPT_OUT_TREE:
        return 1, f"--fix changed an opted-out repository: {after!r}"
    return 0, "left every file unchanged"


def opt_out_for_another_id_reports() -> tuple[int, str]:
    """A file listing only another id leaves the finding as it was."""
    code, output, _after = _opt_out_run("comment-ratio\n# comment-pointers\n", [])
    if code == 0 or "[comment-pointers] condition 1" not in output:
        return 1, f"expected the finding, got {code}: {output!r}"
    if OPT_OUT_MESSAGE in output:
        return 1, f"the opt-out message appeared without the id: {output!r}"
    return 0, "reported the finding"


def opt_out_absent_reports() -> tuple[int, str]:
    """With no .ahrena-opt-out the finding is reported as before."""
    code, output, _after = _opt_out_run(None, [])
    if code == 0 or "[comment-pointers] condition 1" not in output:
        return 1, f"expected the finding, got {code}: {output!r}"
    return 0, "reported the finding"


def case(name: str, files: dict, expect: list[str], ok: bool = False) -> tuple:
    return (name, files, expect, ok)


FINDING = ["[comment-pointers] condition 1", "carries an issue number"]

CASES = [
    case("a clean file passes", {"a.py": CLEAN}, ["1 file(s), no failures"], ok=True),
    # ----------------------------------------------------------------------------
    case("a full-line Python comment with an issue number fails (#422/AC-1)", {"a.py": ISSUE_FULL}, FINDING),
    case("an inline Python comment with an issue number fails (#422/AC-1)", {"a.py": ISSUE_INLINE}, FINDING),
    case("a Python comment that is only an issue number fails (#422/AC-1)", {"a.py": ISSUE_ALONE}, FINDING),
    case("a TypeScript comment with an issue number fails (#422/AC-1)", {"a.ts": SCRIPT_ISSUE}, FINDING),
    case("a JavaScript comment with an issue number fails (#422/AC-1)", {"a.js": SCRIPT_ISSUE}, FINDING),
    case("a shell comment with an issue number fails (#422/AC-1)", {"a.sh": SHELL_ISSUE}, FINDING),
    case("a SQL comment with an issue number fails (#422/AC-1)", {"a.sql": SQL_ISSUE}, FINDING),
    # ----------------------------------------------------------------------------
    case("a Python comment explaining why in words passes (#422/AC-2)", {"a.py": PROSE_CLEAN}, ["no failures"], ok=True),
    case("a Python comment carrying ADR-N passes (#422/AC-2)", {"a.py": ADR_CLEAN}, ["no failures"], ok=True),
    case("a backticked issue number is prose about references (#422/AC-2)", {"a.py": QUOTED_CLEAN}, ["no failures"], ok=True),
    case(
        "a qualified reference, an entity and a fragment are not a bare issue number (#422/AC-2)",
        {"a.py": NOT_A_REFERENCE},
        ["no failures"],
        ok=True,
    ),
    case(
        "TypeScript prose, ADR-N, a directive, documentation, a string and a quoted number pass (#422/AC-2)",
        {"a.ts": SCRIPT_CLEAN},
        ["no failures"],
        ok=True,
    ),
    case("shell prose, a directive, a shebang and a string pass (#422/AC-2)", {"a.sh": SHELL_CLEAN}, ["no failures"], ok=True),
    case("SQL prose, a directive and a string pass (#422/AC-2)", {"a.sql": SQL_CLEAN}, ["no failures"], ok=True),
    case("a docstring is not a comment and is never flagged", {"a.py": DOCSTRING_CLEAN}, ["no failures"], ok=True),
    case(
        "shebang, coding, every license token, every tool directive and a separator pass",
        {"a.py": EXEMPT},
        ["no failures"],
        ok=True,
    ),
    # ----------------------------------------------------------------------------
    case(
        "a Python debt marker with its issue and commented-out code are delegated (#422/AC-3)",
        {"a.py": DEBT_MARKER},
        ["no failures"],
        ok=True,
    ),
    case(
        "a non-Python debt marker carrying its issue is not a finding (#422/AC-3)",
        {"a.ts": SCRIPT_MARKERS},
        ["no failures"],
        ok=True,
    ),
    # ----------------------------------------------------------------------------
    case("a traceability token in a Python test comment passes (#487/AC-1)", {"tests/test_retry.py": TRACE_PY}, ["no failures"], ok=True),
    case("a traceability token in a TypeScript spec comment passes (#487/AC-1)", {"src/retry.spec.ts": TRACE_SCRIPT}, ["no failures"], ok=True),
    case("a traceability token in a JavaScript test comment passes (#487/AC-1)", {"__tests__/retry.js": TRACE_SCRIPT}, ["no failures"], ok=True),
    case("a traceability token in a shell test comment passes (#487/AC-1)", {"tests/cleanup.sh": TRACE_SHELL}, ["no failures"], ok=True),
    case("a traceability token in a SQL test comment passes (#487/AC-1)", {"db/nullable_test.sql": TRACE_SQL}, ["no failures"], ok=True),
    case("a traceability token in a non-test Python comment fails (#487/AC-2)", {"src/retry.py": TRACE_PY}, FINDING),
    case("a traceability token in a non-test TypeScript comment fails (#487/AC-2)", {"src/retry.ts": TRACE_SCRIPT}, FINDING),
    case("a bare issue number beside a traceability token in a test fails (#487/AC-3)", {"tests/test_retry.py": TRACE_WITH_BARE}, FINDING),
    # ----------------------------------------------------------------------------
    case("--fix keeps a Python comment's words (#422/AC-4)", {CHECK: fix_keeps_python_prose}, [], ok=True),
    case("--fix keeps a TypeScript comment's words (#422/AC-4)", {CHECK: fix_keeps_script_prose}, [], ok=True),
    case("--fix keeps clean prose and passes (#422/AC-4)", {CHECK: fix_keeps_clean_prose}, [], ok=True),
    # ----------------------------------------------------------------------------
    case(
        "an issue number on a line the change did not touch is out of scope (#209/AC-5)",
        {BASELINE: {"a.py": ISSUE_FULL}, ARGS: STAGED, "b.py": CLEAN},
        ["2 file(s), no failures"],
        ok=True,
    ),
    case(
        "an issue number on a line the change adds is flagged (#209/AC-5)",
        {BASELINE: {"a.py": CLEAN}, ARGS: STAGED, "a.py": ADDS_ISSUE},
        ["[comment-pointers] condition 1", "added by this very change"],
    ),
    # ----------------------------------------------------------------------------
    case(
        "--changed with no revision is an error, not a pass (#209/AC-7)",
        {ARGS: ["--changed"], "a.py": ISSUE_FULL},
        ["needs a revision or range"],
    ),
    case(
        "--changed outside a repository is an error, not a pass (#209/AC-7)",
        {ARGS: ["--changed", "HEAD", "."], "a.py": ISSUE_FULL},
        ["--changed:"],
    ),
    case(
        "--changed --name-only is refused, not read as a clean tree",
        {BASELINE: {"a.py": CLEAN}, ARGS: ["--changed", "--name-only", "."], "a.py": ADDS_ISSUE},
        ["is not a revision or range"],
    ),
    # ----------------------------------------------------------------------------
    case(
        "a script lexer that loses its place skips the file, not just its tail (#211/AC-3)",
        {"a.ts": SCRIPT_LOST},
        ["skipped", "cannot be told"],
        ok=True,
    ),
    case(
        "a SQL backslash before a quote skips the file, not just its tail (#211/AC-3)",
        {"a.sql": SQL_BACKSLASH},
        ["skipped", "cannot be told"],
        ok=True,
    ),
    case(
        "a reader that cannot tell comments from data skips the file, no finding (#211/AC-3)",
        {"a.sql": SQL_UNSURE},
        ["skipped", "cannot be told"],
        ok=True,
    ),
    # ----------------------------------------------------------------------------
    case("an opted-out repository passes and says so (#406/AC-1, #422/AC-4)", {CHECK: opt_out_passes_and_says_so}, [], ok=True),
    case("--fix removes nothing in an opted-out repository (#406/AC-1, #422/AC-4)", {CHECK: opt_out_fix_removes_nothing}, [], ok=True),
    case("an opt-out file listing another id still reports (#406/AC-2)", {CHECK: opt_out_for_another_id_reports}, [], ok=True),
    case("no opt-out file still reports (#406/AC-2)", {CHECK: opt_out_absent_reports}, [], ok=True),
]


def write(root: Path, files: dict) -> None:
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *GIT_IDENTITY, *args], cwd=str(root), capture_output=True, check=True)


def commit(root: Path, subject: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-qm", subject)


def prepare(root: Path, files: dict) -> None:
    """The repository the hook meets: a baseline commit, then the change over it."""
    write(root, files[BASELINE])
    git(root, "init", "-q")
    for key, value in files.get(CONFIG, ()):
        git(root, "config", key, value)
    commit(root, "the tree before the change")
    git(root, "tag", "base")
    write(root, {rel: text for rel, text in files.items() if rel not in RESERVED})
    git(root, "add", "-A")
    if files.get(COMMITTED):
        commit(root, "the change under review")


def invoke(root: Path, argv: list[str]) -> tuple[int, str]:
    result = subprocess.run(
        [sys.executable, str(HOOK), *argv], cwd=str(root), capture_output=True, text=True
    )
    return result.returncode, result.stdout + result.stderr


def run(files: dict) -> tuple[int, str]:
    check = files.get(CHECK)
    if check is not None:
        return check()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if BASELINE in files:
            prepare(root, files)
        else:
            write(root, {rel: text for rel, text in files.items() if rel not in RESERVED})
        return invoke(root, list(files.get(ARGS, ["."])))


def problems_for(expect: list[str], ok: bool, code: int, output: str) -> list[str]:
    found = []
    if ok and code != 0:
        found.append("expected the hook to pass, it failed")
    if not ok and code == 0:
        found.append("expected the hook to fail, it passed")
    found.extend(f"expected {fragment!r} in the output" for fragment in expect if fragment not in output)
    return found


def main() -> int:
    failed = 0
    for name, files, expect, ok in CASES:
        code, output = run(files)
        problems = problems_for(expect, ok, code, output)
        if not problems:
            print(f"ok    {name}")
            continue
        failed += 1
        print(f"FAIL  {name}")
        for problem in problems:
            print(f"        {problem}")
        print("      --- hook output ---")
        for line in output.splitlines():
            print(f"      {line}")

    print()
    if failed:
        print(f"{failed} of {len(CASES)} cases failed.")
        return 1
    print(f"{len(CASES)} cases passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
