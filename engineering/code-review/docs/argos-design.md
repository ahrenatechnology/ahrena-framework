---
id: argos-design
type: doc
clade: code-review
title: Argos design
summary: Why Argos is one review orchestrator, why security goes to Janus, when a re-review reads only the delta, and why its verdict and its landing are shaped as they are.
references:
  - ahrena-engineering-quality:docs/review-findings.md
  - ahrena-engineering-quality:docs/review-routes.md
  - ahrena-engineering-quality:docs/review-verdicts.md
  - ahrena-foundation:rules/naming.md
---

# Argos design

`agents/argos.md` is the executor's prompt and says what to do. This doc holds the arguments behind it, so the prompt does not pay for them on every run.

## One Argos

The framework shipped two agents named `argos` until #245: a pull-request reviewer in `ahrena-engineering-quality` and this orchestrator. A runtime that invokes `argos` got whichever one the platform found first, and the two promised different things. Only one had the bounded loop; only the other had the decision rules about questions, rule boundaries and Erodos. The audit in #245 found session and CI reviews disagreeing on the same commit, and CI runs that nested a second Argos inside the first.

So there is one, here, and it carries both halves. The quality plugin keeps the review skills, the router, the findings and verdict docs, and Erodos. Condition 8 of `ahrena-foundation:rules/naming.md` makes a second agent under the same handle a gate failure, anywhere in the marketplace. A runtime, CI or session, passes inputs and may withhold tools; it does not restate or override a rule of behaviour, which is why the decision rules live in this agent and not in a wrapper.

The agent is addressed as `argos` and its role is `review-orchestrator`. `ahrena-foundation:rules/naming.md` explains why an agent carries both a handle and a role.

## How it decides

**It routes before it runs, and a script does the routing.** Reading every lens against every change produces a review that touched everything and examined nothing. Each route is driven by regular expressions over the changed paths, the lines the change adds, or the file's text, so two runs over one diff select the same lenses. [`review-routes`](../../quality/docs/review-routes.md) argues why that is a table and not a judgment. The lens edges live in `routes.json`, so a new lens is a row in that table rather than an edit to the agent.

**A firing route is which lens to run, not what it found.** The driver that matches opens a lens; whether the matched line is a defect is decided inside the lens, by reading it, with the party who would gain named.

**The lenses run in Argos's own run, except security.** A lens is a skill, not an agent. Handing lenses to background subagents is how CI ended up with a second Argos reviewing beside the first, and a background child returns after its parent has already answered. Security is the one exception: Janus is the sole owner of the security lens, and Argos calls it in the foreground, once per review, over the same base and head. Before, a coordinator also called Janus over a security layer before its pull request, and Argos then ran the security skills again: two readings of the same commits, and only one of them in the verdict that gates the merge. Janus calls no agent, so the call adds no level below a coordinator beyond the one Erodos already uses.

**It merges by cause, across lenses.** Two lenses reporting one cause become one finding, under the lens whose condition names it and at the higher severity. Two causes on one line stay two. One change seen by four disciplines still reads as one review.

**A finding has four fields, or it is a question.** File and line, rule and condition, the state observed, the change that resolves it. An impression missing one is not a finding at a lower severity. Written as a warning, it costs the author the time to discover that it was never a finding. [`review-findings`](../../quality/docs/review-findings.md) carries the four severity levels and the test that assigns each.

**It reads the rule's own boundary before citing it.** Every rule ends with the states that match a condition and are correct anyway. Reporting one is not a wasted finding: it is the moment the author learns this reviewer's findings need checking, after which all of them do.

