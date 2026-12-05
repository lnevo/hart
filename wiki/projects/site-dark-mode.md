# Project — Site dark mode

Status: active
Goal: Moves every website colour onto shared settings so the site has a dark look, turned on with a header button. The work is live; a few drawings that stay white in dark and the close-out remain.

- **Owner:** lnevo
- **Status:** Active. All lanes merged and deployed. The owner approved dark on 2026-12-05 after the contrast lift (#1690); `LIVE` is true, so the header button and the Colours row are on. Light stays the default.
- **Code:** [`www/css/ops.css`](../../www/css/ops.css) (tokens) · [`www/js/theme.js`](../../www/js/theme.js) (stored choice, before paint) · [`www/js/nav.js`](../../www/js/nav.js) (the header button and menu row)

## Owner's choices (2026-12-05)

- ~~The site follows the device's light/dark setting~~. Changed the same day: light is the default for everyone; dark is never the default. A visitor turns dark on with the header button or picks Device in the Colours row; the choice is remembered.
- Dark palette: the owner chose A, the LCOS mast sheets' one (2026-12-05 compared against a warmer charcoal B, which was removed).
- No new look goes live without the owner's approval; nothing is deployed from DM1.

## How it works (DM1)

- `ops.css` `:root` holds semantic tokens (`--surface`, `--surface-raised`, `--text`, `--text-muted`, `--border`, `--link`, `--focus-ring`, `--status-ok|warn|danger|info` with `--on-status-*`, `-text` and `-bg` forms, `--code-bg`, `--stripe`, `--overlay`, `--shadow`) at the original light values. The old names (`--ink`, `--paper`, `--card`, `--rule`, `--ok`, `--signal` and the rest) alias them. `--brand` is the text colour; solid brand surfaces use `--brand-bg` and `--brand-bg-2` with `--on-brand`.
- Dark is `:root[data-theme="dark"]`, and `:root[data-theme="device"]` under `prefers-color-scheme: dark`, screen only (print stays light). The dark set is the LCOS mast sheets' dark, extended to the new tokens.
- `js/theme.js` runs in `<head>` of every page and generator output, applies `localStorage["hart-theme"]` (`light`, `dark` or `device`; none means the page default, light) as `data-theme` before paint, and exposes `HARTTheme`.
- Header: a sun/moon button (`aria-pressed` when dark) and a Colours row in the menu (Light, Dark, Device).
- `library/lcos-sheets.html` and `library/lcos-differences.html` use the site theme; their own switch and the `lcs-theme` key are gone. Lamp colours stay fixed.
- Contrast ratios for every pairing are in the DM1 PR body.

## Rollout switch

`LIVE` is true since 2026-12-05 (owner's approval). How it worked before: `LIVE` at the top of `www/js/theme.js` is the one switch (`var LIVE = false;`). While it is false a stored `hart-theme` is ignored and the header button and the Colours row are not drawn, so every page is light. `?theme=dark`, `?theme=light` or `?theme=device` (kept for the browser tab only) turns it on for testing. Setting `LIVE` to `true` turns on the stored choice, the button and the row; with no choice a page stays light. `library/lcos-sheets.html` and `lcos-differences.html` keep their approved dark default with `<html data-theme-default="dark">`, before and after the switch: dark unless the visitor chose otherwise, with the header button drawn.

## Lanes

| Lane | What | State |
|------|------|-------|
| D0 | Dashboard fix | open |
| DM1 | Tokens, dark sets, theme.js, toggle, ops.css literals, lcos-sheets | in review |
| DM2 | Other stylesheets (`css/*.css`, `play/`, `exam/`, `remote/`) onto tokens; contrast fixes from the Website UX card | next |
| DM3 | Pages with their own `<style>`, style attributes, page generators, the pipeline map page; contrast fixes from the Website UX card | after DM2 starts |
| UX-A | Tap targets, scrollers, overflow | after DM1 |
| UX-B | JS-off content, jump lists, glosses | parallel |
| UX-C | Page weight | parallel |
| check | `check_colour_literals.py` (per-file count may not rise against the base commit; swapping one literal for another in a different file passes) and `check_token_contrast.py` | in review |

## Colour literals left (DM1 end, outside token definitions and print rules)

About 1232 in 50 files (hex, rgb and hsl in CSS values, `<style>` blocks, `style=` and SVG presentation attributes, and the scripts under `www/scripts`). Most: `tools/ops/pipeline_map_page.html` 148, `css/clinic.css` 40, `play/play.css` 31, `tools/ops/build_pipeline_map.py` 25, `tools/anyrail/levels_page.py` 24, `operators/cards/index.html` 24, `ai/clinic.html` 22, `exam/answers.html` 21, `scripts/build_exam_answers.js` 21, `behind/layout-docs.html` 13, `css/wiring.css` 13, `scripts/layout_docs_template.html` 13, `exam/run.css` 12, `404.html` 11, `css/lineage.css` 10, `play/answers.html` 10, `scripts/build_play_answers.js` 10, `css/article.css` 9, `css/archive.css` 7. `ops.css` has 2, both in print rules.
