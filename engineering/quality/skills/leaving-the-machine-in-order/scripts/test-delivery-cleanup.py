#!/usr/bin/env python3
"""Tests for delivery-cleanup.py.

Every case builds its own machine in a temporary folder: a repository with a
bare repository as its remote, a home folder, a state folder for the records
and a stub container command and a stub forge command on PATH. Each stub is a
link into fixtures/, because a temporary folder may be mounted so that nothing
in it can run. The script runs as a subprocess on that machine, so the exit
status and the message are what is tested. No case reads or writes the real
state folder or asks the real forge, and every process a case starts is ended
before it returns.

The behaviour is pinned against the criteria of #652, #653, #657 and #654:

    #652/AC-1  record stores each of the seven kinds, per delivery, outside
               the repository, a process with what tells it from a later one
    #652/AC-2  check names each recorded thing still there and exits non-zero,
               and exits 0 when none is
    #652/AC-3  check says nothing of what the record does not list
    #652/AC-4  a worktree entry says who created it and names its outputs
    #652/AC-5  these tests run in the validate workflow
    #653/AC-1  after a landed delivery, clean leaves no worktree, branch or
               scratch folder for check to name
    #653/AC-2  a remote branch the forge deleted is confirmed gone and not
               deleted again; one still there is deleted
    #653/AC-3  uncommitted or unpushed work and commits not on trunk are kept,
               with the reason
    #653/AC-4  what the record does not list is untouched
    #653/AC-5  nothing goes before the merge is confirmed on trunk
    #653/AC-6  each of the three git deletions is in one named function
    #657/AC-1  a worktree with a file that was never committed is kept, the
               file unchanged, and nothing in the script is forced
    #657/AC-2  the recorded outputs, and only they, do not stop the removal
    #657/AC-3  a kept worktree lists its files with the four choices
    #657/AC-4  only a recorded worktree under the declared folder is removed;
               the host's and one that only looks stale are left and reported
    #657/AC-5  the removal runs from outside and clears only its own git entry
    #654/AC-1  clean ends processes and containers first and removes installs
               last, and check then names no process or container
    #654/AC-2  a process nobody recorded, or that reuses a recorded id, runs on
    #654/AC-3  what other work may share is kept, with the reason
    #654/AC-4  a delivery that did not land keeps its unmerged work, and clean
               says where each worktree and branch is

Usage:
    python3 engineering/quality/skills/leaving-the-machine-in-order/scripts/test-delivery-cleanup.py
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from unittest import mock

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "delivery-cleanup.py"
WORKFLOW = HERE.parents[4] / ".github" / "workflows" / "validate.yml"
DELIVERY = "652-sample"
KINDS = ["worktree", "local-branch", "remote-branch", "scratch", "install", "container", "process"]
CONTAINER = "c0ffee" + "0" * 58
OTHER_CONTAINER = "decade" + "0" * 58

STUBS = {name: HERE / "fixtures" / name for name in ("docker", "gh")}


class Machine:
    """One temporary machine and the commands a case runs on it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.cwd: Path | None = None
        self.repo = root / "repo"
        self.remote = root / "remote.git"
        self.bin = root / "bin"
        self.state = root / "state"
        self.record_file = self.state / f"{DELIVERY}.json"
        self.processes: list[subprocess.Popen] = []
        for folder in (self.repo, self.bin, root / "home"):
            folder.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "XDG_", "AHRENA_"))}
        self.env.update(
            HOME=str(root / "home"),
            PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            AHRENA_DELIVERY_HOME=str(self.state),
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
        )
        for role in ("AUTHOR", "COMMITTER"):
            self.env[f"GIT_{role}_NAME"] = "Sample"
            self.env[f"GIT_{role}_EMAIL"] = "sample@example.invalid"
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote))
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "start")
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "origin", "main")
        for name, stub in STUBS.items():
            (self.bin / name).symlink_to(stub)
            if not os.access(self.bin / name, os.X_OK):
                raise AssertionError(f"{stub} cannot run here, and the real {name} is not to be asked")
        (self.bin / "forge").write_text(str(self.remote), encoding="utf-8")
        set_containers(self, f"{CONTAINER} sample sample/app", f"{OTHER_CONTAINER} other other/app")

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.repo), *args], env=self.env, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def run(self, *args: object, **env: str) -> tuple[int, str]:
        command = [sys.executable, str(SCRIPT), *map(str, args)]
        done = subprocess.run(command, cwd=self.cwd or self.root, env={**self.env, **env}, capture_output=True, text=True, timeout=120)
        return done.returncode, done.stdout + done.stderr

    def record(self, *args: object) -> None:
        code, output = self.run("record", DELIVERY, *args)
        if code != 0:
            raise AssertionError(f"record {' '.join(map(str, args))} exited {code}: {output.strip()}")

    def check(self, **env: str) -> tuple[int, str]:
        return self.run("check", DELIVERY, **env)

    def clean(self, **env: str) -> tuple[int, str]:
        return self.run("clean", DELIVERY, **env)

    def worktree(self, name: str, folder: Path | None = None) -> Path:
        path = (folder or self.repo / ".claude" / "worktrees") / name
        self.git("worktree", "add", "-q", "-b", f"feat/{name}", str(path))
        return path

    def folder(self, name: str) -> Path:
        path = self.root / name
        path.mkdir()
        return path


def set_containers(m: Machine, *lines: str) -> None:
    """Make these the containers the stub knows, one 'id name image' a line."""
    (m.bin / "containers").write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def start_process(m: Machine) -> subprocess.Popen:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
    m.processes.append(child)
    return child


def program_of(pid: int) -> str:
    shown = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True)
    return Path(shown.stdout.strip()).name


def start_changing_process(m: Machine) -> subprocess.Popen:
    """A process that becomes another program, under its own pid, when told to."""
    code = "import os, sys; sys.stdin.readline(); os.execvp('sleep', ['sleep', '300'])"
    child = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, text=True)
    m.processes.append(child)
    return child


def change_program(child: subprocess.Popen) -> None:
    child.stdin.write("\n")
    child.stdin.close()
    for _ in range(200):
        if program_of(child.pid) == "sleep":
            return
        time.sleep(0.05)
    raise AssertionError(f"process {child.pid} did not become another program")


def script_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("delivery_cleanup", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def process_by(module: ModuleType, clock: str, pid: int) -> dict:
    """The entry of a process as the script writes it when it reads this clock."""
    started, command = module.STARTS[clock](pid)
    return {"kind": "process", "pid": pid, "command": command, "started": started, "clock": clock}


def entries_of(m: Machine) -> list[dict]:
    return json.loads(m.record_file.read_text(encoding="utf-8"))["entries"]


@contextlib.contextmanager
def machine() -> Iterator[Machine]:
    with tempfile.TemporaryDirectory() as tmp:
        built = Machine(Path(tmp).resolve())
        try:
            yield built
        finally:
            for child in built.processes:
                child.kill()
                child.wait()


def end_unreaped(child: subprocess.Popen) -> None:
    """End a process and leave it waiting for its parent, as a zombie."""
    child.kill()
    for _ in range(100):
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(child.pid)], capture_output=True, text=True)
        if state.stdout.strip().startswith("Z"):
            return
        time.sleep(0.05)
    raise AssertionError(f"process {child.pid} did not end")


def record_all(m: Machine) -> tuple[Path, Path, Path, subprocess.Popen]:
    """One thing of each kind, created and recorded."""
    tree = m.worktree("sample")
    m.git("push", "-q", "origin", "feat/sample")
    scratch, install, child = m.folder("scratch"), m.folder("installed-tool"), start_process(m)
    m.record("worktree", tree, "--created-by", "delivery", "--output", "node_modules")
    m.record("local-branch", "feat/sample", "--repository", m.repo)
    m.record("remote-branch", "feat/sample", "--repository", m.repo)
    m.record("scratch", scratch)
    m.record("install", install, "--remove-command", "tool uninstall 'a b'")
    m.record("container", "sample")
    m.record("process", child.pid)
    return tree, scratch, install, child


def expect(result: tuple[int, str], code: int, *says: str) -> list[str]:
    found = [] if result[0] == code else [f"exited {result[0]}, not {code}: {result[1].strip()}"]
    return found + [f"the report does not say '{text}': {result[1].strip()}" for text in says if text not in result[1]]


def case_records_seven_kinds() -> list[str]:
    with machine() as m:
        tree, scratch, install, child = record_all(m)
        by_kind = {entry["kind"]: entry for entry in entries_of(m)}
        found = [] if list(by_kind) == KINDS else [f"the record holds {list(by_kind)}"]
        git_dir, tip = str(m.repo / ".git"), m.git("rev-parse", "feat/sample")
        branch = {"repository": git_dir, "name": "feat/sample", "remote": "origin", "remote_url": str(m.remote), "tip": tip}
        wanted = {
            "worktree": {"path": str(tree), "repository": git_dir, "created_by": "delivery", "outputs": ["node_modules"]},
            "local-branch": branch,
            "remote-branch": branch,
            "scratch": {"path": str(scratch)},
            "install": {"path": str(install), "remove_command": ["tool", "uninstall", "a b"]},
            "container": {"id": CONTAINER, "name": "sample", "runtime": "docker"},
            "process": {"pid": child.pid},
        }
        for kind, fields in wanted.items():
            stored = {name: by_kind[kind].get(name) for name in fields}
            if stored != fields:
                found.append(f"{kind} stores {stored}, not {fields}")
        if not by_kind["process"].get("started"):
            found.append("the process entry carries no start identity")
        if m.record_file.stat().st_mode & 0o077:
            found.append("the record is readable by other users")
        return found


def case_records_stay_apart() -> list[str]:
    """Each delivery has its own record, and none lives in the repository.

    On a disk that ignores case, another spelling of the repository is the
    repository; on one that does not, it is another folder.
    """
    with machine() as m:
        m.record("scratch", m.folder("one"))
        code, output = m.run("record", "other-delivery", "scratch", m.folder("two"))
        found = expect((code, output), 0)
        if [Path(e["path"]).name for e in entries_of(m)] != ["one"]:
            found.append("a second delivery wrote into the first one's record")
        inside = m.run("record", DELIVERY, "local-branch", "main", "--repository", m.repo, AHRENA_DELIVERY_HOME=str(m.repo / "state"))
        found += expect(inside, 2, "inside")
        if (m.repo / "state").exists():
            found.append("the refused record still left a folder in the repository")
        respelled = m.root / "REPO"
        code = 2 if respelled.exists() else 0
        found += expect(m.run("record", DELIVERY, "local-branch", "main", "--repository", m.repo, AHRENA_DELIVERY_HOME=str(respelled / "state")), code)
        return found + expect(m.run("record", "../escape", "scratch", m.root / "one"), 2, "delivery")


