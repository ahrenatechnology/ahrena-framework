# ADR-022: A round is Themis and Athena in round mode, and Hermes retires

- **Status:** accepted
- **Date:** 2026-12-08
- **Issue:** #398

## Context

The round method (#225) gave a work window two coordinators of its own, above
Athena: Themis, the PM of the round, and Hermes, the Tech Lead of the round.
Hermes started one child session per approved issue, each taking Athena's role,
unblocked them, watched trunk and infrastructure, and landed what Argos approved
on green checks after the PM's acceptance. It was opened with `/round-tl`, had
its own agent and design doc in `ahrena-engineering-delivery`, and is the
`hermes` that `ADR-020` names as the role `/round-tl` takes.

Hermes overlapped Athena. Both dispatched build work, both acted on Argos's
verdicts, and both landed approved pull requests under `gates.md` condition 3;
what Hermes added was holding more than one issue at a time and watching what
those issues share. In practice the repository's owner ran Athena as a
long-lived tech lead in one session, so a third coordinator added a session, a
command and a set of rules without adding a responsibility nobody else held.
The overlap also showed in the rules: `round-roles.md` needed a condition 8,
"lean mode", to say when the round's Tech Lead existed at all, and every
artifact that touched the round carried two branches, one with a Tech Lead and
one without.

## Decision

Running a round's technical side is a mode of Athena. Athena keeps issue mode
as it was, and gains round mode: given the round's approved activities from
Themis, she starts one child session per approved issue, each running Athena in
issue mode, and none for an activity the person did not approve; she unblocks
them, watches trunk and infrastructure, and lands a pull request only when
Argos approved its current head, every check on that head passed and Themis
accepted the activity. Round mode reuses `dispatching-sessions` and
`renewing-a-coordinator`. Its children are sessions, not subagents, so Athena's
limit of never calling another `athena` through the Agent tool stands in both
modes.

Themis stays the PM of the round, unchanged in role. A round is always Themis
plus Athena in round mode, with one issue or many, and lean mode is gone:
`round-roles.md` names Athena in round mode as the round's Tech Lead and drops
its condition 8, and `gates.md` condition 3 names her as the lander in a round.
On a platform with no session tools, round mode runs the approved issues itself,
one at a time, each through issue mode.

Hermes is retired: its agent and design doc are deleted. `/round-tl` stays as
the command that opens Athena in round mode, so the round keeps one command per
coordinator.

This supersedes the part of the round design that introduced Hermes, which has
no record of its own, and the naming in `ADR-020` of `hermes` as the role
`/round-tl` takes; the rest of `ADR-020` stands. `ADR-020` is not edited and
keeps its status, because `decision-records.md` condition 6 supersedes a record
whole, and the session binding it decided is unchanged.

## Consequences

A round is two sessions, the PM's and the Tech Lead's, whatever its size, and
the artifacts that describe it lose their lean-mode branch. The delivery plugin
loses an agent and a design doc; the procedure that was Hermes's now sits in
Athena's definition, steps 14 to 23, and its rationale in `athena-design.md`.

Athena's definition grows. Every session that loads her reads the round-mode
steps, and her `tools` gain the session tools and `Write`, which issue mode does
not use. On the command route `tools` is not applied, so this changes nothing
there; under `--agent` an issue-mode session holds tools it has no step for.

Athena now runs skills of `ahrena-engineering-delivery`, which already depends
on `ahrena-engineering-development`. She lists those skills in `skills` and not
in `references`, because the plugin graph must stay acyclic, so round mode
needs the delivery plugin installed and the gate does not record that edge.

## Alternatives considered

- **Keep Hermes, and give lean mode to one-issue rounds.** Rejected: it is the
  state that produced the overlap, with two agents dispatching, reading Argos
  and landing, and a rule condition whose only job is to say when one of them
  exists.
- **Fold the round's Tech Lead into Themis.** Rejected: Themis owns priority,
  the person's ok and acceptance, and `round-roles.md` keeps the PM from
  merging. The PM that accepts a result would also land it, which removes the
  separation the acceptance exists for.
- **Remove `/round-tl` and open round mode through `/issue-tl` with a Round
  issue.** Rejected: it changes the issue-mode command for every caller, and the
  renewal path, the Round issue's session titles and `ADR-020` all already name
  `/round-tl`. Keeping it as the round-mode entry is the smaller change.
- **A separate round agent in `ahrena-engineering-development` that wraps
  Athena.** Rejected: it is Hermes moved to another plugin, with the same
  overlap.
