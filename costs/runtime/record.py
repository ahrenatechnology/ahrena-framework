#!/usr/bin/env python3
"""The Claude Code hook that records what a session cost, and publishes it when it can.

Claude Code runs this on `Stop`, at the end of each turn, and on `SessionEnd`. It receives the
hook input on stdin as JSON and uses three of its fields: `session_id`, `transcript_path` and
`cwd`. It reads that session's transcript and the transcripts of its sub-agents, and replaces
the session's record in the ledger. Running it again over the same transcript writes the same
record, so firing on every turn and again at the end converges.

Then, best-effort, it publishes, at a bounded rate. At `Stop`, a branch the session spent
tokens on since the last record is published only when `gh` was last called for it more than
the publish interval ago (15 minutes unless configured), whatever that call came to, a rate-limited one included; at
`SessionEnd`, every branch of the session is published whatever the interval. Publishing
needs `gh` installed and authenticated and a branch with an open pull request whose branch is in the
repository itself (one from a fork is not found), and then every
pass the ledger holds for that branch is merged into the pull request's cost comment. A
branch skipped, inside the interval or during a rate-limit cool-down, is stored as pending,
and any later run that may publish publishes the pending branches along with its own, so no
recorded pass is lost. When `gh` fails because a quota is spent, the hook writes one line to
`errors.log`, stores a cool-down in the ledger and calls GitHub no more, nor logs, until it
ends; any other failure is logged at most once per interval per branch.

It never hurts the session it runs in. The hook process hands the work to a detached worker
and exits at once, because `SessionEnd` gives a hook 1.5 seconds. Every error, in either
process, is caught and written to `errors.log` beside the ledger, and the exit code is 0.

By hand, over one transcript, into a ledger of your choosing and without publishing:

    python3 costs/runtime/record.py --foreground --no-publish \
        --home /tmp/ledger --transcript ~/.claude/projects/<project>/<session>.jsonl

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import comment  # noqa: E402
import ledger  # noqa: E402
import money  # noqa: E402
import usage  # noqa: E402

TRUNK_LIKE = ledger.TRUNKS | {ledger.DETACHED}


def arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Record one Claude Code session in the cost ledger.")
    parser.add_argument("--foreground", action="store_true", help="do the work in this process instead of a detached worker")
    parser.add_argument("--no-publish", action="store_true", help="record only; do not touch any pull request")
    parser.add_argument("--home", help="the ledger directory (default: $AHRENA_COSTS_HOME or the state directory)")
    parser.add_argument("--transcript", help="a transcript to record, instead of the hook input on stdin")
    parser.add_argument("--session-id", help="the session id, when it is not the transcript's file name")
    return parser.parse_args(argv)


def hook_input(options: argparse.Namespace, stdin_text: str) -> dict:
    """The session to record: from the flags when a transcript is named, else from stdin."""
    if options.transcript:
        path = Path(options.transcript).expanduser()
        return {"transcript_path": str(path), "session_id": options.session_id or path.stem}
    loaded = json.loads(stdin_text) if stdin_text.strip() else {}
    return loaded if isinstance(loaded, dict) else {}


def record(root: Path, event: dict, config: ledger.Config) -> tuple[dict, dict | None]:
    """Read the session and replace its record; return the new record and the one it replaced."""
    transcript = Path(str(event.get("transcript_path") or "")).expanduser()
    session_id = str(event.get("session_id") or "")
    if not transcript.is_file():
        raise FileNotFoundError("the hook input names no readable transcript")
    table = money.load_prices()
    reading = usage.read_session(transcript, config.idle_seconds, table.tiers)
    previous = ledger.read_session_record(root, session_id)
    current = ledger.session_record(session_id, reading, config.idle_seconds, previous)
    ledger.write_session_record(root, current)
    return current, previous


def branch_tokens(record_: dict | None) -> dict[tuple[str, str], dict]:
    """Tokens by (repository, branch) of one session record, for the branches that can have a pull request."""
    out: dict[tuple[str, str], dict] = {}
    for segment in (record_ or {}).get("segments", []):
        repository, branch = segment.get("repository"), segment.get("branch")
        if repository and branch and branch not in TRUNK_LIKE:
            usage.merge_tokens(out.setdefault((repository, branch), {}), segment.get("tokens", {}))
    return out


def session_pass(record_: dict, key: tuple[str, str]) -> dict | None:
    """One session's pass on one branch: its segments there, summed."""
    parts = [s for s in record_.get("segments", []) if (s.get("repository"), s.get("branch")) == key]
    tokens: dict = {}
    for part in parts:
        usage.merge_tokens(tokens, part.get("tokens", {}))
    if not tokens:
        return None
    return {
        "id": f"session:{record_['session_id']}",
        "kind": "development",
        "runner": "local",
        "started_at": min((p["first_event_at"] for p in parts if p.get("first_event_at")), default=None),
        "ended_at": max((p["last_event_at"] for p in parts if p.get("last_event_at")), default=None),
        "active_seconds": round(sum(float(p.get("active_seconds") or 0) for p in parts), 3),
        "tokens": tokens,
        "output_lower_bound": any(p.get("unfinished_responses") for p in parts),
    }


