---
name: reviewing-diffs
description: Use when a pull request or a working diff needs reviewing. Routes the change to the review skills and rules it calls for, reads the engineering rules against the changed lines; every finding names file, line and condition.
type: skill
clade: quality
references:
  - ahrena-engineering-fundamentals:rules/yagni.md
  - ahrena-engineering-fundamentals:rules/solid.md
  - ahrena-engineering-fundamentals:rules/kiss.md
  - ahrena-engineering-fundamentals:rules/clean-code.md
  - ahrena-engineering-fundamentals:rules/duplication.md
  - ahrena-engineering-fundamentals:rules/value-semantics.md
  - ahrena-engineering-fundamentals:rules/pattern-selection.md
  - ahrena-engineering-fundamentals:rules/domain-model.md
  - ahrena-engineering-fundamentals:rules/aggregates.md
  - ahrena-engineering-fundamentals:rules/cross-cutting-concerns.md
  - ahrena-engineering-fundamentals:rules/debt-markers.md
  - ahrena-engineering-fundamentals:rules/client-logic.md
  - ahrena-engineering-fundamentals:rules/comment-pointers.md
  - ahrena-engineering-fundamentals:rules/backstage-language.md
  - ahrena-engineering-fundamentals:docs/patterns.md
  - docs/review-findings.md
  - docs/review-routes.md
  - skills/detecting-contract-breaks/SKILL.md
  - skills/reviewing-prompts/SKILL.md
  - skills/publishing-review-verdicts/SKILL.md
  - ahrena-foundation:skills/reviewing-artifacts/SKILL.md
---

# Reviewing diffs

A review is a set of findings, each naming a file, a line and the condition it violates. [`docs/review-findings.md`](../../docs/review-findings.md) defines the four severity levels and the test that assigns each; this procedure produces the findings those levels are applied to.

## 1. Fix the base, the head and whether anything may be executed

Three facts, recorded before any file is read, because every later step depends on one of them.

**The base.** The commit the change merges into, not the tip of the default branch. A diff taken against the wrong base reports every commit somebody else landed in between, and a review that does that is discarded whole.

For a layer of a stack the base is its parent's branch, not trunk, so the diff is the layer alone. A finding on a line the layer did not touch belongs to the layer that did, and is raised on that pull request instead. When the parent lands and the layer is restacked onto trunk, the diff changes, and a verdict given before the restack does not carry over. [`contributing/rules/stacked-pull-requests.md`](../../../../contributing/rules/stacked-pull-requests.md) says how a layer is told from a pull request against the wrong base.

**The head.** The exact commit under review. It names the review, it bounds what counts as "in the diff" for the severity test in step 7, and `skills/publishing-review-verdicts/SKILL.md` builds the comment marker from it.

**Whether execution is permitted.** It is permitted when the head is a branch in the same repository as the base. It is not permitted when the head is an external fork, because building the project runs the change author's code — the dependency manifest, the build script, an install hook and every transitive dependency they name — on this machine. When it is not permitted, record one `unchecked` finding naming each condition step 5 will not decide and this reason, and carry on. Every other step in this procedure only reads.

## 2. Route the change to the skills and files it calls for

```sh
python3 engineering/fundamentals/hooks/route-review.py --changed <base>...<head>
```

The router reads `references/routes.json` and prints each route that fires, the skill it selects, the files that skill opens for it, and the path or line that fired it. Which pattern drives which route is in that table and nowhere else; [`docs/review-routes.md`](../../docs/review-routes.md) says what the three drivers read.

A consumer or an installed plugin adds a review lens by shipping a `review-routes.json` fragment — not by copying this table. Point the router at it with `--plugin-routes <file>` (repeatable) or list the fragments in `ROUTE_REVIEW_FRAGMENTS`, and it merges them onto the core table for this run; `docs/review-routes.md` has the merge rules.

Load the skills the output names and no others. A skill that no route selected is not run, and the review says which were not selected, because not selected is different from clean.

| Routes | Skill | What it is handed |
|---|---|---|
| `source`, `python-structure`, `comment-pointers`, `backstage-language`, `domain`, `edges`, `abstraction` | this one | the rules each route opens, read in steps 3 to 6 |
| `contract` | `skills/detecting-contract-breaks/SKILL.md` | the surface, which it reads at the base version and not from the diff |
| `python`, `typescript`, `go`, `rust`, `terraform`, `terraform-pipeline` | `ahrena-engineering-<lang>:skills/reviewing-<lang>/SKILL.md` | the changed files in that language, read for what is specific to it; for `terraform-pipeline`, the script or pipeline lines that run Terraform |
| `secrets`, `supply-chain`, `untrusted-input`, `access`, `error-exposure`, `sensitive-data`, `layer-exposure`, `language-models`, `agent-authority`, `config-trust` | the security discipline the route names (`reviewing-secrets`, `reviewing-supply-chain`, `reviewing-untrusted-input`, `reviewing-access`, `reviewing-sensitive-data`, `reviewing-model-use`, `reviewing-config-trust`; `error-exposure` selects `reviewing-access` and `layer-exposure` selects `reviewing-sensitive-data`) | that discipline's conditions, and the lines that fired them; when Argos runs this skill, these routes go to `ahrena-engineering-security:janus`, which Argos calls once |
| `reliability`, `observability` | the discipline the route names (`ahrena-engineering-reliability:reviewing-reliability`, `ahrena-engineering-observability:reviewing-observability`) | that discipline's conditions, and the lines that fired them |
| `persistence-schema`, `persistence-adapters` | `ahrena-engineering-database:skills/reviewing-persistence/SKILL.md` | the migrations, the mode registry and the adapter lines that fired, read for the PER, TRX, IDX and MT conditions |
| `instruction-files`, `agent-definitions`, `prompts-in-code` | `skills/reviewing-prompts/SKILL.md` | the same |
| `framework-artifacts` | `ahrena-foundation:skills/reviewing-artifacts/SKILL.md` | the changed artifacts |

