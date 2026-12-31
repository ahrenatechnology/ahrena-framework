#!/usr/bin/env python3
"""Measure each phase of the agent cycle on a repository's merged pull requests.

Per merged pull request, in minutes: development, ci_wait, review, rounds (a
count), approval_to_merge and total, as ../SKILL.md defines them. A phase that
reads an Argos verdict is absent (null) where no verdict exists, never zero, and
is left out of the medians. Per repository: the median and p90 of each phase,
and each phase whose median exceeds its budget.

Usage:
    python3 cycle-time.py OWNER/REPO [...] [--days 30] [--markdown F] [--json F]

With neither file named, the Markdown goes to stdout. The forge is read through
`gh api graphql` (cycle-time.graphql), 20 pull requests a page.

Exit status: 0 done, 1 the forge did not answer, 2 a usage error.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

PHASES = ("development", "ci_wait", "review", "rounds", "approval_to_merge", "total")
BUDGETS = {"development": 15, "ci_wait": 10, "review": 5, "total": 30}
VERDICT_STATUS = "argos/verdict"
# The check runs that are Argos's review where it runs in CI: its job, and the
# verdict when it is published as a check run instead of a commit status.
VERDICT_CHECKS = frozenset({"argos / argos", VERDICT_STATUS})
MARKER = re.compile(
    r"<!-- ahrena-review:(?P<pr>[1-9][0-9]*):(?P<sha>[0-9a-f]{7,40})"
    r" verdict=(?P<verdict>approve|request-changes|comment) -->"
)
# A status or an Argos check run says its verdict through its state; any other
# state (pending, error, cancelled) is not a verdict.
VERDICTS = {"SUCCESS": "approve", "FAILURE": "request-changes"}
PENDING = {"PENDING", "EXPECTED"}

# The query lives beside the script so it can be read and tried with gh alone.
QUERY = (Path(__file__).resolve().parent / "cycle-time.graphql").read_text(encoding="utf-8")

# The forge answers JSON whose shape the query fixes; it is read, not typed.
Json = dict[str, Any]
Forge = Callable[[str, dict[str, str]], Json]
Marker = tuple[str, datetime | None, str]
Run = Callable[..., subprocess.CompletedProcess[str]]
Judged = dict[str, tuple[datetime, str]]


class ForgeError(Exception):
    """The forge did not answer. The message never carries the forge's own text."""


def gh_graphql(query: str, variables: dict[str, str], execute: Run = subprocess.run) -> Json:
    """One GraphQL call through gh, which holds the credentials."""
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for name, value in variables.items():
        args += ["-f", f"{name}={value}"]
    done = execute(args, capture_output=True, text=True, check=False)
    # What gh or the forge said can name a token or a private repository, so
    # only the fact of the failure leaves this function.
    if done.returncode != 0:
        raise ForgeError(f"gh api graphql exited {done.returncode}")
    try:
        answer: Json = json.loads(done.stdout)
    except json.JSONDecodeError:
        raise ForgeError("gh api graphql answered with something that is not JSON") from None
    if answer.get("errors"):
        raise ForgeError("the forge answered the query with errors")
    return answer


def fetch_pull_requests(repo: str, since: date, run: Forge) -> list[Json]:
    """Every pull request of `repo` merged on or after `since`, page by page."""
    search = f"repo:{repo} is:pr is:merged merged:>={since.isoformat()}"
    found: list[Json] = []
    cursor = None
    while True:
        variables = {"search": search, **({"cursor": cursor} if cursor else {})}
        page = run(QUERY, variables)["data"]["search"]
        found += [node for node in page["nodes"] if node]
        if not page["pageInfo"]["hasNextPage"]:
            return found
        cursor = page["pageInfo"]["endCursor"]


def moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def minutes(start: datetime | None, end: datetime | None) -> float | None:
    """Minutes from start to end, never negative; absent when either is."""
    return None if start is None or end is None else round(max(0.0, (end - start).total_seconds() / 60), 2)


