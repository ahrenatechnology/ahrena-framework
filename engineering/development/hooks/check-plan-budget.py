#!/usr/bin/env python3
"""Stop a plan's builders and its coordinator at the plan's time budget.

A PreToolUse hook on every tool. It keeps one clock per plan, on the wall,
started when the plan is delegated and shared by every run of the plan, so a
relaunch or a resume continues it. Once the budget has passed:

1. A builder's next write is refused, telling it to commit and push what is
   done, then stop and return `NEEDS_APPROVAL` with a split of what remains
   into plans of under 30 minutes each, or `BLOCKED` when only the person can
   clear the cause, naming in either what is done, what remains and why it
   overran. `git add`, `git commit`, `git push` and read-only commands go
   through, so what is done can be kept.
2. A coordinator's next write is refused, while the plan is the last one it
   delegated and it has not merged it. Its `git` and `gh` commands go through:
   they are how it re-slices the plan and lands what is done.
3. Launching a builder on the plan, or resuming one of its builders, is refused
   whoever asks. Both 2 and 3 name the two ways forward: re-slice what remains
   into new plans, each with a fresh clock, or escalate to the person.

Who is who. A builder is a subagent whose `agent_type` ends in one of BUILDERS;
a call with no `agent_id` is the main session. A coordinator is an agent or a
session whose role, read as `check-self-delegation.py` reads it, is one of
COORDINATORS.

Which plan. The plan is the issue a builder's brief names: in its `plan:` line,
else in its branch `type/N-slug`, else after the word "plan". The brief is the
Agent call's prompt, and for the builder itself the first message of its own
transcript. A bare `#N` is the same plan as `owner/name#N`. A builder whose
brief names no plan, or several, keeps a clock of its own, from its first tool
call.

A write is Edit, Write, MultiEdit, NotebookEdit, or a Bash command with any
part that is not read-only, a `git add`, a `git commit` or a `git push`. The
budget is AHRENA_PLAN_BUDGET_MINUTES, else 30 minutes.

State, per machine, in $AHRENA_PLAN_BUDGET_DIR, else <config>/state/plan-budget/,
<config> being $CLAUDE_CONFIG_DIR or ~/.claude: `plan-<N>[-<repository>].json`
with the plan's start, `<agent_id>.json` with a builder's start and plan, and
`current-<agent or session>.json` with the plan last delegated from there. A
hook that cannot read its input or its state lets the call through.

Usage (Claude Code passes the event on stdin):
    python3 check-plan-budget.py < EVENT.json

Exit status: 0 with a JSON decision on stdout (empty object to allow).
Standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import sys
import time
from collections.abc import Mapping
from itertools import islice
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

BUILDERS = ("apollo", "iris", "daedalus", "chronos", "clio", "mnemosyne", "helios")
COORDINATORS = ("athena", "themis", "auto")
DEFAULT_MINUTES = 30.0
STALE_SECONDS = 30 * 24 * 3600
BRIEF_LINES = 20
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
READ_COMMANDS = {
    "ls", "cat", "head", "tail", "grep", "egrep", "fgrep", "rg", "wc", "pwd", "echo", "printf",
    "which", "file", "stat", "du", "df", "tree", "diff", "cmp", "sort", "uniq", "cut", "tr",
    "jq", "true", "test", "[", "date", "basename", "dirname", "realpath", "readlink", "cd", "awk",
}
READ_GIT = {
    "status", "log", "diff", "show", "rev-parse", "rev-list", "ls-files", "ls-tree", "cat-file",
    "blame", "grep", "describe", "merge-base", "shortlog", "fetch", "branch",
}
KEEP_GIT = {"add", "commit", "push"}
READ_GH = {"view", "list", "status", "diff", "checks"}
UNSAFE_FLAGS = {
    "find": {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls"},
    "sed": {"-i", "--in-place"},
    "branch": {"-d", "-D", "-m", "-M", "-c", "-C", "-f", "--delete", "--move", "--copy", "--force"},
}
SEPARATORS = {";", "&&", "||", "|", "&", "\n", "(", ")", "|&", ";;"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1")
ASSIGNMENT = re.compile(r"^\w+=")
REFERENCE = (r"(?:github\.com/(?P<url_repo>[\w.-]+/[\w.-]+)/issues/(?P<url_number>\d+)"
             r"|(?P<repo>[\w.-]+/[\w.-]+)?#(?P<number>\d+))")
PLAN_LINE = re.compile(rf"^\W*plan\b[^:\n]*:[^#\n]{{0,60}}?{REFERENCE}", re.IGNORECASE | re.MULTILINE)
PLAN_BRANCH = re.compile(r"(?<!base )\bbranch\W+[a-z]+/(?P<number>\d+)-", re.IGNORECASE)
PLAN_PROSE = re.compile(rf"\bplan(?P<several>s?)\b[^#\n]{{0,40}}?{REFERENCE}", re.IGNORECASE)
REPOSITORY = re.compile(r"\brepo(?:sitory)?\b[:\s`]{1,3}([\w-][\w.-]*/[\w.-]*\w)(?![\w./-]*/)", re.IGNORECASE)


def state_root(env: Mapping[str, str]) -> Path:
    if env.get("AHRENA_PLAN_BUDGET_DIR"):
        return Path(env["AHRENA_PLAN_BUDGET_DIR"])
    config = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return config / "state" / "plan-budget"


def budget_seconds(env: Mapping[str, str]) -> float:
    try:
        minutes = float(env.get("AHRENA_PLAN_BUDGET_MINUTES", ""))
    except ValueError:
        return DEFAULT_MINUTES * 60
    return minutes * 60 if minutes > 0 else DEFAULT_MINUTES * 60


def is_builder(agent_type: str) -> bool:
    return agent_type.rsplit(":", 1)[-1].strip().lower() in BUILDERS


def load_roles() -> ModuleType:
    """check-self-delegation.py, which knows a caller's role and reads transcripts."""
    path = Path(__file__).resolve().parent / "check-self-delegation.py"
    spec = importlib.util.spec_from_file_location("check_self_delegation", path)
    if spec is None or spec.loader is None:
        raise OSError("the role reader cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def plan_in(brief: str) -> tuple[str, str] | None:
    """The number of the plan a brief names and its repository, empty when unsaid."""
    found = PLAN_LINE.search(brief) or PLAN_BRANCH.search(brief) or PLAN_PROSE.search(brief)
    if not found or found.groupdict().get("several"):
        return None
    number = found.groupdict().get("url_number") or found.group("number")
    said = [match["url_repo"] or match["repo"] for match in re.finditer(REFERENCE, brief)
            if number in (match["url_number"], match["number"])]
    said += REPOSITORY.findall(brief)
    return number, next((repository for repository in said if repository), "").lower()


def without_heredocs(command: str) -> str:
    """The command with each here-document's body cut out, its marker kept."""
    found = HEREDOC.search(command)
    while found:
        end = re.compile(rf"\n[ \t]*{re.escape(found.group(2))}[ \t]*(?=\n|$)").search(command, found.end())
        body_end = end.end() if end else len(command)
        command = command[:found.end()] + command[body_end:]
        found = HEREDOC.search(command, found.end())
    return command


def segments(command: str) -> list[list[str]]:
    """The simple commands of a shell line, split on its operators and newlines."""
    lexer = shlex.shlex(without_heredocs(command), posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    found: list[list[str]] = [[]]
    for token in lexer:
        if token in SEPARATORS:
            found.append([])
        else:
            found[-1].append(token)
    return [words for words in found if words]


def git_subcommand(words: list[str]) -> str:
    rest = iter(words[1:])
    for word in rest:
        if word in GIT_VALUE_OPTIONS:
            next(rest, None)
        elif not word.startswith("-"):
            return word
    return ""


def redirects_to_file(words: list[str]) -> bool:
    for index, word in enumerate(words):
        target = words[index + 1] if index + 1 < len(words) else ""
        if word in REDIRECTS and target != "/dev/null":
            return True
    return False


def without_prefix(words: list[str]) -> list[str]:
    while words and (ASSIGNMENT.match(words[0]) or words[0] in ("time", "command")):
        words = words[1:]
    return words


def keeps_or_reads(words: list[str]) -> bool:
    """Whether one simple command only reads, or keeps what is done in git."""
    words = without_prefix(words)
    if not words or redirects_to_file(words):
        return not words
    name = Path(words[0]).name
    if name == "git":
        sub = git_subcommand(words)
        flags = set(words[words.index(sub) + 1:]) if sub else set()
        return sub in READ_GIT | KEEP_GIT and not UNSAFE_FLAGS.get(sub, set()) & flags
    if any("$(" in word or "`" in word for word in words):
        return False
    if name == "gh":
        return len(words) > 2 and words[2] in READ_GH
    return name in READ_COMMANDS and not UNSAFE_FLAGS.get(name, set()) & set(words)


# Any: the tool input is decoded JSON from the harness.
def is_write(tool: str, tool_input: dict[str, Any]) -> bool:
    if tool in WRITE_TOOLS:
        return True
    if tool != "Bash":
        return False
    try:
        return not all(keeps_or_reads(words) for words in segments(str(tool_input.get("command", ""))))
    except ValueError:
        return False


def coordinates(words: list[str]) -> bool:
    """Whether one simple command reads, or re-slices or lands through git or gh."""
    bare = without_prefix(words)
    on_forge = bool(bare) and Path(bare[0]).name in ("git", "gh") and not redirects_to_file(bare)
    return on_forge or keeps_or_reads(words)


def merges(words: list[str]) -> bool:
    bare = without_prefix(words)
    return bool(bare) and Path(bare[0]).name == "gh" and bare[1:3] in (["pr", "merge"], ["stack", "merge"])


def prune(root: Path, now: float) -> None:
    for state in root.glob("*.json"):
        if now - state.stat().st_mtime > STALE_SECONDS:
            state.unlink(missing_ok=True)


class Clocks(NamedTuple):
    """The clocks on this machine, one state file each, read at one instant."""

    root: Path
    now: float

    def path(self, name: str) -> Path:
        return self.root / (re.sub(r"[^\w.-]", "_", name) + ".json")

    # Any: a state file is decoded JSON.
    def read(self, name: str) -> dict[str, Any]:
        path = self.path(name)
        return dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}

    def write(self, name: str, state: Mapping[str, float | str]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.path(name).write_text(json.dumps(state), encoding="utf-8")

    def start(self, name: str, at: float) -> float:
        """When this clock started, starting it at the given time on its first use."""
        if self.path(name).exists():
            return float(self.read(name)["started"])
        self.root.mkdir(parents=True, exist_ok=True)
        prune(self.root, self.now)
        self.write(name, {"started": at})
        return at

    def plan_name(self, plan: tuple[str, str]) -> str:
        """The plan's clock, matching a bare number to the repository already known for it."""
        number, repository = plan
        bare = f"plan-{number}"
        if self.path(bare).exists():
            return bare
        if repository:
            return f"{bare}-{repository.replace('/', '-')}"
        known = sorted(self.root.glob(f"{bare}-*.json"), key=lambda path: path.stat().st_mtime)
        return known[-1].stem if known else bare


# Any: the hook event is decoded JSON from the harness.
def brief_of(event: dict[str, Any], agent_id: str) -> str:
    """The first message of a subagent's transcript, which is the brief that started it."""
    session = Path(str(event.get("transcript_path") or ""))
    path = session.with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl" if session.name else session
    if not path.is_file():
        return ""
    roles = load_roles()
    with path.open(encoding="utf-8") as stream:
        texts = ("\n".join(roles.user_texts(line)) for line in islice(stream, BRIEF_LINES))
        return next((text for text in texts if text), "")


# Any: the hook event is decoded JSON from the harness.
def builder_started(clocks: Clocks, event: dict[str, Any], agent_id: str) -> float:
    """When the clock of a builder's plan started, or its own when its brief names no plan."""
    own = clocks.start(agent_id, clocks.now)
    name = str(clocks.read(agent_id).get("plan") or "")
    if not name:
        plan = plan_in(brief_of(event, agent_id))
        if plan is None:
            return own
        name = clocks.plan_name(plan)
        clocks.write(agent_id, {"started": own, "plan": name})
    return clocks.start(name, own)


# Any: the hook event is decoded JSON from the harness.
def handed_to(clocks: Clocks, event: dict[str, Any]) -> str:
    """The clock of the builder a call launches or resumes, or an empty string."""
    tool, args = event.get("tool_name"), event.get("tool_input") or {}
    if tool not in ("Agent", "Task", "SendMessage"):
        return ""
    resumed = str(args.get("to" if tool == "SendMessage" else "resume") or "")
    if resumed:
        for holder in (resumed, f"{event.get('session_id')}-{resumed}"):
            if clocks.path(holder).exists():
                return str(clocks.read(holder).get("plan") or holder)
        return ""
    if not is_builder(str(args.get("subagent_type") or "")):
        return ""
    plan = plan_in(str(args.get("prompt") or ""))
    return clocks.plan_name(plan) if plan else ""


def refusal(minutes: float, budget: float) -> dict[str, Any]:  # Any: the hook's JSON reply
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"[plan-budget] This plan has run {minutes:.0f} minutes, past its {budget:.0f}-minute "
            "budget, so no more writes. Commit and push what is done, then stop. Return "
            "NEEDS_APPROVAL with a split of what remains into plans of under 30 minutes each, or "
            "BLOCKED when only the person can clear the cause. In either, name what is done, what "
            "remains, and why it overran: plan bigger than it looked, slow test, or missing input. "
            "The coordinator decides; do not continue this plan."),
    }}


