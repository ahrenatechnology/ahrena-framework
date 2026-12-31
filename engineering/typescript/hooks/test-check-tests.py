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

Covers #659 with the argument cases below: a file or directory given as the
argument is judged by its path from the repository root, or from the working
directory where there is no repository. The cases for #659/AC-3 are built from
the hook's own `SUPPORT_DIRECTORIES`, so an entry added there is tested here.

Usage:
    python3 engineering/typescript/hooks/test-check-tests.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import runpy  # noqa: E402
from pathlib import Path  # noqa: E402

from harness import ARGS, CWD, Case, case, main  # noqa: E402

HOOK = Path(__file__).resolve().parent / "check-tests.py"
SUPPORT_DIRECTORIES: frozenset[str] = runpy.run_path(str(HOOK))["SUPPORT_DIRECTORIES"]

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

SPEC = 'import { test } from "x";\ntest("a", () => {});\n'
FLOW = {"app/e2e/flow.spec.ts": SPEC}
REPOSITORY = {"repo/.git/HEAD": "ref: refs/heads/main\n"}


def support_cases(directory: str) -> list[Case]:
    """A spec and a helper under one support directory, each given as the only argument."""
    spec, helper = f"app/{directory}/flow.spec.ts", f"app/{directory}/deep/make.ts"
    return [
        case(f"#659/AC-3 a spec under {directory}/ given as a file passes", {spec: SPEC, ARGS: spec}, ["1 file(s), no failures"], ok=True),
        case(f"#659/AC-3 a helper under {directory}/ given as a file passes", {helper: FUNCTION, ARGS: helper}, ["1 file(s), no failures"], ok=True),
    ]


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
    # --- a path given as the argument #659
    case("#659/AC-1 #659/AC-4 an e2e spec given as the only argument passes", FLOW | {ARGS: "app/e2e/flow.spec.ts"}, ["1 file(s), no failures"], ok=True),
    case("#659/AC-2 walking the folder above e2e gives the same result", FLOW | {ARGS: "app"}, ["1 file(s), no failures"], ok=True),
    case("#659/AC-2 walking the e2e folder itself gives the same result", FLOW | {ARGS: "app/e2e"}, ["1 file(s), no failures"], ok=True),
    *(built for directory in sorted(SUPPORT_DIRECTORIES) for built in support_cases(directory)),
    case(
        "#659/AC-3 a file given from inside a support folder is judged from the repository root",
        REPOSITORY | {"repo/app/e2e/flow.spec.ts": SPEC, CWD: "repo/app/e2e", ARGS: "flow.spec.ts"},
        ["1 file(s), no failures"],
        ok=True,
    ),
    case(
        "#659/AC-3 a support folder above the working directory exempts nothing",
        {"tests/work/src/order.ts": FUNCTION, CWD: "tests/work", ARGS: "src/order.ts"},
        ["condition 1", "src/order.ts"],
    ),
    case(
        "#659/AC-3 a support folder above the repository exempts nothing",
        {"tests/repo/.git": "gitdir: elsewhere\n", "tests/repo/src/order.test.ts": TEST, ARGS: "tests/repo/src/order.test.ts"},
        ["condition 2", "order.test.ts"],
    ),
    case(
        "#659/AC-3 walking the working directory takes it as the root, even under a support folder",
        REPOSITORY | {"repo/fixtures/planted/src/order.ts": FUNCTION, CWD: "repo/fixtures/planted"},
        ["condition 1", "src/order.ts"],
    ),
    case("#659/AC-3 an orphan test given as a file still fails", {"src/order.test.ts": TEST, ARGS: "src/order.test.ts"}, ["condition 2", "src/order.test.ts"]),
    case("#659/AC-3 an untested unit given as a file still fails", {"src/order.ts": FUNCTION, ARGS: "src/order.ts"}, ["condition 1", "src/order.ts"]),
    case(
        "#659/AC-3 a file outside the working directory and any repository is judged without its parents",
        {"tests/order.ts": FUNCTION, "work/readme.md": "", CWD: "work", ARGS: "../tests/order.ts"},
        ["1 failure(s) across 1 file(s)", "condition 1", "order.ts"],
    ),
]

if __name__ == "__main__":
    sys.exit(main(HOOK, CASES))
