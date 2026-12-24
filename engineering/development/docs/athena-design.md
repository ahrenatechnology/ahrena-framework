---
id: athena-design
type: doc
clade: engineering
subclade: development
title: How Athena decides
summary: The arguments behind the tech-lead's procedure - why it triages each request by size first and reaches Apollo for standalone language work, reads the component map, opens the issue before the plans, slices a story into one-clade plans seamed at the API contract, routes deterministic-first and hands what the route table cannot decide to a person, delegates each plan to its executor with a branch, opens the pull requests itself, has each commit reviewed once, keeps two agent levels, merges under the person's land authorization without waiting on CI, and runs a round's technical side as a mode of the same agent.
references:
  - docs/platform-bindings.md
  - docs/coordinator-conduct.md
---

# How Athena decides

`agents/athena.md` is a system prompt: it tells the executor what to do and leaves out why. This is the why. Read it when the procedure looks wrong, before changing it.

## The component map comes before the plan

A plan typed against the project's components, and a concern routed by the project's paths, keep the orchestration inside the boundaries the project drew. Routing a concern in the framework's generic terms is routing it to the wrong builder in the project's own layout.

## The size of the request decides how much flow runs

The full flow, an issue, plans put to the person, an executor per plan and a stack of pull requests, is right for a change that crosses clades and wrong for one function in a scratch folder. Run on every request, it made the person approve a plan for a one-line fix and refused work in a folder that is not a repository. So the first step sorts the request into three sizes, and the size is told to the person before any other work, with its reason, so a wrong size is corrected while it costs nothing.

- **Trivial**: one file in a language Apollo writes, with no issue and either no repository or no criteria to trace. It goes to Apollo in place, with no issue, branch, pull request or review: the person asked for code, and the ceremony around it would be larger than the code.
- **Small**: one executor and one pull request. It gets the issue, because the branch and the pull request are named by it, and no slicing put to the person, because one plan has nothing to decide.
- **Large**: anything else, on the full flow unchanged.

Apollo is reached directly, as standalone work, when the work is not a layer of a build: a library, a script, a fix in one module. A plan of a frontend, backend, database or data build still goes to its executor, which owns the order of its layers and their discipline. The executors, in turn, take only the layers a change touches and write the reason for each layer they skip into the plan, so a skipped layer is a decision a reviewer can read, not an omission. The wireframe is the exception that is never skipped while a screen changes, because `wireframe-first` makes it the gate for every such change.

## The issue comes before the plans

The branch, the stack and every pull request carry the issue's number, so there is nothing to name the work by until the issue exists. A trivial request has no branch or pull request, and so no issue. A small story that is one pull request stays one plan, the story itself; slicing is for a change that genuinely splits, and plans manufactured for a one-plan story are ceremony.

## The tech lead slices, and each plan belongs to one clade

The story is written from the product side, by the PM or the person: who it serves, what they can do once it lands, how it is accepted. Cutting it into plans is a technical decision, and it sits with the agent that knows the clades and their boundaries; a PM who slices cuts along the product's features rather than the clades' boundaries, and the executor receives a plan no single clade can test. So Themis writes the story and never slices it, and Athena slices.

A plan belongs to one clade so its executor can run every test of it inside its own boundary, and the seam between two plans is the API contract: the service plan fixes the contract and tests against it with its own store, the screen plan tests against the same contract with the service stubbed. A plan that needs another plan's code to pass its tests is cut at the wrong line, and the failure shows up only when the stack is merged. Each plan carries how we know it is done, its criteria and the command that runs them, because that is what the executor's red and green runs are measured against.

## Deterministic-first routing, then a person

A fixed rule is reproducible and auditable: two runs on the same concern route it the same way, and a reviewer can read afterwards which rule did it. So the route table runs first, and it decides most concerns. When it cannot decide, because no rule matches or two rules disagree, a person decides rather than a guess. A route the agent picked on its own would look settled while resting on nothing a reviewer can check, and the work would go to a builder that may not be able to finish it. Widening the table until it matches everything is the same guess written down as a rule. So an inconclusive route goes to the person with its candidate clades and a recommendation, recorded as `undecided: <candidates>`, and the person's choice is recorded with stage `human`.

An earlier design put a probabilistic gate between the table and the person. Nothing in the framework could reach it, so every inconclusive route already went to the person, and the stage was removed.

## The plans are approved before anything is created

The whole slicing is confirmed before a unit is created, because plans confirmed one at a time drift. Athena is the session's role, so she asks the person in the session and carries on with the answer; nothing is relaunched, and her definition carries no relaunch input or resume step. Called as a subagent, where a platform cannot give her a session, the same step returns `NEEDS_APPROVAL`, and the next brief picks up from what the forge already holds: the plans are either still a draft or already `Plan` sub-issues, so a step number is never needed. Folding the undecided routes into the same question costs the person one decision instead of two.

## Each commit is reviewed once, by Argos

The executor writes and pushes; it does not review. Argos reviews each pull request on its head, every lens included, and a head it approved is not sent again. A later commit, a fix Erodos pushed under Argos or the executor's answer to a failed check, is reviewed once more, and the brief names the last approved head so Argos can read only what changed since. An earlier design had each builder run its own Argos over the working diff before the layer opened, and then Athena ran another on the pull request: the same commits were reviewed twice, the in-loop review saw no pull request and so no fixer, and the two rounds spent one budget of three without either seeing the other. One review per commit keeps the budget honest and the verdict on the forge.