def case_default_home() -> list[str]:
    """Without its own variable the record goes under the user's state folder."""
    with machine() as m:
        del m.env["AHRENA_DELIVERY_HOME"]
        scratch = m.folder("scratch")
        found = expect(m.run("record", DELIVERY, "scratch", scratch), 0)
        found += expect(m.run("record", DELIVERY, "scratch", scratch, XDG_STATE_HOME=str(m.root / "xdg")), 0)
        for base in (m.root / "home" / ".local" / "state", m.root / "xdg"):
            if not (base / "ahrena-deliveries" / f"{DELIVERY}.json").is_file():
                found.append(f"no record under {base.relative_to(m.root)}")
        return found


def case_check_names_each_leftover() -> list[str]:
    """Things go one by one; each check names exactly the ones that are left."""
    with machine() as m:
        tree, scratch, install, child = record_all(m)
        removals = {
            "worktree": lambda: m.git("worktree", "remove", "--force", str(tree)),
            "local-branch": lambda: m.git("branch", "-D", "feat/sample"),
            "remote-branch": lambda: m.git("push", "-q", "origin", "--delete", "feat/sample"),
            "scratch": scratch.rmdir,
            "install": install.rmdir,
            "container": lambda: set_containers(m, f"{OTHER_CONTAINER} other"),
            "process": lambda: (child.kill(), child.wait()),
        }
        names = {
            "worktree": str(tree),
            "local-branch": "feat/sample",
            "remote-branch": "origin/feat/sample",
            "scratch": str(scratch),
            "install": str(install),
            "container": "sample",
            "process": str(child.pid),
        }
        found, left = [], list(KINDS)
        for kind, remove in removals.items():
            code, output = m.check()
            lines = [line.split(": ", 1)[1] for line in output.splitlines() if line.startswith("left: ")]
            if code != 1 or [line.split()[0] for line in lines] != left:
                found.append(f"with {left} left, exited {code} and named {lines}")
            found += [f"{k} is not named {names[k]}" for k, line in zip(left, lines) if names[k] not in line]
            remove()
            left.remove(kind)
        return found + expect(m.check(), 0, "in order")


def case_stale_admin_entry() -> list[str]:
    """A worktree whose folder was deleted by hand still has its entry in git."""
    with machine() as m:
        tree = m.worktree("sample")
        m.record("worktree", tree, "--created-by", "delivery")
        shutil.rmtree(tree)
        return expect(m.check(), 1, "left: worktree", str(tree))


def case_record_unreadable() -> list[str]:
    with machine() as m:
        found = expect(m.check(), 2, "no record", DELIVERY)
        m.record("scratch", m.folder("scratch"))
        good = json.loads(m.record_file.read_text(encoding="utf-8"))
        entry = good["entries"][0]
        broken = {
            "not JSON": "{",
            "a list": "[]",
            "another schema": json.dumps({**good, "schema": 99}),
            "another delivery": json.dumps({**good, "delivery": "someone-else"}),
            "no entries": json.dumps({**good, "entries": None}),
            "an unknown kind": json.dumps({**good, "entries": [{**entry, "kind": "volume"}]}),
            "an entry without its path": json.dumps({**good, "entries": [{"kind": "scratch"}]}),
            "a process group for a pid": json.dumps({**good, "entries": [{"kind": "process", "pid": -1, "started": "x", "clock": "ps"}]}),
        }
        for name, text in broken.items():
            m.record_file.write_text(text, encoding="utf-8")
            code, output = m.check()
            if code != 2 or "in order" in output or "Traceback" in output:
                found.append(f"{name}: exited {code}: {output.strip()}")
            m.run("record", DELIVERY, "scratch", m.root / "scratch")
            if m.record_file.read_text(encoding="utf-8") != text:
                found.append(f"{name}: record wrote over a record it could not read")
        return found


def case_unknown_is_not_gone() -> list[str]:
    """What cannot be asked is reported as unknown, never as gone."""
    with machine() as m:
        m.git("branch", "feat/sample")
        m.git("push", "-q", "origin", "feat/sample")
        m.record("remote-branch", "feat/sample", "--repository", m.repo)
        m.remote.rename(m.root / "moved.git")
        found = expect(m.check(), 2, "unknown: remote-branch origin/feat/sample")
        m.git("init", "-q", "--bare", str(m.root / "empty.git"))
        m.git("remote", "set-url", "origin", str(m.root / "empty.git"))
        found += expect(m.check(), 2, "unknown: remote-branch origin/feat/sample")
        m.repo.rename(m.root / "moved")
        found += expect(m.check(), 2, "unknown: remote-branch origin/feat/sample")
    with machine() as m:
        m.git("branch", "feat/sample")
        m.record("local-branch", "feat/sample", "--repository", m.repo)
        m.repo.rename(m.root / "moved")
        found += expect(m.check(), 2, "unknown: local-branch feat/sample")
    with machine() as m:
        m.record("container", CONTAINER)
        found += expect(m.check(PATH=str(m.root / "home")), 2, "unknown: container sample")
        (m.bin / "down").touch()
        found += expect(m.check(), 2, "unknown: container sample", "cannot reach the daemon")
    return found


def case_unreadable_folder() -> list[str]:
    if os.geteuid() == 0:
        return []
    with machine() as m:
        parent = m.folder("closed")
        (parent / "scratch").mkdir()
        m.record("scratch", parent / "scratch")
        parent.chmod(0)
        try:
            return expect(m.check(), 2, "unknown: scratch")
        finally:
            parent.chmod(0o700)


def case_leftover_and_unknown() -> list[str]:
    with machine() as m:
        m.record("scratch", m.folder("scratch"))
        m.record("container", "sample")
        (m.bin / "down").touch()
        return expect(m.check(), 1, "left: scratch", "unknown: container")


def case_unlisted_is_silent() -> list[str]:
    """Another session's things sit beside the delivery's and are not named."""
    with machine() as m:
        m.record("scratch", m.folder("scratch"))
        (m.root / "scratch").rmdir()
        tree, child = m.worktree("neighbour"), start_process(m)
        m.git("push", "-q", "origin", "feat/neighbour")
        code, output = m.check()
        found = expect((code, output), 0)
        return found + [f"the report names {name}" for name in (str(tree), "neighbour", "other", str(child.pid)) if name in output]


def case_similar_names() -> list[str]:
    """A name the recorded one is a part of is a different branch."""
    with machine() as m:
        m.git("branch", "sample")
        m.git("push", "-q", "origin", "sample")
        m.record("local-branch", "sample", "--repository", m.repo)
        m.record("remote-branch", "sample", "--repository", m.repo)
        m.git("branch", "-D", "sample")
        m.git("push", "-q", "origin", "--delete", "sample")
        for name in ("sample/deeper", "feat/sample"):
            m.git("branch", name)
            m.git("push", "-q", "origin", name)
        return expect(m.check(), 0, "in order")


def case_reused_pid() -> list[str]:
    """A live process with a recorded id and another start is not the delivery's."""
    with machine() as m:
        m.record("process", start_process(m).pid)
        found = expect(m.check(), 1, "left: process")
        record = json.loads(m.record_file.read_text(encoding="utf-8"))
        record["entries"][0]["started"] = "an earlier start"
        m.record_file.write_text(json.dumps(record), encoding="utf-8")
        return found + expect(m.check(), 0, "in order")


def case_ended_unreaped() -> list[str]:
    """A process that ended and waits for its parent holds nothing any more."""
    with machine() as m:
        child = start_process(m)
        m.record("process", child.pid)
        end_unreaped(child)
        return expect(m.check(), 0, "in order")


def case_program_changed() -> list[str]:
    """A process that execs keeps its pid and its start, and is still the delivery's.

    Each clock this system has is asked: both on Linux, ps alone where there is
    no /proc.
    """
    module, found = script_module(), []
    for clock in module.CLOCKS if Path("/proc/self/stat").exists() else ("ps",):
        with machine() as m:
            child = start_changing_process(m)
            m.record("process", child.pid)
            record = json.loads(m.record_file.read_text(encoding="utf-8"))
            record["entries"] = [process_by(module, clock, child.pid)]
            m.record_file.write_text(json.dumps(record), encoding="utf-8")
            change_program(child)
            found += [f"by {clock}: {problem}" for problem in expect(m.check(), 1, f"left: process {child.pid}")]
    return found


def case_ps_identity() -> list[str]:
    """The identity read through ps, the one macOS uses, on either system."""
    module = script_module()
    with machine() as m:
        child = start_changing_process(m)
        entry = process_by(module, "ps", child.pid)
        change_program(child)
        zone = os.environ.get("TZ")
        os.environ["TZ"] = "Asia/Tokyo"
        try:
            elsewhere = process_by(module, "ps", child.pid)
            found = [] if module.process_left(entry) else ["in another time zone the process reads as gone"]
        finally:
            os.environ.pop("TZ")
            if zone is not None:
                os.environ["TZ"] = zone
        if elsewhere["started"] != entry["started"]:
            found.append(f"the start {entry['started']!r} became {elsewhere['started']!r} in another time zone")
        time.sleep(1.1)
        if module.process_left({**entry, "pid": start_process(m).pid}):
            found.append("a later process has the same identity")
        end_unreaped(child)
        if module.process_left(entry):
            found.append("an ended, unreaped process reads as running")
        child.wait()
        return found + (["an ended process reads as running"] if module.process_left(entry) else [])


def case_worktree_owner() -> list[str]:
    with machine() as m:
        ours, elsewhere = m.worktree("ours"), m.worktree("elsewhere", m.root)
        found = expect(m.run("record", DELIVERY, "worktree", ours), 2, "--created-by")
        refused = m.run("record", DELIVERY, "worktree", elsewhere, "--created-by", "delivery")
        found += expect(refused, 2, ".claude/worktrees")
        found += expect(m.run("record", DELIVERY, "worktree", m.repo, "--created-by", "host"), 2, "linked worktree")
        m.record("worktree", ours, "--created-by", "delivery")
        m.record("worktree", elsewhere, "--created-by", "host")
        owners = [entry["created_by"] for entry in entries_of(m)]
        return found if owners == ["delivery", "host"] else [*found, f"the entries say {owners}"]


def case_host_worktree_is_the_hosts() -> list[str]:
    """The host's worktree is named and left to it; it does not fail the check."""
    with machine() as m:
        tree = m.worktree("hosted", m.root)
        m.record("worktree", tree, "--created-by", "host")
        code, output = m.check()
        return expect((code, output), 0, f"host: worktree {tree}") + (["it is called a leftover"] if "left: " in output else [])


def case_outputs() -> list[str]:
    with machine() as m:
        tree = m.worktree("sample")
        m.record("worktree", tree, "--created-by", "delivery", "--output", "node_modules", "--output", "apps/web/dist/")
        m.record("worktree", tree, "--created-by", "delivery", "--output", tree / "build")
        entries = entries_of(m)
        found = [] if len(entries) == 1 else [f"recorded twice, it has {len(entries)} entries"]
        if entries[0]["outputs"] != ["apps/web/dist", "build", "node_modules"]:
            found.append(f"the outputs are {entries[0]['outputs']}")
        for bad in (".", "..", "a/../../b", str(m.root), ""):
            refused = m.run("record", DELIVERY, "worktree", tree, "--created-by", "delivery", f"--output={bad}")
            found += expect(refused, 2, "output")
        return found


