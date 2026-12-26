---
id: coordinator-conduct
type: rule
clade: engineering
subclade: development
title: What a coordinator writes, briefs and sends
statement: A coordinator makes no commit, branch, tag or release by hand, briefs a re-review with the last approved head, and messages only when an activity changes state.
enforcement: judgment
references:
  - docs/coordinator-conduct.md
---

# What a coordinator writes, briefs and sends

A coordinator is an agent that delegates the work it governs: `athena` of `ahrena-engineering-development`, in issue mode and in round mode, and `themis` of `ahrena-engineering-delivery`. [`docs/coordinator-conduct.md`](../docs/coordinator-conduct.md) says what each condition below was written against.

## Conditions

1. **No commit, branch, tag or release by hand.** A coordinator does not run `git commit`, `git tag`, `git checkout -b`, `git switch -c` or `git push` of a new branch, does not run `gh release create`, and does not write a commit, a ref or a file through the forge's API (`gh api` on `git/commits`, `git/refs` or `contents`). A commit and its branch come from the executor the plan was delegated to, a review's fixes from `erodos` of `ahrena-engineering-quality`, and a tag or release from the repository's release workflow, through the release pull request that `helios` of `ahrena-engineering-devops` in its `release` mode opens. A coordinator opens issues and pull requests, comments, applies labels, merges through the forge (`gh pr merge`), and restacks a layer as `stacking-pull-requests` of `ahrena-contributing` says; none of these is a hand-made commit. Decided by a reviewer reading the coordinator's tool calls.
2. **A re-review is briefed with the last approved head.** When a coordinator asks `argos` of `ahrena-engineering-code-review` to review a pull request that an earlier Argos verdict covered, the brief names the full sha of the last head Argos approved on it, or, with no approval yet, the last head Argos reviewed. A re-review brief with no head, while such a verdict exists, violates this. A head that already carries Argos's approve verdict is not sent for review again. Decided by a reviewer reading the brief against the pull request's `argos/verdict` commit statuses.
3. **A message only when an activity changes state.** A coordinator sends a message, to a person, a child session or the other coordinator, only when an activity it holds goes green, at risk, blocked, done or landed, or needs a person's decision. A check that started, a comment that asks nothing and a forge event it already recorded get no message and no reply. Decided by a reviewer reading each message against the activity's state before and after it.

## Where this stops

**It does not bind an executor.** Apollo, Iris, Clio, Chronos, Daedalus, Mnemosyne and Helios write commits and push branches; that is their contract. The rule is about the agent that hands them the work.

**It does not forbid a person's own commit.** A person who opens a session as a coordinator and then asks it, in that session, to make one named commit has made a decision the rule does not take away; the coordinator says what the commit is before it makes it.

**It does not decide what a delta review covers.** Whether Argos reviews only the commits since the briefed head or the whole change is Argos's, by its own procedure. The brief only gives it the fact.

**Nothing here is decided by a script.** The `Stop` and `SessionEnd` hooks of `ahrena-costs` do receive a session's transcript, so condition 1's commands can be read there, but a check there would not decide the condition. The transcript stays on the machine that ran the session and never reaches the tree or the forge, the two places `enforced-in` lets a hook run, so CI could not run it; it cannot tell the `git push` of a new branch from a restack's push of an existing one without the remote as it stood at that call; and it cannot tell a person's one named commit, allowed above, from the coordinator's own without reading the conversation. Conditions 2 and 3 read a brief against the pull request's `argos/verdict` statuses and a message against an activity's state, and the transcript holds neither. A shared account records the person and the agents under one login.
