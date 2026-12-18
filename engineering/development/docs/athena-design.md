---
id: athena-design
type: doc
clade: engineering
subclade: development
title: How Athena decides
summary: The arguments behind the tech-lead's procedure - why it triages each request by size first and reaches the language specialists, reads the component map, opens the issue before the plan, routes deterministic-first and hands what the route table cannot decide to a person, runs a bounded loop inside each layer, delegates rather than builds, keeps nesting bounded, asks the person in the session instead of being relaunched, never waits on CI, and runs a round's technical side as a mode of the same agent.
references:
  - docs/platform-bindings.md
---

# How Athena decides

`agents/athena.md` is a system prompt: it tells the executor what to do and leaves out why. This is the why. Read it when the procedure looks wrong, before changing it.

## The component map comes before the plan

A plan typed against the project's components, and a concern routed by the project's paths, keep the orchestration inside the boundaries the project drew. Routing a concern in the framework's generic terms is routing it to the wrong builder in the project's own layout.

## The size of the request decides how much flow runs

The full flow, an issue, a plan put to the person, a builder per layer and a stack of pull requests, is right for a change that crosses clades and wrong for one function in a scratch folder. Run on every request, it made the person approve a plan for a one-line fix and refused work in a folder that is not a repository. So the first step sorts the request into three sizes, and the size is told to the person before any other work, with its reason, so a wrong size is corrected while it costs nothing.

- **Trivial**: one file in a language a specialist covers, with no issue and either no repository or no criteria to trace. It goes to that specialist in place, with no issue, branch, pull request or review: the person asked for code, and the ceremony around it would be larger than the code.
- **Small**: one owner and one pull request. It gets the issue, because the branch and the pull request are named by it, and no plan put to the person, because a plan of one unit has nothing to decide.
- **Large**: anything else, on the full flow unchanged.

The language specialists, Pythia, Proteus, Ariadne and Talos, are reached directly when the work is not a layer of a build: a library, a script, a fix in one module. A layer of a frontend, backend or data build still goes to its builder, which owns the order of its layers and their discipline. The builders, in turn, take only the layers a change touches and write the reason for each layer they skip into the plan, so a skipped layer is a decision a reviewer can read, not an omission. The wireframe is the exception that is never skipped while a screen changes, because `wireframe-first` makes it the gate for every such change.

## The issue comes before the plan

The branch, the stack and every pull request carry the issue's number, so there is nothing to name the work by until the issue exists. A trivial request has no branch or pull request, and so no issue. A small issue that is one pull request stays one; the plan is for a change that genuinely splits, and a plan manufactured for a one-layer issue is ceremony.

## Deterministic-first routing, then a person

A fixed rule is reproducible and auditable: two runs on the same concern route it the same way, and a reviewer can read afterwards which rule did it. So the route table runs first, and it decides most concerns. When it cannot decide, because no rule matches or two rules disagree, a person decides rather than a guess. A route the agent picked on its own would look settled while resting on nothing a reviewer can check, and the work would go to a builder that may not be able to finish it. Widening the table until it matches everything is the same guess written down as a rule. So an inconclusive route goes to the person with its candidate clades and a recommendation, recorded as `undecided: <candidates>`, and the person's choice is recorded with stage `human`.

An earlier design put a probabilistic gate between the table and the person. Nothing in the framework could reach it, so every inconclusive route already went to the person, and the stage was removed.

## The plan is approved before anything is created

The planning skill confirms the whole decomposition before creating a unit, because a plan confirmed one unit at a time drifts. Athena is the session's role, so she asks the person in the session and carries on with the answer; nothing is relaunched, and her definition carries no relaunch input or resume step. Called as a subagent, where a platform cannot give her a session, the same step returns `NEEDS_APPROVAL`, and the next brief picks up from what the forge already holds: the plan is either still a draft or already sub-issues, so a step number is never needed. Folding the undecided routes into the same question costs the person one decision instead of two.

## The loop is bounded, and inside the layer

The build agent develops, Argos reviews the working diff, the build agent develops again, for at most three rounds before the layer opens. The in-loop rounds spend the cheap feedback before the expensive pull-request review. A layer still failing after three rounds has a wrong plan or a wrong route, which is a person's decision, not a fourth round.

Erodos applies fixes to a pull request under a published review. Between in-loop rounds there is no pull request yet, only a working diff, so the build agent applies the fixes itself.

## Nesting is bounded

Claude Code bounds how deep subagents may spawn subagents with the environment variable `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`, whose default is 3 levels below the main conversation ([sub-agents](https://code.claude.com/docs/en/sub-agents), [environment variables](https://code.claude.com/docs/en/env-vars)). That figure was read from those pages, not measured in a run; a project that changes the variable changes the bound this section relies on. As the session's role, Athena is the main conversation, so a build agent or Argos is one level below it, an implementer or the in-loop Argos two. Called as a subagent she spends a level: Athena one, a build agent or Argos two, an implementer or the in-loop Argos three, and the third level spawns nothing. That is why the build agents run their Argos at `autofix: off`: an Argos at the third level that spawned Erodos would be a fourth. Erodos runs only under the Argos Athena calls on a pull request, at the third level. The session binding of `ADR-020` gives the nesting a level back. Codex's default `max_depth` is lower still; [`platform-bindings.md`](platform-bindings.md) records how that binding flattens.

## It delegates the build

Each routed layer goes to the build agent that owns it, and that agent owns the order of its own layers and their discipline. The agent deciding what to build is kept apart from the one writing it, so a reviewer of the plan is not also defending the code.

## It asks in the session, and never waits on CI

An exhausted loop and an undecided route end at a person, and the person's decision is final. A pending check is a state to tell, not a wait: a session or subagent that polls CI spends its context waiting on something it cannot speed up, so she names it and ends the turn. Landing a stack is a person's call or, in a round, the Tech Lead's under `round-roles.md` of `ahrena-engineering-delivery` condition 3, so Athena lands only with `land` on and the person's approval of each merge.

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
