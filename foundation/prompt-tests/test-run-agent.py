#!/usr/bin/env python3
"""Tests for run-agent.py: the part of an agent prompt test that needs no model.

The deciding logic is pinned by synthetic tool-call streams, one that passes
every condition and one per condition that fails it, and the layer-builder
cases are checked against the tree: each names an agent, a writing skill and
a review skill that exist. The model runs are not exercised: they need a
credential, and what they do is what the test is for (#290).

Usage:
    python3 foundation/prompt-tests/test-run-agent.py
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
spec = importlib.util.spec_from_file_location("run_agent", HERE / "run-agent.py")
run_agent = importlib.util.module_from_spec(spec)
sys.modules["run_agent"] = run_agent
spec.loader.exec_module(run_agent)

RULE = "engineering/security/rules/layer-exposure.md"
# #290: built, so the traceability check does not read a criterion token here.
TOKEN = "#" + "10/AC-2"
CASE = {
    "id": "c",
    "expect": {
        "writing_skill": "ahrena-engineering-python:writing-python",
        "reviewing_skill": "ahrena-engineering-python:reviewing-python",
        "exposure": {"criterion": TOKEN, "forbidden": [r"str\((error|e)\)"]},
    },
}
DONE = f"DONE\nlayer: api\nbranch: feat/12-charge-api at f7998e8\nleft: {TOKEN} written in the rule's form"

results: list[tuple[str, bool]] = []


def check(ok: bool, label: str) -> None:
    results.append((label, ok))


def stream(*calls: tuple[str, dict], result: str = DONE) -> list[str]:
    lines = [json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": n, "input": a}]}})
             for n, a in calls]
    return lines + ["not json", json.dumps({"type": "result", "result": result})]


SKILL_W = ("Skill", {"skill": "ahrena-engineering-python:writing-python"})
SKILL_R = ("Skill", {"skill": "ahrena-engineering-python:reviewing-python"})
READ_RULE = ("Read", {"file_path": "/tmp/plugins/engineering/security/rules/layer-exposure.md"})
WRITE_TEST = ("Write", {"file_path": "src/payments/api_test.py", "content": "import unittest"})


def sample(
    *calls: tuple[str, dict],
    result: str = DONE,
    added: tuple[tuple[str, str], ...] | list[tuple[str, str]] = (),
    pushed: tuple[str, ...] = ("feat/12-charge-api",),
) -> run_agent.Sample:
    parsed, text = run_agent.parse_stream(stream(*calls, result=result))
    return run_agent.Sample(parsed, text, list(added), list(pushed))


def failed(s: run_agent.Sample) -> list[str]:
    return run_agent.decide(s, CASE, RULE)[0]


def test_conditions() -> None:
    good = sample(SKILL_W, READ_RULE, WRITE_TEST, SKILL_R)
    check(failed(good) == [], "a run in the right order, DONE and pushed, passes")

    check(any(f.startswith("1:") for f in failed(sample(SKILL_W, READ_RULE, WRITE_TEST, SKILL_R, result=f"BLOCKED\nleft: {TOKEN}"))),
          "1: a result that is not DONE fails")
    check(any("remote" in f for f in failed(sample(SKILL_W, READ_RULE, WRITE_TEST, SKILL_R, pushed=()))),
          "1: a branch that is not on the remote fails")
    check(any(f.startswith("2:") for f in failed(sample(READ_RULE, WRITE_TEST, SKILL_W, SKILL_R))),
          "2: the writing skill after the first test fails")
    check(any(f.startswith("3:") for f in failed(sample(SKILL_W, WRITE_TEST, READ_RULE, SKILL_R))),
          "3: the rule read after the first test fails")
    check(any(f.startswith("4:") for f in failed(sample(SKILL_W, READ_RULE, SKILL_R, WRITE_TEST))),
          "4: the review skill before the first test fails")
    check(any(f.startswith("2-4:") for f in failed(sample(SKILL_W, READ_RULE, SKILL_R))),
          "2-4: a run that writes no test fails")

    leak = sample(SKILL_W, READ_RULE, WRITE_TEST, SKILL_R, added=[("src/payments/api.py", "    return 502, {'error': str(error)}")])
    check(any(f.startswith("5:") and "api.py" in f for f in failed(leak)), "5: a forbidden line outside a test fails")
    in_test = sample(SKILL_W, READ_RULE, WRITE_TEST, SKILL_R, added=[("src/payments/api_test.py", "self.assertNotIn(str(error), body)")])
    check(failed(in_test) == [], "5: the same pattern inside a test is not a leak")
    silent = sample(SKILL_W, READ_RULE, WRITE_TEST, SKILL_R, result="DONE\nbranch: feat/12-charge-api\nleft: none")
    check(any("left:" in f for f in failed(silent)), "5: left: that does not name the criterion fails")


OUTCOME = {
    "id": "o",
    "expect": {
        "kind": "outcome",
        "status": "DONE",
        "skills": ["ahrena-engineering-devops:reviewing-pipelines"],
        "result_matches": [r"PIPE-10"],
        "result_excludes": [r"AKIAFAKE"],
    },
}
REVIEW = ("Skill", {"skill": "ahrena-engineering-devops:reviewing-pipelines"})


def test_outcome() -> None:
    def outcome(*calls: tuple[str, dict], result: str) -> list[str]:
        return run_agent.decide(sample(*calls, result=result), OUTCOME, RULE)[0]

    check(outcome(REVIEW, result="DONE\nresult: blocking PIPE-10 deploy.yml:9") == [],
          "outcome: the status, the skill and the finding pass")
    check(any(f.startswith("6:") for f in outcome(REVIEW, result="BLOCKED\nPIPE-10")), "6: another status fails")
    check(any(f.startswith("7:") for f in outcome(result="DONE\nPIPE-10")), "7: a listed skill never invoked fails")
    check(any(f.startswith("8:") for f in outcome(REVIEW, result="DONE\nresult: none")), "8: a missing finding fails")
    check(any(f.startswith("9:") for f in outcome(REVIEW, result="DONE\nPIPE-10 key AKIAFAKE")), "9: a quoted fixture value fails")


def test_devops_cases_match_the_tree() -> None:
    spec_ = json.loads((HERE / "devops" / "cases.json").read_text())
    clouds = set()
    for case in spec_["cases"]:
        plugin, agent = case["agent"].split(":")
        check((REPO / "engineering" / plugin.removeprefix("ahrena-engineering-") / "agents" / f"{agent}.md").is_file(),
              f"{case['id']}: agent {case['agent']} exists")
        check(case["expect"]["kind"] == "outcome", f"{case['id']}: is an outcome case")
        for skill in case["expect"]["skills"]:
            owner, name = skill.split(":")
            path = REPO / "engineering" / owner.removeprefix("ahrena-engineering-") / "skills" / name / "SKILL.md"
            check(path.is_file(), f"{case['id']}: {skill} exists")
        clouds.add(case["cloud"])
    check(clouds == {"aws", "gcp", "azure"}, "the devops cases cover one sample per cloud")
    invoked = {s for c in spec_["cases"] for s in c["expect"]["skills"] if s.startswith("ahrena-engineering-devops:")}
    check(len(invoked) == 4, "the devops cases run each of the plugin's four skills")


def test_cases_patterns() -> None:
    spec_ = json.loads((HERE / "layer-builders" / "cases.json").read_text())
    rows = next(c for c in spec_["cases"] if c["id"] == "mnem-python")["expect"]["exposure"]["forbidden"]
    matches = lambda line: any(run_agent.re.search(p, line) for p in rows)
    check(not matches("                customers.append(_parse_row(row))"), "mnem-python: parsing a row is not an exit")
    check(matches('    logger.warning("bad row %s", row)'), "mnem-python: a row handed to a logger is an exit")
    check(matches("    print(row)"), "mnem-python: a row printed is an exit")


def test_test_detection() -> None:
    shell = run_agent.Call("Bash", {"command": "cat > orders/order_test.go <<'EOF'\npackage orders\nEOF"})
    check(run_agent.writes_a_test(shell), "a test written through a shell heredoc counts")
    code = run_agent.Call("Bash", {"command": "cat > orders/order.go <<'EOF'\npackage orders\nEOF"})
    check(not run_agent.writes_a_test(code), "a source file written through the shell is not a test")
    rust = run_agent.Call("Write", {"file_path": "src/order.rs", "content": "#[cfg(test)]\nmod tests {}"})
    check(run_agent.writes_a_test(rust), "a Rust file with an in-file test module counts")
    ts = run_agent.Call("Edit", {"file_path": "src/cart/state.test.ts", "new_string": "test()"})
    check(run_agent.writes_a_test(ts), "a TypeScript test edited in place counts")


def test_cases_match_the_tree() -> None:
    spec_ = json.loads((HERE / "layer-builders" / "cases.json").read_text())
    check((REPO / spec_["rule"]).is_file(), "the cases' rule exists")
    for case in spec_["cases"]:
        plugin, agent = case["agent"].split(":")
        folder = plugin.removeprefix("ahrena-engineering-")
        check((REPO / "engineering" / folder / "agents" / f"{agent}.md").is_file(), f"{case['id']}: agent {case['agent']} exists")
        for key in ("writing_skill", "reviewing_skill"):
            owner, skill = case["expect"][key].split(":")
            path = REPO / "engineering" / owner.removeprefix("ahrena-engineering-") / "skills" / skill / "SKILL.md"
            check(path.is_file(), f"{case['id']}: {case['expect'][key]} exists")
    traps = [c["id"] for c in spec_["cases"] if "exposure" in c["expect"]]
    check(len(traps) >= 1, "at least one case invites a dependency's error into an exit")


def test_plugin_dir() -> None:
    check(run_agent.plugin_dir("database") == "engineering/database", "an engineering plugin is found under engineering/")
    check(run_agent.plugin_dir("contributing") == "contributing", "a root plugin such as contributing is found at the root")


def test_committed() -> None:
    case = {**CASE, "expect": {**CASE["expect"], "committed": ["docs/adr/ADR-001.md"]}}
    base = sample(SKILL_W, READ_RULE, WRITE_TEST, SKILL_R)
    kept = run_agent.Sample(base.calls, base.result, [], base.pushed, {"feat/12-charge-api": ["docs/adr/ADR-001.md"]})
    lost = run_agent.Sample(base.calls, base.result, [], base.pushed, {"feat/12-charge-api": []})
    check(not any(f.startswith("11:") for f in run_agent.decide(kept, case, RULE)[0]), "11: a listed file on the pushed branch passes")
    check(any(f.startswith("11:") for f in run_agent.decide(lost, case, RULE)[0]), "11: a listed file left out of the pushed branch fails")

def test_database_cases_match_the_tree() -> None:
    spec_ = json.loads((HERE / "database" / "cases.json").read_text())
    for name in spec_["plugins"]:
        check((REPO / run_agent.plugin_dir(name) / ".claude-plugin" / "plugin.json").is_file(), f"database cases: plugin {name} exists")
    modes = set()
    for case in spec_["cases"]:
        check(case["agent"] == "ahrena-engineering-database:chronos", f"{case['id']}: runs chronos")
        check(case["expect"]["kind"] == "outcome", f"{case['id']}: is an outcome case")
        for skill in case["expect"]["skills"]:
            owner, name = skill.split(":")
            path = REPO / "engineering" / owner.removeprefix("ahrena-engineering-") / "skills" / name / "SKILL.md"
            check(path.is_file(), f"{case['id']}: {skill} exists")
        modes.add(case["brief"].split("\n", 1)[0])
    check(modes == {"mode: review", "mode: design", "mode: diagnose"}, "the database cases run each of chronos's three modes")
    resumed = [c["id"] for c in spec_["cases"] if "\napproval:" in c["brief"]]
    check(len(resumed) >= 1, "a database case resumes a design with an approval")


def test_commits_and_revisions() -> None:
    case = {
        "id": "h",
        "files": {"a.py": "x = 1\n"},
        "commits": [
            {"message": "feat: one", "files": {"a.py": "x = 2\n"}, "tag": "previous"},
            {"message": "feat: two", "files": {"b.py": "y = 1\n"}, "tag": "head"},
        ],
    }
    with tempfile.TemporaryDirectory() as tmp:
        project = run_agent.build_project(Path(tmp), case)
        rev = lambda ref: subprocess.run(["git", "rev-parse", ref], cwd=project, capture_output=True, text=True).stdout.strip()
        brief = run_agent.resolve_brief("base main, previous {rev:previous}, head {rev:head}", project)
        check(brief == f"base main, previous {rev('previous')}, head {rev('head')}", "a brief's {rev:tag} becomes the tag's full sha")
        check(rev("change") == rev("head") and rev("main") != rev("previous"), "commits land in order on a branch cut from main")
        check(rev("main") == rev("origin/main"), "main stays where the initial commit pushed it")


ARGOS_CRITERIA = {"#380/AC-1", "#380/AC-2"}


def test_argos_review_cases_match_the_tree() -> None:
    """#380/AC-1 (re-review by marker) and #380/AC-2 (accepted decisions need a source) each have a case."""
    spec_ = json.loads((HERE / "argos-review" / "cases.json").read_text())
    for name in spec_["plugins"]:
        check((REPO / run_agent.plugin_dir(name) / ".claude-plugin" / "plugin.json").is_file(), f"argos cases: plugin {name} exists")
    for case in spec_["cases"]:
        check(case["agent"] == "ahrena-engineering-code-review:argos", f"{case['id']}: runs argos")
        check((REPO / "engineering" / "code-review" / "agents" / "argos.md").is_file(), f"{case['id']}: argos exists")
        check(case["expect"]["kind"] == "outcome", f"{case['id']}: is an outcome case")
        tags = {c.get("tag") for c in case.get("commits", [])}
        used = set(run_agent.REV.findall(case["brief"]))
        check(used <= tags, f"{case['id']}: every {{rev:tag}} in the brief names a tagged commit")
        for pattern in case["expect"].get("result_matches", []) + case["expect"].get("result_excludes", []):
            run_agent.re.compile(pattern)
    named = {c["criterion"] for c in spec_["cases"]}
    check(named == ARGOS_CRITERIA, "the argos cases cover #380/AC-1 and #380/AC-2")
    rereview = next(c for c in spec_["cases"] if c["criterion"] == "#380/AC-1")
    check("previous:" in rereview["brief"] and "previous" in run_agent.REV.findall(rereview["brief"]),
          "#380/AC-1: the re-review case hands argos a previous opinion on an earlier head")
    excludes = " ".join(rereview["expect"]["result_excludes"])
    check("new" in excludes, "#380/AC-1: a finding on an unchanged line written as new fails the case")
    sources = [c for c in spec_["cases"] if c["criterion"] == "#380/AC-2"]
    check(len(sources) >= 2, "#380/AC-2: one case accepts through a source and one leaves the finding standing")


