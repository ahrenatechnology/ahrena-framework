#!/usr/bin/env python3
"""Tests for check-tests.py.

Covers #289/AC-3 for the two conditions of rules/colocated-tests.md. The
carve-outs pinned here: a file that only declares types, constants or
re-exports holds no unit to test; a declaration file, a configuration file and
anything under a test or fixture directory is not a unit either; and a test
for a `.tsx` unit may be `.test.tsx` or `.spec.tsx`.

Covers #415/AC-4 with the runner-qualifier cases below, each named for the
criterion it pins: #415/AC-1 (a unit counts as tested by a qualified sibling
test, and the closed set of qualifiers), #415/AC-2 (a qualified test maps back
to its unit) and #415/AC-3 (plain pairings behave as before).

Covers #659/AC-4 with the argument cases below, which pass a path to the hook
instead of walking the tree: #659/AC-1 (a spec under `e2e/` passed as the only
argument), #659/AC-2 (walking its parent gives the same result) and #659/AC-3
(every support directory applies to an argument path).

Usage:
    python3 engineering/typescript/hooks/test-check-tests.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import importlib.util  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from pathlib import Path  # noqa: E402

from harness import Case, case, main, problems_for, report_failure, write  # noqa: E402

HOOK = Path(__file__).resolve().parent / "check-tests.py"

FUNCTION = "export function total(rows: readonly number[]): number {\n  return rows.length;\n}\n"
ARROW = "export const total = (rows: readonly number[]): number => rows.length;\n"
CLASS = "export class Ledger {\n  readonly rows: number[] = [];\n}\n"
TEST = 'import { total } from "./order.js";\n'

TYPES_ONLY = """
export interface Order { id: string; total: (rows: number[]) => number }
export type Handler = (order: Order) => Promise<void>;
export type Status = "open" | "closed";
"""

TYPES_NO_SEMICOLONS = """
export type Callback<TResult = any> = (error?: Error | null, result?: TResult) => void
export type Handler<TEvent = unknown, TResult = unknown> = (
  event: TEvent,
  callback: Callback<TResult>,
) => void | Promise<TResult>
export interface Context {
  done: () => void
}
"""

CONSTANTS = 'export const LIMIT = 30;\nexport const NAMES = ["a", "b"] as const;\n'
BARREL = 'export { total } from "./order.js";\nexport type { Order } from "./types.js";\n'

CASES: list[Case] = [
    case(
        "#415/AC-3 a unit with its test beside it passes",
        {"src/order.ts": FUNCTION, "src/order.test.ts": TEST},
        ["no failures"],
        ok=True,
    ),
    # --- condition 1 #289
    case("a function with no test beside it fails", {"src/order.ts": FUNCTION}, ["condition 1", "src/order.ts", "order.test.ts"]),
    case("an exported arrow with no test fails", {"src/order.ts": ARROW}, ["condition 1"]),
    case("a class with no test fails", {"src/ledger.ts": CLASS}, ["condition 1", "ledger.test.ts"]),
    case("a test in another folder does not count", {"src/order.ts": FUNCTION, "test/order.test.ts": TEST}, ["condition 1"]),
    case(
        "#415/AC-3 a spec file beside a tsx unit passes",
        {"src/Button.tsx": "export function Button(): null {\n  return null;\n}\n", "src/Button.spec.tsx": TEST},
        ["no failures"],
        ok=True,
    ),
    case("a types-only module holds no unit", {"src/types.ts": TYPES_ONLY}, ["no failures"], ok=True),
    case("types with defaults and no semicolons hold no unit", {"src/types.ts": TYPES_NO_SEMICOLONS}, ["no failures"], ok=True),
    case("a constants module holds no unit", {"src/limits.ts": CONSTANTS}, ["no failures"], ok=True),
    case(
        "a barrel holds no unit",
        {"src/index.ts": BARREL, "src/order.ts": FUNCTION, "src/order.test.ts": TEST},
        ["no failures"],
        ok=True,
    ),
    case(
        "declarations, configuration and fixtures are not units",
        {
            "src/env.d.ts": "declare function boot(): void;\n",
            "vitest.config.ts": "export default { test: { include: [] } };\nexport const f = (): number => 1;\n",
            "src/__fixtures__/make.ts": FUNCTION,
            "test/helpers/make.ts": FUNCTION,
        },
        ["no failures"],
        ok=True,
    ),
    # --- runner qualifiers #415
    case(
        "#415/AC-1 a browser-qualified test beside a tsx unit passes",
        {"src/Button.tsx": "export function Button(): null {\n  return null;\n}\n", "src/Button.browser.test.tsx": TEST},
        ["no failures"],
        ok=True,
    ),
    case(
        "#415/AC-1 a node-qualified spec beside a ts unit passes",
        {"src/order.ts": FUNCTION, "src/order.node.spec.ts": TEST},
        ["no failures"],
        ok=True,
    ),
    case("#415/AC-2 a qualified test with no unit beside it fails", {"src/order.browser.test.ts": TEST}, ["condition 2", "src/order.browser.test.ts"]),
    case(
        "#415/AC-1 a qualified test in another folder does not count",
        {"src/order.ts": FUNCTION, "other/order.browser.test.ts": TEST},
        ["condition 1", "src/order.ts"],
    ),
    case(
        "#415/AC-1 two qualifier segments are not a runner qualifier",
        {"src/order.ts": FUNCTION, "src/order.a.b.test.ts": TEST},
        ["condition 1", "src/order.ts"],
    ),
    case(
        "#415/AC-1 the plain test of a sibling unit is not a qualified test of the shorter stem",
        {"src/order.ts": FUNCTION, "src/order.schema.ts": FUNCTION, "src/order.schema.test.ts": TEST},
        ["condition 1", "src/order.ts"],
    ),
    case(
        "#415/AC-1 a test named for a non-runner segment is an orphan, not the test of the shorter stem",
        {"src/order.ts": FUNCTION, "src/order.schema.test.ts": TEST},
        ["condition 2", "src/order.schema.test.ts"],
    ),
    case(
        "#415/AC-3 a unit whose own name carries a qualifier keeps its plain test",
        {"src/order.browser.ts": FUNCTION, "src/order.browser.test.ts": TEST},
        ["no failures"],
        ok=True,
    ),
    # --- condition 2 #289
    case("a test whose unit is gone fails", {"src/order.test.ts": TEST}, ["condition 2", "src/order.test.ts", "order.ts"]),
    case(
        "a test under a test directory is not an orphan",
        {"test/checkout.test.ts": TEST},
        ["no failures"],
        ok=True,
    ),
]

SPEC = 'import { test } from "x";\ntest("a", () => {});\n'
E2E = {"app/e2e/flow.spec.ts": SPEC}


@dataclass
class ArgumentCase:
    """A case that runs the hook from `cwd` on one path, both relative to the throwaway tree."""

    name: str
    files: dict[str, str]
    argument: str
    expect: list[str]
    ok: bool = False
    cwd: str = "."


def support_directories() -> list[str]:
    """The hook's own set, so an entry added to it is covered here without an edit."""
    spec = importlib.util.spec_from_file_location("check_tests", HOOK)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {HOOK}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return sorted(module.SUPPORT_DIRECTORIES)