def case_refuses_what_is_not_there() -> list[str]:
    """A mistyped name would read as gone, so record takes only what exists."""
    with machine() as m:
        m.git("branch", "unpushed")
        ended = start_process(m)
        ended.kill()
        ended.wait()
        found = []
        for thing in (
            ("worktree", m.root / "nowhere", "--created-by", "host"),
            ("local-branch", "nowhere", "--repository", m.repo),
            ("remote-branch", "unpushed", "--repository", m.repo),
            ("scratch", m.root / "nowhere"),
            ("install", m.root / "nowhere"),
            ("container", "nowhere"),
            ("process", ended.pid),
            ("process", -1),
            ("scratch", m.root / "home"),
            ("scratch", m.root / "HOME"),
            ("scratch", m.root),
        ):
            code, output = m.run("record", DELIVERY, *thing)
            if code != 2 or not output.startswith("refused: "):
                found.append(f"{thing[0]} {thing[1]}: exited {code}: {output.strip()}")
        return found if not m.record_file.exists() else [*found, "a refused thing was recorded"]


def case_parallel_records() -> list[str]:
    """Several agents record into one delivery at once and none is lost."""
    with machine() as m:
        folders = [m.folder(f"scratch-{n}") for n in range(12)]
        command = [sys.executable, str(SCRIPT), "record", DELIVERY, "scratch"]
        writers = [subprocess.Popen([*command, str(f)], env=m.env, stdout=subprocess.DEVNULL) for f in folders]
        codes = [writer.wait() for writer in writers]
        kept = {entry["path"] for entry in entries_of(m)}
        return [] if not any(codes) and kept == set(map(str, folders)) else [f"exits {codes}, {len(kept)} of 12 kept"]


def case_no_login_in_the_record() -> list[str]:
    with machine() as m:
        login = "someone:" + "hidden-part"
        m.git("remote", "set-url", "origin", f"https://{login}@example.invalid/sample.git")
        m.record("local-branch", "main", "--repository", m.repo)
        text = m.record_file.read_text(encoding="utf-8")
        found = ["the record holds the login of the remote's address"] if "hidden-part" in text else []
        return found if "https://example.invalid/sample.git" in text else [*found, "the record lost the remote's address"]


def case_inside_a_git_hook() -> list[str]:
    """Git tells its hooks which repository is current; the record's one wins."""
    with machine() as m:
        m.git("branch", "feat/sample")
        m.record("local-branch", "feat/sample", "--repository", m.repo)
        return expect(m.check(GIT_DIR=str(m.remote), GIT_COMMON_DIR=str(m.remote)), 1, "left: local-branch feat/sample")


# Cleaning


def commit(m: Machine, tree: Path, name: str) -> str:
    """Add a file to a worktree's branch and commit it."""
    (tree / name).write_text(name, encoding="utf-8")
    m.git("-C", str(tree), "add", name)
    m.git("-C", str(tree), "commit", "-q", "-m", f"add {name}")
    return m.git("-C", str(tree), "rev-parse", "HEAD")


def in_remote(m: Machine, tree: str, parent: str) -> str:
    """A commit made at the remote, which the repository has yet to fetch."""
    return m.git("--git-dir", str(m.remote), "commit-tree", tree, "-p", parent, "-m", "made at the remote")


def squash(m: Machine, head: str) -> str:
    """Land a head on the remote's trunk as the forge does: one new commit."""
    landed = in_remote(m, f"{head}^{{tree}}", "refs/heads/main")
    m.git("--git-dir", str(m.remote), "update-ref", "refs/heads/main", landed)
    return landed


def add_pull(m: Machine, name: str, state: str, head: str, **fields: object) -> None:
    """Make the forge know one more pull request of a branch, newest first."""
    path = m.bin / "pulls" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    known = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    pull = {"number": 70 + len(known), "state": state, "headRefName": name, "headRefOid": head, "isCrossRepository": False, "mergeCommit": None}
    path.write_text(json.dumps([{**pull, **fields}, *known]), encoding="utf-8")


def merge(m: Machine, name: str, head: str) -> None:
    add_pull(m, name, "MERGED", head, mergeCommit={"oid": squash(m, head)})


def record_git(m: Machine, name: str = "sample") -> tuple[Path, str]:
    """A worktree with one commit, its branch here and at the remote, recorded."""
    tree = m.worktree(name)
    head = commit(m, tree, f"{name}.txt")
    m.git("push", "-q", "origin", f"feat/{name}")
    m.record("worktree", tree, "--created-by", "delivery")
    m.record("local-branch", f"feat/{name}", "--repository", m.repo)
    m.record("remote-branch", f"feat/{name}", "--repository", m.repo)
    return tree, head


def record_scratch(m: Machine, name: str = "scratch") -> Path:
    path = m.folder(name)
    (path / "inner").mkdir()
    (path / "inner" / "note").write_text("note", encoding="utf-8")
    m.record("scratch", path)
    return path


def standing(m: Machine, tree: Path, scratch: Path, name: str = "feat/sample") -> list[str]:
    """Which of the four things a delivery's clean removes are there."""
    there = {
        "worktree": tree.exists(),
        "local-branch": bool(m.git("branch", "--list", name)),
        "remote-branch": bool(m.git("ls-remote", "--heads", str(m.remote), f"refs/heads/{name}")),
        "scratch": scratch.exists(),
    }
    return [kind for kind, present in there.items() if present]


def expect_standing(m: Machine, tree: Path, scratch: Path, wanted: list[str]) -> list[str]:
    now = standing(m, tree, scratch)
    return [] if now == wanted else [f"{now} are there, not {wanted}"]


def case_clean_landed() -> list[str]:
    with machine() as m:
        tree, head = record_git(m)
        scratch, outside = record_scratch(m), m.folder("outside")
        (outside / "kept").touch()
        (scratch / "way-out").symlink_to(outside)
        merge(m, "feat/sample", head)
        code, output = m.clean()
        found = expect((code, output), 0, *(f"removed: {kind} " for kind in KINDS[:4]))
        kinds = [line.split()[1] for line in output.splitlines() if line.startswith("removed: ")]
        if kinds != KINDS[:4]:
            found.append(f"it removed in the order {kinds}")
        found += expect_standing(m, tree, scratch, []) + expect(m.check(), 0, "in order")
        if not (outside / "kept").exists():
            found.append("it followed a link out of the scratch folder")
        return found + expect(m.clean(), 0, *(f"gone: {kind} " for kind in KINDS[:4]))


def case_clean_behind() -> list[str]:
    """The forge merged a newer head than this machine has: all here is merged."""
    with machine() as m:
        tree, head = record_git(m)
        scratch = record_scratch(m)
        newer = in_remote(m, f"{head}^{{tree}}", head)
        m.git("--git-dir", str(m.remote), "update-ref", "refs/heads/feat/sample", newer)
        merge(m, "feat/sample", newer)
        return expect(m.clean(), 0) + expect_standing(m, tree, scratch, [])


def case_clean_stale_entry() -> list[str]:
    """A folder deleted by hand: its own entry in git goes, another's stays."""
    with machine() as m:
        tree, head = record_git(m)
        neighbour = m.worktree("neighbour")
        merge(m, "feat/sample", head)
        shutil.rmtree(tree)
        shutil.rmtree(neighbour)
        found = expect(m.clean(), 0, "removed: worktree") + expect(m.check(), 0)
        listed = m.git("worktree", "list", "--porcelain")
        return found if f"worktree {neighbour}" in listed else [*found, "another worktree's entry was cleared"]


def case_clean_remote_once() -> list[str]:
    for_each = []
    for deleted_by_forge in (True, False):
        with machine() as m:
            tree, head = record_git(m)
            merge(m, "feat/sample", head)
            if deleted_by_forge:
                m.git("--git-dir", str(m.remote), "update-ref", "-d", "refs/heads/feat/sample")
            trace = m.root / "trace"
            word = "gone" if deleted_by_forge else "removed"
            for_each += expect(m.clean(GIT_TRACE=str(trace)), 0, f"{word}: remote-branch origin/feat/sample")
            pushes = trace.read_text(encoding="utf-8").count("built-in: git push")
            if pushes != (0 if deleted_by_forge else 1):
                for_each.append(f"with the branch {word}, it pushed {pushes} times")
            for_each += expect_standing(m, tree, m.root / "nowhere", [])
    return for_each


def case_clean_uncommitted() -> list[str]:
    """Each kind of uncommitted work keeps the worktree, and only what needs it."""

    def hide(m: Machine, tree: Path) -> None:
        m.git("-C", str(tree), "update-index", "--assume-unchanged", "sample.txt")
        (tree / "sample.txt").write_text("changed", encoding="utf-8")

    changes = {
        "a changed file": lambda m, tree: (tree / "sample.txt").write_text("changed", encoding="utf-8"),
        "an untracked file": lambda m, tree: (tree / "new.txt").touch(),
        "an untracked file git is told not to show": lambda m, tree: (
            m.git("config", "status.showUntrackedFiles", "no"),
            (tree / "new.txt").touch(),
        ),
        "a changed file git is told not to look at": hide,
    }
    found = []
    for name, change in changes.items():
        with machine() as m:
            tree, head = record_git(m)
            scratch = record_scratch(m)
            merge(m, "feat/sample", head)
            change(m, tree)
            problems = expect(m.clean(), 1, f"kept: worktree {tree}: uncommitted", "kept: local-branch feat/sample", "checked out")
            problems += expect_standing(m, tree, scratch, ["worktree", "local-branch"])
            found += [f"{name}: {problem}" for problem in problems]
    return found


def case_clean_unpushed() -> list[str]:
    """Commits past the merged head keep what holds them, here or at the remote."""
    with machine() as m:
        tree, head = record_git(m)
        scratch = record_scratch(m)
        merge(m, "feat/sample", head)
        commit(m, tree, "later.txt")
        says = "commits that pull request #70 did not merge"
        found = expect(m.clean(), 1, f"kept: worktree {tree}: ", "kept: local-branch", says, "removed: remote-branch")
        found += expect_standing(m, tree, scratch, ["worktree", "local-branch", "scratch"])
    with machine() as m:
        tree, head = record_git(m)
        scratch = record_scratch(m)
        merge(m, "feat/sample", head)
        later = in_remote(m, f"{head}^{{tree}}", head)
        m.git("--git-dir", str(m.remote), "update-ref", "refs/heads/feat/sample", later)
        found += expect(m.clean(), 1, "removed: worktree", "removed: local-branch", "kept: remote-branch", says)
        return found + expect_standing(m, tree, scratch, ["remote-branch", "scratch"])


def case_clean_reused_name() -> list[str]:
    """An older merged pull request says nothing of new work under its name."""
    with machine() as m:
        old = commit(m, m.worktree("old"), "old.txt")
        m.git("push", "-q", "origin", "feat/old")
        merge(m, "feat/sample", old)
        tree, _ = record_git(m)
        scratch = record_scratch(m)
        found = expect(m.clean(), 1, "commits that pull request #70 did not merge")
        return found + expect_standing(m, tree, scratch, KINDS[:4])


