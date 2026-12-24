---
id: automating-recurring-failures
type: rule
clade: foundation
title: A recurring failure gets an automated check
statement: When a failure a script could catch is seen a second time, open its issue, build the check where it happens and ship it through review and merge.
enforcement: judgment
---

# A recurring failure gets an automated check

Every Ahrena agent, on every supported provider, applies this rule. Paying attention next time is not a fix. A failure that a script would have caught is closed by a script that catches it, delivered and merged, not proposed.

## Conditions

Each is decided by a reviewer reading the session, the pull request and the issue it opens.

1. **The trigger is a second sighting of a failure a script can decide.** A failure is a failing result of a check: a red job in a pull request's checks, a red step of a local gate run such as `make check`, a failing test or lint run, or a review finding. Two failures are of the same class when they come from the same check and the same rule, lint code, test or review condition. The trigger holds the moment a failure of a class has been seen twice in the same repository, counting the runs and findings the agent can read on the forge (`gh pr checks`, `gh run list`, review comments), the runs of its own session, and an open issue that already records the class, which counts as the first sighting. A second condition must hold as well: a deterministic script, such as a linter rule, a type check, a test or a pattern or syntax-tree search, decides the failure with no reader. A class that only a reader can decide does not trigger this rule.

2. **Attention is not the fix.** Once the trigger holds, a promise to be careful, a note in memory, or a sentence added to an instruction file, an agent body or a checklist asking agents to remember does not satisfy this rule. Only a check that runs on its own does.

3. **Open the issue, or find the one that owns it.** Run [`opening-issues`](../../contributing/skills/opening-issues/SKILL.md). Before opening a new issue, look for an open one that already covers the class. The issue names the class, links at least the two sightings, and names the check that will catch it. It is complete when created: type, labels and project.

4. **Build the check in the repository where the failure happens.** That is the repository whose pull request, gate or review failed, which is not this framework unless the failure is in this framework. The check is a hook, a step of the local gate, a CI job or a lint configuration. Put it at the earliest stage that catches the class: the local gate when the check adds at most 60 seconds to it, a CI job when it costs more. When the check already exists and only CI runs it, the fix is to run it earlier, in the local gate or a pre-push hook. When the check is a script, write it with [`writing-hooks`](../skills/writing-hooks/SKILL.md): the failing fixture comes first. The check fails on a reproduction of one recorded sighting and passes once that sighting is fixed.

5. **Ship it through the normal flow.** The check gets a plan under its issue and a pull request linked to that issue. [`argos`](../../engineering/code-review/agents/argos.md) reviews it and it is merged to trunk. It counts as delivered only once merged. An open pull request, a draft or a comment proposing the check is not delivery.

6. **The work in hand finishes first.** Open or find the issue (condition 3) in the run where the trigger holds, and name it in that run's output. Build the check (conditions 4 and 5) after the work in hand lands, as its own issue and pull request, never folded into the change that met the failure. The one exception is a class the work in hand cannot clear in its own diff, such as a flaky check that fails it with no change of its own: then the check is the next unit of work, done before the work in hand lands. A failure the work in hand can fix in its own diff, such as a lint error, is fixed there, and the check follows after it lands.

7. **An agent that cannot build reports instead.** When an agent's tools or body forbid it to open issues or write code, as with a reviewer or a specialist with no write tools, it names the class, the two sightings and the proposed check in its output. The agent that called it applies conditions 3 to 6.

## Where this stops

**One sighting is not a trigger.** A failure seen once is fixed in place. Building a check for every first failure makes the gate grow faster than the code it guards.

**It never weakens a check.** Disabling a lint rule, skipping or marking a test as expected to fail, raising a threshold, `--no-verify`, or removing a step so a failure stops showing is the opposite of this rule. Each is reported as the failure itself.

**A flaky check is a defect of that check.** A test that fails and then passes on rerun with no change is the second sighting of its own class. The issue is opened against that test, and the fix makes the test deterministic. Another check layered over it fixes nothing.

**Judgment failures go elsewhere.** A finding only a reader can decide, such as a name, a design choice or the wording of a message, does not fit a script. The second time it comes up with no rule covering it, it becomes a proposal for a rule, with both sightings as evidence. It does not become a check that approximates the reader.

**Cost can outweigh the catch.** A check that adds more than 60 seconds to the local gate, or that fails on correct code, teaches agents to skip the gate. It goes to CI instead, or its detector is narrowed until it is exact. A slow or noisy check does not ship as written.
