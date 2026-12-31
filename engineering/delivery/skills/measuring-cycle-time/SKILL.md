---
name: measuring-cycle-time
description: Measure how long each phase of the agent cycle takes on a repository's merged pull requests — development, CI wait, Argos review, Argos rounds, approval to merge and total — and name the phase whose median breaks its budget. Use when a round or a person asks where the 30 minutes per plan go, before choosing which phase to make faster, or to take a baseline before and after such a fix.
type: skill
clade: engineering
subclade: delivery
---

# Measuring cycle time

The target is 30 minutes from a plan's first commit to its merge. An impression of where the time goes is not a measurement, so `scripts/cycle-time.py` reads the forge's history and gives, per merged pull request and per repository, how long each phase took. The fix then goes to the phase that costs the time.

## 1. Run it

`gh` must be authenticated with read access to each repository. Name the repositories and the window in days (30 by default):

```sh
python3 skills/measuring-cycle-time/scripts/cycle-time.py owner/repo [owner/other ...] --days 30 \
  --markdown cycle-time.md --json cycle-time.json
```

With neither file named, the Markdown goes to stdout. The Markdown has a table per repository and, folded under it, each pull request's numbers; the JSON carries the same, with an absent phase as `null`. Exit 1 means the forge did not answer: the message names the repository and not the forge's own text, so run the query in `scripts/cycle-time.graphql` with `gh api graphql` to read it.

## 2. Read each phase

All in minutes, per merged pull request. A head is a commit the forge ran checks on; its push is when its first check suite was created.

| phase | from | to |
|---|---|---|
| development | the first commit's author date | the pull request opened, or its first ready-for-review when it opened as a draft |
| ci_wait | each head's push | the last check on that head completing, summed over heads |
| review | each head's checks completing | its Argos verdict, summed over the heads that got one |
| rounds | | the number of heads whose verdict is request-changes |
| approval_to_merge | the last approve verdict | the merge |
| total | the first commit's author date | the merge |

A verdict is read from the `argos/verdict` commit status, from the `<!-- ahrena-review:N:sha verdict=... -->` marker on a comment's first line, and, where Argos runs in CI, from a check run named exactly `argos / argos` or `argos/verdict` (success approves, failure requests changes); that check run counts as review, not as CI wait. Any other check, such as `argos hook tests`, counts as CI wait. A pull request with no verdict has review, rounds and approval to merge absent, never zero, and is left out of those phases' medians. A pull request with no checks has CI wait absent the same way.

## 3. Read the budgets

Per repository the report gives the median and p90 of each phase over the pull requests that have it, and names each phase whose median exceeds its budget:

| phase | budget |
|---|---|
| development | 15 minutes |
| ci_wait | 10 minutes |
| review | 5 minutes |
| total | 30 minutes |

Rounds and approval to merge have no budget; read them beside review.

## When this skill does not apply

**Deciding the fix.** The report says which phase is slow, not why; making CI or review faster is its own issue, for the plugin that owns that phase.

**Pull requests beyond what the forge's search returns.** GitHub's search answers at most 1,000 pull requests per query, and the script reads the last 30 commits of each; a repository past that is measured over fewer `--days`.

<!--
Directory layout:

skills/measuring-cycle-time/
├── SKILL.md
└── scripts/
    ├── cycle-time.py           the measurement and the report
    ├── cycle-time.graphql      the query it sends through gh
    ├── test-cycle-time.py      the suite CI runs
    └── fixtures/
        ├── search-page-1.json  two pull requests: two heads with two verdicts, and none
        └── search-page-2.json  one reviewed by Argos in CI, converted to draft after opening

Flat. One level under skills/. A nested skill is invisible to DeepSeek.
-->
