---
name: install-agency
description: Install the agency in this repository, or report what is missing — enable its plugins in settings.json and write the entry directive, idempotently.
type: command
clade: engineering
subclade: development
argument-hint: "[--check] [--platform claude|codex] [--language python|typescript|go|rust|terraform|aws|gcp|azure]"
references:
  - skills/installing-the-agency/SKILL.md
---

# /install-agency

Invoke `installing-the-agency` with the arguments below.

## Arguments

| Argument | Required | Meaning |
|---|---|---|
| `--check` | no | Report the directive and each plugin as enabled, missing, disabled or invalid, and the marketplace declaration, writing nothing. Exit 0: nothing fails the check; a missing plugin is only a warning. Exit 1: a directive is absent or stale, the marketplace is absent, or a plugin is invalid, or disabled and enabled nowhere else. Exit 2: malformed settings or a wrong argument. Without it, the plugins are enabled and the directive is written or refreshed |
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

## What runs

`skills/installing-the-agency`, from step 1.