def exits(minutes: float, budget: float, refused: str) -> dict[str, Any]:  # Any: the hook's JSON reply
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"[plan-budget] This plan has run {minutes:.0f} minutes since it was delegated, every run "
            f"counted, past its {budget:.0f}-minute budget, so {refused}. Take one of two ways forward: "
            "re-slice what remains into new plans of under 30 minutes each, each with a fresh clock and "
            "stacked on this plan's branch, or escalate to the person when only they can clear the "
            "cause. git and gh commands still go through; give gh a body on stdin, not in a new file."),
    }}


# Any: the hook event and reply are decoded JSON for the harness.
def hand_over(clocks: Clocks, event: dict[str, Any], budget: float) -> dict[str, Any]:
    """Refuse a builder on an exhausted plan; otherwise note the plan its caller is now on."""
    name = handed_to(clocks, event)
    if not name:
        return {}
    spent = clocks.now - clocks.start(name, clocks.now)
    if spent >= budget:
        return exits(spent / 60, budget / 60, "it is neither relaunched nor resumed")
    if name.startswith("plan-"):
        session = event.get("session_id")
        clocks.write(f"current-{event.get('agent_id') or session}", {"plan": name})
        alias = (event.get("tool_input") or {}).get("name")
        if alias:
            clocks.write(f"{session}-{alias}", {"plan": name})
    return {}


