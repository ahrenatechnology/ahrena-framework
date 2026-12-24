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
5. Athena's delegation table sends language work that is not a layer of a
   build to Apollo, which can write it in place (#396/AC-4).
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
10. Mnemosyne is the data-visualization specialist under the executor contract,
    and writes no data pipeline.
11. Helios loads the cloud, Terraform and GitHub Actions skills by the work in
    front of it, and preloads none of them.
12. The language and cloud specialist agents are gone, nothing outside the
    decision records names them, and no plugin advertises one.
13. The skills of the plugins those specialists lived in are all still there.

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


def _loads_the_languages(rel: str, body: str, languages: tuple[str, ...], token: str) -> None:
    red = _step_of(body, "tests red")
    check(red is not None, f"{token} {rel}: has a step that writes the tests red")
    if languages == LANGUAGES:
        touched = _step_of(body, "only those")
        check(touched is not None and red is not None and touched < red,
              f"{token} {rel}: loads only the languages of the files it touches, before the red tests")
        gate = _step_of(body, "language's gate")
        check(gate is not None and red is not None and gate > red,
              f"{token} {rel}: runs each language's gate after the red tests, before handing back")
    for lang in languages:
        step = _step_of(body, f"`ahrena-engineering-{lang}:writing-{lang}`")
        check(step is not None and red is not None and step < red, f"{token} {rel}: writing-{lang} is invoked before the red tests")
        review = _step_of(body, f"`ahrena-engineering-{lang}:reviewing-{lang}`")
        check(review is not None and red is not None and review > red, f"{token} {rel}: reviewing-{lang} still runs after the code")
    rule = _step_of(body, "`ahrena-engineering-security:rules/layer-exposure.md`")
    check(rule is not None and red is not None and rule < red, f"{token} {rel}: the exposure rule is read before the red tests")


def test_builders_load_the_discipline_first() -> None:
    for rel, languages in BUILDERS.items():
        _loads_the_languages(rel, (ROOT / rel).read_text(encoding="utf-8"), languages, "#438/AC-2")


STANDALONE_LANGUAGES = ("Python", "TypeScript", "Go", "Rust")


def test_athena_sends_standalone_work_to_apollo() -> None:
    body = (ROOT / "engineering/development/agents/athena.md").read_text()
    table = body[body.find("## Delegation"):body.find("## Done when")]
    agent = "ahrena-engineering-backend:apollo"
    row = next((line for line in table.splitlines() if f"`{agent}`" in line and "not a layer of" in line), "")
    for language in STANDALONE_LANGUAGES:
        check(language in row, f"#396/AC-4 Athena's delegation table routes {language} work that is not a layer to {agent}")
    apollo = (ROOT / "engineering/backend/agents/apollo.md").read_text()
    check("- `in_place`:" in apollo, f"#396/AC-1 {agent} takes `in_place` for standalone work written where it stands")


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


MNEMOSYNE = "engineering/data/agents/mnemosyne.md"


def test_mnemosyne_visualizes_data() -> None:
    body = (ROOT / MNEMOSYNE).read_text(encoding="utf-8")
    description = _frontmatter(body).get("description", "")
    check("data-visualization specialist" in description, "#439/AC-1 Mnemosyne's description names the data-visualization specialist")
    check(all(word in body for word in ("chart", "dashboard")), "#439/AC-1 Mnemosyne writes charts and dashboards")
    check("You never write a data pipeline" in body, "#439/AC-1 Mnemosyne states it never writes a data pipeline")
    pipeline = [word for word in ("medallion", "bronze", "- `layer`:") if word in body]
    check(not pipeline, "#439/AC-1 Mnemosyne takes no pipeline layer to write" + (f": {pipeline}" if pipeline else ""))
    missing = [phrase for phrase in (*CONTRACT, "the same branch with a red test run and a green test run") if phrase not in body]
    check(not missing, "#439/AC-1 Mnemosyne states the executor contract" + (f", missing {missing}" if missing else ""))
    tools = [t.strip() for t in _frontmatter(body).get("tools", "").split(",")]
    check("Agent" not in tools and "## Delegation\n\nNone." in body, "#439/AC-1 Mnemosyne delegates nothing")
    _loads_the_languages(MNEMOSYNE, body, LANGUAGES, "#439/AC-1")


HELIOS = "engineering/devops/agents/helios.md"
# The technology skills Helios loads by the work, by plugin.
HELIOS_SKILLS = {
    "aws": ("designing-on-aws", "reviewing-aws", "diagnosing-aws-deployments"),
    "gcp": ("designing-on-gcp", "reviewing-gcp", "diagnosing-gcp-deployments"),
    "azure": ("designing-on-azure", "reviewing-azure", "diagnosing-azure-deployments"),
    "terraform": ("writing-terraform", "reviewing-terraform", "debugging-terraform"),
    "devops": ("writing-pipelines", "reviewing-pipelines", "debugging-pipelines", "planning-deployments"),
}


def test_helios_loads_the_skills_by_the_work() -> None:
    body = (ROOT / HELIOS).read_text(encoding="utf-8")
    steps = "\n".join(line for line in body.splitlines() if re.match(r"^\d+\. ", line))
    check(_step_of(body, "only those") is not None, "#439/AC-2 Helios loads only the skills the work in front of it touches")
    head = body.split("\n---", 1)[0]
    for plugin, names in HELIOS_SKILLS.items():
        for name in names:
            qualified = f"ahrena-engineering-{plugin}:{name}"
            exists = (ROOT / "engineering" / plugin / "skills" / name / "SKILL.md").is_file()
            check(exists and f"`{qualified}`" in steps, f"#439/AC-2 Helios invokes {qualified} at a step of its procedure")
            check(qualified not in head, f"#439/AC-2 Helios does not preload {qualified}")


# Built by concatenation, so this file does not match itself.
SPECIALISTS = {
    "python": "pyth" + "ia",
    "typescript": "prot" + "eus",
    "go": "ariad" + "ne",
    "rust": "tal" + "os",
    "aws": "atl" + "as",
    "azure": "oura" + "nos",
    "gcp": "hyper" + "ion",
    "terraform": "ga" + "ia",
}
SPECIALIST_NAME = re.compile(r"\b(" + "|".join(SPECIALISTS.values()) + r")\b", re.IGNORECASE)
# The database docs cite the vendor's managed MongoDB service by its product name and its documentation's path.
VENDOR_PRODUCT = re.compile(r"MongoDB " + "Atl" + r"as|mongodb\.com/docs/" + "atl" + "as/", re.IGNORECASE)
MANIFESTS = (".claude-plugin", ".codex-plugin", ".cursor-plugin")


def test_specialists_are_gone() -> None:
    for plugin, name in SPECIALISTS.items():
        path = ROOT / "engineering" / plugin / "agents" / f"{name}.md"
        check(not path.exists(), f"#439/AC-3 engineering/{plugin}/agents/{name}.md is deleted")
    named = []
    for p in tracked():
        if p.startswith("docs/adr/"):
            continue
        text = VENDOR_PRODUCT.sub("", (ROOT / p).read_text(encoding="utf-8", errors="replace"))
        named += [f"{p}: {m}" for m in sorted({m.lower() for m in SPECIALIST_NAME.findall(text)})]
    check(not named, "#439/AC-3 no tracked file outside docs/adr names a removed specialist" + (f": {named}" if named else ""))
    market = {p["name"]: p for p in json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))["plugins"]}
    for plugin in SPECIALISTS:
        descriptions = [market[f"ahrena-engineering-{plugin}"]["description"]]
        for variant in MANIFESTS:
            manifest = json.loads((ROOT / "engineering" / plugin / variant / "plugin.json").read_text(encoding="utf-8"))
            check("agents" not in manifest, f"#439/AC-3 engineering/{plugin}/{variant}/plugin.json declares no agents directory")
            descriptions.append(manifest["description"])
        stale = [d for d in descriptions if "specialist" in d.lower() or "designs, reviews and diagnoses" in d]
        check(not stale, f"#439/AC-3 no manifest or marketplace entry of ahrena-engineering-{plugin} advertises a specialist agent")


