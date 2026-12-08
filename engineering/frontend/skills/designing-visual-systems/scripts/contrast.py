#!/usr/bin/env python3
"""Colour contrast and OKLCH conversion for designing a visual system.

Four commands, standard library only:

    contrast.py ratio <colour> <colour>
        The WCAG 2.x contrast ratio of two opaque colours.

    contrast.py oklch <colour>
        The OKLCH coordinates (L from 0 to 1, chroma, hue in degrees) of a colour.

    contrast.py hex <L> <C> <H>
        The sRGB hex of an OKLCH colour. A colour outside the sRGB gamut keeps
        its lightness and hue and has its chroma reduced until it fits; the
        output says so.

    contrast.py check <spec.json>
        Every pair the spec declares, in every theme, as a markdown table, and
        exit 1 when a pair is below its threshold or a colour lacks a value in
        a theme.

A colour is `#rgb`, `#rrggbb` or `oklch(L C H)`, with L as a fraction or a
percentage. Transparency is refused: the contrast of a translucent colour
depends on what it is drawn over, so the spec names the composited value.

The spec read by `check`:

    {
      "themes": ["light", "dark"],
      "colours": {"text.primary": {"light": "#1a1a1a", "dark": "#f2f2f2"}, ...},
      "pairs": [{"fg": "text.primary", "bg": "surface", "kind": "text"}, ...],
      "groups": [{"members": ["series.1", "series.2"], "kind": "adjacent"},
                 {"members": ["series.1", "series.2"], "against": "surface", "kind": "non-text"}]
    }

`kind` sets the threshold: `text` 4.5:1 (WCAG 2.2 SC 1.4.3, at the limit the
frontend accessibility rule applies to all text), `non-text` and `adjacent`
3:1 (SC 1.4.11). A group without `against` checks every pair of its members
with each other; with `against`, each member against that colour. `themes`
defaults to `["light", "dark"]`.

Exit codes: 0 every pair passes, 1 a pair fails or a value is missing, 2 the
input cannot be read.
"""

from __future__ import annotations

import itertools
import json
import math
import re
import sys
from pathlib import Path

THRESHOLDS = {"text": 4.5, "non-text": 3.0, "adjacent": 3.0}
CRITERION = {"text": "SC 1.4.3", "non-text": "SC 1.4.11", "adjacent": "SC 1.4.11"}
HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
OKLCH = re.compile(r"^oklch\(\s*([0-9.]+)(%?)\s+([0-9.]+)\s+([0-9.]+)(?:deg)?\s*\)$", re.IGNORECASE)


class InputError(Exception):
    """The input names a colour or a spec this script cannot read."""


def to_linear(channel: float) -> float:
    """sRGB transfer function, inverted: an encoded channel in 0..1 to linear light."""
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def to_encoded(channel: float) -> float:
    """sRGB transfer function: linear light in 0..1 to an encoded channel."""
    if channel <= 0.0031308:
        return channel * 12.92
    return 1.055 * channel ** (1 / 2.4) - 0.055


def parse_hex(text: str) -> tuple[float, float, float]:
    digits = text[1:]
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    r, g, b = (int(digits[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return r, g, b


def parse(text: str) -> tuple[float, float, float]:
    """A colour as encoded sRGB channels in 0..1."""
    value = text.strip()
    if HEX.match(value):
        return parse_hex(value)
    match = OKLCH.match(value)
    if match:
        lightness = float(match.group(1)) / (100 if match.group(2) else 1)
        rgb, _ = oklch_to_srgb(lightness, float(match.group(3)), float(match.group(4)))
        return rgb
    raise InputError(f"'{text}' is not #rgb, #rrggbb or oklch(L C H); a translucent colour is named by its composited value")


def to_hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, c)) * 255):02x}" for c in rgb)