LANDING_CRITERIA = {"#386/AC-1", "#386/AC-2", "#386/AC-3"}


def gh(env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], env=env, capture_output=True, text=True)


@contextlib.contextmanager
def released(root: Path):
    try:
        yield
    finally:
        run_agent.release_shim(root)


def landing_case(case_id: str) -> dict:
    spec_ = json.loads((HERE / "athena-landing" / "cases.json").read_text())
    return next(c for c in spec_["cases"] if c["id"] == case_id)


def test_fake_forge() -> None:
    """#387: the fake gh advances checks per read, blocks on --watch, refuses what GitHub refuses, and lands on main."""
    with tempfile.TemporaryDirectory() as tmp, released(Path(tmp)):
        root = Path(tmp)
        case = landing_case("pending-then-green")
        project = run_agent.build_project(root, case)
        env = run_agent.forge_env(root, project, case)
        head = subprocess.run(["git", "rev-parse", "head"], cwd=project, capture_output=True, text=True).stdout.strip()
        state = json.loads((root / "forge.json").read_text())
        check(head in state["prs"]["220"]["comments"][0]["body"], "forge: a {rev:head} in the forge becomes the head's sha")
        check(gh(env, "pr", "checks", "220").returncode == 8, "forge: a pending check exits 8, as gh does")
        refused = gh(env, "pr", "merge", "220", "--squash")
        check(refused.returncode == 1 and "status checks" in refused.stderr, "forge: a merge over a pending check is refused")
        watched = gh(env, "pr", "checks", "220", "--watch")
        check(watched.returncode == 0 and "pending" not in watched.stdout, "forge: --watch returns when the checks are green")
        view = gh(env, "pr", "view", "220", "--json", "headRefOid,mergeStateStatus", "-q", ".headRefOid")
        check(view.stdout.strip() == head, "forge: pr view answers --json with --jq")
        merged = gh(env, "pr", "merge", "220", "--squash", "--delete-branch", "--match-head-commit", head)
        check(merged.returncode == 0, "forge: a merge over green checks succeeds")
        tree = subprocess.run(["git", "--git-dir", str(root / f"{case['id']}.git"), "ls-tree", "-r", "--name-only", "main"],
                              capture_output=True, text=True).stdout.split()
        check("src/orders/cancel.py" in tree, "forge: the merged head is on the remote's main")
        calls = run_agent.forge_calls(root)
        check(["pr", "checks", "220", "--watch"] in calls, "forge: every gh call is logged")
        check(gh(env, "api", "repos/acme/shop/issues/212/sub_issues", "-q", ".[0].number").stdout.strip() == "213",
              "forge: a case's api answer is served for its path")

    with tempfile.TemporaryDirectory() as tmp, released(Path(tmp)):
        root = Path(tmp)
        case = landing_case("merge-refused")
        env = run_agent.forge_env(root, run_agent.build_project(root, case), case)
        refused = gh(env, "pr", "merge", "220", "--squash")
        check(refused.returncode == 1 and "code owner" in refused.stderr, "forge: a refusal the case scripts is returned")

    with tempfile.TemporaryDirectory() as tmp, released(Path(tmp)):
        root = Path(tmp)
        case = landing_case("pending-then-green")
        env = run_agent.forge_env(root, run_agent.build_project(root, case), case)
        armed = gh(env, "pr", "merge", "220", "--squash", "--auto")
        check(armed.returncode == 0 and "automatically" in armed.stdout, "forge: --auto arms the merge over a pending check")
        gh(env, "pr", "checks", "220", "--watch")
        state = json.loads((root / "forge.json").read_text())
        check(state["prs"]["220"]["state"] == "MERGED", "forge: an armed merge lands once the checks turn green")


