---
name: building-frontend-outside-in
description: Use when a user-facing feature is being built or extended. Builds it outside-in in a fixed order — wireframe, components, state, contract — taking only the layers the change touches, with the behaviour scenario leading, the wireframe approved first whenever a screen changes, each skipped layer named with why, the code built from the design system the project declares, and each code layer green before the next starts, on the plan's one branch.
type: skill
clade: engineering
subclade: frontend
references:
  - rules/wireframe-first.md
  - skills/designing-wireframes/SKILL.md
  - skills/testing-frontend/SKILL.md
  - ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md
  - ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md
---

# Building frontend outside-in

A feature is built from the outside in, in up to four layers that nest, always in this order: the wireframe fixes what the user sees, the components fill it, the state drives them, the contract feeds the state. A build takes only the layers the change touches, and may be a single layer. Each layer is validated before the one it constrains is started. The wireframe is a plan of its own, drawn by `ahrena-engineering-frontend:daedalus` and approved by its owner; the code layers are written by `ahrena-engineering-frontend:iris` on the plan's one branch. How a feature is sliced into plans and pull requests is the coordinator's. [`rules/wireframe-first.md`](../../rules/wireframe-first.md) holds the first layer to being an approved gate.

## 1. Read the component map and conform to it

Before naming or creating anything, run [`ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md`](../../../fundamentals/skills/reading-the-component-map/SKILL.md). Take the project's words, its sanctioned folders, the frontend component's stack, and — this is the one this clade leans on hardest — its `testing` lane. Then read the design system the project declares, wherever it declares it (the map, the README, the package manifest, the contributor docs): its components, its tokens and the existing screen nearest to the one being built. The code is built from them; a new screen starts from that reference screen and looks like it.

The recurring failure is building in this clade's default vocabulary. The tools named in `testing-frontend` are framework defaults the project's map overrides; a folder the project has not sanctioned is a folder you do not invent. If you did not read the map, you have not earned the right to name a folder.

Beside the map, query the actual structure through [`ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md`](../../../fundamentals/skills/querying-the-code-graph/SKILL.md): `locate` the paths this feature will touch to find which existing component owns them, and `deps` to read what they depend on and what depends on them, so the change is placed and scoped before a line is written. The map is the structure the project declares; the graph is the structure that is. Where the two disagree, surface the drift rather than resolving it here.

## 2. Lead with the behaviour scenario, and choose the layers from it

Write the behaviour the feature must exhibit, in the project's scenario style, before any layer. The scenario is what the wireframe is drawn to serve and what the end-to-end test is written against. A layer with no behaviour above it is a layer building toward a target nobody wrote down.

Then choose the layers, in the fixed order, by what the change touches: the wireframe whenever what a user sees on a screen, its states or its flow changes, because `rules/wireframe-first.md` makes it the gate for every such change; the components when a component is added or changed; the state when what drives them changes; the contract when the data feeding the state changes. Write each layer you skip into the plan with the reason, in one line ("contract: skipped, the API response is unchanged"); a wireframe is skipped only with the reason that no screen changes. When the wireframe is skipped, the lowest layer built writes the end-to-end test red against the scenario, and the top layer built takes it green.

## 3. Every layer runs red, then green, before the next

Inside each code layer built, write its tests red, then the smallest code that turns them green, then refactor under green, and run the tests of the layers below it and the end-to-end test. Only then start the next layer. The branch goes back to the coordinator with both runs; the review is `ahrena-engineering-code-review:argos`'s, on the branch or its pull request, and its findings come back as the next run's input. A finding that only the wireframe can fix is a finding for the wireframe's plan, not a patch in code.

## 4. Layer one — the wireframe

The wireframe is `ahrena-engineering-frontend:daedalus`'s plan, and it runs [`skills/designing-wireframes/SKILL.md`](../designing-wireframes/SKILL.md). It produces the wireframe as an artifact, hands it back for the owner's approval as `NEEDS_APPROVAL`, and writes the Playwright end-to-end skeleton red against it. No component is coded until that approval exists — this is the gate `rules/wireframe-first.md` names. The approved wireframe and the red skeleton are what every code layer is written against.

## 5. Layer two — the components

Write the components that realise the approved wireframe, from the declared design system's components and tokens. The per-layer test arc for this layer is in [`skills/testing-frontend/SKILL.md`](../testing-frontend/SKILL.md): a workbench story, a snapshot, a visual-regression check and an accessibility check per component, in the project's tools. Run step 3.

## 6. Layer three — the state

Write the state that drives the components. Its test arc is the interaction tests and the unit tests on the state, per `skills/testing-frontend/SKILL.md`. The end-to-end skeleton from layer one is still red, and this layer moves it closer to green without yet completing it. Run step 3.

## 7. Layer four — the contract

Write the contract that feeds the state. Its test arc takes the end-to-end test green and adds the page-level accessibility check, per `skills/testing-frontend/SKILL.md`. This is where the behaviour scenario from step 2 is finally satisfied end to end. Run step 3.

## 8. Hand back the branch

Commit the code layers on the plan's branch and push it, with the red and green run of each layer and the end-to-end result. Opening the pull request, stacking it on the wireframe's and landing it are the coordinator's; the executor opens none.

## When this skill does not apply

**A change with no new behaviour.** A refactor that moves code without changing what the user sees, a dependency bump, a copy fix the owner already signed off — none opens a design question, so none needs a layered build. Make the change against trunk without a layered build.

**Backend, data or cross-concern work.** This procedure builds the frontend layers. A change that reaches the backend, the data layer or another clade is routed by Athena, not absorbed here. Build the frontend layer and name the boundary.

**Deciding whether the feature should exist.** This builds the feature outside-in; whether it is wanted, and whether the approach is right, are the owner's to settle. The procedure starts once the behaviour is agreed.

<!--
Directory layout:

skills/building-frontend-outside-in/
└── SKILL.md

Flat. One level under skills/. A nested skill is invisible to DeepSeek.
-->