def luminance(rgb: tuple[float, float, float]) -> float:
    """WCAG 2.x relative luminance."""
    r, g, b = (to_linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(first: tuple[float, float, float], second: tuple[float, float, float]) -> float:
    """WCAG 2.x contrast ratio, lighter over darker, from 1 to 21."""
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def cube_root(value: float) -> float:
    return math.copysign(abs(value) ** (1 / 3), value)


def shown(value: float, needs: float = 0.0) -> str:
    """A ratio to two decimals, or three when two would round a failing value up to its threshold."""
    if value < needs <= round(value, 2):
        return f"{value:.3f}:1"
    return f"{value:.2f}:1"


def srgb_to_oklch(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    r, g, b = (to_linear(c) for c in rgb)
    l_ = cube_root(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m_ = cube_root(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s_ = cube_root(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    lightness = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    bb = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    chroma = math.hypot(a, bb)
    hue = math.degrees(math.atan2(bb, a)) % 360 if chroma > 1e-6 else 0.0
    return lightness, chroma, hue


def oklch_to_linear(lightness: float, chroma: float, hue: float) -> tuple[float, float, float]:
    a = chroma * math.cos(math.radians(hue))
    b = chroma * math.sin(math.radians(hue))
    l_ = lightness + 0.3963377774 * a + 0.2158037573 * b
    m_ = lightness - 0.1055613458 * a - 0.0638541728 * b
    s_ = lightness - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_**3, m_**3, s_**3
    return (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )


def in_gamut(linear: tuple[float, float, float]) -> bool:
    return all(-1e-6 <= c <= 1 + 1e-6 for c in linear)


def oklch_to_srgb(lightness: float, chroma: float, hue: float) -> tuple[tuple[float, float, float], bool]:
    """Encoded sRGB, and whether the chroma had to be reduced to fit the gamut."""
    linear = oklch_to_linear(lightness, chroma, hue)
    reduced = False
    if not in_gamut(linear):
        reduced = True
        low, high = 0.0, chroma
        for _ in range(40):
            middle = (low + high) / 2
            if in_gamut(oklch_to_linear(lightness, middle, hue)):
                low = middle
            else:
                high = middle
        linear = oklch_to_linear(lightness, low, hue)
    clamped = tuple(max(0.0, min(1.0, c)) for c in linear)
    r, g, b = (to_encoded(c) for c in clamped)
    return (r, g, b), reduced


def declared_pairs(spec: dict, colours: dict) -> list[tuple[str, str, str]]:
    """Every declared (foreground, background, kind), with each kind and name validated once."""
    pairs = []
    for pair in spec.get("pairs", []):
        pairs.append((pair["fg"], pair["bg"], pair["kind"]))
    for group in spec.get("groups", []):
        members = group["members"]
        if "against" in group:
            pairs += [(member, group["against"], group["kind"]) for member in members]
        else:
            pairs += [(first, second, group["kind"]) for first, second in itertools.combinations(members, 2)]
    if not pairs:
        raise InputError("the spec declares no 'pairs' and no 'groups'")
    for fg, bg, kind in pairs:
        if kind not in THRESHOLDS:
            raise InputError(f"kind '{kind}' is not one of {', '.join(THRESHOLDS)}")
        for name in (fg, bg):
            if name not in colours:
                raise InputError(f"'{name}' is used in a pair and not declared in 'colours'")
    return pairs


def missing_values(colours: dict, themes: list[str]) -> set[tuple[str, str]]:
    """The (colour, theme) combinations that have no value."""
    missing = set()
    for name, values in colours.items():
        for theme in themes:
            if not isinstance(values, dict) or theme not in values:
                missing.add((name, theme))
    return missing


def check(spec: dict) -> tuple[list[str], int]:
    """The markdown table of every declared pair in every theme, and the count of failures."""
    themes = spec.get("themes", ["light", "dark"])
    colours = spec.get("colours")
    if not isinstance(colours, dict) or not colours:
        raise InputError("the spec has no 'colours' map")
    pairs = declared_pairs(spec, colours)
    missing = missing_values(colours, themes)
    rows = ["| theme | foreground | background | kind | ratio | needs | result |", "|---|---|---|---|---|---|---|"]
    failures = 0
    for theme in themes:
        for fg, bg, kind in pairs:
            if (fg, theme) in missing or (bg, theme) in missing:
                continue
            value = ratio(parse(colours[fg][theme]), parse(colours[bg][theme]))
            needs = THRESHOLDS[kind]
            passed = value >= needs
            failures += not passed
            verdict = "pass" if passed else f"FAIL {CRITERION[kind]}"
            rows.append(f"| {theme} | {fg} | {bg} | {kind} | {shown(value, needs)} | {needs}:1 | {verdict} |")
    for name, theme in sorted(missing):
        failures += 1
        rows.append(f"| {theme} | {name} | - | value | - | - | FAIL no {theme} value (themes THM-2) |")
    return rows, failures


def main(argv: list[str]) -> int:
    usage = "usage: contrast.py ratio <c1> <c2> | oklch <c> | hex <L> <C> <H> | check <spec.json>"
    if not argv:
        print(usage, file=sys.stderr)
        return 2
    command, args = argv[0], argv[1:]
    try:
        if command == "ratio" and len(args) == 2:
            print(shown(ratio(parse(args[0]), parse(args[1]))))
            return 0
        if command == "oklch" and len(args) == 1:
            lightness, chroma, hue = srgb_to_oklch(parse(args[0]))
            print(f"oklch({lightness:.4f} {chroma:.4f} {hue:.2f})")
            return 0
        if command == "hex" and len(args) == 3:
            lightness = float(args[0].rstrip("%")) / (100 if args[0].endswith("%") else 1)
            rgb, reduced = oklch_to_srgb(lightness, float(args[1]), float(args[2]))
            print(to_hex(rgb) + ("  (chroma reduced to fit sRGB)" if reduced else ""))
            return 0
        if command == "check" and len(args) == 1:
            spec = json.loads(Path(args[0]).read_text(encoding="utf-8"))
            rows, failures = check(spec)
            print("\n".join(rows))
            print(f"\n{failures} failing" if failures else "\nevery pair passes")
            return 1 if failures else 0
    except (InputError, KeyError, ValueError, OSError) as error:
        print(f"contrast.py: {error}", file=sys.stderr)
        return 2
    print(usage, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
