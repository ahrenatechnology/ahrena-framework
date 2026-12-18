#!/usr/bin/env python3
"""Tests for check-credentials.py.

Each case builds a change in a scratch repository, runs the hook as a
subprocess with `--changed HEAD~1...HEAD` and asserts on the exit code, on the
`file:line` and class of every finding, and on the absence of every reported
value from the output.

Every credential-shaped value is composed here at run time, so neither this
file nor the hook carries a literal a scanner would report.

Usage:
    python3 engineering/security/hooks/test-check-credentials.py
"""

from __future__ import annotations

import base64
import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "check-credentials.py"
FINDING = re.compile(r"^(\S+:\d+)\n\s+\[SEC-1\] ([a-z-]+):", re.MULTILINE)

DIGEST = hashlib.sha256(b"synthetic value for this test").digest()
KEY = base64.urlsafe_b64encode(DIGEST).decode()
PHRASE_KEY = base64.urlsafe_b64encode(b"a-readable-phrase-for-this-test!").decode()
MIXED = "Aa1" + base64.b64encode(DIGEST).decode()[:21].replace("/", "x").replace("+", "y")
HEX = DIGEST.hex()
SHORT = "".join(("Qz", "7", "kLp"))
AWS = "AK" + "IA" + HEX[:16].upper()
FORGE = "gh" + "p_" + (HEX * 2)[:36]
BLOCK = "-----BEGIN " + "RSA PRIVATE KEY-----"


def url(password: str, user: str = "app") -> str:
    return "postgresql://" + user + ":" + password + "@db.internal:5432/orders"


# (name, path, content, expected findings as "line class")
CASES = [
    ("#424/AC-1 a connection string used as a test vector", "tests/test_redaction.py", f'def test_masks():\n    assert mask("{url(SHORT)}") == "x"\n', ["2 url-password"]),
    ("#424/AC-1 a password with no user before it", "tests/test_cache.py", f'URL = "{url(SHORT, "")}"\n', ["1 url-password"]),
    ("#424/AC-2 an unquoted key in a compose file", "deploy/compose.yml", f"services:\n  api:\n    environment:\n      APP_FERNET_KEY: {KEY}\n", ["4 secret-assignment"]),
    ("#424/AC-2 a key that encodes a readable phrase", "deploy/compose.yml", f"environment:\n  APP_FERNET_KEY: {PHRASE_KEY}\n", ["2 secret-assignment"]),
    ("#424/AC-2 the list form of a compose environment", "compose.yaml", f"environment:\n  - STORE_KEY={KEY}\n", ["2 secret-assignment"]),
    ("#424/AC-2 a trailing comment does not hide the key", "compose.yaml", f"STORE_KEY: {KEY} # local only\n", ["1 secret-assignment"]),
    ("a quoted password in source", "app/settings.py", f'DB_PASSWORD = "{MIXED}"\n', ["1 secret-assignment"]),
    ("a typed constant in source", "app/settings.py", f'api_key: str = "{MIXED}"\n', ["1 secret-assignment"]),
    ("a JSON member", "config.json", f'{{"clientSecret": "{MIXED}"}}\n', ["1 secret-assignment"]),
    ("a hex secret in an env file", "prod.env", f"export SIGNING_SECRET={HEX}\n", ["1 secret-assignment"]),
    ("a default in an environment lookup", "app/settings.py", f'key = os.environ.get("SIGNING_KEY", "{MIXED}")\n', ["1 secret-assignment"]),
    ("a compose default", "compose.yml", "API_TOKEN: ${API_TOKEN:-" + MIXED + "}\n", ["1 secret-assignment"]),
    ("a provider key under any name", "docs/setup.md", f"Use `{AWS}` to connect.\n", ["1 provider-key"]),
    ("a forge token in a script", "run.sh", f"curl -H 'Authorization: {FORGE}'\n", ["1 provider-key"]),
    ("a private key block", "certs/dev.pem", f"{BLOCK}\n", ["1 private-key"]),
    ("two classes in two lines", "a.yml", f"URL: {url(SHORT)}\nTOKEN: {HEX}\n", ["1 url-password", "2 secret-assignment"]),
    ("#424/AC-4 a placeholder password", "README.md", "\n".join(url(p) for p in ("password", "changeme", "<password>", "***", "your-password")) + "\n", []),
    ("#424/AC-4 a password equal to its user, the local default", "compose.yml", f"URL: {url('app')}\n", []),
    ("#424/AC-4 an interpolated password", "app/db.py", 'a = f"' + url("{password}") + '"\nb = "' + url("${DB_PASSWORD}") + '"\nc = "' + url("%s") + '"\n', []),
    ("#424/AC-4 a variable and a secret store reference", "compose.yml", "A_KEY: ${A_KEY}\nB_KEY: ${{ secrets.B_KEY }}\nC_KEY: ${C_KEY:?set it}\n", []),
    ("#424/AC-4 a name that points at a secret", "values.yml", f"secretName: {MIXED}\ntoken_id: {MIXED}\nSECRET_ARN: {MIXED}\n", []),
    ("#424/AC-4 a line with a decision pointer", "compose.yml", f"STORE_KEY: {KEY} # development only, ADR-12\n", []),
    ("a value read in code is not a literal", "app/auth.py", "token = request.headers.get(AUTHORIZATION_HEADER_V2)\nsecret = settings.SigningSecretV2\n", []),
    ("a readable development word", "compose.yml", "JWT_SECRET: local-development-secret\n", []),
    ("a digest under another name", "package-lock.json", f'"integrity": "sha256-{base64.b64encode(DIGEST).decode()}"\n', []),
    ("a key that is an identifier", "app/cache.py", 'cache_key = "orders-by-customer-2024"\n', []),
    ("an address with a port and an at sign in the path", "docs/a.md", "See https://example.com:8080/@scope/package\n", []),
]


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args], cwd=repo, check=True, capture_output=True)


