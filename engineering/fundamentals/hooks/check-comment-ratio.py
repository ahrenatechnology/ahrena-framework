#!/usr/bin/env python3
"""Detector for rules/comment-ratio.md: comments stay a small share of the code.

Decides one condition stated in one rule:

    engineering/fundamentals/rules/comment-ratio.md
      CLN-9. comment lines divided by code lines, in the lines a change adds,
             is below 0.10, from 20 added code lines

The subject is a change, over the whole diff and not per file, so `--changed`
is required: the spec goes to the same pinned diff check-comments.py and
check-structure.py use, through changes.py, and only the lines it adds count.

Comments are found by check-comments.py's own readers, so the two detectors
never disagree on what a comment is: Python through the tokenizer, TypeScript
and JavaScript through its lexer, shell and SQL by whole-line comments. A line
an exempt comment covers (shebang, coding declaration, license, directive,
separator) is not a comment line here, as the rule says; a documentation block
above an export is. A Python docstring is a string, so it is not a comment.

A code line is an added line that still holds something once its comments are
taken out, other than brackets, punctuation or an import. A line holding code
and a trailing comment counts once as each. A file whose comments a reader
cannot tell from its strings is skipped by name and its lines are not counted,
the same conservative direction check-comments.py takes.

Below 20 added code lines the ratio is printed and the run exits 0. From 20, a
ratio of 0.10 or more exits 1 with the counts and the files that carry the
comments. An unresolvable change exits 2. The repository opt-out is the one
check-comments.py reads, under the id `comment-ratio`.

Usage:
    python3 engineering/fundamentals/hooks/check-comment-ratio.py --changed --cached [path ...]
    python3 engineering/fundamentals/hooks/check-comment-ratio.py --changed origin/main...HEAD [path ...]
"""

from __future__ import annotations

import importlib.util
import io
import re
import subprocess
import sys
import tokenize
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from changes import CHANGED_FLAG, Unavailable, scoped, split_argv  # noqa: E402

_spec = importlib.util.spec_from_file_location("check_comments", HERE / "check-comments.py")
comments_module = importlib.util.module_from_spec(_spec)
sys.modules["check_comments"] = comments_module
_spec.loader.exec_module(comments_module)

THRESHOLD = 0.10
FLOOR = 20
OPT_OUT_ID = "comment-ratio"

NOT_CODE = re.compile(r"^[\s{}()\[\];,.:]*$")
IMPORT = re.compile(r"^\s*(import\s|from\s+\S+\s+import\s|export\s+\*\s+from\s|export\s+\{[^}]*\}\s+from\s)")


def opted_out() -> bool:
    """Whether the repository lists `comment-ratio` in its committed opt-out file."""
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
        ).stdout.strip()
        listing = (Path(top) / comments_module.OPT_OUT_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError, subprocess.SubprocessError):
        return False
    lines = (line.strip() for line in listing.splitlines())
    return OPT_OUT_ID in (line for line in lines if line and not line.startswith("#"))


def python_spans(text: str) -> list[tuple[int, int, int, bool]] | None:
    """Each Python comment as (line, start column, end column, counts), or None if it will not tokenise."""
    try:
        stream = tokenize.generate_tokens(io.StringIO(text).readline)
        tokens = [token for token in stream if token.type == tokenize.COMMENT]
    except (tokenize.TokenError, SyntaxError, IndentationError, ValueError):
        return None
    return [(t.start[0], t.start[1], t.end[1], not comments_module._exempt(t.string)) for t in tokens]


def other_spans(text: str, suffix: str) -> list[tuple[int, int, int, bool]] | None:
    """Each non-Python comment cut into per-line spans, or None when the reader cannot tell."""
    reader = comments_module.READERS[suffix]
    found = reader.read(text)
    if found is None:
        return None
    starts = [0]
    for at, char in enumerate(text):
        if char == "\n":
            starts.append(at + 1)
    spans: list[tuple[int, int, int, bool]] = []
    for comment in found:
        counts = comment.documents or not exempt_other(comment, reader.directives)
        for line in range(comment.line, comment.last + 1):
            begin = max(comment.start, starts[line - 1]) - starts[line - 1]
            stop = (starts[line] - 1 if line < len(starts) else len(text)) - starts[line - 1]
            end = min(comment.end - starts[line - 1], stop)
            spans.append((line, begin, end, counts))
    return spans


