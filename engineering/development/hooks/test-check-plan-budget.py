#!/usr/bin/env python3
"""Tests for check-plan-budget.py.

The hook is loaded as a module and driven with an injected clock and a
throwaway state directory, so no case waits. Each refusal is paired with the
call it must let through: a write before the budget, a commit and a push after
it, a read after it, another agent's write, and the main session's.

The cases decide:
- #520/AC-1: a builder's write after its plan's budget has passed is refused,
  with a message that tells it to return a split of the plan or the
  reason it needs more.
- #520/AC-2: a builder's write before the budget, and its commit and push
  after it, go through.
- #520/AC-3: a tool call by an agent that is not a builder, or by the main
  session, is never refused by the budget.
- #520/AC-4: the budget is read from an environment variable when set.
- #531/AC-1: with no AHRENA_PLAN_BUDGET_MINUTES, the budget is 30 minutes: a
  write at minute 31 is refused and at minute 29 is allowed.
- #531/AC-2: the refusal asks for the stop report: what is done, what remains,
  and why the plan overran.
- #531/AC-3: each of the seven executor definitions states, under
  `## When blocked`, the 30-minute ceiling, the hook that enforces it and the
  three parts of the stop report.
- #531/AC-4: Athena's step 7 names the two exits from a builder stopped at the
  ceiling, re-slicing at step 3 or the cause to the person, and forbids
  relaunching the same plan past the ceiling.
- #558/AC-1: Athena's step 7 stacks the plans re-sliced at the ceiling on the
  plan that hit it, whose pushed branch is the bottom layer.
- #558/AC-2: Athena's step 12 holds every layer of a ceiling-split stack, no
  merge and no auto-merge, until every layer is open and every check passed,
  then lands it bottom first in one pass without asking between layers.
- #558/AC-3: `stacking-pull-requests` has a section "A stack that lands whole"
  that holds every layer until all are open and green and lands them on both
  the native and the framework-run path.
- #662/AC-1: the clock is the plan's, not the invocation's. Two runs of one
  plan share it and the second is stopped with the stop report; a new plan
  starts a fresh one; a coordinator (Athena, Themis or Auto) is stopped at the
  ceiling of the plan it delegated; and a relaunch or a resume of an exhausted
  plan is refused, naming the two ways forward.

Usage:
    python3 engineering/development/hooks/test-check-plan-budget.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

HOOK = Path(__file__).resolve().parent / "check-plan-budget.py"
REPO = Path(__file__).resolve().parents[3]
EXECUTORS = (
    "engineering/backend/agents/apollo.md", "engineering/frontend/agents/iris.md",
    "engineering/frontend/agents/daedalus.md", "engineering/database/agents/chronos.md",
    "engineering/data/agents/clio.md", "engineering/data/agents/mnemosyne.md",
    "engineering/devops/agents/helios.md",
)
ATHENA = "engineering/development/agents/athena.md"
STACKING = "contributing/skills/stacking-pull-requests/SKILL.md"
CEILING = ("A plan has 30 minutes", "hooks/check-plan-budget.py", "names what is done",
           "`needs:` what remains", "why the plan overran")
EXITS = ("30-minute ceiling", "re-slice what remains into smaller plans at step 3",
         "each again under the 30-minute ceiling", "bring it to the person in one line",
         "Never relaunch the same plan", "to continue past the ceiling")
RESTACK = ("and stack them on the plan that hit the ceiling",
           "the plan that hit the ceiling keeps its pushed branch as the bottom layer",
           "each is delegated here with `base` set to the branch of the layer below it")
WHOLE = ("A stack born of a ceiling split at step 7 lands whole",
         "until every layer of that split has its pull request open",
         "every check on every layer has passed", "merge none of its layers and turn on auto-merge on none",
         "a stack still missing a layer is never merged", "merge it bottom first in one pass",
         "without asking the person between layers")
LANDS_WHOLE = ("Hold every layer", "merge none and turn on auto-merge on none", "until every layer is open",
               "every check on every layer has passed", "land it in one pass, bottom first",
               "asking nobody between layers", "on the native path `gh stack merge <top-pr> --yes --squash`",
               "on the framework-run path step 8 for each layer in turn")
APOLLO = "ahrena-engineering-backend:apollo"
ARGOS = "ahrena-engineering-code-review:argos"
ATHENA_ROLE = "ahrena-engineering-development:athena"
BRIEF = "branch: feat/441-quote\nplan: #441, the shipping quote\ncriteria: AC-1 of #440\nbase: main"
START = 1_000_000.0
MINUTE = 60.0
PAST = 31
BEFORE = 29
# Any: a hook event and the hook's reply are decoded JSON for the harness.
Event = dict[str, Any]


def load_hook() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_plan_budget", HOOK)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {HOOK}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def event(tool: str, tool_input: Event, agent: str | None = APOLLO,
          agent_id: str | None = "agent-1") -> Event:
    found: Event = {"session_id": "s-1", "tool_name": tool, "tool_input": tool_input}
    if agent:
        found["agent_type"] = agent
    if agent_id:
        found["agent_id"] = agent_id
    return found


def write(agent: str | None = APOLLO, agent_id: str | None = "agent-1") -> Event:
    return event("Write", {"file_path": "/tmp/x.py", "content": "x"}, agent, agent_id)


def bash(command: str) -> Event:
    return event("Bash", {"command": command})


def denied(decision: Event) -> bool:
    return bool(decision.get("hookSpecificOutput", {}).get("permissionDecision") == "deny")


class Clock:
    """Runs the hook against one state directory and one environment."""

    def __init__(self, hook: ModuleType, root: Path, env: dict[str, str] | None = None) -> None:
        self.hook, self.root, self.env = hook, root, env or {}

    def at(self, minutes: float, call: Event) -> Event:
        result: Event = self.hook.evaluate(call, self.env, self.root, START + minutes * MINUTE)
        return result

    def started(self, call: Event | None = None) -> Clock:
        self.at(0, call or event("Read", {"file_path": "/tmp/x.py"}))
        return self


Case = tuple[str, Callable[[Path], bool]]


def refusals(hook: ModuleType) -> list[Case]:
    """#520/AC-1: every write after the budget is refused, and says what to return."""
    writes = [
        ("Write", {"file_path": "/a"}), ("Edit", {"file_path": "/a"}),
        ("MultiEdit", {"file_path": "/a"}), ("NotebookEdit", {"notebook_path": "/a"}),
        ("Bash", {"command": "rm -rf build"}), ("Bash", {"command": "echo x > out.txt"}),
        ("Bash", {"command": "cat a; touch b"}), ("Bash", {"command": "git -C /p reset --hard"}),
        ("Bash", {"command": "python3 -m pytest"}), ("Bash", {"command": "sed -i s/a/b/ f"}),
        ("Bash", {"command": "ls $(rm x)"}), ("Bash", {"command": "find . -delete"}),
        ("Bash", {"command": "git status\nmkdir x"}), ("Bash", {"command": "git -C /p branch -D old"}),
    ]
    cases: list[Case] = [
        (f"#520/AC-1 {tool} {args} after the budget",
         lambda root, t=tool, a=args: denied(Clock(hook, root).started().at(PAST, event(t, a))))
        for tool, args in writes
    ]

    def says_what_to_return(root: Path) -> bool:
        decision = Clock(hook, root).started().at(PAST, write())
        reason = str(decision.get("hookSpecificOutput", {}).get("permissionDecisionReason", ""))
        return all(word in reason for word in ("NEEDS_APPROVAL", "split", "BLOCKED", "[plan-budget]"))

    cases.append(("#520/AC-1 the refusal names NEEDS_APPROVAL with a split, or BLOCKED", says_what_to_return))

    def asks_for_the_stop_report(root: Path) -> bool:
        """#531/AC-2: the refusal names what is done, what remains and why it overran."""
        decision = Clock(hook, root).started().at(PAST, write())
        reason = str(decision.get("hookSpecificOutput", {}).get("permissionDecisionReason", ""))
        parts = ("what is done", "what remains", "why it overran", "plan bigger than it looked",
                 "slow test", "missing input", "under 30 minutes", "only the person")
        return all(part in reason for part in parts)

    cases.append(("#531/AC-2 the refusal asks for what is done, what remains and why it overran",
                  asks_for_the_stop_report))
    return cases


