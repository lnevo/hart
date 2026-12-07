# Scores uplift (2026-12-07)

Status: active
Coordinator: none yet; the next session runs `make takeover PROJECT=scores-uplift`

Goal: Raises the website UX and agent experience report cards above their 2026-11-28 scores and clears what the process reset left open. Nothing is built yet; the lanes below wait for a coordinator.

On 2026-12-07 the owner asked for a new wave for the leftovers of [process reset](process-reset.md) and for the AX and UX scores. The 2026-12-07 rescore measured UX at 7.7 (published 7.8) and agent experience at 8.65 (published 8.8); only scores that improved are published, so these two stay where they are until they beat the old ones. Every measurement below is from [`report-cards.md`](../report-cards.md) at `793dd77b5` and the live site on 2026-12-07.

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

## Next

1. Coordinator: a fresh session runs `make takeover PROJECT=scores-uplift`, then `make capacity CAN=edit WAIT=1`.
2. Ask the owner first, together: the look of the layout map's dots (S-L12) and whether the content fixes (S-L14) may state a choice or must show both sources.
3. Wave 1, in parallel as capacity allows: S-L1, S-L2, S-L5, S-L6 (small process lanes; S-L1 and S-L7 both touch the sweep, so run them in one lane or one after the other), S-L9, S-L10, S-L11 (site lanes touch different pages; check `make inflight` first). S-L3 and S-L4 are measure-first.
4. Wave 2: S-L7, S-L8, S-L12, S-L13, S-L14 once the owner has answered.
5. Close: S-L15, then the retro and the owner's short report here.
