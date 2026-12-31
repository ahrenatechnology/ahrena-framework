#!/usr/bin/env python3
"""Tests for install.py.

Each case builds a throwaway repository and a throwaway Claude config
directory, runs the script as a subprocess, and asserts on the exit code, the
report and the files. The config directory is always a temporary one, so no case
reads or writes the real `~/.claude`.

Usage:
    python3 engineering/development/skills/installing-the-agency/scripts/test-install.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "install.py"
AGENCY = json.loads((HERE.parent / "references" / "agency.json").read_text(encoding="utf-8"))
MARKETPLACE = HERE.parents[4] / ".claude-plugin" / "marketplace.json"

CORE = [f"{name}@ahrena" for name in AGENCY["plugins"]]
SOURCE = {"source": {"source": "github", "repo": "ahrenatechnology/ahrena-framework"}}


def run(root: Path, config: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(config)}
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args, str(root)],
        capture_output=True,
        text=True,
        env=env,
    )


def settings(root: Path) -> dict:
    return json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))


def user_settings(c: "Case") -> dict:
    return json.loads((c.config / "settings.json").read_text(encoding="utf-8"))


def put(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


class Case:
    """A repository and a config directory that live for one test."""

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = base / "repo"
        self.config = base / "config"
        self.root.mkdir()
        self.config.mkdir()
        return self

    def __exit__(self, *exc):
        self._tmp.cleanup()

    def run(self, *args: str) -> subprocess.CompletedProcess:
        """A project-scope run, which every case below was written for (#501/AC-3)."""
        return run(self.root, self.config, "--scope", "project", *args)

    def user(self, *args: str) -> subprocess.CompletedProcess:
        """A run with the default scope, the user's."""
        return run(self.root, self.config, *args)


def test_fresh_repo_writes_exact_shape() -> None:
    # Covers #224/AC-1: one run installs the nine plugins and writes the directive to both files.
    with Case() as c:
        r = c.run()
        expected = {
            "extraKnownMarketplaces": {"ahrena": SOURCE},
            "enabledPlugins": {plugin: True for plugin in CORE},
        }
        assert r.returncode == 0, "fresh: exit 0" + ": " + str(r.stderr)
        assert settings(c.root) == expected, "fresh: settings shape" + ": " + str(str(settings(c.root)))
        text = (c.root / ".claude" / "settings.json").read_text(encoding="utf-8")
        assert text.endswith("}\n") and '\n  "enabledPlugins"' in text, "fresh: two-space indent and trailing newline"
        assert "ref" not in json.dumps(settings(c.root)["extraKnownMarketplaces"]), "fresh: no ref on the marketplace"
        assert "ahrena:agency:start" in (c.root / "CLAUDE.md").read_text(encoding="utf-8"), "fresh: directive written"


def test_core_includes_llm_systems() -> None:
    """#453/AC-3: the llm-systems plugin is installed with the core."""
    assert "ahrena-engineering-llm-systems" in AGENCY["plugins"], "core: llm-systems listed"


def test_default_writes_every_file_present() -> None:
    with Case() as c:
        c.run()
        for name in ("CLAUDE.md", "AGENTS.md"):
            assert "ahrena:agency:start" in (c.root / name).read_text(encoding="utf-8"), name

    with Case() as c:
        (c.root / "CLAUDE.md").write_text("# Mine\n", encoding="utf-8")
        c.run()
        assert not (c.root / "AGENTS.md").exists(), "only the file present is written"
        assert "ahrena:agency:start" in (c.root / "CLAUDE.md").read_text(encoding="utf-8")

    with Case() as c:
        (c.root / "AGENTS.md").write_text("# Mine\n", encoding="utf-8")
        c.run()
        assert not (c.root / "CLAUDE.md").exists() and not (c.root / ".claude").exists(), "codex alone skips settings"

    with Case() as c:
        (c.root / "CLAUDE.md").write_text("# a\n", encoding="utf-8")
        (c.root / "AGENTS.md").write_text("# b\n", encoding="utf-8")
        r = c.run()
        assert r.returncode == 0, r.stderr
        for name in ("CLAUDE.md", "AGENTS.md"):
            assert "ahrena:agency:start" in (c.root / name).read_text(encoding="utf-8"), name


def test_platform_limits_the_run_to_one_file() -> None:
    with Case() as c:
        (c.root / "CLAUDE.md").write_text("# a\n", encoding="utf-8")
        (c.root / "AGENTS.md").write_text("# b\n", encoding="utf-8")
        c.run("--platform", "claude")
        assert "ahrena:agency" not in (c.root / "AGENTS.md").read_text(encoding="utf-8")
        assert "ahrena:agency" in (c.root / "CLAUDE.md").read_text(encoding="utf-8")


def test_check_reports_each_file() -> None:
    with Case() as c:
        c.run()
        md = c.root / "AGENTS.md"
        md.write_text(md.read_text(encoding="utf-8").replace("athena", "someone"), encoding="utf-8")
        r = c.run("--check")
        assert "claude: directive present" in r.stdout and "codex: directive STALE" in r.stdout, r.stdout
        assert r.returncode == 0, "a stale directive warns (#505/AC-1)"


def test_codex_note_only_when_agents_md_is_written() -> None:
    with Case() as c:
        (c.root / "CLAUDE.md").write_text("# a\n", encoding="utf-8")
        assert "max_depth" not in c.run().stdout, "no AGENTS.md in play"

    with Case() as c:
        assert "max_depth" in c.run().stdout, "AGENTS.md written"
        assert "max_depth" not in c.run().stdout, "second run writes nothing"


def test_bad_platform_is_reported_before_the_declaration_is_read() -> None:
    with Case() as c:
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(c.config), "AHRENA_AGENCY_URL": "file:///nonexistent"}
        r = subprocess.run([sys.executable, "-", "--platform", "vim", str(c.root)], input=SCRIPT.read_text(encoding="utf-8"), capture_output=True, text=True, env=env)
        assert r.returncode == 2 and "--platform is" in r.stderr, r.stderr