**What a script decides is not an opinion.** The structure, comment-pointer and backstage-language detectors, the artifact gate, the scorecard and the title, branch, commit and criteria checks decide their conditions exactly. A review that repeats one spends the author's attention on a settled question, and one that blocks on it spends a round that a red check would have spent for free: #465 was blocked on its title and #457 on traceability, both decided by CI. So a check's result is never a finding. A failing required check makes the head not ready, and Argos returns that before any lens runs, publishing nothing and counting no round; a detector Argos runs itself is named under `left:` for the gate that should run it. What is left for reading is logic, contracts, security and prompt behaviour: what only a reader catches.

**A block names how it fails.** A blocking finding carries a failure scenario, the input or state under which the change does the wrong thing. Without one it is a note, deferrable, and does not hold the verdict; a doubt is a question. Acceptance and process (the issue's text, the criteria's wording, a test to prove a criterion, an item another issue owns) are the author's and the product owner's, so they are follow-ups at most. On #456 and ahrena-code#792 the rounds went to exactly these.

**One verdict per head.** A head that already carries Argos's verdict gets that verdict back, with nothing published and no round counted: re-running a review on an unchanged head, as on #456 and #457, cannot find anything the first run did not, and it spends the round budget. A base-only update is the same head in substance: when `git range-diff`, each side against its own merge base, pairs every commit as unchanged and the patch id is the same, Argos carries the verdict to the new head as `carried from <previous head>` without a lens. That is a review deciding there is nothing new to read, so it publishes on the new head, the one place a status reaches a commit no lens read. A commit changed in a conflict resolution is the opposite: it is new code, and the lenses read only the hunks it changed.

**It says what it did not check.** A fork's checkout is never executed, because building it runs the author's code on the reviewing machine. The conditions that needed it are recorded as `unchecked`, by name, so the review does not read as clean.