def case_clean_detached() -> list[str]:
    with machine() as m:
        tree, head = record_git(m)
        merge(m, "feat/sample", head)
        m.git("-C", str(tree), "checkout", "-q", "--detach")
        found = expect(m.clean(), 1, f"kept: worktree {tree}: it has no branch checked out")
        return found if tree.exists() else [*found, "the worktree is gone"]


def case_clean_moved_meanwhile() -> list[str]:
    """A branch that moved after it was examined is not the one to delete."""
    module, found = script_module(), []
    with machine() as m, mock.patch.dict(os.environ, m.env, clear=True):
        tree, examined = record_git(m)
        later = commit(m, tree, "later.txt")
        m.git("push", "-q", "origin", "feat/sample")
        m.git("worktree", "remove", str(tree))
        entry = entries_of(m)[1]
        for delete in (module.delete_local_branch, module.delete_remote_branch):
            try:
                delete(entry, examined)
                found.append(f"{delete.__name__} deleted a branch that had moved")
            except module.Undecided:
                pass
        for place in (m.repo, m.remote):
            if later not in m.git("ls-remote", str(place), "refs/heads/feat/sample"):
                found.append(f"the later commit is gone from {place.name}")
    return found


def case_clean_only_recorded() -> list[str]:
    """A neighbour that landed too, down to the same name's beginning, stays."""
    with machine() as m:
        neighbour = m.worktree("sample-two")
        other = commit(m, neighbour, "two.txt")
        m.git("push", "-q", "origin", "feat/sample-two")
        merge(m, "feat/sample-two", other)
        tree, head = record_git(m)
        merge(m, "feat/sample", head)
        code, output = m.clean()
        found = expect((code, output), 0) + expect_standing(m, tree, m.root / "nowhere", [])
        left = standing(m, neighbour, m.root / "nowhere", "feat/sample-two")
        if left != KINDS[:3]:
            found.append(f"of what was not recorded, only {left} are there")
        return found + (["it names what was not recorded"] if "sample-two" in output else [])


def case_clean_host() -> list[str]:
    """The host's worktree is the host's, whatever landed."""
    with machine() as m:
        tree = m.worktree("hosted", m.root)
        head = commit(m, tree, "hosted.txt")
        m.git("push", "-q", "origin", "feat/hosted")
        merge(m, "feat/hosted", head)
        m.record("worktree", tree, "--created-by", "host")
        found = expect(m.clean(), 0, f"host: worktree {tree}")
        return found if tree.exists() else [*found, "it is gone"]


def case_clean_waits_for_the_merge() -> list[str]:
    """Without a merge confirmed on trunk everything stays, scratch included."""

    def off_trunk(m: Machine, head: str) -> None:
        landed = in_remote(m, f"{head}^{{tree}}", "refs/heads/main")
        m.git("--git-dir", str(m.remote), "update-ref", "refs/heads/release", landed)
        add_pull(m, "feat/sample", "MERGED", head, mergeCommit={"oid": landed})

    def reopened(m: Machine, head: str) -> None:
        merge(m, "feat/sample", head)
        add_pull(m, "feat/sample", "OPEN", head)

    def down(m: Machine, head: str) -> None:
        merge(m, "feat/sample", head)
        (m.bin / "forge-down").touch()

    def garbled(m: Machine, head: str) -> None:
        merge(m, "feat/sample", head)
        (m.bin / "pulls" / "feat/sample").write_text('[{"number": 70}]', encoding="utf-8")

    states = {
        "pull request #70 is still open": lambda m, head: add_pull(m, "feat/sample", "OPEN", head),
        "pull request #71 is still open": reopened,
        "no merged pull request": lambda m, head: None,
        "no merged pull request for": lambda m, head: add_pull(m, "feat/sample", "CLOSED", head),
        "no merged pull request for feat/sample": lambda m, head: add_pull(
            m, "feat/sample", "MERGED", head, mergeCommit={"oid": squash(m, head)}, isCrossRepository=True
        ),
        "is not on origin/main": off_trunk,
        "cannot reach the forge": down,
        "could not be read": garbled,
    }
    found = []
    for says, arrange in states.items():
        with machine() as m:
            tree, head = record_git(m)
            scratch = record_scratch(m)
            arrange(m, head)
            problems = expect(m.clean(), 1, *(f"kept: {kind} " for kind in KINDS[:4]), says)
            found += [f"{says}: {problem}" for problem in problems + expect_standing(m, tree, scratch, KINDS[:4])]
    return found


def case_clean_never_the_trunk() -> list[str]:
    with machine() as m:
        m.git("switch", "-q", "-c", "elsewhere")
        head = m.git("rev-parse", "main")
        add_pull(m, "main", "MERGED", head, mergeCommit={"oid": head})
        m.record("local-branch", "main", "--repository", m.repo)
        m.record("remote-branch", "main", "--repository", m.repo)
        found = expect(m.clean(), 1, "kept: local-branch main", "kept: remote-branch origin/main", "trunk")
        left = standing(m, m.root / "nowhere", m.root / "nowhere", "main")
        return found if left == KINDS[1:3] else [*found, f"only {left} are there"]


def case_clean_other_push_address() -> list[str]:
    """A push that would go to another repository than the recorded one is not made."""
    with machine() as m:
        _, head = record_git(m)
        merge(m, "feat/sample", head)
        mirror = m.root / "mirror.git"
        m.git("clone", "-q", "--bare", str(m.repo), str(mirror))
        m.git("remote", "set-url", "--push", "origin", str(mirror))
        found = expect(m.clean(), 1, "kept: remote-branch", "pushes to")
        kept = m.git("ls-remote", "--heads", str(mirror), "refs/heads/feat/sample")
        return found if kept else [*found, "the branch of another repository was deleted"]


def case_clean_scratch_needs_a_landing() -> list[str]:
    """With no branch in the record, no merge can be confirmed for a scratch folder."""
    with machine() as m:
        scratch = record_scratch(m)
        found = expect(m.clean(), 1, "kept: scratch", "names no branch")
        return found if scratch.exists() else [*found, "the scratch folder is gone"]


def case_clean_guards_scratch() -> list[str]:
    """An old or edited record does not lead the removal anywhere else.

    The refused entries come before a good one, which still goes.
    """
    with machine() as m:
        _, head = record_git(m)
        merge(m, "feat/sample", head)
        outside = record_scratch(m, "outside")
        beside = m.worktree("beside", m.folder("holder"))
        (m.root / "way").symlink_to(outside)
        good, replaced = record_scratch(m), record_scratch(m, "replaced")
        shutil.rmtree(replaced)
        replaced.symlink_to(outside)
        record = json.loads(m.record_file.read_text(encoding="utf-8"))
        git_entries = [entry for entry in record["entries"] if entry["kind"] != "scratch"]
        bad = [m.root / "home", m.root, m.state, m.repo, m.repo / ".git" / "hooks", m.root / "way" / "inner", beside.parent]
        paths = [*map(str, bad), f"{good}/../outside", *map(str, (good, replaced))]
        record["entries"] = [*git_entries, *({"kind": "scratch", "path": path} for path in paths)]
        m.record_file.write_text(json.dumps(record), encoding="utf-8")
        code, output = m.clean()
        found = expect((code, output), 1, *(f"kept: scratch {path}: " for path in paths[:-2]), *(f"removed: scratch {path}" for path in paths[-2:]))
        found += [f"{path} is gone" for path in (*bad, outside / "inner" / "note", beside / ".git") if not path.exists()]
        return found + [f"{path} is still there" for path in (good, replaced) if os.path.lexists(path)]


def case_clean_without_a_record() -> list[str]:
    with machine() as m:
        return expect(m.clean(), 2, "no record", DELIVERY)


# The worktree step's guards


def landed_tree(m: Machine, *outputs: str) -> Path:
    """A recorded, landed worktree that ignores three names, ready to be removed."""
    tree = m.worktree("sample")
    (tree / ".gitignore").write_text("node_modules\nlocal.env\ncache/\n", encoding="utf-8")
    m.git("-C", str(tree), "add", ".gitignore")
    head = commit(m, tree, "sample.txt")
    m.git("push", "-q", "origin", "feat/sample")
    m.record("worktree", tree, "--created-by", "delivery", *(f"--output={output}" for output in outputs))
    merge(m, "feat/sample", head)
    return tree


def write(path: Path, text: str = "only here") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def edit_worktree(m: Machine, **fields: object) -> None:
    """Change the recorded worktree's entry, as an old or edited record would read."""
    record = json.loads(m.record_file.read_text(encoding="utf-8"))
    for entry in record["entries"]:
        if entry["kind"] == "worktree":
            entry.update(fields)
    m.record_file.write_text(json.dumps(record), encoding="utf-8")


def case_keeps_never_committed() -> list[str]:
    """Whatever hides it from git's status, the file stays as it was."""
    names = {
        "an untracked file": "notes.txt",
        "an ignored file": "local.env",
        "a file in an ignored folder": "cache/deep/answer.txt",
        "a file the repository excludes": "excluded.txt",
        "a file the user's settings exclude": "personal.txt",
        "a name with spaces and quotes": 'a "b" c.txt',
        "a name with a newline": "one\nkept: two",
        "a name outside ASCII": "relat\u00f3rio-\u6570.txt",
    }
    found = []
    for what, name in names.items():
        with machine() as m:
            tree = landed_tree(m)
            write(m.repo / ".git" / "info" / "exclude", "excluded.txt\n")
            m.git("config", "core.excludesFile", str(write(m.root / "ignore", "personal.txt\n")))
            path = write(tree / name)
            before = path.stat()
            code, output = m.clean()
            problems = expect((code, output), 1, f"kept: worktree {tree}: ", name if name.isprintable() else ascii(name))
            if not path.exists() or path.read_text(encoding="utf-8") != "only here" or path.stat().st_mtime_ns != before.st_mtime_ns:
                problems.append("the file is not as it was")
            if any(line.startswith("kept: two") for line in output.splitlines()):
                problems.append("a file's name made a line of the report")
            found += [f"{what}: {problem}" for problem in problems]
    return found


def case_keeps_undecodable_name() -> list[str]:
    """A name that is not UTF-8, on the disks that allow one, changed out of git's sight."""
    with machine() as m:
        tree = m.worktree("sample")
        path = os.fsencode(tree) + b"/caf\xe9.txt"
        try:
            Path(os.fsdecode(path)).write_text("first", encoding="utf-8")
        except OSError:
            return []
        for command in (["add", b"caf\xe9.txt"], ["commit", "-q", "-m", "more"], ["update-index", "--assume-unchanged", b"caf\xe9.txt"]):
            subprocess.run(["git", "-C", str(tree), *command], env=m.env, check=True)
        m.git("push", "-q", "origin", "feat/sample")
        m.record("worktree", tree, "--created-by", "delivery")
        merge(m, "feat/sample", m.git("rev-parse", "feat/sample"))
        Path(os.fsdecode(path)).write_text("second", encoding="utf-8")
        found = expect(m.clean(), 1, f"kept: worktree {tree}: ", "caf")
        return found if os.path.exists(path) else [*found, "the file is gone"]