def commit(repo: Path, path: str, content: str) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")


def hook(repo: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run([sys.executable, str(HOOK), *args], cwd=repo, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def verdict(code: int, output: str, path: str, expected: list[str]) -> list[str]:
    """What is wrong with a run: its exit code, its findings, or a value it printed."""
    found = [f"{where} {kind}" for where, kind in FINDING.findall(output)]
    wanted = [f"{path}:{row}" for row in expected]
    wrong = [] if found == wanted else [f"expected {wanted}, found {found}"]
    wrong += [] if code == (1 if expected else 0) else [f"exit {code}"]
    values = (KEY, PHRASE_KEY, MIXED, HEX, SHORT, AWS, FORGE)
    return wrong + ["#424/AC-3 the output carries a value" for value in values if value in output]


def scratch(root: str) -> Path:
    repo = Path(root)
    git(repo, "init", "-q")
    commit(repo, "base.txt", "base\n")
    return repo


def run_case(path: str, content: str, expected: list[str]) -> list[str]:
    with tempfile.TemporaryDirectory() as root:
        repo = scratch(root)
        commit(repo, path, content)
        return verdict(*hook(repo, "--changed", "HEAD~1...HEAD"), path, expected)


def older_line_is_quiet() -> list[str]:
    with tempfile.TemporaryDirectory() as root:
        repo = scratch(root)
        commit(repo, "compose.yml", f"STORE_KEY: {KEY}\n")
        commit(repo, "compose.yml", f"STORE_KEY: {KEY}\nimage: web\n")
        return verdict(*hook(repo, "--changed", "HEAD~1...HEAD"), "compose.yml", [])


def paths_limit_the_run() -> list[str]:
    with tempfile.TemporaryDirectory() as root:
        repo = scratch(root)
        commit(repo, "compose.yml", f"STORE_KEY: {KEY}\n")
        quiet = verdict(*hook(repo, "--changed", "HEAD~1...HEAD", "base.txt"), "compose.yml", [])
        return quiet + verdict(*hook(repo, "--changed", "HEAD~1...HEAD", "compose.yml"), "compose.yml", ["1 secret-assignment"])


def unknown_revision_is_not_clean() -> list[str]:
    with tempfile.TemporaryDirectory() as root:
        code, _ = hook(scratch(root), "--changed", "no-such-revision")
        return [] if code == 2 else [f"exit {code}, expected 2"]


def own_files_are_clean() -> list[str]:
    code, output = hook(HOOK.parent, str(HOOK), str(Path(__file__).resolve()))
    return [] if code == 0 else [output]


def main() -> int:
    results = [(name, run_case(path, content, expected)) for name, path, content, expected in CASES]
    results += [
        ("a line the change did not add is not reported", older_line_is_quiet()),
        ("the paths given limit the run", paths_limit_the_run()),
        ("a revision git cannot resolve exits 2", unknown_revision_is_not_clean()),
        ("#424/AC-5 the hook and this file carry no literal", own_files_are_clean()),
    ]
    failed = [(name, wrong) for name, wrong in results if wrong]
    for name, wrong in failed:
        print(f"FAIL {name}: {'; '.join(wrong)}")
    print(f"{len(results) - len(failed)} of {len(results)} passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
