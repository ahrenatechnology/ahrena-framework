---
name: orchestrating-development
description: Take a request from a size triage to the work it calls for - written in place, one pull request, or a landed stack. Use when a tech-lead must turn a request or a received story into reviewed, tested, merged work — triaging it as trivial, small or large, slicing a large story into plans that each belong to one clade, routing each to its executor, or to Apollo when it is not a layer of a build, having each commit reviewed once, stacking the plans, and escalating when the review loop is exhausted. It orchestrates; it does not implement, review or fix.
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

A request arrives and has to become working code. This is the procedure a tech-lead runs to get it there: triage it by size, so the flow is no heavier than the request, then slice a large story into plans, route each plan to the executor that owns it, open each plan's pull request and have each commit on it reviewed once, and stack the plans so they land in order. The procedure orchestrates executors and gates; it writes no production code, passes no review verdict, and applies no fix. Each of those belongs to an agent this procedure delegates to and names in prose, never to the orchestrator.

## 1. Triage the request by size, before anything else

Decide the size first, and say it to the person with its reason before any work starts. Read the request or the issue, check whether the folder is a git repository, and in a repository read the component map and place each part with [`skills/routing-concern/SKILL.md`](../routing-concern/SKILL.md). Take the first size that holds:

- **Trivial.** No issue was given, the work is one file in Python, TypeScript or JavaScript, Go or Rust, and the folder is not a git repository or the request states no acceptance criteria. Hand it to `ahrena-engineering-backend:apollo` with `in_place: yes` to write in place, and skip every step below: no issue, branch, pull request, stack or review.
- **Small.** One executor and one pull request: one plan for one clade, or standalone work for Apollo, with no undecided route. Open or find the one issue (step 2), which is the plan, delegate it straight to its executor (step 6), open its one pull request, and review it once, at the end, after its checks (step 7). There is no slicing to put to the person, nothing to stack, no review round before the pull request's, and no agent or session between the orchestrator and the executor.
- **Large.** Anything else: more than one clade, more than one plan, or a route the table cannot decide. Every step below applies, unchanged.

## 2. Start from an issue, or open one

Every change here is issue-driven, and the issue comes before the plan. Either an issue was received — take it — or work arrived without one, and then open the issue first through [`ahrena-contributing:skills/opening-issues/SKILL.md`](../../../../contributing/skills/opening-issues/SKILL.md), which finds the issue that already owns the work or writes one from the template. Only once the issue exists does the rest of this procedure proceed. Issue-first is not ceremony: the branch and every pull request carry the issue number, so there is nothing to name the work by until the issue is open, and the issue therefore precedes the plan.

## 3. Read the component map before planning or routing

Before splitting or placing anything, run [`ahrena-engineering-fundamentals:skills/reading-the-component-map/SKILL.md`](../../../fundamentals/skills/reading-the-component-map/SKILL.md). The project's `components`, their `concern` values and `paths`, and its vocabulary are what the plans are sliced against and what each plan is routed by. Slicing and routing in the project's own words is what makes the plans match the boundaries the project drew, not the framework's defaults.

## 4. Slice the story into plans, one clade each

The story says what the person gets and how they will accept it; it is written from the product side and arrives unsliced. Slice it into plans, each of which belongs to one clade (frontend, backend, database or data) and is testable end to end inside that clade's boundary. Where two plans meet, the seam is the API contract: the backend plan fixes the contract and tests its service against it with its own store, and the frontend plan tests its screen against the same contract with the service stubbed at it. A plan that cannot pass its own tests without another plan's code is cut at the wrong line. Each plan carries how we know it is done: its acceptance criteria, each with its token, and the command that shows them pass. A screen that changes gets a wireframe plan below the one that builds it; a transactional store that changes gets a persistence plan below the service that uses it. A small story is one plan, the story itself; do not manufacture plans a story does not have.

Order the plans against the real dependency structure, not an assumed one. Through [`ahrena-engineering-fundamentals:skills/querying-the-code-graph/SKILL.md`](../../../fundamentals/skills/querying-the-code-graph/SKILL.md), read `deps` and `path` over the paths the plans touch, and let the dependency direction set the stacking order — a plan others depend on lands lower in the stack. Put the whole slicing to the person before creating anything, then make each plan a `Plan` sub-issue of the story through [`ahrena-contributing:skills/planning-changes/SKILL.md`](../../../../contributing/skills/planning-changes/SKILL.md).

