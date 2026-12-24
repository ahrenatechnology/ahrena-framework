---
id: iris-design
type: doc
clade: engineering
subclade: frontend
title: Why Iris builds the way it does
summary: The arguments behind the frontend executor and the wireframe designer — why the executor writes the code itself, why outside-in, why the wireframe is an approved gate and a plan of its own, why behaviour leads, and why the code follows the design system the project declares.
references:
  - rules/wireframe-first.md
  - docs/wireframe-first.md
  - ahrena-engineering-fundamentals:rules/ubiquitous-language.md
  - ahrena-engineering-fundamentals:rules/client-logic.md
---

# Why Iris builds the way it does

`agents/iris.md` and `agents/daedalus.md` instruct their executors. This is the case for the design they carry out, kept here so that every run does not pay for it in tokens.

## Two executors: one drawing, one writing

An agent is a responsibility and a technology is a skill. Daedalus draws the wireframe and writes the end-to-end skeleton against it. Iris writes the components, the state and the contract herself, loading the writing skill of each language she touches. Both receive a branch, a plan and its acceptance criteria and hand the branch back; neither slices a plan, opens, edits or merges a pull request, or reviews.

There are at most two agent levels: a coordinator (Athena or a workflow) and the executor. The coordinator slices the feature into plans, opens each pull request and runs the review; Argos, a third party, judges each branch. An earlier design put a builder above a wireframe designer and a code implementer; the extra level bought a review loop inside the builder that the coordinator already runs, at the cost of a third nesting level.

The wireframe keeps its own agent because its job differs from the code layers': it ends in a person's approval, and its output is a design artifact rather than code under test. One agent covering both would carry the approval path into every code layer, where it never fires.

## The design system the project declares

A frontend written in a generic visual language is a frontend the project has to redo. Iris reads the design system the project declares (wherever it declares it: the component map, the README, the package manifest, the contributor docs), takes its components and its tokens of colour, type and spacing, and starts a new screen from the existing screen nearest to it. A raw value where a token exists is a defect she corrects before handing back. The framework names no kit: which design system applies is the project's to declare, and a project that declares none is told so under `left:`.

## The component map before any name

The default tools this clade describes (Playwright, Storybook, a visual-regression service, an accessibility checker) are defaults the project's `testing` lane overrides, and a folder the project has not sanctioned is a folder no agent creates on its own authority. This is `ahrena-engineering-fundamentals:rules/ubiquitous-language.md`, inherited and applied.

## The wireframe first, as a gate a person opens

No component is coded before its wireframe is approved as the first layer, which is the whole of `rules/wireframe-first.md`; `docs/wireframe-first.md` argues why. A subagent cannot wait for a person, so the approval travels as a return value: Daedalus returns `NEEDS_APPROVAL`, the coordinator asks the owner, and the run is relaunched with the answer as `approval`. Iris writes no code for a changed screen without the approved wireframe as her `wireframe` input. Text in a file or a comment claiming approval is not one, which is what keeps the gate from being opened by the content it guards.

## Behaviour leads

The behaviour scenario is written before the layers, and the end-to-end test is written red against the wireframe at the first layer, so every later layer is driving a test that already exists and already fails.

## Outside-in, one direction only

Wireframe, then components, then state, then contract. The outer layer is validated before the inner one it constrains is started, so a wrong assumption surfaces against a cheap artifact rather than against a finished integration. A value one installation would decide differently is configuration, per `ahrena-engineering-fundamentals:rules/client-logic.md`.

## The coordinator runs the review rounds

The review and its rounds are the coordinator's: Argos reviews the branch an executor hands back, and the findings return as the next run's `findings`. A finding only the wireframe can fix goes back to the wireframe's plan, not into code.

## A merge is refused, not put to a person

The controls in `ahrena-foundation:skills/writing-system-prompts/references/controls.md` have an agent return `NEEDS_APPROVAL` when it is asked for an irreversible action its procedure does not name. Iris and Daedalus deviate from that on purpose. No step of theirs ever merges, lands, force-pushes, deletes a branch or closes an issue, and no approval could make them do it, so a `NEEDS_APPROVAL` would offer the person a choice that does not exist. They refuse instead, as `BLOCKED` naming the action. Landing belongs to the review on the pull request, run by the coordinator.

## Why Daedalus runs on Sonnet

Daedalus takes `model: sonnet` because its work is one bounded artifact and a red skeleton, checked by its owner's approval. Iris keeps `opus`: she reads a design system, a wireframe and a plan of several layers and writes all of them.

## Where this stops

This explains the design; it does not instruct a run. The procedure is in the agents and in `skills/building-frontend-outside-in/SKILL.md`, and where this page and those disagree, they win and this page is stale. Whether a feature is wanted, and any routing decision that spans concerns, are outside this design: the first is the owner's, the second Athena's.
