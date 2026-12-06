# Project — Site dark mode

Status: done (2026-12-05)
Goal: Moved every website colour onto shared settings so the site has a dark look, turned on with a header button. Done and live since 2026-12-05; light stays the default.

Closed 2026-12-05 by hart-43 (the owner noticed the project still open on the portal; every lane had merged). Left on purpose: image diagrams drawn for white paper (layout drawings, schematic sheets) keep a light paper frame in dark and are not recoloured (#1690). The 703 colour literals left in 14 files cannot grow (`check_colour_literals.py`); moving them to tokens belongs to the data-masters follow-up named on [Process reset](../../../../wiki/projects/process-reset.md) under Next projects.

- **Owner:** lnevo
- **Status:** Active. All lanes merged and deployed. The owner approved dark on 2026-12-05 after the contrast lift (#1690); `LIVE` is true, so the header button and the Colours row are on. Light stays the default.
- **Code:** [`www/css/ops.css`](../../../../www/css/ops.css) (tokens) · [`www/js/theme.js`](../../../../www/js/theme.js) (stored choice, before paint) · [`www/js/nav.js`](../../../../www/js/nav.js) (the header button and menu row)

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
| DM1 | Tokens, dark sets, theme.js, toggle, ops.css literals, lcos-sheets; colour-literal and token-contrast checks | merged (#1675) |
| DM2 | Other stylesheets onto tokens, contrast fixes | merged (#1683) |
| DM3 | Pages with their own styles and the page generators onto tokens | merged (#1682) |
| DM4 | Last gaps and a full dark sweep | merged (#1685) |
| Contrast | More contrast for dark cards, borders and lane heads | merged (#1690) |
| Opt-in | Light is the default; dark only when the visitor picks it | merged (#1688) |
| Live | Header button and Colours row on (`LIVE` true) | merged (#1697) |
| UX-A | Tap targets, scrollers, overflow at 375 px | merged (#1684) |
| UX-B | JS-off content, jump lists, glosses | merged |
| UX-C | Page weight on the heaviest pages | merged (#1673) |
| D0 | Dashboard fix | merged |

## Colour literals left (DM1 end, outside token definitions and print rules)

About 1232 in 50 files (hex, rgb and hsl in CSS values, `<style>` blocks, `style=` and SVG presentation attributes, and the scripts under `www/scripts`). Most: `tools/ops/pipeline_map_page.html` 148, `css/clinic.css` 40, `play/play.css` 31, `tools/ops/build_pipeline_map.py` 25, `tools/anyrail/levels_page.py` 24, `operators/cards/index.html` 24, `ai/clinic.html` 22, `exam/answers.html` 21, `scripts/build_exam_answers.js` 21, `behind/layout-docs.html` 13, `css/wiring.css` 13, `scripts/layout_docs_template.html` 13, `exam/run.css` 12, `404.html` 11, `css/lineage.css` 10, `play/answers.html` 10, `scripts/build_play_answers.js` 10, `css/article.css` 9, `css/archive.css` 7. `ops.css` has 2, both in print rules.
