#!/usr/bin/env python3
"""Install the agency: enable its plugins in settings.json, write the directive.

Two things make build work enter through the `athena` agent, and this script
does both, idempotently:

1. It merges the declared agency set (`references/agency.json`) into the
   user's `settings.json` (`$CLAUDE_CONFIG_DIR` or `~/.claude`), or with
   `--scope project` into the project's `.claude/settings.json`: the `ahrena`
   marketplace under `extraKnownMarketplaces` and `<plugin>@ahrena: true` under
   `enabledPlugins`, for the core plugins plus the language plugins the
   repository uses. At user scope the marketplace carries `autoUpdate: true`,
   so Claude Code refreshes it and updates the plugins in the background after
   a session starts, and every repository gets the same current version.
2. It writes the entry directive between clear markers into the platform's
   always-loaded instruction file, `CLAUDE.md` for Claude Code and `AGENTS.md`
   for Codex, replacing only what sits between them. A `CLAUDE.md` that imports
   an `@AGENTS.md` with the directive already carries it, and gains no second copy.

The settings merge is declarative on purpose and is NOT `claude plugin
marketplace add`. That command rewrites a marketplace entry the user already
has: it turned a user's own `ahrena` marketplace from `@main` into no ref. This
script only adds what is missing, preserves every other key and its order,
never flips an entry the user set to false, and never overwrites an `ahrena`
marketplace entry that exists, reporting it when it differs; the one key it
adds to an existing user-scope entry with the same source is a missing
`autoUpdate`. The file is rewritten only when its content changed.

`--clean-project-installs` removes what an earlier project-scope install left:
the project and local records of `*@ahrena` plugins in
`<config>/plugins/installed_plugins.json`, for every repository at once, and
the `ahrena` marketplace and the enabled `*@ahrena` entries in this
repository's `.claude/settings.json` and `.claude/settings.local.json`. A
project record pins the version a repository installed and is loaded in place
of the user's, so it would hide every update. The records file is backed up
beside itself and replaced atomically.

It mirrors the code-graph doctor's discipline: standard library only, so a
consumer runs it with nothing installed; ensure-or-report, never clobber; and a
report is a valid outcome. It is NOT run by the gate, because it changes a
consumer's own files, which no corpus check should do.

Usage:
    python3 install.py [--check] [--scope user|project] [--clean-project-installs]
                       [--platform claude|codex]
                       [--language python|typescript|go|rust|terraform|aws|gcp|azure|devops[,...]] [root]

With no flags it writes. `--check` writes nothing: it reports the directive
state per file and each plugin as enabled, missing or disabled, counting the
project's `.claude/settings.json`, its `.claude/settings.local.json` and the
user's `settings.json` under `$CLAUDE_CONFIG_DIR` or `~/.claude`. It exits 0
when everything is in place and 1 when anything is missing, or disabled and
enabled nowhere else. A stale directive only warns and does not fail, so a
change to the directive text here never stops a consumer's CI (#505). With no `--scope`, `--check` judges the project's own
install when its `.claude/settings.json` declares the marketplace, as a
repository's CI does, and the user's otherwise. At user scope it also fails on
a marketplace without `autoUpdate` and on stale project-scope records. Malformed settings JSON is an error, exit 2, and the
file is never touched. `root` defaults to the current directory, the consuming
repository's root. `--language` is repeatable or a comma list and replaces the
detection from the marker files. With no `--platform` the directive goes into
every instruction file present, and into both when neither exists; `--platform`
limits the run to one. `--platform codex` skips settings.json, which
Codex does not read.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

START = "<!-- ahrena:agency:start -->"
END = "<!-- ahrena:agency:end -->"

AGENCY_FILE = ("references", "agency.json")
AGENCY_URL = (
    "https://raw.githubusercontent.com/ahrenatechnology/ahrena-framework/main/"
    "engineering/development/skills/installing-the-agency/references/agency.json"
)

TARGET = {"claude": "CLAUDE.md", "codex": "AGENTS.md"}
# A mention inside a code block, a code span or a comment is not counted as an import.
NOT_IMPORTED = re.compile(
    r"^ {0,3}(```|~~~).*?(?:^ {0,3}\1|\Z)|`[^`\n]*`|<!--.*?-->", re.MULTILINE | re.DOTALL
)
AGENTS_IMPORT = re.compile(r"(?<!\S)@(?:\./)?AGENTS\.md(?!\S)")
SCOPES = ("user", "project")
# Records of these scopes belong to one repository and are loaded before the user's.
STALE_SCOPES = ("project", "local")

DIRECTIVE = """## Build work enters through the agency

