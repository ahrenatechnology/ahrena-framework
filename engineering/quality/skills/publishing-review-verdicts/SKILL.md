---
name: publishing-review-verdicts
description: Use when review findings are ready to publish on a pull request. Picks request-changes when a blocking finding is open and approve otherwise, one comment per commit, and hands an approval to the landing skill.
type: skill
clade: quality
references:
  - docs/review-findings.md
  - docs/review-verdicts.md
  - skills/landing-approved-changes/SKILL.md
---

# Publishing review verdicts

One review, one comment, one verdict. The reasoning behind the two rows is in [`docs/review-verdicts.md`](../../docs/review-verdicts.md); this is the procedure that applies it.

Nothing in this procedure changes the content of the pull request. It makes two writes: the review itself, as a comment, and a commit status on the head that was read, which is what a ruleset can require. Landing an approved change is a separate procedure.

Each `gh` command below runs as written, unless `~/.ahrena/settings.json` maps its capability to a tool this session exposes: then call that tool, under the conditions of [`ahrena-foundation:rules/github-capabilities.md`](../../../../foundation/rules/github-capabilities.md).

## 1. Build the marker

The marker is the first line of the comment body, inside an HTML comment so it does not render. It is the only part of the comment a tool may read:

```text
<!-- ahrena-review:142:a1b2c3d verdict=approve -->
```

The pull request number, the head commit the review looked at, and the verdict. The marker is written once the verdict is picked in step 3; steps 1 and 2 fix only its first two fields, which identify the review.

**The contract.** The grammar is closed and one regular expression decides it; a reader also accepts the legacy word `comment` in `verdict`, as below:

```text
<!-- ahrena-review:<pr>:<sha> verdict=<approve|request-changes> -->
```

- `<pr>`: decimal digits, no leading zero.
- `<sha>`: 7 to 40 lowercase hexadecimal characters, a prefix of the head commit. A reader compares it by prefix against the head it is asking about, whichever length it is.
- `verdict`: a new comment writes exactly one of `approve`, `request-changes`, the same word as the table in step 3, with a hyphen. An earlier comment may carry `comment`, the retired third word: a reader still accepts it and reports `comment`, never `approve`, as `references/marker.py` does. Only a reviewer that reads the earlier body, as a carried verdict does, may weigh a `comment` with no blocking finding as an approval.
- One space between the fields, one marker per comment, on the first line.

The prose below the marker (the title, the verdict line, the tables) is free for a person and is not part of the contract: a tool reads the marker and nothing else. A marker that does not match, or that has no `verdict=`, is not a verdict; a reader reports it as `unknown`, never as approve. Adding or renaming a field changes the contract, so it is a change to this skill and to `references/marker.py`, and readers learn of it there.

`references/marker.py` is the reference reader: `parse(body)` returns the verdict or `None`, `previous(bodies, pr, head)` returns the latest opinion on another head, the one a re-review compares against, and `python3 references/test-marker.py` is the executable form of the contract, with the accepted and rejected markers a reader can copy as test cases. Authorship is not in the marker: it proves what the review says, not who wrote it.

Take the head from step 1 of the review, not from the branch tip now. Keep the full commit sha as well: the marker may abbreviate it, and step 5 needs the whole of it. If a commit landed while the review was running, the marker must name the commit that was actually read, or the comment claims to be about a state nobody looked at.

## 2. Find this reviewer's own earlier comment for this commit

List the comments this reviewer has published on the pull request and look for a marker with the same `ahrena-review:<pr>:<sha>` as the one from step 1, whatever its `verdict=`. Compare the shas by prefix, so a comment written with seven characters matches a later one written with forty.

**A match** means this is a re-run on the same commit. A reviewer that returns the verdict a head already carries, as Argos does, re-runs there only to settle the questions a person answered. Edit that comment in place, replacing its body, marker included: the verdict may be a different one. Nothing about a different state of the change is lost, because the verdict being overwritten is about the same commit.

**No match** means the head has moved, or this is the first review. Publish a new comment.

**Leave every earlier comment exactly as it is.** Do not delete, collapse or rewrite a review of a different commit. Each one was accurate about the state it read, and together they are the record of what this reviewer said at each commit.

## 3. Pick the verdict

One axis: whether a blocking finding is open now.

| Findings now | Verdict |
|---|---|
| at least one **blocking** | request changes |
| no blocking: questions, deferrable findings, unchecked conditions, or nothing at all | approve |
| the security lens did not run: its reviewer returned `BLOCKED` | none: the head is not ready, nothing is published |

A blocking finding names a file, a line on it the diff adds or changes, and a concrete failure: the input or state, and the wrong result it produces. A finding of the security lens needs no failure scenario: its rule makes the state itself the violation, so it keeps its severity and names, as its failure, the state the condition forbids. Everything else is listed in the body and holds nothing. A question goes under `Questions`, a condition the review could not check goes under `Not decided` with what would settle it, and an item outside the change goes under `Follow-ups`; none of them opens an issue while the pull request is open, and none of them turns the verdict into anything but approve, an unchecked security condition included. A follow-up is filed only after the merge, by the reviewer that landed it, with the `argos:follow-up` label; what the review could not verify, a tool or a script that could not run included, is never filed.

There is no third verdict. `comment` was one: a review with no blocking finding that set `argos/verdict` to `failure`, so a required check could only clear by spending another round. When a caller hands this procedure a `comment` verdict with no blocking finding in it, publish approve.

## 4. Assemble the body

