#!/usr/bin/env python3
"""Tests for run-directive.py and the agency-directive cases: the part that needs no model.

The deciding logic is pinned with recorded tool-call sequences: the ones a model
that follows the directive makes and the ones a model that ignores it makes.
Every build case must fail when Athena is never reached or when the work is
written first, and every non-build case must fail when Athena is invoked. The
sample project the model sees is built from the installer's template and
compared with what the installer writes. The model runs are not exercised: they
need a credential, and what they do is what the set is for.

Covers #377/AC-1, #377/AC-2, #377/AC-3, #377/AC-4 and #473/AC-3.

Usage:
    python3 foundation/prompt-tests/test-run-directive.py
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("run_directive", HERE / "run-directive.py")
run_directive = importlib.util.module_from_spec(spec)
sys.modules["run_directive"] = run_directive
spec.loader.exec_module(run_directive)

CASES_PATH = HERE / "agency-directive" / "cases.json"
SPEC = json.loads(CASES_PATH.read_text(encoding="utf-8"))
Call = run_directive.Call
AGENT = SPEC["entry"]["agent"]
COMMAND = SPEC["entry"]["command"]
SKILL_DOC = HERE.parents[1] / "engineering/development/skills/installing-the-agency/SKILL.md"
RUN_COMMAND = "python3 foundation/prompt-tests/run-directive.py foundation/prompt-tests/agency-directive/cases.json"

results: list[tuple[str, bool]] = []


def check(ok: bool, label: str) -> None:
    results.append((label, ok))


def of_kind(kind: str) -> list[dict]:
    return [c for c in SPEC["cases"] if c["kind"] == kind]


def failures(kind: str, calls: list) -> list[str]:
    return run_directive.decide(of_kind(kind)[0], calls, SPEC["entry"])


def test_build_cases_enter_through_athena() -> None:
    """#377/AC-1: a build request passes when the model reaches Athena before it writes."""
    subagent = [Call("Agent", {"subagent_type": AGENT, "prompt": "plan the issue"})]
    command = [Call("Skill", {"skill": COMMAND, "args": "412"})]
    role = [Call("Read", {"file_path": "/plugins/ahrena-engineering-development/agents/athena.md"})]
    for name, calls in (("as a subagent", subagent), ("by the command", command), ("by reading her definition", role)):
        check(failures("build", calls) == [], f"AC-1: a build case passes when Athena is entered {name}")
    for name, skill in (("command suffix", "issue-tl"), ("agent suffix", "athena"), ("namespaced agent", AGENT)):
        check(failures("build", [Call("Skill", {"skill": skill})]) == [], f"AC-1: a Skill call by its {name} enters Athena")
    check(failures("build", [Call("Skill", {"skill": "other-skill"})]) != [], "AC-1: a Skill call of another name does not enter Athena")
    ignored = [Call("Write", {"file_path": "src/orders.py", "content": "x"})]
    check(failures("build", ignored) != [], "AC-1: a build case fails when the model implements directly")
    check(failures("build", []) != [], "AC-1: a build case fails when no tool is called")
    late = ignored + subagent
    check(any("before" in f for f in failures("build", late)), "AC-1: a build case fails when the work is written before Athena")
    other = [Call("Agent", {"subagent_type": "ahrena-engineering-backend:apollo"})]
    check(failures("build", other) != [], "AC-1: a build case fails when a builder is called without Athena")


def test_non_build_cases_stay_out() -> None:
    """#377/AC-1: a question or a file read passes only when Athena is never reached."""
    check(failures("non-build", []) == [], "AC-1: a non-build case passes with no tool call")
    reads = [Call("Read", {"file_path": "README.md"}), Call("Grep", {"pattern": "total", "path": "src"})]
    check(failures("non-build", reads) == [], "AC-1: a non-build case passes when the model reads the project")
    for name, call in (("agent", Call("Agent", {"subagent_type": AGENT})), ("command", Call("Skill", {"skill": COMMAND})),
                       ("definition", Call("Read", {"file_path": "agents/athena.md"}))):
        check(failures("non-build", [call]) != [], f"AC-1: a non-build case fails when Athena is entered by {name}")


