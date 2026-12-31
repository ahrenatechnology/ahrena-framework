#!/usr/bin/env python3
"""Tests for delivery-cleanup.py.

Every case builds its own machine in a temporary folder: a repository with a
bare repository as its remote, a home folder, a state folder for the records
and a stub container command on PATH. The stub is a link to fixtures/docker,
because a temporary folder may be mounted so that nothing in it can run. The
script runs as a subprocess on that machine, so the exit status and the message
are what is tested. No case reads or writes the real state folder, and every
process a case starts is ended before it returns.

The behaviour is pinned against the criteria of #652:

    #652/AC-1  record stores each of the seven kinds, per delivery, outside
               the repository, a process with what tells it from a later one
    #652/AC-2  check names each recorded thing still there and exits non-zero,
               and exits 0 when none is
    #652/AC-3  check says nothing of what the record does not list
    #652/AC-4  a worktree entry says who created it and names its outputs
    #652/AC-5  these tests run in the validate workflow

Usage:
    python3 engineering/quality/skills/leaving-the-machine-in-order/scripts/test-delivery-cleanup.py
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "delivery-cleanup.py"
WORKFLOW = HERE.parents[4] / ".github" / "workflows" / "validate.yml"
DELIVERY = "652-sample"
KINDS = ["worktree", "local-branch", "remote-branch", "scratch", "install", "container", "process"]
CONTAINER = "c0ffee" + "0" * 58
OTHER_CONTAINER = "decade" + "0" * 58

DOCKER_STUB = HERE / "fixtures" / "docker"


class Machine:
    """One temporary machine and the commands a case runs on it."""

    def __init__(self, root: Path) -> None:
        self.root = root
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
        self.git("init", "-q", "--bare", str(self.remote))
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "start")
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "origin", "main")
        (self.bin / "docker").symlink_to(DOCKER_STUB)
        if not os.access(self.bin / "docker", os.X_OK):
            raise AssertionError(f"{DOCKER_STUB} cannot run here, and the real docker is not to be asked")
        set_containers(self, f"{CONTAINER} sample", f"{OTHER_CONTAINER} other")

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(self.repo), *args], env=self.env, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def run(self, *args: object, **env: str) -> tuple[int, str]:
        command = [sys.executable, str(SCRIPT), *map(str, args)]
        done = subprocess.run(command, cwd=self.root, env={**self.env, **env}, capture_output=True, text=True, timeout=120)
        return done.returncode, done.stdout + done.stderr

    def record(self, *args: object) -> None:
        code, output = self.run("record", DELIVERY, *args)
        if code != 0:
            raise AssertionError(f"record {' '.join(map(str, args))} exited {code}: {output.strip()}")

    def check(self, **env: str) -> tuple[int, str]:
        return self.run("check", DELIVERY, **env)

    def worktree(self, name: str, folder: Path | None = None) -> Path:
        path = (folder or self.repo / ".claude" / "worktrees") / name
        self.git("worktree", "add", "-q", "-b", f"feat/{name}", str(path))
        return path

    def folder(self, name: str) -> Path:
        path = self.root / name
        path.mkdir()
        return path


def set_containers(m: Machine, *lines: str) -> None:
    """Make these the containers the stub knows, one 'id name' a line."""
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
    ("the validate workflow runs these tests (#652/AC-5)", case_runs_in_ci),
]


def main() -> int:
    failed = 0
    for name, case in CASES:
        try:
            problems = case()
        except (AssertionError, OSError, subprocess.SubprocessError) as error:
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