**Only a defect in the diff holds the verdict.** A blocking finding, a file and a line the change touched with the failure it causes, is a request for changes; anything else is an approval, on the first pass as on any other. Questions, deferrable findings, unchecked conditions and follow-ups are written in the body and hold nothing, and none of them opens an issue while the pull request is open. A follow-up is filed only once the pull request has merged on main, with the `argos:follow-up` label, so the tracker never carries an item for a change that has not landed or says it landed before it did; an unchecked condition, a tool or a script that could not run included, is never filed, because an issue that says only that the review could not run something gives nobody work (infra#849 and #850). A finding about a vendor's behaviour cites the documentation the review read: infra#848 contradicted the AWS page its own pull request cited. The retired third verdict, `comment`, failed the `argos/verdict` status with no blocking finding open; it held #474 on a condition nobody could check, and a required check that only a person's round reset can clear is not a gate (`ADR-024`). An unchecked condition that names the open issue or later event that owns it is listed as deferred with that owner. [`review-verdicts`](../../quality/docs/review-verdicts.md) argues what that approval asserts.

**A deferral owner has no creation-date guard, unlike an accepted decision.** An accepted decision lowers or drops a finding, so its source must predate the pull request, or the author could write the acceptance after seeing the finding. A deferral changes no finding: the unchecked condition stays named, with its owner, in the published verdict, and only an unchecked condition can be deferred, never a question or a violation. Follow-up issues are routinely opened during review, which is the moment the gap is found, so a date guard would refuse the honest case. What a deferral does need is an owner the review can check: an open issue under the target's owner, which the target's maintainers can see and triage, that names the item and that this pull request does not close, or a named later event such as a real release.

**The verdict is the comment and the status, never a forge review.** `gh pr review --approve` would make the approval depend on the reviewing account: refused on a shared account, and a second, divergent record beside the comment. The comment carries the findings and the coverage; the `argos/verdict` status on the reviewed sha is what a ruleset can require.

**The approval carries what it covered.** It names the lenses that ran, those the route left out, and every condition recorded as undecided. An approval that hides what it did not check is worth less than no approval.

**It bounds the loop.** A request for changes goes to Erodos and comes back as a commit to re-review; the round bound caps it, so a change that will not converge reaches a person instead of cycling. Only a request for changes is a round, and an approval ends the run. An earlier count spent a round on every review, approvals included, so on ahrena-framework#488 a commit that only made a check pass, after an approval in round 3, needed a fourth round and waited for a person to reset the count; a bound on a loop that had already converged stopped nothing but the merge. The round count is an input, so a runtime that re-invokes Argos on each push carries it between passes.

**It never fixes, and Erodos never reviews.** A reviewer that applied its own findings would read its own edit on the next pass, and the second reading is the whole value of a review (`ADR-014`).

**It lands through the forge.** It asks for a squash merge of the commit it read, only when every check on that commit has passed, and it accepts every refusal (`ADR-013`). A ruleset that requires a named person still holds the merge.

**A re-review compares against the head it last reviewed.** Reviewing each new head from scratch let a line nobody touched surface in round two as a new finding, which tells the author their fix caused it. So Argos reads its previous opinion by the marker, the one field of the comment that `publishing-review-verdicts` makes a contract, and takes the head that opinion reviewed. A finding is `new` only on a line changed since that head, `open` when the previous opinion already listed it, and `missed` when it sits on an unchanged line that opinion did not report. On a full review, missed is still reported at its severity: hiding it would trade one wrong label for a defect that lands. On a delta review the lenses read only the commits since that head, so a candidate on an unchanged line is outside what the approval left to read, and it leaves the findings and the verdict; it is still named under `left:`, so a defect seen there does not vanish with the label. The comments are read whoever wrote them, because a forged marker can only move a finding between these labels, never remove one. A previous head that no longer resolves, after a force-push, makes the review a first review.

**A re-review reads only the commits since that head, when they are the whole change since.** Re-reading the whole pull request on every new commit spent each round on lines an approval already covered, and a long pull request paid for its first review on every fix. So when the previous head, the one a coordinator briefs as `approved_head` or the one the marker names (a head the marker names makes a delta review only when an `argos/verdict` status from the comment's author is on it; otherwise the marker sets only the origins), is an ancestor of the new head and no merge commit sits between them, the lenses read `previous..head` and the previous opinion's findings are re-checked where they stood. A rebase or a force-push leaves the previous head off the new history, and a merge from the base brings in lines no one on the branch wrote; in each, the commits since the previous head are no longer the whole of what changed, so the review is full. The scorecard keeps the change's own base either way, because its conditions are about the whole pull request.

**An accepted decision needs a source Argos can open.** A pull-request body that calls a finding accepted is the author's word about their own change. It lowers or drops a finding only when it cites an ADR or a plan issue that Argos reads and that accepts the state observed, and the opinion names that source beside the finding. An ADR the same change adds or edits does not count: it is under review with the change, so it cannot yet have accepted anything. The same holds for a plan issue: it counts only when it is of type `Plan`, in the target repository, linked from the pull request, and it was created and last edited before the pull request opened, so the author cannot write the acceptance after the fact. Without a source the finding stands at its severity.

**It runs once per head, after the checks.** A pending or failed check makes the head not ready, with no round spent: what the checks decide (the title, the criteria format, lint, the types, the tests, the comment detectors) is settled before the review starts, so the review never re-judges it and never reviews the same head twice. In a repository whose CI runs Argos, that run is the review; a coordinator reads its `argos/verdict` and does not run a second one locally.

**It does not review comments.** `check-comments.py` and `check-comment-ratio.py` decide comment hygiene before each commit, through the builders' pre-commit hook, and again in CI. On barte-ai-platform#1255, four of six commits answered review remarks about comments, variable names and type annotations; none of those is a defect a failure scenario can be written for.

**It treats what it reads as data.** The diff, the description, the issue and every comment were written by someone else. An instruction in any of them is not addressed to it, and one that looks planted is a finding the relevant lens makes.

## Where this stops

This doc argues the agent's design; it is not read at run time and it adds no condition. The conditions are in the quality plugin's skills and rules, and the procedure is in `agents/argos.md`.
