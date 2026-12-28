---
id: comment-pointers
type: doc
clade: engineering
subclade: quality
title: The reason in words, and the number in history
summary: Why a comment carries its reason in words and no issue number, how the condition was reversed from asking for one, why ADR-N stays, a debt marker keeps its issue and a test keeps its traceability token, the exemption set, why --fix changes nothing, and how the hook reads five languages.
references:
  - rules/comment-pointers.md
---

# The reason in words, and the number in history

This is the companion to [`rules/comment-pointers.md`](../rules/comment-pointers.md). The rule states one condition and names what decides it; this says what the condition protects, where it came from, which comments it lets through, and what it leaves to a reviewer.

## What a comment is for

A comment is read by the next person who changes the code beside it, usually with no context but the file. What that reader needs is the constraint the code does not show: why a sum is in integer cents, why a retry budget is small, why a column stays nullable. A short sentence carries it, at the place it applies.

An issue number does not. `# see #172` sends the reader to a tracker, where the reason may be somewhere in a thread, or may never have been written down. And the route from a line to its issue already exists without the comment: `git blame` names the commit, the commit names its pull request, and the pull request names the issue it closes. The number in the comment repeats what history records, and it takes the place of the reason the reader came for. So the rule is: the reason goes in the comment, in words, and the number goes in the commit message, the pull-request body and the issue.

## How the condition was reversed

The condition began as part 3 of Barte's `check-comments.py`, generalised into this framework for Python and then for five languages (`ADR-019`). In that form it asked the opposite: a comment had to carry a pointer, an `ADR-N` or an issue `#N`, or be removed, on the argument that prose decays and a pointer to something versioned does not.

That put the framework against the ahrena-code repository's lint, `t3code/no-low-value-comments`, which rejects a bare issue number in a comment ("Drop the PR or issue number; git history records it. Keep the reason.") and allows a short comment that explains a constraint in words. An agent working there met two gates that could not both pass, and the `.ahrena-opt-out` escape hid the conflict per repository without fixing the guidance. `ADR-023` records the reversal: the condition now reports the issue number and accepts the prose. The rule id, the file names, the review route and the opt-out keep their names, so a consumer's configuration and its opt-out file keep working.

## What stays allowed, and why

**`ADR-N`.** A decision record lives in the repository, is versioned with the code and records the alternatives that were refused. Naming it beside a line that looks wrong ("`ADR-014`: the fixer is a separate agent") tells the reader that the oddity was decided, and where. That is not history the commit already carries, so the record's number may stay.

**A debt marker's issue.** `# TODO(#172): switch to the bank-specific fee table` is the one place a number belongs in a comment, because the marker is a promise and the issue is who owns it. Condition 1 of [`rules/debt-markers.md`](../rules/debt-markers.md) requires the `(#N)` in Python, and the ahrena-code lint requires a link for a `TODO`, `FIXME`, `XXX` or `HACK`. So a comment carrying a marker is never this condition's finding, in any language.

**A test's traceability token.** [`ahrena-contributing:rules/traceability.md`](../../../contributing/rules/traceability.md) asks every test to name the criterion it covers as `#<issue>/AC-<n>`, anywhere in the file. In Python, shell and SQL a test's name cannot hold `#` or `/`, so the token's natural place is a comment above the test, and before this exemption a test that met traceability failed this condition. The token is not history either: `git blame` leads from the test to the commit that added it, not to the criterion the test is meant to prove, and the traceability check reads that link from the token alone. So in a file that rule counts as a test, the same directory names and file-name shapes `check-traceability.py` reads, `#N/AC-n` passes. Outside a test file traceability says the token names nothing, so there it is an issue number like any other, and a bare `#N` beside the token in a test is still reported.

**A qualified reference.** `owner/repo#123` names another project's tracker, for instance the upstream bug a workaround exists for. That is not this repository's history, so `git log` cannot stand in for it, and the lint lets it through. The condition does the same by reading `#N` only as its own token: a `#` directly after a word character, `/`, `&`, `-` or another `#` does not open one, which also keeps an HTML entity and a URL fragment out.

**A quoted number.** A reference in backticks is prose about references, the same escape [`rules/debt-markers.md`](../rules/debt-markers.md) and the lint use.

## The exemption set

Some comments are not explanatory prose at all, and the condition does not read them.

- **A shebang** is an instruction to the loader.
- **A PEP 263 coding declaration** is read by the interpreter to decode the file.
- **A license header** (`SPDX-License-Identifier`, `Copyright`, `Licensed under`, `all rights reserved`, `(c)`) is a notice the file is required to carry.
- **A tool directive**, matched by prefix per language, is an instruction to another tool. Whether a lint suppression carries its reason is [`linting.md`](../../quality/rules/linting.md) LNT-2's question, not this one's.
- **A documentation block above an export**, in TypeScript and JavaScript, is the documented interface of what it opens, like a Python docstring, which is a string rather than a comment and out of reach for the same reason.
- **A separator** with no alphabetic word and no issue reference is visual structure. A comment holding only `#172` is not a separator; it is the finding in its plainest form.

## Why `--fix` changes nothing

The old fix removed the comment, which was coherent when the finding was the prose itself. Under the reversed condition the prose is what should stay, and neither mechanical edit keeps it: stripping the number from `# see #172 for the rationale` leaves "see for the rationale", and deleting the comment deletes the reason it gave. The words that replace the number are the author's. So `--fix` is accepted, prints that it changes no file, and reports as a plain run does, exiting non-zero on a finding. A fixer agent or a pre-commit hook that passes the flag keeps working and is told the finding is the author's to resolve.

## Five languages, delegation in Python

The hook reads Python through the standard library's tokenizer, TypeScript and JavaScript through a lexer that tracks strings, template literals and regular expressions, and shell and SQL for whole-line comments. Each reader skips a file it cannot read with certainty rather than report on a guess.

In Python the comment is shared with two other conditions: a comment that parses as code is [`rules/clean-code.md`](../rules/clean-code.md) condition 3's, and a comment carrying a `TODO`, `TBD`, `FIXME` or `XXX` is `debt-markers.md` condition 1's. Those two are Python-only, so in the other four languages nothing is delegated. One consequence is new with the reversal: outside Python, a bare `// TODO` with no issue used to be reported here as pointerless prose, and now is not. The ahrena-code lint reports it in TypeScript; in a repository without such a lint, the marker passes.

## Where this stops

**It does not judge the reason.** A comment that restates the line below it, or describes behaviour the code no longer has, passes. Those are the author's to keep or delete, with [`docs/clean-code.md`](clean-code.md) as the guide. A reviewer raises no finding on a comment: this hook and [`comment-ratio.md`](../rules/comment-ratio.md) are the whole of comment hygiene.

**It does not resolve an `ADR-N`.** `# ADR-9999` passes whether or not the record exists; checking it would mean reading the consumer's decision log, which the hook does not assume exists.

**It does not reach other prose.** A commit message, a pull-request body and an issue are where the number belongs, and nothing here reads them.