def test_piped_from_stdin() -> None:
    with Case() as c:
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(c.config), "AHRENA_AGENCY_URL": (HERE.parent / "references" / "agency.json").as_uri()}
        r = subprocess.run([sys.executable, "-", str(c.root)], input=SCRIPT.read_text(encoding="utf-8"), capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stderr
        assert user_settings(c)["enabledPlugins"]["ahrena-foundation@ahrena"] is True
        assert not (c.root / ".claude").exists(), "the one-liner writes the user's settings, not the repository's"
        assert (c.root / "CLAUDE.md").exists() and (c.root / "AGENTS.md").exists()


def test_preserves_other_keys_and_order() -> None:
    with Case() as c:
        put(
            c.root / ".claude" / "settings.json",
            '{"env": {"A": "1"}, "enabledPlugins": {"other@x": true}, "permissions": {"allow": ["Bash"]},'
            ' "extraKnownMarketplaces": {"mine": {"source": {"source": "github", "repo": "me/mine"}}}}',
        )
        r = c.run()
        data = settings(c.root)
        assert r.returncode == 0, "preserve: exit 0" + ": " + str(r.stderr)
        assert list(data) == ["env", "enabledPlugins", "permissions", "extraKnownMarketplaces"], "preserve: key order" + ": " + str(str(list(data)))
        assert list(data["enabledPlugins"])[0] == "other@x", "preserve: own entries first"
        assert data["env"] == {"A": "1"} and data["permissions"] == {"allow": ["Bash"]}, "preserve: other values intact"
        assert list(data["extraKnownMarketplaces"]) == ["mine", "ahrena"], "preserve: own marketplace first"


def test_disabled_entry_not_flipped() -> None:
    with Case() as c:
        put(c.root / ".claude" / "settings.json", {"enabledPlugins": {"ahrena-foundation@ahrena": False}})
        r = c.run()
        assert settings(c.root)["enabledPlugins"]["ahrena-foundation@ahrena"] is False, "disabled: still false"
        assert "ahrena-foundation@ahrena is disabled" in r.stdout, "disabled: reported" + ": " + str(r.stdout)
        assert settings(c.root)["enabledPlugins"]["ahrena-contributing@ahrena"] is True, "disabled: the others enabled"


def test_existing_marketplace_untouched() -> None:
    with Case() as c:
        mine = {"source": {"source": "github", "repo": "ahrenatechnology/ahrena-framework", "ref": "main"}}
        put(c.root / ".claude" / "settings.json", {"extraKnownMarketplaces": {"ahrena": mine}})
        r = c.run()
        assert settings(c.root)["extraKnownMarketplaces"]["ahrena"] == mine, "marketplace: kept with its ref"
        assert "already declared differently" in r.stdout, "marketplace: difference reported" + ": " + str(r.stdout)

    with Case() as c:
        put(c.root / ".claude" / "settings.json", {"extraKnownMarketplaces": {"ahrena": SOURCE}})
        r = c.run()
        assert "differently" not in r.stdout, "marketplace: identical entry not reported" + ": " + str(r.stdout)


def test_second_run_writes_nothing() -> None:
    # Covers #224/AC-2: a second run changes nothing.
    with Case() as c:
        c.run()
        settings_path = c.root / ".claude" / "settings.json"
        before = (settings_path.read_bytes(), (c.root / "CLAUDE.md").read_bytes() + (c.root / "AGENTS.md").read_bytes(), settings_path.stat().st_mtime_ns)
        r = c.run()
        after = (settings_path.read_bytes(), (c.root / "CLAUDE.md").read_bytes() + (c.root / "AGENTS.md").read_bytes(), settings_path.stat().st_mtime_ns)
        assert r.returncode == 0, "idempotent: exit 0" + ": " + str(r.stderr)
        assert before == after, "idempotent: nothing rewritten"
        assert "nothing written" in r.stdout and "already current" in r.stdout, "idempotent: says so" + ": " + str(r.stdout)

    with Case() as c:
        put(c.root / ".claude" / "settings.json", '{"enabledPlugins":{"x@y":true}}')
        c.run()
        c.run()
        assert settings(c.root)["enabledPlugins"]["x@y"] is True, "idempotent: reformatting not repeated"


def test_unchanged_file_keeps_its_formatting() -> None:
    with Case() as c:
        c.run()
        path = c.root / ".claude" / "settings.json"
        compact = json.dumps(settings(c.root))
        path.write_text(compact, encoding="utf-8")
        c.run()
        assert path.read_text(encoding="utf-8") == compact, "no rewrite when content is complete"


def test_malformed_json() -> None:
    with Case() as c:
        path = c.root / ".claude" / "settings.json"
        put(path, "{ not json")
        r = c.run()
        assert r.returncode == 2, "malformed: exit 2" + ": " + str(r.returncode)
        assert path.read_text(encoding="utf-8") == "{ not json", "malformed: file untouched"
        assert "not valid JSON" in r.stderr, "malformed: reported on stderr" + ": " + str(r.stderr)
        assert not (c.root / "CLAUDE.md").exists(), "malformed: directive not written either"

    with Case() as c:
        put(c.root / ".claude" / "settings.json", "[]")
        r = c.run()
        assert r.returncode == 2, "non-object: exit 2" + ": " + str(r.returncode)

    with Case() as c:
        put(c.root / ".claude" / "settings.json", {"enabledPlugins": []})
        r = c.run()
        assert r.returncode == 2, "wrong-typed enabledPlugins: exit 2" + ": " + str(r.returncode)


def test_language_detection() -> None:
    cases = {
        "pyproject.toml": "ahrena-engineering-python",
        "requirements.txt": "ahrena-engineering-python",
        "setup.py": "ahrena-engineering-python",
        "tsconfig.json": "ahrena-engineering-typescript",
        "package.json": "ahrena-engineering-typescript",
        "go.mod": "ahrena-engineering-go",
        "Cargo.toml": "ahrena-engineering-rust",
        "main.tf": "ahrena-engineering-terraform",
        "versions.tf": "ahrena-engineering-terraform",
        "terraform.tf": "ahrena-engineering-terraform",
        ".terraform.lock.hcl": "ahrena-engineering-terraform",
        "cdk.json": "ahrena-engineering-aws",
        "samconfig.toml": "ahrena-engineering-aws",
        "cloudbuild.yaml": "ahrena-engineering-gcp",
        ".gcloudignore": "ahrena-engineering-gcp",
        "azure.yaml": "ahrena-engineering-azure",
        "host.json": "ahrena-engineering-azure",
        ".github/workflows/": "ahrena-engineering-devops",
    }
    for marker, plugin in cases.items():
        with Case() as c:
            if marker.endswith("/"):
                (c.root / marker).mkdir(parents=True)
            else:
                (c.root / marker).write_text("", encoding="utf-8")
            c.run()
            extra = [p for p in settings(c.root)["enabledPlugins"] if p not in CORE]
            assert extra == [f"{plugin}@ahrena"], f"detect {marker}" + ": " + str(str(extra))

    with Case() as c:
        c.run()
        assert list(settings(c.root)["enabledPlugins"]) == CORE, "detect: none leaves only the core"

    with Case() as c:
        (c.root / ".github").mkdir()
        (c.root / ".github" / "workflows").write_text("", encoding="utf-8")
        c.run()
        assert list(settings(c.root)["enabledPlugins"]) == CORE, "detect: a file named like a directory marker is not one"

    with Case() as c:
        (c.root / "go.mod").write_text("", encoding="utf-8")
        (c.root / "Cargo.toml").write_text("", encoding="utf-8")
        c.run()
        extra = [p for p in settings(c.root)["enabledPlugins"] if p not in CORE]
        assert sorted(extra) == ["ahrena-engineering-go@ahrena", "ahrena-engineering-rust@ahrena"], "detect: two languages" + ": " + str(str(extra))


def test_language_flag() -> None:
    with Case() as c:
        (c.root / "pyproject.toml").write_text("", encoding="utf-8")
        c.run("--language", "go")
        extra = [p for p in settings(c.root)["enabledPlugins"] if p not in CORE]
        assert extra == ["ahrena-engineering-go@ahrena"], "--language replaces detection" + ": " + str(str(extra))

    with Case() as c:
        c.run("--language", "go", "--language", "rust")
        extra = [p for p in settings(c.root)["enabledPlugins"] if p not in CORE]
        assert extra == ["ahrena-engineering-go@ahrena", "ahrena-engineering-rust@ahrena"], "--language repeatable" + ": " + str(str(extra))

    with Case() as c:
        c.run("--language", "python,typescript")
        extra = [p for p in settings(c.root)["enabledPlugins"] if p not in CORE]
        assert extra == ["ahrena-engineering-python@ahrena", "ahrena-engineering-typescript@ahrena"], "--language comma list" + ": " + str(str(extra))

    with Case() as c:
        r = c.run("--language", "cobol")
        assert r.returncode == 2 and "cobol" in r.stderr, "--language unknown: exit 2" + ": " + str(r.stderr)
        assert not (c.root / ".claude").exists(), "--language unknown: nothing written"


def test_platform_codex_skips_settings() -> None:
    with Case() as c:
        r = c.run("--platform", "codex")
        assert r.returncode == 0, "codex: exit 0" + ": " + str(r.stderr)
        assert not (c.root / ".claude").exists(), "codex: no settings.json"
        assert "ahrena:agency:start" in (c.root / "AGENTS.md").read_text(encoding="utf-8"), "codex: AGENTS.md written"
        assert "max_depth" in r.stdout, "codex: depth note surfaced"


def test_bad_platform_reports_its_own_error() -> None:
    with Case() as c:
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(c.config), "AHRENA_AGENCY_URL": "file:///nonexistent/agency.json"}
        script = SCRIPT.read_text(encoding="utf-8")
        r = subprocess.run(
            [sys.executable, "-", "--platform", "cursor", str(c.root)],
            input=script,
            capture_output=True,
            text=True,
            env=env,
        )
        assert r.returncode == 2 and "--platform" in r.stderr and "cursor" in r.stderr, "bad platform: its own error" + ": " + str(r.stderr)
        assert "agency declaration" not in r.stderr, "bad platform: not masked by the load failure"


