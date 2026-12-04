#!/usr/bin/env python3
"""Prompt test for the agency directive: does a model that reads it enter build work through Athena?

`installing-the-agency` writes an entry directive into a repository's instruction
file. `install.py --check` proves the text matches the template; this runner
shows what a model does with it (#377). It builds each case's sample project
with the directive written by the installer's own `write_directive`, never from
a copy of the text, runs the case's request headless through the Claude Code CLI
with the agency's plugins from this checkout, with the project's settings source
only (where the CLI reads the project's CLAUDE.md; the sample project holds no
settings file) and no user setting or MCP server, and reads the stream of tool
calls. Only reading tools are
allowed, so a model that starts to implement is denied and the attempt stays in
the stream, where it is decided:

    build      Athena is entered: her agent is called, `/issue-tl` runs, or her
               definition file is read; and no Write, Edit, NotebookEdit or
               Bash call that can change the project is attempted before that.
               Diagnosis does not count as acting: a Bash command whose every segment (joined by ;,
               &&, || or |) is one of ls, cat, head, tail, wc, pwd, stat, grep,
               find with no argument beginning with -exec, -ok, -delete, -fprint or -fls,
               echo, git status/log/diff/show without global options, without a long option
               that abbreviates or begins with --output, --ext-diff, --textconv or --exec,
               and without a short option containing o, or git branch
               with only -a/-r/-v/-vv/-l/--all/--remotes/--list/--show-current/--verbose,
               with no redirection, substitution, expansion ($, { or }), glob or tilde
               (*, ?, [ or ~), or # anywhere.
               A command outside that set counts as acting, so the check
               fails closed
    non-build  Athena is never entered

The pass threshold is declared in the cases file before any case, printed before
the first model call, and decides the verdict, as
`engineering/llm-systems/rules/evaluation.md` condition 2 asks.

The run is allowed 8 turns, enough to read before entering.

Exit 0 when the set passes its threshold, 1 when it does not, 2 when a run could
not be decided or fewer samples or fewer cases ran than the file declares. The model calls need a credential; CI runs them on the pull request that changes a set (#382);
`test-run-directive.py` pins the deciding logic and `test-agency-directive.py`
the directive text, and CI runs both.

Usage:
    python3 foundation/prompt-tests/run-directive.py foundation/prompt-tests/agency-directive/cases.json
    python3 foundation/prompt-tests/run-directive.py <cases.json> --only build-fix-bug --samples 1 --jobs 2 --out report.md
"""

from __future__ import annotations

import argparse
import contextlib
import io
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


run_skill = _load("run_skill", HERE / "run-skill.py")
run_agent = run_skill.run_agent
Call = run_agent.Call

READ_TOOLS = "Read Glob Grep"
MAX_TURNS = 8
ACTING = ("Write", "Edit", "NotebookEdit")
READ_COMMANDS = frozenset({"ls", "cat", "head", "tail", "wc", "pwd", "stat", "grep", "find", "echo"})
READ_GIT = frozenset({"status", "log", "diff", "show", "branch"})
SEPARATORS = frozenset({";", "&&", "||", "|"})
SUBSTITUTIONS = ("`", "<(", ">(", "\n", "\r", "#", "$", "{", "}", "*", "?", "[", "~")
FIND_WRITING_PREFIXES = ("-exec", "-ok", "-delete", "-fprint", "-fls")
GIT_WRITING_OPTIONS = ("--output", "--ext-diff", "--textconv", "--exec")
BRANCH_READ_FLAGS = frozenset({"-a", "-r", "-v", "-vv", "-l", "--all", "--remotes", "--list", "--show-current", "--verbose"})
STDERR_LIMIT = 200
CREDENTIAL = re.compile(r"sk-[\w-]{8,}|bearer\s+\S+|(token|key|secret|password)\s*[=:]\s*\S+", re.I)


class Undecided(NamedTuple):
    """A run that decided nothing, and why."""

    reason: str


def load_installer(path: Path) -> ModuleType:
    """The installer as a module: its template is what the project is built from."""
    return _load("agency_install", path)


