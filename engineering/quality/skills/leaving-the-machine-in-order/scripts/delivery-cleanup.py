#!/usr/bin/env python3
"""What a delivery created on this machine: record it, clean it, check it is gone.

A delivery ends at the merge, and what it used stays: worktrees, branches,
scratch folders, installs, containers, processes. Whoever creates one of them
records it here, and the check compares the record with the machine.

    record   writes down one thing the delivery just created
    clean    ends the recorded processes and containers, removes the worktrees,
             branches and scratch folders whose merge is on trunk, then installs
    check    names each recorded thing that is still there

`record` takes only a thing that exists, because a mistyped name would later
read as gone. Recording the same thing again replaces its entry; a worktree
keeps the outputs named before.

`check` prints one line per thing: `left:` when it is still there, `unknown:`
when the machine, the remote or the container runtime could not be asked, and
`host:` for a worktree the host created, which is the host's to remove and
fails nothing. What the record does not list is never mentioned.

`clean` goes through processes, containers, worktrees, local branches, remote
branches, scratch folders and installs, and prints `removed:`, `gone:` for what
was not there any more, `host:`, or `kept:` with the reason. One thing that is
kept does not stop the next, except that a process or container that is kept
keeps every worktree, scratch folder and install too: nothing tells which of
them it uses. For a delivery that stopped before its merge the same run ends
what runs, removes its installs, and says where each kept worktree and branch is.

A worktree, branch or scratch folder is removed only when all of this holds:

    the merge    the forge names a merged pull request of the branch, from the
                 same repository, whose merge commit is on the remote's trunk
                 as just fetched, and none that is open. A squash leaves the
                 branch itself off trunk, so the merge commit is what is looked
                 for there
    its commits  the thing's own commit is the head that pull request merged,
                 or an ancestor of it. Commits made later, or under a name used
                 before, are not covered
    its place    a worktree sits under the folder the framework declares for
                 them, and its folder is still that worktree, with no other
                 worktree in it
    its files    a worktree has no change and no file that was never committed,
                 ignored by git or not, because nothing tells who wrote it. A
                 repository inside it counts as such a file. Only what is in a
                 recorded output is not looked at and goes with the worktree, a
                 repository fetched there included; a tracked file changed in
                 an output still counts. A submodule keeps the worktree, which
                 git would then remove only by force
    a scratch    every recorded branch has landed, and the path still passes
                 what `record` asked of it, is reached through no link, and
                 holds no repository or worktree of the delivery's repositories

Nothing is forced: a branch is deleted only while it is still at the commit
examined, and a branch checked out somewhere stays. The forge is asked through
`gh`, at the address the record has for the remote. The record stays, so that
`check` can confirm the result.

What runs and what was installed needs no merge, and goes under conditions of
its own:

    a process    its id and start are looked up right before each signal, a
                 polite one first and, if it is still there seconds later, one
                 it cannot ignore. One signal goes to one process: what it
                 started itself is ended only if it was recorded too. The
                 script and what it runs under are never signalled
    a container  it is stopped and removed by its full id. Its image stays, and
                 is reported with who else uses it; so do its volumes
    an install   the record has the command that removes it. The command runs
                 as the recorded words, with no shell, from an empty folder and
                 with a time limit; the path has to be gone after it. What is
                 or holds a package manager's store, what another delivery
                 recorded, and a path that holds a worktree or repository of
                 the delivery stay

Between the look at a process and the signal there is a moment in which it could
end and another get its id. Through ps, a process given the id within the same
second as the recorded start cannot be told from it, and would be ended. A store
is known by its usual place in the home folder; one that a setting moved
elsewhere is not recognised. What a removal command does beyond its path is not
checked, and what it started may outlive the time limit.

A worktree kept for its files is reported with their names, never their
contents, and with the four choices: commit them, move them to the main
checkout, delete them, or leave them. The script takes none of them. A worktree
that nobody recorded and whose folder is gone is reported as `other:`, since
looking stale does not make it the delivery's, and no entry but the recorded
worktree's own is cleared from git.

Between the look at the files and the removal there is a moment. Git looks once
more at the start of the removal and refuses a change or an untracked file that
came meanwhile. It does not see a file that git ignores, one in an output, or
anything written once it has begun to delete: such a file goes with the
worktree. End what writes there first.

The record is one JSON file per delivery, `<home>/<delivery>.json`, readable by
its owner alone. `<home>` is `$AHRENA_DELIVERY_HOME`, else
`$XDG_STATE_HOME/ahrena-deliveries`, else `~/.local/state/ahrena-deliveries`,
and it may not be inside the repository or the folder being recorded. It holds
`schema`, `delivery` and `entries`; each entry has its `kind` and:

    worktree        path, repository, created_by (delivery or host), outputs:
                    the build and dependency folders in it, relative to it
    local-branch    repository, name, tip when recorded, remote and remote_url
                    (both empty when the repository has no such remote)
    remote-branch   the same, tip being the one the remote had
    scratch         path
    install         path, remove_command: the words of the command that removes
                    it, empty when none was given
    container       runtime (docker or podman), id in full, name
    process         pid and started, which together are the process; clock, how
                    started was read; command, a label for the report

`repository` is the absolute path of the common git directory, which outlives
the worktree the command ran in. An address keeps no login.

A process that execs keeps its pid and its start and changes its command, so
the command is never compared. Through ps the start has a resolution of one
second: a later process given the same pid within that second would be named as
left, which errs towards reporting.

Usage:
    python3 delivery-cleanup.py record DELIVERY worktree PATH --created-by delivery|host [--output FOLDER]...
    python3 delivery-cleanup.py record DELIVERY local-branch NAME [--repository PATH] [--remote NAME]
    python3 delivery-cleanup.py record DELIVERY remote-branch NAME [--repository PATH] [--remote NAME]
    python3 delivery-cleanup.py record DELIVERY scratch PATH
    python3 delivery-cleanup.py record DELIVERY install PATH [--remove-command COMMAND]
    python3 delivery-cleanup.py record DELIVERY container NAME_OR_ID [--runtime docker|podman]
    python3 delivery-cleanup.py record DELIVERY process PID
    python3 delivery-cleanup.py clean DELIVERY
    python3 delivery-cleanup.py check DELIVERY

Exit status: 0 recorded, or nothing is left; 1 something is left, or was kept;
2 refused, or something could not be decided and nothing is known to be left.
Standard library only; macOS and Linux.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import functools
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

SCHEMA = 1
WORKTREE_DIR = Path(".claude/worktrees")
"""Where the framework creates its worktrees, relative to the repository's root."""

