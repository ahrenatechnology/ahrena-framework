#!/usr/bin/env python3
import re
import shutil
import tempfile
import unittest
from pathlib import Path

CRITERION = "#527/AC-2"
REPO = Path(__file__).resolve().parents[3]
RULE = Path("engineering/fundamentals/rules/executor-pace.md")
FRONTMATTER_REF = "ahrena-engineering-fundamentals:rules/executor-pace.md"
EXECUTORS = {
    "apollo": "engineering/backend/agents/apollo.md",
    "iris": "engineering/frontend/agents/iris.md",
    "daedalus": "engineering/frontend/agents/daedalus.md",
    "chronos": "engineering/database/agents/chronos.md",
    "clio": "engineering/data/agents/clio.md",
    "mnemosyne": "engineering/data/agents/mnemosyne.md",
    "helios": "engineering/devops/agents/helios.md",
}
HABITS = {
    "batched reads": r"Independent reads go in one shell command",
    "background tests into a log": r"test run goes to the background.*?output written to a log file",
    "focused tests, full suite in CI": r"only the tests the plan touches.*?The full suite is CI's",
    "BLOCKED within about one minute": r"`BLOCKED` within about one minute",
    "short messages": r"\*\*Short messages\.\*\*",
}
LINK = re.compile(r"\]\(([^)\s]*executor-pace\.md)\)")


def agent_problems(root: Path) -> list[str]:
    problems = []
    for name, relative in EXECUTORS.items():
        path = root / relative
        if not path.is_file():
            problems.append(f"{relative}: agent file missing")
            continue
        text = path.read_text(encoding="utf-8")
        if FRONTMATTER_REF not in text:
            problems.append(f"{relative}: '{FRONTMATTER_REF}' not in references")
        targets = [(path.parent / link).resolve() for link in LINK.findall(text)]
        if (root / RULE).resolve() not in targets:
            problems.append(f"{relative}: no link resolving to {RULE}")
    return problems


def rule_problems(root: Path) -> list[str]:
    path = root / RULE
    if not path.is_file():
        return [f"{RULE}: rule file missing"]
    text = path.read_text(encoding="utf-8")
    return [f"{RULE}: habit '{habit}' not stated" for habit, pattern in HABITS.items()
            if not re.search(pattern, text, re.DOTALL)]


class ExecutorPace(unittest.TestCase):
    def test_every_executor_points_to_the_rule(self) -> None:
        self.assertEqual(agent_problems(REPO), [], CRITERION)

    def test_the_rule_states_the_five_habits(self) -> None:
        self.assertEqual(rule_problems(REPO), [], CRITERION)


class Detectors(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for relative in [*EXECUTORS.values(), str(RULE)]:
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / relative, target)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def edit(self, relative: str, old: str, new: str) -> None:
        path = self.root / relative
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def test_a_copy_of_the_tree_passes(self) -> None:
        self.assertEqual(agent_problems(self.root) + rule_problems(self.root), [])

    def test_an_agent_without_the_link_fails(self) -> None:
        self.edit(EXECUTORS["clio"], "(../../fundamentals/rules/executor-pace.md)", "(executor-pace.md)")
        self.assertEqual(agent_problems(self.root),
                         [f"{EXECUTORS['clio']}: no link resolving to {RULE}"])

    def test_an_agent_without_the_reference_fails(self) -> None:
        self.edit(EXECUTORS["helios"], FRONTMATTER_REF, "ahrena-engineering-fundamentals:rules/other.md")
        self.assertEqual(agent_problems(self.root),
                         [f"{EXECUTORS['helios']}: '{FRONTMATTER_REF}' not in references"])

    def test_a_rule_missing_a_habit_fails(self) -> None:
        self.edit(str(RULE), "**Short messages.**", "**Messages.**")
        self.assertEqual(rule_problems(self.root), [f"{RULE}: habit 'short messages' not stated"])


if __name__ == "__main__":
    unittest.main()
