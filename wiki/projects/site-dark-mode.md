# Project — Site dark mode

Status: active

- **Owner:** lnevo
- **Status:** Active. DM1 (the base) is in review; DM2/DM3 follow it.
- **Code:** [`www/css/ops.css`](../../www/css/ops.css) (tokens) · [`www/js/theme.js`](../../www/js/theme.js) (stored choice, before paint) · [`www/js/nav.js`](../../www/js/nav.js) (the header button and menu row)

## Owner's choices (2026-12-05)

- The site follows the device's light/dark setting, with a toggle that is remembered.
- Dark palette: the owner chose A, the LCOS mast sheets' one (2026-12-05 compared against a warmer charcoal B, which was removed).
- No new look goes live without the owner's approval; nothing is deployed from DM1.

## How it works (DM1)

- `ops.css` `:root` holds semantic tokens (`--surface`, `--surface-raised`, `--text`, `--text-muted`, `--border`, `--link`, `--focus-ring`, `--status-ok|warn|danger|info` with `--on-status-*`, `-text` and `-bg` forms, `--code-bg`, `--stripe`, `--overlay`, `--shadow`) at the original light values. The old names (`--ink`, `--paper`, `--card`, `--rule`, `--ok`, `--signal` and the rest) alias them. `--brand` is the text colour; solid brand surfaces use `--brand-bg` and `--brand-bg-2` with `--on-brand`.
- Dark is `:root[data-theme="dark"]`, and `:root:not([data-theme="light"])` under `prefers-color-scheme: dark`, screen only (print stays light). The dark set is the LCOS mast sheets' dark, extended to the new tokens.
- `js/theme.js` runs in `<head>` of every page and generator output, applies `localStorage["hart-theme"]` (`light` or `dark`; none follows the device) before paint, and exposes `HARTTheme`.
- Header: a sun/moon button (`aria-pressed` when dark) and a Colours row in the menu (Device, Light, Dark) as the way back to the device setting.
- `library/lcos-sheets.html` and `library/lcos-differences.html` use the site theme; their own switch and the `lcs-theme` key are gone. Lamp colours stay fixed.
- Contrast ratios for every pairing are in the DM1 PR body.

## Rollout switch

Dark mode is off for visitors until DM2 and DM3 have migrated the pages. `LIVE` at the top of `www/js/theme.js` is the one switch (`var LIVE = false;`). While it is false the pages stay light: `<html>` has no `data-theme-live`, so the device-setting block of `ops.css` does not apply; a stored `hart-theme` is ignored; the header button and the Colours row are not drawn. `?theme=dark` or `?theme=light` (kept for the browser tab only) turns dark on for testing. The last migration PR sets `LIVE` to `true`, which turns on the device setting, the stored choice, the button and the row. `library/lcos-sheets.html` and `lcos-differences.html` keep their approved dark default while it is off: `<html data-theme-default="dark">` makes `theme.js` apply dark unless the visitor chose light, keep that choice in localStorage and draw the header button. When `LIVE` is true the attribute is ignored (those pages then follow the device setting and the stored choice like the others); remove it from both pages in that PR.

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