def publish_changed(root: Path, keys: list[tuple[str, str]], config: ledger.Config, state: ledger.PublishState) -> None:
    """Publish every ledger pass of each branch that has an open pull request.

    The caller has claimed the branches, stamping each as attempted before the first call, and
    every call is stored as an attempt again when it ends, so the next one waits out the interval
    whatever came of it. A branch published, or with no open pull request, is no longer pending;
    one that failed stays pending. A failure other than a rate limit is logged unless the branch
    was attempted less than an interval ago. A rate-limit failure stores the cool-down and the
    attempt for the branch it was calling, is logged once, hands back the claim on the branches
    not yet called, leaves the branches not yet published pending and ends the run.
    """
    records = ledger.all_records(root)
    context = comment.Context(money.load_prices(), config.brl_per_usd)
    for index, key in enumerate(keys):
        try:
            pull_request = comment.open_pull_request(*key)
            if pull_request is None:
                ledger.record_attempt(root, key, time.time(), pending=False)
                continue
            passes = [p for p in (session_pass(r, key) for r in records) if p]
            context.branch = key[1]
            comment.publish(comment.Target(key[0], pull_request), passes, context)
            ledger.record_publish(root, key, time.time())
        except comment.RateLimitError as error:
            until = time.time() + error.cooldown_seconds
            ledger.record_rate_limit(root, until)
            ledger.record_attempt(root, key, time.time())
            ledger.release_claim(root, keys[index + 1:], state)
            ledger.mark_pending(root, keys[index:])
            ledger.log_error(root, f"publish paused until {ledger.iso(until)}: {error}")
            return
        except (comment.GhError, ValueError, KeyError) as error:
            now = time.time()
            if ledger.publish_due(state, key, now, config.publish_interval_seconds):
                ledger.log_error(root, f"publish skipped for {key[0]} {key[1]}: {error}")
            ledger.record_attempt(root, key, now)


def claim_publish(root: Path, changed: list[tuple[str, str]], config: ledger.Config, closing: bool) -> tuple[list[tuple[str, str]], ledger.PublishState]:
    """Decide, in one locked read-modify-write, which branches this run calls `gh` for, and stamp them.

    During a cool-down it claims nothing and leaves the changed branches pending. Otherwise it
    claims the changed branches that are past the interval (all of them at `SessionEnd`), and the
    pending branches of earlier runs that are past theirs, stamping each as attempted before any
    call is made, so a run that starts after this one sees them as attempted and skips them. The
    changed branches still inside the interval are left pending. Returns the claimed branches and
    the state as it was before the claim.
    """
    now, interval = time.time(), config.publish_interval_seconds
    claimed: list[tuple[str, str]] = []
    before: list[ledger.PublishState] = []

    def claim(state: ledger.PublishState) -> ledger.PublishState:
        before.append(state)
        if state.rate_limited_until > now:
            return replace(state, pending=state.pending | {ledger.publish_key(k) for k in changed})
        due = [key for key in changed if closing or ledger.publish_due(state, key, now, interval)]
        carried = [key for key in map(ledger.split_key, sorted(state.pending)) if key not in changed and ledger.publish_due(state, key, now, interval)]
        claimed.extend(due + carried)
        names = {ledger.publish_key(key) for key in claimed}
        waiting = {ledger.publish_key(key) for key in changed if key not in due}
        return replace(state, pending=state.pending | waiting | names, attempted=MappingProxyType({**state.attempted, **{n: now for n in names}}))

    ledger.replace_publish_state(root, claim)
    return claimed, before[0]


def publish_run(root: Path, changed: list[tuple[str, str]], config: ledger.Config, closing: bool) -> None:
    """Claim the branches this run may publish, then publish them."""
    keys, state = claim_publish(root, changed, config, closing)
    if keys:
        publish_changed(root, keys, config, state)


def work(options: argparse.Namespace, event: dict) -> None:
    root = Path(options.home).expanduser() if options.home else ledger.home()
    config = ledger.load_config(root)
    with ledger.session_lock(root, str(event.get("session_id") or "")):
        current, previous = record(root, event, config)
        before, after = branch_tokens(previous), branch_tokens(current)
        closing = event.get("hook_event_name") == "SessionEnd"
        changed = [key for key, tokens in after.items() if closing or before.get(key) != tokens]
        if config.publish and not options.no_publish and comment.gh_installed():
            publish_run(root, changed, config, closing)


def detach(argv: list[str], stdin_text: str) -> None:
    """Hand the same input to a worker that outlives this process."""
    worker = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--foreground", *argv],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, text=True,
    )
    if worker.stdin is not None:
        worker.stdin.write(stdin_text)
        worker.stdin.close()


def main(argv: list[str]) -> int:
    root = ledger.home()
    try:
        options = arguments(argv)
        root = Path(options.home).expanduser() if options.home else root
        stdin_text = "" if options.transcript or sys.stdin.isatty() else sys.stdin.read()
        if options.foreground:
            work(options, hook_input(options, stdin_text))
        else:
            detach(argv, stdin_text)
    # #373: the hook's contract is that it always exits 0; every error is logged to errors.log, never raised.
    except BaseException as error:  # noqa: BLE001
        if isinstance(error, SystemExit) and error.code in (0, None):
            return 0
        ledger.log_error(root, f"record: {type(error).__name__}: {error}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