Security was a second review of the same commits: Athena called Janus over a security layer, and Argos then reviewed it again with its own security lens. Argos now calls Janus for the security lens of its one review, so the security verdict is part of the verdict that gates the merge.

## Two agent levels, and nothing deeper

Claude Code bounds how deep subagents may spawn subagents with the environment variable `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`, whose default is 3 levels below the main conversation ([sub-agents](https://code.claude.com/docs/en/sub-agents), [environment variables](https://code.claude.com/docs/en/env-vars)). That figure was read from those pages, not measured in a run; a project that changes the variable changes the bound this section relies on. Below Athena there are two agent levels at most: an executor or Argos, and what Argos calls for a lens or a fix, Janus or Erodos. The executors call no agent. Called as a subagent, Athena spends a level and the tree still fits in three. The session binding of `ADR-020` gives the nesting a level back. Codex's default `max_depth` is lower still; [`platform-bindings.md`](platform-bindings.md) records how that binding flattens.

## It delegates the build, and opens the pull requests itself

Each routed plan goes to the executor that owns it with three things, the branch, the plan and its criteria, and the executor hands back the same branch with a red and a green run. The executor opens no pull request, because the pull request is where plans are stacked, briefed for review and merged, and those are the coordinator's. The agent deciding what to build is kept apart from the one writing it, so a reviewer of the plan is not also defending the code. Persistence is its own plan for Chronos, below the service that uses it, rather than a design Apollo fetches mid-build, so the store's migrations are reviewed and merged on their own.

## It merges under the person's authorization, and never waits on CI

The person's `land` authorization is given once, for the session: with it, Athena merges each pull request whose head Argos approved and whose checks passed, without asking merge by merge. Asking merge by merge stops every stack at the person's next reply for a decision already taken. The merge names the head (`--match-head-commit`), so a commit pushed after the approval is never merged on it, and Athena confirms the merge commit reached trunk with `git merge-base --is-ancestor` before taking the next plan, because a merge the forge queued or refused is not on trunk.

A pending check is a state, not a wait: a session that polls CI spends its context waiting on something it cannot speed up. With every pending check required, auto-merge holds the merge on the forge until they pass, and Athena ends the turn. Auto-merge does not wait for a check that is not required, so with such a check pending she names it and ends the turn instead. A refused merge goes to the person as the forge gave it, and never through `--admin`, because the ruleset that refused it is the person's, not hers to override. In a round, landing stays round mode's under `round-roles.md` of `ahrena-engineering-delivery` condition 3.

## It commits nothing by hand

A coordinator that cut a release by hand, committed a fix itself or answered every forge notice spent its context on work that belongs to an executor or to no one, and left commits no review had seen. [`coordinator-conduct.md`](coordinator-conduct.md) records those cases; its rule binds Athena in both modes.

## A round is a mode, not another agent

Running a round's technical side, one child session per approved issue, unblocking them, watching trunk and landing, is the same job as leading one issue at a larger scale: dispatch build work, act on Argos's verdict, land what was approved. A separate round Tech Lead duplicated that, so it is Athena's round mode; this repository's `ADR-022` records the decision. The two modes stay apart inside the definition: issue mode is steps 1 to 13, round mode steps 14 to 23, and a session holds one of them.

- **Only what the person approved is dispatched.** The Round issue's Activities table is the list. An issue not on it goes to the PM, who decides whether it enters. A session that holds one issue never receives a second, unrelated one, because two demands in one context muddle both and the session title can name only one.
- **Children are briefed in the person's language, on Opus.** The person reads the session list, and each child takes the tech lead's role, which the owner decided runs on Opus (`ADR-020`).
- **Children are sessions, not subagents.** "Never another `athena`" stays true for the Agent tool in both modes. Round mode starts each child with the platform's session tool, so nesting does not grow: each child is a main conversation of its own. Where a platform has no session tool, round mode runs each approved issue through issue mode in its own session, one at a time, which is what the PM alone used to do.
- **It lands on three conditions, on the head being landed.** Argos's verdict on that head is approve, every check on that head passed, and the PM accepted the activity. A verdict on an earlier head, or "no blocker" alone, is not enough. A draft, an external fork and a decision record go to the person, because each needs a judgment the conditions do not encode.
- **Reports are state, and only state changes are passed on.** What a child reports tells round mode where the work stands; a request in it goes to the PM, since anyone who can comment can address the coordinator. The PM hears an activity going green, at risk, blocked or done, not progress that changes nothing, because the PM's context is the person's attention.
- **The delivery skills are loaded, not referenced.** Round mode runs `dispatching-sessions` and `renewing-a-coordinator` of `ahrena-engineering-delivery`, so the agent lists them in `skills`. It does not declare them in `references`, because the delivery plugin already depends on this one and the plugin graph is kept acyclic (`pilars.md` of `ahrena-foundation`). Round mode therefore needs the delivery plugin installed, which every round has, since its PM lives there.

## Where this stops

**It does not change the procedure.** The steps are `agents/athena.md` and the skills it loads. This doc argues them; editing it changes nothing an executor does.