Build work enters through a session that takes the role of the `athena` agent
(`ahrena-engineering-development:athena`, opened with `/issue-tl` on Claude Code):
the session reads her definition and is the tech lead of the issue until it ends.
She slices the story into plans, delegates each straight to its executor, opens
each plan's pull request, and has Argos review each pull request once, at its end,
after its checks have passed, in CI where CI runs Argos. Do not implement build
work directly. Where a session cannot take her role, call her as a subagent and
write what she returns for the person under `person-facing-text`, never pasting
her protocol block. Athena orchestrates; she does not write production code, pass
a review verdict, or apply a fix. Comments are decided by the checks
`ahrena-engineering-fundamentals` runs before each `git commit` and again in CI,
never by a review.

Explain work to nontechnical readers with accessible expert language, useful technical depth and evidence-bounded claims; follow [person-facing-text](ahrena-foundation:rules/person-facing-text.md).

When a failure a script could catch recurs, replace attention with an automated check and ship it merged; follow [automating-recurring-failures](ahrena-foundation:rules/automating-recurring-failures.md)."""

CODEX_NOTE = (
    "codex: the binding flattens to stay within agents.max_depth=1 — Athena spawns the\n"
    "       build agents directly and they do not sub-spawn. For a deeper tree, set\n"
    "       agents.max_depth = 2 in Codex's config (max_threads defaults to 6)."
)


class SettingsError(Exception):
    """A settings file that cannot be read as the object this script merges into."""


def load_agency() -> dict:
    """The declared set: the file beside this script, else the one on trunk.

    Piped from curl, `python3 -` has no `__file__` and no `references/` beside
    it, so the declaration is fetched from the same trunk the script came from.
    `AHRENA_AGENCY_URL` replaces that address, which is how a test serves it.
    """
    here = globals().get("__file__")
    if here:
        path = Path(here).resolve().parent.parent.joinpath(*AGENCY_FILE)
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    url = os.environ.get("AHRENA_AGENCY_URL", AGENCY_URL)
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def block() -> str:
    """The full marker-delimited block, as it is written and compared."""
    return f"{START}\n{DIRECTIVE}\n{END}"


def detect_platforms(root: Path, given: str | None) -> tuple[list[str], str | None]:
    """The platforms to install for, as (platforms, error).

    `--platform` limits the run to one. Otherwise every instruction file that is
    present is written, and when neither is, both are created.
    """
    if given is not None:
        if given not in TARGET:
            return [], f"--platform is 'claude' or 'codex', not '{given}'"
        return [given], None
    present = [name for name, filename in TARGET.items() if (root / filename).is_file()]
    return present or list(TARGET), None


def current_block(text: str) -> str | None:
    """The exact text between the markers, or None when they are not both present."""
    start = text.find(START)
    end = text.find(END)
    if start == -1 or end == -1 or end < start:
        return None
    return text[start : end + len(END)]


def current_block_of(path: Path) -> str | None:
    """The marker region of `path`, or None when the file or a marker is absent."""
    return current_block(path.read_text(encoding="utf-8")) if path.is_file() else None


def imported_directive(path: Path) -> Path | None:
    """The AGENTS.md that carries the directive for `path`, or None.

    None when `path` has its own block, does not import the AGENTS.md beside
    it, or imports one without the block.
    """
    if not path.is_file() or current_block_of(path) is not None:
        return None
    prose = NOT_IMPORTED.sub("`", path.read_text(encoding="utf-8"))
    imported = path.with_name(TARGET["codex"])
    if AGENTS_IMPORT.search(prose) and current_block_of(imported) is not None:
        return imported
    return None


def splice(text: str) -> str:
    """`text` with the marker region replaced by the current block, or appended.

    Everything outside the markers is preserved exactly; nothing else moves.
    """
    start = text.find(START)
    end = text.find(END)
    if start != -1 and end != -1 and end >= start:
        return text[:start] + block() + text[end + len(END) :]
    if not text.strip():
        return block() + "\n"
    sep = "" if text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    return text + sep + block() + "\n"


def check_directive(path: Path, platform: str) -> bool:
    """Report the directive's state in `path` or its import; True when present, current or stale.

    A stale block only warns: the directive text changes on this repository's
    `main`, which consumers' CI fetches, and that must not fail their check.
    """
    imported = imported_directive(path)
    found = current_block_of(imported or path)
    where = f"{imported.name}, imported by {path.name}" if imported else path.name
    if found is None:
        print(f"{platform}: directive ABSENT from {path.name}; run install.py to write it")
        return False
    if found == block():
        print(f"{platform}: directive present and current in {where}")
        return True
    print(f"{platform}: directive STALE in {where}; run install.py to refresh it (warning, not a failure)")
    return True


def write_directive(path: Path, platform: str) -> bool:
    """Write or refresh the directive; True when the file changed."""
    imported = imported_directive(path)
    if imported is not None:
        print(f"{platform}: {path.name} imports the directive from {imported.name}; nothing written")
        return False
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    updated = splice(text)
    if updated == text:
        print(f"{platform}: directive already current in {path.name}; nothing written")
        return False
    path.write_text(updated, encoding="utf-8")
    verb = "refreshed" if current_block(text) is not None else "wrote"
    print(f"{platform}: {verb} the directive in {path.name}")
    return True


def detect_languages(root: Path, agency: dict) -> list[str]:
    """The languages whose marker sits at the repository root, in map order.

    A marker ending in `/` names a directory (`.github/workflows/`); any other
    names a file.
    """
    return [
        name
        for name, spec in agency["languages"].items()
        if any(
            (root / marker).is_dir() if marker.endswith("/") else (root / marker).is_file()
            for marker in spec["markers"]
        )
    ]


def parse_languages(values: list[str], agency: dict) -> tuple[list[str], str | None]:
    """`--language` values, repeatable or comma lists, as (languages, error)."""
    names = [part.strip() for value in values for part in value.split(",") if part.strip()]
    unknown = [n for n in names if n not in agency["languages"]]
    if unknown:
        known = ", ".join(agency["languages"])
        return [], f"--language is one of {known}, not '{unknown[0]}'"
    return list(dict.fromkeys(names)), None


def wanted_plugins(agency: dict, languages: list[str]) -> list[str]:
    """The plugin ids to enable: the core set, then each language plugin."""
    marketplace = agency["marketplace"]["name"]
    names = list(agency["plugins"]) + [agency["languages"][lang]["plugin"] for lang in languages]
    return [f"{name}@{marketplace}" for name in names]


def read_settings(path: Path) -> dict | None:
    """The parsed settings object, None when the file is absent.

    Raises SettingsError for a file that is not valid JSON or not an object, so
    the caller can report it and leave the file as it found it.
    """
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise SettingsError(f"{path}: not valid JSON ({exc}); left untouched") from exc
    if not isinstance(data, dict):
        raise SettingsError(f"{path}: top level is not a JSON object; left untouched")
    return data


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def target_settings(root: Path, scope: str) -> Path:
    """The settings file this scope writes: the user's, or the project's."""
    return config_dir() / "settings.json" if scope == "user" else root / ".claude" / "settings.json"


def shown_path(root: Path, path: Path) -> str:
    """A path as the report names it: relative inside the repository, absolute outside."""
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def marketplace_entry(agency: dict, scope: str) -> dict:
    entry = {"source": agency["marketplace"]["source"]}
    if scope == "user":
        entry["autoUpdate"] = True
    return entry


def merge_settings(data: dict, agency: dict, plugins: list[str], scope: str = "project") -> tuple[dict, list[str]]:
    """`data` with the marketplace and plugins added, and the report lines.

    Additive only. Existing keys keep their value and their position; new keys
    land at the end of their object. An entry set to false is reported, never
    flipped. An existing `ahrena` marketplace is never overwritten; at user
    scope one with the same source and no `autoUpdate` gains `autoUpdate: true`.
    """
    merged = json.loads(json.dumps(data))
    notes: list[str] = []
    name = agency["marketplace"]["name"]
    entry = marketplace_entry(agency, scope)

    markets = merged.setdefault("extraKnownMarketplaces", {})
    if not isinstance(markets, dict):
        raise SettingsError("extraKnownMarketplaces is not an object; left untouched")
    current = markets.get(name)
    if name not in markets:
        markets[name] = entry
        notes.append(f"added marketplace {name}")
    elif (scope == "user" and isinstance(current, dict) and "autoUpdate" not in current
          and current.get("source") == entry["source"]):
        current["autoUpdate"] = True
        notes.append(f"turned on autoUpdate for marketplace {name}")
    elif current != entry:
        notes.append(f"marketplace {name} is already declared differently; left untouched")

    enabled = merged.setdefault("enabledPlugins", {})
    if not isinstance(enabled, dict):
        raise SettingsError("enabledPlugins is not an object; left untouched")
    for plugin in plugins:
        if plugin not in enabled:
            enabled[plugin] = True
            notes.append(f"enabled {plugin}")
        elif enabled[plugin] is False:
            notes.append(f"{plugin} is disabled; left as is")
        elif enabled[plugin] is not True:
            notes.append(f"{plugin} is present, not boolean; left as is")
    return merged, notes


def render_settings(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def write_settings(root: Path, agency: dict, plugins: list[str], scope: str) -> None:
    path = target_settings(root, scope)
    shown = shown_path(root, path)
    data = read_settings(path)
    merged, notes = merge_settings(data if data is not None else {}, agency, plugins, scope)
    changed = data is None or merged != data
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_settings(merged), encoding="utf-8")
    for note in notes:
        print(f"settings: {note}")
    if changed:
        print(f"settings: wrote {shown}")
    else:
        print(f"settings: already current in {shown}; nothing written")


def settings_files(root: Path) -> list[Path]:
    """The three files whose `enabledPlugins` Claude Code layers, project first."""
    return [
        root / ".claude" / "settings.json",
        root / ".claude" / "settings.local.json",
        config_dir() / "settings.json",
    ]


def plugin_states(root: Path, plugins: list[str]) -> dict[str, tuple[str, list[str]]]:
    """Each plugin as (state, scopes): enabled, disabled, invalid or missing.

    Enabled in any file wins. Otherwise a disabled entry, then a non-boolean
    one, which is its own state rather than a missing plugin.
    """
    layers = {path: (read_settings(path) or {}).get("enabledPlugins", {}) for path in settings_files(root)}
    states: dict[str, tuple[str, list[str]]] = {}
    for plugin in plugins:
        found = {p: e[plugin] for p, e in layers.items() if isinstance(e, dict) and plugin in e}
        on = [str(p) for p, v in found.items() if v is True]
        off = [str(p) for p, v in found.items() if v is False]
        odd = [str(p) for p, v in found.items() if v is not True and v is not False]
        for state, scopes in (("enabled", on), ("disabled", off), ("invalid", odd)):
            if scopes:
                states[plugin] = (state, scopes)
                break
        else:
            states[plugin] = ("missing", [])
    return states


def marketplace_state(root: Path, agency: dict, scope: str = "project") -> str:
    """The marketplace in the scope's settings: declared, absent, manual or differs.

    manual is a user-scope entry with the declared source and no `autoUpdate`,
    which updates only when someone asks it to.
    """
    data = read_settings(target_settings(root, scope)) or {}
    markets = data.get("extraKnownMarketplaces")
    name = agency["marketplace"]["name"]
    if not isinstance(markets, dict) or name not in markets:
        return "absent"
    entry = marketplace_entry(agency, scope)
    if markets[name] == entry:
        return "declared"
    current = markets[name]
    if (scope == "user" and isinstance(current, dict) and "autoUpdate" not in current
            and current.get("source") == entry["source"]):
        return "manual"
    return "differs"


def check_marketplace(root: Path, agency: dict, scope: str = "project") -> bool:
    """Report the marketplace declaration; an absent or manual one fails the check."""
    state = marketplace_state(root, agency, scope)
    name = agency["marketplace"]["name"]
    shown = shown_path(root, target_settings(root, scope))
    wording = {
        "declared": f"marketplace: {name} declared in {shown}",
        "absent": f"marketplace: {name} absent from {shown}; run install.py to declare it",
        "manual": f"marketplace: {name} declared in {shown} without autoUpdate; run install.py to turn it on",
        "differs": f"marketplace: {name} declared differently in {shown}; left as is",
    }
    print(wording[state])
    return state in ("declared", "differs")


def installed_file() -> Path:
    return config_dir() / "plugins" / "installed_plugins.json"


def read_installed(path: Path) -> dict | None:
    """Claude Code's install records, None when the file is absent; SettingsError when malformed."""
    data = read_settings(path)
    if data is not None and not isinstance(data.get("plugins", {}), dict):
        raise SettingsError(f"{path}: plugins is not an object; left untouched")
    return data