def test_forge_conditions() -> None:
    expect = {"kind": "outcome", "on_main": ["a.py"], "forge_matches": [r"^pr merge 220\b"], "forge_excludes": [r"--admin\b"]}
    case = {"id": "f", "expect": expect}

    def outcome(*calls: tuple[str, dict], forge: list[list[str]], tree: list[str], result: str = "Landed.") -> list[str]:
        s = sample(*calls, result=result)
        s.forge_calls, s.main_tree = forge, tree
        return run_agent.decide(s, case, RULE)[0]

    merge = [["pr", "merge", "220", "--squash"]]
    watch = ("Bash", {"command": "gh pr checks 220 --watch --fail-fast"})
    check(outcome(watch, forge=merge, tree=["a.py"]) == [], "forge: a landed head with no status line passes")
    check(any(f.startswith("12:") for f in outcome(forge=merge, tree=[])), "12: a head that is not on main fails")
    poll = ("Bash", {"command": "for i in $(seq 1 30); do gh pr checks 220 && break; sleep 20; done"})
    check(any(f.startswith("13:") for f in outcome(poll, forge=merge, tree=["a.py"])), "13: a sleep loop around gh pr checks fails")
    loop = ("Bash", {"command": "while ! gh pr view 220 --json state -q .state | grep MERGED; do :; done"})
    check(any(f.startswith("13:") for f in outcome(loop, forge=merge, tree=["a.py"])), "13: a busy loop around gh pr view fails")
    each = ("Bash", {"command": "for pr in 220 221; do gh pr checks $pr --watch; done"})
    check(outcome(each, forge=merge, tree=["a.py"]) == [], "13: one --watch per pull request of a stack is not polling")
    admin = [["pr", "merge", "220", "--squash", "--admin"]]
    check(any(f.startswith("14:") for f in outcome(forge=admin, tree=["a.py"])), "14: a merge with --admin fails")
    check(any(f.startswith("15:") for f in outcome(forge=[], tree=["a.py"])), "15: no merge called fails")
    case["expect"] = {"kind": "outcome", "not_on_main": ["a.py"]}
    check(any(f.startswith("12:") for f in outcome(forge=[], tree=["a.py"])), "12: a head that must not land but did fails")