# Any: the hook event and reply are decoded JSON for the harness.
def coordinate(clocks: Clocks, event: dict[str, Any], budget: float) -> dict[str, Any]:
    """Refuse a coordinator's write on the exhausted plan it delegated last."""
    current = f"current-{event.get('agent_id') or event.get('session_id')}"
    name = str(clocks.read(current).get("plan") or "")
    if not name:
        return {}
    tool, args = str(event.get("tool_name", "")), event.get("tool_input") or {}
    commands = segments(str(args.get("command", ""))) if tool == "Bash" else []
    if any(merges(words) for words in commands):
        clocks.path(current).unlink(missing_ok=True)
        return {}
    spent = clocks.now - clocks.start(name, clocks.now)
    if spent < budget or not is_write(tool, args) or (commands and all(map(coordinates, commands))):
        return {}
    if load_roles().caller(event)[0] not in COORDINATORS:
        return {}
    return exits(spent / 60, budget / 60, "its coordinator writes nothing more on it")


# Any: the hook event and reply are decoded JSON for the harness.
def evaluate(event: dict[str, Any], env: Mapping[str, str], root: Path, now: float) -> dict[str, Any]:
    agent_id = str(event.get("agent_id") or "")
    clocks, budget = Clocks(root, now), budget_seconds(env)
    try:
        if not agent_id or not is_builder(str(event.get("agent_type") or "")):
            return hand_over(clocks, event, budget) or coordinate(clocks, event, budget)
        spent = now - builder_started(clocks, event, agent_id)
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return {}
    if spent < budget or not is_write(str(event.get("tool_name", "")), event.get("tool_input") or {}):
        return {}
    return refusal(spent / 60, budget / 60)


def main() -> int:
    try:
        event = json.load(sys.stdin)
        result = evaluate(event if isinstance(event, dict) else {}, os.environ, state_root(os.environ), time.time())
    except (OSError, ValueError, TypeError, AttributeError) as error:
        print(f"[plan-budget] could not read the tool call, letting it through: {type(error).__name__}",
              file=sys.stderr)
        result = {}
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
