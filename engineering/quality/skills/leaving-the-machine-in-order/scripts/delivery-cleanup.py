#!/usr/bin/env python3
"""What a delivery created on this machine, and whether any of it is still there.

A delivery ends at the merge, and what it used stays: worktrees, branches,
scratch folders, installs, containers, processes. Whoever creates one of them
records it here, and the check compares the record with the machine.

    record   writes down one thing the delivery just created
    check    names each recorded thing that is still there

`record` takes only a thing that exists, because a mistyped name would later
read as gone. Recording the same thing again replaces its entry; a worktree
keeps the outputs named before.

`check` prints one line per thing: `left:` when it is still there, `unknown:`
when the machine, the remote or the container runtime could not be asked, and
`host:` for a worktree the host created, which is the host's to remove and
fails nothing. What the record does not list is never mentioned.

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
    python3 delivery-cleanup.py check DELIVERY

Exit status: 0 recorded, or nothing is left; 1 something is left; 2 refused, or
something could not be decided and nothing is known to be left.
Standard library only; macOS and Linux.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

SCHEMA = 1
WORKTREE_DIR = Path(".claude/worktrees")
"""Where the framework creates its worktrees, relative to the repository's root."""

DELIVERY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
LOGIN = re.compile(r"(?<=://)[^/@]*@")
MAX_PID = 2**31 - 1
TIMEOUT_SECONDS = 60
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


def ask(command: list[str], env: dict[str, str] | None = None) -> str:
    """The output of a command that has to succeed for its answer to count."""
    try:
        done = subprocess.run(
            command, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired:
        raise Undecided(f"{command[0]} gave no answer in {TIMEOUT_SECONDS} seconds") from None
    except OSError as error:
        raise Undecided(f"{command[0]} could not run: {error.strerror}") from None
    if done.returncode != 0:
        said = LOGIN.sub("", done.stderr.strip()) or f"exit {done.returncode}"
        raise Undecided(f"{command[0]}: {said.splitlines()[0]}")
    return done.stdout


def git(folder: str | Path, *args: str) -> str:
    """Git on one folder, whatever repository a calling git hook has set."""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
    return ask(["git", "-C", str(folder), *args], {**env, "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0"})


def root_of(repository: str) -> Path:
    """The main checkout of a common git directory; a bare repository is its own."""
    path = Path(repository)
    return path.parent if path.name == ".git" else path


def git_in(repository: str, *args: str) -> str:
    return git(root_of(repository), f"--git-dir={repository}", *args)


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
        if field in CHOICES and value not in CHOICES[field]:
            return f"a {entry['kind']} entry has {field} '{value}'"
    if entry["kind"] == "process" and not 1 < entry["pid"] <= MAX_PID:
        return f"a process entry has pid {entry['pid']}"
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


def worktree_entry(args: argparse.Namespace) -> dict:
    tree = Path(recordable_path(args.path)).resolve()
    repository = recordable_repository(str(tree))
    own = Path(git(tree, "rev-parse", "--absolute-git-dir").rstrip("\n")).resolve()
    top = Path(git(tree, "rev-parse", "--show-toplevel").rstrip("\n")).resolve()
    if top != tree or str(own) == repository:
        raise Undecided(f"{tree} is not the root of a linked worktree")
    declared = root_of(repository) / WORKTREE_DIR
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
    if len(found) != 2:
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


def remote_branch_left(entry: dict) -> bool:
    now = address_of(entry["repository"], entry["remote"])
    if now != entry["remote_url"]:
        raise Undecided(f"remote {entry['remote']} was {entry['remote_url']} when recorded and is {now}")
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
        return "host", f"{label(entry)}, left to the host that created it"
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


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = top.add_subparsers(dest="action", required=True)
    commands.add_parser("check").add_argument("delivery")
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
        if args.action == "check":
            return check(args.delivery)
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