def test_codex_note_only_when_agents_md_is_targeted() -> None:
    with Case() as c:
        (c.root / "CLAUDE.md").write_text("# Mine\n", encoding="utf-8")
        r = c.run()
        assert "max_depth" not in r.stdout, "claude only: no depth note"

    with Case() as c:
        (c.root / "AGENTS.md").write_text("# a\n", encoding="utf-8")
        (c.root / "CLAUDE.md").write_text("# b\n", encoding="utf-8")
        assert "max_depth" in c.run().stdout, "both files: depth note"
        assert "max_depth" not in c.run("--platform", "claude").stdout, "--platform claude: no depth note"


ONE = "ahrena-foundation@ahrena"
SCOPES = {
    "project": lambda c: c.root / ".claude" / "settings.json",
    "local": lambda c: c.root / ".claude" / "settings.local.json",
    "user": lambda c: c.config / "settings.json",
}


def plugin_line(r: subprocess.CompletedProcess, plugin: str = ONE) -> str:
    return next((l for l in r.stdout.splitlines() if l.startswith(f"plugin: {plugin}")), "")


def core_with(**overrides) -> dict:
    return {
        "extraKnownMarketplaces": {"ahrena": SOURCE},
        "enabledPlugins": {**{p: True for p in CORE}, ONE: overrides["one"]},
    }


