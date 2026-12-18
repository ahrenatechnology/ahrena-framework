---
name: orchestrating-development
description: Take a request from a size triage to the work it calls for - written in place, one pull request, or a landed stack. Use when a tech-lead must turn a request or a received issue into reviewed, tested, merged work — triaging it as trivial, small or large, planning a large one into typed layers, routing each to the build clade or language specialist that owns it, running the develop→review loop before each layer opens, stacking the layers, and escalating when the loop is exhausted. It orchestrates; it does not implement, review or fix.
type: skill
clade: engineering
subclade: development
references:
  - skills/routing-concern/SKILL.md
  - ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md
  - ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md
  - ahrena-contributing:skills/opening-issues/SKILL.md
  - ahrena-contributing:skills/planning-changes/SKILL.md
  - ahrena-contributing:skills/stacking-pull-requests/SKILL.md
---

# Orchestrating development

A request arrives and has to become working code. This is the procedure a tech-lead runs to get it there: triage it by size, so the flow is no heavier than the request, then plan a large one into typed layers, route each layer to the build clade that owns it, run a develop→review loop on each layer before it opens, and stack the layers so they land in order. The procedure orchestrates specialists and gates; it writes no production code, passes no review verdict, and applies no fix. Each of those belongs to an agent this procedure delegates to and names in prose, never to the orchestrator.

## 1. Triage the request by size, before anything else

Decide the size first, and say it to the person with its reason before any work starts. Read the request or the issue, check whether the folder is a git repository, and in a repository read the component map and place each part with [`skills/routing-concern/SKILL.md`](../routing-concern/SKILL.md). Take the first size that holds:

- **Trivial.** No issue was given, the work is one file in Python, TypeScript or JavaScript, Go or Rust, and the folder is not a git repository or the request states no acceptance criteria. Hand it to the language specialist (`ahrena-engineering-python:pythia`, `ahrena-engineering-typescript:proteus`, `ahrena-engineering-go:ariadne` or `ahrena-engineering-rust:talos`) to write in place, and skip every step below: no issue, branch, pull request, stack or review.
- **Small.** One owner and one pull request: one layer of one builder's order, or work for one language specialist, with no undecided route. Open or find the one issue (step 2), delegate it (step 6), open its one pull request, and review it once (step 7). There is no plan to put to the person and nothing to stack.
- **Large.** Anything else: more than one clade, more than one layer, or a route the table cannot decide. Every step below applies, unchanged.

## 2. Start from an issue, or open one

Every change here is issue-driven, and the issue comes before the plan. Either an issue was received — take it — or work arrived without one, and then open the issue first through [`ahrena-contributing:skills/opening-issues/SKILL.md`](../../../../contributing/skills/opening-issues/SKILL.md), which finds the issue that already owns the work or writes one from the template. Only once the issue exists does the rest of this procedure proceed. Issue-first is not ceremony: the branch and every pull request carry the issue number, so there is nothing to name the work by until the issue is open, and the issue therefore precedes the plan.

## 3. Read the component map before planning or routing

Before splitting or placing anything, run [`ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md`](../../../fundamentals/skills/reading-the-component-map/SKILL.md). The project's `components`, their `concern` values and `paths`, and its vocabulary are what the plan is typed against and what each layer is routed by. Planning and routing in the project's own words is what makes the layers match the boundaries the project drew, not the framework's defaults.

## 4. Plan the issue into typed, ordered layers

Turn the issue into a plan through [`ahrena-contributing:skills/planning-changes/SKILL.md`](../../../../contributing/skills/planning-changes/SKILL.md): decide whether it needs a plan at all, split it into typed units, order them by what each waits on, and confirm the whole decomposition with the person before creating anything. A small issue that is one pull request needs no plan, and the planning skill says so; do not manufacture layers an issue does not have.

Order the layers against the real dependency structure, not an assumed one. Through [`ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md`](../../../fundamentals/skills/querying-the-code-graph/SKILL.md), read `deps` and `path` over the paths the layers touch, and let the dependency direction set the stacking order — a layer others depend on lands lower in the stack. Impact analysis grounded in what actually imports what is what keeps the plan's order from inverting a real dependency.

## 5. Route each layer to the clade that owns it

For each layer, place it with its build clade through [`skills/routing-concern/SKILL.md`](../routing-concern/SKILL.md): the deterministic route table first, a person when the table is inconclusive. A layer that spans clades is not forced onto one builder; it is split into further layers, each routed in turn. Routing is where a layer is matched to the specialist that can finish it, so a misroute here wastes the whole layer below.

## 6. Delegate each layer to its build agent

Hand each routed layer to the build clade's agent — the frontend builder, the backend builder or the data builder — which owns the order its own layers are built in, chooses the ones the change needs, and follows the per-language discipline. Work that is not a layer of a frontend, backend or data build — a function, a script, a library, a CLI, a bug fix in one language — goes to that language's specialist instead, on a branch for the issue, and the tech-lead opens its one pull request. The orchestrator decides which agent gets the layer and in what order the layers go; it does not reach into a layer and write its code. The agent deciding what to build is kept separate from the one writing it.

## 7. Run the develop→review loop before each layer opens

Inside each layer, the build agent develops, the reviewer reviews the working diff, the build agent develops again — for at most three rounds — and then the layer opens as a pull request. Between rounds, the reviewer's mechanically applicable findings are applied by the fixer so the next round starts from them.

Three rounds is the cap, not the target. A layer clean in one round opens in one. A layer still failing review after three rounds is a layer whose plan or routing is wrong, and that is an escalation — step 9 — not a fourth round. The reviewer reviews again on the pull request itself, outside this loop; the in-loop rounds spend the cheap feedback before the expensive one, they do not replace it.

## 8. Stack the layers and land them in order

Open and land the layers as a stack through [`ahrena-contributing:skills/stacking-pull-requests/SKILL.md`](../../../../contributing/skills/stacking-pull-requests/SKILL.md): each layer based on the one below, each closing its own issue, landing from the lowest up. A layer reviewed and landed apart is a layer that can be reasoned about apart, and the stack is what keeps the order the plan recorded.

## 9. Escalate when the loop is exhausted or a route is undecided

Escalate to a human, rather than pressing on, in two cases: a layer still failing review after its three rounds, and a concern the route table could not place, recorded as `undecided: <candidates>` with the candidate you recommend. Escalation is the honest end of an exhausted loop or an unplaceable concern, and a human's escalation decision is final — do not re-open the loop or re-run the routing to get past it.

## When this skill does not apply

**Writing the code of a trivial request.** Step 1 hands the one file to its language specialist; the specialist writes it, and nothing after step 1 runs.

**Building a layer's code.** This procedure places and sequences layers; how a layer is built — its own internal order, its tests, its language discipline — is the build clade's skill, invoked by the agent this procedure delegates to.

**Reviewing, fixing or merging a layer.** The review verdict, the applied fix and the landing are the reviewer's, the fixer's and the gate's. This procedure runs the loop and reads its outcome; it does not pass the verdict, write the fix or approve the merge.

<!--
Directory layout:

skills/orchestrating-development/
└── SKILL.md

Flat. One level under skills/. A nested skill is invisible to DeepSeek.
-->
