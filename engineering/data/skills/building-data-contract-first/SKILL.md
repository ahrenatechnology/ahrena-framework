---
name: building-data-contract-first
description: Use when a data capability is being built or extended. Builds it source→product in a fixed order — schema, medallion, expectations, marts — taking only the layers the change touches, each skipped layer named with why, with the data contract authored first and the later layers evolving from it, the contract test driven red at the schema, each layer green before the next starts on the plan's one branch, and every mart reconciled to its source.
type: skill
clade: engineering
subclade: data
references:
  - skills/modeling-data-contracts/SKILL.md
  - skills/testing-data/SKILL.md
  - rules/reconciliation.md
  - ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md
  - ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md
  - ahrena-engineering-fundamentals:rules/contract-first.md
  - ahrena-engineering-database:skills/designing-persistence/SKILL.md
---

# Building data contract-first

A capability is built from source to product, in up to four layers that stack, always in this order: the schema pins the data contract, the medallion transforms carry the data from bronze through silver to gold, the expectations gate its quality, the marts serve it. A build takes only the layers the change touches, and may be a single layer. The contract is authored first and the later layers evolve from it, so [`ahrena-engineering-fundamentals:rules/contract-first.md`](../../../fundamentals/rules/contract-first.md) governs the whole build: a contract that can disagree with the pipeline is the only one that catches the change that breaks a consumer. Each layer is tested green before the one that depends on it is started, and the executor that runs this skill, `ahrena-engineering-data:clio`, writes every layer itself on the plan's one branch. How a capability is sliced into plans and pull requests is the coordinator's.

## 1. Read the component map and conform to it

Before naming or creating anything, run [`ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md`](../../../fundamentals/skills/reading-the-component-map/SKILL.md). Take the project's words, its sanctioned folders, the data component's stack, its `testing` lanes and its `delivery` surface.

The recurring failure is building in this clade's default vocabulary. The bronze, silver and gold layers, the data contract, the mart and the expectation are canonical terms; the project's glossary overrides them, and if the project calls a mart a `view` or gold a `serving` layer, that is the word and the folder. A directory the project has not sanctioned — a `marts/` you invented — is condition 3 of the ubiquitous-language rule failing. If you did not read the map, you have not earned the right to name a folder.

Beside the map, query the actual structure through [`ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md`](../../../fundamentals/skills/querying-the-code-graph/SKILL.md): `locate` the paths this capability will touch to find which existing component owns them, and `deps` to read what they depend on and what depends on them, so the change is placed and scoped before a line is written. The map is the structure the project declares; the graph is the structure that is. Where the two disagree, surface the drift rather than resolving it here.

## 2. Lead with the data contract, and choose the layers from it

Author the data contract the capability must satisfy before any transform, through [`skills/modeling-data-contracts/SKILL.md`](../modeling-data-contracts/SKILL.md): the schema, the types, the keys, the freshness and the source it pins. The contract is what the schema layer's data-contract test is driven toward and what the mart will finally satisfy. A layer with no contract above it is a layer transforming toward a shape nobody wrote down.

Then choose the layers, in the fixed order, by what the change touches: the schema whenever the contract changes (a field, a type, a key, the grain, the source it pins, its freshness); the medallion when a transform changes; the expectations when a quality gate is added or changed; the marts when what is served changes. Write each layer you skip into the plan with the reason, in one line ("schema: skipped, contracts/daily_revenue.yml stands as pinned"); a skipped schema names the pinned contract the later layers resolve against. Every mart built or changed still reconciles to the pinned source.

## 3. Every layer runs red, then green, before the next

Inside each layer built, write its tests red, then the smallest code that turns them green, then refactor under green, and run the tests of the layers below it. Only then start the next layer. The branch goes back to the coordinator with both runs; the review is `ahrena-engineering-code-review:argos`'s, on the branch or its pull request, and its findings come back as the next run's input. A finding that only a lower layer can fix is a finding for that layer, not a patch on this one.

## 4. Layer one — the schema

Write the data contract and the schema that realises it, with the data-contract test written red against the contract before the schema exists, per [`skills/testing-data/SKILL.md`](../testing-data/SKILL.md). The contract is authored, not generated, per `ahrena-engineering-fundamentals:rules/contract-first.md`, and it pins the source every later layer resolves against. Run step 3; the pinned contract is what every later layer resolves against.

When the schema lands in a transactional store — a service's database rather than a warehouse or a lake — it is a persistence plan of its own, designed and written by the database executor, `ahrena-engineering-database:chronos`, with `ahrena-engineering-database:skills/designing-persistence/SKILL.md`: each table's mode and history, its indexes, the transaction boundaries and the tenant strategy. A data plan that reaches one stops and names that plan for the coordinator; the contract still leads it.

## 5. Layer two — the medallion

Write the transforms that carry the data from bronze landing through silver cleansing to gold aggregation. Their test arc, per `skills/testing-data/SKILL.md`, is unit tests on each transform — a join that must not fan out, a filter that must not drop a segment, a dedup that must collapse exactly the duplicates — so a transform defect surfaces against a small fixture rather than against a finished mart. Run step 3.

## 6. Layer three — the expectations

Write the data-quality expectations that gate the layers: freshness, uniqueness, nullability and accepted ranges, in the project's quality tool. These are a gate, not a report — a layer whose expectations are red does not hand data to the layer above it. Each expectation states an invariant of a single dataset against itself; the cross-dataset content check is the next layer's reconciliation. Run step 3.

## 7. Layer four — the marts

Write the marts that serve the product. Its test arc is the mart's contract test — every operation the contract declares exercised, per `ahrena-engineering-fundamentals:rules/contract-first.md` — plus the reconciliation that ties the mart's figures back to the pinned source, per [`rules/reconciliation.md`](../../rules/reconciliation.md). This is where the contract from step 2 is finally satisfied and the data is proven faithful, not just well-shaped: a mart that passes its schema contract and fails to reconcile is defective. Run step 3.

## 8. Hand back the branch

Commit the layers on the plan's branch and push it, with the red and green run of each layer and each mart's reconciliation. Opening the pull request, stacking it on the plans below and landing it are the coordinator's; the executor opens none.

## When this skill does not apply

**A change with no new data product.** A refactor that moves a model without changing what it produces, a dependency bump, a config change the owner already signed off — none introduces a contract or a figure, so none needs a layered build. Make the change against trunk without a layered build.

**Backend, frontend, cross-service or cross-concern work.** This procedure builds the data layers. A change that reaches the backend, the frontend, another service or another clade is routed by Athena, not absorbed here. Build the data layer and name the boundary.

**Deciding whether the data product should exist.** This builds the capability source→product; whether it is wanted, and whether the contract models the right grain, are the owner's to settle. The procedure starts once the data product is agreed.

<!--
Directory layout:

skills/building-data-contract-first/
└── SKILL.md

Flat. One level under skills/. A nested skill is invisible to DeepSeek.
-->