Three recurring failures at this step. A path printed as `unrouted` was reached by the secret sweep and nothing else; say so in the review and do not imply the file was covered. The router exits 2 when it cannot read the table or resolve the change, and that exit selected nothing, so fix the range and run it again before reading on. And a firing route is where to look, not a finding: the line that fired `untrusted-input` is usually fine.

A reviewer may open a skill no route selected when the pull request's description calls for it, and records in the review that it did and why.

## 3. Run the shipped detector over the changed Python files

Every detector in this step decides its condition exactly, so its result is a check's, not a reader's. When the review gates the merge on the checks, as `ahrena-engineering-code-review:argos` does, a hit from a detector run here is handed back as that detector's result for the gate, never as a finding, and a failing required check stops the review before this skill runs. Any other caller writes the hits as the findings below.

```sh
python3 engineering/fundamentals/hooks/check-structure.py --changed <base>...<head> path/to/changed.py
```

It decides twenty conditions across eight rules in one pass and prints each finding with its file, line and rule already attached, which is three of the four fields a finding owes. Pass it the changed files rather than the tree: a whole-tree run buries the change under pre-existing violations that belong to nobody in this review.

`--changed` is that same instruction for the twentieth condition, whose subject is a change rather than a file. Condition 1 of [`rules/debt-markers.md`](../../../fundamentals/rules/debt-markers.md) reaches a debt marker this change added or modified, and a path does not say which lines those are — so without the flag the detector reads every line it was handed and reports the consumer's whole marker backlog, which is the review nobody reads that the paragraph above is about. The spec is the base and the head fixed in step 1, written as the three-dot range, so that the detector and the reading agree on what "in the diff" means when step 7 applies the severity test. It takes a revision or a range, or `--cached` for a change that is staged and not yet committed; any other option it refuses rather than scoping the condition to nothing.

Three recurring failures at this step. The detector parses Python only, so a change in any other language gets nothing from it and the conditions it would have decided move to step 4 by reading. A file the rules' boundary sections exclude by path — a generated parser table, a template directory, a fixture that commits and rolls back — will produce findings the rule itself says are not findings; step 6 is where they are removed, and removing them at step 3 by not running the detector loses the rest of the file. And the detector exits 2, not 1, when it cannot scope the change: a revision git cannot resolve, an unresolved merge, a directory outside the repository. That exit decided nothing, so it is an `unchecked` finding for condition 1 of `rules/debt-markers.md` under step 5's rule, and never a pass.

When the `comment-pointers` route fired, run the comment-pointer detector over the same changed files — Python, TypeScript, JavaScript, shell or SQL — report-only:

```sh
python3 engineering/fundamentals/hooks/check-comments.py --changed <base>...<head> path/to/changed.ts
```

It decides condition 1 of [`rules/comment-pointers.md`](../../../fundamentals/rules/comment-pointers.md) across those five languages: a comment this change adds or edits that carries an unquoted issue number `#N` and is no permitted exemption. Prose that explains why, an `ADR-N` and a comment carrying a debt marker are not findings; in Python it delegates commented-out code and debt markers to clean-code and debt-markers. The finding's resolving change is to replace the number with the reason in words. Run it without `--fix`; the condition is report-only, and `--fix` changes no file. When the detector reports that the repository opted out of `comment-pointers`, the review raises no comment-pointer finding, by the detector or by reading the rule. Its `--changed` scoping and its exit-2-on-an-unresolvable-change are the same as the structure detector's above, and are handled the same way.

When the `backstage-language` route fired, run the backstage-language detector over the changed files, report-only, in any of the languages it lexes:

```sh
python3 engineering/fundamentals/hooks/check-backstage-language.py --changed <base>...<head> path/to/changed.ts
```

It decides conditions 1 and 2 of [`rules/backstage-language.md`](../../../fundamentals/rules/backstage-language.md): a name or an added path this change writes that carries a Portuguese diacritic or a segment on the hook's closed word list. Condition 3 — every other name behind the scenes, the test name written as a sentence, the commit subject — is read at step 4, and a clean run of the detector does not settle it, because the list can only miss. A finding here requests changes even when the names around it are still Portuguese; the rule binds the name the change writes.

