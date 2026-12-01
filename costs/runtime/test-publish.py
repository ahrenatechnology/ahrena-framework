#!/usr/bin/env python3
"""Tests of the cost comment: the merge by pass id, the rendered text, the hidden data, the
execution-file adapter, and both publishers end to end against a stub `gh`.

The renderer and the merge are pure functions and are tested as such. The publishers,
`publish.py` for CI and `record.py` for a developer's machine, run as subprocesses with the
stub first on PATH. No case touches the network.

The criteria of #157 (carried from barte-ai-services/barte-forge#37) these cases cover:
#157/AC-6 #157/AC-8 #157/AC-9 #157/AC-10
and of #161 (carried from barte-ai-services/barte-forge#41): #161/AC-1 to #161/AC-4
and of #372: #372/AC-1 to #372/AC-7

Run: python3 costs/runtime/test-publish.py
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


support = load("support", HERE / "test-support.py")
import comment  # noqa: E402
import ledger  # noqa: E402
import money  # noqa: E402
import record  # noqa: E402
import usage  # noqa: E402

REPO = "acme/widgets"
OTHER = "feat/38-other"
TABLE = money.PriceTable({"m": {"input": "4", "output": "20", "cache_write_5m": "5", "cache_write_1h": "8", "cache_read": "0.20"}}, {}, {})


def a_pass(identity: str, started: str = "2026-10-09T10:00:00Z", **over: object) -> dict:
    tokens = {"m": {"input": 1_000_000, "output": 100_000, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0}}
    return {"id": identity, "kind": "development", "runner": "local", "started_at": started, "ended_at": started,
            "active_seconds": 1800, "tokens": tokens, **over}


def body_of(passes: list[dict], **payload: object) -> str:
    return comment.render({"schema": 1, "passes": passes, "branch": None, "brl_per_usd": None, **payload}, REPO, TABLE)


class Merge(unittest.TestCase):
    """#157/AC-8: one row per pass, and the same pass published twice changes nothing."""

    def test_the_first_pass_creates_the_list(self) -> None:
        self.assertEqual([p["id"] for p in comment.merge_passes([], [a_pass("session:a")])], ["session:a"])

    def test_a_second_pass_is_added_in_time_order(self) -> None:
        merged = comment.merge_passes([a_pass("session:b", "2026-10-09T12:00:00Z")], [a_pass("ci:1:review", "2026-10-09T11:00:00Z")])
        self.assertEqual([p["id"] for p in merged], ["ci:1:review", "session:b"])

    def test_the_same_pass_replaces_itself(self) -> None:
        first = comment.merge_passes([], [a_pass("session:a", active_seconds=60)])
        again = comment.merge_passes(first, [a_pass("session:a", active_seconds=120)])
        self.assertEqual([(p["id"], p["active_seconds"]) for p in again], [("session:a", 120)])
        self.assertEqual(comment.merge_passes(again, [a_pass("session:a", active_seconds=120)]), again)

    def test_a_missing_or_malformed_block_is_rebuilt_not_fatal(self) -> None:
        broken = ("", "no block here", f"{comment.MARKER}\n{comment.DATA_OPEN}\n{{not json\n-->", f"{comment.DATA_OPEN}\n{{\"passes\": 7}}\n-->",
                  f"{comment.DATA_OPEN}\n{{\"passes\": [1, {{\"id\": 2}}, {{\"id\": \"x\"}}]}}\n-->")
        for body in broken:
            self.assertEqual(comment.parse_payload(body)["passes"], [], body)
        rebuilt = comment.merge_payload(comment.parse_payload(broken[2]), [a_pass("session:a")], comment.Context(TABLE))
        self.assertEqual([p["id"] for p in rebuilt["passes"]], ["session:a"])

    def test_the_hidden_block_round_trips_whatever_the_strings_hold(self) -> None:
        awkward = a_pass("session:a--b-->c", run="<x>--y")
        body = body_of([awkward], branch="feat/1-a--b")
        hidden = body[body.index(comment.DATA_OPEN):]
        self.assertEqual(hidden.count("-->"), 1)
        found = comment.parse_payload(body)
        self.assertEqual((found["passes"], found["branch"]), ([awkward], "feat/1-a--b"))