def case_keeps_inner_repository() -> list[str]:
    """A repository inside holds commits of its own, even where git does not look."""

    def with_commit(m: Machine, inner: Path) -> None:
        m.git("init", "-q", str(inner))
        m.git("-C", str(inner), "commit", "-q", "--allow-empty", "-m", "own")

    def another_worktree(m: Machine, inner: Path) -> None:
        m.git("worktree", "add", "-q", "-b", "feat/inner", str(inner))

    inner_ones = {
        "a repository": ("inner", with_commit),
        "one with no commit": ("inner", lambda m, inner: m.git("init", "-q", str(inner))),
        "an ignored one": ("cache/inner", with_commit),
        "a damaged one": ("inner", lambda m, inner: write(inner / ".git" / "objects" / "last")),
        "another worktree": ("inner", another_worktree),
        "another worktree in an output": ("node_modules/inner", another_worktree),
    }
    found = []
    for what, (name, make) in inner_ones.items():
        with machine() as m:
            tree = landed_tree(m, "node_modules")
            make(m, tree / name)
            problems = expect(m.clean(), 1, f"kept: worktree {tree}: ", name)
            found += [f"{what}: {p}" for p in problems + ([] if (tree / name / ".git").exists() else ["it is gone"])]
    return found


def case_keeps_what_git_forces() -> list[str]:
    """A submodule or a lock would need a forced removal, so the worktree stays."""
    with machine() as m:
        tree = m.worktree("sample")
        m.git("-C", str(tree), "update-index", "--add", "--cacheinfo", f"160000,{m.git('rev-parse', 'main')},part")
        (tree / "part").mkdir()
        head = commit(m, tree, "sample.txt")
        m.git("push", "-q", "origin", "feat/sample")
        m.record("worktree", tree, "--created-by", "delivery")
        merge(m, "feat/sample", head)
        found = expect(m.clean(), 1, f"kept: worktree {tree}: ", "submodule", "part")
        found += [] if tree.exists() else ["the worktree with a submodule is gone"]
    with machine() as m:
        tree = landed_tree(m)
        m.git("worktree", "lock", str(tree))
        found += expect(m.clean(), 1, f"kept: worktree {tree}: ", "locked")
        return found if tree.exists() else [*found, "the locked worktree is gone"]


def case_keeps_what_cannot_be_read() -> list[str]:
    """A folder closed to reading may hold anything; one closed to writing stops the removal halfway."""
    if os.geteuid() == 0:
        return []
    found = []
    for name, mode in (("cache", 0), ("node_modules", 0), ("node_modules", 0o500)):
        with machine() as m:
            tree = landed_tree(m, "node_modules")
            closed = write(tree / name / "closed" / "file").parent
            closed.chmod(mode)
            try:
                found += expect(m.clean(), 1, f"kept: worktree {tree}: ", "closed")
            finally:
                closed.chmod(0o700)
            found += [] if (closed / "file").exists() and (tree / "sample.txt").exists() else [f"{name}, {mode:o}: something is gone"]
    return found


def case_removal_looks_again() -> list[str]:
    """Git's own check still refuses an untracked file that came after ours."""
    module = script_module()
    with machine() as m, mock.patch.dict(os.environ, m.env, clear=True):
        tree = landed_tree(m, "dist")
        late = write(tree / "late.txt")
        write(tree / "dist" / "built")
        try:
            module.remove_worktree(str(m.repo / ".git"), str(tree), {"dist"})
        except module.Undecided:
            return [] if late.exists() else ["the late file is gone"]
        return ["it removed a worktree with an untracked file"]


def case_outputs_do_not_stop_it() -> list[str]:
    """Recorded outputs go with the worktree, ignored by git or not."""
    outputs = ("node_modules", "dist", "apps/web/build", "odd [a]*? name", "sa\u00edda", "#out", "!out", "end ")
    found = []
    for output in outputs:
        with machine() as m:
            tree = landed_tree(m, output)
            write(tree / output / "deep" / "built.js")
            m.git("init", "-q", str(tree / output / "fetched"))
            problems = expect(m.clean(), 0, f"removed: worktree {tree}")
            found += [f"{output}: {problem}" for problem in problems + (["it is still there"] if tree.exists() else [])]
    return found


def case_only_outputs_are_exempt() -> list[str]:
    """Beside an output, in its name's beginning, or tracked in it: all still count."""
    held = {
        "a sibling with a longer name": "dist-old/kept.txt",
        "a file with a longer name": "dist.txt",
        "the same name deeper": "apps/dist/kept.txt",
        "a name matched only as a pattern": "distX/kept.txt",
    }
    found = []
    for what, name in held.items():
        with machine() as m:
            tree = landed_tree(m, "dist", "dist?")
            write(tree / "dist" / "built.js")
            path = write(tree / name)
            problems = expect(m.clean(), 1, f"kept: worktree {tree}: ", name) + ([] if path.exists() else ["it is gone"])
            found += [f"{what}: {problem}" for problem in problems]
    with machine() as m:
        tree = m.worktree("sample")
        path = write(tree / "dist" / "tracked.js")
        m.git("-C", str(tree), "add", "dist")
        head = commit(m, tree, "sample.txt")
        m.git("push", "-q", "origin", "feat/sample")
        m.record("worktree", tree, "--created-by", "delivery", "--output", "dist")
        merge(m, "feat/sample", head)
        write(path, "changed")
        found += expect(m.clean(), 1, f"kept: worktree {tree}: uncommitted", "dist/tracked.js")
        return found if path.exists() else [*found, "the changed tracked file is gone"]


def case_edited_outputs() -> list[str]:
    """An output that is the worktree itself, or outside it, exempts nothing."""
    found = []
    for outputs in (["."], [""], [".."], ["dist/.."], ["/"], ["./dist"], [7]):
        with machine() as m:
            tree = landed_tree(m)
            path = write(tree / "local.env")
            edit_worktree(m, outputs=outputs)
            code, output = m.clean()
            if code == 0 or not path.exists() or "Traceback" in output:
                found.append(f"{outputs}: exited {code}: {output.strip()}")
    return found


def case_output_is_a_link() -> list[str]:
    """The link goes and what it leads to stays; a path through a link is no output."""
    with machine() as m:
        tree = landed_tree(m, "dist", "node_modules")
        outside = write(m.root / "outside" / "kept.txt")
        (tree / "dist").symlink_to(outside.parent)
        (tree / "node_modules").mkdir()
        (tree / "node_modules" / "way-out").symlink_to(outside.parent)
        found = expect(m.clean(), 0, f"removed: worktree {tree}")
        found += [] if outside.exists() else ["what the link leads to is gone"]
    with machine() as m:
        tree = landed_tree(m, "way/dist", "back")
        outside = write(m.root / "outside" / "dist" / "kept.txt")
        (tree / "way").symlink_to(m.root / "outside")
        found += expect(m.clean(), 1, f"kept: worktree {tree}: ", "way")
        (tree / "way").unlink()
        (tree / "back").symlink_to(tree / "cache")
        inside = write(tree / "cache" / "kept.txt")
        found += expect(m.clean(), 1, f"kept: worktree {tree}: ", "cache/kept.txt")
        return found if outside.exists() and inside.exists() else [*found, "a file behind a link is gone"]


def case_output_spelled_otherwise() -> list[str]:
    """Another spelling is the output where the disk says so, and a sibling elsewhere."""
    found = []
    for recorded, made in (("dist", "DIST"), ("sa\u00edda", "sai\u0301da"), ("sai\u0301da", "sa\u00edda")):
        with machine() as m:
            tree = landed_tree(m, recorded)
            path = write(tree / made / "built.js")
            same = (tree / recorded).exists()
            problems = expect(m.clean(), 0 if same else 1, f"{'removed' if same else 'kept'}: worktree {tree}")
            found += [f"{recorded!a} for {made!a}: {p}" for p in problems + (["wrong end"] if path.exists() == same else [])]
    return found


def case_kept_offers_the_choices() -> list[str]:
    with machine() as m:
        tree = landed_tree(m, "dist")
        write(tree / "dist" / "built.js")
        write(tree / "local.env", "hidden-part")
        write(tree / "sample.txt", "hidden-part")
        choices = ("commit them", f"move them to the main checkout ({m.repo})", "delete them", "leave them as is")
        code, output = m.clean()
        found = expect((code, output), 1, "uncommitted work, 2 files", "nothing was done", "local.env", "sample.txt", *choices)
        found += [f"the report has {text}" for text in ("hidden-part", "built.js") if text in output]
        found += [] if (tree / "sample.txt").read_text(encoding="utf-8") == "hidden-part" else ["the changed file was touched"]
        for number in range(40):
            write(tree / "cache" / f"file-{number:02}")
        code, output = m.clean()
        named = sum(line.strip().startswith(("changed: ", "never committed: ")) for line in output.splitlines())
        found += expect((code, output), 1, "uncommitted work, 42 files", f"and {42 - named} more", f"git -C {tree} status")
        found += [] if 0 < named < 42 else [f"it names {named} of the 42 files"]
        listing = m.git("-C", str(tree), "status", "--short", "--ignored", "--untracked-files=all")
        return found if "file-39" in listing else [*found, "the command it gives does not list the rest"]


def case_only_the_deliverys_worktree() -> list[str]:
    """An edited record does not make another worktree the delivery's."""
    found = []
    for by_hand in (False, True):
        with machine() as m:
            landed_tree(m)
            hosted = m.worktree("hosted", m.root)
            head = commit(m, hosted, "hosted.txt")
            m.git("push", "-q", "origin", "feat/hosted")
            merge(m, "feat/hosted", head)
            edit_worktree(m, path=str(hosted))
            if by_hand:
                shutil.rmtree(hosted)
            found += expect(m.clean(), 1, f"kept: worktree {hosted}: not the delivery's", ".claude/worktrees")
            if f"worktree {hosted}" not in m.git("worktree", "list", "--porcelain") or hosted.exists() == by_hand:
                found.append(f"deleted by hand {by_hand}: the host's worktree is gone")
            edit_worktree(m, path=str(m.repo))
            found += expect(m.clean(), 1, f"kept: worktree {m.repo}: not the delivery's")
            edit_worktree(m, path=str(hosted), created_by="host")
            found += [] if by_hand else expect(m.clean(), 0, f"host: worktree {hosted}, not the delivery's")
    return found


def case_stale_is_not_enough() -> list[str]:
    """A worktree nobody recorded, its folder gone, is reported and left."""
    with machine() as m:
        landed_tree(m)
        stale, alive = m.worktree("stale"), m.worktree("alive")
        shutil.rmtree(stale)
        code, output = m.clean()
        found = expect((code, output), 0, f"other: worktree {stale}: not the delivery's")
        found += ["it names a neighbour in use"] if str(alive) in output else []
        listed = m.git("worktree", "list", "--porcelain")
        return found + [f"{tree.name} is no longer listed" for tree in (stale, alive) if f"worktree {tree}" not in listed]


