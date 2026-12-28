# ADR-024: Only a defect in the diff holds the review

- **Status:** accepted
- **Date:** 2026-12-27
- **Issue:** #466

## Context

`ADR-013` made a clean review approve on the first pass and let the forge land
it. It kept three verdicts: request changes for a blocking finding, comment for
a question or an unchecked condition with no blocking finding, and approve for
the rest. Comment set `argos/verdict` to `failure`.

That third row held changes that had no defect. On #474 the review found
nothing blocking and still failed the status, on a condition nobody could check
in the review's environment. The CI reviewer in barte-ai-services opened five
follow-up issues for conditions it could not verify (backstage#2893, infra#824,
infra#825, barte-ai-platform#1262 and #1263), each on a pull request it had
approved. On barte-ai-platform#1255, four of six commits answered review remarks
about comments, variable names and type annotations. On #456, #457 and #465 the
review re-ran on heads it had judged, or re-judged what a check decides: the
pull-request title, the criteria format. Each of these spent a round of the
three a branch gets, and a round only a person can reset.

The owner decided on 2026-11-29 (barte-ai-services/.github#62, backstage#1495)
that a change gets one review, at its end, in CI, after the deterministic
checks.

## Decision

Two verdicts. A blocking finding, a file and a line the change touched with the
failure it causes, is request changes and `failure`. Everything else is approve
and `success`: questions, deferrable findings, unchecked conditions and
follow-ups are written in the body and hold nothing, and the review opens no
issue for any of them while the pull request is open. A follow-up, an item the
change leaves to other work, is filed only after the pull request has merged on
main, by the run that landed it, labelled `argos:follow-up`, and never in a
repository that lacks that label; nothing filed before then says the change
landed. What the review could not verify, a tool or a script that could not run
included, is written in the verdict as not verified and is never filed. A claim
about how a cloud service or a library behaves is a finding only with the
official documentation the review read, cited on the finding, and a source the
change already cites is read before the review contradicts it. On Barte's infra
pull requests #842 and #843 the review filed infra#849 and #850 to say only that
`check-exposure.py` could not run, filed follow-ups saying the pull request had
landed while it was still open, and raised infra#848 on a claim that
`aws:SourceArn` scopes an ECS task role per cluster, which the AWS page the
pull request cited contradicts. This amends the verdict paragraph of `ADR-013`, whose
landing decision and whose merge gate stand unchanged: Argos is still the merge
gate, through a required `argos/verdict`.

The review runs once per head, after every check on it has finished green. A
red or pending check makes the head not ready, with no round spent, and a
caller's local gate does not stand in for a check the forge is still running.
A pull request in conflict with its base is not ready either, and a mergeable
state the forge has not computed yet is read again, never taken as clean.
Fixing either is the owner's: on an Athena pull request, the layer's executor
takes the failing check or the rebase.
A head that carries a verdict, or a base-only update of one, is not reviewed
again. Where the repository's CI runs Argos, that run is the review, and Athena
reads its verdict instead of calling Argos herself, on the small path as on the
large. A decider that failed or ran out of quota beside the verdict is recorded
in it and never starts a second review; a second review is a person's call on a
change the decider read as high or critical risk. What goes back to an executor
from a review is its blocking findings only.

A round is a request for changes, and nothing else spends one. An approval
ends the run of requests for changes on the branch, so the next one is round 1
again, and a commit after an approval, a fix to a failing check included, gets
a delta review of what changed since the approved head and spends no round
unless that review requests changes. Three requests for changes in a row
escalate to a person with the findings still open; nothing in the flow waits
for a person to reset the count. On ahrena-framework#488 Argos approved
06d7dce in round 3, the next commit only made a check pass, and the pull
request waited for a reset because every review had counted.

What a script decides is not a finding: the title, the commit messages, the
criteria format, lint, types, tests and every detector the forge runs on the
changed file. Comments are among them:
`check-comments.py` and `check-comment-ratio.py` run before each commit, through
the builders' pre-commit hook in `ahrena-engineering-fundamentals`, and again in
CI, and the review reads no comment. A detector the forge does not run on a
file decides nothing there: in this repository CI runs the structure detector
over `hooks/` only and the credential and exposure detectors only through their
own suites, so their hits elsewhere are a lens's evidence and its findings.

Security is the exception to the failure scenario. A finding of the security
lens blocks on the state its rule forbids, a whole error at an exit or a live
credential, whether or not an input that exploits it exists yet, and it keeps
the severity Janus gave it. A security lens that did not run, Janus blocked,
never approves: the head is not ready and nothing is published. A security
condition the lens ran and could not check is unchecked like any other, and
holds nothing. The owner decided this on
2026-12-28, answering the question the first review of #476 after its rebase
raised: the scenario test lowered such findings to deferrable, while
`rules/layer-exposure.md` calls the state a violation whatever it holds today.

## Consequences

`argos/verdict` can become a required check without forcing a person to reset
the round count to get past a condition nobody could check, or past a commit
that only made a check pass after an approval.

An approval no longer asserts that every routed condition was decided. It
asserts that no condition the review decided is violated on a line the change
touched, and it names every condition it did not decide. A person who needs
that coverage reads it in the body; the check does not hold the merge for it.

A question the author never answers lands with the change. When its answer
shows a defect, the next review of a later head finds it as blocking, or CI on
trunk does.

A status a `comment` verdict left on an earlier head stays there; the review of
the next head replaces it.

## Alternatives considered

- **Keep comment, and map it to `success`.** Rejected: a third word that
  publishes like an approval and lands like one is an approval with a
  different name, and every reader has to learn that it is.
- **Keep comment as `failure`, and let a person accept the item by hand.**
  Rejected: that is the round reset #474 needed, on every head that carries an
  item the review cannot check.
- **Open a follow-up issue for each unverified item and approve.** Rejected:
  it moves the noise from the pull request to the tracker, and the five issues
  above are what it produces.
- **Review each commit locally as well as in CI.** Rejected by the owner's
  2026-11-29 decision: two reviews of one head spend two rounds on one state.