def test_check_on_an_empty_repository() -> None:
    # Covers #222/AC-2: --check reports every missing agency plugin.
    with Case() as c:
        r = c.run("--check")
        assert r.returncode == 1, f"exit 1: {r.returncode}"
        assert not (c.root / ".claude").exists() and not (c.root / "CLAUDE.md").exists(), "writes nothing"
        assert sum(l.endswith(" missing") for l in r.stdout.splitlines()) == len(CORE), r.stdout
        assert "ABSENT" in r.stdout, r.stdout


def test_check_on_an_installed_repository() -> None:
    with Case() as c:
        c.run()
        r = c.run("--check")
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.count(" enabled") == len(CORE), r.stdout


def test_check_counts_each_scope() -> None:
    for label, path_of in SCOPES.items():
        with Case() as c:
            put(path_of(c), {"enabledPlugins": {ONE: True}})
            assert " enabled" in plugin_line(c.run("--check")), label


def test_check_reports_a_disabled_plugin() -> None:
    with Case() as c:
        put(c.root / ".claude" / "settings.json", {"enabledPlugins": {ONE: False}})
        assert " disabled" in plugin_line(c.run("--check"))

    with Case() as c:
        c.run()
        put(c.root / ".claude" / "settings.json", core_with(one=False))
        assert c.run("--check").returncode == 1, "disabled and nowhere else"

    with Case() as c:
        c.run()
        put(c.root / ".claude" / "settings.json", core_with(one=False))
        put(c.config / "settings.json", {"enabledPlugins": {ONE: True}})
        assert c.run("--check").returncode == 0, "disabled here, enabled at user scope"


def test_check_reports_a_non_boolean_plugin_as_its_own_state() -> None:
    with Case() as c:
        c.run()
        put(c.root / ".claude" / "settings.json", core_with(one=["x"]))
        r = c.run("--check")
        assert r.returncode == 1, r.stdout
        assert " invalid" in plugin_line(r) and " missing" not in plugin_line(r), r.stdout
        assert "not true or false" in r.stdout, r.stdout


def test_install_leaves_a_non_boolean_plugin_alone_and_reports_it() -> None:
    with Case() as c:
        put(c.root / ".claude" / "settings.json", {"enabledPlugins": {ONE: "yes"}})
        r = c.run()
        assert settings(c.root)["enabledPlugins"][ONE] == "yes", "value kept"
        assert f"{ONE} is present, not boolean; left as is" in r.stdout, r.stdout


def test_check_reports_the_marketplace() -> None:
    with Case() as c:
        c.run()
        assert "marketplace: ahrena declared" in c.run("--check").stdout

    with Case() as c:
        c.run()
        put(c.root / ".claude" / "settings.json", {"enabledPlugins": {p: True for p in CORE}})
        r = c.run("--check")
        assert r.returncode == 1 and "marketplace: ahrena absent" in r.stdout, r.stdout

    with Case() as c:
        c.run()
        other = {"source": {"source": "github", "repo": "me/fork"}}
        data = {**settings(c.root), "extraKnownMarketplaces": {"ahrena": other}}
        put(c.root / ".claude" / "settings.json", data)
        r = c.run("--check")
        assert r.returncode == 0 and "declared differently" in r.stdout, r.stdout


def stale(c: "Case", name: str) -> None:
    md = c.root / name
    md.write_text(md.read_text(encoding="utf-8").replace("athena", "someone"), encoding="utf-8")


def test_check_warns_on_a_stale_directive() -> None:
    # Covers #505/AC-1 and #505/AC-4: a stale directive in either file warns and exits 0.
    with Case() as c:
        c.run()
        stale(c, "CLAUDE.md")
        stale(c, "AGENTS.md")
        r = c.run("--check")
        assert r.returncode == 0, r.stdout + r.stderr
        for name in ("CLAUDE.md", "AGENTS.md"):
            assert f"directive STALE in {name}" in r.stdout and "warning" in r.stdout, r.stdout


def test_bare_check_warns_on_a_stale_directive_at_project_scope() -> None:
    # Covers #505/AC-1 and #505/AC-3: a consumer's CI runs a bare --check; it judges project scope and warns.
    with Case() as c:
        c.run()
        stale(c, "CLAUDE.md")
        r = c.user("--check")
        assert "scope: project" in r.stdout and r.returncode == 0, r.stdout + r.stderr


def test_check_still_fails_beside_a_stale_directive() -> None:
    # Covers #505/AC-2 and #505/AC-4: a missing plugin, an absent marketplace or an absent directive still fails.
    with Case() as c:
        c.run()
        stale(c, "CLAUDE.md")
        data = settings(c.root)
        data["enabledPlugins"].pop(CORE[0])
        put(c.root / ".claude" / "settings.json", data)
        r = c.run("--check")
        assert r.returncode == 1 and "STALE" in r.stdout, r.stdout
    with Case() as c:
        c.run()
        stale(c, "CLAUDE.md")
        data = settings(c.root)
        data.pop("extraKnownMarketplaces")
        put(c.root / ".claude" / "settings.json", data)
        assert c.run("--check").returncode == 1
    with Case() as c:
        c.run()
        stale(c, "CLAUDE.md")
        (c.root / "AGENTS.md").write_text("no directive here\n", encoding="utf-8")
        r = c.run("--check")
        assert r.returncode == 1 and "ABSENT" in r.stdout, r.stdout
    with Case() as c:
        c.run()
        stale(c, "CLAUDE.md")
        put(c.root / ".claude" / "settings.json", "{not json")
        assert c.run("--check").returncode == 2