def case_folder_replaced() -> list[str]:
    """Something else now stands where the worktree was: it is not removed."""
    makers = {
        "a plain folder": lambda m, tree: write(tree / "local.env"),
        "another repository": lambda m, tree: m.git("init", "-q", str(tree)),
    }
    found = []
    for what, make in makers.items():
        with machine() as m:
            tree = landed_tree(m)
            shutil.rmtree(tree)
            make(m, tree)
            problems = expect(m.clean(), 1, f"kept: worktree {tree}: ", "no longer")
            found += [f"{what}: {p}" for p in problems + ([] if any(tree.iterdir()) else ["it is gone"])]
    return found


def case_cleaned_from_inside() -> list[str]:
    """Started in the worktree it removes, it still finishes what comes after."""
    with machine() as m:
        tree = landed_tree(m)
        m.record("local-branch", "feat/sample", "--repository", m.repo)
        scratch = record_scratch(m)
        m.cwd = tree
        done = m.clean(AHRENA_DELIVERY_HOME=os.path.relpath(m.state, tree))
        m.cwd = None
        found = expect(done, 0, "removed: worktree", "removed: local-branch", "removed: scratch")
        found += expect_standing(m, tree, scratch, ["remote-branch"])
    module, seen, before = script_module(), [], os.getcwd()
    with machine() as m, mock.patch.dict(os.environ, m.env, clear=True):
        tree = landed_tree(m)
        os.environ["AHRENA_DELIVERY_HOME"] = os.path.relpath(m.state, tree)
        look = mock.patch.object(module, "remove_worktree", lambda *_: seen.append((os.getcwd(), module.home())))
        os.chdir(tree)
        try:
            with look, contextlib.redirect_stdout(None):
                module.clean(DELIVERY)
        finally:
            os.chdir(before)
        found += [] if seen == [(str(m.state), m.state)] else [f"the removal ran with folder and record's folder {seen}"]
    with machine() as m:
        tree = landed_tree(m, "state")
        shutil.copytree(m.state, tree / "state")
        found += expect(m.clean(AHRENA_DELIVERY_HOME=str(tree / "state")), 1, f"kept: worktree {tree}: ")
        return found if (tree / "state").exists() else [*found, "the record went with the worktree"]


def case_only_its_own_entry() -> list[str]:
    """Another stale entry survives, also when git is due to tidy up by itself."""
    found = []
    for by_hand in (False, True):
        with machine() as m:
            for setting in ("gc.autoPackLimit=1", "gc.autoDetach=false", "gc.worktreePruneExpire=now"):
                m.git("config", *setting.split("="))
            m.git("repack", "-q")
            tree, stale = landed_tree(m), m.worktree("stale")
            m.git("repack", "-q")
            shutil.rmtree(stale)
            if by_hand:
                shutil.rmtree(tree)
            problems = expect(m.clean(), 0, f"removed: worktree {tree}")
            listed = m.git("worktree", "list", "--porcelain")
            problems += [] if f"worktree {stale}" in listed else ["another stale entry was cleared"]
            problems += ["its own entry stayed"] if f"worktree {tree}" in listed else []
            m.git("gc", "-q", "--auto")
            if f"worktree {stale}" in m.git("worktree", "list", "--porcelain"):
                problems.append("git was not due to tidy up, so the case shows nothing")
            found += [f"deleted by hand {by_hand}: {problem}" for problem in problems]
    return found


def case_nothing_forced() -> list[str]:
    """No command that forces, sweeps or rewrites a checkout, as written and as run.

    The one rm is the container runtime's, on one recorded id.
    """
    banned = {"--force", "-f", "-ff", "clean", "stash", "checkout", "restore", "reset", "switch", "prune", "gc", "rm"}
    found, tree = [], ast.parse(SCRIPT.read_text(encoding="utf-8"))
    for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
        if ast.unparse(call) == "attempt([entry['runtime'], 'rm', entry['id']])":
            continue
        if call.func.id in ("git", "git_in", "try_git", "change_in", "names_from", "ask", "attempt"):
            words = {node.value for node in ast.walk(call) if isinstance(node, ast.Constant)}
            found += [f"line {call.lineno} runs {sorted(words & banned)}"] if words & banned else []
    with machine() as m:
        landed_tree(m)
        m.record("local-branch", "feat/sample", "--repository", m.repo)
        m.record("remote-branch", "feat/sample", "--repository", m.repo)
        m.git("--git-dir", str(m.remote), "config", "receive.autogc", "false")
        trace = m.root / "trace"
        found += expect(m.clean(GIT_TRACE=str(trace)), 0)
        ran = [line.split("built-in: git ", 1)[1].split() for line in trace.read_text(encoding="utf-8").splitlines() if "built-in: git " in line]
        found += [f"it ran git {' '.join(words)}" for words in ran if banned & set(words) or "maintenance" in words]
        return found if ["worktree", "remove"] in [words[:2] for words in ran] else [*found, "the trace shows no removal"]


def case_deletions_have_one_home() -> list[str]:
    """The git commands that delete are each written once, in their own function."""
    wanted = {
        "remove_worktree": ("worktree", "remove"),
        "delete_local_branch": ("update-ref", "-d"),
        "delete_remote_branch": ("push",),
    }
    homes: dict[str, list[tuple[str, ...]]] = {}
    for function in ast.walk(ast.parse(SCRIPT.read_text(encoding="utf-8"))):
        if not isinstance(function, ast.FunctionDef):
            continue
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
        for call in (node for node in calls if node.func.id in ("git", "git_in", "try_git", "change_in", "names_from", "ask", "attempt")):
            words = {arg.value for arg in call.args if isinstance(arg, ast.Constant)}
            homes.setdefault(function.name, []).extend(w for w in wanted.values() if words.issuperset(w))
            if words & {"branch", "prune", "--force", "-D"}:
                homes.setdefault(function.name, []).append(tuple(sorted(words)))
    homes = {name: commands for name, commands in homes.items() if commands}
    return [] if homes == {name: [words] for name, words in wanted.items()} else [f"the deletions are in {homes}"]


# Processes, containers and installs


def edit_record(m: Machine, change: Callable[[dict], None]) -> None:
    """Change each entry of the record, as an old or edited one would read."""
    record = json.loads(m.record_file.read_text(encoding="utf-8"))
    for entry in record["entries"]:
        change(entry)
    m.record_file.write_text(json.dumps(record), encoding="utf-8")


def python_command(code: str, *args: object) -> str:
    """A removal command as a person writes it: one line, its words quoted."""
    return shlex.join([sys.executable, "-c", code, *map(str, args)])


def record_install(m: Machine, path: Path, code: str = "import shutil, sys; shutil.rmtree(sys.argv[1])") -> Path:
    path.mkdir(parents=True, exist_ok=True)
    m.record("install", path, "--remove-command", python_command(code, path))
    return path


def clean_here(m: Machine, module: ModuleType, *changes: contextlib.AbstractContextManager) -> tuple[int, str]:
    """Run clean in this process, so that a case can stand in for a part of it."""
    said, before = io.StringIO(), os.getcwd()
    with contextlib.ExitStack() as stack:
        stack.callback(os.chdir, before)
        stack.enter_context(mock.patch.dict(os.environ, m.env, clear=True))
        for change in changes:
            stack.enter_context(change)
        stack.enter_context(contextlib.redirect_stdout(said))
        stack.enter_context(contextlib.redirect_stderr(said))
        code = module.main(["clean", DELIVERY])
    return code, said.getvalue()


def start_stubborn_process(m: Machine) -> subprocess.Popen:
    """A process that has made itself deaf to a polite request to end."""
    code = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('deaf', flush=True); time.sleep(300)"
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    m.processes.append(child)
    child.stdout.readline()
    child.stdout.close()
    return child


def calls_of(m: Machine) -> list[str]:
    path = m.bin / "calls"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def containers_of(m: Machine) -> list[str]:
    return [line.split()[1] for line in (m.bin / "containers").read_text(encoding="utf-8").splitlines()]


def ended(child: subprocess.Popen) -> bool:
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        return False
    return True


def case_clean_in_order() -> list[str]:
    """Everything a landed delivery used goes, what runs first and installs last."""
    with machine() as m:
        install, child = record_install(m, m.root / "installed-tool"), start_process(m)
        m.record("process", child.pid)
        scratch = record_scratch(m)
        tree, head = record_git(m)
        m.record("container", "sample")
        merge(m, "feat/sample", head)
        code, output = m.clean()
        order = ["process", "container", "worktree", "local-branch", "remote-branch", "scratch", "install"]
        went = [line.split()[1] for line in output.splitlines() if line.startswith("removed: ")]
        found = expect((code, output), 0) + ([] if went == order else [f"it removed in the order {went}"])
        found += expect_standing(m, tree, scratch, [])
        found += [] if ended(child) else ["the process still runs"]
        found += ["the install is still there"] if install.exists() else []
        found += [] if containers_of(m) == ["other"] else [f"the containers are {containers_of(m)}"]
        return found + expect(m.check(), 0, "in order") + expect(m.clean(), 0, *(f"gone: {kind} " for kind in order))


def case_stubborn_process() -> list[str]:
    """One that ignores the first signal gets the one nobody can ignore."""
    module, found = script_module(), []
    for clock in module.CLOCKS if Path("/proc/self/stat").exists() else ("ps",):
        with machine() as m:
            child = start_stubborn_process(m)
            m.record("process", child.pid)
            edit_record(m, lambda entry: entry.update(process_by(module, clock, child.pid)))
            short = mock.patch.object(module, "SIGNALS", tuple((number, 0.5 if number == signal.SIGTERM else 10) for number, _ in module.SIGNALS))
            found += [f"by {clock}: {problem}" for problem in expect(clean_here(m, module, short), 0, f"removed: process {child.pid}")]
            found += [] if ended(child) and child.returncode == -signal.SIGKILL else [f"by {clock}: it ended with {child.poll()}"]
    return found


def case_only_the_recorded_process() -> list[str]:
    """A neighbour, and one that has a recorded id with another start, run on."""
    module, found = script_module(), []
    for clock in module.CLOCKS if Path("/proc/self/stat").exists() else ("ps",):
        with machine() as m:
            own, reused, neighbour = start_process(m), start_process(m), start_process(m)
            m.record("process", own.pid)
            m.record("process", reused.pid)
            starts = {own.pid: process_by(module, clock, own.pid), reused.pid: {**process_by(module, clock, reused.pid), "started": "an earlier start"}}
            edit_record(m, lambda entry, starts=starts: entry.update(starts[entry["pid"]]))
            code, output = m.clean()
            problems = expect((code, output), 0, f"removed: process {own.pid}", f"gone: process {reused.pid}")
            problems += [] if ended(own) else ["the recorded process still runs"]
            problems += [f"process {child.pid} was ended" for child in (reused, neighbour) if child.poll() is not None]
            problems += ["it names a process nobody recorded"] if str(neighbour.pid) in output else []
            found += [f"by {clock}: {problem}" for problem in problems]
    return found


