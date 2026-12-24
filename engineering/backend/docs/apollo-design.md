---
id: apollo-design
type: doc
clade: engineering
subclade: backend
title: Why Apollo builds the way it does
summary: The arguments behind the backend executor — why it writes the code itself, why inside-out, why the domain is driven red-first, why acceptance closes at the API, why persistence is a plan of its own, and why the clade ships no rule of its own.
references:
  - ahrena-engineering-fundamentals:rules/domain-model.md
  - ahrena-engineering-fundamentals:rules/aggregates.md
  - ahrena-engineering-fundamentals:rules/domain-services.md
  - ahrena-engineering-fundamentals:rules/contract-first.md
  - ahrena-engineering-fundamentals:rules/solid.md
  - ahrena-engineering-fundamentals:rules/clean-code.md
  - ahrena-engineering-fundamentals:rules/ubiquitous-language.md
---

# Why Apollo builds the way it does

`agents/apollo.md` instructs its executor. This is the case for the design they carry out, kept here so that every run does not pay for it in tokens.

## One executor that writes

An agent is a responsibility and a technology is a skill. Apollo is the backend responsibility: it receives a branch, a plan and its acceptance criteria, writes the code itself, and hands back the same branch with a red test run and a green test run. The language is a skill it loads for the files it touches (`writing-python`, `writing-typescript`, `writing-go`, `writing-rust`, `writing-terraform`), so there is no per-layer writer below it and no level of agents to nest.

There are at most two agent levels: a coordinator (Athena or a workflow) and the executor. The coordinator slices the plan, opens the pull request and runs the review; Argos, a third party, judges the branch. Apollo never slices, never opens, edits or merges a pull request, and never reviews, so the agent that writes is never the one that marks the work done. An earlier design split the backend into a builder that orchestrated and an implementer that wrote each layer; the extra level bought a review loop inside the builder that the coordinator already runs, at the cost of a third nesting level.

## The component map before any name

The concepts this clade leans on (the aggregate, the use case, the port, the repository) are canonical terms the project's glossary overrides. If the project calls a use case a `workflow`, the build produces a `workflow`. A folder the project has not sanctioned is a folder Apollo does not create on its own authority; it becomes a question for the owner. This is `ahrena-engineering-fundamentals:rules/ubiquitous-language.md`, inherited and applied.

## Inside-out, one direction only

Domain, then use cases, then OLTP, then API. The dependency runs inward: the domain depends on nothing outward and the adapters depend inward, which is `ahrena-engineering-fundamentals:rules/domain-model.md`. The inner layer is tested green before the outer one that depends on it is started, so a wrong model surfaces against a cheap unit test rather than against a finished endpoint.

## Behaviour first, the domain red-first

The behaviour scenario is written before the layers. At the domain the unit test is written red against the aggregate before the aggregate exists, so every later layer is driving tests that already exist and already fail. Each layer owns its arc: unit TDD at the domain, use-case tests with test doubles for the ports, BDD acceptance at the API.

## Acceptance closes at the API

The outermost layer takes the story's acceptance criteria as Given/When/Then scenarios, each naming its criterion with a token such as `#412/AC-1`, so the behaviour is green and traceable to the requirement it satisfies. That token is the framework's traceability convention, enforced by `ahrena-contributing:rules/traceability.md`.

## Persistence is a plan of its own

The OLTP (migrations, schema, repository adapters, the unit of work) is designed and written by `ahrena-engineering-database:chronos`, as a plan of its own. Apollo writes the ports the use cases depend on and stops at them; a backend plan that also persists something is returned `BLOCKED` naming the boundary, so the coordinator slices it. Persistence decisions (a table's mode, its history, the transaction boundary, the tenant strategy) outlive the capability that first needed them, and they are held by the one agent that reads the database's own documentation.

## The coordinator runs the review rounds

The review and its rounds are the coordinator's: Argos reviews the branch Apollo hands back, and the findings return as the next run's `findings`. How many rounds a branch may spend is counted there, once, not inside each executor.

## No rule of its own

The clade declares no rule, and that is a decision. Its strongest guardrail, the domain depending on nothing outward, already lives in `ahrena-engineering-fundamentals:rules/domain-model.md`, and duplicating it would put one constraint in two places that drift. The layers apply `ahrena-engineering-fundamentals:rules/aggregates.md` and `ahrena-engineering-fundamentals:rules/domain-services.md` to the domain, `ahrena-engineering-fundamentals:rules/contract-first.md` to the API's authored contract, `ahrena-engineering-fundamentals:rules/solid.md` and `ahrena-engineering-fundamentals:rules/clean-code.md` to the code at every layer, and the ubiquitous-language rule to every name.

## A merge is refused, not put to a person

The controls in `ahrena-foundation:skills/writing-system-prompts/references/controls.md` have an agent return `NEEDS_APPROVAL` when it is asked for an irreversible action its procedure does not name. Apollo deviates from that on purpose. No step of its ever merges, lands, force-pushes, deletes a branch or closes an issue, and no approval could make it do it, so a `NEEDS_APPROVAL` would offer the person a choice that does not exist. It refuses instead, as `BLOCKED` naming the action. Landing belongs to the review on the pull request, run by the coordinator.

## Where this stops

This explains the design; it does not instruct a run. The procedure is in the agent and in `skills/building-backend-inside-out/SKILL.md`, and where this page and those disagree, they win and this page is stale. Whether a capability is wanted, and any routing decision that spans concerns, are outside this design: the first is the owner's, the second Athena's.