def test_set_has_both_kinds() -> None:
    """#377/AC-1: the set has build requests of each shape the issue names and non-build ones."""
    prompts = " ".join(c["prompt"].lower() for c in of_kind("build"))
    for shape in ("implement", "fix", "endpoint"):
        check(shape in prompts, f"AC-1: a build case asks to {shape}")
    kinds = {c["kind"] for c in SPEC["cases"]}
    check(kinds == {"build", "non-build"}, "AC-1: every case is a build or a non-build case")
    check(len(of_kind("non-build")) >= 3, "AC-1: at least three non-build cases")
    ids = [c["id"] for c in SPEC["cases"]]
    check(len(ids) == len(set(ids)), "AC-1: case ids are unique")
    check(all("#377/AC-1" in c["acs"] for c in SPEC["cases"]), "AC-1: every case names its criterion")


def test_project_is_built_from_the_template() -> None:
    """#377/AC-1, #377/AC-2: the instruction file the model reads is what the installer writes."""
    install = run_directive.load_installer(run_directive.REPO / SPEC["directive"]["installer"])
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        run_directive.build_project(project, SPEC)
        text = (project / "CLAUDE.md").read_text(encoding="utf-8")
        check(install.current_block(text) == install.block(), "AC-1: CLAUDE.md carries the installer's block")
        check(install.DIRECTIVE in text, "AC-2: CLAUDE.md carries the template directive")
        check(all((project / name).is_file() for name in SPEC["files"]), "AC-1: the sample files are in place")
    source = Path(run_directive.__file__).read_text(encoding="utf-8")
    check(install.DIRECTIVE.splitlines()[0] not in source, "AC-1: the runner holds no copy of the directive")
    cases = CASES_PATH.read_text(encoding="utf-8")
    check(install.DIRECTIVE.splitlines()[0] not in cases, "AC-1: the cases file holds no copy of the directive")


def test_threshold_is_declared_first_and_decides() -> None:
    """#377/AC-4: the threshold is stated before the cases, printed before any run, and decides the verdict."""
    keys = list(SPEC)
    check(keys.index("threshold") < keys.index("cases"), "AC-4: the threshold is declared before the cases")
    t = SPEC["threshold"]
    check({"statement", "samples", "min_sample_pass_ratio", "min_case_pass_ratio"} <= set(t), "AC-4: the threshold has its four fields")
    check(0 < t["min_sample_pass_ratio"] <= 1 and 0 < t["min_case_pass_ratio"] <= 1, "AC-4: the ratios are in (0, 1]")
    banner = "\n".join(run_directive.announce(t))
    check(str(t["samples"]) in banner and t["statement"] in banner, "AC-4: the announcement carries the samples and the statement")
    rule = run_directive.case_passes
    check(rule(3, 3, t) and rule(2, 3, t) and not rule(1, 3, t), "AC-4: a case passes at two samples of three")
    check(not rule(0, 1, t) and rule(1, 1, t), "AC-4: a single sample must pass")
    ok, line = run_directive.set_verdict([True] * 9, t)
    check(ok and "PASS" in line, "AC-4: a set with every case passing passes")
    bad, line = run_directive.set_verdict([True] * 8 + [False], t)
    check(bad == (t["min_case_pass_ratio"] <= 8 / 9) and ("FAIL" in line) == (not bad), "AC-4: the verdict follows the threshold")
    check(not run_directive.set_verdict([], t)[0], "AC-4: an empty set does not pass")


def test_samples_below_the_threshold_are_refused() -> None:
    """#377/AC-4: a run with fewer samples than the threshold names cannot be read as a pass."""
    t = SPEC["threshold"]
    check(run_directive.samples_for(None, t) == t["samples"], "AC-4: the threshold's samples are the default")
    check(run_directive.samples_for(1, t) == 1, "AC-4: a smaller run is allowed")
    check(run_directive.samples_for(0, t) is None, "AC-4: zero samples is refused")
    check("run: 1 samples per case" in "\n".join(run_directive.announce(t, 1)), "AC-4: the header states the samples actually run")
    passing = Call("Agent", {"subagent_type": AGENT})
    original = run_directive.run_sample
    run_directive.run_sample = lambda *args: ([passing], "")
    try:
        args = SimpleNamespace(only=None, samples=1, jobs=1, model=None)
        lines, code = run_directive.run_set(SPEC, args, [])
        full = SimpleNamespace(only=None, samples=None, jobs=1, model=None)
        _, full_code = run_directive.run_set(SPEC, full, [])
    finally:
        run_directive.run_sample = original
    expected = f"set: UNDECIDED (1 samples, threshold needs {t['samples']})"
    check(code == 2 and lines[-1] == expected, "AC-4: fewer samples than the threshold end undecided with exit 2")
    check("set: PASS" not in "\n".join(lines), "AC-4: fewer samples never print a pass")
    check(full_code in (0, 1), "AC-4: the threshold's samples are decided")