def importing(c: "Case", claude: str = "@AGENTS.md\n") -> Path:
    """An installed repository whose CLAUDE.md is `claude` and whose AGENTS.md has the block."""
    c.run()
    path = c.root / "CLAUDE.md"
    path.write_text(claude, encoding="utf-8")
    return path


def test_check_accepts_a_claude_md_that_imports_agents_md() -> None:
    # Covers #661/AC-1 and #395/AC-1: the imported AGENTS.md carries the directive for CLAUDE.md.
    for text in ("@AGENTS.md\n", "# Mine\n\nSee @./AGENTS.md for the rules.\n"):
        with Case() as c:
            importing(c, text)
            r = c.run("--check")
            assert r.returncode == 0, r.stdout + r.stderr
            assert "claude: directive present and current in AGENTS.md, imported by CLAUDE.md" in r.stdout, r.stdout


def test_check_warns_on_a_stale_directive_that_is_imported() -> None:
    # Covers #661/AC-1 and #395/AC-1: an imported stale block warns, as an inline one does.
    with Case() as c:
        importing(c)
        stale(c, "AGENTS.md")
        r = c.run("--check")
        assert r.returncode == 0, r.stdout + r.stderr
        assert "claude: directive STALE in AGENTS.md, imported by CLAUDE.md" in r.stdout, r.stdout


def test_write_adds_no_inline_block_beside_the_import() -> None:
    # Covers #661/AC-1 and #395/AC-2: CLAUDE.md is left as it was, and AGENTS.md is still refreshed.
    with Case() as c:
        path = importing(c)
        stale(c, "AGENTS.md")
        r = c.run()
        assert r.returncode == 0, r.stdout + r.stderr
        assert path.read_text(encoding="utf-8") == "@AGENTS.md\n", path.read_text(encoding="utf-8")
        assert "codex: refreshed the directive in AGENTS.md" in r.stdout, r.stdout


def test_first_write_puts_the_block_only_in_the_imported_file() -> None:
    # Covers #661/AC-1 and #395/AC-2: AGENTS.md gains the block in the same run, so CLAUDE.md needs none.
    with Case() as c:
        put(c.root / "CLAUDE.md", "@AGENTS.md\n")
        put(c.root / "AGENTS.md", "# Mine\n")
        c.run()
        assert (c.root / "CLAUDE.md").read_text(encoding="utf-8") == "@AGENTS.md\n", "no inline block"
        assert "ahrena:agency:start" in (c.root / "AGENTS.md").read_text(encoding="utf-8"), "block in AGENTS.md"
        assert c.run("--check").returncode == 0


def test_check_still_reports_a_claude_md_without_block_or_import() -> None:
    # Covers #661/AC-1 and #395/AC-3: naming AGENTS.md without importing it is not carrying the directive.
    for text in (
        "# Mine\n",
        "See AGENTS.md\n",
        "Write `@AGENTS.md` to import it\n",
        "```\n@AGENTS.md\n```\n",
        "<!--\n@AGENTS.md\n-->\n",
        "@AGENTS.md.bak\n",
        "me@AGENTS.md\n",
    ):
        with Case() as c:
            importing(c, text)
            r = c.run("--check")
            assert r.returncode == 1 and "claude: directive ABSENT from CLAUDE.md" in r.stdout, text + r.stdout


def test_check_reports_an_import_of_a_file_without_the_block() -> None:
    # Covers #661/AC-1 and #395/AC-3: the import counts only when AGENTS.md has the block.
    with Case() as c:
        importing(c)
        put(c.root / "AGENTS.md", "# Mine\n")
        r = c.run("--check")
        assert r.returncode == 1 and "claude: directive ABSENT from CLAUDE.md" in r.stdout, r.stdout


def test_write_adds_the_block_when_the_imported_file_lacks_it() -> None:
    # Covers #661/AC-1 and #395/AC-2: with AGENTS.md out of the run and without the block, CLAUDE.md gains it.
    with Case() as c:
        put(c.root / "CLAUDE.md", "@AGENTS.md\n")
        put(c.root / "AGENTS.md", "# Mine\n")
        c.run("--platform", "claude")
        text = (c.root / "CLAUDE.md").read_text(encoding="utf-8")
        assert text.startswith("@AGENTS.md\n") and "ahrena:agency:start" in text, text


def test_check_expects_the_language_plugin() -> None:
    with Case() as c:
        c.run()
        (c.root / "go.mod").write_text("", encoding="utf-8")
        r = c.run("--check")
        assert r.returncode == 1 and "ahrena-engineering-go@ahrena missing" in r.stdout, r.stdout


def test_check_on_malformed_settings() -> None:
    with Case() as c:
        put(c.root / ".claude" / "settings.json", "{ not json")
        assert c.run("--check").returncode == 2


def test_directive_untouched_around_markers() -> None:
    with Case() as c:
        (c.root / "CLAUDE.md").write_text("# Mine\n\nkeep this\n", encoding="utf-8")
        c.run()
        text = (c.root / "CLAUDE.md").read_text(encoding="utf-8")
        assert text.startswith("# Mine\n\nkeep this\n"), "directive: surrounding content kept"


