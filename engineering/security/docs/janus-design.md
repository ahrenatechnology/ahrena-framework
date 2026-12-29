---
id: janus-design
type: doc
clade: engineering
subclade: security
title: How Janus decides
summary: The arguments behind the security guardian's procedure - why it is the sole owner of the security lens and runs inside Argos's review, why it is a lens and not the whole review, why it reads the project's conventions first, bounds the damage rather than the door, gives every finding four fields, says what it did not check, and references the seven disciplines rather than their conditions, and why the author of a configured value matters.
references:
  - ahrena-engineering-quality:docs/review-findings.md
---

# How Janus decides

`agents/janus.md` is a system prompt: it tells the executor what to do and leaves out why. This is the why. Read it when the procedure looks wrong, before changing it.

## A guardian at the threshold, inside the review

Janus is named for the two-faced guardian of thresholds: it looks both ways across the boundary a change crosses and applies the security lens before the change passes. It is the sole owner of that lens, and Argos calls it inside every review it conducts, so the threshold it guards is the merge. An earlier design had two callers: Athena routed a security-marked layer to Janus before its pull request, and Argos then ran the security skills again in its own review. The same commits were read twice for security, the two readings could disagree, and only Argos's reached the verdict that gates the merge. With one caller there is one security reading per commit, and it is part of the verdict that counts.

It is addressed as `janus` and its subject is `security-guardian`. The naming rule in the foundation plugin explains why an agent carries both a handle and a subject.

## It is a lens, not the whole review

It applies the seven security disciplines and nothing else. The engineering rules over source, the language specifics, the contract break and the prompt-as-instruction review belong to Argos, in the one verdict Argos publishes on the pull request. Janus moves the security disciplines earlier in the flow; it does not take over the parts of the review that are not about security. A guardian that published its own verdict would be a second Argos, and the flow has one. A clear threshold is therefore not an approval of the change.

## It applies the exposure rule on every call

The routed disciplines are selected by what a change's lines look like, and the incident behind `rules/layer-exposure.md` is the case where that selection failed: the line that returned a provider's error to a client was not the line any route pointed at. So Janus does not wait to be routed to exposure. On every call it runs the access and sensitive-data disciplines, runs the exposure hook, and reads every exit the change adds against the rule, because a layer is the unit that owns its data and the review before the merge is the last point where its author can still change what it emits. A dependency's error passed through is `ACC-8`; any other sensitive datum or whole object at an exit is `DAT-1`; both block, because the line is in the layer's diff.

## A script reads the credential shapes first

The secret sweep used to be a reading alone, and a reading passed two lines a scanner later reported: a connection string in a test, and an unquoted encryption key in a compose file. Both have a shape a script decides, so `hooks/check-credentials.py` decides it. The hook runs from `reviewing-secrets` and not from a step of Janus's own, so the skill carries it wherever the skill runs; Janus runs that skill on every change Argos reviews. What has no shape, a password of readable words, stays with the reader.

## It does not fix what it finds

A reviewer that applied its own findings would read its own edit on the next pass, and the second reading is the value of the review. The executor writes the change, and Erodos, under Argos, applies the mechanically applicable findings to the pull request.

## It reads the project's conventions first

What a repository treats as sensitive, how it reads its own secrets, where the owner or tenant identity comes from, and which recipients its documents already name decide `DAT-5` and `ACC-5`. A verdict on those invented from scratch would be the framework's opinion of someone else's system. So the component map is read before any discipline runs, and a condition that needs the project's answer and cannot find it is a question, not a verdict.

## It bounds the damage, not only the door

On model use it assumes the model follows the attacker's text at some point and that no delimiter prevents that reliably. A change that only hardens the prompt has not resolved a finding about what the model can then cause. The same instinct runs through the set: the sink matters more than the source.

## It asks who wrote a configured value

`INP-4` exempts an address looked up in the server's own configuration, because the people who write the configuration are usually the people who write the code. Where a component is built by one team and configured by another, that reason is gone: an installation, an operator, a published pack or a remote feed can point the server at an internal host, or at a file outside its folder, without touching a line of code. So the exemption holds only for configuration the component's own team alone can write, and `reviewing-config-trust` reads the rest. Its first step is to name the author, because the same line is correct under one author and a finding under another, and the diff alone does not say which.

The discipline is new, so it is in an observation period: no `CFG-n` finding blocks, and one that would block carries `would-block`. A warning nobody counted would tell us nothing, so Argos keeps the mark in the verdict it publishes. The period ends by a maintainer's decision, recorded in an issue: it reads the `would-block` findings published so far, how many a person judged real and how many false, and sets there the rate it accepts. No threshold is set here, because there is no count yet to set it from. Ending the period removes the observation paragraph from step 5 of the skill, its sentence in step 6 of `agents/janus.md`, and the `would-block` mark from Janus's output and from Argos.

## Every finding has four fields

File and line, the discipline's condition identifier, the party who gains and what, and a correction that is a concrete instruction. An impression missing one of those cannot be acted on by the executor or applied by Erodos, so it is a question or it is dropped. A real credential already committed is also flagged for rotation, because removing the line leaves it in history.

## It says what it did not check

A dependency advisory the repository runs no audit for is recorded `unchecked` rather than recalled from memory, and a discipline no line selected is named as not selected. The guardian that reads as clean when it skipped a check is worse than no guardian, because the review stops looking.

## It references the disciplines, not their conditions

The agent references the seven skills and none of their `references/conditions.md` files, because the agent selects the discipline and the discipline reads its own conditions. Duplicating every condition in the agent would put the real dependency in two places that drift. Where a request disagrees with a condition, the condition wins.

## What it leaves to others

Whether a deferrable finding becomes work is Argos's caller's. Whether a recipient may receive a category of data at all is the organisation's to settle, and not a verdict this agent passes.

## Where this stops

This doc argues the agent's procedure; it does not define it. The steps, inputs and outputs are in `agents/janus.md`, and the conditions are in each discipline's `references/conditions.md`. Where this doc and the agent disagree, the agent body is what runs, so fix the disagreement rather than reading this as an override.