## 5. Route each plan to its executor

For each plan, place it with its clade through [`skills/routing-concern/SKILL.md`](../routing-concern/SKILL.md): the deterministic route table first, a person when the table is inconclusive. A plan that spans clades is not forced onto one executor; it is split into further plans, each routed in turn. Inside the clade, what the plan produces names the executor: the wireframe to the designer and the screens to the frontend builder, the service to the backend builder, the transactional store to the database specialist, pipelines and marts to the data builder and views over them to the analytics builder. Routing is where a plan is matched to the executor that can finish it, so a misroute here wastes the whole plan.

## 6. Delegate each plan to its executor

Hand each routed plan to its executor with three things: the branch, named for the plan's issue; the plan; and its acceptance criteria. The executor writes the plan test-first on that branch, pushes it, and hands back the branch with its red and green runs; it opens no pull request and runs no review. An executor that finds work beyond its boundary (a persistence change under a service plan, a screen with no approved wireframe) stops and names the owner, and that work becomes its own plan below. Work that is not a layer of a frontend, backend or data build — a function, a script, a library, a CLI, a bug fix in one language — goes to `ahrena-engineering-backend:apollo` instead, as standalone work on a branch for the issue. The orchestrator decides which executor gets the plan and in what order the plans go; it does not reach into a plan and write its code.

## 7. Open each pull request and review it once, after its checks

The orchestrator opens each plan's pull request from the branch the executor pushed, closing the plan's issue. The reviewer then reviews it, once, at its end: every lens the change calls for, the security lens among them, over the head, once every check on that head has finished green. A red head goes back to the executor without a review, and a pending one waits for its checks; an executor's local run does not stand in for them. Where the repository's CI runs the reviewer after its deterministic checks, that run is the review and the orchestrator reads its verdict instead of calling the reviewer itself, so one head never gets two reviews. A head that carries the reviewer's verdict is not sent again, and neither is a sync or rebase that brings no new code. A decider beside the verdict that failed, timed out or ran out of quota is recorded with the verdict, never answered with another review; a second review is a person's call on a change the decider read as high or critical risk. What goes back to an executor from a review is its blocking findings only; the rest goes to the person, or after the merge to a follow-up issue, and starts no round. A later commit on the same pull request, a fix the reviewer's fixer pushed or the executor's answer to a failed check, is reviewed once, and the re-review is briefed with the last approved head so the reviewer can read only what changed since. A round is a request for changes: an approval spends none and ends the run, and a commit after an approval gets a delta review that spends none unless it requests changes. One fix round is the budget: the reviewer's fixer answers the first request for changes, and two requests for changes in a row on one branch is the cap, not the target; a plan refused twice in a row is a plan whose slicing or routing is wrong, and that is an escalation with the open findings — step 9 — not a second fix round and never a request to reset the count.

## 8. Stack the plans and land them in order

Stack and land the plans through [`ahrena-contributing:skills/stacking-pull-requests/SKILL.md`](../../../../contributing/skills/stacking-pull-requests/SKILL.md): each plan based on the one below, each closing its own issue, landing from the lowest up, each merge on the head the reviewer approved with every check on it passed. A plan reviewed and landed apart is a plan that can be reasoned about apart, and the stack is what keeps the order the slicing recorded.

## 9. Escalate when the review loop is exhausted or a route is undecided

Escalate to a human, rather than pressing on, in two cases: a plan refused by two requests for changes in a row, and a concern the route table could not place, recorded as `undecided: <candidates>` with the candidate you recommend. Escalation is the honest end of an exhausted loop or an unplaceable concern, and a human's escalation decision is final — do not re-open the loop or re-run the routing to get past it.

## When this skill does not apply

**Writing the code of a trivial request.** Step 1 hands the one file to Apollo in place; Apollo writes it, and nothing after step 1 runs.

**Building a plan's code.** This procedure slices and sequences plans; how a plan is built — its own internal layers, its tests, its language discipline — is the executor's skill, invoked by the agent this procedure delegates to.

**Reviewing or fixing a plan.** The review verdict and the applied fix are the reviewer's and the fixer's. This procedure briefs the review and reads its outcome; it does not pass the verdict or write the fix.

<!--
Directory layout:

skills/orchestrating-development/
└── SKILL.md

Flat. One level under skills/. A nested skill is invisible to DeepSeek.
-->
