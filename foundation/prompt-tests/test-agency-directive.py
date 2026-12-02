#!/usr/bin/env python3
"""Tests for the directive `install.py` writes: the part that needs no model.

The prompt test in `agency-directive/` shows how a model behaves when it reads
the directive. This test shows what the model reads: the text `install.py`
writes into an instruction file is the template, between its two markers, with
what surrounds it untouched. It runs the installer as a consumer does, as a
subprocess against a throwaway repository and a throwaway Claude config
directory, so the real `~/.claude` is never read or written.

Covers #377/AC-2.

Usage:
    python3 foundation/prompt-tests/test-agency-directive.py
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTALLER = HERE.parents[1] / "engineering/development/skills/installing-the-agency/scripts/install.py"
START_MARKER = "<!-- ahrena:agency:start -->"
END_MARKER = "<!-- ahrena:agency:end -->"

spec = importlib.util.spec_from_file_location("install", INSTALLER)
install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install)

results: list[tuple[str, bool]] = []


def check(ok: bool, label: str) -> None:
    results.append((label, ok))


def run_installer(root: Path, config: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(config)}
    return subprocess.run([sys.executable, str(INSTALLER), *args, str(root)], capture_output=True, text=True, env=env)


def between_markers(text: str) -> str:
    start = text.index(START_MARKER)
    end = text.index(END_MARKER) + len(END_MARKER)
    return text[start:end]


def test_markers_are_the_documented_ones() -> None:
    """#377/AC-2: the markers a consumer greps for are the ones the installer uses."""
    check(install.START == START_MARKER, "AC-2: START is the documented start marker")
    check(install.END == END_MARKER, "AC-2: END is the documented end marker")


def test_written_directive_is_the_template() -> None:
    """#377/AC-2: a fresh repository gets the template, markers included, in both files."""
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as config:
        root = Path(tmp)
        done = run_installer(root, Path(config), "--language", "python")
        check(done.returncode == 0, "AC-2: the installer exits 0 on a fresh repository")
        for name in ("CLAUDE.md", "AGENTS.md"):
            text = (root / name).read_text(encoding="utf-8")
            written = between_markers(text)
            check(written == install.block(), f"AC-2: {name} carries the template block, byte for byte")
            check(written.startswith(START_MARKER + "\n"), f"AC-2: {name} block opens with the start marker")
            check(written.endswith("\n" + END_MARKER), f"AC-2: {name} block closes with the end marker")
            check(install.DIRECTIVE in written, f"AC-2: {name} carries the DIRECTIVE text")
            check(text.count(START_MARKER) == 1 and text.count(END_MARKER) == 1, f"AC-2: {name} carries each marker once")


def test_directive_names_the_entry() -> None:
    """#377/AC-2: the template tells the model where build work enters."""
    check("ahrena-engineering-development:athena" in install.DIRECTIVE, "AC-2: the template names the Athena agent")
    check("/issue-tl" in install.DIRECTIVE, "AC-2: the template names the command that opens her")


def test_refresh_replaces_only_the_block() -> None:
    """#377/AC-2: a stale block is replaced and the text around it is not."""
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as config:
        root = Path(tmp)
        stale = f"# Mine\n\nbefore\n\n{START_MARKER}\nold text\n{END_MARKER}\n\nafter\n"
        (root / "CLAUDE.md").write_text(stale, encoding="utf-8")
        run_installer(root, Path(config), "--platform", "claude", "--language", "python")
        text = (root / "CLAUDE.md").read_text(encoding="utf-8")
        check(between_markers(text) == install.block(), "AC-2: the stale block became the template")
        check(text.startswith("# Mine\n\nbefore\n\n") and text.endswith("\n\nafter\n"), "AC-2: the text around the block is untouched")
        check("old text" not in text, "AC-2: nothing of the stale block is left")
        again = run_installer(root, Path(config), "--check", "--platform", "claude", "--language", "python")
        check("present and current" in again.stdout, "AC-2: --check reports the written directive as current")


def main() -> int:
    test_markers_are_the_documented_ones()
    test_written_directive_is_the_template()
    test_directive_names_the_entry()
    test_refresh_replaces_only_the_block()
    failed = [label for label, ok in results if not ok]
    for label, ok in results:
        print(f"{'ok  ' if ok else 'FAIL'} {label}")
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
