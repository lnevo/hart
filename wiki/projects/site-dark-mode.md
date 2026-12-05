# Project — Site dark mode

Status: active

- **Owner:** lnevo
- **Status:** Active. DM1 (the base) is in review; the palette pick and DM2/DM3 come after it.
- **Code:** [`www/css/ops.css`](../../www/css/ops.css) (tokens) · [`www/js/theme.js`](../../www/js/theme.js) (stored choice, before paint) · [`www/js/nav.js`](../../www/js/nav.js) (the header button and menu row)

## Owner's choices (2026-12-05)

- The site follows the device's light/dark setting, with a toggle that is remembered.
- Dark palette: probably the LCOS mast sheets' one, with a second option to compare. The pick decides DM2/DM3.
- No new look goes live without the owner's approval; nothing is deployed from DM1.

## How it works (DM1)

- `ops.css` `:root` holds semantic tokens (`--surface`, `--surface-raised`, `--text`, `--text-muted`, `--border`, `--link`, `--focus-ring`, `--status-ok|warn|danger|info` with `--on-status-*`, `-text` and `-bg` forms, `--code-bg`, `--stripe`, `--overlay`, `--shadow`) at the original light values. The old names (`--ink`, `--paper`, `--card`, `--rule`, `--ok`, `--signal` and the rest) alias them. `--brand` is the text colour; solid brand surfaces use `--brand-bg` and `--brand-bg-2` with `--on-brand`.
- Dark is `:root[data-theme="dark"]`, and `:root:not([data-theme="light"])` under `prefers-color-scheme: dark`, screen only (print stays light). Palette A is the LCOS mast sheets' dark. Palette B (warmer charcoal) is selected by `data-palette="b"`, set by `?palette=b` for this tab only; it is removed after the pick.
- `js/theme.js` runs in `<head>` of every page and generator output, applies `localStorage["hart-theme"]` (`light` or `dark`; none follows the device) before paint, and exposes `HARTTheme`.
- Header: a sun/moon button (`aria-pressed` when dark) and a Colours row in the menu (Device, Light, Dark) as the way back to the device setting.
- `library/lcos-sheets.html` and `library/lcos-differences.html` use the site theme; their own switch and the `lcs-theme` key are gone. Lamp colours stay fixed.
- Contrast ratios for every pairing are in the DM1 PR body.

## Lanes

| Lane | What | State |
|------|------|-------|
| D0 | Dashboard fix | open |
| DM1 | Tokens, dark sets, theme.js, toggle, ops.css literals, lcos-sheets | in review |
| DM2 | Other stylesheets (`css/*.css`, `play/`, `exam/`, `remote/`) onto tokens; contrast fixes from the Website UX card | after the palette pick |
| DM3 | Pages with their own `<style>`, style attributes, page generators, the pipeline map page; contrast fixes from the Website UX card | after DM2 starts |
| UX-A | Tap targets, scrollers, overflow | after DM1 |
| UX-B | JS-off content, jump lists, glosses | parallel |
| UX-C | Page weight | parallel |
| check | `check_colour_literals.py` (a PR may not add literals) and `check_token_contrast.py` | in review |

## Colour literals left (DM1 end, outside token definitions and print rules)

About 423 in 37 files. Most: `tools/ops/pipeline_map_page.html` 148, `css/clinic.css` 40, `play/play.css` 31, `tools/ops/build_pipeline_map.py` 25, `tools/anyrail/levels_page.py` 24, `operators/cards/index.html` 24, `ai/clinic.html` 22, `exam/answers.html` 21, `scripts/build_exam_answers.js` 21, `behind/layout-docs.html` 13, `css/wiring.css` 13, `scripts/layout_docs_template.html` 13, `exam/run.css` 12, `404.html` 11, `css/lineage.css` 10, `play/answers.html` 10, `scripts/build_play_answers.js` 10, `css/article.css` 9, `css/archive.css` 7. `ops.css` has 2, both in print rules.
