---
name: install-agency
description: Install the agency, or report what is missing — enable its plugins in the user's settings.json with the marketplace updating itself, write the entry directive in this repository, idempotently.
type: command
clade: engineering
subclade: development
argument-hint: "[--check] [--scope user|project] [--platform claude|codex] [--language python|typescript|go|rust|terraform|aws|gcp|azure]"
references:
  - skills/installing-the-agency/SKILL.md
---

# /install-agency

Invoke `installing-the-agency` with the arguments below.

## Arguments

| Argument | Required | Meaning |
|---|---|---|
| `--check` | no | Report the directive and each plugin as enabled, missing, disabled or invalid, the marketplace declaration and, at user scope, stale project-scope installs, writing nothing. With no `--scope` it judges the repository's own install when its `.claude/settings.json` declares the marketplace, else the user's. Without it, the plugins are enabled and the directive is written or refreshed |
| `--scope user\|project` | no | Where the plugins are enabled. `user`, the default, writes the user's `settings.json` (`$CLAUDE_CONFIG_DIR` or `~/.claude`) with `autoUpdate: true` on the marketplace, so every repository on the machine gets the current version. `project` writes the repository's `.claude/settings.json`, as earlier versions did |
| `--platform claude\|codex` | no | Limit the run to one instruction file. Without it, every file present is written, and both are created when neither exists. A repository with only `AGENTS.md` is a Codex-only run and skips `.claude/settings.json`; pass `--platform claude` to write it. `codex` skips `.claude/settings.json`. A repository with only `AGENTS.md` is a Codex-only run; pass `--platform claude` to write `CLAUDE.md` and the settings |
| `--language python\|typescript\|go\|rust\|terraform\|aws\|gcp\|azure` | no | Enable that language, Terraform or cloud plugin instead of the ones detected from the repository's marker files. Repeatable, or a comma list |

Without `--check` the skill ensures the plugins and the directive are in place;
the write is idempotent, so a re-run on an already-installed repository changes
nothing. The skill runs its script from the plugin's own root:

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/skills/installing-the-agency/scripts/install.py" [arguments]
```

Run it from the root of the consuming repository, which is the directory it
installs into. On Codex the script is `<skill-dir>/scripts/install.py`, run with
`--platform codex .` from that same root.

Stale project-scope installs, which `--check` reports at user scope, are not
removed through this command: a session keeps writing
`installed_plugins.json`, so close every Claude Code session and run, from a
terminal at the root of the consuming repository, with `<skill-dir>` the
installed `installing-the-agency` skill's directory:

```sh
python3 <skill-dir>/scripts/install.py --clean-project-installs
```

It removes the project-scope records of the agency's plugins from
`<config>/plugins/installed_plugins.json`, for every repository at once, with a
backup beside the file, and the `ahrena` install from this repository's
`.claude/settings.json` and `.claude/settings.local.json`, keeping a plugin set to
false. User scope only; not with `--check`.

## What runs

`skills/installing-the-agency`, from step 1.
