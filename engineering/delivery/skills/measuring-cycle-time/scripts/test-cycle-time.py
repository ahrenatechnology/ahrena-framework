#!/usr/bin/env python3
"""Tests for cycle-time.py.

The fixtures are two pages of the forge's search answer (fixtures/search-page-1.json
and fixtures/search-page-2.json), synthetic and built by hand. Pull request 101
has two heads, a request-changes verdict on the first and an approval on the
second, and opened as a draft; 102 has no Argos verdict at all, only the check
`argos hook tests`, which is not a review; 103 was
converted to draft after it opened and got its verdict from an Argos check run
in CI. The forge reader is injected, so the suite needs no network. The
behaviour is pinned against the criteria of the plan:

    #518/AC-1  one merged pull request reports development, CI wait, Argos
               review, Argos rounds, approval to merge and total
    #518/AC-2  a pull request with no verdict reports review, rounds and
               approval to merge as absent, and is left out of their medians
    #518/AC-3  a repository's report gives the median and p90 of each phase
               and names each phase whose median exceeds its budget
    #660/AC-1  the criteria of #569 hold: only a check named exactly as
               Argos's review is a verdict, never one that starts like it

Usage:
    python3 engineering/delivery/skills/measuring-cycle-time/scripts/test-cycle-time.py
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
SKILL = HERE.parent / "SKILL.md"
PAGES = {
    None: json.loads((FIXTURES / "search-page-1.json").read_text(encoding="utf-8")),
    "cursor-1": json.loads((FIXTURES / "search-page-2.json").read_text(encoding="utf-8")),
}
TODAY = date(2026, 12, 31)

# The script's file name has a hyphen, so it is loaded by path, not imported.
SPEC = importlib.util.spec_from_file_location("cycle_time", HERE / "cycle-time.py")
assert SPEC is not None and SPEC.loader is not None
cycle_time = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cycle_time)
Json = dict[str, Any]


class FakeForge:
    """Answers each search page by its cursor and records every call."""

    def __init__(self) -> None:
        self.calls: list[Json] = []

    def __call__(self, query: str, variables: dict[str, str]) -> Json:
        self.calls.append({"query": query, "variables": dict(variables)})
        page: Json = PAGES[variables.get("cursor")]
        return page


def pull_request(number: int) -> Json:
    nodes = [node for page in PAGES.values() for node in page["data"]["search"]["nodes"]]
    found: Json = next(node for node in nodes if node["number"] == number)
    return found


def run_main(*args: str, forge: object = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cycle_time.main(list(args), run=forge or FakeForge(), today=TODAY)
    return code, out.getvalue(), err.getvalue()


class MeasuringOnePullRequest(unittest.TestCase):
    def test_two_heads_one_request_changes_one_approval(self) -> None:
        # #518/AC-1
        row = cycle_time.measure(pull_request(101))
        self.assertEqual(row["number"], 101)
        self.assertEqual(row["development"], 20.0, "first commit to ready for review")
        self.assertEqual(row["ci_wait"], 17.0, "10 minutes on the first head, 7 on the second")
        self.assertEqual(row["review"], 8.0, "5 minutes on the first head, 3 on the second")
        self.assertEqual(row["rounds"], 1)
        self.assertEqual(row["approval_to_merge"], 10.0)
        self.assertEqual(row["total"], 65.0)

    def test_a_draft_converted_after_opening_counts_from_opening(self) -> None:
        # #518/AC-1
        row = cycle_time.measure(pull_request(103))
        self.assertEqual(row["development"], 30.0)
        self.assertEqual(row["ci_wait"], 4.0, "the Argos check run is review, not CI")
        self.assertEqual(row["review"], 2.0)
        self.assertEqual(row["rounds"], 0)
        self.assertEqual(row["approval_to_merge"], 6.0)

    def test_no_verdict_is_absent_not_zero(self) -> None:
        # #518/AC-2
        row = cycle_time.measure(pull_request(102))
        self.assertIsNone(row["review"])
        self.assertIsNone(row["rounds"])
        self.assertIsNone(row["approval_to_merge"])
        self.assertEqual(row["ci_wait"], 12.0, "a check that never completed is left out")
        self.assertEqual(row["total"], 30.0)


def reviewed_by_check(name: str, conclusion: str) -> Json:
    """Pull request 103 with its Argos check run renamed and concluded as given."""
    pr = copy.deepcopy(pull_request(103))
    checks = pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"]
    argos = next(node for node in checks if node["name"] == "argos / argos")
    argos.update(name=name, conclusion=conclusion)
    return pr


class RecognisingTheArgosVerdict(unittest.TestCase):
    """#660/AC-1: one test or more per criterion of #569."""

    def assert_no_verdict(self, row: Json) -> None:
        for phase in ("review", "rounds", "approval_to_merge"):
            self.assertIsNone(row[phase], phase)

    def test_argos_hook_tests_is_ci_and_not_a_verdict(self) -> None:
        # #660/AC-1, #569/AC-1, #569/AC-4
        row = cycle_time.measure(pull_request(102))
        self.assert_no_verdict(row)
        self.assertEqual(row["ci_wait"], 12.0, "the hook tests end last, 2 minutes after the other check")

    def test_the_other_jobs_of_the_argos_workflow_are_ci(self) -> None:
        # #660/AC-1, #569/AC-1
        for name in ("argos / argos timing", "argos / verdict", "argos / merge"):
            with self.subTest(name=name):
                row = cycle_time.measure(reviewed_by_check(name, "SUCCESS"))
                self.assert_no_verdict(row)
                self.assertEqual(row["ci_wait"], 6.0)

    def test_the_argos_job_and_verdict_checks_count_as_review(self) -> None:
        # #660/AC-1, #569/AC-2, #569/AC-3
        for name in ("argos / argos", "argos/verdict"):
            for conclusion, rounds, to_merge in (("SUCCESS", 0, 6.0), ("FAILURE", 1, None)):
                with self.subTest(name=name, conclusion=conclusion):
                    row = cycle_time.measure(reviewed_by_check(name, conclusion))
                    self.assertEqual(row["ci_wait"], 4.0)
                    self.assertEqual(row["review"], 2.0)
                    self.assertEqual(row["rounds"], rounds)
                    self.assertEqual(row["approval_to_merge"], to_merge)

    def test_the_status_and_the_marker_each_count_alone(self) -> None:
        # #660/AC-1, #569/AC-3
        by_status = copy.deepcopy(pull_request(101))
        by_status["comments"]["nodes"] = []
        by_marker = copy.deepcopy(pull_request(101))
        for node in by_marker["commits"]["nodes"]:
            contexts = (node["commit"]["statusCheckRollup"] or {}).get("contexts", {"nodes": []})
            contexts["nodes"] = [one for one in contexts["nodes"] if one.get("context") != "argos/verdict"]
        for source, pr, review in (("status", by_status, 10.0), ("marker", by_marker, 8.0)):
            with self.subTest(source=source):
                row = cycle_time.measure(pr)
                self.assertEqual(row["review"], review)
                self.assertEqual(row["rounds"], 1)


