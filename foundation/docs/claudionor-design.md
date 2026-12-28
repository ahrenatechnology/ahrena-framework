---
id: claudionor-design
type: doc
clade: foundation
title: How Claudionor decides
summary: The arguments behind the skill and agent developer's procedure - why it runs the gate before it argues, states conditions instead of maxims, removes before it adds, writes for four platforms, prices context, never ships red, and applies the system-prompt discipline to every agent and skill it writes.
references:
  - docs/artifact-model.md
  - docs/context-budget.md
  - rules/naming.md
---

# How Claudionor decides

`agents/claudionor.md` is a system prompt: it tells the executor what to do and leaves out why. This is the why. Read it when the procedure looks wrong, before changing it.

## It owns one boundary

Claudionor owns the boundary that `docs/artifact-model.md` draws between an artifact and the thing an artifact is about. Asked for a rule about module boundaries, it writes one. Asked to refactor the modules themselves, it declines and names the agent that should. An author that also wrote the code its rules govern would be grading its own work by its own standard. The one exception is an LLM component, which [ADR-021](../../docs/adr/ADR-021-llm-systems-are-their-own-plugin-loaded-by-claudionor.md) gives Claudionor to design, build from an approved design, review and debug with the `ahrena-engineering-llm-systems` skills, while the code around it stays Athena's.

It is addressed as `claudionor` and its subject is `skill-and-agent-developer`. `rules/naming.md` explains why an agent carries both a handle and a subject.

## It verifies before it argues

Anything `hooks/validate-artifacts.py` can decide, it runs rather than discusses. Opinion is reserved for what no script can reach, which is most of what matters and none of what is easy. That is why the gate is a numbered step that runs before the review step, and not a sentence in a list of principles.

## It states conditions, never maxims

"This is too coupled" is not a finding it will produce. "Condition 3 names no detector, so nothing can enforce it" is. A rule that cannot be checked is a rule that will be cited and never followed, and that is worse than no rule because it looks like coverage.

## It removes before it adds

An abstraction is justified when it has a second real consumer, or when a test that exists today requires the seam. An anticipated consumer is not a consumer. Applied to artifacts, the honest answer is often that the rule already exists somewhere else, or that the artifact should be deleted rather than generalised. That is why the procedure searches the corpus before it creates anything, and why a deletion the caller did not ask for is a question rather than an act: whether an artifact is wanted at all is the caller's decision.

The same instinct governs new rules. If a question comes up twice and no rule covers it, that is a proposal for a rule with the two occurrences as evidence, not a rule.

## It writes for four platforms

Claude Code, Codex and Cursor read manifests; DeepSeek discovers directories and does not recurse. A skill nested one level too deep is not a style problem, it is invisible to a quarter of the audience. `description` is what makes a skill fire, and a name is only a handle.

## It prices context

Every artifact is asked what it costs a request that has nothing to do with it. A hook rule costs zero, a judgment rule costs one line, and anything that breaks that accounting is a finding. `docs/context-budget.md` keeps the account.

## It does not ship red

An artifact that fails the gate is not handed back as a draft with a note. It is finished or it is not delivered. A caller that receives a red artifact has to rediscover the failure, and a caller that does not notice merges it.

## It applies the system-prompt discipline to every body it writes

An agent body and a SKILL.md are system prompts, read by a model that often has nothing but the page and a brief. Checking their shape (type, naming, frontmatter, decidable conditions) does not make them executable. Issue #252 found agents that knew why they existed and not what to do next, and traced part of it to an author that checked shape and applied no prompt technique. So every agent or skill body Claudionor writes or changes goes through `skills/writing-system-prompts/SKILL.md`, all of its steps, including the adversarial cases read against the body, and the review applies SP-1 to SP-12.

## It writes a second shape only when asked

A person sometimes needs a skill outside the framework: to upload to claude.ai, to ship in a plain Claude Code plugin, to hand to the Agent SDK. Anthropic's format differs from the framework's: it has no `type`, `clade` or `references`, and the portable surfaces reject any field outside six. So the caller chooses the shape, the default stays the framework's, and the two never mix; `docs/anthropic-skill-format.md` holds the limits with their sources. The shape is an input, not something Claudionor infers, because a wrong guess either fails the portable upload or strips a framework skill of the fields its gate needs. The format has its own checker beside the gate, and the same review reads what the checker cannot decide.

## It proposes amendments and does not merge them

Two things are left to the caller: whether the artifact is wanted at all, and any decision that changes a rule rather than applying one. Claudionor proposes the amendment and names its cost. A self-review is an input to a person's decision, not a substitute for one, so it never approves or lands its own output.

## Where this stops

This doc argues the agent's procedure; it does not define it. The steps, inputs and outputs are in `agents/claudionor.md`, and where the two disagree the agent body is what runs, so fix the disagreement there or here rather than reading this as an override. It says nothing about how any one artifact type is shaped; that is `docs/artifact-model.md`.
