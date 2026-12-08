# Design spec: the change in one line

Copied by step 7 of `SKILL.md` to the path the project's component map sanctions for design documents. Replace every line in brackets, and delete this paragraph.

- Issue: [the issue and the acceptance criteria this spec serves]
- Library: [the library or visual system, and its current version]
- Contrast input: [the path of the JSON file `contrast.py check` reads, committed beside this spec]

## Change

[What changes for whoever uses the library, in two or three sentences: which tokens, scales, themes or palettes, and which consumers see it.]

## Tokens

| Token | Role | Light | Dark | Was |
|---|---|---|---|---|
| [semantic name] | [text, surface, border, focus, series] | [value] | [value] | [old value, or new] |

## Scales and palettes

[Each scale: its hue, its OKLCH steps and the hex of each. Each palette: its kind (categorical, sequential, diverging), its members in order, and the second cue that keeps colour from being the only means.]

## Contrast

[The table `contrast.py check` printed for the contrast input, pasted unchanged, both themes. Its last line reads "every pair passes", or each failing row is an open question below.]

## Version impact

[The impact from `references/versioning.md`, the row that decides it, and, on a major, what a consumer changes to upgrade.]

## Open questions

[Each decision for the design owner, with the options and the one recommended; or "none".]

## Approval

[Left empty by the agent that wrote this spec. Filled on approval with who approved and the date.]