def test_script_is_resolved_from_the_plugin_root() -> None:
    # Covers #221/AC-1: the command and the skill run install.py from the plugin's own root.
    delivery = HERE.parents[2]
    for doc in (delivery / "commands" / "install-agency.md", HERE.parent / "SKILL.md"):
        runs = [l for l in doc.read_text(encoding="utf-8").splitlines() if l.startswith("python3 ") and "install.py" in l]
        assert runs, f"{doc.name}: invokes install.py"
        for line in runs:
            assert "${CLAUDE_PLUGIN_ROOT}/skills/installing-the-agency/scripts/install.py" in line or "<skill-dir>/scripts/install.py" in line, f"{doc.name}: plugin-relative: {line}"


def test_readme_documents_the_agency_install() -> None:
    # Covers #222/AC-1: the README has an "Install the agency" section that lists the plugins.
    readme = (HERE.parents[4] / "README.md").read_text(encoding="utf-8")
    assert "## Install the agency" in readme, "readme: install section"
    section = readme.split("## Install the agency", 1)[1].split("\n## ", 1)[0]
    for plugin in AGENCY["plugins"]:
        assert plugin in section, f"readme: lists {plugin}"


def test_declared_plugins_exist_in_marketplace() -> None:
    published = {p["name"] for p in json.loads(MARKETPLACE.read_text(encoding="utf-8"))["plugins"]}
    declared = set(AGENCY["plugins"]) | {spec["plugin"] for spec in AGENCY["languages"].values()}
    missing = sorted(declared - published)
    assert not missing, "agency.json: every plugin is in marketplace.json" + ": " + str(f"missing: {missing}")
    assert AGENCY["marketplace"]["name"] == json.loads(MARKETPLACE.read_text(encoding="utf-8"))["name"], "agency.json: marketplace name matches"


OLD_DIRECTIVE = (
    "## Build work enters through the agency\n\n"
    "Build work enters through the `athena` agent. She plans the issue, routes the\n"
    "concern, and delegates each layer to `iris` (frontend), `apollo` (backend) or\n"
    "`clio` (data), running the develop→Argos loop (at most three rounds) before each\n"
    "stacked pull request. Do not implement build work directly — delegate to the\n"
    "agency. Athena orchestrates; she does not write production code, pass a review\n"
    "verdict, or apply a fix."
)
DEVELOPMENT = "ahrena-engineering-development"
DELIVERY = "ahrena-engineering-delivery"


def old_install(c: "Case") -> None:
    """A repository installed before the split: the delivery plugin alone, and the old directive."""
    old_plugins = [f"{p}@ahrena" for p in AGENCY["plugins"] if p != DEVELOPMENT]
    put(
        c.root / ".claude" / "settings.json",
        {"extraKnownMarketplaces": {"ahrena": SOURCE}, "enabledPlugins": {p: True for p in old_plugins}},
    )
    start = "<!-- ahrena:agency:start -->"
    end = "<!-- ahrena:agency:end -->"
    (c.root / "CLAUDE.md").write_text(f"# Rules\n\n{start}\n{OLD_DIRECTIVE}\n{end}\n", encoding="utf-8")


def test_old_plugin_set_is_brought_to_both_plugins() -> None:
    # Covers #269/AC-1: a repository with only the delivery plugin ends with both, and the directive refreshed.
    with Case() as c:
        old_install(c)
        r = c.run()
        enabled = settings(c.root)["enabledPlugins"]
        assert r.returncode == 0, r.stdout + r.stderr
        assert enabled.get(f"{DEVELOPMENT}@ahrena") is True and enabled.get(f"{DELIVERY}@ahrena") is True, enabled
        text = (c.root / "CLAUDE.md").read_text(encoding="utf-8")
        assert "ahrena-engineering-development:athena" in text and text.startswith("# Rules"), text


def test_old_plugin_set_second_run_changes_nothing() -> None:
    # Covers #269/AC-2: after the migration a second run writes nothing.
    with Case() as c:
        old_install(c)
        c.run()
        settings_path = c.root / ".claude" / "settings.json"
        before = (settings_path.read_bytes(), (c.root / "CLAUDE.md").read_bytes())
        r = c.run()
        after = (settings_path.read_bytes(), (c.root / "CLAUDE.md").read_bytes())
        assert r.returncode == 0 and before == after, r.stdout + r.stderr


def test_check_names_the_plugin_missing_on_the_old_set() -> None:
    # Covers #269/AC-3: --check on the old state reports the development plugin by name, and the stale directive.
    with Case() as c:
        old_install(c)
        r = c.run("--check")
        assert r.returncode == 1, r.stdout
        assert plugin_line(r, DEVELOPMENT).startswith(f"plugin: {DEVELOPMENT}") and "missing" in plugin_line(r, DEVELOPMENT), r.stdout
        assert "STALE" in r.stdout, r.stdout


