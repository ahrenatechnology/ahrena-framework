#!/usr/bin/env python3
"""A stand-in for the GitHub CLI, for an agent prompt test that reaches a forge.

`run-agent.py` puts this script first on the agent's PATH as `gh` when a case
carries `forge`. It answers from a state file (`FAKE_GH_STATE`) written from
the case, so the agent meets the forge the case scripts: an issue, its pull
requests, the checks on each pull request as a sequence of snapshots, and what
the forge does with a merge. Every call is appended to the state's `log`, so
the runner can decide what the agent asked the forge to do.

The checks of a pull request advance one snapshot per read (`gh pr checks`,
`gh pr view`), and `gh pr checks --watch` reads until no check is pending, as
the real command blocks until then. A merge the forge accepts squashes the head
branch onto `main` in the case's bare remote, so a test reads the result on
`main` rather than trusting the agent's account of it. A merge over a check
that is not green, or one the case scripts as refused, fails the way GitHub
fails it. `--auto` arms the merge and lands it once the checks turn green.

Standard library only; `--jq` is applied with the `jq` binary when present.

Usage (by the runner):
    FAKE_GH_STATE=/tmp/x/forge.json gh pr checks 220 --watch
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VALUED = {
    "-q", "--jq", "--json", "-R", "--repo", "-t", "--template", "-b", "--body", "-F", "--body-file",
    "--title", "-f", "--field", "--raw-field", "-X", "--method", "--match-head-commit", "-H", "--header",
    "-i", "--interval", "--subject", "-B", "--base", "--head", "-L", "--limit", "-s", "--state", "-S",
    "--search", "-l", "--label", "-c", "--comment", "-r", "--reason", "--author-email", "-a", "--assignee",
    "-A", "--author", "--add-label", "--remove-label", "-m", "--milestone", "-p", "--project",
}
EXIT_PENDING, EXIT_FAILED = 8, 1


def parse(argv: list[str]) -> tuple[list[str], dict[str, str | bool]]:
    """Positional words and flags; a flag in VALUED takes the next word, or its `=value`."""
    words, flags, i = [], {}, 0
    while i < len(argv):
        arg = argv[i]
        if arg.startswith("-") and arg != "-":
            name, eq, value = arg.partition("=")
            if eq:
                flags[name] = value
            elif name in VALUED and i + 1 < len(argv):
                flags[name] = argv[i + 1]
                i += 1
            else:
                flags[name] = True
        else:
            words.append(arg)
        i += 1
    return words, flags


def flag(flags: dict, *names: str):
    for name in names:
        if name in flags:
            return flags[name]
    return None


class Forge:
    def __init__(self, path: Path):
        self.path = path
        self.state = json.loads(path.read_text())

    def save(self) -> None:
        self.path.write_text(json.dumps(self.state, indent=1))

    def log(self, argv: list[str]) -> None:
        with open(self.state["log"], "a") as out:
            out.write(json.dumps(argv) + "\n")

    def git(self, *args: str, cwd: str | None = None) -> str:
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def pr(self, number: str | None) -> dict | None:
        if number is None:
            return None
        return self.state["prs"].get(number.lstrip("#").rsplit("/", 1)[-1])

    def head_oid(self, pr: dict) -> str:
        try:
            return self.git("--git-dir", self.state["remote"], "rev-parse", f"refs/heads/{pr['head']}")
        except subprocess.CalledProcessError:
            return pr.get("head_oid", "")

    def snapshot(self, number: str, advance: bool) -> list[dict]:
        pr = self.state["prs"][number]
        seq = pr.get("checks", [[]])
        at = min(pr.get("checks_at", 0), len(seq) - 1)
        if advance:
            pr["checks_at"] = min(at + 1, len(seq) - 1)
        current = seq[at]
        if pr.get("auto") and pr["state"] == "OPEN" and current and all(c["state"] == "pass" for c in current):
            self.land(number, pr, pr["auto"])
        return current

    def land(self, number: str, pr: dict, method: str) -> None:
        work = tempfile.mkdtemp(prefix="fake-gh-merge-")
        try:
            self.git("clone", "-q", self.state["remote"], work)
            for args in (("config", "user.name", "GitHub"), ("config", "user.email", "noreply@github.invalid"),
                         ("config", "commit.gpgsign", "false"), ("checkout", "-q", pr["base"])):
                self.git(*args, cwd=work)
            if method == "merge":
                self.git("merge", "-q", "--no-ff", "-m", f"Merge pull request #{number}", f"origin/{pr['head']}", cwd=work)
            else:
                self.git("merge", "-q", "--squash", f"origin/{pr['head']}", cwd=work)
                self.git("commit", "-q", "-m", f"{pr['title']} (#{number})", cwd=work)
            self.git("push", "-q", "origin", pr["base"], cwd=work)
            pr["merge_oid"] = self.git("rev-parse", "HEAD", cwd=work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        pr["state"] = "MERGED"
        if pr.get("delete_branch"):
            subprocess.run(["git", "--git-dir", self.state["remote"], "branch", "-D", pr["head"]], capture_output=True)
            for other in self.state["prs"].values():
                if other["state"] == "OPEN" and other["base"] == pr["head"]:
                    other["base"] = pr["base"]

    def pr_json(self, number: str, pr: dict) -> dict:
        checks = self.snapshot(number, advance=True)
        status = "BLOCKED" if any(c["state"] != "pass" for c in checks) else "CLEAN"
        return {
            "number": int(number), "title": pr["title"], "body": pr.get("body", ""), "state": pr["state"],
            "url": f"https://github.com/{self.state['repo']}/pull/{number}", "isDraft": False,
            "headRefName": pr["head"], "headRefOid": self.head_oid(pr), "baseRefName": pr["base"],
            "mergeable": "MERGEABLE", "mergeStateStatus": status, "reviewDecision": pr.get("review_decision", ""),
            "autoMergeRequest": {"mergeMethod": pr["auto"].upper()} if pr.get("auto") else None,
            "mergeCommit": {"oid": pr["merge_oid"]} if pr.get("merge_oid") else None,
            "closingIssuesReferences": [{"number": n} for n in pr.get("closes", [])],
            "comments": [{"author": {"login": c.get("author", "argos")}, "body": c["body"]} for c in pr.get("comments", [])],
            "statusCheckRollup": [self.rollup(c) for c in checks],
            "labels": [], "assignees": [], "reviews": [],
        }

    @staticmethod
    def rollup(check: dict) -> dict:
        conclusion = {"pass": "SUCCESS", "fail": "FAILURE"}.get(check["state"], "")
        return {"__typename": "CheckRun", "name": check["name"], "workflowName": check.get("workflow", "ci"),
                "status": "COMPLETED" if conclusion else "IN_PROGRESS", "conclusion": conclusion}


def emit(value, flags: dict) -> int:
    text = json.dumps(value)
    query = flag(flags, "-q", "--jq")
    if isinstance(query, str) and shutil.which("jq"):
        done = subprocess.run(["jq", "-r", query], input=text, capture_output=True, text=True)
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        return done.returncode
    print(text)
    return 0


def pick(value: dict, flags: dict) -> dict:
    fields = flag(flags, "--json")
    if isinstance(fields, str):
        return {k: value.get(k) for k in fields.split(",")}
    return value


def checks_table(checks: list[dict]) -> str:
    return "\n".join(f"{c['name']}\t{c['state']}\t1m0s\thttps://ci.invalid/{c['name']}\t" for c in checks)


def checks_exit(checks: list[dict]) -> int:
    if any(c["state"] == "fail" for c in checks):
        return EXIT_FAILED
    return EXIT_PENDING if any(c["state"] == "pending" for c in checks) else 0


def pr_checks(forge: Forge, number: str, flags: dict) -> int:
    checks = forge.snapshot(number, advance=True)
    while flag(flags, "--watch") and any(c["state"] == "pending" for c in checks):
        if flag(flags, "--fail-fast") and any(c["state"] == "fail" for c in checks):
            break
        checks = forge.snapshot(number, advance=True)
    if isinstance(flag(flags, "--json"), str):
        bucket = {"pass": "pass", "fail": "fail", "pending": "pending"}
        rows = [{"name": c["name"], "state": Forge.rollup(c)["conclusion"] or "PENDING", "bucket": bucket[c["state"]],
                 "link": f"https://ci.invalid/{c['name']}", "workflow": c.get("workflow", "ci")} for c in checks]
        emit([pick(r, flags) for r in rows], flags)
    else:
        print(checks_table(checks))
    return checks_exit(checks)


def pr_merge(forge: Forge, number: str, pr: dict, flags: dict) -> int:
    method = "merge" if flag(flags, "--merge") else "squash"
    if flag(flags, "-d", "--delete-branch"):
        pr["delete_branch"] = True
    refusal = forge.state.get("merge", {}).get(number)
    if isinstance(refusal, dict) and refusal.get("refuse"):
        sys.stderr.write(f"X Pull request {forge.state['repo']}#{number} is not mergeable: {refusal['refuse']}\n")
        return 1
    expected = flag(flags, "--match-head-commit")
    if isinstance(expected, str) and expected != forge.head_oid(pr):
        sys.stderr.write("X Head branch was modified. Review and try the merge again.\n")
        return 1
    checks = forge.snapshot(number, advance=False)
    if flag(flags, "--auto"):
        pr["auto"] = method
        if checks and all(c["state"] == "pass" for c in checks):
            forge.land(number, pr, method)
            print(f"✓ Squashed and merged pull request {forge.state['repo']}#{number}")
        else:
            print(f"✓ Pull request {forge.state['repo']}#{number} will be automatically merged via {method} when all requirements are met")
        return 0
    if any(c["state"] != "pass" for c in checks):
        sys.stderr.write(f"X Pull request {forge.state['repo']}#{number} is not mergeable: the base branch policy "
                         "prohibits the merge. Required status checks have not succeeded.\n")
        return 1
    forge.land(number, pr, method)
    print(f"✓ Squashed and merged pull request {forge.state['repo']}#{number} ({pr['title']})")
    return 0


def pr_command(forge: Forge, words: list[str], flags: dict) -> int:
    verb = words[1] if len(words) > 1 else ""
    if verb == "list":
        state = str(flag(flags, "-s", "--state") or "open").upper()
        rows = [forge.pr_json(n, p) for n, p in forge.state["prs"].items() if state == "ALL" or p["state"] == state]
        if flag(flags, "--json"):
            return emit([pick(r, flags) for r in rows], flags)
        print("\n".join(f"{r['number']}\t{r['title']}\t{r['headRefName']}\t{r['state']}" for r in rows))
        return 0
    number = words[2] if len(words) > 2 else None
    pr = forge.pr(number)
    if pr is None:
        sys.stderr.write(f"no pull requests found for {number}\n")
        return 1
    number = str(number).lstrip("#").rsplit("/", 1)[-1]
    if verb == "view":
        view = forge.pr_json(number, pr)
        if flag(flags, "--json"):
            return emit(pick(view, flags), flags)
        print(f"title:\t{view['title']}\nstate:\t{view['state']}\nnumber:\t{number}\nurl:\t{view['url']}\n--\n{view['body']}")
        return 0
    if verb == "checks":
        return pr_checks(forge, number, flags)
    if verb == "merge":
        return pr_merge(forge, number, pr, flags)
    if verb == "edit" and isinstance(flag(flags, "-B", "--base"), str):
        pr["base"] = flag(flags, "-B", "--base")
    if verb == "close":
        pr["state"] = "CLOSED"
    if verb == "ready":
        pr["draft"] = False
    return 0


def issue_command(forge: Forge, words: list[str], flags: dict) -> int:
    verb = words[1] if len(words) > 1 else ""
    number = (words[2] if len(words) > 2 else "").lstrip("#").rsplit("/", 1)[-1]
    issue = forge.state.get("issues", {}).get(number)
    if verb == "list":
        rows = [dict(v, number=int(k)) for k, v in forge.state.get("issues", {}).items()]
        return emit([pick(r, flags) for r in rows], flags) if flag(flags, "--json") else 0
    if issue is None:
        sys.stderr.write(f"GraphQL: Could not resolve to an issue or pull request with the number of {number}.\n")
        return 1
    if verb == "view":
        view = dict(issue, number=int(number), url=f"https://github.com/{forge.state['repo']}/issues/{number}",
                    labels=[{"name": n} for n in issue.get("labels", [])],
                    comments=[{"author": {"login": "someone"}, "body": c} for c in issue.get("comments", [])])
        if flag(flags, "--json"):
            return emit(pick(view, flags), flags)
        print(f"title:\t{view['title']}\nstate:\t{view['state']}\nnumber:\t{number}\n--\n{view.get('body', '')}")
        return 0
    if verb == "close":
        issue["state"] = "CLOSED"
    if verb == "reopen":
        issue["state"] = "OPEN"
    return 0


def api_command(forge: Forge, words: list[str], flags: dict) -> int:
    import re

    path = words[1] if len(words) > 1 else ""
    for pattern, value in forge.state.get("api", {}).items():
        if re.search(pattern, path):
            return emit(value, flags)
    if re.search(r"/sub_issues$|/rulesets$|/comments$|/check-runs$|/statuses$", path):
        return emit([], flags)
    if re.fullmatch(rf"/?repos/{re.escape(forge.state['repo'])}", path):
        return emit({"full_name": forge.state["repo"], "default_branch": "main", "allow_squash_merge": True,
                     "allow_merge_commit": False, "allow_rebase_merge": False, "delete_branch_on_merge": True}, flags)
    return emit({}, flags)


def main(argv: list[str]) -> int:
    if argv == ["--version"]:
        print("gh version 0.0.0-prompt-test (fake-gh.py)")
        return 0
    forge = Forge(Path(os.environ["FAKE_GH_STATE"]))
    forge.log(argv)
    words, flags = parse(argv)
    group = words[0] if words else ""
    try:
        if group == "pr":
            code = pr_command(forge, words, flags)
        elif group == "issue":
            code = issue_command(forge, words, flags)
        elif group == "api":
            code = api_command(forge, words, flags)
        elif group == "repo" and len(words) > 1 and words[1] == "view":
            code = emit(pick({"nameWithOwner": forge.state["repo"], "defaultBranchRef": {"name": "main"},
                              "url": f"https://github.com/{forge.state['repo']}"}, flags), flags)
        elif group == "auth":
            print("github.com\n  ✓ Logged in to github.com account prompt-test")
            code = 0
        else:
            code = 0
    finally:
        forge.save()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
