---
name: routing-concern
description: Route a concern to the clade or language specialist that owns it, deterministic-first. Use when a change, a layer or a finding has to be placed with the frontend, backend or data clade, split across them, or handed to the Python, TypeScript, Go or Rust specialist because it is not a layer of a build. Applies a route table first and escalates to a person when the table is inconclusive — never guessing a routing it cannot decide.
type: skill
clade: engineering
subclade: development
references:
  - ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md
  - ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md
---

# Routing a concern

A concern is a piece of work that has to be placed with the clade that owns it before anyone builds it: the frontend, the backend, the data layer, or a split across them. Routing it wrong sends the work to a builder that cannot finish it and surfaces only after effort is spent, so the placement is decided deliberately and in a fixed order. The order is deterministic-first: a route table a person wrote, then a person when the table cannot decide.

## 1. Read the concern in the project's own vocabulary

Before placing anything, run [`ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md`](../../../fundamentals/skills/reading-the-component-map/SKILL.md). Take the project's `components`, their `concern` values and their `paths`, so the concern is matched against the boundaries the project drew, not this clade's defaults. A concern described in the project's words, against the project's component paths, is one the route table can actually decide; a concern read in the framework's generic terms is one the table will mismatch.

Then ask whether the concern is a layer of a frontend, backend or data build at all. A concern that is not — a function, a script, a library, a CLI, a bug fix inside one language, or a file in a folder with no component map — goes to the specialist for its language: Python to `ahrena-engineering-python:pythia`, TypeScript or JavaScript to `ahrena-engineering-typescript:proteus`, Go to `ahrena-engineering-go:ariadne`, Rust to `ahrena-engineering-rust:talos`. Record the stage as `specialist: <language>` and go to step 4; the route table and the person are for concerns that are layers of a build. A concern in a language none of the four writes is not placed here: name the language and stop.

The specialist route is Athena's dispatch for standalone work, and only for a concern the paragraph above sends there. A layer of a build is never routed to a specialist, and neither is a coordinator's or a builder's need for language depth inside a layer: the executor loads the language plugin's `writing-*` and `reviewing-*` skills itself for the files it touches (Apollo, Iris, Clio and Chronos for Python, TypeScript, Go, Rust and Terraform; Mnemosyne for Python, TypeScript, Go and Rust) and calls no specialist. Route such a concern by steps 2 and 3 to the clade that owns the layer.

## 2. Apply the deterministic route table first

Match the concern against the route table: its stated kind and the paths it touches, mapped to a clade by rules a person wrote. When a rule matches, the table decides, and you route there. The table is where most concerns are placed, because a deterministic rule is reproducible and auditable in a way a guess is not.

```yaml
# concern signal        -> clade
paths: "web/**, ui/**"  -> frontend
paths: "api/**, src/**" -> backend
paths: "models/**, dbt/**, marts/**" -> data
kind: "screen | component | wireframe" -> frontend
kind: "schema | mart | pipeline"       -> data
```

Keep the table's own rules short and decidable. A longer worked table, with multi-signal rows and the cross-concern cases, is in [`references/route-table.example.yaml`](references/route-table.example.yaml); open it when a concern carries more than one signal or spans two components.

Ground the table's path rows in the actual structure, not a glob alone. Through [`ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md`](../../../fundamentals/skills/querying-the-code-graph/SKILL.md), `locate` each path the concern changes to the component that owns it, and route to that component's concern. This strengthens the deterministic tier by mapping a path to a clade by what actually imports it. A path the graph places in one component and the table's globs place in another is drift to surface with the escalation of step 3, not a tie to break by picking one.

## 3. Escalate to a person when the table is inconclusive

When no table rule matches, or two match and disagree, the concern is inconclusive. Do not widen a table rule until it matches, and do not pick a clade yourself: an undecided routing is escalated, never guessed, because a concern placed on a near-guess is wrong work that looks assigned. Record the stage as `undecided: <candidates>`, naming the clades the table left open, or the cross-concern split, with the candidate you recommend and why. Put that to the person. Their choice routes the concern and is final for it: record it with stage `human`, and do not re-run the table to get past it.

## 4. Hand back the placement and the stage that made it

Return the clade or the specialist the concern was routed to and which stage decided it: `specialist: <language>` for the route of step 1, `table: <rule>` for the table rule that matched, or `human` for the person's choice at step 3. A concern still waiting on the person goes back as `undecided: <candidates>` with your recommendation. Recording the stage is what lets a later reviewer see that the cascade was followed in order and that nothing skipped the table or was routed on a guess.

## When this skill does not apply

**A concern already placed.** A layer already delegated to a build clade, or a finding whose owning clade the review already named, is routed; re-routing it is churn, not placement.

**Deciding whether the concern should exist.** This places a concern with its clade; whether the work is wanted, and whether its criteria are right, is gate 1's question, settled before routing. The cascade starts once the concern is agreed worth doing.

**Setting the route table's rules.** This skill applies the table; authoring its rows is a change to the project its owner consents to, not something routing does as a side effect.

<!--
Directory layout:

skills/routing-concern/
├── SKILL.md
└── references/    the longer worked route table a step opens

Flat. One level under skills/. A nested skill is invisible to DeepSeek.
-->