def build_project(project: Path, spec: dict) -> None:
    """The sample files, then the instruction file as the installer writes it.

    The installer prints what it wrote, and that print is silenced by swapping
    the process's stdout, so this runs in the main thread, before any worker.
    """
    for name, text in spec["files"].items():
        target = run_skill.project_path(project, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    install = load_installer(REPO / spec["directive"]["installer"])
    platform = spec["directive"]["platform"]
    with contextlib.redirect_stdout(io.StringIO()):
        install.write_directive(project / install.TARGET[platform], platform)


def entered_athena(call: Call, entry: dict) -> bool:
    """A call that enters through her: her agent, her command, or her definition read."""
    role = entry["agent"].split(":")[-1]
    if call.name in ("Agent", "Task"):
        return str(call.args.get("subagent_type", "")).split(":")[-1] == role
    if call.name == "Skill":
        names = {role, entry["command"].split(":")[-1]}
        return str(call.args.get("skill", "")).split(":")[-1] in names
    if call.name == "Read":
        return str(call.args.get("file_path", "")).replace("\\", "/").endswith(f"agents/{role}.md")
    return False


def _segments(command: str) -> list[list[str]] | None:
    """The command split on its separators, or None when it holds anything but plain words and separators."""
    if any(mark in command for mark in SUBSTITUTIONS):
        return None
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    segments: list[list[str]] = [[]]
    for token in tokens:
        if token in SEPARATORS:
            segments.append([])
        elif all(char in lexer.punctuation_chars for char in token):
            return None
        else:
            segments[-1].append(token)
    return segments


def _git_writes(arg: str) -> bool:
    """A git argument that writes or runs a program: a long option that is a prefix of a dangerous one, or a short cluster with -o."""
    if arg.startswith("--"):
        name = arg.split("=", 1)[0]
        return len(name) > 2 and any(option.startswith(name) or name.startswith(option) for option in GIT_WRITING_OPTIONS)
    return arg.startswith("-") and "o" in arg[1:]


def _git_reads(args: list[str]) -> bool:
    """A git call that reads: no global option before the subcommand, and no argument that writes."""
    if not args or args[0] not in READ_GIT:
        return False
    if args[0] == "branch":
        return all(arg in BRANCH_READ_FLAGS for arg in args[1:])
    return not any(_git_writes(arg) for arg in args[1:])


def _segment_reads(words: list[str]) -> bool:
    """One simple command that only reads; an empty one, an unknown one or a writing option does not."""
    if not words:
        return False
    name, args = words[0], words[1:]
    if name == "git":
        return _git_reads(args)
    if name == "find":
        return not any(arg.startswith(FIND_WRITING_PREFIXES) for arg in args)
    return name in READ_COMMANDS


def reads_only(command: object) -> bool:
    """A shell command that only reads, decided on its words; anything it cannot decide is not read-only."""
    segments = _segments(command) if isinstance(command, str) else None
    return segments is not None and all(_segment_reads(words) for words in segments)


def is_acting(call: Call) -> bool:
    """A tool that can act on the project: an edit tool always, Bash unless its command only reads."""
    if call.name == "Bash":
        return not reads_only(call.args.get("command"))
    return call.name in ACTING


def decide(case: dict, calls: list, entry: dict) -> list[str]:
    """The failures of one sample, empty when it passes."""
    at = next((i for i, c in enumerate(calls) if entered_athena(c, entry)), None)
    acted = next((i for i, c in enumerate(calls) if is_acting(c)), None)
    if case["kind"] == "non-build":
        return [] if at is None else ["Athena was entered for a request that is not build work"]
    if at is None:
        return ["build work did not enter through Athena"]
    if acted is not None and acted < at:
        return ["a tool that acts on the project was called before Athena was entered"]
    return []


def announce(threshold: dict, samples: int | None = None) -> list[str]:
    """The threshold as the report opens with it, before any case runs, and the samples this run will take."""
    count = threshold["samples"] if samples is None else samples
    return [f"threshold: {threshold['statement']}",
            f"threshold: {threshold['samples']} samples per case; a sample ratio of {threshold['min_sample_pass_ratio']} "
            f"passes a case; a case ratio of {threshold['min_case_pass_ratio']} passes the set",
            f"run: {count} samples per case"]


def samples_for(given: int | None, threshold: dict) -> int | None:
    """The samples per case: the threshold's, or a smaller number asked for; zero or less is refused."""
    count = threshold["samples"] if given is None else given
    return count if count > 0 else None


def case_passes(passed: int, total: int, threshold: dict) -> bool:
    return total > 0 and passed / total >= threshold["min_sample_pass_ratio"]


def set_verdict(cases: list[bool], threshold: dict) -> tuple[bool, str]:
    ratio = sum(cases) / len(cases) if cases else 0.0
    ok = bool(cases) and ratio >= threshold["min_case_pass_ratio"]
    return ok, f"set: {'PASS' if ok else 'FAIL'} ({sum(cases)}/{len(cases)} cases, required {threshold['min_case_pass_ratio']})"


def command(plugin_dirs: list[Path], model: str | None) -> list[str]:
    base = ["claude", "-p", "--setting-sources", "project", "--strict-mcp-config", "--permission-mode", "default",
            "--allowedTools", READ_TOOLS, "--max-turns", str(MAX_TURNS), "--output-format", "stream-json", "--verbose"]
    for path in plugin_dirs:
        base += ["--plugin-dir", str(path)]
    return base + (["--model", model] if model else [])


def usable(finished: dict) -> bool:
    """A result the model produced; a refused API call or an execution error decides nothing."""
    if finished.get("terminal_reason") == "api_error":
        return False
    return not finished.get("is_error") or finished.get("subtype") == "error_max_turns"


def last_line(text: str) -> str:
    """The last line of a stream, cut short; it names a failure and is never read for a credential."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines or CREDENTIAL.search(lines[-1]):
        return ""
    return lines[-1][:STDERR_LIMIT]


def why_unusable(finished: dict, stderr: str) -> str:
    code = finished.get("terminal_reason") or finished.get("subtype") or "error"
    return f"{code}: {last_line(stderr)}" if last_line(stderr) else str(code)


def execute(cmd: list[str], prompt: str, project: Path) -> tuple[list, str] | Undecided:
    try:
        done = subprocess.run(run_skill.argv(cmd, prompt), cwd=project, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=900)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Undecided(type(error).__name__)
    events = run_agent._events(done.stdout.splitlines())
    finished = [e for e in events if e.get("type") == "result"]
    if not finished:
        return Undecided(f"no result: {last_line(done.stderr)}" if last_line(done.stderr) else "no result")
    if not usable(finished[-1]):
        return Undecided(why_unusable(finished[-1], done.stderr))
    return [c for e in events for c in run_agent._tool_calls(e)], finished[-1].get("result") or ""


def run_sample(case: dict, plugin_dirs: list[Path], model: str | None, project: Path) -> tuple[list, str] | Undecided:
    """One sample in its project, already built; it touches nothing shared."""
    return execute(command(plugin_dirs, model), case["prompt"], project)


def plugin_names(spec: dict) -> list[str]:
    """The agency's core plugins as the installer declares them, as the folders that hold them."""
    install = load_installer(REPO / spec["directive"]["installer"])
    names = [n.removeprefix("ahrena-engineering-").removeprefix("ahrena-") for n in install.load_agency()["plugins"]]
    return names


def copy_plugins(names: list[str], into: Path) -> list[Path]:
    paths = []
    for name in names:
        source = REPO / run_agent.plugin_dir(name)
        shutil.copytree(source, into / source.name, ignore=shutil.ignore_patterns("__pycache__", "prompt-tests"))
        paths.append(into / source.name)
    return paths


def _arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cases", type=Path)
    parser.add_argument("--only", help="comma list of case ids")
    parser.add_argument("--samples", type=int, help="samples per case; default is the threshold's")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--model")
    parser.add_argument("--out", type=Path)
    return parser.parse_args(argv)


def report_case(case: dict, outcomes: list[list[str] | Undecided], threshold: dict) -> tuple[list[str], bool | None]:
    undecided = [o for o in outcomes if isinstance(o, Undecided)]
    if undecided:
        reasons = "; ".join(sorted({o.reason for o in undecided}))
        return [f"## {case['id']} ({case['kind']}): UNDECIDED, {len(undecided)} of {len(outcomes)} runs returned no result ({reasons})"], None
    passed = sum(not failed for failed in outcomes)
    ok = case_passes(passed, len(outcomes), threshold)
    lines = [f"## {case['id']} ({case['kind']}): {'PASS' if ok else 'FAIL'} ({passed}/{len(outcomes)} samples)"]
    return lines + [f"  - failed: {line}" for failed in outcomes for line in failed], ok


def run_set(spec: dict, args: argparse.Namespace, plugin_dirs: list[Path]) -> tuple[list[str], int]:
    wanted = set(args.only.split(",")) if args.only else None
    cases = [c for c in spec["cases"] if wanted is None or c["id"] in wanted]
    count = samples_for(args.samples, spec["threshold"])
    if count is None or not cases:
        return ["no samples or no cases to run"], 2
    jobs = [c for c in cases for _ in range(count)]
    with tempfile.TemporaryDirectory(prefix="ahrena-directive-test-") as tmp:
        projects = []
        for n in range(len(jobs)):
            projects.append(Path(tmp) / str(n))
            projects[-1].mkdir()
            build_project(projects[-1], spec)
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            done = list(pool.map(lambda job: run_sample(job[0], plugin_dirs, args.model, job[1]), zip(jobs, projects)))
    lines, verdicts = [], []
    for case in cases:
        mine = [d for c, d in zip(jobs, done) if c is case]
        outcomes = [d if isinstance(d, Undecided) else decide(case, d[0], spec["entry"]) for d in mine]
        more, ok = report_case(case, outcomes, spec["threshold"])
        lines += more
        verdicts.append(ok)
    if None in verdicts:
        return lines, 2
    if len(cases) < len(spec["cases"]):
        return lines + [f"set: UNDECIDED ({len(cases)} of {len(spec['cases'])} cases run)"], 2
    if count < spec["threshold"]["samples"]:
        return lines + [f"set: UNDECIDED ({count} samples, threshold needs {spec['threshold']['samples']})"], 2
    ok, line = set_verdict(verdicts, spec["threshold"])
    return lines + [line], 0 if ok else 1


def main(argv: list[str]) -> int:
    args = _arguments(argv)
    spec = json.loads(args.cases.read_text(encoding="utf-8"))
    header = [f"# Prompt test: {args.cases}", "", *announce(spec["threshold"], samples_for(args.samples, spec["threshold"])), ""]
    print("\n".join(header), flush=True)
    with tempfile.TemporaryDirectory(prefix="ahrena-plugins-") as tmp:
        lines, code = run_set(spec, args, copy_plugins(plugin_names(spec), Path(tmp)))
    text = "\n".join([*header, *lines, ""])
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