def passes(hook: ModuleType) -> list[Case]:
    """#520/AC-2: a write before the budget, and a commit, push or read after it, go through."""
    after = [
        "git commit -m 'feat: x'", "git -C /p push", "git add -A && git commit -m x",
        "git -C /p add f.py && git -C /p commit -m \"$(cat <<'EOF'\nfeat: x\n\nbody\nEOF\n)\"",
        "git commit -F - <<'EOF'\nfeat: x\nEOF", "git status", "ls -la | head -5",
        "git log --oneline -3 2>&1", "grep -rn x . > /dev/null", "git push -u origin feat/520-x",
        "git -C /p branch --show-current",
    ]
    cases: list[Case] = [
        (f"#520/AC-2 Bash {command!r} after the budget",
         lambda root, c=command: not denied(Clock(hook, root).started().at(PAST, bash(c))))
        for command in after
    ]
    cases += [
        ("#520/AC-2 a write before the budget",
         lambda root: not denied(Clock(hook, root).started().at(BEFORE, write()))),
        ("#520/AC-2 a read after the budget",
         lambda root: not denied(Clock(hook, root).started().at(PAST, event("Read", {"file_path": "/a"})))),
        ("#520/AC-2 the clock starts at the builder's first call, not before",
         lambda root: not denied(Clock(hook, root).at(PAST, write()))),
        ("#520/AC-2 each invocation keeps its own clock",
         lambda root: not denied(Clock(hook, root).started().at(PAST, write(agent_id="agent-2")))),
    ]
    return cases