# The skills each specialist's plugin keeps once the agent is gone.
KEPT_SKILLS = {
    "python": ("writing-python", "reviewing-python", "debugging-python"),
    "typescript": ("writing-typescript", "reviewing-typescript", "debugging-typescript"),
    "go": ("writing-go", "reviewing-go", "debugging-go"),
    "rust": ("writing-rust", "reviewing-rust", "debugging-rust"),
    "terraform": HELIOS_SKILLS["terraform"],
    "aws": HELIOS_SKILLS["aws"],
    "gcp": HELIOS_SKILLS["gcp"],
    "azure": HELIOS_SKILLS["azure"],
}


def test_specialist_skills_are_kept() -> None:
    for plugin, names in KEPT_SKILLS.items():
        missing = [n for n in names if not (ROOT / "engineering" / plugin / "skills" / n / "SKILL.md").is_file()]
        check(not missing, f"#439/AC-4 ahrena-engineering-{plugin} keeps its skills" + (f", missing {missing}" if missing else ""))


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
    test_athena_sends_standalone_work_to_apollo()
    test_no_clef_stage()
    test_executor_contract()
    test_iris_follows_the_project_design_system()
    test_retired_writers_are_gone()
    test_daedalus_delivers_html_wireframe()
    test_mnemosyne_visualizes_data()
    test_helios_loads_the_skills_by_the_work()
    test_specialists_are_gone()
    test_specialist_skills_are_kept()
    failures = [label for label, ok in results if not ok]
    for label, ok in results:
        print(f"{'ok  ' if ok else 'FAIL'}  {label}")
    print(f"\n{'all passed' if not failures else f'{len(failures)} failed'}")
    sys.exit(1 if failures else 0)
