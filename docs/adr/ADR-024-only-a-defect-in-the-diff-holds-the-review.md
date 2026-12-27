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
issue for any of them. This amends the verdict paragraph of `ADR-013`, whose
landing decision and whose merge gate stand unchanged: Argos is still the merge
gate, through a required `argos/verdict`.

The review runs once per head, after every check on it has finished green. A
red or pending check makes the head not ready, with no round spent, and a
caller's local gate does not stand in for a check the forge is still running.
A head that carries a verdict, or a base-only update of one, is not reviewed
again. Where the repository's CI runs Argos, that run is the review, and Athena
reads its verdict instead of calling Argos herself, on the small path as on the
large.

What a script decides is not a finding: the title, the commit messages, the
criteria format, lint, types, tests and every detector. Comments are among them:
`check-comments.py` and `check-comment-ratio.py` run before each commit, through
the builders' pre-commit hook in `ahrena-engineering-fundamentals`, and again in
CI, and the review reads no comment.

## Consequences

`argos/verdict` can become a required check without forcing a person to reset
the round count to get past a condition nobody could check.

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