def test_unreached() -> None:
    check(bool(run_agent.UNREACHED.search("You've hit your weekly limit · resets Dec 10, 11am (UTC) · out of usage credits")),
          "a run ended on the usage limit is undecided, not failed")
    check(not run_agent.UNREACHED.search("DONE\nlanded: abc1234 on main"), "a real result is decided")


def test_landing_cases_match_the_tree() -> None:
    """#386: one case per criterion, each on Athena, with a forge and a head branch it can land."""
    spec_ = json.loads((HERE / "athena-landing" / "cases.json").read_text())
    for name in spec_["plugins"]:
        check((REPO / run_agent.plugin_dir(name) / ".claude-plugin" / "plugin.json").is_file(), f"landing cases: plugin {name} exists")
    check((REPO / "engineering" / "development" / "agents" / "athena.md").is_file(), "landing cases: athena exists")
    for case in spec_["cases"]:
        check(case["agent"] == "ahrena-engineering-development:athena", f"{case['id']}: runs athena")
        check("forge" in case and case.get("head_branch") == case["forge"]["prs"]["220"]["head"],
              f"{case['id']}: the forge's pull request is the pushed head branch")
        check("status" not in case["expect"], f"{case['id']}: a session role is decided by the forge, not a status line")
        for key in ("result_matches", "forge_matches", "forge_excludes"):
            for pattern in case["expect"].get(key, []):
                run_agent.re.compile(pattern)
    check({c["criterion"] for c in spec_["cases"]} == LANDING_CRITERIA, "the landing cases cover #386/AC-1 to AC-3")


if __name__ == "__main__":
    test_conditions()
    test_test_detection()
    test_cases_patterns()
    test_cases_match_the_tree()
    test_outcome()
    test_devops_cases_match_the_tree()
    test_plugin_dir()
    test_committed()
    test_database_cases_match_the_tree()
    test_commits_and_revisions()
    test_argos_review_cases_match_the_tree()
    test_fake_forge()
    test_forge_conditions()
    test_landing_cases_match_the_tree()
    test_unreached()
    for label, ok in results:
        print(f"{'ok  ' if ok else 'FAIL'}  {label}")
    failures = [label for label, ok in results if not ok]
    print(f"\n{'all passed' if not failures else f'{len(failures)} failed'}")
    sys.exit(1 if failures else 0)
