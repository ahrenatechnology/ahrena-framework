---
name: installing-the-agency
description: Install the agency in a repository. Use when setting it up so build work enters through Athena — enables the agency plugins in .claude/settings.json and writes the entry directive into every instruction file present (CLAUDE.md, AGENTS.md), or both when neither exists, idempotently and without clobbering; --check reports what is missing.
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
`.claude/settings.local.json` and the user's `settings.json`:

```sh
# Claude Code
python3 "${CLAUDE_PLUGIN_ROOT}/skills/installing-the-agency/scripts/install.py" --check
# Codex; the trailing . is the consuming repository's root
python3 <skill-dir>/scripts/install.py --check --platform codex .
```

Read the exit code and the report together:

- **Exit 0, no plugin reported `missing`**: there is nothing to install. If the
  report says the marketplace is declared differently, carry that to step 5.
- **Exit 0 with a `plugin: warning:` line**: a plugin of the declared set is not
  enabled in this repository. The check passes, so a plugin added to the set does
  not fail the repositories installed before it. Go to step 3 to enable it.
- **Exit 1**: a directive is absent or stale, the marketplace is absent, or a
  plugin is invalid or is disabled and enabled nowhere else. Go to step 3; it
  leaves a disabled or invalid plugin as it is, for step 5 to report.
- **Exit 2**: a settings file is malformed or an argument is wrong. Report the
  message and stop; the owner fixes the file. Step 3 reads only the project's
  `.claude/settings.json`, so it does not report a malformed
  `settings.local.json` or user file.

The directive's state is reported per file.

## 3. Install, idempotently

Run the same script without `--check`. It does two things:

- **Merges the agency into `.claude/settings.json`.** The set is declared in
  [`references/agency.json`](references/agency.json): the `ahrena` marketplace
  and the core plugins, plus the language, Terraform or cloud plugin for
  each marker file at the repository root (`pyproject.toml`, `tsconfig.json`,
  `go.mod`, `Cargo.toml`, `main.tf`, `cdk.json`, `cloudbuild.yaml`,
  `azure.yaml`, a `.github/workflows/` directory, and the others the map
  lists), or the ones
  `--language python|typescript|go|rust|terraform|aws|gcp|azure|devops` names. The
  merge only adds. It keeps every other key and its order, never flips a plugin
  the user disabled, and never overwrites an `ahrena` marketplace entry that
  exists; it reports a disabled plugin and a marketplace that differs. It is not
  `claude plugin marketplace add`, which rewrites an entry the user already has.
- **Writes the directive** between `<!-- ahrena:agency:start -->` and
  `<!-- ahrena:agency:end -->` in the instruction file, replacing only what sits
  between them. The same run on a repository with both files writes both.

```sh
# Claude Code
python3 "${CLAUDE_PLUGIN_ROOT}/skills/installing-the-agency/scripts/install.py"
# Codex; the trailing . is the consuming repository's root
python3 <skill-dir>/scripts/install.py --platform codex .
```

The directive states that build work enters through a session that takes the
role of the `athena` agent (`/issue-tl` on Claude Code), who slices the story into
plans, delegates each to its executor, opens each plan's pull request, and has
Argos review each commit once — that build work is not implemented directly, and that where a session cannot take her role she is called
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

Return which instruction files were written and which were already current
(every file present, or both when neither existed), which plugins were enabled
and which already were, any plugin the owner disabled, a marketplace entry that
differs from the declared one, and — when `AGENTS.md` was written — the
`max_depth` guidance. A disabled plugin or a config the owner must set is carried
back as a report, not worked around, exactly as the graph doctor carries its
`to enable` lines. The script's own tests are
[`scripts/test-install.py`](scripts/test-install.py).

## How the directive is evaluated

This is not a step of the install, and it runs from a checkout of
`ahrenatechnology/ahrena-framework`, not from the repository being installed
into: the path below does not exist in a consumer repository.

`--check` proves the directive in a repository is the template; it does not show
what a model does with it. The framework runs that once, here, so a consumer's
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

**Everything is already in place.** When `--check` exits 0 and reports no plugin
as `missing`, there is nothing to ensure; re-running is harmless, and it changes
nothing.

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
    ├── install.py           merge settings.json, write the directive, --check, stdlib
    └── test-install.py      its tests

Flat. One level under skills/. A nested skill is invisible to DeepSeek.
-->
