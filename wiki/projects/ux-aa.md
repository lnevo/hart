# UX rubric to WCAG AA (2026-12-11)

Status: active
Lead: UA-6 requested changes, since 2026-12-12 02:14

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
| UA-4 | One unscored contrast run in the dark theme, reported to the owner ([detail](#ua-4)) | tool-fixer | UA-5 landed, and the round-robin's next ux-aa turn | | Waiting |
| UA-5 | Fix the contrast faults on 18 pages, the pipeline-map back arrow and opener, and the moved GitHub links; two options for the dimmed crew-sheet chips ([detail](#ua-5)) | site-builder | UA-3 | | Running since 2026-12-12 00:22; the preview is parked for the owner's morning; not deployed |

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

## Definition of done

- KPI: Mobile tap-target share failing under 10 percent at WCAG 2.5.8, `ux_mobile` 9.5 or better, in a full R62 run of the card.
- The UX card's score is recorded with rubric ux-3, and the rescore names it.
- The hero buttons are on one row at 320 to 640 px on the live site.
- The dark-theme run is reported to the owner.
- The 13 contrast pages pass, or the owner has decided on each one left.

## Next

1. UA-5: when the site-builder reports, park the preview for the owner's morning (the desk sends the link) and send the chip screenshots. The owner picks a chip option, then the lane puts it in the PR; review, verify, `make land`, deploy the site (`make deploy-site` from a fresh worktree on main, after `git submodule update --init external/crew-call`).
2. UA-4 on the next ux-aa turn after UA-5 lands. Brief it with two review nits from #2334 as well (each through finding-verifier first): `ux_changed.py:301` still says "ux-2 rules"; comments in `ux_measure.py`, `ux_strict.py`, `ux_contrast.py`, `ux_page.py:91` and `ux_probe.js` still call ux-2 the card's rubric.
3. Rescore after UA-5 lands (R62), then close the project if the definition of done holds.
4. Open for the owner: the rescore's content reviewer judged Facts sourced at 8.2, against the script's 9.12; three rows in `factory/agent/ux_content_answers.csv` (pcy-purchase, pir-1996, shenango-dates) differ from its judgement. Not changed; ask the owner.

## Lessons so far

- A rubric picked for a guideline that exists, not for harm to readers, makes the site chase a number. The 44 px rule (WCAG AAA) scored 8.0 on a site at the owner's 40 px bar. Ask what reader harm a stricter rule catches before adding it.
- `make ready` asks for `ONEOFF=1` once a session has several Unowned PRs, and a subagent may not pass it: file the lanes under a project page from the start.
- The rulings check reads a phrase that credits a decision to the owner, in new text, as a standing rule. Write "project ux-aa, date" for a one-off decision.
- A new rubric version touches more than its toml: `report_cards_v2.toml`, `ux_changed.py` (make ready's page check), `rescore.js`'s file pattern, `ux_remote.py`, and a test that pins the card's rubric (`test_report_cards_v2.py`).
- The rescore workflow loads `.claude/workflows/rescore.js` from the main checkout; if main has not pulled a fix yet, edit the saved script and resume the run, so the measurement is reused.
- Headless Chrome won't go below 500 px wide: check a phone width in a 375 px iframe of a local server (the live site refuses framing).