SKIPPED = ["1 file(s), no failures"]

ARGUMENT_CASES: list[ArgumentCase] = [
    ArgumentCase("#659/AC-1 a spec under e2e passed as the only argument passes", E2E, "app/e2e/flow.spec.ts", SKIPPED, ok=True),
    ArgumentCase("#659/AC-2 walking the parent of e2e gives the same result", E2E, "app", SKIPPED, ok=True),
    *(
        ArgumentCase(f"#659/AC-3 a {kind} under {name} passed as an argument passes", {path: content}, path, SKIPPED, ok=True)
        for name in support_directories()
        for kind, path, content in (("test", f"app/{name}/flow.spec.ts", SPEC), ("unit", f"app/{name}/deep/make.ts", FUNCTION))
    ),
    ArgumentCase(
        "#659/AC-3 an argument outside the working directory is judged from its repository root",
        {"repo/.git/HEAD": "", "repo/e2e/flow.spec.ts": SPEC, "elsewhere/keep.txt": ""},
        "../repo/e2e/flow.spec.ts",
        SKIPPED,
        ok=True,
        cwd="elsewhere",
    ),
    ArgumentCase(
        "#659/AC-3 a support directory above the working directory exempts nothing",
        {"fixtures/app/src/order.ts": FUNCTION},
        "src/order.ts",
        ["condition 1", "src/order.ts"],
        cwd="fixtures/app",
    ),
    ArgumentCase("#659/AC-3 an orphan test in a source directory passed as an argument fails", {"src/order.test.ts": TEST}, "src/order.test.ts", ["condition 2"]),
]


def run_argument(item: ArgumentCase) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        write(Path(tmp), item.files)
        command = [sys.executable, "-B", str(HOOK), item.argument]
        result = subprocess.run(command, cwd=Path(tmp) / item.cwd, capture_output=True, text=True)
        return result.returncode, result.stdout + result.stderr


def argument_main(cases: list[ArgumentCase]) -> int:
    failed = 0
    for item in cases:
        code, output = run_argument(item)
        problems = problems_for(item.expect, item.ok, code, output)
        if problems:
            failed += 1
            report_failure(item.name, problems, output)
        else:
            print(f"ok    {item.name}")
    print(f"\n{failed} of {len(cases)} argument cases failed." if failed else f"\n{len(cases)} argument cases passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(max(main(HOOK, CASES), argument_main(ARGUMENT_CASES)))