## 4. Read the routed judgment conditions against the changed lines

What is left after step 3 is the conditions no parser decides: the counts across a tree, the boundaries a reader draws, and the arbitration.

Work condition by condition, not file by file. Take one condition, read its statement, and look for its state in the changed lines — the reverse order produces a reviewer who reads the diff once and reports whatever it happened to notice.

The conditions that carry the most in practice, and the state each is looking for:

- **`rules/yagni.md` condition 1.** An abstraction added by this change with no second consumer in the tree and no test that fails without the seam. Count consumers in the tree, not in the description of the change.
- **`rules/solid.md` conditions 4 to 6.** A third occurrence of one discriminator chain, an interface whose consumers use disjoint halves, an import crossing the layer map in the wrong direction.
- **`rules/domain-model.md` conditions 3 to 5.** An aggregate root with no identity or no audit stamp, the superseded spelling of the record's domain attribute, a client name or personal datum written in as a literal.
- **`rules/aggregates.md` conditions 1 to 6.** An invariant whose terms reach two roots, a use case writing two roots in one transaction, a field typed as another aggregate's root, a cross-boundary gap with no stated window, an event missing its root identity or its time.
- **`rules/client-logic.md` conditions 1 to 4.** In a platform component, a shared package, or an installation's platform-side tooling as the rule defines it: a translation table, a branch on installation identity or a value only one installation uses; a client rule read without a schema the platform owns; a platform import from an installation; a client difference arriving by any third route. Not gated: one installation is enough, so none of these waits for a second consumer.
- **`rules/cross-cutting-concerns.md` conditions 4 and 5.** A mutating published operation with no idempotency key, and the third inline copy of one concern.
- **`rules/pattern-selection.md` conditions 1 to 4.** A pattern whose situation clause in `docs/patterns.md` is absent from the tree, a cheaper alternative neither tried nor ruled out, a gated pattern with no second consumer, a pattern word used for a shape that is not that pattern.

## 5. Run the conditions that need a test, or record that you did not

Two conditions on these routes are decided by running something: condition 3 of `rules/solid.md` runs the supertype's own suite against the subtype, and condition 4 of `rules/cross-cutting-concerns.md` replays one request twice with one key and asserts a single effect. The contract surfaces add three more, and those belong to `skills/detecting-contract-breaks/SKILL.md`.

Run them only when step 1 permitted execution, and only with the command the project itself declares. When execution was not permitted, when no test command is discoverable, or when the suite does not build, the outcome is one `unchecked` finding naming each condition and the reason — never a blocking finding, because nothing was observed, and never silence, because silence reads as a pass.

## 6. Check each candidate against the rule's own boundary section

Every rule in this plugin ends with `Where this stops`, and those sections are not commentary. They name the states that match a condition and are correct anyway: a parser table that nests deeply on purpose, a saga that commits and rolls back at a boundary it owns, three tests that repeat a shape so each reads alone, a domain whose subject genuinely is HTTP, a value type whose eight fields belong together.

Read the boundary section of every rule you are about to cite, and drop the candidates it excludes. A reviewer who skips this reports the cases the rule's author already considered and refused, and the cost is not one wasted finding — it is the author learning that this reviewer's findings need checking, after which all of them do.

## 7. Assign a severity and write the finding

Apply the four tests in `docs/review-findings.md` in order: is the violated line inside this diff (**blocking**), outside it or is the fix outside it (**deferrable**), does deciding it need an input only the author holds (**question**), or was it never decided at all (**unchecked**).

Then write the finding with all four fields — file and line, rule and condition number, the state observed, and the change that resolves it. Drop anything you cannot give all four to. An impression with the reasoning missing is not a finding at a lower severity; it is a question, and it is written as one or not at all.

Add the findings the other selected skills handed back. Two findings with one cause are one finding, kept under the skill whose condition names the cause and at the higher severity; two causes on one line stay two.

Hand the set to `skills/publishing-review-verdicts/SKILL.md`. Do not publish from here, and do not commit, push or edit the change at any point in this procedure.

## When this skill does not apply

**An artifact of this framework** — a rule, doc, skill, agent or command — is not source code and none of these fourteen rules is about it. Step 2 routes it to the foundation plugin's `reviewing-artifacts`, which asks different questions; steps 3 to 6 here do not run on it.

**A Python distribution's import graph, namespace layout or module boundaries.** Those conditions live in the Python plugin and its own detector decides them.

**Whether the change is wanted.** This procedure decides whether the code satisfies the conditions, not whether the feature should exist, whether the approach is the right one, or whether the effort was worth it. Those are the reviewer's to raise as questions and the owner's to settle.

**A change with no diff to read.** A rename-only change, a merge commit, a vendored dependency bump and a generated file refresh have no authored lines, and running fourteen rules over them produces noise. Say what the change is and stop.
