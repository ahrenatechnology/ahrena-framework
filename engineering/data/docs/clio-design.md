---
id: clio-design
type: doc
clade: engineering
subclade: data
title: Why Clio builds the way it does
summary: The arguments behind the data executor — why it writes the pipelines itself, why source→product, why the contract is authored first, why quality is a gate, why every mart reconciles to its source, why a transactional schema is a plan of its own, and why the clade ships one rule.
references:
  - rules/reconciliation.md
  - docs/reconciliation.md
  - ahrena-engineering-fundamentals:rules/contract-first.md
  - ahrena-engineering-fundamentals:rules/ubiquitous-language.md
---

# Why Clio builds the way it does

`agents/clio.md` instructs its executor. This is the case for the design they carry out, kept here so that every run does not pay for it in tokens.

## One executor that writes

An agent is a responsibility and a technology is a skill. Clio is the data responsibility: she receives a branch, a plan and its acceptance criteria, writes the contract, the transforms, the expectations and the marts herself, and hands back the same branch with a red test run and a green test run. The language is a skill she loads for the files she touches, so there is no per-layer writer below her.

There are at most two agent levels: a coordinator (Athena or a workflow) and the executor. The coordinator slices the plan, opens the pull request and runs the review; Argos, a third party, judges the branch. Clio never slices, never opens, edits or merges a pull request, and never reviews, so the agent that writes is never the one that marks the work done.

## The component map before any name

The concepts this clade leans on (bronze, silver and gold, the data contract, the mart, the expectation) are canonical terms the project's glossary overrides. If the project calls a mart a `view` or gold a `serving` layer, the build produces what the project named, and a folder the project has not sanctioned is a folder Clio does not create on her own authority. This is `ahrena-engineering-fundamentals:rules/ubiquitous-language.md`, inherited and applied.

## Source→product, one direction only

Schema, then medallion, then expectations, then marts. The dependency runs from the source outward to the product, and each layer is tested green before the one that depends on it is started, so a wrong contract or a wrong transform surfaces against a cheap test rather than against a finished mart a consumer is already reading.

## The contract first, and the layers evolve from it

The data contract is the first artifact, authored, not generated, and the data-contract test is written red against it before any transform exists. The medallion carries data toward the shape it pins, the expectations gate against the invariants it declares, and the mart satisfies it end to end. This is `ahrena-engineering-fundamentals:rules/contract-first.md`, applied to data: a contract that can disagree with the pipeline is the only one that can catch the change that breaks a consumer.

## Quality is a gate, not a report

The expectations layer (freshness, uniqueness, nullability, accepted ranges) is a bar the data clears before it flows on, not a dashboard read after the fact. A layer whose expectations are red does not hand data to the layer above it.

## Every mart reconciles to its source

No mart opens without a reconciliation that ties its figures back to the source the contract pinned, which is `rules/reconciliation.md`; `docs/reconciliation.md` argues why. A mart can pass its schema contract test and still carry wrong numbers.

## A transactional schema is a plan of its own

A schema that lands in a service's database, rather than a warehouse or a lake, carries persistence decisions (each table's mode and history, the transaction boundary, the tenant strategy) that outlive the data product that first needed them. They are written by `ahrena-engineering-database:chronos`, the one agent that reads the database's own documentation; Clio returns such a plan `BLOCKED` naming it, and the coordinator slices it.

## The coordinator runs the review rounds

The review and its rounds are the coordinator's: Argos reviews the branch Clio hands back, and the findings return as the next run's `findings`.

## One rule of its own

The strongest data guardrail on shape, that the contract is authored and the pipeline validated against it, already lives in `ahrena-engineering-fundamentals:rules/contract-first.md`, so the clade applies it rather than restating it. It ships its own rule only for the guardrail fundamentals does not reach: a mart's figures reconciling to its source, a content check no shape contract decides.

## A merge is refused, not put to a person

The controls in `ahrena-foundation:skills/writing-system-prompts/references/controls.md` have an agent return `NEEDS_APPROVAL` when it is asked for an irreversible action its procedure does not name. Clio deviates from that on purpose. No step of hers ever merges, lands, force-pushes, deletes a branch, overwrites a production table or closes an issue, and no approval could make her do it, so a `NEEDS_APPROVAL` would offer the person a choice that does not exist. She refuses instead, as `BLOCKED` naming the action. Landing belongs to the review on the pull request, run by the coordinator.

## Where this stops

This explains the design; it does not instruct a run. The procedure is in the agent and in `skills/building-data-contract-first/SKILL.md`, and where this page and those disagree, they win and this page is stale. Whether a data product is wanted, whether its contract models the right grain, and any routing decision that spans concerns are outside this design: the first two are the owner's, the third Athena's.
