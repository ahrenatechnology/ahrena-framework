---
id: comment-pointers
type: rule
clade: engineering
subclade: quality
title: A comment explains why in words, and carries no issue number
statement: A comment a change adds or edits says why in words, with no issue number `#N`; `ADR-N`, a debt marker's `(#N)` and a test's `#N/AC-n` are allowed.
enforcement: hook
enforced-by: hooks/check-comments.py
references:
  - docs/comment-pointers.md
---

# A comment explains why in words, and carries no issue number

A comment is read by the next person to change the code beside it, and what that person needs is the reason, written where the code is. An issue number gives them a lookup instead of a reason, and the lookup is already one command away: `git log` and `git blame` lead from the line to the commit, the commit to its pull request, and the pull request to its issue. So the number in the comment duplicates what history records, and the reason it stands in for is missing. This rule keeps the reason and drops the number. `ADR-023` records the decision and what it reversed.

One condition, decided by [`hooks/check-comments.py`](../hooks/check-comments.py), and the same one the ahrena-code lint `t3code/no-low-value-comments` decides for TypeScript ("Drop the PR or issue number; git history records it. Keep the reason."), so a repository that runs both meets one answer. [`docs/comment-pointers.md`](../docs/comment-pointers.md) carries the argument, the exemption set and what the condition leaves to the author.

The rule keeps its id, `comment-pointers`, from when it asked for the opposite, so a consumer's review route and `.ahrena-opt-out` keep working.

## The change, not the tree

The condition is prospective. It reaches a comment this change added or edited and no other, so a repository with existing issue numbers in its comments adopts it without a backlog of findings. `hooks/check-comments.py --changed <spec>` hands the spec to a pinned `git diff` and decides the condition over the lines that diff adds: `--changed --cached` is the staged diff a pre-commit hook has, and `--changed origin/main...HEAD` is a pull request's own change. This is the `--changed` machinery [`debt-markers.md`](debt-markers.md) uses, so the two scope a change the same way. An option in place of the spec (`--name-only`, `-U5`) is refused, because it would empty or widen the scope while the run still exited 0. With no `--changed`, every comment the run was handed is in scope.

## Conditions

Decided by [`hooks/check-comments.py`](../hooks/check-comments.py).

1. **A comment a change adds or edits carries no unquoted issue reference, unless it is a permitted exemption.** The condition is decided for Python (`.py`, `.pyi`), TypeScript and JavaScript (`.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`), shell (`.sh`, `.bash`) and SQL (`.sql`), each through a reader matched to its syntax. An issue reference is `#N`, with `N` a decimal number and no leading zero, standing as its own token: a `#` directly after a letter, a digit, `_`, `/`, `&`, `-` or another `#` does not open one, so `owner/repo#123`, an HTML entity such as `&#123;` and a URL fragment are not references, as in the ahrena-code lint. A reference quoted in backticks is prose about references and does not count. `ADR-N` is not an issue reference and is allowed, and a comment explaining why in plain words, with no reference, is clean. In a file [`ahrena-contributing:rules/traceability.md`](../../../contributing/rules/traceability.md) counts as a test (a `test`, `tests`, `spec`, `specs` or `__tests__` directory in its path, or a `test_x`, `test-x`, `x_test`, `x-test`, `x.test` or `x.spec` name), the traceability token `#N/AC-n` is not an issue reference, because that rule requires a test to carry it and it names the criterion the test covers, which history does not record; a bare `#N` in the same comment still is, and in any other file the token is an ordinary issue reference. A comment carrying a debt marker (`TODO`, `TBD`, `FIXME`, `XXX` or `HACK`) is not this condition's finding in any language, because the marker's issue is the one number a comment carries; in Python, condition 1 of [`debt-markers.md`](debt-markers.md) decides whether a `TODO`, `TBD`, `FIXME` or `XXX` names its issue as `(#N)`, and a comment that parses as code is delegated to condition 3 of [`clean-code.md`](clean-code.md). The exemptions are a shebang, a PEP 263 coding declaration, a license header (`SPDX-License-Identifier`, `Copyright`, `Licensed under`, `all rights reserved`, `(c)`), a separator with no alphabetic word and no issue reference, the documentation block directly above a TypeScript or JavaScript `export`, and a tool directive by prefix: the Python directives (`type:`, `noqa`, `pragma`, `pylint`, `mypy`, `ruff`, `fmt:`, `isort`, `nosec`, `pyright`, `flake8`, `yapf`, `black`, `coding`), the TypeScript and JavaScript directives (`eslint-`, `@ts-`, `prettier-ignore`, the webpack magic comments, `@__PURE__`, `@type`, `@license`, `@preserve`, and the rest), `shellcheck` for shell, and the migration-tool directives for SQL (`+goose`, `+migrate`, `migrate:`, `liquibase`, `changeset`, `sqlfluff:`, `noqa`). The condition is report-only: `--fix` changes no file. The condition is decided over the lines the run is scoped to: with `--changed <spec>` those are the lines that diff adds, and with no `--changed` they are every line of every file the run was handed.

