---
name: installing-the-agency
description: Install the agency in a repository. Use when setting it up so build work enters through Athena — enables the agency plugins in the user's settings.json with the marketplace updating itself (or in .claude/settings.json with --scope project), writes the entry directive into every instruction file present (CLAUDE.md, AGENTS.md), or both when neither exists, idempotently and without clobbering, and removes stale project-scope installs; --check reports what is missing.
type: skill
clade: engineering
subclade: development
references:
  - docs/platform-bindings.md
  - skills/orchestrating-development/SKILL.md
---

# Installing the agency

This is the procedure that makes the agency *always used* on a platform, or
reports exactly what is missing — the install layer for the orchestration spec a
person runs through `/install-agency`. The agency is portable and already shipped;
this skill binds it to the platform in front of it and routes build work through
it. It follows the graph doctor's shape: ensure-or-report, idempotent, standard
library, a `--check` that writes nothing. [`docs/platform-bindings.md`](../../docs/platform-bindings.md)
defines the per-platform bindings this skill applies, and the orchestration it
installs is [`skills/orchestrating-development/SKILL.md`](../orchestrating-development/SKILL.md).

## 1. Choose the instruction files

Without `--platform` the script writes the directive into every instruction file
the repository has (`CLAUDE.md` for Claude Code, `AGENTS.md` for Codex), and
creates both when it has neither. `--platform claude` or `--platform codex`
limits the run to one file; `codex` also skips `.claude/settings.json`, which
Codex does not read. A repository with only `AGENTS.md` is therefore a Codex-only
run; pass `--platform claude` to write `CLAUDE.md` and the settings too. Whether the agency plugins are available is not left to the
model: the script reports each one, in step 2.

The script, `scripts/install.py`, is resolved from the plugin's own root, never
from a path that exists only in the framework's checkout. On Claude Code that is
`${CLAUDE_PLUGIN_ROOT}`; on Codex it is the skill's own `scripts/` directory,
written `<skill-dir>` below. Run every command from the root of the consuming
repository: the script installs into the directory it is given, which defaults to
the current one, and a run from inside the plugin folder would write there.

## 2. Check what is in place

Run the script in `--check` mode. It writes nothing. It reports the directive's
state in each instruction file and each agency plugin as enabled, missing,
disabled or invalid, and the `ahrena` marketplace declaration, counting the project's `.claude/settings.json` and
`.claude/settings.local.json` and the user's `settings.json`. With no `--scope`
it judges the project's install when the project's `.claude/settings.json`
declares the marketplace, and the user's otherwise. At user scope it also fails on a marketplace without `autoUpdate` and on project-scope
records of the agency's plugins in `<config>/plugins/installed_plugins.json`,
which pin the version a repository installed and hide every update:

```sh
# Claude Code
python3 "${CLAUDE_PLUGIN_ROOT}/skills/installing-the-agency/scripts/install.py" --check
# Codex; the trailing . is the consuming repository's root
python3 <skill-dir>/scripts/install.py --check --platform codex .
```

Exit 1 means step 3 has work. Exit 0 means the plugins, the marketplace and
every directive are in place, though a directive may be stale: a stale block is
a warning, so a change to the directive text never fails a consumer's CI, and
step 3 still refreshes it. The directive's state is reported per file.

## 3. Install, idempotently

Run the same script without `--check`. It does two things, and a third on request:

- **Merges the agency into the user's `settings.json`**, under
  `$CLAUDE_CONFIG_DIR` or `~/.claude`, with `autoUpdate: true` on the `ahrena`
  marketplace. The first session registers the marketplace and the next one
  installs the plugins; from then on Claude Code updates them in the background
  after a session starts, and every repository on the machine runs the current `main`;
  nothing pins a version. `--scope project` writes the repository's
  `.claude/settings.json` instead, without auto-update. The set is declared in
  [`references/agency.json`](references/agency.json): the `ahrena` marketplace
  and the eleven core plugins, plus the language, Terraform or cloud plugin for
  each marker file at the repository root (`pyproject.toml`, `tsconfig.json`,
  `go.mod`, `Cargo.toml`, `main.tf`, `cdk.json`, `cloudbuild.yaml`,
  `azure.yaml`, a `.github/workflows/` directory, and the others the map
  lists), or the ones
  `--language python|typescript|go|rust|terraform|aws|gcp|azure|devops` names. The
  merge only adds. It keeps every other key and its order, never flips a plugin
  the user disabled, and never overwrites an `ahrena` marketplace entry that
  exists, except that a user-scope entry with the same source and no
  `autoUpdate` gains `autoUpdate: true`; it reports a disabled plugin and a
  marketplace that differs. It is not `claude plugin marketplace add`, which
  rewrites an entry the user already has.
- **Writes the directive** between `<!-- ahrena:agency:start -->` and
  `<!-- ahrena:agency:end -->` in the instruction file, replacing only what sits
  between them. The same run on a repository with both files writes both.
- **Removes stale project-scope installs**, with `--clean-project-installs`, at
  user scope only: the project and local records of `*@ahrena` plugins in
  `<config>/plugins/installed_plugins.json`, for every repository at once, with a
  backup beside the file, and the `ahrena` marketplace and enabled plugins in
  this repository's `.claude/settings.json` and `.claude/settings.local.json`. A
  plugin set to false stays. Run it when step 2 reports stale records, from a
  terminal with no Claude Code session open, not through `/install-agency`: a
  session keeps writing `installed_plugins.json`, and whether an open one writes
  back the records it loaded has not been checked.

