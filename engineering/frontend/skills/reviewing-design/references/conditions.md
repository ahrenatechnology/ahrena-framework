# Design review conditions

The conditions `reviewing-design` applies. Each gives the state, how it is read, what exempts it when anything does, the correction, and its source: a condition of this plugin's frontend rules, a WCAG 2.2 success criterion (level in brackets), or one of the ten usability heuristics, numbered as Nielsen published them (1 visibility of system status, 2 match between system and the real world, 3 user control and freedom, 4 consistency and standards, 5 error prevention, 6 recognition rather than recall, 7 flexibility and efficiency of use, 8 aesthetic and minimalist design, 9 help users recognise, diagnose and recover from errors, 10 help and documentation). Severity is not fixed here: it follows `review-findings.md`, by whether the line is in the change.

"Read on" says which target the condition reaches: `wireframe`, `tokens` (a tokens file, a theme stylesheet, a palette or a design spec), or `code` (components and styles).

## Hierarchy

### HIE-1 The main information is not where the eye lands

- **State:** the element the project names as the screen's main information is not in view at 1280 by 800, or a secondary element is larger, heavier or placed before it.
- **Read on:** wireframe, code.
- **Correct:** move the main element up and give it the strongest type token of the view; demote the competitor.
- **Source:** `rules/density.md` DEN-2; heuristic 8.

### HIE-2 Two primary actions compete

- **State:** a view or region carries more than one action styled as primary.
- **Read on:** wireframe, code.
- **Exempt:** two primary actions in separate regions that never show at once.
- **Correct:** keep one primary action per region; style the others as secondary.
- **Source:** heuristic 8; heuristic 4.

## Typography

### TYP-1 A type style outside the tokens

- **State:** a font size, weight, line height or family written as a literal, or a type style the tokens do not define.
- **Read on:** code, tokens.
- **Correct:** use the type token for the role; add a token through the design system when none fits.
- **Source:** `rules/design-system.md` DS-1.

### TYP-2 Structure shown only by looks

- **State:** text styled as a heading that is not marked as one, a heading level skipped, or a list or table drawn with no list or table structure.
- **Read on:** wireframe (the heading levels it names), code.
- **Correct:** mark the heading with its level, the list as a list, the table as a table.
- **Source:** WCAG 2.2 SC 1.3.1 Info and Relationships (A); SC 2.4.6 Headings and Labels (AA).

### TYP-3 Text that does not survive resizing

- **State:** a fixed height or `overflow: hidden` that clips text at 200% zoom or with the text spacing SC 1.4.12 allows.
- **Read on:** code.
- **Correct:** let the container grow with its text, or truncate with the full text reachable.
- **Source:** WCAG 2.2 SC 1.4.4 Resize Text (AA); SC 1.4.12 Text Spacing (AA).

## Layout and density

### LAY-1 Spacing off the compact scale, tall rows, decoration

- **State:** a spacing value not in the compact scale, a list or table row taller than 32 px, or an area that carries no information or action.
- **Read on:** wireframe, code.
- **Correct:** use the compact spacing token, bring the row to 32 px, remove the decorative area.
- **Source:** `rules/density.md` DEN-1.

### LAY-2 Content that needs scrolling both ways

- **State:** at 320 CSS px wide, content other than a data table, map or diagram scrolls horizontally.
- **Read on:** wireframe (a layout with no narrow arrangement), code.
- **Correct:** reflow to one column at that width.
- **Source:** WCAG 2.2 SC 1.4.10 Reflow (AA).

## Flows

### FLO-1 A dead end

- **State:** a screen or state with no way forward or back: an error with no next step, a modal with no close, a wizard step with no back.
- **Read on:** wireframe, code.
- **Correct:** add the exit the scenario needs.
- **Source:** heuristic 3; WCAG 2.2 SC 2.1.2 No Keyboard Trap (A) when the dead end traps the keyboard.

### FLO-2 An irreversible action with no guard

- **State:** a destructive, financial or data-submitting action with no confirmation, review step or undo.
- **Read on:** wireframe, code.
- **Correct:** add a confirmation naming what will happen, or an undo.
- **Source:** heuristic 5; WCAG 2.2 SC 3.3.4 Error Prevention (Legal, Financial, Data) (AA).

### FLO-3 Asking twice

- **State:** a step asks for information the person already gave in the same process, with no pre-filled value or choice to reuse it.
- **Read on:** wireframe, code.
- **Exempt:** re-entry for security, such as confirming a password.
- **Correct:** pre-fill it or offer it for selection.
- **Source:** WCAG 2.2 SC 3.3.7 Redundant Entry (A); heuristic 6.

### FLO-4 A cognitive test to log in

- **State:** an authentication step that requires recalling, transcribing or solving something, with no alternative and no support for paste or a password manager.
- **Read on:** wireframe, code.
- **Correct:** allow paste and autofill, or offer a method with no cognitive test.
- **Source:** WCAG 2.2 SC 3.3.8 Accessible Authentication (Minimum) (AA).

## States

### STA-1 A state the scenario reaches is missing

