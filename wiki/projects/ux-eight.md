# UX eight (2026-12-07)

Status: active
Coordinator: hart-24, since 2026-12-07 15:13

Goal: Every website UX area at 8 or more, measured by a script with fixed rules instead of by agents choosing their own, and the close-out gaps and the follow-ups left by [scores uplift](scores-uplift.md) cleared.

The 2026-12-07 rescore (#1839) published UX at 8.0 with four areas under 8: Mobile 7, Weight 7, Clarity 7.5, Content 7.5. Its three slice agents each measured their own way (tap targets by height on two slices and by height or width on the third; weight summed three ways), so twice a score moved because the counting changed. The advisor (Fable, 2026-12-07) found that part of the Weight and Clarity gap is that counting: /photos/ loads 0.49 MB on arrival and is not empty with JS off; pipeline-map is 170 KB on the wire. Its report is in the session's progress note `advisor-ux-uplift.md`.

## Owner decisions (2026-12-07)

1. The layout's era becomes 2000 to 2016 everywhere, so the POHC interchange fits. The Neville article's era paragraph is rewritten for it and says PIR (1996 to 2000) ran the line just before the setting.
2. /photos/ gets a "show more" to keep it light. It is a new look, so it goes through `panel-approval` first.
3. Tap targets on shared page parts grow by invisible padding only (padding with an equal negative margin, as `www/css/ops.css` already does). On /sitemap/ and the pipeline-map filter rail, where 40 px targets would overlap, rows are spaced to 40 px at phone width only; a visible change, shown to the owner first.
4. The panel-evolution videos stop autoplaying: a poster each, nothing downloaded until played.
5. The scripted UX score publishes only if it beats the published 8.0. The scoring script is for this plan; it is not a ruling.

## How this wave works

- Scoring is a script with fixed rules (U-L0); agents judge only Content and what the numbers miss. The rubric thresholds are frozen and run on the live site before any site lane merges, so the baseline is known first.
- The rule for every measure: what a phone browser does at 375 px, never the page source. Weight is the bytes transferred (CDP, cache off) after a full scroll of the default view, with the on-arrival figure beside it. A tap target is at least 40 px in both dimensions, is what `elementFromPoint` returns at its centre and does not intersect another target. Clarity renders with script execution disabled.
- Every site lane shows `ux_measure` before and after, for all eight areas, on the pages it touched. Measurements and full checks run on the Windows box (`tools/hosts/win_run.sh`), so the Mac's editing slots go to lanes.
- The script runs on the full site after each site lane merges, so a drop shows at the merge that caused it. One fix-up lane is kept between the last site merge and the rescore.
- A lane stops after two failed reviews on the same direction and asks for a new one (scores uplift retro).
- A visible change is shown on the live page before it is called done (R22); a new look goes through `panel-approval` first.

## Lanes

| Lane | What | Agent |
|---|---|---|
| U-L0 | Scripted UX scoring: `tools/agent/ux_measure.py` (headless Chrome over the slice pages, the rules above, JSON cached by commit) and `tools/agent/ux_rubric.toml` (thresholds per area); `rescore.js` runs it for the eight measurable areas and gives Content a fixed claim and conflict list; tests on fixture pages, the plants page included (its count could not be reproduced); then a baseline run on the live site | process-engineer |
| U-L1 | Mobile: tap targets on the shared page parts (Home logo, footer, Back and Back-to-top links, crew-sheet print boxes, screen only), then helix; /sitemap/ rows spaced at phone width; owns `www/css/ops.css`, `www/js/nav.js` and `www/sitemap/index.html` | site-builder |
| U-L2 | Weight: panel-evolution videos without autoplay; WebP in the static photos copy (`www/scripts/portal_nojs_photos.py`); schematic-maps-article plan images; /photos/ "show more" after panel approval | site-builder |
| U-L3 | Clarity: JS-off content for lcos-differences, lcos-sheets (from `data/lcos-sheets.json`) and opspro-showcase-guide (its .md converted at build), in noscript or replaced by script, never a second h1; the layout map's noscript summary; a lede on each crew/maps sheet; the tap fixes on the two LCOS pages | site-builder |
| U-L4 | Content: the era to 2000 to 2016 (`www/index.html`, the Neville article .html and .md, `www/scripts/provenance.json`), and the three other conflicts (CSX and the P&LE, the PC&Y years, POHC 'assembled in 1996'); `archive-researcher` brings sources, the owner picks the wording, `site-builder` writes it | archive-researcher, site-builder |
| U-L5 | Navigation: jump lists on about, coke-making, /docs/, the publication standards, exam/run, the ap pages, ai/clinic and the cut lists, in the existing `.jump` style; the `#top` id on /build/ | site-builder |
| U-L6 | pipeline-map, all in `tools/ops/build_pipeline_map.py`: controls at 40 px with the filter rail spaced at phone width, the three scrollers reachable by keyboard, a noscript summary | site-builder |
| U-L7 | Close-out: `make close-project` also updates the home page's Active projects line; the portal shows a done project's unfinished lanes as closed, not running (`tools/status/work.py`); orient warns on an active page whose lanes all merged with nothing open; `/done`, the `lane` workflow and the dashboard skill run `make close-project` when a project ends | process-engineer |
| U-L8 | Lane worktrees link `media/`, so a site lane can use the original photos (scores uplift follow-up 6) | process-engineer |
| U-L9 | Scores uplift follow-ups 3 to 5: rescore branch names that still collide; a merged lane's ETA warning that does not clear; the guard false blocks, keeping `test_the_bypasses_found_in_lane_s_l4_stay_refused` passing | process-engineer |
| U-L10 | Fix-up: whatever the per-merge script runs show dropped | site-builder |
| U-L11 | Rescore UX with the script; publish only if it beats 8.0 | rescore workflow |
| U-L12 | Portal lane descriptions and a portal-data check (owner, via hart-0a); starts after U-L7 (#1845) merges, since both touch `tools/status/work.py` and the dashboard skill. [Scope](#u-l12-scope) | process-engineer |

## U-L12 scope

Measured on 2026-12-07: 82 of 133 portal lanes have no description; every ux-eight and scores-uplift lane is empty. `work.py` reads only a `| Lane | What |` table, the missing-row warning runs only from `make wt`, which workflow lanes skip, and it is a warning nobody sees.

- The portal reads a lane's description from a What or Work column, and the lane workflow logs the first sentence of each brief as the lane's `what`, the page row as the fallback.
- The lane workflow and `make wt LANE=` stop when a lane has no description, as `make ready` stops on a stale ETA.
- One check over `work.json`: a what on each lane, an ETA on running lanes, a known status, no project running with every lane merged. It runs in CI on a fixture and in the minute portal build, which shows "lanes missing data: N" under Agents are handling; the count is reported before and after.
- The dashboard skill's lane step matches.

## Next

1. Wave A, now: U-L0, U-L4 (research first), U-L5, U-L7, U-L8.
2. U-L12 once #1845 merges.
3. Wave B, once U-L0's rules are frozen and its baseline is in: U-L1, U-L2, U-L3, U-L6, U-L9. U-L2's image work waits for U-L8.
4. Wave C: one site deploy shown live, the script on the full site, U-L10, then U-L11.