```sh
# Claude Code
python3 "${CLAUDE_PLUGIN_ROOT}/skills/installing-the-agency/scripts/install.py"
# Codex; the trailing . is the consuming repository's root
python3 <skill-dir>/scripts/install.py --platform codex .
```

The directive states that build work enters through a session that takes the
role of the `athena` agent (`/issue-tl` on Claude Code), who slices the story into
plans, delegates each straight to its executor, opens each plan's pull request,
and has Argos review each pull request once, at its end, after its checks, in CI
where CI runs Argos — that comments are decided by the checks the fundamentals
plugin runs before each commit, not by a review — that build work is not implemented directly, and that where a session cannot take her role she is called
as a subagent and her return is written for the person, never pasted. This
repository's `ADR-020` records the binding. A malformed settings file is an error,
exit 2, and the file is left as it was. Running the script twice changes nothing
the second time and says so, which is what makes it safe to re-run on every setup.

## 4. For Codex, apply the subagent binding and report max_depth

On Codex, the persona maps to a custom agent and the directive goes into
`AGENTS.md`. Use the [`references/AGENTS.codex.md`](references/AGENTS.codex.md)
template for the directive text and the note on where the TOML agents live and how
the caps apply. Report the `agents.max_depth` cap rather than editing Codex's
config: the default is 1, the binding flattens so Athena spawns build agents
directly and they do not sub-spawn, and a deeper tree is the owner's opt-in to
`max_depth=2`. The script surfaces this guidance under `--platform codex`.

On Claude Code, the optional Workflow binding encodes Athena's loop as a
deterministic fan-out; [`references/athena.workflow.js`](references/athena.workflow.js)
is the illustrative script to adapt when a project wants the loop run that way.

## 5. Hand back what was ensured or what is missing

Return the scope written or judged and the settings file it names, which
instruction files were written and which were already current (every file
present, or both when neither existed), which plugins were enabled and which
already were, any plugin the owner disabled, a marketplace entry that differs
from the declared one or lacks `autoUpdate`, the stale project-scope records
`--check` reported, and, after `--clean-project-installs`, how many records it
removed and the backup's path. When `AGENTS.md` was written, also return the
`max_depth` guidance. A disabled plugin or a config the owner must set is carried
back as a report, not worked around, exactly as the graph doctor carries its
`to enable` lines. The script's own tests are
[`scripts/test-install.py`](scripts/test-install.py).

## How the directive is evaluated

This is not a step of the install, and it runs from a checkout of
`ahrenatechnology/ahrena-framework`, not from the repository being installed
into: the path below does not exist in a consumer repository.

A `present and current` line from `--check` proves the directive in a repository
is the template; exit 0 alone proves only that it is present, since a stale block
is a warning. Neither shows what a model does with it. The framework runs that once, here, so a consumer's
pull request does not have to: the set in `foundation/prompt-tests/agency-directive/`
builds the directive from this script's own template, gives it to a model as the
project's instruction file, and decides that build requests enter through Athena
and that questions and file reads do not. Reading before entering is allowed:
a Bash command whose every segment (joined by ;, &&, || or |) is one of ls, cat, head, tail, wc, pwd, stat, grep, find with no argument beginning with -exec, -ok, -delete, -fprint or -fls, echo, git status/log/diff/show without global options, without a long option that abbreviates or begins with --output, --ext-diff, --textconv or --exec, and without a short option containing o, or git branch with only -a/-r/-v/-vv/-l/--all/--remotes/--list/--show-current/--verbose, with no redirection, substitution, expansion ($, { or }), glob or tilde (*, ?, [ or ~), or # anywhere
does not count as acting, while an edit tool or any other Bash command does, and
each sample has 8 turns. It states its pass threshold in its
cases file and prints it before the first case runs. The citable result is the
run report attached to the most recent pull request that changed the directive
or `foundation/prompt-tests/agency-directive/`, which the run writes with
`--out <report>`; a reviewer of a consumer pull request that
installs or refreshes the directive cites that report as the evaluation
`reviewing-prompts` asks for:

```sh
python3 foundation/prompt-tests/run-directive.py foundation/prompt-tests/agency-directive/cases.json --out <report>
```

It needs a Claude credential and is not part of the gate. Its deterministic
side, which needs none, runs in CI: `foundation/prompt-tests/test-agency-directive.py`
checks that what this script writes is the template between its markers.

## When this skill does not apply

**Everything is already in place.** When `--check` exits 0 with no directive
reported STALE, there is nothing to ensure; re-running is harmless, and it
changes nothing.

**Running the orchestration.** This skill installs the agency and routes build
work to it; turning an issue into a landed stack is
[`skills/orchestrating-development/SKILL.md`](../orchestrating-development/SKILL.md),
which Athena runs once the agency is installed.

**Changing the binding or the spec.** How a platform binds the spec is
[`docs/platform-bindings.md`](../../docs/platform-bindings.md), and the spec
itself is the orchestration artifacts. This skill applies a binding; it does not
author one or re-specify Athena's loop.

**Setting Codex's config or wiring a runtime.** Changing `agents.max_depth`,
building the LangGraph runtime, or enabling a local-model path are the owner's
acts and the `ahrena-agents` repository's code. This skill reports them; it does
not perform them.

<!--
Directory layout:

skills/installing-the-agency/
├── SKILL.md
├── references/
│   ├── agency.json          the declared set: marketplace, plugins, language map
│   ├── athena.workflow.js   the Claude Code Workflow binding, illustrative
│   └── AGENTS.codex.md      the Codex directive template and subagent note
└── scripts/
    ├── install.py           merge settings.json, write the directive, clean stale installs, --check, stdlib
    └── test-install.py      its tests

Flat. One level under skills/. A nested skill is invisible to DeepSeek.
-->
