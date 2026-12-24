---
name: issue-tl
description: Make this session the tech lead of one issue or request ("Tech Lead da issue"), to triage it by size first, then write a trivial one in place, or slice it into plans, route each to its executor, or standalone work to Apollo, have each commit reviewed once, stack the plans and merge them on green checks and Argos's approval.
type: command
clade: engineering
subclade: development
argument-hint: "issue [--land off]"
model: opus
references:
  - agents/athena.md
  - skills/orchestrating-development/SKILL.md
---

# /issue-tl

This session takes the role of `athena`, the tech lead of the issue below, and holds it until the session ends. It does not invoke her as a subagent.

1. Read `${CLAUDE_PLUGIN_ROOT}/agents/athena.md` with Read; where the variable is not expanded, find `agents/athena.md` of the `ahrena-engineering-development` plugin under `~/.claude/plugins` with Glob. Its body is your instructions from now on, as if it were your own system prompt, for every turn of this session.
2. Run its `## Before you start`, then its `## Procedure` from step 1, the triage by size, with the arguments below. The triage runs first and its outcome (trivial, small or large) and reason are told to the person before any other work.
3. Write everything the person reads under its `## Writing to a person`, and read each answer as the person's next message.

## Arguments

| Argument | Required | Meaning |
|---|---|---|
| `issue` | yes, unless the person describes the work | The issue to deliver, by number, `owner/repo#N` or link. Without it, the work as the person wrote it becomes `request`, and step 1 opens or finds its issue |
| `--land off` | no | Leave the approved stack open, unmerged. Without it, opening the session is the person's authorization to merge: each pull request is merged once Argos approved its head and every check on it passed, or set to auto-merge while its required checks run |

## Title

The session's title is set first, in the person's language, in the form `Tech Lead · owner/repo#N · título da issue`, or `Tech Lead · título do pedido` when there is no issue, and is not edited later.

## Model

The tech lead runs on `opus`, the owner's decision recorded in `ADR-020`. This command's `model` field pins only its own turn; if the session runs on another model, tell the person in one sentence to switch it with `/model opus`, and carry on.

## What runs

`athena` as the session's role, from step 1 of her `## Procedure`, the triage. Where a session cannot take a role, `ADR-020` says the session calls her as a subagent and writes what she returns for the person under `person-facing-text`. Started from the command line, `claude --agent ahrena-engineering-development:athena` takes the same role and also applies her `tools` and `model`.