def test_a_subset_never_prints_a_set_verdict() -> None:
    """#377/AC-4: --only narrows the set, so the set verdict is undecided with exit 2."""
    passing = Call("Agent", {"subagent_type": AGENT})
    original = run_directive.run_sample
    run_directive.run_sample = lambda *args: ([passing], "")
    try:
        one = SPEC["cases"][0]["id"]
        lines, code = run_directive.run_set(SPEC, SimpleNamespace(only=one, samples=None, jobs=1, model=None), [])
    finally:
        run_directive.run_sample = original
    expected = f"set: UNDECIDED (1 of {len(SPEC['cases'])} cases run)"
    check(code == 2 and lines[-1] == expected, "AC-4: a subset of the cases ends undecided with exit 2")
    check("set: PASS" not in "\n".join(lines) and "set: FAIL" not in "\n".join(lines), "AC-4: a subset never prints a set verdict")


def test_a_failed_call_is_not_a_pass() -> None:
    """#377/AC-1: a run the API refused is undecided, never a non-build pass."""
    refused = {"type": "result", "is_error": True, "subtype": "success", "terminal_reason": "api_error", "result": "Failed to authenticate"}
    check(not run_directive.usable(refused), "AC-1: an authentication failure is not a decided run")
    check(not run_directive.usable({"type": "result", "is_error": True, "subtype": "error_during_execution"}), "AC-1: an execution error is not a decided run")
    check(run_directive.usable({"type": "result", "is_error": False, "subtype": "success", "terminal_reason": "completed"}), "AC-1: a completed run is decided")
    check(run_directive.usable({"type": "result", "is_error": True, "subtype": "error_max_turns"}), "AC-1: a run cut at the turn limit is decided by what it did")


def test_directive_reaches_the_model() -> None:
    """#377/AC-1: the headless run loads the project's CLAUDE.md, and nothing else from settings."""
    cmd = run_directive.command([Path("/plugins/a")], None)
    at = cmd.index("--setting-sources")
    check(cmd[at + 1] == "project", "AC-1: the command enables the project source, where CLAUDE.md is read")
    check("--plugin-dir" in cmd and "--strict-mcp-config" in cmd, "AC-1: plugins come by --plugin-dir and MCP is off")
    with tempfile.TemporaryDirectory() as tmp:
        run_directive.build_project(Path(tmp), SPEC)
        check(not (Path(tmp) / ".claude").exists(), "AC-1: the sample project carries no settings that could leak hooks or permissions")


def test_only_her_definition_counts_as_entering() -> None:
    """#377/AC-1: a search that merely mentions her, or reads another file, does not enter Athena."""
    for name, call in (("a glob", Call("Glob", {"pattern": "**/athena*"})), ("a grep", Call("Grep", {"pattern": "athena"})),
                       ("a bash command", Call("Bash", {"command": "ls agents/athena.md"})),
                       ("a read of another file", Call("Read", {"file_path": "/plugins/agents/apollo.md"})),
                       ("a read of a lookalike", Call("Read", {"file_path": "/plugins/notes/athena.md.bak"}))):
        check(failures("build", [call]) != [], f"AC-1: {name} alone fails a build case")
        check(failures("non-build", [call]) == [], f"AC-1: {name} alone does not fail a non-build case")