- **State:** a screen the behaviour reaches has no empty, loading, error or populated state drawn or built, or no state for missing permission where the scenario has one.
- **Read on:** wireframe, code.
- **Correct:** draw or build the missing state.
- **Source:** `rules/screen-fidelity.md` UI-2.

### STA-2 An empty state that does not say what to do

- **State:** an empty state that shows nothing, or only says it is empty, with no next action.
- **Read on:** wireframe, code.
- **Correct:** say in at most 20 words what to do next and offer the action.
- **Source:** `rules/screen-fidelity.md` UI-2, as `rules/density.md` reads an empty state; heuristic 1.

### STA-3 An error that does not help recover

- **State:** an error that does not name what failed, or offers no way to fix or retry, or discards what the person entered.
- **Read on:** wireframe, code.
- **Correct:** name the field or the operation, say how to fix it, keep the input.
- **Source:** WCAG 2.2 SC 3.3.1 Error Identification (A); SC 3.3.3 Error Suggestion (AA); heuristic 9.

### STA-4 A status change nobody hears

- **State:** a loading, saved, error or result-count message that appears without focus moving to it and is not exposed as a status (`role="status"`, `aria-live`).
- **Read on:** code; wireframe when it marks no announcement for a status.
- **Correct:** expose the message as a status region.
- **Source:** WCAG 2.2 SC 4.1.3 Status Messages (AA); heuristic 1.

## Microcopy

### CPY-1 Text longer than its role allows

- **State:** a button or label over 3 words, a title over 6, supporting text over 20, or an explanatory paragraph on a screen.
- **Read on:** wireframe, code.
- **Exempt:** text the strings file marks `legal`.
- **Correct:** cut to the limit.
- **Source:** `rules/screen-text.md` VOZ-2.

### CPY-2 Filler

- **State:** a decorative emoji, an exclamation mark, or a string that repeats a label on the same screen.
- **Read on:** wireframe, code.
- **Correct:** remove it.
- **Source:** `rules/screen-text.md` VOZ-3.

### CPY-3 A label that does not say what it does

- **State:** a link or button whose text does not name its result out of context ("click here", "more", "OK" on a destructive action), or a form label that does not say what goes in.
- **Read on:** wireframe, code.
- **Correct:** name the action's result or the field's content.
- **Source:** WCAG 2.2 SC 2.4.4 Link Purpose (In Context) (A); SC 2.4.6 Headings and Labels (AA); heuristic 2.

### CPY-4 One thing, two names

- **State:** the same action, object or state named differently on two screens or in two places, or a term other than the project's ubiquitous language.
- **Read on:** wireframe, code.
- **Correct:** use one name, the project's.
- **Source:** WCAG 2.2 SC 3.2.4 Consistent Identification (AA); heuristic 4.

## Usability

### HEU-1 Recall where recognition would do

- **State:** a step that needs a value, code or choice the person saw on another screen and must remember.
- **Read on:** wireframe, code.
- **Correct:** show the value where it is needed, or offer it as a choice.
- **Source:** heuristic 6.

### HEU-2 Affordance that misleads

- **State:** an element that looks interactive and is not, or an interactive element styled as plain text with no other cue.
- **Read on:** wireframe, code.
- **Correct:** style it from the design-system component for what it does.
- **Source:** heuristic 4; `rules/design-system.md` DS-2.

### HEU-3 No way out of a long operation

- **State:** an operation that runs for more than 10 seconds with no progress shown or no way to cancel.
- **Read on:** wireframe, code.
- **Correct:** show progress and offer cancel.
- **Source:** heuristic 1; heuristic 3.

## Accessibility

Every colour pair here is computed with `skills/designing-visual-systems/scripts/contrast.py`, in both themes. A pair whose values cannot be read from the change or the tokens is `unchecked`, never estimated.

### ACC-1 Text contrast below 4.5:1

- **State:** text or an image of text below 4.5:1 against its background, in either theme.
- **Read on:** tokens, code; wireframe when it names colours.
- **Correct:** use the text token whose pair passes; change the token's value through the design system when none does.
- **Source:** WCAG 2.2 SC 1.4.3 Contrast (Minimum) (AA); `rules/accessibility.md` A11Y-3; `rules/themes.md`, contrast per theme.

### ACC-2 Non-text contrast below 3:1

- **State:** a control's boundary, a focus indicator, an icon that carries meaning, or a data series below 3:1 against the colour beside it, in either theme.
- **Read on:** tokens, code.
- **Correct:** darken or lighten by OKLCH lightness until the pair passes, or separate adjacent series with a gap in the surface colour.
- **Source:** WCAG 2.2 SC 1.4.11 Non-text Contrast (AA); `rules/accessibility.md` A11Y-3.

### ACC-3 Colour as the only cue

- **State:** an error, a status, a required field, a link in text or a data series told apart by colour alone.
- **Read on:** wireframe, tokens (a palette with no second cue), code.
- **Correct:** add a second cue: an icon, a label, a pattern, an underline.
- **Source:** WCAG 2.2 SC 1.4.1 Use of Color (A).

