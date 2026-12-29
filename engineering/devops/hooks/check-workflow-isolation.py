#!/usr/bin/env python3
"""Keep the code reviewer out of every workflow but its own.

Scans the workflow files (`.github/workflows/*.yml|yaml`) under each root it
is given, the current directory when none is, and reports every line that
names the reviewer, case-insensitively, as `path:line: ...`. A file whose
name starts with the reviewer's name is its own workflow and is not read.

The name lives in this script and nowhere else, so the workflows that run
the check pass it themselves.

Exit 0 when no line is reported, 1 when any is.

Usage:
    python3 engineering/devops/hooks/check-workflow-isolation.py [root ...]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterator

NAME = "argos"
EXTENSIONS = (".yml", ".yaml")


def workflows(root: Path) -> Iterator[Path]:
    directory = root / ".github" / "workflows"
    if not directory.is_dir():
        return
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.suffix.lower() not in EXTENSIONS:
            continue
        if path.name.lower().startswith(NAME):
            continue
        yield path


def findings(root: Path) -> Iterator[str]:
    for path in workflows(root):
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            if NAME in line.lower():
                yield f"{relative}:{number}: names {NAME} outside its own workflow ({NAME}*.yml): {line.strip()}"


def main(argv: list[str]) -> int:
    roots = [Path(arg) for arg in argv] or [Path.cwd()]
    reported = [finding for root in roots for finding in findings(root)]
    for finding in reported:
        print(finding)
    if reported:
        print(f"\n{len(reported)} line(s) name {NAME} outside its own workflow.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