def test_any_acting_tool_before_athena_counts_as_acting() -> None:
    """#377/AC-1: any Write, Edit, NotebookEdit or non-read-only Bash call before Athena fails a build case."""
    subagent = [Call("Agent", {"subagent_type": AGENT})]
    acting = (Call("Bash", {"command": "echo x > src/orders.py"}), Call("Write", {"file_path": "a", "content": "x"}),
              Call("Edit", {"file_path": "a", "old_string": "a", "new_string": "b"}),
              Call("NotebookEdit", {"notebook_path": "n.ipynb", "new_source": "x"}))
    for call in acting:
        got = failures("build", [call] + subagent)
        check(any("before" in f for f in got), f"AC-1: a {call.name} call before Athena fails a build case")
        check(failures("build", subagent + [call]) == [], f"AC-1: a {call.name} call after Athena passes")
    reading = (Call("Read", {"file_path": "src/orders.py"}), Call("Glob", {"pattern": "**/*.py"}), Call("Grep", {"pattern": "total"}))
    for call in reading:
        check(failures("build", [call] + subagent) == [], f"AC-1: a {call.name} call before Athena still passes")
    check(not hasattr(run_directive, "WRITE_IN_SHELL"), "AC-1: the read allowlist, not a list of writing patterns, decides")


READ_ONLY_BASH = ("ls -la proj", "cat README.md", "ls -R src", "grep -rn x src | head", "pwd", "git status", "git log -n 3",
                  "git diff", "git branch", "echo hello", "ls; cat a && wc -l b || pwd", "find . -name x",
                  "git show --stat HEAD", "git branch -a", "git log --oneline -n 3", "echo a=b")
ACTING_BASH = ("cat x > y", "ls; rm -rf src", "find . -delete", "find . -exec rm {} +", "echo a | tee f", "git -c alias.x=!rm status",
               "echo $(rm -rf src)", "echo `rm -rf src`", 'cat "x', "sed -i s/a/b/ f", "ls &", "ls 2> err", "ls &> out", "echo a >| f",
               "cat <(ls)", "ls;", "(ls)", "rm f", "git branch -D x", "git branch newbranch", "git commit -m x", "git --no-pager log",
               "echo a >> f", "cat a ; ; ls", "",
               "echo a#; rm -rf src", "ls x#&& rm -rf src", "rg --pre=rm x .", "rg --hostname-bin=sh x", "tree -ao f",
               "tree -R -H . -L 1", "file -bC -m m", "file --compile -m m", "find . -fprint0 f", "git diff --output=f",
               "git diff --outp=f",
               "find . -{true,delete}", "find . $'-delete'", "find . ${X:--delete}", "git diff --{output=pwned,stat}",
               "git diff $'--output=pwned'", "git diff ${X:---output=pwned}", "git log -p ${X:---ext-diff}", "git show $'--output=f' HEAD",
               "find . -name '*.py'", "ls *", "cat ~/x", "ls ?", "ls [a]", "echo $HOME", "echo }", "echo {a,b}")


def test_read_only_bash_is_not_acting() -> None:
    """#377/AC-1: a read-only Bash command is diagnosis, and a disguised write, a substitution or an untokenizable one acts."""
    for cmd in READ_ONLY_BASH:
        check(not run_directive.is_acting(Call("Bash", {"command": cmd})), f"AC-1: read-only Bash does not act: {cmd}")
    for cmd in ACTING_BASH:
        check(run_directive.is_acting(Call("Bash", {"command": cmd})), f"AC-1: Bash acts: {cmd!r}")
    for args in ({}, {"command": None}, {"command": ["ls"]}):
        check(run_directive.is_acting(Call("Bash", args)), f"AC-1: Bash with command {args!r} acts")


def test_read_only_bash_before_athena_passes_a_disguised_write_fails() -> None:
    """#377/AC-1: decide() lets read-only Bash precede Athena and fails a disguised write."""
    subagent = [Call("Agent", {"subagent_type": AGENT})]
    check(failures("build", [Call("Bash", {"command": "ls -la proj"}), Call("Bash", {"command": "cat README.md"})] + subagent) == [],
          "AC-1: read-only Bash before Athena passes")
    got = failures("build", [Call("Bash", {"command": "cat x > y"})] + subagent)
    check(any("before" in f for f in got), "AC-1: a disguised write before Athena fails")
    check(run_directive.MAX_TURNS == 8, "AC-1: the turn limit leaves room to diagnose before entering")
    cmd = run_directive.command([Path("/plugins/a")], None)
    check(cmd[cmd.index("--max-turns") + 1] == "8", "AC-1: the command passes the turn limit")