class Render(unittest.TestCase):
    """#157/AC-8, #161/AC-1 to #161/AC-4: one comment, a row per model, a total, and the gaps said plainly."""

    def test_a_row_per_model_and_a_total(self) -> None:
        """#161/AC-1, #161/AC-2."""
        other = {"n": {"input": 10, "output": 5, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0}}
        ci = a_pass("ci:99-1:review", "2026-10-09T11:00:00Z", kind="review", runner="ci", run="99-1")
        ci["tokens"] = {**ci["tokens"], **other}
        body = body_of([a_pass("session:abcdef123456"), ci])
        self.assertTrue(body.startswith(comment.MARKER))
        self.assertIn("**2 passes, 1h 00min de tempo ativo.**", body)
        self.assertIn("| Modelo | Entrada | Saída | Escrita de cache | Leitura de cache | Custo de tokens |", body)
        self.assertIn("| `m` | 2.000.000 | 200.000 | 0 | 0 | US$ 12,00 |", body)
        self.assertIn("| **Total** | 2.000.010 | 200.005 | 0 | 0 | **US$ 12,00 (parcial)** |", body)

    def test_the_passes_are_not_listed(self) -> None:
        """#161/AC-3."""
        ci = a_pass("ci:99-1:review", "2026-10-09T11:00:00Z", kind="review", runner="ci", run="99-1")
        visible = body_of([a_pass("session:abcdef123456"), ci]).split(comment.DATA_OPEN)[0]
        for gone in ("2026-10-09", "actions/runs", "sessão local", "revisão", "Quem rodou"):
            self.assertNotIn(gone, visible)
        self.assertEqual(len(comment.parse_payload(body_of([a_pass("session:abcdef123456"), ci]))["passes"]), 2)

    def test_rendering_is_deterministic(self) -> None:
        self.assertEqual(body_of([a_pass("session:a")]), body_of([a_pass("session:a")]))

    def test_a_pass_with_an_unpriced_model_shows_as_unpriced(self) -> None:
        mixed = a_pass("session:a")
        mixed["tokens"]["mystery-model"] = {"input": 500, "output": 0, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0}
        body = body_of([mixed])
        self.assertIn("US$ 6,00 (parcial)", body)
        self.assertIn("Sem preço na tabela para o modelo `mystery-model`: 500 tokens ficaram fora do custo.", body)

    def test_reais_only_with_an_exchange_rate(self) -> None:
        self.assertIn("Custo de tokens em reais: câmbio não configurado.", body_of([a_pass("session:a")]))
        self.assertIn("Custo de tokens em reais: **R$ 32,10**, com câmbio de 5,35 por dólar.", body_of([a_pass("session:a")], brl_per_usd=5.35))

    def test_a_publisher_without_a_rate_keeps_the_one_already_there(self) -> None:
        kept = comment.merge_payload({"passes": [], "brl_per_usd": 5.35, "branch": "feat/37-x"}, [], comment.Context(TABLE))
        self.assertEqual((kept["brl_per_usd"], kept["branch"]), (5.35, "feat/37-x"))

    def test_the_attribution_is_stated(self) -> None:
        self.assertIn("Atribuição: issue #37, pelo nome do branch `feat/37-cost`.", body_of([], branch="feat/37-cost"))
        self.assertIn("Sem issue atribuída: o branch `feat/review-agent` não carrega número de issue.", body_of([], branch="feat/review-agent"))

    def test_the_runner_s_own_cost_appears_only_when_it_differs(self) -> None:
        self.assertNotIn("Conferência", body_of([a_pass("ci:1:review", reported_cost_usd=6.004)]))
        self.assertIn("o passe `ci:1:review` informou US$ 9,50 por conta própria; pela tabela de preços, os mesmos tokens dão US$ 6,00.",
                      body_of([a_pass("ci:1:review", reported_cost_usd=9.5)]))

    def test_many_passes_stay_one_row_per_model_and_all_in_the_data(self) -> None:
        """#161/AC-1, #161/AC-3."""
        many = [a_pass(f"session:{n:03d}", f"2026-10-09T10:{n:02d}:00Z") for n in range(45)]
        body = body_of(many)
        self.assertIn("**45 passes, 22h 30min de tempo ativo.**", body)
        self.assertEqual(body.split(comment.DATA_OPEN)[0].count("| `m` |"), 1)
        self.assertEqual(len(comment.parse_payload(body)["passes"]), 45)

    def test_a_comment_over_the_limit_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            body_of([a_pass(f"session:{n}" + "x" * 300) for n in range(400)])


