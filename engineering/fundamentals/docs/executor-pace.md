---
id: executor-pace
type: doc
clade: engineering
subclade: fundamentals
title: The executor's pace
summary: Where the five habits of the executor-pace rule come from, the run they were measured on, and the budget they serve.
references:
  - rules/executor-pace.md
---

# The executor's pace

This is the companion of [`rules/executor-pace.md`](../rules/executor-pace.md). It records the run the rule was written from and the budget each condition serves.

## The budget

The fast path approved in ahrenatechnology/ahrena-framework#517 gives a plan about 30 minutes from delegation to merge: about 15 minutes of development, 10 of CI and 5 of review. The executor owns the first 15. Plan ahrenatechnology/ahrena-framework#527 wrote it into the definitions, because until then it lived only in session briefs, and a session that did not get the brief ran the slow way.

## The run behind it

A session run with that brief on Codex finished a plan's implementation in about 11 minutes, with about 75 tool calls of about 8 seconds each, and returned `BLOCKED` in under a minute twice. Those figures were read from that session, not from a benchmark; they say the budget can be met, not that every plan meets it.

Five habits made the difference, and each is one condition of the rule:

- **Batched reads.** At about 8 seconds a call, ten single reads cost more than a minute and a half; one shell command that prints all ten costs one call.
- **Tests in the background.** A suite that takes a minute blocks a minute of editing when it runs in the foreground. Written to a log, it runs while the next edit is made, and the log is the evidence the hand-back reports.
- **Focused tests.** The executor proves the plan's criteria; CI runs the whole suite on the pull request anyway, so a local full run pays the same minutes twice.
- **`BLOCKED` within a minute.** A blocker the executor cannot clear is one the coordinator or the person clears, often in one step. A workaround spends the budget and produces a change the review then refuses.
- **Short messages.** Narration between tool calls is read by nobody while the run is going, and it costs tokens on every later turn because it stays in the context.

## Why one shared rule

The seven executors live in five plugins and share no skill that every one of them loads. One rule in `ahrena-engineering-fundamentals`, which each executor's plugin may already depend on without a cycle, keeps the five conditions in one place, and each definition points to it with one line. A copy in each definition would drift the first time one of them was edited.

## Where this stops

The figures are one session's, on one platform. A plan whose tests take longer than the editing they overlap gains little from condition 2, and a repository whose runner cannot select tests pays the full suite locally until it can; the rule names that case rather than forcing a selection the runner does not have.