def untouched(hook: ModuleType) -> list[Case]:
    """#520/AC-3: other agents and the main session are never refused."""
    def other(agent: str | None, agent_id: str | None) -> Callable[[Path], bool]:
        def check(root: Path) -> bool:
            clock = Clock(hook, root).started(write(agent, agent_id))
            return not denied(clock.at(60, write(agent, agent_id)))
        return check

    return [
        ("#520/AC-3 a reviewer agent", other(ARGOS, "agent-r")),
        ("#520/AC-3 the coordinator", other("ahrena-engineering-development:athena", "agent-a")),
        ("#520/AC-3 a built-in agent", other("Explore", "agent-e")),
        ("#520/AC-3 the main session", other(None, None)),
        ("#520/AC-3 a main session started with --agent", other(APOLLO, None)),
    ]


def budgets(hook: ModuleType) -> list[Case]:
    """#520/AC-4 and #531/AC-1: the budget comes from AHRENA_PLAN_BUDGET_MINUTES, and is 30 otherwise."""
    def at(minutes: float, env: dict[str, str] | None) -> Callable[[Path], bool]:
        return lambda root: denied(Clock(hook, root, env).started().at(minutes, write()))

    five = {"AHRENA_PLAN_BUDGET_MINUTES": "5"}
    return [
        ("#520/AC-4 a budget of 5 refuses at 6 minutes", at(6, five)),
        ("#520/AC-4 a budget of 5 allows at 4 minutes", lambda root: not at(4, five)(root)),
        ("#531/AC-1 the default allows at 29 minutes", lambda root: not at(29, None)(root)),
        ("#531/AC-1 the default refuses at 31 minutes", at(31, None)),
        ("#531/AC-1 the default allows at 16 minutes, past the old 15", lambda root: not at(16, None)(root)),
        ("#531/AC-1 an unreadable value falls back to 30",
         lambda root: not at(29, {"AHRENA_PLAN_BUDGET_MINUTES": "x"})(root)),
        ("#531/AC-1 an unreadable value refuses at 31", at(31, {"AHRENA_PLAN_BUDGET_MINUTES": "x"})),
    ]


def section(path: str, heading: str) -> str:
    """The text under a `## ` heading of a definition, up to the next one."""
    lines = (REPO / path).read_text(encoding="utf-8").splitlines()
    if heading not in lines:
        return ""
    body = lines[lines.index(heading) + 1:]
    end = next((i for i, line in enumerate(body) if line.startswith("## ")), len(body))
    return "\n".join(body[:end])


def step(path: str, number: int) -> str:
    """The paragraph of a numbered procedure step."""
    lines = (REPO / path).read_text(encoding="utf-8").splitlines()
    return next((line for line in lines if line.startswith(f"{number}. ")), "")


