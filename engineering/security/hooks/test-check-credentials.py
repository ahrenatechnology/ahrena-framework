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
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "check-credentials.py"
FINDING = re.compile(r"^(\S+:\d+)\n\s+\[SEC-1\] ([a-z-]+):", re.MULTILINE)

DIGEST = hashlib.sha256(b"synthetic value for this test").digest()
KEY = base64.urlsafe_b64encode(DIGEST).decode()
PHRASE_KEY = base64.urlsafe_b64encode(b"a-readable-phrase-for-this-test!").decode()
MIXED = "Aa1" + base64.b64encode(DIGEST).decode()[:21].replace("/", "x").replace("+", "y")
HEX = DIGEST.hex()
BASE32 = base64.b32encode(DIGEST).decode().lower().rstrip("=")
LOWER_WORDS = "localdevelopment2024secretvalue"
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
    ("#424/AC-2 a double-quoted item of a compose list", "compose.yaml", f'environment:\n  - "STORE_KEY={KEY}"\n', ["2 secret-assignment"]),
    ("#424/AC-2 a single-quoted item of a compose list", "compose.yaml", f"environment:\n  - 'STORE_KEY={KEY}'\n", ["2 secret-assignment"]),
    ("#424/AC-2 a quoted assignment given to a container", "run.sh", f'docker run -e "API_TOKEN={KEY}" web\n', ["1 secret-assignment"]),
    ("#424/AC-2 a single-quoted assignment given to a container", "run.sh", f"docker run -e 'API_TOKEN={KEY}' web\n", ["1 secret-assignment"]),
    ("#424/AC-2 a quoted item in source", "app/env.py", f'ENV = ["STORE_KEY={KEY}"]\n', ["1 secret-assignment"]),
    ("#424/AC-2 an option with a value", "run.sh", f"tool --api-token={KEY} run\n", ["1 secret-assignment"]),
    ("a subscript assignment, double quotes", "app/settings.py", f'cfg["api_key"] = "{MIXED}"\n', ["1 secret-assignment"]),
    ("a subscript assignment, single quotes", "app/settings.py", f"cfg['api_key'] = '{MIXED}'\n", ["1 secret-assignment"]),
    ("a lower-case base32 token, unquoted", "compose.yml", f"API_TOKEN: {BASE32}\n", ["1 secret-assignment"]),
    ("a lower-case base32 token, quoted", "app/settings.py", f'API_TOKEN = "{BASE32}"\n', ["1 secret-assignment"]),
    ("a secret in a path with a non-ASCII character", "configuração.yml", f"STORE_KEY: {KEY}\n", ["1 secret-assignment"]),
    ("#424/AC-4 a placeholder password", "README.md", "\n".join(url(p) for p in ("password", "changeme", "<password>", "***", "your-password")) + "\n", []),
    ("#424/AC-4 a password equal to its user, the local default", "compose.yml", f"URL: {url('app')}\n", []),
    ("#424/AC-4 an interpolated password", "app/db.py", 'a = f"' + url("{password}") + '"\nb = "' + url("${DB_PASSWORD}") + '"\nc = "' + url("%s") + '"\n', []),
    ("#424/AC-4 a variable and a secret store reference", "compose.yml", "A_KEY: ${A_KEY}\nB_KEY: ${{ secrets.B_KEY }}\nC_KEY: ${C_KEY:?set it}\n", []),
    ("#424/AC-4 a name that points at a secret", "values.yml", f"secretName: {MIXED}\ntoken_id: {MIXED}\nSECRET_ARN: {MIXED}\n", []),
    ("#424/AC-4 a line with a decision pointer", "compose.yml", f"STORE_KEY: {KEY} # development only, ADR-12\n", []),
    ("a value read in code is not a literal", "app/auth.py", "token = request.headers.get(AUTHORIZATION_HEADER_V2)\nsecret = settings.SigningSecretV2\n", []),
    ("a readable development word", "compose.yml", "JWT_SECRET: local-development-secret\n", []),
    ("lower-case words and digits under a secret name", "compose.yml", f"JWT_SECRET: {LOWER_WORDS}\n", []),
    ("a quoted item that is not a secret", "compose.yaml", '  - "STORE_KEY=${STORE_KEY}"\n  - "CACHE_KEY=orders-by-customer-2024"\n', []),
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
    values = (KEY, PHRASE_KEY, MIXED, HEX, SHORT, AWS, FORGE, BASE32)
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