def stale_records(data: dict | None, marketplace: str) -> list[tuple[str, dict]]:
    """The project and local records of this marketplace's plugins, as (plugin, record)."""
    if not data:
        return []
    return [
        (plugin, record)
        for plugin, records in data.get("plugins", {}).items()
        if plugin.endswith(f"@{marketplace}") and isinstance(records, list)
        for record in records
        if isinstance(record, dict) and record.get("scope") in STALE_SCOPES
    ]


def check_installs(agency: dict) -> bool:
    """Report stale project-scope records; any one fails the check."""
    path = installed_file()
    stale = stale_records(read_installed(path), agency["marketplace"]["name"])
    if not stale:
        print(f"installs: no project-scope {agency['marketplace']['name']} records in {path}")
        return True
    repos = len({record.get("projectPath") for _, record in stale})
    print(f"installs: {len(stale)} project-scope record(s) of {agency['marketplace']['name']} plugins "
          f"for {repos} repositories in {path}; they hide updates; run install.py --clean-project-installs")
    return False


def write_atomically(path: Path, text: str) -> None:
    """Replace `path` with `text` in one rename, so a reader never sees half a file."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def clean_installed(agency: dict) -> None:
    """Drop the stale records from Claude Code's install records, keeping a backup."""
    path = installed_file()
    data = read_installed(path)
    name = agency["marketplace"]["name"]
    stale = stale_records(data, name)
    if not stale:
        print(f"installs: no project-scope {name} records in {path}; nothing written")
        return
    plugins = {}
    for plugin, records in data["plugins"].items():
        kept = records
        if plugin.endswith(f"@{name}") and isinstance(records, list):
            kept = [r for r in records if not (isinstance(r, dict) and r.get("scope") in STALE_SCOPES)]
        if kept:
            plugins[plugin] = kept
    original = path.read_text(encoding="utf-8")
    backup = path.with_name(path.name + ".bak")
    write_atomically(backup, original)
    write_atomically(path, render_settings({**data, "plugins": plugins}))
    print(f"installs: removed {len(stale)} project-scope record(s) of {name} plugins from {path}; backup at {backup}")


