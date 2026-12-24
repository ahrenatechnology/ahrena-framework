#!/usr/bin/env python3
"""The agency reaches the stack plugins: names resolve, the graph stays acyclic, CI runs every suite.

1. Every `ahrena-engineering-<stack>:<skill>` named by an artifact outside the
   stack plugins is a skill that exists (#290/AC-2).
2. `foundation/hooks/validate-artifacts.py` passes, and with it the acyclic
   plugin graph (#290/AC-2, #290/AC-4).
3. Each agent that writes code invokes the writing skill of every language it
   names in its review step, only for the files it touches, and reads the
   exposure rule, at a step numbered before the one that writes the red tests;
   the language's gate and review skill run after them (#438/AC-2).
4. Every test suite in the tree has a step in `.github/workflows/validate.yml`.
5. Athena's delegation table reaches each language specialist and says when it
   is used instead of a builder (#396/AC-4).
6. No agent, skill, doc or plugin description of the development plugin
   mentions Clef, and the Clef decision-gate doc is gone (#418/AC-1).
7. Every executor states the one executor contract, and none can delegate
   (#438/AC-1); Iris follows the project's design system and names no kit
   (#438/AC-3).
8. The per-layer writers are gone, and nothing outside the decision records
   names them (#438/AC-4).
9. Daedalus states the wireframe delivery order on GitHub (the published page
   before the file at its commit, the HTML file always versioned on the branch)
   and its example wireframe is an HTML file (#438/AC-6).

Standard library only. Run from anywhere: paths resolve from this file.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STACKS = ("python", "go", "rust", "typescript", "terraform", "aws", "gcp", "azure", "database")
NAMED = re.compile(r"ahrena-engineering-(" + "|".join(STACKS) + r"):(?:skills/)?([a-z0-9-]+)")
LANGUAGES = ("python", "typescript", "go", "rust", "terraform")
BUILDERS = {
    "engineering/backend/agents/apollo.md": LANGUAGES,
    "engineering/data/agents/clio.md": LANGUAGES,
    "engineering/data/agents/mnemosyne.md": ("python", "typescript", "go", "rust"),
    "engineering/database/agents/chronos.md": LANGUAGES,
    "engineering/frontend/agents/iris.md": LANGUAGES,
}
# What an executor receives and hands back, and what it never does.
CONTRACT = (
    "a branch, a plan and its acceptance criteria",
    "never slice a plan",
    "never open, edit or merge a pull request",
    "never review",
)
EXECUTORS = {
    "engineering/backend/agents/apollo.md": "the same branch with a red test run and a green test run",
    "engineering/data/agents/clio.md": "the same branch with a red test run and a green test run",
    "engineering/database/agents/chronos.md": "the same branch with a red test run and a green test run",
    "engineering/frontend/agents/iris.md": "the same branch with a red test run and a green test run",
    # Daedalus hands the wireframe back for its owner first, then the red skeleton.
    "engineering/frontend/agents/daedalus.md": "the same branch with the wireframe for approval",
}
# #290: fixtures and a template, not suites of their own.
NOT_SUITES = {
    "costs/runtime/test-support.py",
    "foundation/skills/writing-hooks/references/test-template.py",
}

results: list[tuple[str, bool]] = []


def check(ok: bool, label: str) -> None:
    results.append((label, ok))


def tracked(*patterns: str) -> list[str]:
    out = subprocess.run(["git", "ls-files", *patterns], cwd=ROOT, capture_output=True, text=True, check=True)
    return [line for line in out.stdout.splitlines() if line]


def test_named_stack_skills_exist() -> None:
    outside = [
        p for p in tracked("*.md", "*.json", "*.py")
        if not any(p.startswith(f"engineering/{s}/") for s in STACKS) and not p.startswith("artifacts/")
    ]
    missing = []
    for rel in outside:
        text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        for stack, name in NAMED.findall(text):
            if name in ("rules", "docs", "agents", "hooks"):
                continue
            if not (ROOT / "engineering" / stack / "skills" / name / "SKILL.md").is_file() and not (
                ROOT / "engineering" / stack / "agents" / f"{name}.md"
            ).is_file():
                missing.append(f"{rel}: ahrena-engineering-{stack}:{name}")
    check(not missing, "#290/AC-2 every stack skill or agent named outside its plugin exists" + (f": {missing}" if missing else ""))


def test_gate_passes() -> None:
    r = subprocess.run([sys.executable, "foundation/hooks/validate-artifacts.py"], cwd=ROOT, capture_output=True, text=True)
    check(r.returncode == 0, "#290/AC-2 #438/AC-5 validate-artifacts.py passes" + ("" if r.returncode == 0 else f": {r.stdout[-400:]}"))
    check("cycle" not in r.stdout, "#290/AC-4 the plugin graph has no cycle")


def _step_of(body: str, needle: str) -> int | None:
    for line in body.splitlines():
        found = re.match(r"^(\d+)\. ", line)
        if found and needle in line:
            return int(found.group(1))
    return None


def test_builders_load_the_discipline_first() -> None:
    for rel, languages in BUILDERS.items():
        body = (ROOT / rel).read_text(encoding="utf-8")
        red = _step_of(body, "tests red")
        check(red is not None, f"{rel}: has a step that writes the tests red")
        if languages == LANGUAGES:
            touched = _step_of(body, "only those")
            check(touched is not None and red is not None and touched < red,
                  f"#438/AC-2 {rel}: loads only the languages of the files it touches, before the red tests")
            gate = _step_of(body, "language's gate")
            check(gate is not None and red is not None and gate > red,
                  f"#438/AC-2 {rel}: runs each language's gate after the red tests, before handing back")
        for lang in languages:
            step = _step_of(body, f"`ahrena-engineering-{lang}:writing-{lang}`")
            check(step is not None and red is not None and step < red, f"{rel}: writing-{lang} is invoked before the red tests")
            review = _step_of(body, f"`ahrena-engineering-{lang}:reviewing-{lang}`")
            check(review is not None and red is not None and review > red, f"{rel}: reviewing-{lang} still runs after the code")
        rule = _step_of(body, "`ahrena-engineering-security:rules/layer-exposure.md`")
        check(rule is not None and red is not None and rule < red, f"{rel}: the exposure rule is read before the red tests")


SPECIALISTS = {
    "ahrena-engineering-python:pythia": "Python",
    "ahrena-engineering-typescript:proteus": "TypeScript",
    "ahrena-engineering-go:ariadne": "Go",
    "ahrena-engineering-rust:talos": "Rust",
}


def test_athena_reaches_the_specialists() -> None:
    body = (ROOT / "engineering/development/agents/athena.md").read_text()
    table = body[body.find("## Delegation"):body.find("## Done when")]
    for agent, language in SPECIALISTS.items():
        row = next((line for line in table.splitlines() if f"`{agent}`" in line), "")
        check(language in row and "not a layer of" in row, f"#396/AC-4 Athena's delegation table routes {language} work that is not a layer to {agent}")
        path = ROOT / "engineering" / agent.split(":")[0].removeprefix("ahrena-engineering-") / "agents" / f"{agent.split(':')[1]}.md"
        check(path.is_file() and "`in_place`" in path.read_text(), f"#396/AC-1 {agent} exists and takes `in_place`")


def test_no_clef_stage() -> None:
    plugin = ROOT / "engineering/development"
    files = tracked(*(f"engineering/development/{d}" for d in ("agents", "skills", "docs")))
    files += [f"engineering/development/{d}/plugin.json" for d in (".claude-plugin", ".codex-plugin", ".cursor-plugin")]
    named = [f for f in files if "clef" in (ROOT / f).read_text(encoding="utf-8", errors="replace").lower()]
    check(not named, "#418/AC-1 no agent, skill, doc or manifest of the development plugin mentions Clef" + (f": {named}" if named else ""))
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    entry = next(p for p in market["plugins"] if p["name"] == "ahrena-engineering-development")
    check("clef" not in json.dumps(entry).lower(), "#418/AC-1 the marketplace entry of the development plugin does not mention Clef")
    check(not (plugin / "docs/clef-decision-gate.md").exists(), "#418/AC-1 docs/clef-decision-gate.md is deleted")


def _frontmatter(body: str) -> dict[str, str]:
    head = body.split("\n---", 1)[0]
    return dict(line.split(": ", 1) for line in head.splitlines() if ": " in line and not line.startswith(" "))


def test_executor_contract() -> None:
    for rel, out in EXECUTORS.items():
        body = (ROOT / rel).read_text(encoding="utf-8")
        missing = [phrase for phrase in (*CONTRACT, out) if phrase not in body]
        check(not missing, f"#438/AC-1 {rel}: states the executor contract" + (f", missing {missing}" if missing else ""))
        tools = [t.strip() for t in _frontmatter(body).get("tools", "").split(",")]
        check("Agent" not in tools, f"#438/AC-1 {rel}: has no Agent tool, so it delegates nothing")
        check("## Delegation\n\nNone." in body, f"#438/AC-1 {rel}: its Delegation section is None")


def test_iris_follows_the_project_design_system() -> None:
    path = ROOT / "engineering/frontend/agents/iris.md"
    if not path.is_file():
        check(False, "#438/AC-3 engineering/frontend/agents/iris.md exists")
        return
    body = path.read_text(encoding="utf-8")
    check("the design system the project declares" in body, "#438/AC-3 Iris reads the design system the project declares before writing UI")
    scoped = re.findall(r"@[a-z0-9-]+/[a-z0-9-]+", body)
    check(not scoped, "#438/AC-3 Iris names no package of a specific kit" + (f": {scoped}" if scoped else ""))


# Built by concatenation, so this file does not match itself.
RETIRED = ("hepha" + "estus", "agl" + "aia")


def test_retired_writers_are_gone() -> None:
    for name in RETIRED:
        gone = [p for p in ("backend", "frontend") if (ROOT / "engineering" / p / "agents" / f"{name}.md").exists()]
        check(not gone, f"#438/AC-4 agents/{name}.md is deleted" + (f": {gone}" if gone else ""))
    named = [
        p for p in tracked()
        if not p.startswith("docs/adr/")
        and any(n in (ROOT / p).read_text(encoding="utf-8", errors="replace").lower() for n in RETIRED)
    ]
    check(not named, "#438/AC-4 no tracked file outside docs/adr names a retired writer" + (f": {named}" if named else ""))


def test_daedalus_delivers_html_wireframe() -> None:
    body = (ROOT / "engineering/frontend/agents/daedalus.md").read_text(encoding="utf-8")
    for phrase, meaning in (
        ("never paste the HTML", "skips rendering inline on GitHub"),
        ("run `publish`", "delivers the published page"),
        ("/blob/<sha>/", "falls back to the file at its commit"),
        ("the HTML file stays versioned on `branch`", "keeps the HTML file versioned on the branch"),
        ("why the earlier ones were not", "states the path used and why when asking for approval"),
    ):
        check(phrase in body, f"#438/AC-6 Daedalus {meaning}")
    published, at_commit = body.find("run `publish`"), body.find("/blob/<sha>/")
    check(0 <= published < at_commit, "#438/AC-6 Daedalus tries the published page before the file link")
    examples = body[body.find("## Example"):]
    check("docs/wireframes/cart.html" in examples, "#438/AC-6 Daedalus's example wireframe is an HTML file")


def test_ci_runs_every_suite() -> None:
    workflow = (ROOT / ".github/workflows/validate.yml").read_text(encoding="utf-8")
    suites = [p for p in tracked("*/test-*.py", "*_test.py") if p not in NOT_SUITES]
    absent = [p for p in suites if p not in workflow]
    check(not absent, "every test suite in the tree has a CI step" + (f": {absent}" if absent else ""))


if __name__ == "__main__":
    test_named_stack_skills_exist()
    test_gate_passes()
    test_builders_load_the_discipline_first()
    test_ci_runs_every_suite()
    test_athena_reaches_the_specialists()
    test_no_clef_stage()
    test_executor_contract()
    test_iris_follows_the_project_design_system()
    test_retired_writers_are_gone()
    test_daedalus_delivers_html_wireframe()
    failures = [label for label, ok in results if not ok]
    for label, ok in results:
        print(f"{'ok  ' if ok else 'FAIL'}  {label}")
    print(f"\n{'all passed' if not failures else f'{len(failures)} failed'}")
    sys.exit(1 if failures else 0)
