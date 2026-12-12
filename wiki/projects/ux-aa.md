# UX rubric to WCAG AA (2026-12-11)

Status: active
Lead: ux-aa, since 2026-12-12 02:14

Goal: The Website UX card measures what hurts readers, at WCAG AA, and the site fixes the real faults that are left. Mobile (`ux_mobile`) goes from 8.0 to 9.5 or better under WCAG 2.5.8; the card ends at A+.

## Why

- Mobile is 8.0 because rubric ux-2 (PR #1992, 2026-12-09) measures tap targets at 44 px with an 8 px gap: 1931 of 2467 targets fail on 97 of 98 pages. An agent chose 44 px from WCAG 2.5.5, which is AAA; ux-1 had used 40 px (ux-eight.md), and the card's axe check runs at AA. This project moves it to WCAG 2.5.8 AA, 24 px or the 24 px spacing circle.
- An advisor (Fable) review found no measure worth making stricter. It found four ux-2 rules that fail pages with no harm to readers. The owner approved relaxing all four: the jump list at 4 h2s, 40 characters before the first h2, no 300 KB on-arrival budget, and a contrast sampler that ignores a link's underline and skips logotypes.
- Real contrast faults remain on 13 pages (for example `/ai/speed-runs.html` at 2.14:1, `/play/answers.html` at 1.14:1).
- The four home hero buttons have wrapped onto two rows below about 480 px since 2026-11-09 (97db2f1af).

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| UA-1 | Rubric ux-3: Mobile by WCAG 2.5.8; the four relaxations; rescore.js takes `ux3-` files ([detail](#ua-1)) | process-engineer | | #2334 | Merged 2026-12-11 23:02 |
| UA-2 | Home hero buttons stay on one row up to 640 px ([detail](#ua-2)) | site-builder | | #2333 | Merged; deployed to the site 2026-12-11 22:26 |
| UA-3 | Rescore the UX card under R62 with ux-3 | lead (rescore workflow) | UA-1 landed | #2343 | Merged 2026-12-12 00:15: Website UX 9.495 (A), Mobile 9.5 |
| UA-4 | One unscored contrast run in the dark theme, reported to the owner ([detail](#ua-4)) | tool-fixer | UA-6 landed, and the next ux-aa turn | #2397 | Merged 2026-12-12; reported to the owner (dark: 133 nodes under the bar on 9 pages, mostly inline SVG on the plywood and foam sheets; light: 25 on 14) |
| UA-5 | Contrast faults on 18 pages, the pipeline-map back arrow and opener, moved and dead links, crew chips option A, two content fixes and one Sources entry ([detail](#ua-5)) | site-builder | UA-3 | #2360 | Merged 2026-12-12 02:39; deployed to the site at f16b83eab |
| UA-6 | Six small contrast fixes, all approved by the owner ([detail](#ua-6)) | site-builder | UA-5 landed, and the next ux-aa turn | #2372 | Merged 2026-12-12 03:12, high review 0 findings; deployed to the site at 0e3689489 |

One lane at a time on `make capacity` and a `make inflight` check, in the desk's slot order. Findings go through finding-verifier; the lead lands each PR with `make land`.

## Lane detail

### UA-1

New `factory/agent/ux_rubric_3.toml` (`extends = "ux-2"`), made the card's rubric in `report_cards_v2.toml`. Mobile: a target passes at 24 by 24 px, or when the 24 px circle on its centre meets no other target and no other undersized target's circle; covered and overlap failures stay; the 44 px and 8 px rules go. Navigation `jump_h2 = 4`. Clarity 40 characters before the first h2. Weight drops `arrival_kb`; 500 KB after scroll, LCP and CLS stay. The contrast sampler makes an ancestor link's underline transparent, and skips `.wordmark`. Each change has a test.

### UA-2

One block at the end of `www/css/ops.css` for `max-width: 640px`: `.hero-actions` nowrap, buttons flex and shrink their padding and font. Checked from 320 to 1280 px in both themes: one row, no clipping, no sideways scroll; desktop unchanged.

### UA-4

`make ux-measure` with the dark theme set before load, contrast only, written to its own file and not recorded on the card. The owner decides from it whether dark joins the card.

### UA-5

From the UA-3 run (`ux3-c211e7b38da9-323a03cc28.json` in the ux-measure cache): 18 pages with contrast under 4.5:1 (3:1 for large text); `/library/pipeline-map.html`, where the back arrow `a#back` overlaps another target (the site's only 2 Mobile failures) and there is no prose before the first h2 (the only Clarity failure); GitHub links on three `/guides/` pages to files that moved; two-redirect and dead external links. A fix that belongs in `www/scripts/` is reported, not made (code-quality's Q3). The dimmed chips are `.is-dim.cchip` on `/crew/ck1/`, `/crew/d749/` and `/crew/nvl/` (opacity 0.28, 1.8 to 2.5:1). The lane builds two options (A: fade only the chip colour, with the label at full contrast; B: a full chip with a muted outline style) with screenshots; the owner picks one, and the chips keep failing until then. The owner sees a phone preview before the lane lands.

### UA-6

From the owner's review of the faults UA-5 left (screenshots in the hand-off): `/behind/agents.html`: move the lane A/B/C labels off the animated lines or give them a dark backing. Plywood cut plan: a thin halo in the panel colour behind labels like L4, so the red dashed cut line stops under the text. `/library/lcos-sheets.html`: check `.lcs-foot` in both themes and fix only where it fails, and make the red X brighter in dark and deeper in light. `/layout/`: darken the `.chip` ink a little (4.17:1). `/play/answers.html`: move the SA plate below the bottom head so the white R no longer sits over it. Rebuild generated pages through their generator; stop and report for `www/scripts/`.

## Definition of done

- KPI: Mobile tap-target share failing under 10 percent at WCAG 2.5.8, `ux_mobile` 9.5 or better, in a full R62 run of the card.
- The UX card's score is recorded with rubric ux-3, and the rescore names it.
- The hero buttons are on one row at 320 to 640 px on the live site.
- The dark-theme run is reported to the owner.
- The 13 contrast pages pass, or the owner has decided on each one left.

## Next

Rescore (R62) done 2026-12-12 in #2391: Website UX 9.595 (A), up from 9.495; Mobile 10, Clarity 10, Accessibility 9.0 (14 of 98 pages fail contrast). UA-4's dark run is in `~/.cache/hart/ux-measure/uxdark-da0137dbea34-5c1247b460.json`; run it again with `python3 factory/agent/ux_remote.py --local -- --dark`.

Open for the owner:

1. Does dark contrast join the card? The lead's advice: not yet; fix the build-sheet SVGs first.
2. UA-7 (proposed, not approved): make the three UA-6 fixes pass the sampler (plywood labels 3.17-3.75:1, `/behind/agents.html` `text[x="12"]` 1.45:1 at 375 px, lcos-sheets SVG `text[x="166"]`/`text[x="282"]` 2.98:1); the near misses on pipeline-map (3.87-4.47:1), track-plan (3.61:1) and the foam sheet (2.69:1); the dark faults on the plywood and foam sheets, `/ai/`, `/ap/`, `/exam/run.html` `.jump-label` and the pipeline-map `.sep`; and a rubric change that skips `.brand` as a logotype, like `.wordmark` (8 light faults at 375 px); the rubric change is part of this open decision.
3. `docs/pipeline-map/checks-and-remote.md` line 23 still says "ux-2 rules" (docs-keeper's file).
4. The plywood cut plan and `/play/answers.html` are in no pipeline node; the plywood page's builder is in `archive/`, so UA-6 edited the page itself.
5. Close the project when the definition of done holds (the contrast pages pass, or the owner has decided on each one left).

## Lessons so far

- Archive research that OCRs scans can load the Mac past 30: cap OCR at `-P 2`, narrow it to the pages it needs, and check `make capacity CAN=heavy` first.
- A screenshot crop in Chrome needs page coordinates (add `scrollX` and `scrollY`); `factory/agent/ux_cdp.py` can outline an element and crop to it.

- A rubric picked for a guideline that exists, not for harm to readers, makes the site chase a number. The 44 px rule (WCAG AAA) scored 8.0 on a site at the owner's 40 px bar. Ask what reader harm a stricter rule catches before adding it.
- `make ready` asks for `ONEOFF=1` once a session has several Unowned PRs, and a subagent may not pass it: file the lanes under a project page from the start.
- The rulings check reads a phrase that credits a decision to the owner, in new text, as a standing rule. Write "project ux-aa, date" for a one-off decision.
- A new rubric version touches more than its toml: `report_cards_v2.toml`, `ux_changed.py` (make ready's page check), `rescore.js`'s file pattern, `ux_remote.py`, and a test that pins the card's rubric (`test_report_cards_v2.py`).
- The rescore workflow loads `.claude/workflows/rescore.js` from the main checkout; if main has not pulled a fix yet, edit the saved script and resume the run, so the measurement is reused.
- Headless Chrome won't go below 500 px wide: check a phone width in a 375 px iframe of a local server (the live site refuses framing).