DELIVERY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
LOGIN = re.compile(r"(?<=://)[^/@]*@")
MAX_PID = 2**31 - 1
COMMIT = re.compile(r"[0-9a-f]{40,64}")
CONTAINER_ID = re.compile(r"[0-9a-f]{64}")
TIMEOUT_SECONDS = 60
CHANGE_TIMEOUT_SECONDS = 900
"""For what changes something: stopping a removal halfway leaves half a folder."""

SIGNALS = ((signal.SIGTERM, 10), (signal.SIGKILL, 10))
"""What a process is sent, and the seconds it then has to end."""

LOOK_AGAIN_SECONDS = 0.1
CACHES = (".cache", "Library/Caches")
STORES = (
    ".npm/_cacache",
    ".pnpm-store",
    ".local/share/pnpm/store",
    "Library/pnpm/store",
    ".cache/yarn",
    ".yarn/berry/cache",
    "Library/Caches/Yarn",
    ".bun/install/cache",
    ".cache/pip",
    "Library/Caches/pip",
    ".cache/uv",
    ".cargo/registry",
    ".cargo/git",
    ".cache/go-build",
    "Library/Caches/go-build",
    "go/pkg/mod",
    ".m2/repository",
    ".gradle/caches",
    ".nuget/packages",
    ".cache/Homebrew",
    "Library/Caches/Homebrew",
)
"""Where package managers keep what every project shares, in the home folder."""

PULLS_ASKED = 100
FILES_NAMED = 20
SUBMODULE = "160000"
"""The mode git's index gives a submodule."""

RUNTIMES = ("docker", "podman")
OWNERS = ("delivery", "host")
CLOCKS = ("proc", "ps")

BRANCH_FIELDS = {"repository": str, "name": str, "remote": str, "remote_url": str, "tip": str}
FIELDS: dict[str, dict[str, type]] = {
    "worktree": {"path": str, "repository": str, "created_by": str, "outputs": list},
    "local-branch": BRANCH_FIELDS,
    "remote-branch": BRANCH_FIELDS,
    "scratch": {"path": str},
    "install": {"path": str, "remove_command": list},
    "container": {"runtime": str, "id": str, "name": str},
    "process": {"pid": int, "command": str, "started": str, "clock": str},
}
CHOICES = {"created_by": OWNERS, "runtime": RUNTIMES, "clock": CLOCKS}
IDENTITY = {
    "worktree": ("path",),
    "local-branch": ("repository", "name"),
    "remote-branch": ("repository", "remote", "name"),
    "scratch": ("path",),
    "install": ("path",),
    "container": ("runtime", "id"),
    "process": ("pid",),
}


class Undecided(Exception):
    """The question has no answer: a refused input, or something that could not be asked."""


