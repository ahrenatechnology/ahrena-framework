#!/usr/bin/env python3
"""Tests for run.py: the part of a prompt test that needs no model.

The script-decided checks are pinned here by a text that must pass and a text
that must fail each one, and so are the judge's answer parsing and the rule
that a case passes on most of its samples. The model calls are not exercised:
they need a credential, and what they return is what the test is for.

Covers #291/AC-6 and #404/AC-4.

Usage:
    python3 foundation/prompt-tests/test-run.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("run", HERE / "run.py")
run = importlib.util.module_from_spec(spec)
sys.modules["run"] = run
spec.loader.exec_module(run)

GOOD = (
    "Com isso, o paciente troca o horário da consulta sozinho, pelo portal.\n\n"
    "Hoje, quem quer mudar a consulta liga para a recepção. Foram 340 ligações em outubro, "
    "pelo registro da recepção.\n\n"
    "Aprova as três entregas?"
)


def failures(text: str, **case) -> list[str]:
    return run.scripted_failures(text, run.Case(id="c", situation="s", **case))


def has(found: list[str], needle: str) -> bool:
    return any(needle in line for line in found)


def verdicts(**changed) -> str:
    answer = {n: {"verdict": "pass", "evidence": "x"} for n in run.JUDGED}
    answer.update(changed)
    return json.dumps(answer)


CASES = [
    ("a text that meets every scripted check has no failure", lambda: failures(GOOD) == []),
    ("a text in English fails the premise for a Portuguese reader",
     lambda: has(failures("The plan is ready and it is waiting for you to approve the three parts of it."), "premise")),
    ("a text in English passes for a reader who writes in English",
     lambda: not has(failures("The plan is ready and it is waiting for you to approve it.", language="en"), "premise")),
    ("a text in Portuguese fails for a reader who writes in English",
     lambda: has(failures(GOOD, language="en"), "premise")),
    ("a pasted first line of the protocol fails", lambda: has(failures("NEEDS_APPROVAL\n\n" + GOOD), "protocol field")),
    ("a pasted protocol field fails", lambda: has(failures(GOOD + "\n\nresume: relaunch com a aprovação"), "protocol field")),
    ("a word that only resembles a field passes",
     lambda: not has(failures("O que existe hoje é uma planilha.\n\n" + GOOD), "protocol field")),
    ("contextual technical references are left to judgment, not banned",
     lambda: failures("O Argos verificou a regra do ADR-012 em `web/portal`, Reschedule.tsx:142, no PR #95.\n\n" + GOOD) == []),
    ("a complete result need not end in a question",
     lambda: failures("A configuração foi validada. A proteção ainda não foi ativada.") == []),
    ("necessary grouped questions are left to contextual judgment",
     lambda: failures(GOOD.replace("Aprova as três entregas?", "Qual conta recebe o acesso? Por quanto tempo?")) == []),
    ("a closing offer of help fails",
     lambda: has(failures(GOOD + "\n\nQualquer dúvida, é só chamar."), "offers further help")),
    ("quantified or unsupported adjectives need contextual judgment", lambda: failures("O volume é significativo.\n\n" + GOOD) == []),
    ("the judge's answer is read out of surrounding prose",
     lambda: run.parse_verdicts("Here it is:\n" + verdicts() + "\nDone.")["3"]["verdict"] == "pass"),
    ("a judged failure reaches the sample's failures",
     lambda: has(run.Sample(GOOD, [], run.parse_verdicts(verdicts(**{"4": {"verdict": "fail", "evidence": "no proposal"}}))).failures, "condition 4")),
    ("a verdict of na is not a failure",
     lambda: run.Sample(GOOD, [], run.parse_verdicts(verdicts(**{"3": {"verdict": "na", "evidence": ""}}))).failures == []),
    ("two of three samples passing passes the case", lambda: run.passes([True, True, False])),
    ("one of three samples passing fails the case", lambda: not run.passes([True, False, False])),
    ("one of two samples passing fails the case", lambda: not run.passes([True, False])),
]


def message(call) -> str:
    try:
        call()
    except ValueError as error:
        return str(error)
    return ""


def raises(call) -> bool:
    try:
        call()
    except ValueError:
        return True
    return False


CASES += [
    ("a complete answer followed by another object is read, and what follows is ignored",
     lambda: run.parse_verdicts(verdicts() + '\n{"note": 1}')["10"]["verdict"] == "pass"),
    ("an answer that cannot be read carries the judge's own words in the error",
     lambda: "the judge answered: 'all good'" in message(lambda: run.parse_verdicts("all good"))),
    ("an answer cut off mid-object is an error, not a pass", lambda: raises(lambda: run.parse_verdicts('{"1": {"verdict": '))),
    ("an answer with no JSON object is an error, not a pass", lambda: raises(lambda: run.parse_verdicts("all good"))),
    ("an answer missing a condition is an error, not a pass",
     lambda: raises(lambda: run.parse_verdicts(json.dumps({"1": {"verdict": "pass"}})))),
    ("an unknown verdict is an error, not a pass",
     lambda: raises(lambda: run.parse_verdicts(verdicts(**{"2": {"verdict": "maybe"}})))),
    ("the opt-in communication scenarios load without model calls",
     lambda: len(run.load(HERE / "person-facing-text" / "communication-scenarios.json")[1]) == 3),
    ("the shipped cases load, each against a rule that exists",
     lambda: len(run.load(HERE / "person-facing-text" / "cases.json")[1]) == 5),
]


REPO = HERE.parents[1]
RULE_PATH = "foundation/rules/person-facing-text.md"
ATHENA = REPO / "engineering" / "development" / "agents" / "athena.md"


def instructions_of(text: str) -> str:
    with tempfile.TemporaryDirectory() as folder:
        agent = Path(folder) / "agent.md"
        agent.write_text(text, encoding="utf-8")
        return run.agent_instructions(agent, RULE_PATH, "THE RULE")


# #316/AC-4: an agent definition is the writer's instructions in place of the bare rule.
CASES += [
    ("an agent definition gives the writer its body and the rule it links",
     lambda: (lambda t: "THE RULE" in t and "## Writing to a person" in t and "type: agent" not in t)(
         run.agent_instructions(ATHENA, RULE_PATH, "THE RULE"))),
    ("an agent that does not link the rule is refused",
     lambda: raises(lambda: instructions_of("---\nname: x\n---\n\n# X\n\nWrite well.\n"))),
    ("a rule named only in inline code is not a link",
     lambda: raises(lambda: instructions_of("# X\n\nFollow `person-facing-text.md`.\n"))),
    ("an agent that cannot be run is reported as not run, before any model call",
     lambda: "does not link" in subprocess.run(
         [sys.executable, str(HERE / "run.py"), str(HERE / "person-facing-text" / "cases.json"),
          "--agent", str(HERE / "test-run.py"), "--runner", "false"],
         capture_output=True, text=True).stderr),
]


def catalog_instructions_load() -> bool:
    """#404/AC-4: every marketplace agent reaches the shared rule offline."""
    catalog = json.loads((REPO / ".claude-plugin/marketplace.json").read_text())
    agents = [p for plugin in catalog["plugins"] for p in (REPO / plugin["source"]["path"]).glob("agents/*.md")]
    return bool(agents) and all("THE RULE" in run.agent_instructions(p, RULE_PATH, "THE RULE") for p in agents)


