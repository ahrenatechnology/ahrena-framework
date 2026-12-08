# The version impact of a visual-library change

Read by step 6 of `SKILL.md`. A visual library's tokens, class names, theme files and component props are its published contract: a consumer builds against them. A change that removes or narrows any of them ships under a new major version, as [`contract-first`](../../../../fundamentals/rules/contract-first.md) condition 5 states for any contract.

| The change | Impact | Why |
|---|---|---|
| a token, class, theme file or prop removed or renamed | major | a consumer that names it breaks |
| a token's role changed (a `text` token now meant for borders) | major | a consumer using it for the old role now fails contrast |
| the default theme changed, or the theme switch mechanism changed | major | every consumer renders differently without opting in |
| a stylesheet's path moved (`/v1/dark.css` to `/v2/dark.css`) | major | a consumer's link breaks |
| a token, a theme or a stylesheet added, the old ones kept | minor | nothing a consumer names changes |
| a token's value changed within its role, every declared pair still passing | minor | the look changes, the contract holds |
| a value corrected to meet a threshold it failed | patch | the contract promised the threshold |

A deprecation is minor: keep the old name as an alias of the new one for at least one minor version, and say in the spec when the major removes it.

## Where this stops

The impact is computed from the change; the version number and the release date are the library owner's.
