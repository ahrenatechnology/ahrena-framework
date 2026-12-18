"""The lines a change adds, for the hooks of this plugin.

`--changed <spec>` passes the spec to a pinned git diff; the hooks read only
the lines it adds. Standard library only, and no other plugin is imported, so
a plugin installed alone still runs its own gate.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

SPEC_OPTIONS = ("--cached", "--staged")
PINNED = ("--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/", "--unified=0")
UNMERGED = ("diff --cc ", "diff --combined ", "* Unmerged path ")
HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class Unavailable(Exception):
    """git could not say which lines the change added, so nothing was decided.

    The reason is a named field, `why`, so the run prints it and not the exception.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.why = reason


def git(args: list[str], cwd: Path) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True)
    if done.returncode != 0:
        raise Unavailable(done.stderr.decode("utf-8", "replace").strip() or f"git {args[0]} failed")
    return done.stdout.decode("utf-8", "replace")


def changed_lines(spec: str) -> dict[Path, frozenset[int]]:
    """The lines a pinned diff says the change adds, keyed by absolute path."""
    if spec.startswith("-") and spec not in SPEC_OPTIONS:
        raise Unavailable(f"{spec!r} is not a revision or range; the only options --changed takes are {', '.join(SPEC_OPTIONS)}")
    top = Path(git(["rev-parse", "--show-toplevel"], Path.cwd()).strip()).resolve()
    diff = git(["-c", "color.ui=false", "diff", spec, *PINNED], top)
    if any(row.startswith(UNMERGED) for row in diff.split("\n")):
        raise Unavailable("the diff holds an unresolved merge, so no line can be scoped")
    return parse_diff(diff, top)


def parse_diff(diff: str, top: Path) -> dict[Path, frozenset[int]]:
    added: dict[Path, set[int]] = {}
    current: set[int] | None = None
    remaining = 0
    for row in diff.split("\n"):
        if remaining:
            remaining -= 0 if row.startswith("\\") else 1
            continue
        if row.startswith("+++ b/"):
            current = added.setdefault((top / row[6:]).resolve(), set())
        elif row.startswith("+++ /dev/null"):
            current = None
        hunk = HUNK.match(row)
        if hunk:
            removed, start, count = int(hunk.group(1) or 1), int(hunk.group(2)), int(hunk.group(3) or 1)
            remaining = removed + count
            if current is not None:
                current.update(range(start, start + count))
    return {path: frozenset(lines) for path, lines in added.items()}


def split_argv(argv: list[str]) -> tuple[list[str], str | None]:
    if "--changed" not in argv:
        return argv, None
    at = argv.index("--changed")
    if at + 1 == len(argv):
        raise Unavailable("--changed needs a revision or range to pass to the diff")
    return argv[:at] + argv[at + 2 :], argv[at + 1]
