#!/usr/bin/env python3
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SKILL = "ahrena-engineering-quality:leaving-the-machine-in-order"
LANDING_SKILL = "engineering/quality/skills/landing-approved-changes/SKILL.md"
ATHENA = "engineering/development/agents/athena.md"
EXECUTORS = (
    "engineering/backend/agents/apollo.md",
    "engineering/frontend/agents/iris.md",
    "engineering/frontend/agents/daedalus.md",
    "engineering/database/agents/chronos.md",
    "engineering/data/agents/clio.md",
    "engineering/data/agents/mnemosyne.md",
    "engineering/devops/agents/helios.md",
    "engineering/quality/agents/erodos.md",
    "foundation/agents/claudionor.md",
)
MODEL_FREE_PROMPT_TESTS = (
    "foundation/prompt-tests/test-run.py",
    "foundation/prompt-tests/test-run-agent.py",
    "foundation/prompt-tests/test-run-directive.py",
)
STEP = re.compile(r"(\d+)\. ")
RETURN_DONE = "Return `DONE` with"
RECORD_CLAUSES = {
    "invoke the skill": f"invoke `{SKILL}` with the Skill tool",
    "record what it creates": "record each one right after creating it",
}
HANDBACK_CLAUSES = {
    "name the skill": f"`{SKILL}`",
    "run its clean and check": "run `clean` and then `check` on `<name>-run`",
    "hold DONE back on a leftover":
        "Unless `check` exits 0, or finds no record because this run created nothing to put there, "
        "return `BLOCKED` with its lines, never `DONE`",
}
STOP_CLAUSES = {
    "cover BLOCKED": "Before you return `BLOCKED`",
    "cover a cancelled run": "or when you are told to stop",
    "run clean on both records": "`clean` on `<name>-run` and on `<name>`",
    "run check": "then `check` on `<name>-run`",
    "keep unmerged commits": "What holds unmerged commits or uncommitted files stays",
    "say where what stays is": "where the thing is, and whether its commits are pushed",
}
ATHENA_STOP_CLAUSES = {
    "cover BLOCKED": "Before you stop as blocked",
    "cover cancelled work": "when the work is cancelled or a plan is dropped",
    "run clean on both records": "run `clean` on that plan's `<name>-run` and `<name>`",
    "run check": "then `check` on both",
    "keep unmerged commits": "What holds unmerged commits or uncommitted files stays",
    "say where what stays is": "say where each one is and whether its commits are pushed",
}
LANDING_SKILL_CLAUSES = {
    "invoke the skill": f"invoke `{SKILL}` with the Skill tool",
    "run its clean and check": "run its `clean` and then its `check`",
    "hold done back on a leftover": "While `check` names a leftover, the delivery is not done",
}


def section(text: str, heading: str) -> str:
    match = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return match.group(1) if match else ""


def missing(where: str, text: str, clauses: dict[str, str]) -> list[str]:
    return [f"{where} does not {clause}" for clause, words in clauses.items() if words not in text]


def step_with(procedure: str, words: str) -> tuple[str, str]:
    for line in procedure.splitlines():
        if (step := STEP.match(line)) and words in line:
            return step.group(1), line
    return "?", ""


def stop_step(text: str, clauses: dict[str, str]) -> list[str]:
    paragraphs = section(text, "When blocked").splitlines()
    stop = next((line for line in paragraphs if clauses["cover BLOCKED"] in line), "")
    return missing("the stop step", stop, clauses)


def executor_handback(text: str) -> list[str]:
    procedure = section(text, "Procedure")
    before_steps = re.split(r"^1\. ", procedure, maxsplit=1, flags=re.MULTILINE)[0]
    number, done = step_with(procedure, RETURN_DONE)
    return (missing("the procedure's opening", before_steps, RECORD_CLAUSES)
            + missing(f"done step {number}", done.split(RETURN_DONE)[0], HANDBACK_CLAUSES))


def athena_landing(text: str) -> list[str]:
    procedure = section(text, "Procedure")
    merge, merge_step = step_with(procedure, ". Merge. ")
    issue_done, issue_step = step_with(procedure, "return `DONE` with")
    landing, landing_step = step_with(procedure, ". Land each pull request ")
    round_done, round_step = step_with(procedure, "Report to the PM with `DONE`")
    return (
        missing(f"merge step {merge}", merge_step, {
            "invoke the skill": f"`{SKILL}` invoked with the Skill tool",
            "run its clean and check":
                "run `clean`, and after it `check`, on the `<name>` and `<name>-run`",
        })
        + missing(f"done step {issue_done}", issue_step.split("return `DONE` with")[0], {
            "hold done back on a leftover":
                f"`check` of step {merge} has to exit 0, or find no record because nothing was "
                "created: otherwise do not call it done",
        })
        + missing(f"landing step {landing}", landing_step, {
            "run the cleanup": f"run the cleanup of step {merge} on its plan's records",
            "hand back each check": "each `check` result",
        })
        + missing(f"done step {round_done}", round_step.split("Report to the PM with `DONE`")[0], {
            "hold DONE back on a leftover":
                f"While a `check` of step {landing} names a leftover or has not been reported, "
                "return `BLOCKED` with it, never `DONE`",
        }))