## Where this stops

**The fix is the author's, so `--fix` changes nothing.** Removing the number alone leaves a sentence with a hole in it ("see for the rationale"), and removing the comment deletes the reason it gave. Only the author can write the words that replace the number, so `--fix` is accepted, says it changes no file, and reports as a plain run does, exiting non-zero on a finding. A pre-commit hook that passes `--fix` therefore stops the commit until the author rewrites the comment.

**Five languages, and comments only.** Python is read through the standard library's tokenizer, so a `#` inside a string is never a comment; TypeScript and JavaScript through a lexer that tracks strings, template literals and regular expressions; shell and SQL for their whole-line comments. Where a reader cannot tell a comment from the data around it, it skips the file by name rather than report on a guess. A docstring is a string literal, not a comment, and is out of reach, as is the documentation block above an export. Comments in any other language are not decided here, and no reviewer decides them in its place.

**Outside Python a bare debt marker is not reported here.** `debt-markers.md` is Python-only, and this condition no longer asks for a pointer, so a `// TODO` with no issue in TypeScript passes this hook. The ahrena-code lint reports it ("Link the issue that tracks this, or drop the marker"); in a repository without such a lint, the marker passes.

**The ahrena-code lint does not yet exempt the traceability token.** `t3code/no-low-value-comments` reads `#2868` in `// #2868/AC-2` as a bare issue number, so in a TypeScript test of a repository that runs both, the token goes in the test's name string, `it("#2868/AC-2 ...")`, which neither reads as a comment, until the lint carries the same exemption.

**It does not judge whether the reason is good.** A comment that restates the line below it, or describes behaviour the code no longer has, passes this condition. Those are the author's to keep or delete, with [`docs/clean-code.md`](../docs/clean-code.md) as the guide. A reviewer raises no finding on a comment: this hook and [`comment-ratio.md`](comment-ratio.md) are the whole of comment hygiene, run before the commit by `hooks/pre-commit-comments.py` and again in CI.

**A repository can opt out.** A repository whose own lint owns comment policy lists `comment-pointers` in a committed `.ahrena-opt-out` at its root, one rule id per line. The hook then reports the opt-out and passes, with or without `--fix`, and a reviewer raises no comment-pointer finding there, by the hook or by reading.

**It does not count comments.** Whether each comment is allowed is this rule; the share of comment lines in the diff is [`comment-ratio.md`](comment-ratio.md) CLN-9, and a comment must pass both.

**This rule declares a hook rather than judgment.** The condition is a token in a comment, decided by a reader and a regular expression, so the script stands in for the rule and the rule adds no text to any request. What the script cannot decide, whether the words left behind explain anything, stays with the author, and no review decides it.