def case_identity_before_each_signal() -> list[str]:
    """The id is looked up again before each signal; once it is another's, none is sent.

    changes_at is the look from which the process has another start: the first
    is the one that decides whether anything is there to end.
    """
    module, found = script_module(), []
    wanted = {2: [], 4: [signal.SIGTERM], 99: [signal.SIGTERM, signal.SIGKILL]}
    for changes_at, signals in wanted.items():
        with machine() as m:
            child = start_stubborn_process(m)
            m.record("process", child.pid)
            entry, seen = entries_of(m)[0], []

            def look(pid: int, seen: list = seen, entry: dict = entry, limit: int = changes_at) -> tuple[str, str]:
                seen.append("look")
                return (entry["started"] if seen.count("look") < limit else "a later start"), "sample"

            def send(pid: int, number: int, seen: list = seen) -> None:
                seen.append((pid, number))

            changes = (
                mock.patch.object(module, "SIGNALS", tuple((number, 0) for number, _ in module.SIGNALS)),
                mock.patch.dict(module.STARTS, {entry["clock"]: look}),
                mock.patch.object(module.os, "kill", send),
            )
            clean_here(m, module, *changes)
            sent = [(index, item) for index, item in enumerate(seen) if item != "look"]
            if [item for _, item in sent] != [(child.pid, number) for number in signals]:
                found.append(f"another process from look {changes_at}: it sent {sent}")
            found += [f"signal {item} came after {seen[index - 1]}" for index, item in sent if seen[index - 1] != "look"]
    return found


def case_never_its_own_line() -> list[str]:
    """What the script runs under is not ended, however far up it is."""
    inner = "import subprocess, sys; sys.exit(subprocess.run(sys.argv[1:]).returncode)"
    outer = (
        "import os, subprocess, sys\n"
        "subprocess.run([*sys.argv[2:4], 'record', sys.argv[4], 'process', str(os.getpid())], check=True)\n"
        "sys.exit(subprocess.run([sys.executable, '-c', sys.argv[1], *sys.argv[2:4], 'clean', sys.argv[4]]).returncode)"
    )
    with machine() as m:
        command = [sys.executable, "-c", outer, inner, sys.executable, str(SCRIPT), DELIVERY]
        done = subprocess.run(command, cwd=m.root, env=m.env, capture_output=True, text=True, timeout=120)
        return expect((done.returncode, done.stdout + done.stderr), 1, "kept: process", "runs under it")


def case_no_group_is_signalled() -> list[str]:
    """An id that names a group, every process or the first one is refused outright.

    No signal leaves this case: were the refusal to break, the real one would
    end everything this user runs.
    """
    module, found, sent = script_module(), [], []
    with machine() as m:
        child = start_process(m)
        m.record("process", child.pid)
        for pid in (0, 1, -1, -child.pid):
            edit_record(m, lambda entry, pid=pid: entry.update(pid=pid))
            result = clean_here(m, module, mock.patch.object(module.os, "kill", lambda *signalled: sent.append(signalled)))
            found += [f"pid {pid}: {problem}" for problem in expect(result, 2, "damaged", f"pid {pid}")]
        found += [f"it sent {sent}"] if sent else []
    senders = {}
    for function in (node for node in ast.walk(ast.parse(SCRIPT.read_text(encoding="utf-8"))) if isinstance(node, ast.FunctionDef)):
        calls = {ast.unparse(node) for node in ast.walk(function) if isinstance(node, ast.Call) and ast.unparse(node.func).startswith(("os.kill", "signal."))}
        senders.update({function.name: calls} if calls else {})
    wanted = {"running": {"os.kill(pid, 0)"}, "signal_process": {"os.kill(entry['pid'], number)"}}
    return found + ([] if senders == wanted else [f"signals are sent by {senders}"])


def case_process_that_stays() -> list[str]:
    """It is reported, the rest goes on, and no folder it may be using is removed."""
    module, found = script_module(), []

    def refused(pid: int, number: int) -> None:
        if number:
            raise PermissionError(1, "Operation not permitted")

    def unreadable(pid: int) -> None:
        raise module.Undecided("its start could not be read")

    ways = {
        "after it was killed": lambda clock: mock.patch.object(module, "signal_process", lambda *_: None),
        "not permitted": lambda clock: mock.patch.object(module.os, "kill", refused),
        "its start could not be read": lambda clock: mock.patch.dict(module.STARTS, {clock: unreadable}),
    }
    for says, change in ways.items():
        with machine() as m:
            child = start_process(m)
            m.record("process", child.pid)
            m.record("container", "sample")
            tree, head = record_git(m)
            scratch, install = record_scratch(m), record_install(m, m.root / "installed-tool")
            merge(m, "feat/sample", head)
            short = mock.patch.object(module, "SIGNALS", tuple((number, 0.1) for number, _ in module.SIGNALS))
            kept = [f"kept: {kind} {path}: process {child.pid}" for kind, path in (("worktree", tree), ("scratch", scratch), ("install", install))]
            result = clean_here(m, module, short, change(entries_of(m)[0]["clock"]))
            problems = expect(result, 1, f"kept: process {child.pid}", says, "removed: container", "removed: remote-branch", *kept)
            problems += expect_standing(m, tree, scratch, ["worktree", "local-branch", "scratch"])
            problems += [] if install.exists() else ["the install is gone"]
            found += [f"{says}: {problem}" for problem in problems]
    return found


def case_container_that_stays() -> list[str]:
    """One that cannot be asked about, stopped or removed is kept, not gone."""
    found = []
    causes = {"down": "cannot reach the daemon", "refuse-stop": "cannot stop it", "refuse-rm": "cannot rm it", "ignore-rm": "still lists it"}
    for cause, says in causes.items():
        with machine() as m:
            m.record("container", "sample")
            tree, head = record_git(m)
            merge(m, "feat/sample", head)
            (m.bin / cause).touch()
            problems = expect(m.clean(), 1, "kept: container sample", says, f"kept: worktree {tree}: container sample")
            problems += [] if tree.exists() else ["the worktree it may use is gone"]
            (m.bin / cause).unlink()
            found += [f"{cause}: {problem}" for problem in problems + expect(m.clean(), 0, "removed: container", "removed: worktree")]
    with machine() as m:
        m.record("container", "sample")
        return found + expect(m.clean(PATH=str(m.folder("empty"))), 1, "kept: container sample", "docker could not run")


def case_only_the_recorded_container() -> list[str]:
    """Its full id is all the runtime is given, and nothing is forced or swept."""
    alike = CONTAINER[:-1] + "1"
    with machine() as m:
        set_containers(m, f"{CONTAINER} sample sample/app", f"{alike} sample-two two", f"{OTHER_CONTAINER} other other/app")
        m.record("container", "sample")
        (m.bin / "calls").unlink()
        found = expect(m.clean(), 0, "removed: container sample")
        found += [] if containers_of(m) == ["sample-two", "other"] else [f"the containers are {containers_of(m)}"]
        changes = [call for call in calls_of(m) if call.split()[0] not in ("ps", "inspect")]
        found += [] if changes == [f"stop {CONTAINER}", f"rm {CONTAINER}"] else [f"it ran {changes}"]
    with machine() as m:
        m.record("container", "sample")
        (m.bin / "auto-remove").touch()
        found += [f"removed by its stop: {problem}" for problem in expect(m.clean(), 0, "removed: container sample")]
        found += ["it was removed twice"] if f"rm {CONTAINER}" in calls_of(m) else []
    with machine() as m:
        m.record("container", "sample")
        for name in ("sample", "--all", CONTAINER[:12], ""):
            edit_record(m, lambda entry, name=name: entry.update(id=name))
            found += [f"id '{name}': {problem}" for problem in expect(m.clean(), 2, "damaged")]
        return found if containers_of(m) == ["sample", "other"] else [*found, "a container went by something else than its id"]


def case_image_stays() -> list[str]:
    """The image is not the delivery's to remove, whoever uses it, and is reported."""
    found = []
    reasons = {"sample/app": "also used by other", "other/app": "the record does not list it"}
    for image, reason in reasons.items():
        with machine() as m:
            set_containers(m, f"{CONTAINER} sample sample/app", f"{OTHER_CONTAINER} other {image}")
            m.record("container", "sample")
            found += [f"{image}: {problem}" for problem in expect(m.clean(), 0, "removed: container sample", "its image sample/app stays", reason)]
            found += [f"{image}: it ran {call}" for call in calls_of(m) if "image" in call.split() or "rmi" in call]
    return found


def case_shared_install() -> list[str]:
    """A store, an install with no command and one another delivery uses all stay."""
    found = []
    places = {
        ".npm/_cacache": "is a store that other work shares",
        ".npm/_cacache/content-v2": "is a store that other work shares",
        ".cargo": "is a store that other work shares",
        ".cache": "is a store that other work shares",
        "tools/linter": None,
    }
    for place, reason in places.items():
        with machine() as m:
            for store in (".npm/_cacache", ".cargo/registry"):
                (m.root / "home" / store).mkdir(parents=True)
            path = record_install(m, m.root / "home" / place)
            says = (f"kept: install {path}", reason) if reason else (f"removed: install {path}",)
            found += [f"{place}: {problem}" for problem in expect(m.clean(), 1 if reason else 0, *says)]
            found += [f"{place}: it {'is gone' if reason else 'stayed'}"] if path.exists() != bool(reason) else []
    with machine() as m:
        same = record_install(m, m.root / "same")
        record = json.loads(m.record_file.read_text(encoding="utf-8"))
        (m.state / "twin.json").write_text(json.dumps({**record, "delivery": "twin"}), encoding="utf-8")
        found += expect(m.clean(), 1, f"kept: install {same}", "twin recorded it")
    with machine() as m:
        plain = m.folder("plain")
        m.record("install", plain)
        found += expect(m.clean(), 1, f"kept: install {plain}", "no command that removes it")
        shared = record_install(m, m.root / "shared")
        (shared / "inner").mkdir()
        code, output = m.run("record", "another", "install", shared / "inner", "--remove-command", "tool")
        found += [] if code == 0 else [f"the second record was refused: {output}"]
        found += expect(m.clean(), 1, f"kept: install {shared}", "another recorded it")
        (m.state / "another.json").write_text("{", encoding="utf-8")
        found += expect(m.clean(), 1, f"kept: install {shared}", "another.json could not be read")
        return found if plain.exists() and shared.exists() else [*found, "a shared install is gone"]


def case_install_command() -> list[str]:
    """It runs as the words recorded, from an empty folder; short of success the install is kept."""
    module, found = script_module(), []
    words = ["a b", "$HOME", "; touch x", "*"]
    code = "import json, os, shutil, sys; json.dump([sys.argv[2:], os.listdir()], open(sys.argv[1] + '.said', 'w')); shutil.rmtree(sys.argv[1])"
    with machine() as m:
        path = m.folder("installed-tool")
        m.record("install", path, "--remove-command", python_command(code, path, *words))
        found += expect(m.clean(), 0, f"removed: install {path}")
        said = json.loads(Path(f"{path}.said").read_text(encoding="utf-8"))
        found += [] if said == [words, []] else [f"the command was given, and ran beside, {said}"]
    failures = {
        "the tool said no": python_command("import sys; sys.exit('the tool said no')"),
        "still there after": python_command("pass"),
        "could not run": "no-such-tool-here remove",
        "no answer in 1 seconds": python_command("import time; time.sleep(300)"),
    }
    for says, command in failures.items():
        with machine() as m:
            path = m.folder("installed-tool")
            m.record("install", path, "--remove-command", command)
            limit = mock.patch.object(module, "CHANGE_TIMEOUT_SECONDS", 1)
            found += [f"{says}: {problem}" for problem in expect(clean_here(m, module, limit), 1, f"kept: install {path}", says)]
    return found