def missing_file_is_not_clean() -> list[str]:
    with tempfile.TemporaryDirectory() as root:
        repo = scratch(root)
        commit(repo, "compose.yml", f"STORE_KEY: {KEY}\n")
        os.remove(repo / "compose.yml")
        code, output = hook(repo, "--changed", "HEAD~1...HEAD")
        wrong = [] if code == 2 else [f"exit {code}, expected 2"]
        return wrong + ["the output carries a value" for value in (KEY,) if value in output]


def space_in_path_is_found() -> list[str]:
    with tempfile.TemporaryDirectory() as root:
        repo = scratch(root)
        commit(repo, "with space.yml", f"STORE_KEY: {KEY}\n")
        code, output = hook(repo, "--changed", "HEAD~1...HEAD")
        return [] if code == 1 and "with space.yml:1" in output else [f"exit {code}: {output}"]


def long_lines_are_read_in_time() -> list[str]:
    """Each shape of 200,000 characters on one line is read in under two seconds."""
    size = 200_000
    shapes = {
        "letters": "a" * size,
        "hex": "f" * size,
        "dotted": "a." * (size // 2),
        "hyphenated": "a-" * (size // 2),
        "underscored": "a_" * (size // 2),
        "whitespace": "a" + " " * size + "b",
        "after name": "a" + " " * size + ":",
        "schemes": "a://" * (size // 4),
        "scheme with dots": "a.b" * (size // 3) + "://",
        "userinfo": "a://a:" + "a:" * (size // 2),
        "quoted run": 'a="' + "b" * size,
        "assignments": "a=" * (size // 2) + "(",
        "named assignments": "token=" * (size // 6) + "(",
        "typed": "a: " + "b " * (size // 2),
        "private key words": "-----BEGIN " + "A " * (size // 2),
        "provider prefix": "ghp_" * (size // 4),
        "long option": "--" + "a-" * (size // 2),
    }
    with tempfile.TemporaryDirectory() as root:
        repo = scratch(root)
        for name, line in shapes.items():
            (repo / f"{name.replace(' ', '-')}.yml").write_text(line + "\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "long lines")
        wrong = []
        for name in shapes:
            started = time.monotonic()
            code, _ = hook(repo, "--changed", "HEAD~1...HEAD", f"{name.replace(' ', '-')}.yml")
            elapsed = time.monotonic() - started
            wrong += [f"{name}: {elapsed:.1f} s"] if elapsed > 2 else []
            wrong += [f"{name}: exit {code}"] if code not in (0, 1) else []
        return wrong


def docs_carry_the_hook() -> list[str]:
    """#424/AC-6: the skill names the hook in its sweep, and Janus's procedure permits running it."""
    plugin = HOOK.parent.parent
    skill = (plugin / "skills" / "reviewing-secrets" / "SKILL.md").read_text(encoding="utf-8")
    sweep = skill.split("## 3. ", 1)[-1].split("\n## ", 1)[0]
    janus = (plugin / "agents" / "janus.md").read_text(encoding="utf-8")
    step = next((row for row in janus.split("\n") if row.startswith("4. ")), "")
    wrong = [] if "check-credentials.py" in sweep else ["the sweep step does not name check-credentials.py"]
    return wrong + ([] if "the credential hook" in step and "Bash runs only" in step else ["step 4 of janus.md does not permit the credential hook"])


def own_files_are_clean() -> list[str]:
    here = Path(__file__).resolve()
    code, output = hook(HOOK.parent, str(HOOK), str(here), str(here.with_name("added_lines.py")), str(here.with_name("added_lines_test.py")))
    return [] if code == 0 else [output]


def main() -> int:
    results = [(name, run_case(path, content, expected)) for name, path, content, expected in CASES]
    results += [
        ("a line the change did not add is not reported", older_line_is_quiet()),
        ("the paths given limit the run", paths_limit_the_run()),
        ("a revision git cannot resolve exits 2", unknown_revision_is_not_clean()),
        ("a file the range adds to and the tree lacks exits 2", missing_file_is_not_clean()),
        ("a path with a space is found", space_in_path_is_found()),
        ("a line of 200,000 characters is read in time, whatever its shape", long_lines_are_read_in_time()),
        ("#424/AC-6 the skill names the hook and Janus permits it", docs_carry_the_hook()),
        ("#424/AC-5 the hook and this file carry no literal", own_files_are_clean()),
    ]
    failed = [(name, wrong) for name, wrong in results if wrong]
    for name, wrong in failed:
        print(f"FAIL {name}: {'; '.join(wrong)}")
    print(f"{len(results) - len(failed)} of {len(results)} passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
