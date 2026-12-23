---
id: github-tools
type: rule
clade: foundation
title: GitHub API work inside Ahrena Code
statement: Use Ahrena Code's tools for GitHub API work when the session exposes them; use gh when it does not, and for commands no tool covers.
enforcement: judgment
---

# GitHub API work inside Ahrena Code

In a session that exposes Ahrena Code's tools (`mcp__ahrena-code__<name>`), a `gh` command this table maps is not run: its tool is called instead. Agents and skills keep writing the `gh` command, which says what the step needs; this table is the only place that maps it.

| Command | Tool |
|---|---|
| `gh pr view`, `gh pr diff` | `pull_request_read` |
| `gh pr checks` | `pull_request_read`, section `checks` |
| `gh pr list` | `pull_request_list` |
| `gh pr create` | `pull_request_create` |
| `gh pr edit` (title, body, labels, reviewers), `gh pr ready` | `pull_request_update` |
| `gh pr comment` | `pull_request_respond`, without `reviewThreadId` |
| `gh pr review` | `pull_request_review` |
| `gh pr merge` | `pull_request_merge` |
| `gh run list`, `gh run view` | `ci_runs`; `ci_logs` for the failing logs of a pull request |
| `gh issue list` | `list_issues` |
| `gh issue view` | `read_issue`; `issue_relations` for its parent, sub-issues and linked pull requests |
| `gh issue create` | `create_issue` |
| `gh issue edit` | `issue_update` |
| `gh issue comment` | `comment_on_issue` |
| `gh issue close`, `gh issue reopen` | `set_issue_state` |
| `gh repo view` | `repository_read` |
| `gh api`, a GET under `/repos/`, `/orgs/{org}/teams` or `/rate_limit` | `github_api_read`; `issue_relations` for sub-issues |

## Conditions

Each is decided by a reviewer reading the session's calls.

1. **A mapped command goes to its tool when the session exposes that tool.** When it does not, run the `gh` command as written.
2. **A call keeps the command's target and flags.** `gh` takes the repository from the checkout and a tool takes it from the thread, so name it: `repository` on the pull-request tools, `scope` on `create_issue`, `url` on the other issue tools. When the thread is on another repository and the tool accepts none of these, run the `gh` command. On a merge, `--squash` becomes `method: squash` and `--match-head-commit <sha>` becomes `expectedHeadSha`, with the same sha. Set `auto` only where the step's command has `--auto`.
3. **What no tool covers runs as written.** Creating a sub-issue or a dependency, setting a commit status or an issue type, changing a pull request's base, editing a comment, GraphQL and `gh stack` have no tool. Neither has a command line that sends `gh`'s output to a file or to another program, by a redirect, a pipe or a command substitution: a tool returns its result to you, in another shape, so run that line as written and never retype a tool's result into the file or the program. When a tool covers part of a command, call it for that part and run `gh` for the rest only. A field the step needs and the tool does not return is read afterwards with a GET: a new comment's `html_url` comes from `repos/<owner>/<repo>/issues/<n>/comments`, never from the tool's `url`, which is the pull request's, and never built from the tool's comment `id`, which is not the number in the link.
4. **A denied command is reported, not worked around.** Name the command and the denial in the output, and do not try another route: `curl`, a token, a wrapper.
5. **The tool changes the route, not the permission.** What an agent's body forbids through `gh` it also forbids through a tool.

## Where this stops

`git push`, `git fetch`, `git clone`, `gh auth`, `gh pr checkout` and `gh repo clone` stay as they are, in every session. Scripts and CI jobs that call `gh` themselves are not rewritten to this table.