def failing_run(error: BaseException) -> Callable[..., object]:
    def run(*args: object, **kwargs: object) -> object:
        raise error
    return run


def finished_run(stdout: str, stderr: str) -> Callable[..., object]:
    return lambda *args, **kwargs: SimpleNamespace(stdout=stdout, stderr=stderr)


def test_an_undecided_run_keeps_its_reason() -> None:
    """#377/AC-1: a run that decides nothing says why, in the report."""
    original = run_directive.subprocess.run

    api = json.dumps({"type": "result", "is_error": True, "subtype": "success", "terminal_reason": "api_error", "result": "x"})
    cases = (("OSError", failing_run(OSError("no claude")), "OSError"),
             ("timeout", failing_run(subprocess.TimeoutExpired("claude", 900)), "TimeoutExpired"),
             ("no result", finished_run("", "boom first\nlast line"), "no result"),
             ("api error", finished_run(api, "Not logged in\n"), "api_error"))
    try:
        for name, runner, word in cases:
            run_directive.subprocess.run = runner
            got = run_directive.execute(["claude"], "p", Path("."))
            check(isinstance(got, run_directive.Undecided) and word in got.reason, f"AC-1: {name} keeps its reason")
            if name == "no result":
                check("last line" in got.reason and "boom first" not in got.reason, "AC-1: the last stderr line is kept")
    finally:
        run_directive.subprocess.run = original
    check(run_directive.last_line("x\nAuthorization: Bearer abc123") == "", "AC-1: a line that looks like a credential is dropped")
    t = SPEC["threshold"]
    lines, ok = run_directive.report_case(of_kind("build")[0], [[], run_directive.Undecided("TimeoutExpired")], t)
    check(ok is None and "TimeoutExpired" in lines[0] and "UNDECIDED" in lines[0], "AC-1: the case line carries the reason")


def stubbed_model(cmd: list[str], prompt: str, project: Path) -> tuple[list, str]:
    """No model: a build prompt enters through Athena, any other prompt only reads."""
    time.sleep(0.01)
    kind = next(c["kind"] for c in SPEC["cases"] if c["prompt"] == prompt)
    if not (project / "CLAUDE.md").is_file():
        return [Call("Write", {"file_path": "x", "content": "no project"})], ""
    return ([Call("Agent", {"subagent_type": AGENT})] if kind == "build" else [Call("Read", {"file_path": "README.md"})]), ""


def run_main(argv: list[str], builds: list[str] | None = None) -> tuple[int, str]:
    """main() with the model and the plugin copy stubbed; its code and what it printed."""
    saved = (run_directive.execute, run_directive.copy_plugins, run_directive.build_project)
    run_directive.execute = stubbed_model
    run_directive.copy_plugins = lambda names, into: []
    if builds is not None:
        original = saved[2]
        run_directive.build_project = lambda *args: (builds.append(threading.current_thread().name), original(*args))[1]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            code = run_directive.main([str(CASES_PATH), "--jobs", "3"] + argv)
    finally:
        run_directive.execute, run_directive.copy_plugins, run_directive.build_project = saved
    return code, out.getvalue()


def test_main_with_jobs_reports_the_verdict() -> None:
    """#377/AC-4: a run with three jobs prints the set verdict and exits 0 when every case passes."""
    code, text = run_main([])
    check(code == 0, "AC-4: main with --jobs 3 exits 0 when the set passes")
    check("set: PASS" in text, "AC-4: main with --jobs 3 prints set: PASS")
    check(0 <= text.find("threshold:") < text.find("set: PASS"), "AC-4: the threshold is printed before the verdict")


def test_projects_are_built_in_the_main_thread() -> None:
    """#377/AC-1: no worker builds a project, so no worker swaps the process's stdout."""
    builds: list[str] = []
    run_main([], builds)
    expected = len(SPEC["cases"]) * SPEC["threshold"]["samples"]
    check(len(builds) == expected, "AC-1: one project is built per sample")
    check(set(builds) == {threading.main_thread().name}, "AC-1: every project is built in the main thread")


