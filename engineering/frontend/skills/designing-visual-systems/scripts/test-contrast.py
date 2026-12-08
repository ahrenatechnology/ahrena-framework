#!/usr/bin/env python3
"""Tests for contrast.py, run as a subprocess the way the skill runs it.

Each case names the criterion of #392 it decides: #392/AC-2, every contrast
pair the design skill proposes is computed in both themes by the script it
ships, and its test checks known WCAG ratios.

Usage:
    python3 engineering/frontend/skills/designing-visual-systems/scripts/test-contrast.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "contrast.py"


def run(*args: str) -> tuple[int, str]:
    done = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def ratio_of(output: str) -> float:
    return float(output.strip().split(":")[0])


def check_spec(spec: dict) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "spec.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        return run("check", str(path))


def case_known_ratios() -> list[str]:
    problems = []
    for first, second, expected, tolerance in (
        ("#000", "#fff", 21.0, 0.001),
        ("#ffffff", "#000000", 21.0, 0.001),
        ("#777777", "#ffffff", 4.48, 0.005),
        ("#3366cc", "#3366cc", 1.0, 0.001),
    ):
        code, output = run("ratio", first, second)
        if code != 0 or abs(ratio_of(output) - expected) > tolerance:
            problems.append(f"ratio {first} {second}: exit {code}, {output.strip()!r}, expected {expected}:1")
    return problems


def case_oklch_round_trip() -> list[str]:
    problems = []
    code, output = run("oklch", "#ffffff")
    if code != 0 or not output.startswith("oklch(1.0000 0.0000"):
        problems.append(f"white in OKLCH is {output.strip()!r}, expected L 1 and C 0")
    for colour in ("#3366cc", "#c0392b", "#1a1a1a", "#f2f2f2"):
        code, output = run("oklch", colour)
        lightness, chroma, hue = output.strip()[len("oklch(") : -1].split()
        code_back, back = run("hex", lightness, chroma, hue)
        if code or code_back or back.split()[0] != colour:
            problems.append(f"{colour} -> {output.strip()} -> {back.strip()}, expected the same hex back")
    code, output = run("hex", "0.5", "0.4", "30")
    if code != 0 or "chroma reduced" not in output:
        problems.append(f"an out-of-gamut OKLCH colour was not reported as reduced: {output.strip()!r}")
    return problems


def case_check_reports_failing_pair() -> list[str]:
    spec = {
        "colours": {
            "surface": {"light": "#ffffff", "dark": "#121212"},
            "text.muted": {"light": "#777777", "dark": "#a0a0a0"},
            "series.1": {"light": "#1f4e9c", "dark": "#7aa7f0"},
            "series.2": {"light": "#2a64c4", "dark": "#5b8de0"},
        },
        "pairs": [{"fg": "text.muted", "bg": "surface", "kind": "text"}],
        "groups": [{"members": ["series.1", "series.2"], "kind": "adjacent"}],
    }
    code, output = check_spec(spec)
    problems = []
    if code != 1:
        problems.append(f"check exited {code} on failing pairs, expected 1:\n{output}")
    for row in (
        "| light | text.muted | surface | text | 4.48:1 | 4.5:1 | FAIL SC 1.4.3 |",
        "| dark | text.muted | surface | text |",
        "| light | series.1 | series.2 | adjacent |",
        "| dark | series.1 | series.2 | adjacent |",
    ):
        if row not in output:
            problems.append(f"missing row {row!r} in:\n{output}")
    if "FAIL SC 1.4.11" not in output:
        problems.append(f"the adjacent series pair below 3:1 was not failed:\n{output}")
    return problems


def case_check_passes_and_reads_both_themes() -> list[str]:
    spec = {
        "colours": {
            "surface": {"light": "#ffffff", "dark": "#000000"},
            "text.primary": {"light": "#000000", "dark": "#ffffff"},
        },
        "pairs": [{"fg": "text.primary", "bg": "surface", "kind": "text"}],
    }
    code, output = check_spec(spec)
    problems = []
    if code != 0 or "every pair passes" not in output:
        problems.append(f"a passing spec exited {code}:\n{output}")
    if output.count("| 21.00:1 |") != 2:
        problems.append(f"expected the pair once per theme:\n{output}")
    return problems


def case_check_fails_a_missing_theme_value() -> list[str]:
    spec = {
        "colours": {"surface": {"light": "#ffffff"}, "text.primary": {"light": "#000000", "dark": "#ffffff"}},
        "pairs": [{"fg": "text.primary", "bg": "surface", "kind": "text"}],
    }
    code, output = check_spec(spec)
    if code != 1 or "FAIL no dark value" not in output:
        return [f"a colour with no dark value was not failed (exit {code}):\n{output}"]
    return []


def case_bad_input_exits_2() -> list[str]:
    problems = []
    code, output = run("ratio", "#ffffff80", "#000")
    if code != 2:
        problems.append(f"a translucent colour exited {code}, expected 2: {output.strip()!r}")
    code, output = check_spec({"colours": {"a": {"light": "#fff", "dark": "#000"}}, "pairs": [{"fg": "a", "bg": "b", "kind": "text"}]})
    if code != 2 or "'b'" not in output:
        problems.append(f"an undeclared colour exited {code}, expected 2 naming it: {output.strip()!r}")
    return problems


CASES = (
    ("#392/AC-2 known WCAG ratios: 21:1, #777777 on white 4.48:1, identical colours 1:1", case_known_ratios),
    ("#392/AC-2 sRGB and OKLCH convert both ways, and the gamut is reported", case_oklch_round_trip),
    ("#392/AC-2 check mode fails a text pair below 4.5:1 and an adjacent pair below 3:1, in both themes", case_check_reports_failing_pair),
    ("#392/AC-2 check mode passes a sound spec, once per theme", case_check_passes_and_reads_both_themes),
    ("#392/AC-2 check mode fails a colour with no value in one theme", case_check_fails_a_missing_theme_value),
    ("#392/AC-2 unreadable input exits 2", case_bad_input_exits_2),
)


def main() -> int:
    failed = 0
    for name, case in CASES:
        problems = case()
        print(f"{'FAIL' if problems else 'ok':4}  {name}")
        for problem in problems:
            print(f"      {problem}")
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