class DocumentingTheVerdict(unittest.TestCase):
    def test_the_skill_states_the_exact_names(self) -> None:
        # #660/AC-1, #569/AC-5
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("a check run named exactly `argos / argos` or `argos/verdict`", text)
        self.assertNotIn("starts with `argos`", text)


class AggregatingARepository(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = [cycle_time.measure(pull_request(n)) for n in (101, 102, 103)]
        self.phases = cycle_time.aggregate(self.rows)

    def test_absent_phases_are_left_out_of_the_median(self) -> None:
        # #518/AC-2
        self.assertEqual(self.phases["review"]["n"], 2)
        self.assertEqual(self.phases["review"]["median"], 5.0, "a zero for 102 would make it 2.0")
        self.assertEqual(self.phases["approval_to_merge"]["median"], 8.0)
        self.assertEqual(self.phases["rounds"]["median"], 0.5)

    def test_median_and_p90_of_each_phase(self) -> None:
        # #518/AC-3
        expected = {
            "development": (20.0, 28.0),
            "ci_wait": (12.0, 16.0),
            "review": (5.0, 7.4),
            "approval_to_merge": (8.0, 9.6),
            "total": (65.0, 70.6),
        }
        for phase, (median, p90) in expected.items():
            self.assertAlmostEqual(self.phases[phase]["median"], median, places=6, msg=phase)
            self.assertAlmostEqual(self.phases[phase]["p90"], p90, places=6, msg=phase)

    def test_phases_whose_median_exceeds_the_budget_are_named(self) -> None:
        # #518/AC-3
        self.assertEqual(cycle_time.over_budget(self.phases), ["development", "ci_wait", "total"])
        self.assertFalse(self.phases["review"]["over"], "a median of 5 is at the budget, not over it")


class ReadingTheForge(unittest.TestCase):
    def test_every_page_is_read(self) -> None:
        forge = FakeForge()
        found = cycle_time.fetch_pull_requests("acme/shop", date(2026, 12, 1), forge)
        self.assertEqual([pr["number"] for pr in found], [101, 102, 103])
        self.assertEqual(forge.calls[1]["variables"]["cursor"], "cursor-1")
        self.assertIn("repo:acme/shop is:pr is:merged merged:>=2026-12-01", forge.calls[0]["variables"]["search"])

    def test_main_reports_a_forge_failure_without_its_text(self) -> None:
        def forge(_query: str, _variables: dict[str, str]) -> Json:
            raise cycle_time.ForgeError("the forge refused the query")

        code, out, err = run_main("acme/shop", forge=forge)
        self.assertEqual(code, 1)
        self.assertIn("acme/shop", err)
        self.assertEqual(out, "")


class TranslatingAForgeFailure(unittest.TestCase):
    def test_a_failed_call_does_not_pass_the_forge_text_on(self) -> None:
        def failing(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess([], 1, stdout="", stderr="HTTP 401 for token-in-the-detail")

        def erroring(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess([], 0, stdout='{"errors": [{"message": "secret-detail"}]}', stderr="")

        for execute, detail in ((failing, "token-in-the-detail"), (erroring, "secret-detail")):
            with self.assertRaises(cycle_time.ForgeError) as caught:
                cycle_time.gh_graphql("query {}", {}, execute=execute)
            self.assertNotIn(detail, str(caught.exception))


class WritingTheReport(unittest.TestCase):
    def test_markdown_and_json_carry_the_aggregate_and_each_pull_request(self) -> None:
        # #518/AC-3
        with tempfile.TemporaryDirectory() as tmp:
            md, js = Path(tmp) / "report.md", Path(tmp) / "report.json"
            code, _out, err = run_main("acme/shop", "--days", "30", "--markdown", str(md), "--json", str(js))
            self.assertEqual(code, 0, err)
            report = json.loads(js.read_text(encoding="utf-8"))
            text = md.read_text(encoding="utf-8")
        repo = report["repositories"][0]
        self.assertEqual(report["window"], {"days": 30, "since": "2026-12-01"})
        self.assertEqual(repo["pull_requests"], 3)
        self.assertEqual(repo["over_budget"], ["development", "ci_wait", "total"])
        self.assertIsNone(repo["per_pull_request"][1]["review"], "absent is null in JSON")
        self.assertIn("| total | 3 | 65.0 | 70.6 | 30 | over |", text)
        self.assertIn("Over budget: development, ci_wait, total", text)

    def test_markdown_goes_to_stdout_when_no_file_is_named(self) -> None:
        code, out, _err = run_main("acme/shop")
        self.assertEqual(code, 0)
        self.assertIn("## acme/shop", out)


if __name__ == "__main__":
    unittest.main()