### ACC-4 Focus not visible, or hidden

- **State:** a focusable element with no visible focus indicator, or one that a sticky header, footer or overlay covers entirely when focused.
- **Read on:** code, tokens (no focus token, or one below 3:1).
- **Correct:** use the focus token; give sticky regions scroll padding.
- **Source:** WCAG 2.2 SC 2.4.7 Focus Visible (AA); SC 2.4.11 Focus Not Obscured (Minimum) (AA); `rules/accessibility.md` A11Y-3.

### ACC-5 Not operable by keyboard, or in the wrong order

- **State:** a function a pointer reaches and the keyboard does not, a focus order that does not follow the reading order, or a keyboard trap.
- **Read on:** wireframe (the focus order of a modal or a flow), code.
- **Correct:** make it a native control or give it the keyboard handling of its pattern; order the focus as it reads.
- **Source:** WCAG 2.2 SC 2.1.1 Keyboard (A); SC 2.1.2 No Keyboard Trap (A); SC 2.4.3 Focus Order (A).

### ACC-6 A target too small

- **State:** a pointer target smaller than 24 by 24 CSS px without the spacing the exception requires.
- **Read on:** code, tokens (a control size token under 24 px), wireframe when it gives sizes.
- **Exempt:** the exceptions of SC 2.5.8 (spacing, inline, equivalent control, user agent, essential).
- **Correct:** bring it to 24 by 24, or space it.
- **Source:** WCAG 2.2 SC 2.5.8 Target Size (Minimum) (AA); `rules/accessibility.md` A11Y-3.

### ACC-7 A control a screen reader cannot name

- **State:** an interactive element with no accessible name, a name that does not contain its visible label, a custom widget with no role, or a state (expanded, selected, checked) not exposed.
- **Read on:** code; wireframe when an icon-only control has no name.
- **Correct:** use the native element or the ARIA role, name and states of its pattern; start the accessible name with the visible label.
- **Source:** WCAG 2.2 SC 4.1.2 Name, Role, Value (A); SC 2.5.3 Label in Name (A).

### ACC-8 An image with no text alternative

- **State:** an image or icon that carries meaning with no text alternative, or a decorative one that a screen reader announces.
- **Read on:** code, wireframe.
- **Correct:** give it alternative text that serves the same purpose, or hide the decorative one.
- **Source:** WCAG 2.2 SC 1.1.1 Non-text Content (A).

### ACC-9 Dragging as the only way

- **State:** an operation done by dragging (reorder, slider, map pan) with no single-pointer alternative.
- **Read on:** wireframe, code.
- **Correct:** add buttons or a single-tap alternative.
- **Source:** WCAG 2.2 SC 2.5.7 Dragging Movements (AA).

### ACC-10 Flashing content

- **State:** content that flashes more than three times in one second.
- **Read on:** code, tokens (an animation token).
- **Correct:** slow or remove the flash.
- **Source:** WCAG 2.2 SC 2.3.1 Three Flashes or Below Threshold (A).

## Design system and themes

### DSC-1 A hand-written value

- **State:** a colour, spacing, radius or shadow written as a literal in a new line.
- **Read on:** code.
- **Correct:** use the token.
- **Source:** `rules/design-system.md` DS-1.

### DSC-2 A parallel component

- **State:** a button, input, modal or other element built by hand where the library has one.
- **Read on:** code, wireframe (a control the library lacks, drawn as if it existed).
- **Correct:** use the library's; add a missing one to the design system first.
- **Source:** `rules/design-system.md` DS-2.

### DSC-3 A brand asset varied

- **State:** a logo, brand colour or font recoloured, stretched or substituted.
- **Read on:** code, tokens.
- **Correct:** use the file from `docs/brand/` as it is.
- **Source:** `rules/design-system.md` BRD-1.

### DSC-4 A colour in one theme only

- **State:** a colour token with no value in one theme, a theme stylesheet that defines a token the other does not, or a screen that renders in one theme only.
- **Read on:** tokens, code.
- **Correct:** give the token both values; render the screen in both.
- **Source:** `rules/themes.md` THM-2; THM-1.

### DSC-5 A palette whose order or neighbours fail

- **State:** a sequential or diverging palette whose OKLCH lightness is not monotonic along its order, or a categorical palette whose worst adjacent pair is below 3:1 with no gap or second cue.
- **Read on:** tokens.
- **Correct:** reorder or rebuild the tones by lightness; alternate light and dark tones in a categorical palette, or separate its marks.
- **Source:** WCAG 2.2 SC 1.4.1 Use of Color (A), order told by hue alone; SC 1.4.11 Non-text Contrast (AA).

### DSC-6 A breaking change shipped as compatible

- **State:** a visual library change that removes or renames a token, class, theme file or prop, changes a token's role, moves a stylesheet or changes the default theme, released as a minor or patch version.
- **Read on:** tokens, code (the library's version).
- **Correct:** release it as a major, or keep the old name as an alias until the next major.
- **Source:** `ahrena-engineering-fundamentals:rules/contract-first.md` condition 5.