def summed(values: list[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return round(sum(present), 2) if present else None


def reading(node: Json) -> tuple[str, datetime | None, datetime | None, str | None]:
    """A context of a head as (kind, started, finished, verdict)."""
    if node.get("__typename") == "StatusContext":
        at = moment(node.get("createdAt"))
        if node.get("context") == VERDICT_STATUS:
            return "verdict", at, at, VERDICTS.get(node.get("state", ""))
        return "check", at, None if node.get("state") in PENDING else at, None
    finished = moment(node.get("completedAt"))
    # Where Argos runs in CI its job is the review, so it is not CI wait.
    if node.get("name") in VERDICT_CHECKS:
        return "verdict", finished, finished, VERDICTS.get(node.get("conclusion") or "")
    # The suite is created when the head is pushed, before any job starts.
    return "check", moment((node.get("checkSuite") or {}).get("createdAt")), finished, None


def head(commit: Json) -> Json:
    """A commit CI ran on: when it was pushed, when its checks ended, its verdicts."""
    readings = [reading(node) for node in commit["statusCheckRollup"]["contexts"]["nodes"]]
    checks = [(start, end) for kind, start, end, _ in readings if kind == "check"]
    return {
        "oid": commit["oid"],
        "pushed": min((start for start, _ in checks if start), default=None),
        "checked": max((end for _, end in checks if end), default=None),
        "verdicts": [(end, said) for kind, _, end, said in readings if kind == "verdict" and said and end],
    }


def marker_verdicts(pr: Json, oids: list[str]) -> list[Marker]:
    """The review markers on this pull request, each tied to the head its sha prefixes."""
    found = []
    for comment in pr["comments"]["nodes"]:
        lines = (comment.get("body") or "").splitlines()
        match = MARKER.fullmatch(lines[0].strip()) if lines else None
        if match and match["pr"] == str(pr["number"]):
            oid = next((oid for oid in oids if oid.startswith(match["sha"])), match["sha"])
            found.append((oid, moment(comment.get("createdAt")), match["verdict"]))
    return found


def verdict_per_head(heads: list[Json], markers: list[Marker]) -> Judged:
    """Per head, when its verdict first appeared and what the latest one says.

    The status and the comment of one review land a few seconds apart; both are
    one verdict, published when the first of them appeared.
    """
    events: dict[str, list[tuple[datetime, str]]] = {}
    for one in heads:
        events.setdefault(one["oid"], []).extend(one["verdicts"])
    for oid, at, said in markers:
        if at is not None:
            events.setdefault(oid, []).append((at, said))
    return {oid: (min(seen)[0], max(seen)[1]) for oid, seen in events.items() if seen}


def ready_at(pr: Json) -> datetime | None:
    """When review could start: the first ready-for-review of a draft, else the opening."""
    for event in pr["timelineItems"]["nodes"]:
        # A conversion to draft before any ready-for-review means it opened ready.
        if event.get("__typename") == "ConvertToDraftEvent":
            break
        if event.get("__typename") == "ReadyForReviewEvent":
            return moment(event.get("createdAt"))
    return moment(pr["createdAt"])


def review_phases(heads: list[Json], judged: Judged, merged: datetime | None) -> Json:
    # No verdict means nothing was reviewed: absent, so no median counts a zero.
    if not judged:
        return {"review": None, "rounds": None, "approval_to_merge": None}
    checked = {one["oid"]: one["checked"] for one in heads}
    approvals = [at for at, said in judged.values() if said == "approve"]
    return {
        "review": summed([minutes(checked.get(oid), at) for oid, (at, _) in judged.items()]),
        "rounds": sum(1 for _, said in judged.values() if said == "request-changes"),
        "approval_to_merge": minutes(max(approvals), merged) if approvals else None,
    }


def measure(pr: Json) -> Json:
    """The phases of one merged pull request, in minutes."""
    commits = [node["commit"] for node in pr["commits"]["nodes"]]
    # A commit with no checks was never a head the forge ran CI on.
    heads = [head(commit) for commit in commits if commit.get("statusCheckRollup")]
    judged = verdict_per_head(heads, marker_verdicts(pr, [one["oid"] for one in heads]))
    first_nodes = pr["firstCommit"]["nodes"]
    first = moment(first_nodes[0]["commit"]["authoredDate"]) if first_nodes else None
    merged = moment(pr["mergedAt"])
    row = {"number": pr["number"], "development": minutes(first, ready_at(pr)),
           "ci_wait": summed([minutes(one["pushed"], one["checked"]) for one in heads]),
           "total": minutes(first, merged)}
    row.update(review_phases(heads, judged, merged))
    return {key: row[key] for key in ("number", *PHASES)}


def p90(values: list[float]) -> float:
    """The 90th percentile, interpolated between the two nearest ranks."""
    ordered = sorted(values)
    rank = 0.9 * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def aggregate(rows: list[Json]) -> dict[str, Json]:
    """Per phase: how many pull requests have it, its median and p90, and its budget."""
    phases: dict[str, Json] = {}
    for phase in PHASES:
        values = [row[phase] for row in rows if row[phase] is not None]
        median = statistics.median(values) if values else None
        budget = BUDGETS.get(phase)
        over = budget is not None and median is not None and median > budget
        phases[phase] = {"n": len(values), "median": median, "p90": p90(values) if values else None,
                         "budget": budget, "over": over}
    return phases


def over_budget(phases: dict[str, Json]) -> list[str]:
    return [phase for phase in PHASES if phases[phase]["over"]]


def build_report(repos: list[str], days: int, since: date, run: Forge) -> Json:
    repositories: list[Json] = []
    report = {"window": {"days": days, "since": since.isoformat()}, "budgets": BUDGETS, "repositories": repositories}
    for repo in repos:
        try:
            rows = [measure(pr) for pr in fetch_pull_requests(repo, since, run)]
        except ForgeError as failure:
            raise ForgeError(f"{repo}: {failure}") from None
        phases = aggregate(rows)
        repositories.append({"repository": repo, "pull_requests": len(rows), "phases": phases,
                             "over_budget": over_budget(phases), "per_pull_request": rows})
    return report


def shown(value: float | int | None, absent: str = "-") -> str:
    return absent if value is None else str(value) if isinstance(value, int) else f"{value:.1f}"


def repository_section(repo: Json) -> list[str]:
    over = ", ".join(repo["over_budget"]) or "none"
    lines = [f"## {repo['repository']}", "", f"{repo['pull_requests']} merged pull requests. Over budget: {over}.",
             "", "| phase | n | median (min) | p90 (min) | budget (min) | |", "|---|---|---|---|---|---|"]
    for phase in PHASES:
        cell = repo["phases"][phase]
        flag = "over" if cell["over"] else ""
        lines.append(f"| {phase} | {cell['n']} | {shown(cell['median'])} | {shown(cell['p90'])} "
                     f"| {shown(cell['budget'])} | {flag} |")
    # Each pull request's own numbers, folded so the aggregate stays readable.
    lines += ["", "<details><summary>Per pull request</summary>", "",
              "| pull request | " + " | ".join(PHASES) + " |", "|---" * (len(PHASES) + 1) + "|"]
    for row in repo["per_pull_request"]:
        cells = " | ".join(shown(row[phase], "absent") for phase in PHASES)
        lines.append(f"| {row['number']} | {cells} |")
    return lines + ["", "</details>", ""]


def render_markdown(report: Json) -> str:
    window = report["window"]
    lines = [f"# Cycle time of merged pull requests, last {window['days']} days (since {window['since']})", ""]
    for repo in report["repositories"]:
        lines += repository_section(repo)
    return "\n".join(lines)


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def main(argv: list[str], run: Forge = gh_graphql, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repositories", nargs="+", metavar="OWNER/REPO")
    parser.add_argument("--days", type=positive, default=30)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    since = (today or datetime.now(timezone.utc).date()) - timedelta(days=args.days)
    try:
        report = build_report(args.repositories, args.days, since, run)
    except ForgeError as failure:
        print(f"refused: {failure}; run gh api graphql by hand to read the forge's answer", file=sys.stderr)
        return 1
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.write_text(render_markdown(report), encoding="utf-8")
    if not (args.json or args.markdown):
        print(render_markdown(report), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
