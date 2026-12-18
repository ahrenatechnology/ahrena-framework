# ADR-023: Comments carry no issue numbers

- **Status:** accepted
- **Date:** 2026-12-18
- **Issue:** #422
- **Supersedes:** ADR-019

## Context

`ADR-019` took the comment-pointer condition to five languages and kept what it
asked of a comment: point at an `ADR-N` or an issue `#N`, or be removed. The
argument was that prose decays against the code beside it while a pointer to a
versioned decision or a forge-owned issue does not. `engineering/quality/rules/linting.md`
LNT-2 asked for the same `#N` beside a lint suppression.

The ahrena-code repository's lint, `t3code/no-low-value-comments`, decides the
opposite. It rejects a bare issue number in a comment ("Drop the PR or issue
number; git history records it. Keep the reason.") and allows a short comment
that explains a constraint in words. An agent working there met two gates that
could not both pass: the framework's hook removed the comment the lint asked
for, and the lint rejected the number the hook asked for. The `.ahrena-opt-out`
file let that repository switch the framework's condition off, which hid the
conflict there and left the guidance wrong everywhere else.

What changed since `ADR-019` is the owner's call on where a reference belongs:
in the commit message, the pull-request body and the issue, never in a code
comment. `git blame` already leads from a line to its commit, pull request and
issue, so a number in the comment repeats history, and a reader who follows it
may find no reason at the other end.

## Decision

A comment a change adds or edits carries no unquoted issue reference `#N`. It
explains why in words; it may name an `ADR-N`, because a decision record lives
in the repository and is not history the commit already carries. A comment
carrying a debt marker keeps its issue: `debt-markers.md` condition 1 still
requires `TODO(#N)` in Python, and the lint still requires a link for a marker.
A qualified `owner/repo#N`, which names another project's tracker, is not a bare
reference, as in the lint.

`engineering/fundamentals/hooks/check-comments.py` decides the reversed
condition in the same five languages, through the same readers and with the
same Python delegations `ADR-019` set. Everything else `ADR-019` decided stands:
the five-language reach, the conservative readers, and the delegation to
clean-code and debt-markers in Python alone. What this record replaces is the
pointer set and the removal fix. The condition is report-only: `--fix` changes
no file, because stripping a number leaves a broken sentence and removing the
comment deletes the reason. The rule id `comment-pointers`, its file names, the
review route and the opt-out keep their names, so consumers keep working.

LNT-2 asks for the same thing beside a suppression: a reason in words, in the
directive's own reason field or on the line above, or an `ADR-N`; an issue
number is not a reason.

## Consequences

The framework and the ahrena-code lint now agree, so a repository can run both
and the opt-out is no longer needed to make them coexist. A reader of a comment
gets the reason where the code is.

The detector loses its fix. A finding now needs the author to write the words,
and a pre-commit hook that passed `--fix` stops the commit instead of cleaning
it. That is slower than a deletion, and it is the only edit that keeps the
reason.

Outside Python, a bare `// TODO` with no issue was reported here as pointerless
prose and no longer is, because `debt-markers.md` is Python-only. The lint
covers it in TypeScript; elsewhere a reviewer does.

Prose that decays is no longer caught mechanically anywhere. The argument
`ADR-019` inherited, that a comment explaining code rots, is left to review and
to `comment-ratio.md`, which bounds how much of a change is comment.

## Alternatives considered

- **Keep the pointer requirement and rely on the opt-out.** Rejected. It keeps
  the guidance wrong in every repository that has not opted out, and it makes
  every consumer with a comment lint choose which gate to switch off.
- **Allow both, a pointer or plain prose, and report neither.** Rejected. The
  lint rejects the number, so allowing it leaves an agent writing comments the
  lint fails; the conflict is in what the number is for, not in how strict the
  gate is.
- **Strip the number under `--fix`.** Rejected. Removing `#172` from "see #172
  for the rationale" leaves a sentence with a hole, and the hook cannot write
  the reason that was missing.
- **Drop `ADR-N` too.** Rejected. A decision record is in the repository and
  names a decision the commit does not explain; the lint does not reject it,
  and several rules here use it as their recorded exemption.