def case_guards_install() -> list[str]:
    """No command runs on a place that holds more than the install."""
    with machine() as m:
        tree, _ = record_git(m)
        beside = m.worktree("beside", m.folder("holder"))
        (m.root / "elsewhere" / "inner").mkdir(parents=True)
        (m.root / "way").symlink_to(m.root / "elsewhere")
        wide, held, moved = "too wide", "is inside it", "leads somewhere else"
        paths = {m.root / "home": wide, m.state: wide, m.root: wide, m.repo: held, beside.parent: held, tree: held, m.root / "way" / "inner": moved}
        command = shlex.split(python_command("import pathlib, sys; pathlib.Path(sys.argv[1]).touch()", m.root / "ran"))
        record = json.loads(m.record_file.read_text(encoding="utf-8"))
        record["entries"] += ({"kind": "install", "path": str(path), "remove_command": command} for path in paths)
        m.record_file.write_text(json.dumps(record), encoding="utf-8")
        code, output = m.clean()
        found = expect((code, output), 1, *(f"kept: install {path}: " for path in paths))
        for path, why in paths.items():
            found += [f"it does not say '{why}': {line}" for line in output.splitlines() if line.startswith(f"kept: install {path}: ") and why not in line]
        return [*found, "a command ran"] if (m.root / "ran").exists() else found


def case_stopped_midway() -> list[str]:
    """Cancelled, blocked or abandoned: what runs and installs go, unmerged work stays."""
    states = {
        "the forge has no merged pull request": lambda m, head: None,
        "the forge has no merged pull request for": lambda m, head: add_pull(m, "feat/sample", "CLOSED", head),
        "is still open": lambda m, head: add_pull(m, "feat/sample", "OPEN", head),
    }
    found = []
    for says, arrange in states.items():
        with machine() as m:
            tree, head = record_git(m)
            scratch, install, child = record_scratch(m), record_install(m, m.root / "installed-tool"), start_process(m)
            m.record("process", child.pid)
            m.record("container", "sample")
            arrange(m, head)
            result = m.clean()
            where = [f"worktree {tree}: ", f"local-branch feat/sample in {m.repo}: ", f"remote-branch origin/feat/sample at {m.remote}: "]
            problems = expect(result, 1, "removed: process", "removed: container", "removed: install", *(f"kept: {place}" for place in where))
            problems += [f"no reason for {line}" for line in result[1].splitlines() if line.startswith(("kept: worktree", "kept: local", "kept: remote")) and says not in line]
            problems += expect_standing(m, tree, scratch, KINDS[:4])
            problems += [] if ended(child) and not install.exists() and containers_of(m) == ["other"] else ["what is safe to remove is still there"]
            problems += [] if m.git("rev-parse", "feat/sample") == head else ["the unmerged commit is not on its branch"]
            code, output = m.check()
            problems += expect((code, output), 1, "left: worktree") + [f"check names a {kind}" for kind in ("process", "container") if f"left: {kind}" in output]
            found += [f"{says}: {problem}" for problem in problems]
    return found


def case_runs_in_ci() -> list[str]:
    path = Path(__file__).resolve().relative_to(WORKFLOW.parents[2]).as_posix()
    return [] if f"run: python3 {path}" in WORKFLOW.read_text(encoding="utf-8") else [f"validate.yml does not run {path}"]


CASES = [
    ("record stores the seven kinds (#652/AC-1)", case_records_seven_kinds),
    ("a record is per delivery and outside the repository (#652/AC-1)", case_records_stay_apart),
    ("the record's folder defaults to the user's state folder (#652/AC-1)", case_default_home),
    ("record refuses what is not there or too wide (#652/AC-1)", case_refuses_what_is_not_there),
    ("records written at once are all kept (#652/AC-1)", case_parallel_records),
    ("a remote's login never enters the record (#652/AC-1)", case_no_login_in_the_record),
    ("check names each leftover until none is left (#652/AC-2)", case_check_names_each_leftover),
    ("a worktree deleted by hand leaves its git entry (#652/AC-2)", case_stale_admin_entry),
    ("a record that cannot be read fails the check (#652/AC-2)", case_record_unreadable),
    ("what cannot be asked is unknown, not gone (#652/AC-2)", case_unknown_is_not_gone),
    ("a folder that cannot be read is unknown, not gone (#652/AC-2)", case_unreadable_folder),
    ("a leftover and an unknown are both named (#652/AC-2)", case_leftover_and_unknown),
    ("the check reads the recorded repository inside a git hook (#652/AC-2)", case_inside_a_git_hook),
    ("an ended process its parent has not reaped is gone (#652/AC-2)", case_ended_unreaped),
    ("what the record does not list is not named (#652/AC-3)", case_unlisted_is_silent),
    ("a branch with a similar name is not the recorded one (#652/AC-3)", case_similar_names),
    ("a process that reuses a recorded id is not named (#652/AC-3)", case_reused_pid),
    ("a process that becomes another program is still named (#652/AC-3)", case_program_changed),
    ("the ps identity tells processes apart in any time zone (#652/AC-3)", case_ps_identity),
    ("a worktree is the delivery's only under the declared folder (#652/AC-4)", case_worktree_owner),
    ("the host's worktree does not fail the check (#652/AC-4)", case_host_worktree_is_the_hosts),
    ("a worktree's outputs are named, inside it (#652/AC-4)", case_outputs),
    ("clean leaves nothing of a landed delivery (#653/AC-1)", case_clean_landed),
    ("clean takes a branch that is behind its merged head (#653/AC-1)", case_clean_behind),
    ("clean clears the entry of a worktree deleted by hand (#653/AC-1)", case_clean_stale_entry),
    ("clean deletes a remote branch once, or not at all (#653/AC-2)", case_clean_remote_once),
    ("clean keeps uncommitted work (#653/AC-3)", case_clean_uncommitted),
    ("clean keeps commits the forge did not merge (#653/AC-3)", case_clean_unpushed),
    ("clean keeps new work under a merged name (#653/AC-3)", case_clean_reused_name),
    ("clean keeps a worktree with no branch (#653/AC-3)", case_clean_detached),
    ("a branch that moved after it was examined stays (#653/AC-3)", case_clean_moved_meanwhile),
    ("clean leaves alone what is not recorded (#653/AC-4)", case_clean_only_recorded),
    ("clean leaves the host's worktree (#653/AC-4)", case_clean_host),
    ("clean never deletes the trunk (#653/AC-4)", case_clean_never_the_trunk),
    ("clean pushes only to the recorded address (#653/AC-4)", case_clean_other_push_address),
    ("clean removes only a scratch folder's own path (#653/AC-4)", case_clean_guards_scratch),
    ("clean waits for a merge confirmed on trunk (#653/AC-5)", case_clean_waits_for_the_merge),
    ("a scratch folder waits for the merge too (#653/AC-5)", case_clean_scratch_needs_a_landing),
    ("clean without a record is refused (#653/AC-5)", case_clean_without_a_record),
    ("each git deletion is in one named function (#653/AC-6)", case_deletions_have_one_home),
    ("a file that was never committed is kept as it was (#657/AC-1)", case_keeps_never_committed),
    ("a name that is not UTF-8 is not lost sight of (#657/AC-1)", case_keeps_undecodable_name),
    ("a repository inside the worktree keeps it (#657/AC-1)", case_keeps_inner_repository),
    ("what git would remove only by force is kept (#657/AC-1)", case_keeps_what_git_forces),
    ("a folder that cannot be read keeps the worktree (#657/AC-1)", case_keeps_what_cannot_be_read),
    ("git's own check comes after the script's (#657/AC-1)", case_removal_looks_again),
    ("nothing is forced, swept or checked out (#657/AC-1)", case_nothing_forced),
    ("recorded outputs do not stop the removal (#657/AC-2)", case_outputs_do_not_stop_it),
    ("only what is in a recorded output is exempt (#657/AC-2)", case_only_outputs_are_exempt),
    ("an edited output exempts nothing (#657/AC-2)", case_edited_outputs),
    ("an output that is a link leads to no deletion (#657/AC-2)", case_output_is_a_link),
    ("the disk decides which spelling is the output (#657/AC-2)", case_output_spelled_otherwise),
    ("a kept worktree lists its files and the four choices (#657/AC-3)", case_kept_offers_the_choices),
    ("a worktree outside the declared folder is not the delivery's (#657/AC-4)", case_only_the_deliverys_worktree),
    ("one that only looks stale is reported and left (#657/AC-4)", case_stale_is_not_enough),
    ("what replaced the worktree is not removed (#657/AC-4)", case_folder_replaced),
    ("clean started inside the worktree removes it (#657/AC-5)", case_cleaned_from_inside),
    ("only the worktree's own git entry is cleared (#657/AC-5)", case_only_its_own_entry),
    ("clean goes from what runs to installs and leaves nothing (#654/AC-1)", case_clean_in_order),
    ("a process that ignores the first signal is ended (#654/AC-1)", case_stubborn_process),
    ("a process that stays is reported and keeps the folders (#654/AC-1)", case_process_that_stays),
    ("a container that stays is reported and keeps the folders (#654/AC-1)", case_container_that_stays),
    ("a process not recorded, or with a reused id, runs on (#654/AC-2)", case_only_the_recorded_process),
    ("the identity is looked up before each signal (#654/AC-2)", case_identity_before_each_signal),
    ("clean never ends what it runs under (#654/AC-2)", case_never_its_own_line),
    ("no group and no first process is signalled (#654/AC-2)", case_no_group_is_signalled),
    ("only the recorded container goes, by its full id (#654/AC-3)", case_only_the_recorded_container),
    ("a container's image stays, with the reason (#654/AC-3)", case_image_stays),
    ("an install that other work may share stays (#654/AC-3)", case_shared_install),
    ("an install goes only by its recorded command (#654/AC-3)", case_install_command),
    ("no removal command runs on a wider place (#654/AC-3)", case_guards_install),
    ("a delivery that stopped midway keeps its unmerged work (#654/AC-4)", case_stopped_midway),
    ("the validate workflow runs these tests (#652/AC-5)", case_runs_in_ci),
]


def main() -> int:
    failed = 0
    for name, case in CASES:
        try:
            problems = case()
        except (AssertionError, AttributeError, OSError, subprocess.SubprocessError) as error:
            problems = [f"{type(error).__name__}: {error}"]
        if not problems:
            print(f"ok    {name}")
            continue
        failed += 1
        print(f"FAIL  {name}")
        for problem in problems:
            print(f"        {problem}")
    print()
    if failed:
        print(f"{failed} of {len(CASES)} cases failed.")
        return 1
    print(f"{len(CASES)} cases passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