def definitions() -> list[Case]:
    """#531/AC-3, #531/AC-4 and #558: the ceiling and its stack are stated where each agent reads them."""
    def names(text: Callable[[], str], phrases: tuple[str, ...]) -> Callable[[Path], bool]:
        return lambda _: all(phrase in text() for phrase in phrases)

    cases: list[Case] = [
        (f"#531/AC-3 {path} states the 30-minute ceiling and the stop report",
         names(partial(section, path, "## When blocked"), CEILING))
        for path in EXECUTORS
    ]
    cases.append(("#531/AC-4 Athena's step 7 names the two exits and forbids continuing past the ceiling",
                  names(partial(step, ATHENA, 7), EXITS)))
    cases += [
        ("#558/AC-1 Athena's step 7 stacks the re-sliced plans on the plan that hit the ceiling",
         names(partial(step, ATHENA, 7), RESTACK)),
        ("#558/AC-2 Athena's step 12 holds a ceiling-split stack until whole, then lands it in one pass",
         names(partial(step, ATHENA, 12), WHOLE)),
        ("#558/AC-3 stacking-pull-requests holds every layer and lands the stack whole on both paths",
         names(partial(section, STACKING, "## A stack that lands whole"), LANDS_WHOLE)),
    ]
    return cases


def agent_run(root: Path, agent_id: str, brief: str, tool: str = "Write") -> Event:
    """A builder's call, with the brief that started it at the top of its transcript."""
    transcript = root / "transcripts" / "s-1.jsonl"
    own = transcript.with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl"
    own.parent.mkdir(parents=True, exist_ok=True)
    line = {"type": "user", "agentId": agent_id, "message": {"role": "user", "content": brief}}
    own.write_text(json.dumps(line) + "\n", encoding="utf-8")
    return event(tool, {"file_path": "/a"}, APOLLO, agent_id) | {"transcript_path": str(transcript)}


def launch(brief: str, builder: str = APOLLO, name: str = "") -> Event:
    tool_input = {"subagent_type": builder, "prompt": brief} | ({"name": name} if name else {})
    return event("Agent", tool_input, None, None)


def message(to: str) -> Event:
    return event("SendMessage", {"to": to, "message": "continue"}, None, None)


def reason_of(decision: Event) -> str:
    return str(decision.get("hookSpecificOutput", {}).get("permissionDecisionReason", ""))


def says_the_two_exits(decision: Event) -> bool:
    return denied(decision) and all(part in reason_of(decision) for part in (
        "[plan-budget]", "re-slice what remains into new plans", "escalate to the person"))


