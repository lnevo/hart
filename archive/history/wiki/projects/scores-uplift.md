# Scores uplift (2026-12-07)

Status: done (2026-12-07)

Goal: Raises the website UX and agent experience report cards above their 2026-11-28 scores and clears what the process reset left open.

**Result (2026-12-07, #1839):** UX 8.0 (was 7.8), agent experience 8.9 (was 8.8), both published. Every lane merged; the follow-ups are in Next.

On 2026-12-07 the owner asked for a new wave for the leftovers of [process reset](../../../../wiki/projects/process-reset.md) and for the AX and UX scores. The 2026-12-07 rescore measured UX at 7.7 (published 7.8) and agent experience at 8.65 (published 8.8); only scores that improved are published, so these two stay where they are until they beat the old ones. Every measurement below is from [`report-cards.md`](../../../../wiki/report-cards.md) at `793dd77b5` and the live site on 2026-12-07.

## How this wave works

- Lanes run through the `lane` workflow; the coordinator lands each returned PR and updates its row here, one page PR per wave.
- Owner decisions are asked as multiple choice the moment they appear, never saved for the end of a report.
- A visible site change is shown on the live page before it is called done (R22); a new look goes through the `panel-approval` skill first.
- The wave ends with a rescore of UX and agent experience measured in full (every UX slice, the mechanical checks, the ax measures); nothing is guessed. A score publishes only if it beats the published one.

## Baseline (2026-12-07)

| Card | Area | Measured | What holds it down |
|---|---|---|---|
| UX | Navigation | 7.5 | 14 long pages without a jump list (slice 3's 11, plus kirwan, pcc-pig-iron, coraopolis); articles has 7 hash links and no ids on its 12 h2s |
| UX | Layout | 8 | /crew/ck1/ 741 px and library/lcos-sheets.html 478 px wide at 375 px |
| UX | Mobile | 6.5 | Tap targets: plants 149 of 167 under 32 px, the layout map's dots 12 px, photos 16 under 40 px |
| UX | Accessibility | 8 | axe-core: 17 pages, 124 nodes, 7 rules; contrast 67 nodes on lcos-differences and lcos-sheets, empty table headers 34, label mismatch 11, landmark-unique, select-name, heading-order |
| UX | Clarity | 7 | With JS off: briefing 55 characters, sitemap 115, behind/wiring 228, layout 696 |
| UX | Weight | 7 | Over 1 MB: photos 7.3 MB, layout-docs 2.6 MB, clinic 1.1 MB, schematic-maps-article 1.1 MB |
| UX | Content | 8 | 5 conflicts between pages (below) |
| AX | Housekeeping | 8 | 15 progress files over a day old (14 LCOS mockup JSON the sweep does not prune); 3 worktrees held by processes whose PRs merged |
| AX | Session start, Shipping | 8.5 each | Land first-time share 0.82; 469 guard blocks a week, real or false unknown |
| AX | Skills and agents | 8.6 | Largest skill 1,329 words |

## Lanes

| Lane | Work | Agent |
|---|---|---|
| S-L1 | The sweep archives progress files of any type, not only notes, once their lane merged or they are a week old (the 14 LCOS mockup JSON of 2026-12-02 and 03); it never deletes | process-engineer |
| S-L2 | Two takeovers racing on the Coordinator line (left by P-L46): the later one wins and the earlier PR is closed | process-engineer |
| S-L3 | Verify what process reset could not: whether the PreToolUse payload carries `agent_id`; whether a workflow agent's `opts.model` overrides its agent file's `model:`; why `gh run list --workflow nightly` shows no run of the random-order job | process-engineer |
| S-L4 | Guard blocks real or false: classify a week of `~/.cache/hart/hooks/blocks.jsonl` (interpreter-code 79, git-write 67, unresolved expansion 45), fix the false ones at their rule, and add the split to P-L18's outcomes | process-engineer |
| S-L5 | Dependabot groups torch with torchvision (#1799 had to bump both by hand) | process-engineer |
| S-L6 | The rescore workflow refuses a category whose measures did not run, and briefs UX with the slice page lists from `report-cards.md` | process-engineer |
| S-L7 | Worktrees held by a live process after their PR merged (ux-targets #1684, dark-mode-last #1685, wiring-multiselect): find the process, end the hold, so housekeeping stays under 10 | process-engineer |
| S-L8 | Agent experience by its rubric: list what moves Skills and agents, Session start and Shipping and merging, then build the cheapest moves (the largest skill, the land first-time share) | process-engineer |
| S-L9 | Navigation: jump lists on the 14 long pages, ids on articles' h2s | site-builder |
| S-L10 | Accessibility: the axe-core violations, page by page (contrast on the two LCOS pages first) | site-builder |
| S-L11 | Layout and clarity: the two pages wider than 375 px; text that shows with JS off on briefing, sitemap, behind/wiring and layout | site-builder |
| S-L12 | Mobile: tap targets of 40 px on plants and photos; the layout map's dots need a new look, so the owner approves it first | site-builder |
| S-L13 | Weight: the four pages over 1 MB (thumbnails or smaller files; photos is already lazy-loaded) | site-builder |
| S-L14 | Content: the five conflicts below; `archive-researcher` proposes each fix with sources, the owner picks, `site-builder` writes it | archive-researcher, site-builder |
| S-L15 | Rescore UX and agent experience in full; publish what beats 7.8 and 8.8 | rescore workflow |

Content conflicts (S-L14):

1. The home page's "two miles of rail" is the 1919 main-track figure; the Neville article says about 11 miles were built. Only the P&OV page reconciles them.
2. 1899 for the railroad against "around 1900" for the furnace: different events, not labelled as such.
3. Plants shows Lone Star Cement in 1994; the Neville article has Kosmos operating by 1994 to 1996.
4. The Neville article gives the foundry two closing dates (Jan 1990 from plant veterans, 30 Nov 1990 from the Post-Gazette) and does not choose.
5. The Route 23 streetcar runs on the 1996 to 2016 layout although the line ended in 1952; it is not marked as invented.

## Owner decisions (2026-12-07)

- Layout map dots (S-L12): look unchanged, each dot gets an invisible 40 px tap area.
- pcc-pig-iron: split under headings with a jump list, though the 1951 clipping has none of its own.
- Content wording (S-L14), asked one at a time:
  - Rail: "a few miles of rail" on the home page.
  - Railroad and furnace dates: "at the turn of the 20th century".
  - Foundry: closed "1990", no month.
  - Route 23: marked as a what-if where it is introduced (the real line ended in 1952).
  - Cement: Kosmos Cement (Southdown 75%, Lone Star 25%) from 1988, Lone Star 1982 to 1988, from Lone Star's 1994 SEC annual report; the 1988 change is inferred from Kosmos's formation in March 1988 and the last Lone Star record of 1987.
- Photos (S-L13b): WebP thumbnails, all 259 kept; the page stays over 1 MB by the card's measure.
- Old worktree agent-a0857 (2026-12-05, 35 uncommitted changes): archived in `.claude/progress/archive/2026-12-07/` (patch, untracked tar, status), then removed.

## What merged

| Lane | PR | Change |
|---|---|---|
| S-L1 | #1810 | Sweep archives progress files of any type, never deletes |
| S-L2 | #1813 | Racing takeovers: the later one wins, the earlier PR closes |
| S-L3 | #1832 | The three open questions checked; nightly random-order counting |
| S-L4 | #1834 | Guard blocks sorted real or false (72% false); no rule changed; #1830 closed after three bypasses |
| S-L5 | #1815 | Dependabot groups torch with torchvision |
| S-L6 | #1816 | Rescore refuses a category whose measures did not run |
| S-L7 | #1827 | Sweep names and ends stale holders of merged worktrees |
| S-L8 | #1829 | ax and code measures; coordinate skill 1,248 words |
| S-L9 | #1811 | Jump lists on the long pages, ids on articles' h2s |
| S-L10 | #1814 | axe-core violations to 0 |
| S-L11 | #1812 | Pages fit 375 px; text shows with JS off |
| S-L12 | #1822 | Tap areas, map dots, pig-iron headings |
| S-L13 | #1828 | Three pages under 1 MB |
| S-L13b | #1833 | Photos thumbnails WebP, 10.97 MB to 6.05 MB |
| S-L14 | #1821 | Four content wordings |
| S-L14b | #1831 | Cement: Kosmos from 1988 |
| S-L15a | #1835 | Rescore: axe-core per UX slice; not_run names only listed measures |
| S-L16 | #1837 | Progress prune |
| S-L17 | #1838 | not_run as a fixed choice; a done project drops its Coordinator and ETAs |
| S-L15 | #1839 | Rescore published: UX 8.0, AX 8.9 |

The site was deployed three times and checked live (R22).

## Retro

- What worked: every lane went through the `lane` workflow, owner questions one at a time, and the AX levers (progress folder 82 to 25, worktrees to main, `orient --short` 0.36 s) were fixed before rescoring rather than argued.
- The lane fixer only patches review findings, so a wrong direction (S-L4's guard loosening, three bypasses) needed a hand split. A lane should stop after two failed reviews on a guard and ask for a new direction.
- Lane worktrees lack the `media/` links, so a lane on original photos cannot start (S-L13b used generated test images).
- GitHub showed stale diffs twice (#1816, #1830); each cost a check.
- The rescore was refused twice before #1835 and #1838: agents put caveats in not_run, and UX slices had no axe-core measure.

## Next

The wave is done; these are follow-ups for a later wave. A session takes them with `make takeover PROJECT=scores-uplift`.

1. Content (agent, then owner): UX Content fell to 7.5. The historian lens found 4 conflicts, led by POHC "assembled in 1996" against December 2000; of 9 claims checked 1 was contradicted and 2 not found. `archive-researcher` first, owner picks each wording.
2. Mobile (agent): 91 tap targets under 40 px remain; the plants count could not be reproduced, so measure it again first.
3. Rescore branch names (process-engineer): `rescore-<date>` still collided after #1838; the agent named the branch by hand.
4. Merged-lane ETAs (process-engineer): S-L17's merge did not clear its ETA warning; cleared by `make note`.
5. Guard false blocks (process-engineer): interpreter-code 80, expansion-program 42, git-write own-file restores 32 a week; S-L4's shapes in `tools/agent/block_shapes.csv`. A loosening must keep `test_the_bypasses_found_in_lane_s_l4_stay_refused` passing.
6. Lane worktrees and `media/` (process-engineer): link the originals so a site lane can use them.
7. Old preview server: PID 55640 (`http.server` 8792, started 2026-12-02 from worktree agent-aac4458c0d0cc9f3f, not this wave's) still runs; stop it if nobody claims it.
