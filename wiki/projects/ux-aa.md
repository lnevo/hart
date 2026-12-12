# UX rubric to WCAG AA (2026-12-11)

Status: done (2026-12-12)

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
| UA-7 | The contrast faults left after UA-6 and the dark run, both themes (plywood and foam sheets, agents, lcos, pipeline-map, track plan, /ai/, /ap/, exam) | site-builder, high review | UA-6 | #2410 | Merged 2026-12-12 08:11; deployed at d6cd0c282; dark rerun 0 of 13103 under the bar |
| UA-8 | The contrast sampler waits for smooth scroll to settle (the `.brand` false fails at 375 px) | tool-fixer, high review | | #2421 | Merged 2026-12-12 (104d139f9) |
| UA-9 | Rubric ux-4: dark contrast counts in Accessibility; ux-4 is the card's rubric | process-engineer, high review | UA-7, UA-8 | #2430 | Merged 2026-12-12 (105a4aeed); not yet recorded on the card |
| UA-10 | ux-4: the UX check ignores the expected 401 from the Admin link's sign-in check (`/oauth2/userinfo`, and `/_home`) | tool-fixer, high review | UA-9 | #2456 | Merged 2026-12-12 (3e3c69987), high review 0 findings |
| UA-11 | The UX measurer loads pages as a visitor: sessionStorage `hart-admin-link` set to "0:<now>" before load, so the owner-only Admin link (shown on the owner's network) is not measured; the Weight drop row in `docs/report-cards/drops.csv` | tool-fixer, high review | UA-10 rescore | #2460 | Merged 2026-12-12, high review 0 findings |
| UA-R | Close rescore (R62) under ux-4, measured on the Mac only (`make ux-measure LOCAL=1`) | lead (rescore workflow) | UA-11 | #2467 | Website UX 9.645, up from 9.595 |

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

The project closed on 2026-12-12 (project ux-aa, closed at the desk's word). The close rescore at 84351646b: every scripted area at 10 except Accessibility 9.5 (`/ai/` dark theme, `text[x="90"]` 2.9:1 at 375 px, new after #2461), Weight 9.5 (7 pages over the 500 KB after-scroll budget, as before) and Links 9.5 (one external link to cemexpuertorico.com with 2 redirects); Facts sourced 9.12 (the script's figure) and Value to readers 8.83.

### Follow-up: objective content measures (another agent)

Facts sourced and Value to readers come from agent answers today: Value is a reviewer's yes, partly or no on the 16 reader questions in `factory/agent/ux_content.toml`; Facts sourced is the script's share over `factory/agent/ux_content_answers.csv`, whose answers agents also write (the close rescore's reviewer counted 8.49 against the script's 9.12). The owner asked for measures a script scores with no agent feedback; options sent to the desk, none built:

- A, a facts register: new `docs/data/site_facts.csv` and its sidecar, one row per fact (id, exact text or value, pages that must show it, the reader question it answers, a source id that resolves in `www/data/publications.json`). A script fetches the live pages. Facts sourced is the share of facts with a resolving source that read the same on every named page (a conflict fails by itself); Value is the share of the 16 questions whose facts are all present. Seeded with the about 75 dated facts sourced in #2466 and the 17 checklist facts: Facts about 9.0, Value about 8.4, card about 9.59; with the owner's missing facts (room size, why 2000 to 2016, what each job switches) and sources for the weak cites: about 9.85. Counting primary sources only (ICC, SEC, Federal Register, court, RRB) puts Facts near 7 as seeded: a rule for the owner.
- B, source coverage: each dated step in `www/data/chartiers-lineage.json` and `plants-lineage.json` carries a source key resolving in `publications.json`; Facts sourced is the share. Value stays with the reviewer.
- C, reader-question presence: each of the 16 questions maps to a data key or selector on a named page; Value is the share present (8.0 today, 12 of 16). Facts stays as it is. The owner leaned to C, then asked for A's numbers (above).

Files either way: the new rubric version (ux-5) touches `factory/agent/report_cards_v2.toml`, `ux_changed.py`, `.claude/workflows/rescore.js` (its file pattern, and the content reviewer step for A), `ux_remote.py` and `test_report_cards_v2.py`, plus the script that computes `content_answered_share` and `audience_answered_share`. Lanes: one process-engineer lane with a high review for the measure, then a data lane to seed the register (A) or the keys (C); then a rescore under R62.

Left for others: `/ai/` dark contrast `text[x="90"]` (whoever owns #2461's change); the Makefile `ux-measure` help still says ux-3; `docs/pipeline-map/checks-and-remote.md` line 23 says "ux-2 rules" (docs-keeper); the plywood cut plan and `/play/answers.html` are in no pipeline node.

## Lessons so far

- A contrast fix checked by computed colour can still fail the sampler: it hides the text and screenshots what is behind, so a halo drawn as the text's stroke is hidden with it. UA-6's halo did nothing; UA-7's plates did. Check a fix with the sampler itself (`make ux-measure BASE=<local> PAGES=...`).
- The site's `scroll-behavior: smooth` made the probe sample while the page still moved (UA-8). A measuring script that scrolls needs `behavior: 'instant'` and a wait for the position to hold.
- A site change from another project can move the card on the day it is recorded (the Admin link's 401). Read the rescore's measured lines before trusting the number.

- Archive research that OCRs scans can load the Mac past 30: cap OCR at `-P 2`, narrow it to the pages it needs, and check `make capacity CAN=heavy` first.
- A screenshot crop in Chrome needs page coordinates (add `scrollX` and `scrollY`); `factory/agent/ux_cdp.py` can outline an element and crop to it.

- A rubric picked for a guideline that exists, not for harm to readers, makes the site chase a number. The 44 px rule (WCAG AAA) scored 8.0 on a site at the owner's 40 px bar. Ask what reader harm a stricter rule catches before adding it.
- `make ready` asks for `ONEOFF=1` once a session has several Unowned PRs, and a subagent may not pass it: file the lanes under a project page from the start.
- The rulings check reads a phrase that credits a decision to the owner, in new text, as a standing rule. Write "project ux-aa, date" for a one-off decision.
- A new rubric version touches more than its toml: `report_cards_v2.toml`, `ux_changed.py` (make ready's page check), `rescore.js`'s file pattern, `ux_remote.py`, and a test that pins the card's rubric (`test_report_cards_v2.py`).
- The rescore workflow loads `.claude/workflows/rescore.js` from the main checkout; if main has not pulled a fix yet, edit the saved script and resume the run, so the measurement is reused.
- The measuring browser runs on the owner's network, where the site shows owner-only things (the Admin link). Measure as a visitor (UA-11), and read a fall in Links for one link on every page as a measuring fault first.
- A run sent to the Windows box under load can flag CLS and LCP the Mac does not (`/about/`, `/crew/maps/`): rerun a timing fault with `LOCAL=1` before blaming the site.
- Headless Chrome won't go below 500 px wide: check a phone width in a 375 px iframe of a local server (the live site refuses framing).

## Retro

Agent outcomes: 231 lane PRs closed in the span (229 merged, 2 closed unmerged), first-time share 0.99; 28 review findings, 22 confirmed by finding-verifier (0.79); 0 turn-limit stops (counted by time, not by project). Website UX went from 9.495 to 9.645; Mobile from 8.0 to 10 under WCAG 2.5.8.

What worked:

- Asking what reader harm a rule catches before keeping it (the advisor's review of ux-2) moved Mobile from 8.0 to 10 with no site change.
- Checking every contrast fix with the sampler itself, not by computed colour (UA-6 to UA-7).
- Reading a rescore's measured lines before trusting its number: the Links drop was the measurer seeing the owner's Admin link, not the site (UA-11).

What to fix, each a lane, a PR or none:

- Facts sourced and Value to readers depend on agent answers; a script-scored register or key set replaces them, as the follow-up under Next (another agent, the owner picks A, B or C): none.
- The rescore workflow sends `make ux-measure` to the Windows box when the Mac is busy, and that run flagged timing faults the Mac did not; this close passed `LOCAL=1` by hand. Left as a lesson until it repeats: none.