def plan_clocks(hook: ModuleType) -> list[Case]:
    """#662/AC-1, for #536 AC-1 and AC-2: one clock per plan, across its runs."""
    def second_run(brief: str, relaunch: str) -> Callable[[Path], Event]:
        def run(root: Path) -> Event:
            clock = Clock(hook, root / "state").started(agent_run(root, "run-1", brief))
            clock.at(20, agent_run(root, "run-2", relaunch))
            return clock.at(PAST, agent_run(root, "run-2", relaunch))
        return run

    def stop_report(root: Path) -> bool:
        reason = reason_of(second_run(BRIEF, BRIEF)(root))
        return all(part in reason for part in ("NEEDS_APPROVAL", "what is done", "what remains", "why it overran"))

    def within_budget(root: Path) -> bool:
        clock = Clock(hook, root / "state").started(agent_run(root, "run-1", BRIEF))
        return not denied(clock.at(BEFORE, agent_run(root, "run-2", BRIEF)))

    def from_delegation(root: Path) -> bool:
        clock = Clock(hook, root / "state").started(launch(BRIEF))
        clock.at(10, agent_run(root, "run-1", BRIEF))
        return denied(clock.at(PAST, agent_run(root, "run-1", BRIEF)))

    def late_transcript(root: Path) -> bool:
        clock = Clock(hook, root / "state").started(agent_run(root, "run-1", BRIEF))
        clock.at(20, write(agent_id="run-2"))
        return denied(clock.at(PAST, agent_run(root, "run-2", BRIEF)))

    url = "https://github.com/acme/shop/issues/441"
    same = [
        ("bare, then by URL", BRIEF, f"Relaunch of the executor for plan {url} with findings."),
        ("by URL, then bare", f"plan and criteria: {url} (read with gh)", BRIEF),
        ("in prose with its repository", "Implement plan #441 of repository acme/shop.", f"- `plan`: {url}"),
        ("by branch alone", BRIEF, "branch: feat/441-quote\nPush what is committed."),
        ("by a branch inside a sentence", BRIEF, "Small fix on branch feat/441-quote (base branch feat/439-x)."),
        ("by branch, its repository in a URL", f"plan: {url}", f"branch: feat/441-quote\nPush-only run, see {url}"),
        ("among other issues", "Story #440.\nplan: acme/shop#441\nbase: feat/439-x (plan #439)", BRIEF),
    ]
    other = [
        ("another number", BRIEF, BRIEF.replace("441", "442")),
        ("the same number in another repository", f"plan: {url}", "plan: acme/blog#441"),
        ("a restack of several plans", BRIEF, "Restack plans #442 and #443, after plan #441 merged."),
        ("the plan above it", BRIEF, "Fix on base branch feat/441-quote, branch feat/442-next."),
        ("the same number and branch in another repository", f"plan: {url}",
         "branch: feat/441-x\nPush-only run, see https://github.com/acme/blog/issues/441"),
        ("no plan named", BRIEF, "write a Fibonacci function"),
    ]
    cases: list[Case] = [
        (f"#662/AC-1 a second run past the plan's budget is refused, named {label}",
         lambda root, a=first, b=second: denied(second_run(a, b)(root)))
        for label, first, second in same
    ]
    cases += [
        (f"#662/AC-1 a fresh clock for {label}",
         lambda root, a=first, b=second: not denied(second_run(a, b)(root)))
        for label, first, second in other
    ]
    return cases + [
        ("#662/AC-1 the second run is asked for the stop report", stop_report),
        ("#662/AC-1 a second run inside the plan's budget writes", within_budget),
        ("#662/AC-1 the clock starts at the delegation", from_delegation),
        ("#662/AC-1 a brief not yet readable is read at the next call", late_transcript),
    ]


def coordinators(hook: ModuleType) -> list[Case]:
    """#662/AC-1, for #536 AC-3: the plan's clock stops its coordinator too."""
    def after(call: Event, who: Event, *between: Event) -> Callable[[Path], Event]:
        def run(root: Path) -> Event:
            clock = Clock(hook, root / "state").started(launch(BRIEF) | who)
            for step_call in between:
                clock.at(BEFORE, step_call | who)
            return clock.at(PAST, call | who)
        return run

    def by_command(command: str) -> Callable[[Path], bool]:
        def check(root: Path) -> bool:
            transcript = root / "s-1.jsonl"
            text = f"<command-name>/ahrena:{command}</command-name>"
            transcript.write_text(json.dumps({"type": "user", "message": {"content": text}}), encoding="utf-8")
            return says_the_two_exits(after(write(None, None), {"transcript_path": str(transcript)})(root))
        return check

    def by_bound_role(root: Path) -> bool:
        with mock.patch.dict(os.environ, {"AHRENA_ACTIVE_ROLE": "auto"}):
            return says_the_two_exits(after(write(None, None), {})(root))

    athena = {"agent_type": ATHENA_ROLE, "agent_id": "agent-a"}
    shell = {command: event("Bash", {"command": command}) for command in (
        "gh issue create --type Plan --body-file - <<'EOF'\nrest\nEOF", "git -C /p rebase main",
        "gh pr create --fill && git -C /p push", "gh pr merge 7 --squash", "python3 build.py",
        "gh issue view 1 > out.md")}
    stopped = ("python3 build.py", "gh issue view 1 > out.md")
    cases: list[Case] = [
        (f"#662/AC-1 {role} as a subagent is stopped at the plan's ceiling",
         lambda root, r=role: says_the_two_exits(
             after(write(), {"agent_type": f"ahrena:{r}", "agent_id": "agent-c"})(root)))
        for role in ("athena", "themis", "auto")
    ]
    cases += [
        (f"#662/AC-1 a session opened with /{command} is stopped at the plan's ceiling", by_command(command))
        for command in ("issue-tl", "round-tl", "round-pm")
    ]
    cases += [
        (f"#662/AC-1 a coordinator past the ceiling {'cannot' if command in stopped else 'can'} run {command!r}",
         lambda root, c=call, d=command in stopped: denied(after(c, athena)(root)) == d)
        for command, call in shell.items()
    ]
    return cases + [
        ("#662/AC-1 a session bound to Auto is stopped at the plan's ceiling", by_bound_role),
        ("#662/AC-1 a session with no coordinator role is not stopped",
         lambda root: not denied(after(write(None, None), {})(root))),
        ("#662/AC-1 a coordinator that delegated a new plan has its fresh clock",
         lambda root: not denied(after(write(), athena, launch(BRIEF.replace("441", "442")))(root))),
        ("#662/AC-1 a coordinator that merged the plan is no longer on it",
         lambda root: not denied(after(write(), athena, shell["gh pr merge 7 --squash"])(root))),
    ]