def handback_problems(root: Path) -> list[str]:
    checks = [(relative, executor_handback) for relative in EXECUTORS]
    checks += [
        (ATHENA, athena_landing),
        (LANDING_SKILL, lambda text: missing(
            "the cleanup step", section(text, r"\d+\. Leave the machine in order"),
            LANDING_SKILL_CLAUSES)),
    ]
    return [f"{relative}: {problem}" for relative, check in checks
            for problem in check((root / relative).read_text(encoding="utf-8"))]


def stop_problems(root: Path) -> list[str]:
    clauses = {relative: STOP_CLAUSES for relative in EXECUTORS} | {ATHENA: ATHENA_STOP_CLAUSES}
    return [f"{relative}: {problem}" for relative, expected in clauses.items()
            for problem in stop_step((root / relative).read_text(encoding="utf-8"), expected)]


class AgentsLeaveTheMachineInOrder(unittest.TestCase):
    def test_no_landing_or_handback_is_done_while_the_check_names_a_leftover(self) -> None:
        self.assertEqual(handback_problems(REPO), [], "#656/AC-1")

    def test_a_blocked_or_cancelled_run_cleans_and_says_what_stays(self) -> None:
        self.assertEqual(stop_problems(REPO), [], "#656/AC-2")

    def test_the_artifact_gate_and_the_model_free_prompt_tests_pass(self) -> None:
        for script in ("foundation/hooks/validate-artifacts.py", *MODEL_FREE_PROMPT_TESTS):
            with self.subTest(script=script):
                run = subprocess.run([sys.executable, "-B", script],
                                     cwd=REPO, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, f"#656/AC-3\n{run.stdout}{run.stderr}")


class Detector(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for relative in (*EXECUTORS, ATHENA, LANDING_SKILL):
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / relative, target)

    def edit(self, relative: str, old: str, new: str) -> None:
        path = self.root / relative
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def test_a_handback_that_drops_any_clause_fails(self) -> None:
        for relative in EXECUTORS:
            for clause, words in HANDBACK_CLAUSES.items():
                with self.subTest(agent=relative, clause=clause):
                    path = self.root / relative
                    original = path.read_text(encoding="utf-8")
                    _, done = step_with(section(original, "Procedure"), RETURN_DONE)
                    path.write_text(original.replace(done, done.replace(words, "")), encoding="utf-8")
                    found = handback_problems(self.root)
                    path.write_text(original, encoding="utf-8")
                    self.assertEqual(len(found), 1, found)
                    self.assertIn(f"does not {clause}", found[0])

    def test_a_stop_step_that_disappears_fails(self) -> None:
        for relative in (*EXECUTORS, ATHENA):
            with self.subTest(agent=relative):
                clauses = ATHENA_STOP_CLAUSES if relative == ATHENA else STOP_CLAUSES
                path = self.root / relative
                original = path.read_text(encoding="utf-8")
                kept = [line for line in original.splitlines(keepends=True)
                        if clauses["cover BLOCKED"] not in line]
                path.write_text("".join(kept), encoding="utf-8")
                found = stop_problems(self.root)
                path.write_text(original, encoding="utf-8")
                self.assertEqual(found, [f"{relative}: the stop step does not {clause}"
                                         for clause in clauses])

    def test_a_stop_step_without_the_check_fails(self) -> None:
        apollo = EXECUTORS[0]
        self.edit(apollo, f"a record, {STOP_CLAUSES['run check']}", "a record, then stop")
        self.assertEqual(stop_problems(self.root), [f"{apollo}: the stop step does not run check"])

    def test_an_executor_that_never_invokes_the_skill_fails(self) -> None:
        apollo = EXECUTORS[0]
        self.edit(apollo, RECORD_CLAUSES["invoke the skill"], "clean up")
        self.assertEqual(handback_problems(self.root), [
            f"{apollo}: the procedure's opening does not invoke the skill"])

    def test_athena_reporting_done_without_the_check_fails_in_each_mode(self) -> None:
        self.edit(ATHENA, "has to exit 0", "is worth reading")
        self.edit(ATHENA, "names a leftover or has not been reported", "is running")
        found = handback_problems(self.root)
        self.assertEqual(len(found), 2, found)
        self.assertTrue(all("on a leftover" in problem for problem in found), found)

    def test_athena_landing_without_the_skill_fails(self) -> None:
        self.edit(ATHENA, f"`{SKILL}` invoked with the Skill tool", "a cleanup")
        found = handback_problems(self.root)
        self.assertEqual(len(found), 1, found)
        self.assertIn("does not invoke the skill", found[0])

    def test_the_landing_skill_without_the_check_fails(self) -> None:
        self.edit(LANDING_SKILL, "run its `clean` and then its `check`", "run its `clean`")
        self.assertEqual(handback_problems(self.root), [
            f"{LANDING_SKILL}: the cleanup step does not run its clean and check"])


if __name__ == "__main__":
    unittest.main()
