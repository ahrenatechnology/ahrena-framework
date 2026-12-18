#!/usr/bin/env python3
"""Detector for SEC-1 of skills/reviewing-secrets: a credential written as a literal.

Reports, over the lines a change adds and in every file type, the first of
four shapes a line holds:

    provider-key       a key or token with a provider's own prefix
    private-key        the opening line of a private key block
    url-password       a URL that carries a password before its host
    secret-assignment  a value shaped like a generated secret, given to a name
                       that says it holds one, quoted or, outside source code,
                       unquoted; a default in a lookup of such a name counts

A finding names the file, the line and the class. It never prints the value,
because the output is read into transcripts and review comments.

Quiet by construction: a placeholder (`changeme`, `<password>`, a name with
`example` in it), a value interpolated or read from somewhere else, a name
that points at a secret rather than holding it (`_id`, `_arn`, `_name`), and a
password equal to its user, the default of a local database. A line carrying
an `ADR-N` pointer is exempt: the decision that the value is not live was
recorded.

A secret of readable words (`local-development-secret`) and one under a name
that says nothing pass this script. They are the reader's, in the same step.

Usage:
    python3 engineering/security/hooks/check-credentials.py [path ...]
    python3 engineering/security/hooks/check-credentials.py --changed origin/main...HEAD [path ...]
    python3 engineering/security/hooks/check-credentials.py --changed --cached [path ...]
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from pathlib import Path

from added_lines import Unavailable, changed_lines, split_argv

SOURCE = re.compile(r"\.(py|pyi|ts|tsx|mts|cts|js|jsx|mjs|cjs|go|rs|java|kt|kts|cs|rb|php|swift|scala|tf|tofu|hcl)$")
SKIP_DIRS = frozenset(".git .venv venv node_modules __pycache__ .terraform".split())
DECIDED = re.compile(r"\bADR-\d+\b")

PROVIDER_KEY = re.compile(
    r"(?<![A-Za-z0-9])("
    r"(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}|glpat-[\w-]{20,}"
    r"|[sr]k_live_[A-Za-z0-9]{16,}|sk-(?:ant|proj)-[\w-]{20,}"
    r"|xox[abprs]-[A-Za-z0-9-]{16,}|AIza[\w-]{35}|npm_[A-Za-z0-9]{36}"
    r")(?![A-Za-z0-9])"
)
PRIVATE_KEY = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY")
URL_PASSWORD = re.compile(r"\b[a-z][a-z0-9+.-]*://([^\s/:@\"'`]*):([^\s/@\"'`]+)@", re.IGNORECASE)

NAME = r"""(?P<name>[A-Za-z_][\w.-]*)["']?"""
SEPARATOR = r"""(?:\s*:\s*[A-Za-z][\w.\[\]| ]*=|\s*(?::=|=>|[:=,]))\s*(?:\$\{\w+:?-)?"""
QUOTED = re.compile(NAME + SEPARATOR + r"""[rbuf]?(?P<quote>["'`])(?P<value>[^\s"'`]{16,})(?P=quote)""")
UNQUOTED = re.compile(NAME + SEPARATOR + r"""(?P<value>[^\s"'`,;(){}\[\]]{16,})(?=[\s},;]|$)""")

HOLDS_SECRET = re.compile(r"passw(or)?d|passphrase|secret|token|credential|api_?key|private_?key|access_?key|[a-z0-9]_key$")
POINTS_ELSEWHERE = re.compile(
    r"_(id|ref|arn|name|path|file|url|uri|endpoint|version|type|ttl|hash|digest|fingerprint)$"
    r"|(public|publishable|cache|sort|partition|primary|foreign|idempotency|object)_key$"
)
WORD_START = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")

PLACEHOLDER = re.compile(r"example|change[-_]?me|placeholder|redacted|your[-_]|^(password|passwd|pass|pwd|secret|token)$|^(.)\2+$", re.IGNORECASE)
NOT_LITERAL = re.compile(r"^[$%]|[{}<>\[\]\\]|://")
HEX = re.compile(r"[0-9a-fA-F]{32,}")
MIN_BITS_PER_CHARACTER = 3.5

CORRECTION = {
    "provider-key": "a provider's key is written here. Read it from the environment or the secret store, and rotate it if it reached a commit.",
    "private-key": "a private key block is written here. Load it from the secret store, or generate it inside the test that uses it.",
    "url-password": "a URL carries its password here. Read the URL from the environment; in a test, compose it at run time.",
    "secret-assignment": "a name that holds a secret is given a literal here. Read it from the environment or the secret store; for a value that is not live, compose it at run time or record the decision and name its ADR on the line.",
}


def literal(value: str) -> bool:
    """Whether the text is a value in itself, not a placeholder or a reference."""
    return not (PLACEHOLDER.search(value) or NOT_LITERAL.search(value))


def generated(value: str) -> bool:
    """Whether the value is shaped like a generated secret rather than like words."""
    if HEX.fullmatch(value):
        return True
    counts = Counter(value)
    bits = -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())
    mixed = all(re.search(kind, value) for kind in ("[a-z]", "[A-Z]", "[0-9]"))
    return mixed and bits >= MIN_BITS_PER_CHARACTER


def holds_secret(name: str) -> bool:
    snake = re.sub(r"[.-]", "_", WORD_START.sub("_", name)).lower()
    return bool(HOLDS_SECRET.search(snake)) and not POINTS_ELSEWHERE.search(snake)


def assigns_secret(line: str, source: bool) -> bool:
    shapes = (QUOTED,) if source else (QUOTED, UNQUOTED)
    matches = (match for shape in shapes for match in shape.finditer(line))
    return any(holds_secret(m["name"]) and literal(m["value"]) and generated(m["value"]) for m in matches)


def credential(line: str, source: bool) -> str | None:
    """The class of the credential the line holds, if it holds one."""
    if any(literal(match.group(1)) for match in PROVIDER_KEY.finditer(line)):
        return "provider-key"
    if PRIVATE_KEY.search(line):
        return "private-key"
    if any(user != password and literal(password) for user, password in URL_PASSWORD.findall(line)):
        return "url-password"
    return "secret-assignment" if assigns_secret(line, source) else None


def walk(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for path in map(Path, paths or ["."]):
        files += [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file() and not SKIP_DIRS & set(p.parts))
    return files


def findings(paths: list[str], spec: str | None) -> list[str]:
    scopes = changed_lines(spec) if spec else None
    found = []
    for path in walk(paths):
        scope = None if scopes is None else scopes.get(path.resolve(), frozenset())
        if scope is not None and not scope:
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
        for number, line in enumerate(lines, start=1):
            if (scope is not None and number not in scope) or DECIDED.search(line):
                continue
            kind = credential(line, bool(SOURCE.search(path.name)))
            if kind:
                found.append(f"{path}:{number}\n    [SEC-1] {kind}: {CORRECTION[kind]}")
    return found


def main(argv: list[str]) -> int:
    try:
        paths, spec = split_argv(argv)
        found = findings(paths, spec)
    except Unavailable as error:
        print(f"check-credentials: cannot scope the change: {error.why}", file=sys.stderr)
        return 2
    for finding in found:
        print(finding)
    print(f"{len(found)} finding(s).")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