def relaunches(hook: ModuleType) -> list[Case]:
    """#662/AC-1, for #536 AC-4: an exhausted plan is neither relaunched nor resumed."""
    def then(call: Event, minutes: float = PAST) -> Callable[[Path], Event]:
        def run(root: Path) -> Event:
            clock = Clock(hook, root / "state").started(launch(BRIEF, name="quote"))
            clock.at(1, agent_run(root, "run-1", BRIEF))
            return clock.at(minutes, call)
        return run

    chronos = "ahrena-engineering-database:chronos"
    resume_by_agent_tool = event("Agent", {"resume": "run-1", "prompt": "continue"}, None, None)
    refused = [
        ("a relaunch", launch(BRIEF)), ("a relaunch on another executor", launch(BRIEF, chronos)),
        ("a resume by agent id", message("run-1")), ("a resume by agent name", message("quote")),
        ("a resume through the Agent tool", resume_by_agent_tool),
    ]
    allowed = [
        ("a relaunch before the ceiling", launch(BRIEF), BEFORE),
        ("a resume before the ceiling", message("run-1"), BEFORE),
        ("a new plan's launch", launch(BRIEF.replace("441", "442")), PAST),
        ("a review of the exhausted plan", launch(BRIEF, ARGOS), PAST),
        ("a message to another agent", message("reviewer"), PAST),
    ]
    cases: list[Case] = [
        (f"#662/AC-1 {label} of an exhausted plan is refused with the two exits",
         lambda root, c=call: says_the_two_exits(then(c)(root)))
        for label, call in refused
    ]
    cases += [
        (f"#662/AC-1 {label} goes through", lambda root, c=call, m=minutes: not denied(then(c, m)(root)))
        for label, call, minutes in allowed
    ]

    def new_budget(root: Path) -> bool:
        clock = Clock(hook, root / "state", {"AHRENA_PLAN_BUDGET_MINUTES": "5"}).started(launch(BRIEF))
        return not denied(clock.at(4, launch(BRIEF))) and denied(clock.at(6, launch(BRIEF)))

    return cases + [("#662/AC-1 AHRENA_PLAN_BUDGET_MINUTES sets the plan's budget", new_budget)]


def failures_pass(hook: ModuleType) -> list[Case]:
    """A hook that cannot decide lets the call through."""
    def corrupt(root: Path) -> bool:
        Clock(hook, root).started()
        for state in root.iterdir():
            state.write_text("not json")
        return not denied(Clock(hook, root).at(PAST, write()))

    def malformed(_: Path) -> bool:
        done = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True)
        return done.returncode == 0 and json.loads(done.stdout) == {}

    def unwritable(root: Path) -> bool:
        blocker = root / "file"
        blocker.write_text("")
        return not denied(Clock(hook, blocker / "state").at(PAST, write()))

    return [("unreadable state", corrupt), ("malformed input", malformed), ("unwritable state", unwritable)]


def main() -> int:
    hook = load_hook()
    cases = refusals(hook) + passes(hook) + untouched(hook) + budgets(hook) + definitions()
    cases += plan_clocks(hook) + coordinators(hook) + relaunches(hook)
    cases += failures_pass(hook)
    failed = []
    for label, check in cases:
        with tempfile.TemporaryDirectory() as raw:
            if not check(Path(raw)):
                failed.append(label)
    for label in failed:
        print(f"FAIL {label}")
    print(f"{len(cases) - len(failed)}/{len(cases)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
