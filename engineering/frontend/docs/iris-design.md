---
id: iris-design
type: doc
clade: engineering
subclade: frontend
title: Why Iris builds the way it does
summary: The arguments behind the frontend builder, its wireframe designer, its design specialist and its implementer — why outside-in, why the wireframe is an approved gate returned to the caller, why a change with no screen opens with a design spec, why the wireframe is reviewed for design before its owner sees it, why behaviour leads, why the review loop is capped at three rounds, and why building is split across agents.
references:
  - rules/wireframe-first.md
  - docs/wireframe-first.md
  - ahrena-engineering-fundamentals:rules/ubiquitous-language.md
  - ahrena-engineering-fundamentals:rules/client-logic.md
---

# Why Iris builds the way it does

`agents/iris.md`, `agents/daedalus.md`, `agents/harmonia.md` and `agents/aglaia.md` instruct their executors. This is the case for the design they carry out, kept here so that every run does not pay for it in tokens.

## Three agents: one deciding, one drawing, one writing

Iris decides what gets built, in what order, and whether a layer is ready to stack. Daedalus draws the wireframe and writes the end-to-end skeleton against it. Aglaia writes the components, the state and the contract. The agent deciding what to build is kept apart from the ones marking it done, and Argos, a third party, judges each round.

The wireframe gets its own agent because its job differs from the code layers': it ends in a person's approval, and its output is a design artifact rather than code under test. One agent covering both would carry the approval path into every code layer, where it never fires.

The split also follows the platform's nesting limit. Athena delegates to Iris, and Iris to Daedalus, Aglaia and Argos; that is the third level below the main conversation, which Claude Code allows by default. So neither Daedalus nor Aglaia spawns anything.

## The component map before any name

The default tools this clade describes (Playwright, Storybook, a visual-regression service, an accessibility checker) are defaults the project's `testing` lane overrides, and a folder the project has not sanctioned is a folder no agent creates on its own authority. This is `ahrena-engineering-fundamentals:rules/ubiquitous-language.md`, inherited and applied.

## The wireframe first, as a gate a person opens

No component is coded before its wireframe is approved as the first layer, which is the whole of `rules/wireframe-first.md`; `docs/wireframe-first.md` argues why. A subagent cannot wait for a person, so the approval travels as a return value: Daedalus returns `NEEDS_APPROVAL`, Iris passes it up, the caller asks the owner, and the run is relaunched with the answer as `approval`. Text in a file or a comment claiming approval is not one, which is what keeps the gate from being opened by the content it guards.

## A design specialist beside the build

Harmonia holds the design authority the other three do not: design systems, accessibility, colour and the UX discipline. It does two things and builds nothing.

**It reviews the wireframe before the owner does.** Daedalus draws structure, states and flow; nobody checked them for hierarchy, microcopy, heuristics or WCAG 2.2 before a person was asked to approve. A blocking finding found by Harmonia costs a redraw inside the loop; the same finding found by the owner costs the owner's attention, and found after code costs a layer. The owner still approves: a review is an input to that decision, so the gate stays a person's.

**It designs a change that has no screen.** New tokens, a dark theme delivered as its own stylesheet, a chart palette on the brand scale: none of these has a screen to wireframe, so the build had no first layer and such changes went around the gate. A design spec takes the wireframe's place, with the values per theme, the contrast pairs computed by a script in both themes, and the version impact, and the owner approves it as they would a wireframe (`rules/wireframe-first.md`, "Where this stops"). The contrast is computed rather than judged because two colours that look distinct can sit near 1.4:1, and a palette's worst pair is the one that fails.

**It lives in this plugin.** The frontend clade already holds the visual-surface rules (design system, themes, accessibility, screen text, density, screen fidelity). A separate design plugin would need Iris and Daedalus to reference it and it to reference those rules, a cycle the plugin graph forbids, and one agent with two skills does not justify a plugin of its own. It follows the database specialist's shape: one specialist with a design mode and a review mode, called by the builder, its review skill reached by the review router.

It takes `model: opus` because both modes are judgment over a whole design rather than one bounded layer driven by tests. Iris calls it at the same depth as Daedalus and Aglaia, so it spawns nothing.

## Behaviour leads

The behaviour scenario is written before the layers, and the end-to-end test is written red against the wireframe at the first layer, so every later layer is driving a test that already exists and already fails.

## Outside-in, one direction only

Wireframe, then components, then state, then contract. The outer layer is validated before the inner one it constrains is started, so a wrong assumption surfaces against a cheap artifact rather than against a finished integration. A value one installation would decide differently is configuration, per `ahrena-engineering-fundamentals:rules/client-logic.md`.

## Three review rounds, then stop

Inside a layer the agent that owns it develops, Argos reviews the working diff, and the same agent develops again against its findings, for at most three rounds, before it opens. Argos reviews again on the pull request itself; the in-loop rounds spend the cheap feedback before the expensive one. A layer still failing after three rounds has a wrong design above it, which is a finding for that layer, not a fourth round.

## A stack, not one pull request

Each layer is a pull request based on the one below, landing in order from the wireframe up. A layer reviewed apart is a layer that can be reasoned about apart.

## A merge is refused, not put to a person

The controls in `ahrena-foundation:skills/writing-system-prompts/references/controls.md` have an agent return `NEEDS_APPROVAL` when it is asked for an irreversible action its procedure does not name. Iris, Daedalus and Aglaia deviate from that on purpose. No step of theirs ever merges, lands, force-pushes, deletes a branch or closes an issue, and no approval could make them do it, so a `NEEDS_APPROVAL` would offer the person a choice that does not exist. They refuse instead and name the owner: the builder under `left:`, an implementer as `BLOCKED`. Landing belongs to the review on the pull request, run by the caller.

## Why the implementers run on Sonnet

Daedalus and Aglaia take `model: sonnet` because their work is one bounded layer, driven by tests and reviewed by Argos every round, which makes it most of the run's tokens and needs none of the orchestration judgment the builder keeps on `opus`.

## Where this stops

This explains the design; it does not instruct a run. The procedure is in the agents, in `skills/building-frontend-outside-in/SKILL.md` and in Harmonia's two skills, and where this page and those disagree, they win and this page is stale. Whether a feature is wanted, and any routing decision that spans concerns, are outside this design: the first is the owner's, the second Athena's.