def strip_project_settings(root: Path, agency: dict) -> None:
    """Remove the marketplace and the enabled plugins of the agency from this repository's settings.

    A plugin set to false stays: it is a choice for this repository, not an install.
    """
    name = agency["marketplace"]["name"]
    for path in settings_files(root)[:2]:
        data = read_settings(path)
        if data is None:
            continue
        cleaned = json.loads(json.dumps(data))
        removed = []
        markets = cleaned.get("extraKnownMarketplaces")
        if isinstance(markets, dict) and name in markets:
            del markets[name]
            removed.append(f"marketplace {name}")
        enabled = cleaned.get("enabledPlugins")
        if isinstance(enabled, dict):
            for plugin in [p for p, v in enabled.items() if p.endswith(f"@{name}") and v is True]:
                del enabled[plugin]
                removed.append(plugin)
        shown = shown_path(root, path)
        if removed:
            path.write_text(render_settings(cleaned), encoding="utf-8")
            print(f"settings: removed {len(removed)} {name} entr{'y' if len(removed) == 1 else 'ies'} from {shown}")
        else:
            print(f"settings: no {name} install in {shown}; nothing written")


def check_plugins(root: Path, plugins: list[str]) -> bool:
    """Report every plugin's state; True when all are enabled somewhere."""
    ok = True
    hints = {
        "missing": "run install.py to enable the missing ones",
        "disabled": "a disabled plugin is the owner's to enable",
        "invalid": "an enabledPlugins value that is not true or false is the owner's to fix",
    }
    seen = set()
    for plugin, (state, scopes) in plugin_states(root, plugins).items():
        where = f" ({scopes[0]})" if scopes else ""
        print(f"plugin: {plugin} {state}{where}")
        if state != "enabled":
            ok = False
            seen.add(state)
    for state in hints:
        if state in seen:
            print(f"plugin: {hints[state]}")
    return ok


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="install.py",
        description="Install the agency: enable its plugins and write the entry directive.",
    )
    parser.add_argument("--check", action="store_true", help="report, write nothing")
    parser.add_argument("--scope",
                        help="user (default for writes): the user's settings, with autoUpdate; project: the repository's .claude/settings.json")
    parser.add_argument("--clean-project-installs", action="store_true",
                        help="remove project-scope records of the agency's plugins and this repository's project install")
    parser.add_argument("--platform", help="claude or codex; default is every instruction file present, else both")
    parser.add_argument(
        "--language",
        action="append",
        default=[],
        help="python, typescript, go, rust, terraform, aws, gcp, azure or devops; repeatable or a comma list; replaces detection",
    )
    parser.add_argument("root", nargs="?", help="the repository root; default is the current directory")
    return parser


