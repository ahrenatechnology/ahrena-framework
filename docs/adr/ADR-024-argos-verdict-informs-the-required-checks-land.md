# ADR-024: Argos's verdict informs, and the required checks land the change

- **Status:** accepted
- **Date:** 2026-12-27
- **Issue:** #468
- **Supersedes:** ADR-013

## Context

`ADR-013` made a clean review the thing that lands a change. Its verdict row
read: at least one blocking finding is a request for changes; a question or an
unchecked condition, with no blocking finding, is a comment; deferrable
findings alone, or none, is an approval. After an approval Argos asked the
forge to squash-merge the commit it reviewed. Argos also sets its verdict as
the `argos/verdict` commit status, so a `comment` stopped the merge as surely
as a request for changes did.

Two things have moved since.

The first is the verdict row. Pull requests with zero blocking findings
stopped at `comment` because an item could not be verified in the change at
all: #456, #457 and ahrenatechnology/ahrena-code#792. Each needed a person to
accept the item by hand and to reset the review round budget. #462, landed by
#465, changed the row: an unchecked condition that names its owner is
deferred and no longer holds the approval.

The second is what the verdict is for. Even with the row fixed, a lock on the
reviewer's verdict stops the pipeline whenever the reviewer cannot finish: a
question, a run that errors, a round the budget refuses. The pipeline exists
to reach staging, and a pull request waiting on a verdict status is the
pipeline stopped. The repositories already hold the checks that decide whether
a change is deployable: the artifact gate on this repository, and `Check` and
`Provider parity` on ahrena-code, required by each one's ruleset.

## Decision

**Argos's verdict is informational.** The review still runs on every pull
request, and its findings inform the author. `argos/verdict` is not a merge
lock: no ruleset requires it and no landing step waits for it. Fernando
decided this on 2026-12-27.

**The repository's required checks decide the merge.** A change lands when
every check its ruleset requires has passed on the commit being merged: the
artifact gate here, `Check` and `Provider parity` on ahrena-code. It lands by
squash, through the forge's own merge, and nothing bypasses a ruleset.

**A real blocking defect is still fixed.** A blocking finding is a numbered
condition violated on a line the change touched, and the author fixes it, or
answers it, before landing. That obligation is the author's, not a status the
forge enforces.

**The verdict row is #462's.** At least one blocking finding is a request for
changes. An approval is published when there is no blocking finding and every
unchecked condition names an open owner issue under the target's owner, which
the reviewer read and which names the item, or a named later event the review
cannot run, such as a release. A question is never deferred: with no blocking
finding, a question, or an unchecked condition with no owner, is a comment.

What `ADR-013` decided and this record does not change stands: gate 1, scope,
is a person's; gate 2, quality, is the checks with CI as its trace; and a
person still lands a pull request that touches a decision record, a layer of a
stack, a draft, and a pull request whose head is an external fork.

One edge is open. `ADR-013` had Argos issue the merge after its approval. Which
agent issues it now, once the required checks pass, is set by the agents,
skills and docs that still state Argos's approve as a landing condition. This
record does not change them; their update is the follow-up listed in the pull
request of #468.

## Consequences

A pull request with zero blocking findings no longer waits for a person to
accept an unverifiable item, and a reviewer that cannot finish no longer stops
the pipeline. The review rounds spent resetting a budget for a status nobody
needed are not spent.

The cost is that a reviewer's objection no longer holds the merge by itself.
A blocking finding the author ignores, or a question nobody answers, can land
if the required checks pass. What catches it is the author's loop, CI on the
pull request and on trunk, and the revert. A repository that cannot afford
that adds the check it needs to its ruleset, and the forge then holds the
merge on that check.

The required checks now carry the whole weight of "deployable". A condition
that matters and is not in a required check is enforced by nothing at land
time, so a gap in the gate is a gap in landing, not only in review.

The verdict keeps its value as a record: one comment per commit, with what it
covered, what it deferred and to whom. #463, in pull request #467, carries a
verdict across a sync that changes only the base, which saves a review run
that, with the verdict informational, would buy nothing.

## Alternatives considered

- **Keep `ADR-013` with #462's row.** The deferral narrows the stall to
  questions and reviews that cannot finish. Rejected by Fernando: each of
  those still stops the pipeline on a status, and the cost is paid on the
  pull requests the review found nothing blocking in.
- **Require `argos/verdict` in the ruleset.** It makes the lock a forge rule
  rather than a landing step. Rejected because it is the same lock, made
  harder to route around when the reviewer is wrong or absent.
- **Stop running the review.** Rejected because its findings are still the
  author's best reading of the change, and a real blocking defect is still
  fixed before landing.
- **Let only a request for changes hold the merge.** Rejected because it keeps
  a status lock for the one row that most needs a person's judgment, and the
  author already owes the fix without it.