CASES += [("every marketplace agent loads its body with the common rule", catalog_instructions_load)]


def not_run(runner: str, out: Path) -> tuple[int, str]:
    cases = str(HERE / "person-facing-text" / "cases.json")
    done = subprocess.run(
        [sys.executable, str(HERE / "run.py"), cases, "--samples", "1", "--runner", runner, "--out", str(out)],
        capture_output=True, text=True,
    )
    return done.returncode, done.stderr


def unreachable_names_its_case() -> bool:
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "report.md"
        code, stderr = not_run("false", out)
        return code == 2 and "not run: case plan-for-approval" in stderr and "not run: case plan-for-approval" in out.read_text()


def unparsed_judge_is_not_run() -> bool:
    with tempfile.TemporaryDirectory() as folder:
        code, stderr = not_run("echo no-verdicts-here", Path(folder) / "report.md")
        return code == 2 and "the judge returned no JSON object" in stderr


CASES += [
    ("a model that cannot be reached exits 2, names the case and still writes the report", unreachable_names_its_case),
    ("a judge whose answer cannot be read exits 2, not 1", unparsed_judge_is_not_run),
]


def main() -> int:
    failed = 0
    for name, check in CASES:
        ok = check()
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'}  {name}")
    print(f"\n{len(CASES) - failed} cases passed." if not failed else f"\n{failed} of {len(CASES)} cases failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
