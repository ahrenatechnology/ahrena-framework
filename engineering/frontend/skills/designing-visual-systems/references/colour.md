# Colour for a visual system

Read by steps 3 and 4 of `SKILL.md`. Every value below is computed with `scripts/contrast.py`, never judged by eye: two colours that look far apart can sit at 1.4:1.

## Scales in OKLCH

Build a tonal scale in OKLCH, not in hex or HSL. OKLCH's lightness `L` tracks perceived lightness, so equal steps of `L` look like equal steps; HSL's lightness does not, and a yellow and a blue at the same HSL lightness differ by more than 5:1.

1. Convert the anchor colour: `contrast.py oklch <hex>`. Keep its hue `H`.
2. Choose the steps by lightness: a scale of 10 tones runs `L` from about 0.97 down to about 0.20, evenly or eased at the ends.
3. Lower the chroma toward both ends, where the sRGB gamut narrows. `contrast.py hex <L> <C> <H>` says when it had to reduce the chroma to fit; a scale whose tones all report a reduction is asking for more chroma than the hue holds.
4. Name tones by step (`blue.100` to `blue.900`) in the primitive layer, and by role (`text.primary`, `surface.raised`, `border.control`) in the semantic layer. Screens use the semantic layer only.

## The brand colour against contrast

The brand colour is taken from `docs/brand/` as it is ([`design-system`](../../../rules/design-system.md) BRD-1). When it fails a pair it is used in, do not shift it silently:

- keep it where it passes (a fill behind large white text, an accent beside a 3:1 boundary);
- for the failing role, propose a tone of the brand scale at the same hue whose `L` passes, as a new semantic token, and put that proposal to the design owner in the spec's open questions;
- never lower a threshold to keep a colour.

## Palettes for data

| Kind | Use | Built as | Checked as |
|---|---|---|---|
| categorical | unordered series | distinct hues; alternate light and dark tones so neighbours differ in `L` | every adjacent pair 3:1 (`adjacent`), each series 3:1 against the surface (`non-text`), and a second cue (label, pattern, marker) so colour is not the only means (SC 1.4.1) |
| sequential | ordered magnitude | one hue, or two close hues, with `L` strictly monotonic | the lightest and darkest step against the surface; the order readable by lightness alone |
| diverging | magnitude around a midpoint | two hues, a neutral midpoint, `L` symmetric on each side | each end against the surface; both arms monotonic |

A categorical palette built on one brand hue is a sequential palette pretending to be categorical: its tones differ only in `L`, so adjacent tones sit close to 1:1. Check the worst pair, not the average: the `groups` form of the spec checks every pair of members.

Past 6 to 8 categorical series no palette keeps every pair at 3:1; group the rest, or separate adjacent marks with a gap in the surface colour and declare the pair against the surface instead.

## Light and dark themes

A dark theme is a second set of values for the same semantic tokens, not an inversion of the light one.

- Surfaces get lighter as they rise; shadows carry less, so elevation is shown by `L`.
- Lower the chroma of saturated tones on dark surfaces; a light-theme blue at full chroma vibrates on near-black.
- Every pair the light theme declares is declared for dark too and computed again ([`themes`](../../../rules/themes.md) THM-2, and its "Contrast is judged per theme").
- A theme delivered as a separate stylesheet still reads the same token names; a token that exists only in the dark stylesheet fails THM-2.

## Where this stops

This page gives the method. The values come from the script and the brand files, and the choice between two passing options is the design owner's.