class Execution(unittest.TestCase):
    """#157/AC-9: the same record from the execution file claude-code-action leaves."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "claude-execution-output.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def assistant(self, identity: str, counts: dict, parent: str | None = None) -> dict:
        message = {"id": identity, "model": "m", "content": [{"type": "text", "text": support.SECRETS[1]}], "usage": support.usage_block(counts)}
        return {"type": "assistant", "session_id": "ci-session", "parent_tool_use_id": parent, "message": message}

    def write(self, *messages: dict) -> Path:
        self.path.write_text(json.dumps(list(messages), indent=2))
        return self.path

    def result(self, **over: object) -> dict:
        model_usage = {"m": {"inputTokens": 1000, "outputTokens": 900, "cacheReadInputTokens": 5000, "cacheCreationInputTokens": 300, "costUSD": 0.5}}
        return {"type": "result", "subtype": "success", "duration_ms": 90_000, "num_turns": 4, "total_cost_usd": 0.5,
                "result": support.SECRETS[1], "modelUsage": model_usage, **over}

    def test_the_result_message_is_the_source_and_covers_sub_agents(self) -> None:
        main = self.assistant("a", {"input": 400, "output": 1, "cache_write_1h": 200})
        sub = self.assistant("b", {"input": 100, "output": 1}, parent="toolu_1")
        run = usage.read_execution(self.write({"type": "system", "subtype": "init"}, main, main, sub, self.result()), {})
        self.assertEqual(run.tokens, {"m": {"input": 1000, "output": 900, "cache_write_5m": 100, "cache_write_1h": 200, "cache_read": 5000}})
        self.assertEqual((run.source, run.duration, run.turns, run.reported_cost), ("result.modelUsage", 90.0, 4, 0.5))

    def test_without_model_usage_the_messages_are_summed_once_each(self) -> None:
        main = self.assistant("a", {"input": 400, "output": 7})
        sub = self.assistant("b", {"input": 100, "output": 1}, parent="toolu_1")
        run = usage.read_execution(self.write(main, main, sub, {"type": "result", "duration_ms": 1000}), {})
        self.assertEqual((run.tokens["m"]["input"], run.tokens["m"]["output"], run.source), (500, 8, "assistant-messages"))

    def test_a_file_that_is_not_an_array_is_an_error(self) -> None:
        self.path.write_text("{}")
        with self.assertRaises(ValueError):
            usage.read_execution(self.path, {})


class Hooked(unittest.TestCase):
    """A sandbox with a stub forge, a working copy and the helpers that run both publishers."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.box = support.Sandbox(self.root)
        self.clone = self.box.clone("clone", f"git@github.com:{REPO}.git", "feat/37-cost")
        self.execution = self.root / "claude-execution-output.json"
        result = {"type": "result", "duration_ms": 60_000, "total_cost_usd": 0.004,
                  "modelUsage": {"claude-opus-5-5": {"inputTokens": 1000, "outputTokens": 0, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}}
        self.execution.write_text(json.dumps([{"type": "assistant", "message": {"id": "x", "content": [{"type": "text", "text": support.SECRETS[1]}]}}, result]))

    def tearDown(self) -> None:
        self.box.close()
        self.tmp.cleanup()

    def open_pull_request(self, branch: str = "feat/37-cost", number: int = 5) -> None:
        self.box.set_forge(pulls={REPO: {branch: [{"number": number, "state": "OPEN"}]}})

    def ci(self, run_id: str, *extra: str, kind: str = "review") -> "support.subprocess.CompletedProcess":
        return self.box.run("publish.py", "--execution-file", str(self.execution), "--repository", REPO, "--pull-request", "5",
                            "--kind", kind, "--run-id", run_id, *extra)

    def session(self, name: str, hour: str, branch: str = "feat/37-cost", *arguments: str) -> None:
        t = support.Transcript(cwd=str(self.clone), branch=branch).prompt(f"2026-10-09T{hour}:00:00.000Z")
        t.response(f"2026-10-09T{hour}:01:00.000Z", f"{name}-m", {"input": 1000})
        result = self.box.record(t.write(self.root / "projects" / f"{name}.jsonl"), name, *arguments)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def comments(self) -> list[dict]:
        return self.box.forge()["comments"]

    def passes(self) -> list[str]:
        return [p["id"] for p in comment.parse_payload(self.comments()[0]["body"])["passes"]]

    def age_attempt(self, seconds: float) -> None:
        """Make the last `gh` call of the branch `seconds` old, so the interval has passed."""
        ledger.record_attempt(self.box.home, (REPO, "feat/37-cost"), time.time() - seconds)

    def writes(self) -> int:
        return sum(1 for call in self.box.forge().get("calls", []) if "--method" in call)


class Publishers(Hooked):
    """#157/AC-8, #157/AC-9, #157/AC-10: both publishers, end to end, against a stub forge."""

    def test_ci_creates_the_comment_then_publishing_the_same_run_changes_nothing(self) -> None:
        first = self.ci("900-1")
        self.assertIn("cost comment created on acme/widgets#5 for pass ci:900-1:review", first.stdout)
        body = self.comments()[0]["body"]
        self.assertIn("| `claude-opus-5-5` | 1.000 |", body)
        again = self.ci("900-1")
        self.assertIn("cost comment unchanged", again.stdout)
        self.assertEqual((len(self.comments()), self.comments()[0]["body"], self.writes()), (1, body, 1))

    def test_ci_needs_no_ledger_and_adds_to_what_is_already_there(self) -> None:
        self.ci("900-1")
        self.ci("900-2")
        self.ci("901-1", kind="auto-fix")
        self.assertEqual(self.passes(), ["ci:900-1:review", "ci:900-2:review", "ci:901-1:auto-fix"])
        self.assertEqual(len(self.comments()), 1)
        self.assertFalse(self.box.home.exists())

    def test_ci_failure_is_a_warning_unless_strict(self) -> None:
        self.box.set_forge(fail=True)
        soft, hard = self.ci("900-1"), self.ci("900-1", "--strict")
        self.assertEqual((soft.returncode, hard.returncode), (0, 1))
        self.assertIn("::warning::cost not published", soft.stdout)

    def test_ci_dry_run_prints_the_pass_and_calls_nothing(self) -> None:
        printed = json.loads(self.ci("900-1", "--dry-run").stdout)
        self.assertEqual((printed["id"], printed["runner"], printed["active_seconds"]), ("ci:900-1:review", "ci", 60.0))
        self.assertNotIn("calls", self.box.forge())

    def test_the_hook_publishes_when_the_branch_has_an_open_pull_request(self) -> None:
        self.open_pull_request()
        self.session("s1", "10")
        self.assertEqual(self.passes(), ["session:s1"])
        self.assertIn("Atribuição: issue #37, pelo nome do branch `feat/37-cost`.", self.comments()[0]["body"])

    def test_firing_again_for_the_same_session_writes_nothing_more(self) -> None:
        self.open_pull_request()
        self.session("s1", "10")
        writes = self.writes()
        self.session("s1", "10")
        self.assertEqual((self.writes(), len(self.comments())), (writes, 1))

    def test_a_pull_request_opened_later_gets_the_passes_recorded_before_it(self) -> None:
        """#157/AC-10: offline, or before the pull request, it records; the next pass catches up."""
        self.session("early", "09")
        self.box.set_forge(fail=True)
        self.session("offline", "10")
        self.assertEqual(self.comments(), [])
        self.box.set_forge(fail=False)
        self.open_pull_request()
        self.age_attempt(2000)
        self.session("late", "11")
        self.assertEqual(self.passes(), ["session:early", "session:offline", "session:late"])

    def test_session_end_publishes_a_branch_whose_last_turn_could_not(self) -> None:
        self.open_pull_request()
        self.box.set_forge(fail=True)
        self.session("s1", "10")
        self.box.set_forge(fail=False)
        self.session("s1", "10")
        self.assertEqual(self.comments(), [])
        t = self.root / "projects" / "s1.jsonl"
        self.assertEqual(self.box.record(t, "s1", EVENT="SessionEnd").returncode, 0)
        self.assertEqual(self.passes(), ["session:s1"])
        writes = self.writes()
        self.box.record(t, "s1", EVENT="SessionEnd")
        self.assertEqual(self.writes(), writes)

    def test_local_and_ci_passes_share_the_one_comment(self) -> None:
        self.open_pull_request()
        self.ci("900-1")
        self.session("s1", "10")
        self.assertEqual((len(self.comments()), sorted(self.passes())), (1, ["ci:900-1:review", "session:s1"]))

    def test_nothing_is_published_without_an_open_pull_request_or_on_trunk(self) -> None:
        self.session("s1", "10")
        self.open_pull_request(branch="main")
        self.session("s2", "11", "main")
        self.assertEqual(self.comments(), [])

    def test_no_publish_and_the_configuration_switch_keep_the_forge_untouched(self) -> None:
        self.open_pull_request()
        self.session("s1", "10", "feat/37-cost", "--no-publish")
        self.box.env["AHRENA_COSTS_PUBLISH"] = "0"
        self.session("s2", "11")
        self.assertNotIn("calls", self.box.forge())

    def test_two_comments_left_by_a_race_converge_on_one(self) -> None:
        first, second = body_of([a_pass("session:a")]), body_of([a_pass("session:b", "2026-10-09T12:00:00Z")])
        self.box.set_forge(comments=[{"id": 1, "pr": 5, "body": first}, {"id": 2, "pr": 5, "body": second}, {"id": 3, "pr": 5, "body": "a person's comment"}])
        self.ci("900-1")
        self.assertEqual([c["id"] for c in self.comments()], [1, 3])
        self.assertEqual(sorted(self.passes()), ["ci:900-1:review", "session:a", "session:b"])

    def test_no_text_of_the_run_or_the_session_reaches_the_comment(self) -> None:
        """#157/AC-6, for the published record."""
        self.open_pull_request()
        self.ci("900-1")
        self.session("s1", "10")
        body = self.comments()[0]["body"]
        for secret in (*support.SECRETS, str(self.clone), "/home/"):
            self.assertNotIn(secret, body)
        allowed = {"id", "kind", "runner", "run", "started_at", "ended_at", "active_seconds", "tokens", "reported_cost_usd", "source", "output_lower_bound"}
        for entry in comment.parse_payload(body)["passes"]:
            self.assertLessEqual(set(entry), allowed)


BRANCH = "feat/37-cost"
RATE_LIMIT = "GraphQL: API rate limit already exceeded for user ID 1. (graphql)"


class RateLimit(unittest.TestCase):
    """#372/AC-5: a rate-limit failure of `gh` is told apart from any other."""

    def test_the_texts_gh_prints_past_the_quota_are_recognised(self) -> None:
        for text in (RATE_LIMIT, "gh: API rate limit exceeded for user ID 1. (HTTP 403)", "You have exceeded a secondary rate limit. (HTTP 403)",
                     "gh: too many requests (HTTP 429)"):
            self.assertTrue(comment.rate_limited(text), text)
        for text in ("gh: not authenticated", "gh: Not Found (HTTP 404)", "gh: Resource not accessible by integration (HTTP 403)", ""):
            self.assertFalse(comment.rate_limited(text), text)


class Bounded(Hooked):
    """#372: recording stays per turn, publishing is bounded by an interval and a cool-down."""

    def turn(self, responses: int, session: str = "s1", branch: str = BRANCH, **env: str) -> None:
        """The session's transcript after `responses` responses of 1000 input tokens each, recorded as a `Stop`."""
        t = support.Transcript(cwd=str(self.clone), branch=branch).prompt("2026-10-09T10:00:00.000Z")
        for n in range(responses):
            t.response(f"2026-10-09T10:0{n + 1}:00.000Z", f"{session}-m{n}", {"input": 1000})
        result = self.box.record(t.write(self.root / "projects" / f"{session}.jsonl"), session, **env)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def calls(self) -> list[list[str]]:
        return self.box.forge().get("calls", [])

    def recorded_input(self, session: str = "s1") -> int:
        return sum(m["input"] for s in self.box.session(session)["segments"] for m in s["tokens"].values())

    def errors(self) -> list[str]:
        log = self.box.home / "errors.log"
        return log.read_text().splitlines() if log.exists() else []

    def age_publish(self, seconds: float) -> None:
        ledger.record_publish(self.box.home, (REPO, BRANCH), time.time() - seconds)

    def age_everything(self, seconds: float) -> None:
        """Move every stored publish and attempt time back, leaving what is pending as it is."""
        def older(state: "ledger.PublishState") -> "ledger.PublishState":
            return ledger.replace(state, published={k: v - seconds for k, v in state.published.items()},
                                  attempted={k: v - seconds for k, v in state.attempted.items()})
        ledger.replace_publish_state(self.box.home, older)

    def two_pull_requests(self) -> None:
        self.box.set_forge(pulls={REPO: {BRANCH: [{"number": 5, "state": "OPEN"}], OTHER: [{"number": 6, "state": "OPEN"}]}})

    def comment_of(self, pull_request: int) -> str:
        return next(c["body"] for c in self.comments() if c["pr"] == pull_request)

    def pending(self) -> set[str]:
        return set(ledger.read_publish_state(self.box.home).pending)

    def test_a_turn_inside_the_interval_is_recorded_and_calls_gh_not_at_all(self) -> None:
        """#372/AC-1"""
        self.open_pull_request(BRANCH)
        self.turn(1)
        before = len(self.calls())
        self.turn(2)
        self.assertEqual(self.recorded_input(), 2000)
        self.assertEqual(len(self.calls()), before)

    def test_two_consecutive_stops_inside_the_interval_publish_once(self) -> None:
        """#372/AC-7: before the fix every turn published, so the second Stop wrote the comment again."""
        self.open_pull_request(BRANCH)
        self.turn(1)
        self.turn(2)
        self.assertEqual(self.writes(), 1)
        self.assertIn("| `claude-opus-5-5` | 1.000 |", self.comments()[0]["body"])

    def test_once_the_interval_has_passed_the_branch_is_published_and_the_time_stored(self) -> None:
        """#372/AC-2"""
        self.open_pull_request(BRANCH)
        self.turn(1)
        self.age_publish(2000)
        started = time.time()
        self.turn(2)
        self.assertEqual((self.writes(), len(self.comments())), (2, 1))
        self.assertIn("| `claude-opus-5-5` | 2.000 |", self.comments()[0]["body"])
        self.assertGreaterEqual(ledger.read_publish_state(self.box.home).published[f"{REPO}@{BRANCH}"], started)

    def test_the_interval_is_the_configured_one(self) -> None:
        """#372/AC-2, #372/AC-4"""
        self.open_pull_request(BRANCH)
        self.turn(1)
        self.age_publish(120)
        self.turn(2)
        self.assertEqual(self.writes(), 1)
        self.age_publish(120)
        self.turn(3, AHRENA_COSTS_PUBLISH_INTERVAL_SECONDS="60")
        self.assertEqual(self.writes(), 2)

    def test_session_end_publishes_inside_the_interval(self) -> None:
        """#372/AC-3"""
        self.open_pull_request(BRANCH)
        self.turn(1)
        self.turn(2, EVENT="SessionEnd")
        self.assertEqual(self.writes(), 2)
        self.assertIn("| `claude-opus-5-5` | 2.000 |", self.comments()[0]["body"])

    def test_after_a_rate_limit_nothing_calls_gh_and_nothing_is_logged_until_the_cool_down_ends(self) -> None:
        """#372/AC-5"""
        self.open_pull_request(BRANCH)
        self.box.set_forge(rate_limit=RATE_LIMIT)
        self.turn(1, "s1")
        self.assertEqual(len(self.errors()), 1)
        self.assertGreater(ledger.read_publish_state(self.box.home).rate_limited_until, time.time())
        self.box.set_forge(rate_limit="")
        before = len(self.calls())
        self.turn(1, "s2")
        self.turn(2, "s2", EVENT="SessionEnd")
        self.assertEqual((len(self.calls()), len(self.errors())), (before, 1))
        self.assertEqual(self.comments(), [])

    def test_after_the_cool_down_the_next_publish_carries_the_passes_it_skipped(self) -> None:
        """#372/AC-5"""
        self.open_pull_request(BRANCH)
        self.box.set_forge(rate_limit=RATE_LIMIT)
        self.turn(1, "s1")
        self.box.set_forge(rate_limit="")
        self.turn(1, "s2")
        ledger.record_rate_limit(self.box.home, time.time() - 1)
        self.age_attempt(2000)
        self.turn(1, "s3")
        self.assertEqual(self.passes(), ["session:s1", "session:s2", "session:s3"])

    def test_a_branch_pull_request_is_found_through_rest_not_graphql(self) -> None:
        """#372/AC-6"""
        self.open_pull_request(BRANCH)
        self.turn(1)
        issued = [call for call in self.calls() if call[0] in ("pr", "api")]
        self.assertNotIn(["pr", "list"], [call[:2] for call in issued])
        self.assertIn(["api", f"repos/{REPO}/pulls?head=acme:feat%2F37-cost&state=open"], issued)
        self.assertEqual(self.passes(), ["session:s1"])

    def test_a_branch_with_no_open_pull_request_waits_out_the_interval_before_the_next_gh_call(self) -> None:
        """#372/AC-1: the attempt starts the interval, not only the success."""
        self.turn(1)
        self.turn(2)
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(self.errors(), [])

    def test_a_failed_attempt_waits_out_the_interval_and_is_logged_once_per_interval(self) -> None:
        """#372/AC-1, #372/AC-5"""
        self.open_pull_request(BRANCH)
        self.box.set_forge(fail=True)
        self.turn(1)
        self.turn(2)
        self.assertEqual((len(self.calls()), len(self.errors())), (1, 1))
        self.turn(3, EVENT="SessionEnd")
        self.assertEqual((len(self.calls()), len(self.errors())), (2, 1))
        self.age_attempt(2000)
        self.turn(4)
        self.assertEqual((len(self.calls()), len(self.errors())), (3, 2))

    def test_a_branch_skipped_inside_a_cool_down_is_published_by_an_unrelated_session_after_it(self) -> None:
        """#372/AC-5: s1 ends inside a cool-down; s2, on another branch, publishes s1's latest total."""
        self.two_pull_requests()
        ledger.record_rate_limit(self.box.home, time.time() + 900)
        self.turn(1, "s1")
        self.turn(3, "s1", EVENT="SessionEnd")
        self.assertEqual((self.calls(), self.comments()), ([], []))
        self.assertEqual(self.pending(), {f"{REPO}@{BRANCH}"})
        ledger.record_rate_limit(self.box.home, time.time() - 1)
        self.turn(1, "s2", OTHER)
        self.assertIn("| `claude-opus-5-5` | 3.000 |", self.comment_of(5))
        self.assertIn("| `claude-opus-5-5` | 1.000 |", self.comment_of(6))
        self.assertEqual(self.pending(), set())

    def test_a_branch_skipped_inside_the_interval_with_new_tokens_is_published_by_a_later_run_though_its_session_never_ends(self) -> None:
        """#372/AC-2: a session that dies without SessionEnd is not lost."""
        self.two_pull_requests()
        self.turn(1, "s1")
        self.turn(2, "s1")
        self.assertEqual(self.pending(), {f"{REPO}@{BRANCH}"})
        self.assertIn("| `claude-opus-5-5` | 1.000 |", self.comment_of(5))
        self.age_everything(2000)
        self.turn(1, "s2", OTHER)
        self.assertIn("| `claude-opus-5-5` | 2.000 |", self.comment_of(5))
        self.assertEqual(self.pending(), set())

    def test_a_pending_branch_still_inside_its_interval_is_left_for_a_later_run(self) -> None:
        """#372/AC-2"""
        self.two_pull_requests()
        self.turn(1, "s1")
        self.turn(2, "s1")
        before = len(self.calls())
        self.turn(1, "s2", OTHER)
        pulls = [c for c in self.calls()[before:] if "pulls?" in c[1]]
        self.assertEqual([c[1] for c in pulls], [f"repos/{REPO}/pulls?head=acme:" + "feat%2F38-other&state=open"])
        self.assertEqual(self.pending(), {f"{REPO}@{BRANCH}"})

    def test_a_pending_branch_is_cleared_when_it_is_published(self) -> None:
        """#372/AC-2"""
        key = (REPO, BRANCH)
        ledger.mark_pending(self.box.home, [key])
        self.assertEqual(self.pending(), {f"{REPO}@{BRANCH}"})
        ledger.record_publish(self.box.home, key, 1000.0)
        self.assertEqual(self.pending(), set())

    def test_a_rate_limited_branch_is_not_called_again_when_the_cool_down_ends_inside_its_interval(self) -> None:
        """#372/AC-1, #372/AC-5: the call that hit the limit is an attempt, so a long interval outlasts the cool-down."""
        long_interval = {"AHRENA_COSTS_PUBLISH_INTERVAL_SECONDS": "3600"}
        self.open_pull_request(BRANCH)
        self.box.set_forge(rate_limit=RATE_LIMIT)
        self.turn(1, "s1", **long_interval)
        self.box.set_forge(rate_limit="")
        ledger.record_rate_limit(self.box.home, time.time() - 1)
        before = len(self.calls())
        self.turn(2, "s1", **long_interval)
        self.assertEqual(len(self.calls()), before)
        self.assertEqual(self.pending(), {f"{REPO}@{BRANCH}"})

    def test_a_branch_the_rate_limit_stopped_before_calling_is_not_charged_an_attempt(self) -> None:
        """#372/AC-5: only a branch `gh` was called for starts its interval."""
        self.two_pull_requests()
        ledger.mark_pending(self.box.home, [(REPO, OTHER)])
        self.box.set_forge(rate_limit=RATE_LIMIT)
        self.turn(1, "s1")
        self.assertEqual(len(self.calls()), 1)
        state = ledger.read_publish_state(self.box.home)
        self.assertEqual(set(state.attempted), {f"{REPO}@{BRANCH}"})
        self.assertEqual(self.pending(), {f"{REPO}@{BRANCH}", f"{REPO}@{OTHER}"})

    def test_a_branch_a_run_has_claimed_is_not_called_by_a_run_that_starts_after_the_claim(self) -> None:
        """#372/AC-1: two overlapping sessions do not both call `gh` for one branch."""
        self.open_pull_request(BRANCH)
        key = (REPO, BRANCH)
        keys, _ = record.claim_publish(self.box.home, [key], ledger.load_config(self.box.home), closing=False)
        self.assertEqual(keys, [key])
        self.assertIn(f"{REPO}@{BRANCH}", ledger.read_publish_state(self.box.home).attempted)
        self.turn(1, "s2")
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.pending(), {f"{REPO}@{BRANCH}"})

    def test_a_claim_made_inside_a_cool_down_takes_no_branch(self) -> None:
        """#372/AC-5: the cool-down is read in the same locked step that claims."""
        key = (REPO, BRANCH)
        ledger.record_rate_limit(self.box.home, time.time() + 900)
        keys, _ = record.claim_publish(self.box.home, [key], ledger.load_config(self.box.home), closing=True)
        self.assertEqual(keys, [])
        self.assertEqual(self.pending(), {f"{REPO}@{BRANCH}"})
        self.assertEqual(ledger.read_publish_state(self.box.home).attempted, {})


if __name__ == "__main__":
    unittest.main(verbosity=1)