def test_directive_agents_are_defined_by_declared_plugins() -> None:
    # Covers #348/AC-1: every agent the directive names has its plugin in agency.json `plugins`.
    import importlib.util
    import re

    spec = importlib.util.spec_from_file_location("agency_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    owner = {}
    for agent_file in HERE.parents[4].glob("engineering/*/agents/*.md"):
        plugin = json.loads((agent_file.parents[1] / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["name"]
        owner[agent_file.stem] = plugin
    cited = {name for name in re.findall(r"`(\w+)`", module.DIRECTIVE) if name in owner}
    assert "athena" in cited, f"directive cites: {sorted(cited)}"
    missing = sorted(f"{name} ({owner[name]})" for name in cited if owner[name] not in AGENCY["plugins"])
    assert not missing, f"agency.json: plugin missing for {missing}"


def test_shared_communication_reaches_both_instruction_files() -> None:
    """#404/AC-3: bind the canonical rule without replacing project instructions."""
    with Case() as c:
        for name in ("AGENTS.md", "CLAUDE.md"):
            (c.root / name).write_text("# Project instructions\n\nKeep local conventions.\n", encoding="utf-8")
        result = c.run()
        assert result.returncode == 0, result.stdout
        for name in ("AGENTS.md", "CLAUDE.md"):
            text = (c.root / name).read_text()
            assert "Keep local conventions." in text
            assert "[person-facing-text](ahrena-foundation:rules/person-facing-text.md)" in text
            assert "nontechnical readers" in text and "evidence-bounded claims" in text
        assert c.run("--check").returncode == 0


def test_recurring_failure_rule_names_trigger_and_actions() -> None:
    """#445/AC-1: the rule exists and names the trigger and the three actions."""
    rule = HERE.parents[4] / "foundation" / "rules" / "automating-recurring-failures.md"
    assert rule.is_file(), f"the rule is missing: {rule}"
    text = rule.read_text(encoding="utf-8")
    for needle in ("seen twice", "opening-issues", "writing-hooks", "argos", "merged"):
        assert needle in text, f"the rule does not name {needle!r}"


def test_recurring_failure_rule_reaches_both_instruction_files() -> None:
    """#445/AC-2: the directive links the rule that turns a recurring failure into a check."""
    link = "[automating-recurring-failures](ahrena-foundation:rules/automating-recurring-failures.md)"
    rule = HERE.parents[4] / "foundation" / "rules" / "automating-recurring-failures.md"
    assert rule.is_file(), f"the linked rule is missing: {rule}"
    with Case() as c:
        for name in ("AGENTS.md", "CLAUDE.md"):
            (c.root / name).write_text("# Project instructions\n", encoding="utf-8")
        result = c.run()
        assert result.returncode == 0, result.stdout
        for name in ("AGENTS.md", "CLAUDE.md"):
            assert link in (c.root / name).read_text(encoding="utf-8"), f"{name} does not link the rule"
        assert c.run("--check").returncode == 0
    codex = HERE.parent / "references" / "AGENTS.codex.md"
    assert link in codex.read_text(encoding="utf-8"), "AGENTS.codex.md does not quote the new line"


AUTO = {**SOURCE, "autoUpdate": True}


def record(scope: str, project: str | None = None, version: str = "0.2.0") -> dict:
    entry = {"scope": scope, "installPath": f"/cache/{version}", "version": version}
    return {**entry, "projectPath": project} if project else entry


def installed(c: "Case") -> Path:
    return c.config / "plugins" / "installed_plugins.json"


def test_default_scope_writes_the_user_settings_with_auto_update() -> None:
    # Covers #501/AC-1: the default run declares the marketplace with autoUpdate in the user's settings.
    with Case() as c:
        put(c.config / "settings.json", {"theme": "dark"})
        r = c.user()
        data = user_settings(c)
        assert r.returncode == 0, r.stdout + r.stderr
        assert data["extraKnownMarketplaces"] == {"ahrena": AUTO}, data
        assert all(data["enabledPlugins"][p] is True for p in CORE), data
        assert data["theme"] == "dark" and list(data)[0] == "theme", "user: own keys kept first"
        assert not (c.root / ".claude").exists(), "user: the repository's settings are not written"
        assert "ahrena:agency:start" in (c.root / "CLAUDE.md").read_text(encoding="utf-8"), "user: directive still per repository"


def test_user_scope_turns_on_auto_update_for_an_existing_entry() -> None:
    # Covers #501/AC-1: an existing user entry with the same source gains autoUpdate, a different one is kept.
    with Case() as c:
        put(c.config / "settings.json", {"extraKnownMarketplaces": {"ahrena": SOURCE}})
        r = c.user()
        assert user_settings(c)["extraKnownMarketplaces"]["ahrena"] == AUTO, r.stdout
        assert "turned on autoUpdate" in r.stdout, r.stdout

    with Case() as c:
        off = {**SOURCE, "autoUpdate": False}
        put(c.config / "settings.json", {"extraKnownMarketplaces": {"ahrena": off}})
        r = c.user()
        assert user_settings(c)["extraKnownMarketplaces"]["ahrena"] == off, "user: an explicit false is the owner's"
        assert "declared differently" in r.stdout, r.stdout


def test_user_scope_second_run_changes_nothing() -> None:
    # Covers #501/AC-2: a second user-scope run writes nothing.
    with Case() as c:
        c.user()
        path = c.config / "settings.json"
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        r = c.user()
        assert r.returncode == 0 and before == (path.read_bytes(), path.stat().st_mtime_ns), r.stdout
        assert "already current" in r.stdout, r.stdout


def test_project_scope_keeps_the_earlier_write() -> None:
    # Covers #501/AC-3: --scope project writes the repository's settings without autoUpdate.
    with Case() as c:
        r = c.run()
        assert r.returncode == 0, r.stderr
        assert settings(c.root)["extraKnownMarketplaces"] == {"ahrena": SOURCE}
        assert not (c.config / "settings.json").exists(), "project: the user's settings are not written"


def test_check_without_scope_judges_a_repository_install_at_project_scope() -> None:
    # Covers #501/AC-3: a repository's CI runs --check with no scope and an empty user config.
    with Case() as c:
        c.run()
        r = c.user("--check")
        assert r.returncode == 0 and "scope: project" in r.stdout, r.stdout + r.stderr

    with Case() as c:
        c.user()
        r = c.user("--check")
        assert r.returncode == 0 and "scope: user" in r.stdout, r.stdout + r.stderr


def test_clean_removes_only_the_stale_agency_records() -> None:
    # Covers #501/AC-4: project and local records of ahrena plugins go, every other record stays.
    with Case() as c:
        data = {"version": 2, "plugins": {
            ONE: [record("project", "/a"), record("user", version="0.3.0"), record("local", "/b")],
            "ahrena-contributing@ahrena": [record("project", "/a")],
            "other@elsewhere": [record("project", "/a")],
        }}
        put(installed(c), data)
        r = c.user("--clean-project-installs")
        after = json.loads(installed(c).read_text(encoding="utf-8"))
        assert r.returncode == 0, r.stdout + r.stderr
        assert after["plugins"] == {ONE: [record("user", version="0.3.0")], "other@elsewhere": [record("project", "/a")]}, after
        assert after["version"] == 2, after
        assert json.loads(installed(c).with_name("installed_plugins.json.bak").read_text(encoding="utf-8")) == data, "backup kept"
        assert "removed 3 project-scope record(s)" in r.stdout, r.stdout
        assert user_settings(c)["extraKnownMarketplaces"]["ahrena"] == AUTO, "the install itself still runs"


def test_clean_removes_the_repository_install_and_keeps_its_choices() -> None:
    # Covers #501/AC-4: the repository's ahrena marketplace and enabled plugins go; false and other keys stay.
    with Case() as c:
        put(c.root / ".claude" / "settings.json", {
            "permissions": {"allow": ["Bash"]},
            "extraKnownMarketplaces": {"ahrena": SOURCE, "mine": SOURCE},
            "enabledPlugins": {ONE: True, "ahrena-engineering-go@ahrena": False, "x@mine": True},
        })
        put(c.root / ".claude" / "settings.local.json", {"enabledPlugins": {"ahrena-contributing@ahrena": True}})
        r = c.user("--clean-project-installs")
        assert r.returncode == 0, r.stdout + r.stderr
        assert settings(c.root) == {
            "permissions": {"allow": ["Bash"]},
            "extraKnownMarketplaces": {"mine": SOURCE},
            "enabledPlugins": {"ahrena-engineering-go@ahrena": False, "x@mine": True},
        }, settings(c.root)
        local = json.loads((c.root / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        assert local == {"enabledPlugins": {}}, local


def test_clean_refuses_check_and_project_scope() -> None:
    with Case() as c:
        for args in (("--clean-project-installs", "--check"), ("--clean-project-installs", "--scope", "project")):
            r = c.user(*args)
            assert r.returncode == 2 and "--clean-project-installs" in r.stderr, r.stderr


def test_clean_on_a_malformed_records_file_touches_nothing() -> None:
    with Case() as c:
        put(installed(c), "{ not json")
        r = c.user("--clean-project-installs")
        assert r.returncode == 2 and installed(c).read_text(encoding="utf-8") == "{ not json", r.stderr
        assert not (c.config / "settings.json").exists(), "nothing written"


def test_check_reports_stale_project_installs() -> None:
    # Covers #501/AC-5: --check at user scope fails on project-scope records and names the cleanup.
    with Case() as c:
        c.user()
        assert c.user("--check").returncode == 0, c.user("--check").stdout
        put(installed(c), {"version": 2, "plugins": {ONE: [record("project", "/a"), record("project", "/b")]}})
        r = c.user("--check")
        assert r.returncode == 1, r.stdout
        assert "2 project-scope record(s)" in r.stdout and "for 2 repositories" in r.stdout, r.stdout
        assert "--clean-project-installs" in r.stdout, r.stdout


def test_check_fails_on_a_user_marketplace_without_auto_update() -> None:
    # Covers #501/AC-5: a user-scope marketplace that does not update itself fails the check.
    with Case() as c:
        c.user()
        data = user_settings(c)
        data["extraKnownMarketplaces"]["ahrena"] = SOURCE
        put(c.config / "settings.json", data)
        r = c.user("--check")
        assert r.returncode == 1 and "without autoUpdate" in r.stdout, r.stdout


def test_bad_scope_is_reported() -> None:
    with Case() as c:
        r = c.user("--scope", "global")
        assert r.returncode == 2 and "--scope is" in r.stderr, r.stderr


COMMAND = HERE.parents[2] / "commands" / "install-agency.md"


def command_frontmatter() -> dict[str, str]:
    """The command's top-level `key: value` lines, between its two `---` fences."""
    lines = COMMAND.read_text(encoding="utf-8").split("\n")
    end = lines.index("---", 1)
    return {k.strip(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:end]) if v}


def test_command_does_not_offer_the_terminal_only_flag() -> None:
    """#509/AC-1: the flag is run from a terminal, so the command does not offer it."""
    front = command_frontmatter()
    for key in ("argument-hint", "description"):
        assert "clean-project-installs" not in front[key], f"{key} offers it: {front[key]}"
        assert "clean stale" not in front[key], f"{key} offers it: {front[key]}"


def test_command_offers_only_flags_the_script_parses() -> None:
    """#509/AC-2: every flag the argument hint offers is one install.py accepts."""
    offered = set(re.findall(r"--[a-z][a-z-]*", command_frontmatter()["argument-hint"]))
    parsed = set(re.findall(r"--[a-z][a-z-]*", subprocess.run(
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=True).stdout))
    assert offered and offered <= parsed, f"offered but not parsed: {sorted(offered - parsed)}"


def main() -> int:
    failures = 0
    for name, fn in sorted(globals().items()):
        if not (name.startswith("test_") and callable(fn)):
            continue
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {name}: {exc}")
        else:
            print(f"ok   {name}")
    print(f"\n{failures} failed" if failures else "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
