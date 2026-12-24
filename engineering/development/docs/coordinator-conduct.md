---
id: coordinator-conduct
type: doc
clade: engineering
subclade: development
title: Why a coordinator delegates its commits, briefs its re-reviews and stays quiet
summary: The waste in observed delivery sessions behind the coordinator rule - a release cut by hand, a re-review that read the whole pull request again, and a coordinator answering every notice - and why each condition closes one of them.
references:
  - rules/coordinator-conduct.md
---

# Why a coordinator delegates its commits, briefs its re-reviews and stays quiet

This is the companion of [`rules/coordinator-conduct.md`](../rules/coordinator-conduct.md). The rule states three conditions on the agents that coordinate a delivery, Athena in either mode and the round's PM, Themis. This doc says what was observed before each one, and what each costs and saves.

## A coordinator is not a writer

A review of recent delivery sessions found a coordinator cutting a release by hand. It closed a release pull request over its branch name, reopened one on the same commit, which inherited the red checks, and then made an unsigned commit through the forge's API, which failed the signature check. Three loops went on a mechanical step that a pipeline or an executor does in one, under rules the coordinator had not loaded: the repository's branch names, signed commits, a fresh commit in place of a red one.

The fix is not a better-informed coordinator. A coordinator holds the whole delivery in its context, which is why it is the most expensive session on the machine and the worst place to learn a repository's release conventions. Every commit, branch, tag and release is the work of the agent or workflow that owns it: an executor writes the plan's commits on its branch, Erodos writes a review's fixes, and the repository's release workflow, or the agent that owns pipelines, cuts a release. The coordinator opens the issues and the pull requests, writes the comments, and asks the forge to merge.

Restacking a layer after the one below lands is not authorship. It moves commits an executor already wrote onto a new base, as `stacking-pull-requests` describes, and adds no line.

## A re-review is briefed with the head it starts from

Argos re-read the whole pull request on every round, and a coordinator re-reviewed a head an earlier review had already approved over the same base. Each such run cost a full review and could only repeat the earlier verdict, and the round budget counted it, so work that was already approved was later refused for running out of rounds.

Argos can review only what changed since a head it approved, but only if it knows which head. It can find its own last marker on the pull request, and a coordinator that knows the head an approval was given on, from its own records, gives Argos the same fact without a search. Naming that head in the brief is what turns the re-review into a delta review whenever the history allows one. Argos still falls back to a full review after a rebase, a force-push or a merge from the base, when the commits since that head are not only the author's.

## A message is a state change

Coordinators answered every pull-request and check notice, including the ones that changed nothing: a check started, a comment that asked nothing, an event the coordinator already knew. Each reply cost the reader's attention, and for the PM the reader is the person. Each one also re-read a coordinator's context, the largest in the session.

So a coordinator writes only when an activity changes state: it went green, it is at risk, it is blocked, it is done or landed, or it needs the person. Progress inside a state is recorded where the work lives (the pull request, the issue), not sent.

## Where this stops

This doc explains the rule. It does not cover how a release is cut, which belongs to the repository's release workflow and the agent that owns its pipelines, or how Argos decides between a delta and a full review, which is in `ahrena-engineering-code-review`'s `argos-design.md`.
