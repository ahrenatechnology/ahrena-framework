# Review comment body

The skeleton step 4 copies, followed by a filled example. Everything between
the rules is the body; the rules themselves are not part of it.

The order is fixed. A reader scanning three reviews should find the marker,
the verdict, the counts, the findings and the coverage statement in the same
places each time.

---

<!-- ahrena-review:PR-NUMBER:SHA verdict=approve|request-changes|comment -->

**Verdict:** request changes | comment | approve — reviewed at commit `SHORT-SHA` against base `BASE-REF`.

**Findings:** N blocking · N deferrable · N question · N unchecked, N of them deferred

## Blocking

| File and line | Rule and condition | Observed | Resolved by |
|---|---|---|---|

## Deferrable

| File and line | Rule and condition | Observed | Resolved by |
|---|---|---|---|

## Questions

| File and line | Rule and condition | What is missing | What would settle it |
|---|---|---|---|

## Not decided

| Condition | Why it was not decided |
|---|---|

## Deferred

| Condition | Why it is not verified here | Owner |
|---|---|---|

## Accepted

| File and line | Rule and condition | Dropped or lowered | Source |
|---|---|---|---|

---

## Filling it

**The marker line is first and it is an HTML comment**, so it does not render
and step 2 of the procedure can still find it on a re-run. It follows the
contract in step 1 of the skill: `SHA` is 7 to 40 characters and `verdict=` is
one of the three words, hyphenated, matching the verdict line below it.

**Drop a section that is empty, except `Not decided`.** A review with no
deferrable findings omits that heading, and one where no accepted decision
changed a finding omits `Accepted`. `Not decided` is always written; when
nothing was skipped its single row reads `none — every routed condition was
decided`. An absent coverage statement reads as full coverage, which is the
claim the whole procedure exists to avoid making by accident.

**Every row in the first three tables has all four cells filled.** A finding
that cannot name its file and line, its rule and condition number, the state
observed and the change that resolves it is not published short — it is
dropped, or rewritten as a question.

**On a re-review, write the origin after the file and line**: `(new)`,
`(open)` or `(missed)`, as the reviewer set it against the head of the previous
opinion. A missed finding is on a line that did not change since that head.

**A deferred row is an unchecked condition, and names its owner**:
`owner/repo#N` for an open issue under the target's owner that the reviewer
read and whose title or body names the item, or the later event by
name (`the release cut after this merge`, `the prompt-test workflow, which
needs the model credential`). The condition leaves `Not decided` and is written
here only, so a reader of the pull request sees what was not
verified and who verifies it. "Out of scope" with no owner is not a row here:
the condition stays in `Not decided` and the verdict is comment. A question is
never a row here. Drop the section when nothing is deferred.

**An accepted row names its source**: the ADR path or the issue that accepts
the state. A decision the pull request calls accepted with no such source
changes nothing and gets no row here.

**Cite the condition by number.** `rules/kiss.md` condition 1, not
`rules/kiss.md`. The number is what turns a page into a sentence the author
can agree or disagree with.

## A carried verdict

The skeleton for a new head that changed only by a sync with its base. The
marker follows the same contract, on the new head. Everything between the
rules is the body.

---

<!-- ahrena-review:PR-NUMBER:NEW-SHA verdict=approve|request-changes|comment -->

**Verdict:** approve | request changes | comment — carried from `PREVIOUS-SHORT-SHA` ([the approval](PREVIOUS-COMMENT-URL)), reviewed at commit `SHORT-SHA` against base `BASE-REF`.

**Range-diff:** N commits, N unchanged, N changed by a resolved conflict.

**Findings:** N blocking · N deferrable · N question · N unchecked, N of them deferred

## Not decided

| Condition | Why it was not decided |
|---|---|

---

**With every commit unchanged**, the verdict is approve, the findings count is
the one of the approval carried, and `Not decided` has one row: `none — no
lens ran: every commit is unchanged since PREVIOUS-SHORT-SHA, and that
approval's coverage applies`.

**With hunks changed by a resolved conflict**, the verdict line adds `review
limited to the N hunks changed since PREVIOUS-SHORT-SHA`, a `Limited to`
line lists each hunk as `file:start-end`, and the finding sections of the
full skeleton follow the counts, for those hunks only.

## A filled example

---

<!-- ahrena-review:142:a1b2c3d verdict=request-changes -->

**Verdict:** request changes — reviewed at commit `a1b2c3d` against base `main`.

**Findings:** 2 blocking · 1 deferrable · 1 question · 5 unchecked

## Blocking

| File and line | Rule and condition | Observed | Resolved by |
|---|---|---|---|
| `src/billing/approve.py:45` | `rules/kiss.md` condition 1 | control flow nests 5 deep; the cap is 3 | lift the inner `for` into a named function |
| `docs/billing/openapi.yaml:88` | `rules/contract-first.md` condition 5 | `amount_cents` removed from the `Invoice` response, no version event in the change | restore the field, or ship the removal under a new version |

## Deferrable

| File and line | Rule and condition | Observed | Resolved by |
|---|---|---|---|
| `src/billing/repository.py:12` | `rules/cross-cutting-concerns.md` condition 2 | one function calls both `commit` and `rollback`; the line predates this change | let the body raise and leave the unit of work to the boundary |

## Questions

| File and line | Rule and condition | What is missing | What would settle it |
|---|---|---|---|
| `src/billing/ports.py:8` | `rules/yagni.md` condition 1 | `PricingProvider` has one implementation in the tree and no test binds a second | a second adapter, a test that fails without the seam, or a consumer outside this repository |

## Not decided

| Condition | Why it was not decided |
|---|---|
| `rules/solid.md` condition 3 | head is an external fork; the project's suite was not built or run |
| `rules/cross-cutting-concerns.md` condition 4 | the replay test needs the suite, which was not run |
| `rules/contract-first.md` condition 2 | the served-description diff needs the service started, which was not done |
| `rules/contract-first.md` condition 3 | the test per declared operation needs the suite, which was not run |
| `rules/contract-first.md` condition 4 | the envelope validation runs inside the contract test, which was not run |

---

## What is deliberately absent

**No summary sentence.** "Overall this looks reasonable" is the vague feedback
the procedure refuses, dressed as courtesy.

**No next-steps list.** The `Resolved by` cell already carries it, per finding,
where the author is reading.

**No threads from other reviewers.** Aggregating them is outside this
procedure, and a stale copy of somebody else's comment is worse than a link to
the live one.