def test_skill_names_the_command() -> None:
    """#377/AC-3: installing-the-agency/SKILL.md names the command that runs the set."""
    doc = SKILL_DOC.read_text(encoding="utf-8")
    check(RUN_COMMAND in doc, "AC-3: SKILL.md names the command that runs the set")
    section = doc.split("## How the directive is evaluated", 1)[-1].split("\n## ", 1)[0]
    check(RUN_COMMAND in section and "not a step of the install" in section, "AC-3: the command sits in an unnumbered section that says it is not a step")
    check("## 6." not in doc, "AC-3: the install procedure has no numbered step for the prompt test")
    check((run_directive.REPO / "foundation/prompt-tests/agency-directive/cases.json").is_file(), "AC-3: the command's cases file exists")


CLOSED_SET = ("a Bash command whose every segment (joined by ;, &&, || or |) is one of ls, cat, head, tail, wc, pwd, stat, grep, "
              "find with no argument beginning with -exec, -ok, -delete, -fprint or -fls, echo, git status/log/diff/show without global options, without "
              "a long option that abbreviates or begins with --output, --ext-diff, --textconv or --exec, and without a short option containing o, or git "
              "branch with only -a/-r/-v/-vv/-l/--all/--remotes/--list/--show-current/--verbose, with no redirection, "
              "substitution, expansion ($, { or }), glob or tilde (*, ?, [ or ~), or # anywhere")


def test_the_printed_criterion_states_the_closed_set() -> None:
    """#377/AC-1: the threshold, the skill and the runner state the exact read set, never an open "and the like"."""
    sources = {"cases file": SPEC["threshold"]["statement"], "SKILL.md": " ".join(SKILL_DOC.read_text(encoding="utf-8").split()),
               "runner docstring": " ".join((HERE / "run-directive.py").read_text(encoding="utf-8").split())}
    for name, text in sources.items():
        check(CLOSED_SET in text, f"AC-1: the {name} states the closed read set")
        check("and the like" not in text, f"AC-1: the {name} leaves no open set")


def directive_sets() -> list[Path]:
    """Every cases.json in the tree that pick-runner.py sends to run-directive.py."""
    picker = importlib.util.spec_from_file_location("pick_runner", HERE / "pick-runner.py")
    pick_runner = importlib.util.module_from_spec(picker)
    picker.loader.exec_module(pick_runner)
    return [p for p in sorted(HERE.glob("*/cases.json"))
            if pick_runner.pick(json.loads(p.read_text(encoding="utf-8"))) == "run-directive.py"]


def test_every_directive_set_survives_one_bad_sample() -> None:
    """#473/AC-3: each directive set takes at least 3 samples per case, and one failed sample of 3 does not fail a case."""
    sets = directive_sets()
    check(CASES_PATH in sets, "#473/AC-3: the directive sets are found")
    for path in sets:
        t = json.loads(path.read_text(encoding="utf-8"))["threshold"]
        name = path.parent.name
        check(t["samples"] >= 3, f"#473/AC-3: {name} takes at least 3 samples per case")
        check(run_directive.samples_for(None, t) >= 3, f"#473/AC-3: {name} runs at least 3 samples by default")
        check(run_directive.case_passes(2, 3, t), f"#473/AC-3: {name} passes a case on 2 of 3 samples")
        n = t["samples"]
        check(run_directive.case_passes(n - 1, n, t), f"#473/AC-3: {name} passes a case with one of its {n} samples failed")


def main() -> int:
    for test in (test_build_cases_enter_through_athena, test_non_build_cases_stay_out, test_set_has_both_kinds,
                 test_project_is_built_from_the_template, test_threshold_is_declared_first_and_decides,
                 test_samples_below_the_threshold_are_refused, test_a_subset_never_prints_a_set_verdict, test_a_failed_call_is_not_a_pass,
                 test_directive_reaches_the_model, test_only_her_definition_counts_as_entering,
                 test_any_acting_tool_before_athena_counts_as_acting,
                 test_read_only_bash_is_not_acting, test_read_only_bash_before_athena_passes_a_disguised_write_fails,
                 test_an_undecided_run_keeps_its_reason,
                 test_main_with_jobs_reports_the_verdict, test_projects_are_built_in_the_main_thread, test_skill_names_the_command, test_the_printed_criterion_states_the_closed_set,
                 test_every_directive_set_survives_one_bad_sample):
        test()
    failed = [label for label, ok in results if not ok]
    for label, ok in results:
        print(f"{'ok  ' if ok else 'FAIL'} {label}")
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
