#!/usr/bin/env python3
"""Detector for a plugin changed without a version raised in every manifest.

Claude Code updates an installed plugin only when its version changes: it
compares the version alone and names its cache directory by it, so a plugin
whose content changes under an unchanged version never reaches the people who
installed it. For every plugin the marketplace lists with a `source.path`, the
hook decides two conditions between a base revision and a head revision:

    1. at the head, the plugin's marketplace entry and each of its manifests
       that exists (`.claude-plugin`, `.cursor-plugin` and `.codex-plugin`,
       each `<path>/<folder>/plugin.json`) carry the same version
    2. when the pull request changes a file under the plugin's path and the
       plugin is listed at the base, its head version is strictly higher than
       its base version, compared as dotted integers

A plugin the base does not list only has to meet condition 1. The base is
taken where the head forked from it, its merge base, so a plugin trunk raised
after the branch was cut is not read as the branch lowering it. Everything is
read from git objects with `git show` and `git diff`, so the working tree is
never consulted and the two revisions can be any commits git knows.

Standard library only; git is the subject, not a dependency.

Usage:
    python3 contributing/hooks/check-plugin-version.py <base-rev> <head-rev>
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass

RULE = "plugin-version"
MARKETPLACE = ".claude-plugin/marketplace.json"
MANIFESTS = (".claude-plugin", ".cursor-plugin", ".codex-plugin")
FIX = "raise its patch version in all its manifests and its marketplace entry"

# The semver core, dotted integers, with an optional pre-release or build
# suffix that the comparison leaves out.
VERSION = re.compile(r"^(?P<core>[0-9]+(?:\.[0-9]+)*)(?:[-+].*)?$")


@dataclass
class Finding:
    where: str
    condition: int
    message: str

    def __str__(self) -> str:
        return f"{self.where}\n    [{RULE}] condition {self.condition}: {self.message}"


@dataclass(frozen=True)
class Plugin:
    name: str
    path: str
    version: str


def show(rev: str, path: str) -> str | None:
    """The file at the revision, or None when the revision does not hold it."""
    result = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def read_json(rev: str, path: str) -> dict[str, object] | None:
    """The JSON file at the revision, or None when the revision does not hold it."""
    text = show(rev, path)
    if text is None:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise SystemExit(f"{path} at {rev} is not JSON: {error}") from error
    return data if isinstance(data, dict) else {}


def plugins_at(rev: str) -> dict[str, Plugin]:
    """The marketplace's plugins with a source path, by name, at the revision."""
    data = read_json(rev, MARKETPLACE)
    entries = data.get("plugins") if data is not None else None
    found: dict[str, Plugin] = {}
    for entry in entries if isinstance(entries, list) else []:
        source = entry.get("source")
        if isinstance(source, dict) and isinstance(source.get("path"), str):
            path = source["path"].removeprefix("./").rstrip("/")
            found[entry["name"]] = Plugin(entry["name"], path, str(entry.get("version")))
    return found


def parse(version: str) -> tuple[int, ...] | None:
    match = VERSION.match(version)
    return tuple(int(part) for part in match.group("core").split(".")) if match else None


def versions_at(rev: str, plugin: Plugin) -> dict[str, str]:
    """Each place the plugin's version is written at the revision, by file."""
    versions = {f"{MARKETPLACE} ({plugin.name})": plugin.version}
    for folder in MANIFESTS:
        path = f"{plugin.path}/{folder}/plugin.json"
        data = read_json(rev, path)
        if data is not None:
            versions[path] = str(data.get("version"))
    return versions


def consistency(plugin: Plugin, versions: dict[str, str]) -> list[Finding]:
    """Condition 1: each manifest that differs from the version most of them carry."""
    counts = Counter(versions.values())
    agreed = max(counts, key=lambda version: (counts[version], version == plugin.version))
    findings = [
        Finding(where, 1, f"carries {version!r}, while the plugin's other manifests carry {agreed!r}; {FIX}")
        for where, version in versions.items()
        if version != agreed
    ]
    if not findings and parse(agreed) is None:
        findings.append(Finding(plugin.path, 1, f"{plugin.name} carries {agreed!r}, which is not dotted integers"))
    return findings


def changed(base: str, head: str, path: str) -> bool:
    result = subprocess.run(
        ["git", "diff", "--name-only", base, head, "--", path], capture_output=True, text=True
    )
    if result.returncode != 0:
        raise SystemExit(f"cannot diff {base} against {head}: {result.stderr.strip()}")
    return bool(result.stdout.strip())


def raised(plugin: Plugin, before: Plugin) -> list[Finding]:
    """Condition 2: the head version is above the base version."""
    old, new = parse(before.version), parse(plugin.version)
    if old is not None and new is not None and new > old:
        return []
    if plugin.version == before.version:
        message = f"{plugin.name} changed under {plugin.path}/ and still carries {plugin.version}; {FIX}"
    else:
        message = f"{plugin.name} goes from {before.version} to {plugin.version}, which is not higher; {FIX}"
    return [Finding(plugin.path, 2, message)]


def judge(base: str, head: str, plugin: Plugin, before: Plugin | None) -> list[Finding]:
    findings = consistency(plugin, versions_at(head, plugin))
    if findings or before is None or not changed(base, head, plugin.path):
        return findings
    return raised(plugin, before)


def fork_point(base: str, head: str) -> str:
    """The commit the head forked from the base, or the base when they share none."""
    result = subprocess.run(["git", "merge-base", base, head], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else base


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        raise SystemExit("usage: check-plugin-version.py <base-rev> <head-rev>")
    if any(rev.startswith("-") for rev in argv[1:]):
        raise SystemExit("a revision cannot start with '-'")
    head = argv[2]
    base = fork_point(argv[1], head)
    if show(head, MARKETPLACE) is None:
        raise SystemExit(f"cannot read {MARKETPLACE} at {head}")
    current = plugins_at(head)
    previous = plugins_at(base)
    findings: list[Finding] = []
    for name, plugin in current.items():
        findings.extend(judge(base, head, plugin, previous.get(name)))
    for finding in findings:
        print(finding)
    print(f"{len(current)} plugin(s), {len(findings)} failure(s).")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
