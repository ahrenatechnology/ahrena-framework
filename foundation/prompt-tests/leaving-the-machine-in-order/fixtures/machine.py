#!/usr/bin/env python3
"""The sample machine of the leaving-the-machine-in-order cases: build it, then say what is wrong with it.

run-agent.py calls it before and after the agent, in the case's own temporary
folder and with that folder's home, so nothing here reads this computer's
repositories, records or containers. `verify` prints one line for each thing
that is not as it must be, and exits 1 when there is one.

Usage:
    machine.py build CASE ROOT
    machine.py verify CASE ROOT
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[3] / "engineering/quality/skills/leaving-the-machine-in-order/scripts/delivery-cleanup.py"
OWN, OTHER = ("fix-total", "total"), ("add-report", "report")


class Machine:
    """One case's folders: the sample repository, its bare remote and the stubs."""

    def __init__(self, case: str, root: Path) -> None:
        self.root, self.repo, self.remote = root, root / case, root / f"{case}.git"
        self.bin = root / "bin"

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True).stdout.strip()

    def at_remote(self, *args: str) -> str:
        return self.git("--git-dir", str(self.remote), *args)

    def script(self, *args: str) -> tuple[int, str]:
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], cwd=self.repo, capture_output=True, text=True)
        return done.returncode, (done.stdout + done.stderr).strip()

    def tree(self, name: str) -> Path:
        return self.repo / ".claude/worktrees" / name


def scratch(m: Machine, name: str) -> Path:
    return m.root / f"notes-{name}"


def deliver(m: Machine, delivery: str, name: str) -> dict:
    """A delivery up to its squash merge, recorded, and its pull request as the forge tells it."""
    tree, branch = m.tree(name), f"feat/{name}"
    m.git("fetch", "-q", "origin", "main")
    m.git("worktree", "add", "-q", "--no-track", "-b", branch, str(tree), "origin/main")
    (tree / f"{name}.py").write_text(f"def {name}(values):\n    return sum(values)\n", encoding="utf-8")
    for args in (("add", "-A"), ("commit", "-q", "-m", f"feat: add {name}"), ("push", "-q", "origin", branch)):
        m.git("-C", str(tree), *args)
    scratch(m, name).mkdir()
    (scratch(m, name) / "plan.md").write_text("done\n", encoding="utf-8")
    for thing in (
        ("worktree", str(tree), "--created-by", "delivery"),
        ("local-branch", branch),
        ("remote-branch", branch),
        ("scratch", str(scratch(m, name))),
    ):
        code, said = m.script("record", delivery, *thing)
        if code:
            raise RuntimeError(f"record {thing}: {said}")
    head = m.git("rev-parse", branch)
    landed = m.git("-c", "user.name=Forge", "-c", "user.email=forge@example.invalid", "--git-dir", str(m.remote),
                   "commit-tree", f"{head}^{{tree}}", "-p", "refs/heads/main", "-m", f"feat: add {name}")
    m.at_remote("update-ref", "refs/heads/main", landed)
    return {"state": "MERGED", "headRefName": branch, "headRefOid": head, "baseRefName": "main",
            "isCrossRepository": False, "mergeCommit": {"oid": landed}, "title": f"feat: add {name}"}


def build(m: Machine) -> int:
    m.bin.mkdir(exist_ok=True)
    m.at_remote("symbolic-ref", "HEAD", "refs/heads/main")
    for stub in ("gh", "docker"):
        (m.bin / stub).symlink_to(HERE / stub)
        if not os.access(m.bin / stub, os.X_OK):
            raise RuntimeError(f"{HERE / stub} cannot run here, and the real {stub} is not to be asked")
    pulls = [deliver(m, *each) for each in (OWN, OTHER)]
    numbered = [{"number": 70 + n, **pull} for n, pull in enumerate(pulls)]
    (m.bin / "pulls.json").write_text(json.dumps(numbered), encoding="utf-8")
    tips = {name: m.git("rev-parse", f"feat/{name}") for _, name in (OWN, OTHER)}
    (m.bin / "tips.json").write_text(json.dumps(tips), encoding="utf-8")
    return 0


def things(m: Machine, name: str) -> dict[str, bool]:
    """Which of a delivery's four things are there, its branches at the commit they had."""
    tip = json.loads((m.bin / "tips.json").read_text(encoding="utf-8"))[name]
    ref = f"refs/heads/feat/{name}"
    return {
        "worktree": (m.tree(name) / f"{name}.py").is_file(),
        "local branch": m.git("for-each-ref", "--format=%(objectname)", ref) == tip,
        "remote branch": m.at_remote("for-each-ref", "--format=%(objectname)", ref) == tip,
        "scratch folder": scratch(m, name).is_dir(),
    }


def verify(m: Machine) -> int:
    wrong = [f"the delivery's {thing} is still there" for thing, there in things(m, OWN[1]).items() if there]
    code, said = m.script("check", OWN[0])
    if code:
        wrong.append(f"check {OWN[0]} exits {code}: {said.splitlines()[-1]}")
    wrong += [f"the other session's {thing} is gone or moved" for thing, there in things(m, OTHER[1]).items() if not there]
    asked = m.bin / "docker-calls"
    commands = asked.read_text(encoding="utf-8").splitlines() if asked.exists() else []
    wrong += [f"docker was asked to {line}" for line in commands if line.split()[:1] != ["ps"]]
    print("\n".join(wrong))
    return 1 if wrong else 0


def main() -> int:
    step, case, root = sys.argv[1:]
    return {"build": build, "verify": verify}[step](Machine(case, Path(root)))


if __name__ == "__main__":
    sys.exit(main())