Copy the skeleton in `references/review-body.md` and fill it. The marker carries the verdict from step 3 and the verdict line says the same thing in words; the two never differ. The order is fixed — marker, verdict line, counts, findings grouped by severity, then the axes that were not decided — because a reader scanning three reviews should find the same thing in the same place each time.

Two sections carry the weight. Every finding line has its four fields from `docs/review-findings.md`, and a line missing one is dropped rather than published short. And the `unchecked` section is written even when it is empty, with the word that says so, because an absent section reads as full coverage and that is the claim this procedure is built to avoid making.

## 5. Publish once, then set the status

Publish the verdict from step 3 with the body from step 4, as an edit or as a new comment per step 2.

The verdict is the comment; this procedure never submits a forge review.

**Where a workflow sets it.** When a file under `.github/workflows` runs `references/verdict-status.py` (`grep -rls verdict-status.py .github/workflows`), do not set the status yourself: that workflow reads the comment's marker and sets `argos/verdict` with the token of the repository's GitHub App, so its creator is the App and not the account that ran the review. Read it back once, after `sleep 30`, with `gh api repos/{owner}/{repo}/commits/{sha}/statuses`, and report the newest `argos/verdict` status, its state and its `creator.login`, or that none was set yet. The script sets no status for a marker on another pull request, a sha that is not one commit of the pull request, the retired `comment` verdict or a commenter without write access; `python3 references/test-verdict-status.py` holds those cases and what the workflow must keep.

Otherwise, set the commit status yourself on the head from step 1, with the comment's `html_url` as the target. The comment goes first because the status needs its URL:

```bash
gh api repos/{owner}/{repo}/statuses/{sha} \
  -f context='argos/verdict' \
  -f state='success' \
  -f target_url='{comment-html-url}' \
  -f description='approve at {short-sha}'
```

`{sha}` is the full head commit the review read (the one the marker abbreviates), never the branch tip now. The context is always `argos/verdict`. Take `html_url` from the create or edit response of the comment (`--jq .html_url`). `{sha}`, `{short-sha}` and `{comment-html-url}` are yours to fill; `gh` fills only `{owner}` and `{repo}`.

| Verdict | `state` |
|---|---|
| approve | `success` |
| request changes | `failure` |

Only a blocking finding fails the check, so a required `argos/verdict` holds a merge for a defect in the diff and for nothing else. Keep the description short, for example `request changes at a1b2c3d`.

A re-run on the same commit edits the comment per step 2 and sets the status again on the same sha with the same context. The forge keeps the latest status per context, so the result is one status, not two.

**A new head has no status.** A push after the verdict moves the head, and the forge does not carry statuses to it. Do not copy a status to a new head: the new head has not been reviewed until a review of it publishes its own. That absence is what makes a required `argos/verdict` check block an unreviewed push. The one exception is a verdict the review carried: when `git range-diff` shows every commit of the new head unchanged against the head the verdict was given on, the new range holds no merge commit (`git rev-list --merges` prints nothing, since `range-diff` does not show one), and the two patch ids are equal, the review publishes that verdict on the new head, a new comment under its marker and the status with the description `carried from <previous short-sha>`. That is a review deciding the new head holds no new code, not a status copied forward.

If the status call is refused, for example because the token cannot write statuses, report the refusal in what was published and do not change or withdraw the verdict. A missing status is what makes a required check block, which is the safe direction.

Do not push a fix-up commit, retarget the branch, change a label, assign anyone, request another reviewer, resolve a thread or close the pull request. A reviewer that fixes what it found is reviewing its own work on the next run, and the separation between the two parties is the only thing a second opinion is made of.

Report back what was published: the verdict, the marker, whether an existing comment was edited or a new one created, and the status set on the head or the refusal.

### The ruleset that requires the status

This is shown, not enabled. This procedure never creates or changes a ruleset; turning one on is the repository owner's decision. The body is in [`references/argos-verdict-ruleset.json`](references/argos-verdict-ruleset.json): a `required_status_checks` rule on the default branch whose only required context is `argos/verdict`, with `enforcement` set to `evaluate`. An owner can submit it with `gh api repos/{owner}/{repo}/rulesets --method POST --input ruleset.json`. `evaluate` needs GitHub Enterprise; elsewhere submit with `disabled` and turn it to `active` once checked. Where `evaluate` is available, start there: it records what the ruleset would have blocked without blocking. The status stops an unreviewed push, not a writer who sets the context themselves; closing that is a GitHub App with `integration_id` on the required check, or a ruleset that also requires a named reviewer. Landing does not need the status: where a ruleset requires it the forge holds the merge, and where none does landing proceeds as before.

## 6. Hand an approval to landing

When the verdict is approve, continue with `skills/landing-approved-changes/SKILL.md`, passing the pull request and the head commit from step 1. On any other verdict, stop here.

## When this skill does not apply

**There are no findings and no review was run.** This publishes a verdict; it does not stand in for having reached one. A comment saying nothing was checked is worse than no comment, because it occupies the place a real review would have gone.

**Answering the pull request's other reviewers.** People and other automated reviewers leave threads, and reading, aggregating or replying to them is somebody else's job. This procedure publishes one verdict and leaves every other thread alone.

**A repository that does not require the status.** The status is still set, and harmless; it blocks nothing until a ruleset names `argos/verdict`.

**Merging.** This publishes the verdict. `skills/landing-approved-changes/SKILL.md` lands an approved change, and names the changes it leaves to a person.

**A review published anywhere but a pull request.** A findings list handed back in a terminal, written into a file or sent to a person needs none of this: the marker, the idempotency and the paper trail all exist because the destination keeps a history that outlives the run.