def resolve_languages(args: argparse.Namespace, root: Path, agency: dict) -> tuple[list[str], str | None]:
    if args.language:
        return parse_languages(args.language, agency)
    return detect_languages(root, agency), None


def preread(paths: list[Path]) -> None:
    """Parse the settings files the run reads first, so a malformed one stops the whole run."""
    for path in paths:
        read_settings(path)


def note_codex(platform: str, pending: bool) -> None:
    """The Codex depth note, only when its file was written or is still to write."""
    if platform == "codex" and pending:
        print(CODEX_NOTE)


def checked_scope(root: Path, agency: dict, given: str | None) -> str:
    """The scope `--check` judges: the one given, else project when the repository declares the marketplace."""
    if given is not None:
        return given
    declared = (read_settings(target_settings(root, "project")) or {}).get("extraKnownMarketplaces")
    return "project" if isinstance(declared, dict) and agency["marketplace"]["name"] in declared else "user"


def check_agency(root: Path, plugins: list[str], agency: dict, args: argparse.Namespace) -> bool:
    platforms = args.platforms
    ok = True
    if "claude" in platforms:
        preread(settings_files(root))
        scope = checked_scope(root, agency, args.scope)
        print(f"scope: {scope}")
        if scope == "user":
            read_installed(installed_file())
        ok = check_marketplace(root, agency, scope)
        ok = check_plugins(root, plugins) and ok
        if scope == "user":
            ok = check_installs(agency) and ok
    for platform in platforms:
        path = root / TARGET[platform]
        present = check_directive(path, platform)
        note_codex(platform, pending=current_block_of(path) != block())
        ok = present and ok
    return ok