def exempt_other(comment, directives) -> bool:
    """check-comments' exemption, less the documentation block, which CLN-9 counts."""
    body = comment.body
    if not body:
        return True
    if comment.line == 1 and comment.text.startswith(comments_module.SHEBANG):
        return True
    if any(token in comment.text.lower() for token in comments_module.LICENSE_TOKENS):
        return True
    if directives.match(body):
        return True
    return comments_module._separator(body)


def count(text: str, suffix: str, lines: frozenset[int]) -> tuple[int, int] | None:
    """The (comment lines, code lines) among `lines` of one file, or None when it is skipped."""
    spans = python_spans(text) if suffix in comments_module.PYTHON_SUFFIXES else other_spans(text, suffix)
    if spans is None:
        return None
    rows = text.splitlines()
    by_line: dict[int, list[tuple[int, int, bool]]] = {}
    for line, begin, end, counts in spans:
        by_line.setdefault(line, []).append((begin, end, counts))
    comment_lines = code_lines = 0
    for line in sorted(lines):
        if line < 1 or line > len(rows):
            continue
        row = rows[line - 1]
        here = by_line.get(line, [])
        if any(counts for _, _, counts in here):
            comment_lines += 1
        rest = row
        for begin, end, _ in sorted(here, reverse=True):
            rest = rest[:begin] + rest[end:]
        if not NOT_CODE.match(rest) and not IMPORT.match(rest):
            code_lines += 1
    return comment_lines, code_lines


def tally(paths: list[Path], scope: dict[Path, frozenset[int]], base: Path) -> tuple[int, int, list[str]]:
    """The comment and code lines the change adds across its files, and the files carrying comments."""
    total_comments = total_code = 0
    carriers: list[str] = []
    for path in paths:
        lines = scope.get(path, frozenset())
        if not lines:
            continue
        rel = comments_module.display_path(path, base)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else type(exc).__name__
            print(f"{rel}\n    skipped, this file could not be read: {reason}", file=sys.stderr)
            continue
        counted = count(text, path.suffix, lines)
        if counted is None:
            comments_module.skipped(rel)
            continue
        total_comments += counted[0]
        total_code += counted[1]
        if counted[0]:
            carriers.append(f"{rel}: {counted[0]} comment lines")
    return total_comments, total_code, carriers


def decide(total_comments: int, total_code: int, carriers: list[str]) -> int:
    """Print the ratio and return the exit code the rule gives it."""
    ratio = total_comments / total_code if total_code else 0.0
    summary = f"comment-ratio: {total_comments} comment lines / {total_code} code lines added = {ratio:.2f}"
    if total_code < FLOOR:
        print(f"{summary}; below {FLOOR} added code lines, reported and not decided.")
        return 0
    if ratio < THRESHOLD:
        print(f"{summary}, below {THRESHOLD:.2f}.")
        return 0
    print(f"[comment-ratio] condition CLN-9: {summary}, at or above {THRESHOLD:.2f}.")
    for line in carriers:
        print(f"    {line}")
    print("    Delete the comments that restate the code; keep only those that say why.")
    return 1


def main(argv: list[str]) -> int:
    if opted_out():
        print(f"this repository opted out of {OPT_OUT_ID} via {comments_module.OPT_OUT_FILE}.")
        return 0
    rest, spec = split_argv(argv[1:])
    if spec is None:
        print(f"{CHANGED_FLAG} is required: the ratio is over the lines a change adds", file=sys.stderr)
        return 2
    base = Path.cwd()
    paths = comments_module.sources([Path(a).resolve() for a in rest] or [base])
    try:
        scope = scoped(spec, paths)
    except Unavailable:
        print(f"{CHANGED_FLAG}: git could not resolve the range {spec}", file=sys.stderr)
        return 2
    return decide(*tally(paths, scope, base))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