def attempt(
    command: list[str], env: dict[str, str] | None = None, patience: int = TIMEOUT_SECONDS, folder: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a command to its end, whatever its exit status.

    Its output is decoded as file names are, so a name that is not UTF-8 or has
    a carriage return still leads to its file.
    """
    try:
        done = subprocess.run(command, env=env, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=patience)
    except subprocess.TimeoutExpired:
        raise Undecided(f"{command[0]} gave no answer in {patience} seconds") from None
    except OSError as error:
        raise Undecided(f"{command[0]} could not run: {error.strerror}") from None
    return subprocess.CompletedProcess(command, done.returncode, os.fsdecode(done.stdout), os.fsdecode(done.stderr))


def answer_of(done: subprocess.CompletedProcess[str]) -> str:
    """The output of a command that has to succeed for its answer to count."""
    if done.returncode != 0:
        said = LOGIN.sub("", done.stderr.strip()) or f"exit {done.returncode}"
        raise Undecided(f"{done.args[0]}: {said.splitlines()[0]}")
    return done.stdout


def ask(command: list[str], env: dict[str, str] | None = None) -> str:
    return answer_of(attempt(command, env))


def try_git(folder: str | Path, *args: str, patience: int = TIMEOUT_SECONDS) -> subprocess.CompletedProcess[str]:
    """Git on one folder, whatever repository a calling git hook has set."""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
    return attempt(["git", "-C", str(folder), *args], {**env, "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0"}, patience)


def git(folder: str | Path, *args: str) -> str:
    return answer_of(try_git(folder, *args))


def names_from(folder: str, *args: str) -> list[str]:
    """What git lists with -z. It skips a folder it cannot open with a warning only, so a warning is no answer."""
    done = try_git(folder, *args)
    listed = answer_of(done)
    if done.stderr.strip():
        raise Undecided(f"git: {done.stderr.strip().splitlines()[0]}")
    return [name for name in listed.split("\0") if name]


def root_of(repository: str) -> Path:
    """The main checkout of a common git directory; a bare repository is its own."""
    path = Path(repository)
    return path.parent if path.name == ".git" else path


def git_in(repository: str, *args: str) -> str:
    return git(root_of(repository), f"--git-dir={repository}", *args)


def change_in(repository: str, *args: str) -> None:
    """A git command that changes something, given the time to finish it.

    Git's own tidying up is off: after a fetch it may clear the entries of every
    worktree whose folder is gone, whoever they belong to.
    """
    untidied = ("-c", "gc.auto=0", "-c", "maintenance.auto=false")
    answer_of(try_git(root_of(repository), f"--git-dir={repository}", *untidied, *args, patience=CHANGE_TIMEOUT_SECONDS))


def repository_of(folder: str) -> str:
    common = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("\n")
    return str(Path(common).resolve())


def exists(path: str | Path) -> bool:
    """Whether something is at the path; a folder that cannot be read is no answer."""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as error:
        raise Undecided(f"{path} could not be read: {error.strerror}") from None
    return True


def holds(folder: Path, inner: Path) -> bool:
    """Whether inner is the folder or inside it, inner's end existing or not.

    The folders on disk are compared, not their names: a disk that ignores case,
    as a Mac's usually does, has many spellings of one folder.
    """
    return folder.exists() and any(part.exists() and part.samefile(folder) for part in (inner, *inner.parents))


# The record


def home() -> Path:
    explicit = os.environ.get("AHRENA_DELIVERY_HOME")
    if explicit:
        return Path(explicit).expanduser().resolve()
    state = os.environ.get("XDG_STATE_HOME")
    base = Path(state).expanduser() if state else Path.home() / ".local" / "state"
    return (base / "ahrena-deliveries").resolve()


def file_of(delivery: str) -> Path:
    if not DELIVERY.fullmatch(delivery):
        raise Undecided(f"'{delivery}' is not a delivery name: letters, digits, dot, dash and underscore, 128 at most")
    return home() / f"{delivery}.json"


def entry_problem(entry: object) -> str | None:
    """What keeps an entry from being read, or None."""
    if not isinstance(entry, dict) or entry.get("kind") not in FIELDS:
        return "an entry has no known kind"
    for field, wanted in FIELDS[entry["kind"]].items():
        value = entry.get(field)
        if type(value) is not wanted:
            return f"a {entry['kind']} entry has no usable {field}"
        if wanted is list and not all(isinstance(item, str) for item in value):
            return f"a {entry['kind']} entry has {field} that are not all text"
        if field in CHOICES and value not in CHOICES[field]:
            return f"a {entry['kind']} entry has {field} '{value}'"
    if entry["kind"] == "process" and not 1 < entry["pid"] <= MAX_PID:
        return f"a process entry has pid {entry['pid']}"
    if entry["kind"] == "container" and not CONTAINER_ID.fullmatch(entry["id"]):
        return f"a container entry has id '{entry['id']}'"
    return None


def load(delivery: str) -> dict:
    path = file_of(delivery)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Undecided(f"no record of delivery {delivery} in {path.parent}") from None
    except (OSError, ValueError) as error:
        raise Undecided(f"the record {path} could not be read: {error}") from None
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        raise Undecided(f"the record {path} is not of schema {SCHEMA}")
    if record.get("delivery") != delivery:
        raise Undecided(f"the record {path} belongs to delivery {record.get('delivery')}")
    if not isinstance(record.get("entries"), list):
        raise Undecided(f"the record {path} has no entries")
    for entry in record["entries"]:
        problem = entry_problem(entry)
        if problem:
            raise Undecided(f"the record {path} is damaged: {problem}")
    return record


@contextlib.contextmanager
def locked(folder: Path) -> Iterator[None]:
    """One writer at a time, so agents recording at once lose nothing."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def save(path: Path, record: dict) -> None:
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".writing-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(record, out, ensure_ascii=False, indent=2)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def add(delivery: str, entry: dict) -> None:
    """Write the entry, in the place of the one that names the same thing."""
    path = file_of(delivery)

    def identity(item: dict) -> list:
        return [item["kind"], *(item[key] for key in IDENTITY[item["kind"]])]

    with locked(path.parent):
        record = load(delivery) if exists(path) else {"schema": SCHEMA, "delivery": delivery, "entries": []}
        entries = record["entries"]
        same = [index for index, item in enumerate(entries) if identity(item) == identity(entry)]
        if not same:
            entries.append(entry)
        else:
            if entry["kind"] == "worktree":
                entry["outputs"] = sorted({*entries[same[0]]["outputs"], *entry["outputs"]})
            entries[same[0]] = entry
        save(path, record)


# Processes


def proc_start(pid: int) -> tuple[str, str] | None:
    """Start and command from Linux's /proc, or None once the process has ended.

    The start is counted from the machine's boot, so it needs the boot's own id
    and does not move when the wall clock is corrected.
    """
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
    except (FileNotFoundError, ProcessLookupError):
        if running(pid):
            raise Undecided(f"process {pid} is running and /proc does not show it") from None
        return None
    except OSError as error:
        raise Undecided(f"process {pid} could not be read: {error.strerror}") from None
    before, _, after = stat.rpartition(")")
    fields = after.split()
    return None if fields[0] in "ZX" else (f"{boot}:{fields[19]}", before.partition("(")[2])


def ps_start(pid: int) -> tuple[str, str] | None:
    """Start and command from ps, where there is no /proc, or None once ended."""
    if not running(pid):
        return None
    env = {**os.environ, "LC_ALL": "C", "TZ": "UTC0"}
    try:
        words = ask(["ps", "-o", "stat=", "-o", "lstart=", "-o", "comm=", "-p", str(pid)], env).split()
    except Undecided:
        if running(pid):
            raise
        return None
    if not words or words[0].startswith("Z"):
        return None
    if len(words) < 7:
        raise Undecided(f"ps gave no start time for process {pid}")
    return " ".join(words[1:6]), " ".join(words[6:])


STARTS: dict[str, Callable[[int], tuple[str, str] | None]] = {"proc": proc_start, "ps": ps_start}


def running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# What to record


def recordable_path(given: str) -> str:
    """The absolute path of a thing that exists; a link stays the link itself."""
    path = Path(os.path.abspath(Path(given).expanduser()))
    path = path.parent.resolve() / path.name
    if not exists(path):
        raise Undecided(f"nothing is at {path}")
    for held in (Path.home().resolve(), home()):
        if holds(path, held):
            raise Undecided(f"{path} is too wide to belong to a delivery: {held} is inside it")
    return str(path)


def recordable_repository(folder: str) -> str:
    repository = repository_of(folder)
    if holds(root_of(repository), home()):
        raise Undecided(f"the record's folder {home()} is inside the repository {root_of(repository)}")
    return repository


def output_of(tree: Path, given: str) -> str:
    """An output folder relative to its worktree."""
    inside = Path(os.path.normpath(tree / given))
    if inside == tree or not inside.is_relative_to(tree):
        raise Undecided(f"the output '{given}' is not a folder inside {tree}")
    return inside.relative_to(tree).as_posix()


def declared_folder(repository: str) -> Path:
    return root_of(repository) / WORKTREE_DIR


def worktree_entry(args: argparse.Namespace) -> dict:
    tree = Path(recordable_path(args.path)).resolve()
    repository = recordable_repository(str(tree))
    own = Path(git(tree, "rev-parse", "--absolute-git-dir").rstrip("\n")).resolve()
    top = Path(git(tree, "rev-parse", "--show-toplevel").rstrip("\n")).resolve()
    if top != tree or str(own) == repository:
        raise Undecided(f"{tree} is not the root of a linked worktree")
    declared = declared_folder(repository)
    if args.created_by == "delivery" and declared not in tree.parents:
        raise Undecided(f"a worktree the delivery creates goes under {declared}, and {tree} does not; --created-by host if the host made it")
    outputs = sorted({output_of(tree, given) for given in args.output})
    return {"path": str(tree), "repository": repository, "created_by": args.created_by, "outputs": outputs}


def local_tip(repository: str, name: str) -> str | None:
    listed = git_in(repository, "for-each-ref", "--format=%(objectname) %(refname)", f"refs/heads/{name}")
    return tip_in(listed, name)


def remote_tip(repository: str, remote: str, name: str) -> str | None:
    return tip_in(git_in(repository, "ls-remote", "--heads", remote, f"refs/heads/{name}"), name)


def tip_in(listed: str, name: str) -> str | None:
    """The commit of exactly this branch; git also lists names it is a part of."""
    for line in listed.splitlines():
        tip, ref = line.split(maxsplit=1)
        if ref == f"refs/heads/{name}":
            return tip
    return None


def address_of(repository: str, remote: str) -> str:
    return LOGIN.sub("", git_in(repository, "remote", "get-url", remote).rstrip("\n"))


def branch_entry(args: argparse.Namespace) -> dict:
    repository = recordable_repository(args.repository)
    remote = args.remote or "origin"
    known = remote in git_in(repository, "remote").splitlines()
    if not known and (args.remote or args.kind == "remote-branch"):
        raise Undecided(f"{root_of(repository)} has no remote '{remote}'")
    remote, address = (remote, address_of(repository, remote)) if known else ("", "")
    if args.kind == "local-branch":
        tip = local_tip(repository, args.name)
    else:
        tip = remote_tip(repository, remote, args.name)
    if tip is None:
        raise Undecided(f"there is no {args.kind} '{args.name}' in {remote if args.kind == 'remote-branch' else root_of(repository)}")
    return {"repository": repository, "name": args.name, "remote": remote, "remote_url": address, "tip": tip}


def scratch_entry(args: argparse.Namespace) -> dict:
    return {"path": recordable_path(args.path)}


def install_entry(args: argparse.Namespace) -> dict:
    try:
        words = shlex.split(args.remove_command or "")
    except ValueError as error:
        raise Undecided(f"the remove command cannot be read: {error}") from None
    return {"path": recordable_path(args.path), "remove_command": words}


def container_entry(args: argparse.Namespace) -> dict:
    found = ask([args.runtime, "inspect", "--type", "container", "--format", "{{.Id}} {{.Name}}", args.name]).split()
    if len(found) != 2 or not CONTAINER_ID.fullmatch(found[0]):
        raise Undecided(f"{args.runtime} gave no id and name for container {args.name}")
    return {"runtime": args.runtime, "id": found[0], "name": found[1].lstrip("/")}


def process_entry(args: argparse.Namespace) -> dict:
    if not 1 < args.pid <= MAX_PID:
        raise Undecided(f"{args.pid} is not the pid of a process a delivery starts")
    clock = "proc" if Path("/proc/self/stat").exists() else "ps"
    found = STARTS[clock](args.pid)
    if found is None:
        raise Undecided(f"no process {args.pid} is running")
    return {"pid": args.pid, "command": found[1], "started": found[0], "clock": clock}


ENTRIES: dict[str, Callable[[argparse.Namespace], dict]] = {
    "worktree": worktree_entry,
    "local-branch": branch_entry,
    "remote-branch": branch_entry,
    "scratch": scratch_entry,
    "install": install_entry,
    "container": container_entry,
    "process": process_entry,
}


# What is still there


def worktree_left(entry: dict) -> bool:
    """A folder, or the entry git keeps for one that was deleted by hand."""
    if exists(entry["path"]):
        return True
    listed = git_in(entry["repository"], "worktree", "list", "--porcelain")
    return f"worktree {entry['path']}" in listed.splitlines()


def local_branch_left(entry: dict) -> bool:
    return local_tip(entry["repository"], entry["name"]) is not None


def same_remote(entry: dict) -> None:
    now = address_of(entry["repository"], entry["remote"])
    if now != entry["remote_url"]:
        raise Undecided(f"remote {entry['remote']} was {entry['remote_url']} when recorded and is {now}")


def remote_branch_left(entry: dict) -> bool:
    same_remote(entry)
    return remote_tip(entry["repository"], entry["remote"], entry["name"]) is not None


def path_left(entry: dict) -> bool:
    return exists(entry["path"])


def container_left(entry: dict) -> bool:
    """Listed rather than inspected: an empty list is an answer, a failure is not."""
    listed = ask([entry["runtime"], "ps", "--all", "--no-trunc", "--filter", f"id={entry['id']}", "--format", "{{.ID}}"])
    return entry["id"] in listed.split()


def process_left(entry: dict) -> bool:
    """Alive with the recorded start; its command may have changed by an exec."""
    found = STARTS[entry["clock"]](entry["pid"])
    return found is not None and found[0] == entry["started"]


LEFT: dict[str, Callable[[dict], bool]] = {
    "worktree": worktree_left,
    "local-branch": local_branch_left,
    "remote-branch": remote_branch_left,
    "scratch": path_left,
    "install": path_left,
    "container": container_left,
    "process": process_left,
}


def label(entry: dict) -> str:
    kind = entry["kind"]
    if kind == "local-branch":
        return f"{kind} {entry['name']} in {root_of(entry['repository'])}"
    if kind == "remote-branch":
        return f"{kind} {entry['remote']}/{entry['name']} at {entry['remote_url']}"
    if kind == "container":
        return f"{kind} {entry['name']} ({entry['runtime']} {entry['id'][:12]})"
    if kind == "process":
        return f"{kind} {entry['pid']} ({entry['command']})"
    return f"{kind} {entry['path']}"


def state_of(entry: dict) -> tuple[str, str] | None:
    """How the thing stands and the line that says it, or None when it is gone."""
    try:
        if not LEFT[entry["kind"]](entry):
            return None
    except Undecided as reason:
        return "unknown", f"{label(entry)}: {reason}"
    if entry.get("created_by") == "host":
        return "host", f"{label(entry)}, not the delivery's: left to the host that created it"
    return "left", label(entry)


def check(delivery: str) -> int:
    entries = load(delivery)["entries"]
    states = [state for state in map(state_of, entries) if state]
    for state, line in states:
        print(f"{state}: {line}")
    count = [state for state, _ in states].count
    if count("left") or count("unknown"):
        print(f"delivery {delivery} is not in order: {count('left')} left, {count('unknown')} unknown, of {len(entries)} recorded")
        return 1 if count("left") else 2
    print(f"delivery {delivery} is in order: nothing left of {len(entries)} recorded")
    return 0


# Whether it landed


class Pull(NamedTuple):
    """What the forge says of one pull request; merged_as is empty until it is."""

    number: int
    state: str
    head: str
    merged_as: str


@functools.lru_cache(maxsize=None)
def pulls_of(address: str, name: str) -> list[Pull]:
    """The pull requests of a branch, newest first; a fork's branch is another."""
    fields = "number,state,headRefName,headRefOid,isCrossRepository,mergeCommit"
    command = ["gh", "pr", "list", f"--repo={address}", f"--head={name}", "--state=all", f"--limit={PULLS_ASKED}", f"--json={fields}"]
    told = ask(command, {**os.environ, "GH_PROMPT_DISABLED": "1"})
    try:
        listed = json.loads(told)
        own = [pull for pull in listed if pull["headRefName"] == name and not pull["isCrossRepository"]]
        pulls = [Pull(int(p["number"]), p["state"], p["headRefOid"], (p["mergeCommit"] or {"oid": ""})["oid"]) for p in own]
        readable = all(COMMIT.fullmatch(commit) for pull in pulls for commit in (pull.head, pull.merged_as or pull.head))
    except (ValueError, KeyError, TypeError):
        readable = False
    if not readable or len(listed) >= PULLS_ASKED:
        raise Undecided(f"what gh said of the pull requests of {name} could not be read in full")
    return pulls


def fetch(repository: str, remote: str, wanted: str) -> None:
    """Bring one ref or commit here, leaving FETCH_HEAD to whoever uses the checkout."""
    change_in(repository, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules", remote, wanted)


@functools.lru_cache(maxsize=None)
def trunk_of(repository: str, remote: str) -> tuple[str, str]:
    """Name and commit of the remote's default branch, its commits fetched."""
    told = git_in(repository, "ls-remote", "--symref", remote, "HEAD")
    named = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", told, re.MULTILINE)
    commit = re.search(r"^([0-9a-f]+)\tHEAD$", told, re.MULTILINE)
    if not named or not commit:
        raise Undecided(f"remote {remote} does not say which branch is its trunk")
    fetch(repository, remote, f"refs/heads/{named[1]}")
    return named[1], commit[1]


def is_ancestor(entry: dict, commit: str, of: str) -> bool:
    """Whether a commit is in the history of another, fetching what is not here."""
    repository = entry["repository"]
    root, where = root_of(repository), f"--git-dir={repository}"
    for wanted in (commit, of):
        if try_git(root, where, "cat-file", "-e", f"{wanted}^{{commit}}").returncode != 0:
            fetch(repository, entry["remote"], wanted)
    done = try_git(root, where, "merge-base", "--is-ancestor", commit, of)
    return done.returncode == 0 if done.returncode in (0, 1) else bool(answer_of(done))


def confirm_landed(entry: dict, tip: str | None) -> None:
    """Raise the reason unless the branch, up to this commit, is merged on trunk."""
    name, remote = entry["name"], entry["remote"]
    if not remote:
        raise Undecided("its repository had no remote when recorded, so no merge can be confirmed")
    same_remote(entry)
    trunk, trunk_tip = trunk_of(entry["repository"], remote)
    if name == trunk:
        raise Undecided(f"{name} is the trunk of {remote}")
    pulls = pulls_of(entry["remote_url"], name)
    still_open = [pull for pull in pulls if pull.state == "OPEN"]
    if still_open:
        raise Undecided(f"pull request #{still_open[0].number} is still open")
    merged = [pull for pull in pulls if pull.state == "MERGED" and pull.merged_as]
    if not merged:
        raise Undecided(f"the forge has no merged pull request for {name}")
    landed = [pull for pull in merged if is_ancestor(entry, pull.merged_as, trunk_tip)]
    if not landed:
        raise Undecided(f"the merge commit of pull request #{merged[0].number} is not on {remote}/{trunk}")
    if tip and not any(tip == pull.head or is_ancestor(entry, tip, pull.head) for pull in landed):
        raise Undecided(f"it has commits that pull request #{landed[0].number} did not merge")


# Ending what runs


def gone_within(entry: dict, seconds: float) -> bool:
    """Look until the thing is gone, or for this long."""
    deadline = time.monotonic() + seconds
    while LEFT[entry["kind"]](entry):
        if time.monotonic() >= deadline:
            return False
        time.sleep(LOOK_AGAIN_SECONDS)
    return True


def parent_of(pid: int) -> int:
    status = Path(f"/proc/{pid}/status")
    told = status.read_text(encoding="utf-8", errors="replace") if status.exists() else ask(["ps", "-o", "ppid=", "-p", str(pid)])
    found = re.search(r"^(?:PPid:)?\s*(\d+)\s*$", told, re.MULTILINE)
    if not found:
        raise Undecided(f"the parent of process {pid} could not be read")
    return int(found[1])


def own_line() -> set[int]:
    """This script and all it runs under."""
    line, pid = set(), os.getpid()
    while pid > 1:
        line.add(pid)
        pid = parent_of(pid)
    return line


def signal_process(entry: dict, number: int) -> None:
    """Signal the process only if it is still the recorded one, looked up last thing."""
    if process_left(entry):
        with contextlib.suppress(ProcessLookupError):
            os.kill(entry["pid"], number)


def clean_process(entry: dict, entries: list[dict]) -> None:
    if entry["pid"] in own_line():
        raise Undecided("this script runs under it")
    for number, seconds in SIGNALS:
        signal_process(entry, number)
        if gone_within(entry, seconds):
            return
    raise Undecided(f"it is still running {seconds} seconds after it was killed")


def image_note(entry: dict) -> str:
    """Why the container's image stays, asked while the container still names it."""
    about = [entry["runtime"], "inspect", "--type", "container", "--format", "{{.Image}} {{.Config.Image}}", entry["id"]]
    try:
        image, name = ask(about).split()
        listed = ask([entry["runtime"], "ps", "--all", "--no-trunc", "--filter", f"ancestor={image}", "--format", "{{.ID}} {{.Names}}"])
    except (Undecided, ValueError):
        return "its image stays: who else uses it could not be asked"
    users = [words[-1] for words in map(str.split, listed.splitlines()) if words and words[0] != entry["id"]]
    why = f"also used by {', '.join(users)}" if users else "the record does not list it, so other work may rely on it"
    return f"its image {name} stays: {why}"


def clean_container(entry: dict, entries: list[dict]) -> str:
    """Stop it, then remove it, unless it was started to go away once stopped."""
    note = image_note(entry)
    answer_of(attempt([entry["runtime"], "stop", entry["id"]]))
    if container_left(entry):
        done = attempt([entry["runtime"], "rm", entry["id"]])
        if container_left(entry):
            answer_of(done)
            raise Undecided(f"{entry['runtime']} still lists it after its removal")
    return note


# Removing


class Tree(NamedTuple):
    path: str
    head: str
    branch: str


def trees_of(repository: str) -> list[Tree]:
    """The worktrees git lists, the main one included; branch is empty when detached."""
    trees = []
    for block in git_in(repository, "worktree", "list", "--porcelain").split("\n\n"):
        said = dict(line.partition(" ")[::2] for line in block.splitlines())
        if "worktree" in said:
            trees.append(Tree(said["worktree"], said.get("HEAD", ""), said.get("branch", "").removeprefix("refs/heads/")))
    return trees


def branch_in(tree: Tree, entry: dict, entries: list[dict]) -> dict:
    """The branch a worktree has checked out, as recorded or else at origin."""
    for other in entries:
        if other["kind"] in ("local-branch", "remote-branch") and (other["repository"], other["name"]) == (entry["repository"], tree.branch):
            return other
    return {"repository": entry["repository"], "name": tree.branch, "remote": "origin", "remote_url": address_of(entry["repository"], "origin")}


def tree_of(entry: dict) -> Tree:
    for tree in trees_of(entry["repository"]):
        if tree.path == entry["path"]:
            return tree
    raise Undecided(f"git does not list it as a worktree of {root_of(entry['repository'])}")


def not_through_a_link(path: Path) -> None:
    """The place itself is what was recorded, not another one a link leads to."""
    if not path.is_absolute() or str(path) != os.path.abspath(path) or path.resolve() != path:
        raise Undecided("its path leads somewhere else than when it was recorded")


def confirm_same_worktree(repository: str, path: str) -> None:
    """Raise unless the folder is still that worktree, alone and free to go."""
    not_through_a_link(Path(path))
    recordable_path(path)
    top = git(path, "rev-parse", "--show-toplevel").rstrip("\n")
    if top != path or repository_of(path) != repository:
        raise Undecided(f"the folder is no longer a worktree of {root_of(repository)}")
    for other in trees_of(repository):
        if other.path != path and exists(other.path) and holds(Path(path), Path(other.path)):
            raise Undecided(f"another worktree is inside it: {other.path}")


def spellings(tree: Path, output: str) -> set[str]:
    """The names git may list an output under, empty when nothing is there.

    The disk decides: one that ignores case or the form of an accent has several
    names for one folder, and on another they are different folders.
    """
    if not exists(tree / output):
        return set()

    def alike(name: str) -> str:
        return unicodedata.normalize("NFC", name).casefold()

    on_disk = tree
    for part in Path(output).parts:
        wanted = os.lstat(on_disk / part)
        same = [name for name in os.listdir(on_disk) if alike(name) == alike(part) and os.path.samestat(os.lstat(on_disk / name), wanted)]
        on_disk = on_disk / (part if part in same or not same else same[0])
    names = {output, on_disk.relative_to(tree).as_posix()}
    composed = {unicodedata.normalize("NFC", name) for name in names}
    return names | {name for name in composed if exists(tree / name) and (tree / name).parent.samefile((tree / output).parent)}


def outputs_in(entry: dict) -> set[str]:
    """The recorded outputs, read again: an edited record may name the whole worktree."""
    tree, names = Path(entry["path"]), set()
    for output in entry["outputs"]:
        if output_of(tree, output) != output:
            raise Undecided(f"the recorded output '{output}' is not the plain name of a folder in it")
        names |= spellings(tree, output)
    return names


def within(name: str, outputs: Iterable[str]) -> bool:
    return any(name.rstrip("/") == output or name.startswith(f"{output}/") for output in outputs)


def repositories_in(path: str) -> list[str]:
    """Folders with a .git of their own, which git leaves out when it is damaged.

    Raises for a folder that cannot be read or emptied, where the removal would
    stop halfway.
    """

    def unread(error: OSError) -> None:
        raise Undecided(f"{error.filename} could not be read: {error.strerror}")

    found = []
    for folder, inner, files in os.walk(path, onerror=unread):
        if (inner or files) and not os.access(folder, os.R_OK | os.W_OK | os.X_OK):
            raise Undecided(f"{folder} cannot be emptied by this user")
        if folder != path and ".git" in (*inner, *files):
            found.append(f"{Path(folder).relative_to(path).as_posix()}/")
    return found


def shown(name: str) -> str:
    """A file's name on one line, so that no name can pass for another line."""
    return name if name.isprintable() else ascii(name)


def choices(entry: dict, urgent: list[str], other: list[str]) -> str:
    """What a worktree still holds and what may be done with it, one to a line."""
    path, more = shlex.quote(entry["path"]), len(other) - FILES_NAMED
    lines = [f"uncommitted work, {len(urgent) + len(other)} files; nothing was done with them", *urgent, *other[:FILES_NAMED]]
    if more > 0:
        lines.append(f"and {more} more, listed by: git -C {path} status --short --ignored --untracked-files=all")
    lines += [
        "choose what becomes of them, then run clean again:",
        "  - commit them, and have that commit merged",
        f"  - move them to the main checkout ({root_of(entry['repository'])})",
        "  - delete them",
        "  - leave them as is, and the worktree stays",
    ]
    return "\n    ".join(lines)


def confirm_committed(entry: dict, outputs: set[str]) -> None:
    """Raise unless a worktree has nothing that only its folder holds.

    The settings that make git's own status leave something out are overruled:
    files it ignores, and tracked files it is told not to look at. An output is
    exempt only for what was never committed.
    """
    path = entry["path"]
    tracked = [line.split("\t", 1) for line in names_from(path, "ls-files", "-v", "-s", "-z")]
    unwatched = [name for told, name in tracked if (told[0] == "S" or told[0].islower()) and exists(Path(path, name))]
    status = ("status", "--porcelain", "-z", "--no-renames", "--untracked-files=no", "--ignore-submodules=none")
    changed = [line[3:] for line in names_from(path, *status)]
    others = [name for name in names_from(path, "ls-files", "--others", "-z") if not within(name, outputs)]
    inner = {name for name in (*others, *repositories_in(path)) if name.endswith("/") and not within(name, outputs)}
    urgent = [f"git is told not to look at: {shown(name)}" for name in unwatched]
    urgent += [f"another repository: {shown(name)}" for name in sorted(inner)]
    plain = [f"changed: {shown(name)}" for name in changed]
    plain += [f"never committed: {shown(name)}" for name in others if name not in inner]
    if urgent or plain:
        raise Undecided(choices(entry, urgent, plain))
    submodules = [name for told, name in tracked if told.split()[1] == SUBMODULE]
    if submodules:
        raise Undecided(f"it has the submodule {shown(submodules[0])}, and git removes such a worktree only by force")


def ignore_line(name: str) -> bytes:
    """The ignore line that means exactly this place, nothing in it read as a pattern."""
    return os.fsencode("/" + re.sub(r"([\\*?\[\] ])", r"\\\1", name) + "\n")


def remove_worktree(repository: str, path: str, outputs: Iterable[str]) -> None:
    """Git looks for changes once more itself, untracked files included.

    It is told to ignore the outputs, each by its exact place, so that they do
    not stop it. Git deletes them with the worktree, a link as a link.
    """
    with tempfile.NamedTemporaryFile(prefix="outputs-") as ignored:
        ignored.write(b"".join(map(ignore_line, outputs)))
        ignored.flush()
        looking = ("-c", "status.showUntrackedFiles=all", "-c", f"core.excludesFile={ignored.name}")
        change_in(repository, *looking, "worktree", "remove", path)


def delete_local_branch(entry: dict, examined: str) -> None:
    """Only while it is still at the commit examined."""
    change_in(entry["repository"], "update-ref", "--no-deref", "-d", f"refs/heads/{entry['name']}", examined)
    with contextlib.suppress(Undecided):
        change_in(entry["repository"], "config", "--local", "--remove-section", f"branch.{entry['name']}")


def delete_remote_branch(entry: dict, examined: str) -> None:
    """Only while it is still at the commit examined: the lease is that condition."""
    ref = f"refs/heads/{entry['name']}"
    change_in(entry["repository"], "push", "--quiet", f"--force-with-lease={ref}:{examined}", entry["remote"], f":{ref}")


def clean_worktree(entry: dict, entries: list[dict]) -> None:
    declared = declared_folder(entry["repository"])
    if declared not in Path(entry["path"]).parents:
        raise Undecided(f"not the delivery's: it is not under {declared}")
    tree = tree_of(entry)
    if not tree.branch:
        raise Undecided("it has no branch checked out, so no pull request can confirm its commits")
    confirm_landed(branch_in(tree, entry, entries), tree.head)
    outputs: set[str] = set()
    if exists(tree.path):
        confirm_same_worktree(entry["repository"], tree.path)
        outputs = outputs_in(entry)
        confirm_committed(entry, outputs)
    remove_worktree(entry["repository"], tree.path, outputs)


def clean_local_branch(entry: dict, entries: list[dict]) -> None:
    tip = local_tip(entry["repository"], entry["name"])
    confirm_landed(entry, tip)
    for tree in trees_of(entry["repository"]):
        if tree.branch == entry["name"]:
            raise Undecided(f"it is checked out in {tree.path}")
    if tip:
        delete_local_branch(entry, tip)


def clean_remote_branch(entry: dict, entries: list[dict]) -> None:
    tip = remote_tip(entry["repository"], entry["remote"], entry["name"])
    confirm_landed(entry, tip)
    pushed_to = LOGIN.sub("", git_in(entry["repository"], "remote", "get-url", "--push", "--all", entry["remote"])).split("\n")[:-1]
    if pushed_to != [entry["remote_url"]]:
        raise Undecided(f"git pushes to {', '.join(pushed_to)} for this remote, not to the recorded address")
    if tip:
        delete_remote_branch(entry, tip)


def confirm_all_landed(entries: list[dict]) -> None:
    """Raise unless every branch the delivery used is merged, up to where it is now."""
    branches = [(entry, local_tip(entry["repository"], entry["name"])) for entry in entries if entry["kind"] == "local-branch"]
    for entry in (entry for entry in entries if entry["kind"] == "remote-branch"):
        same_remote(entry)
        branches.append((entry, remote_tip(entry["repository"], entry["remote"], entry["name"])))
    for entry in (entry for entry in entries if entry["kind"] == "worktree"):
        trees = [tree for tree in trees_of(entry["repository"]) if tree.path == entry["path"] and tree.branch]
        branches += [(branch_in(tree, entry, entries), tree.head) for tree in trees]
    if not branches:
        raise Undecided("the record names no branch whose merge could be confirmed")
    for entry, tip in branches:
        try:
            confirm_landed(entry, tip)
        except Undecided as reason:
            raise Undecided(f"the delivery has not landed: branch {entry['name']}: {reason}") from None


def repositories_of(entries: list[dict]) -> set[str]:
    return {entry["repository"] for entry in entries if "repository" in entry}


def confirm_own_place(entry: dict, entries: list[dict]) -> Path:
    """Raise unless the path is the recorded one and holds no worktree or repository."""
    path = Path(entry["path"])
    if recordable_path(entry["path"]) != entry["path"]:
        raise Undecided("its path leads somewhere else than when it was recorded")
    for repository in repositories_of(entries):
        for held in (repository, *(tree.path for tree in trees_of(repository))):
            if holds(path, Path(held)):
                raise Undecided(f"{held} is inside it")
    return path


def clean_scratch(entry: dict, entries: list[dict]) -> None:
    path = confirm_own_place(entry, entries)
    for repository in repositories_of(entries):
        if holds(Path(repository), path):
            raise Undecided(f"it is inside {repository}")
    confirm_all_landed(entries)
    if path.is_symlink() or not path.is_dir():
        path.unlink()
    else:
        shutil.rmtree(path)


def confirm_not_shared(path: Path) -> None:
    """Raise when other work may use an install: a known store, or one that several records name."""
    for shared in (*CACHES, *STORES):
        store = Path.home() / shared
        if holds(path, store) or (shared in STORES and holds(store, path)):
            raise Undecided(f"it is a store that other work shares: {store}")
    users = []
    for delivery in sorted(record.stem for record in home().glob("*.json")):
        others = [Path(entry["path"]) for entry in load(delivery)["entries"] if entry["kind"] == "install"]
        if any(holds(path, other) or holds(other, path) for other in others):
            users.append(delivery)
    if len(users) > 1:
        raise Undecided(f"more than one delivery uses it: {' and '.join(users)} recorded it")


def clean_install(entry: dict, entries: list[dict]) -> None:
    """The recorded words are the whole command. An empty folder is where it starts, so a relative name in it reaches nothing."""
    path = confirm_own_place(entry, entries)
    confirm_not_shared(path)
    if not entry["remove_command"]:
        raise Undecided("the record has no command that removes it, so other work may rely on it")
    with tempfile.TemporaryDirectory(prefix="removal-") as empty:
        answer_of(attempt(entry["remove_command"], patience=CHANGE_TIMEOUT_SECONDS, folder=empty))
    if exists(path):
        raise Undecided("it is still there after its removal command ran")


CLEAN: dict[str, Callable[[dict, list[dict]], str | None]] = {
    "process": clean_process,
    "container": clean_container,
    "worktree": clean_worktree,
    "local-branch": clean_local_branch,
    "remote-branch": clean_remote_branch,
    "scratch": clean_scratch,
    "install": clean_install,
}
"""In the order they go: what runs uses the folders, and a branch is free only
once no worktree has it."""

RUNS = ("process", "container")
FOLDERS = ("worktree", "scratch", "install")


def outcome_of(entry: dict, entries: list[dict], staying: list[str]) -> tuple[str, str]:
    """What became of one thing, and the line that says it; staying is what still runs."""
    state = state_of(entry)
    if state is None:
        return "gone", label(entry)
    word, line = state
    if word != "left":
        return ("kept" if word == "unknown" else word), line
    if staying and entry["kind"] in FOLDERS:
        return "kept", f"{line}: {staying[0]} was kept and may be using it"
    try:
        note = CLEAN[entry["kind"]](entry, entries)
    except (Undecided, OSError, ValueError) as reason:
        return "kept", f"{line}: {reason}"
    return "removed", f"{line}: {note}" if note else line


def leave_folder() -> None:
    """Go to the record's folder: the one this was started in may be removed."""
    folder = home()
    os.environ["AHRENA_DELIVERY_HOME"] = str(folder)
    os.chdir(folder)


def stale_others(entries: list[dict]) -> list[str]:
    """Worktrees that only look abandoned: their folder is gone, and nobody recorded them here."""
    recorded = [entry for entry in entries if entry["kind"] == "worktree"]
    paths, lines = {entry["path"] for entry in recorded}, []
    for repository in sorted({entry["repository"] for entry in recorded}):
        try:
            stale = [tree.path for tree in trees_of(repository) if tree.path not in paths and not exists(tree.path)]
        except Undecided as reason:
            lines.append(f"worktrees of {root_of(repository)} could not be listed: {reason}")
            continue
        lines += [f"worktree {path}: not the delivery's: its folder is gone, but the record does not list it" for path in stale]
    return lines


def clean(delivery: str) -> int:
    entries = load(delivery)["entries"]
    leave_folder()
    order, staying, kept = list(CLEAN), [], 0
    for entry in sorted(entries, key=lambda item: order.index(item["kind"])):
        word, line = outcome_of(entry, entries, staying)
        kept += word == "kept"
        if word == "kept" and entry["kind"] in RUNS:
            staying.append(label(entry))
        print(f"{word}: {line}", flush=True)
    for line in stale_others(entries):
        print(f"other: {line}")
    print(f"delivery {delivery}: {kept} kept of {len(entries)} recorded")
    return 1 if kept else 0


ACTIONS: dict[str, Callable[[str], int]] = {"clean": clean, "check": check}


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = top.add_subparsers(dest="action", required=True)
    for action in ACTIONS:
        commands.add_parser(action).add_argument("delivery")
    record = commands.add_parser("record")
    record.add_argument("delivery")
    kinds = record.add_subparsers(dest="kind", required=True)
    worktree = kinds.add_parser("worktree")
    worktree.add_argument("path")
    worktree.add_argument("--created-by", choices=OWNERS, required=True)
    worktree.add_argument("--output", action="append", default=[], help="a build or dependency folder in the worktree")
    for kind in ("local-branch", "remote-branch"):
        branch = kinds.add_parser(kind)
        branch.add_argument("name")
        branch.add_argument("--repository", default=".", help="any folder of the repository; the current one by default")
        branch.add_argument("--remote", help="origin by default")
    kinds.add_parser("scratch").add_argument("path")
    install = kinds.add_parser("install")
    install.add_argument("path")
    install.add_argument("--remove-command", help="the command that removes it, as one quoted argument")
    container = kinds.add_parser("container")
    container.add_argument("name", help="name or id")
    container.add_argument("--runtime", choices=RUNTIMES, default=RUNTIMES[0])
    kinds.add_parser("process").add_argument("pid", type=int)
    return top


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    try:
        if args.action in ACTIONS:
            return ACTIONS[args.action](args.delivery)
        file_of(args.delivery)
        entry = {"kind": args.kind, **ENTRIES[args.kind](args)}
        add(args.delivery, entry)
    except (Undecided, OSError) as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    print(f"recorded: {label(entry)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