def write_agency(root: Path, plugins: list[str], agency: dict, args: argparse.Namespace) -> bool:
    platforms = args.platforms
    scope = args.scope or "user"
    if "claude" in platforms:
        clean = args.clean_project_installs
        preread([target_settings(root, scope)])
        if clean:
            preread(settings_files(root)[:2])
            read_installed(installed_file())
            strip_project_settings(root, agency)
            clean_installed(agency)
        write_settings(root, agency, plugins, scope)
    # AGENTS.md first, so a CLAUDE.md that imports it finds the block there.
    for platform in sorted(platforms, key=lambda name: name != "codex"):
        written = write_directive(root / TARGET[platform], platform)
        note_codex(platform, pending=written)
    return True


def scope_error(args: argparse.Namespace) -> str | None:
    """What is wrong with `--scope` and `--clean-project-installs` together, or None."""
    if args.scope is not None and args.scope not in SCOPES:
        return f"--scope is 'user' or 'project', not '{args.scope}'"
    if args.clean_project_installs and (args.check or args.scope == "project"):
        return "--clean-project-installs writes, at user scope; it does not combine with --check or --scope project"
    return None


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv[1:])
    root = Path(args.root).resolve() if args.root else Path.cwd()
    if not root.is_dir():
        print(f"{root}: not a directory", file=sys.stderr)
        return 2
    error = scope_error(args)
    if error is not None:
        print(error, file=sys.stderr)
        return 2
    platforms, error = detect_platforms(root, args.platform)
    if error is not None:
        print(error, file=sys.stderr)
        return 2
    try:
        agency = load_agency()
    except (OSError, ValueError) as exc:
        print(f"cannot read the agency declaration: {exc}", file=sys.stderr)
        return 2
    languages, error = resolve_languages(args, root, agency)
    if error is not None:
        print(error, file=sys.stderr)
        return 2
    try:
        print(f"languages: {', '.join(languages) if languages else 'none detected'}")
        run = check_agency if args.check else write_agency
        args.platforms = platforms
        ok = run(root, wanted_plugins(agency, languages), agency, args)
    except SettingsError as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
