# UX rubric to WCAG AA (2026-12-11)

Status: active
Lead: hart-b1, since 2026-12-11 21:23

Goal: The Website UX card measures what hurts readers, at WCAG AA, and the site fixes the real faults that are left. Mobile (`ux_mobile`) goes from 8.0 to 9.5 or better under WCAG 2.5.8; the card ends at A+.

## Why

- Mobile is 8.0 because rubric ux-2 (PR #1992, 2026-12-09) measures tap targets at 44 px with an 8 px gap: 1931 of 2467 targets fail on 97 of 98 pages. An agent chose 44 px from WCAG 2.5.5, which is AAA; the owner's rule had been 40 px, and the card's axe check runs at AA. The owner's decision (2026-12-11): use WCAG 2.5.8 AA, 24 px or the 24 px spacing circle.
- An advisor (Fable) review found no measure worth making stricter. It found four ux-2 rules that fail pages with no harm to readers. The owner approved relaxing all four: the jump list at 4 h2s, 40 characters before the first h2, no 300 KB on-arrival budget, and a contrast sampler that ignores a link's underline and skips logotypes.
- Real contrast faults remain on 13 pages (for example `/ai/speed-runs.html` at 2.14:1, `/play/answers.html` at 1.14:1).
- The four home hero buttons have wrapped onto two rows below about 480 px since 2026-11-09 (97db2f1af).

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| UA-1 | Rubric ux-3: Mobile by WCAG 2.5.8; the four relaxations; rescore.js takes `ux3-` files ([detail](#ua-1)) | process-engineer | | | Built, adding the relaxations; PR ETA 22:15 |
| UA-2 | Home hero buttons stay on one row up to 640 px ([detail](#ua-2)) | site-builder | | | Owner approved the preview 21:20; PR ETA 21:40 |
| UA-3 | Rescore the UX card under R62 with ux-3 | lead (rescore workflow) | UA-1 landed | | Waiting; ETA 23:00 |
| UA-4 | One unscored contrast run in the dark theme, reported to the owner ([detail](#ua-4)) | tool-fixer | UA-1 landed | | Waiting |
| UA-5 | Fix the real contrast faults on 13 pages; before/after of the dimmed crew-sheet chips for the owner ([detail](#ua-5)) | site-builder | UA-3 | | Waiting |

One lane at a time on `make capacity` and a `make inflight` check, in the desk's slot order. Findings go through finding-verifier; the lead lands each PR with `make land`.

## Lane detail

### UA-1

New `factory/agent/ux_rubric_3.toml` (`extends = "ux-2"`), made the card's rubric in `report_cards_v2.toml`. Mobile: a target passes at 24 by 24 px, or when the 24 px circle on its centre meets no other target and no other undersized target's circle; covered and overlap failures stay; the 44 px and 8 px rules go. Navigation `jump_h2 = 4`. Clarity 40 characters before the first h2. Weight drops `arrival_kb`; 500 KB after scroll, LCP and CLS stay. The contrast sampler makes an ancestor link's underline transparent, and skips `.wordmark`. Each change has a test.

### UA-2

One block at the end of `www/css/ops.css` for `max-width: 640px`: `.hero-actions` nowrap, buttons flex and shrink their padding and font. Checked from 320 to 1280 px in both themes: one row, no clipping, no sideways scroll; desktop unchanged.

### UA-4

`make ux-measure` with the dark theme set before load, contrast only, written to its own file and not recorded on the card. The owner decides from it whether dark joins the card.

### UA-5

The 13 pages with contrast under 4.5:1 (3:1 for large text) after UA-1's sampler fix, from the UA-3 run. The dimmed chips are `.is-dim.cchip` on `/crew/ck1/`, `/crew/d749/` and `/crew/nvl/` (opacity 0.28, 1.8 to 2.5:1). Show the owner screenshots of them before and after; they keep failing the check until the owner decides. The owner sees a phone preview before the lane lands.

## Definition of done

- KPI: Mobile tap-target share failing under 10 percent at WCAG 2.5.8, `ux_mobile` 9.5 or better, in a full R62 run of the card.
- The UX card's score is recorded with rubric ux-3, and the rescore names it.
- The hero buttons are on one row at 320 to 640 px on the live site.
- The dark-theme run is reported to the owner.
- The 13 contrast pages pass, or the owner has decided on each one left.

## Next

1. Ship UA-2 under this page and land it.
2. UA-1 PR when the relaxations are in; land; UA-3 rescore.
3. UA-4 and UA-5 one at a time on capacity.
4. Before the hand-off: a "Lessons so far" section here.
