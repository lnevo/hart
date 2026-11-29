# Follow-ups after the AX cleanup and UX part 2: hand-off (2026-11-28)

Status: done (2026-11-28)
Dashboard: https://claude.ai/artifact/B4oe3HUApQg4BPPuXfj6QN

Reopened 2026-11-28 13:55: it closed out with #1428 (process budget) and the skills merge still open (owner: "it closed out prematurely"). hart-04 keeps the dashboard and these rows until both land; the merge queue is on [future-directions](../../../../wiki/projects/future-directions.md).
Closed 14:40: #1428 merged as 64f76a2d and the skills merge as #1435 (7028b743); the AX card is 8.8 (B+).

From hart-ef, which ran the merge queue overnight on 2026-11-28 after hart-4e stood down. Main is at `9d1dbaae` (#1401), the check is green, and the site is live from `2f3c6cce`. Nothing went to the Pi or Windows. Cards: agent experience 8.3 (SLIP −0.2: a stricter look, not a regression), Website UX 7.6. Master page: https://claude.ai/artifact/SSW82yeEfgbZhajUWjUiJp. AX dashboard: https://claude.ai/artifact/PzHCqE42g9vDyXrXgdWJvC.

## How to run this

- Commit this page as `archive/history/wiki/projects/followups-handoff.md` first (take the queue: Coordinator line above with the real time). Add it under active in `wiki/home.md`.
- Each numbered item is its own PR through `make ready` and `make land`. Code items: `/code-review medium`, every finding through `finding-verifier` before a fix.
- A1 and A2 touch the same hooks; one agent or one after the other. U1 to U6 are all `www/`: run them as `site-builder` lanes that do not share pages (U1 alone first; U2+U5 one lane; U3, U4, U6 can run in parallel after U1 merges).
- Deploys stay in the coordinator session: one site deploy after the UX lanes merge, then the UX rescore.

## Owner decisions (answered 2026-11-28 08:40)

1. The year American Steel & Wire opened: research it. An `archive-researcher` brings a sourced year back for the owner's OK before it goes in the lede.
2. Route 23 keeps "across Neville Island" on all four pages.
3. Start both tracks (A and U).
4. The header goes back to the menu button at every width: no inline section links, and Crew sheets is not a header link. This undoes the 980 px inline-links choice; the U2+U5 lane makes the change and updates `www/README.md` and `wiki/projects/ux-round.md`.

## Owner actions (already told; do not repeat unasked)

- `/clear` hart-4e and hart-54.
- `.claude/worktrees/ax-cleanup` (hart-4e's) has an uncommitted `.claude/skills/dashboard/index.html` and an untracked `archive/history/wiki/projects/ax-cleanup.md`. With the locked `agent-a87d3c34e3ba12c65` and the stale ux-round claim copy in `agent-a5c0d1466fd80d878`, it causes the `orient` warnings. Keep or discard is the owner's call; once the sessions are cleared, the locks lapse and `make housekeeping` can sweep the agent worktrees.

## Agent experience follow-ups (in order)

A1. **Close the subagent_guard gaps.** (`.claude/hooks/subagent_guard.py`, `tools/audit/tests/test_guards.py`; `tool-fixer`, opus.)
  - A `tool-fixer` got past the guard by putting mypy's file names in a shell variable (`F="a.py b.py"; mypy $F`). Decide: block unresolved `$VAR` expansion in a guarded command, or resolve simple assignments in the same command line.
  - `git -c core.fsmonitor=<cmd> …` (and `-c core.pager`, `-c diff.external`, `-c alias.*`) runs a command; not reproduced, not covered. Block `-c` keys that execute.
A2. **How a subagent hands back a commit.** Subagents cannot push outside `make ready`, so hart-ef applied two review-fix patches by hand (#1396, #1399). Pick one: let `make ready` take review fixes on an existing PR branch from a subagent, or a documented `git format-patch` hand-back the coordinator applies. Write the rule in `.claude/skills/coordinate/handoff-notes.md` (then the `handoff` skill).
A3. **Skill headroom.** dashboard, handoff and coordinate sit just under the 1,500-word cap. Trim, keeping one description of `make land` (in coordinate) and links from the others. `voice-reviewer` after.
A4. **`worktree_sweep.py`:** its `gh pr merge` match fires on a quoted grep pattern. Match the command word, not the text; add a test.
A5. **Split the `hosts-and-network` memory file** (owner's memory dir, not the repo) into one fact per file; keep private facts out of the repo.

Not checked overnight, worth doing once: time the SessionStart hook and `make land-wait`; one full `./tools/check.sh` locally on main (only CI ran it).

## Website UX plan (from the card, `wiki/report-cards.md#website-ux`, 7.6)

U1. **`about/` and the lineage pages rendered at build time**, as the crew sheets and primer are (#1395 is the pattern). `about/` is blank without JS ("About HART Loading…"); plants, railroads, layout and articles show one line. Biggest gain: Accessibility, Clarity, Consistency.
U2. **Tabs and scrollers.** Tabpanels on the wiring and tables-file tabs (extend `js/a11y.js` from #1394); labelled, focusable scrollers on `crew/industries`, `behind/tables-file`, `behind/jmri-additions`.
U3. **Tap targets to 40 px** on map cards, colour chips, the door links and the footer (19 px now); the 45 block targets under 32 px on 7 crew sheets; the layout map at a readable zoom on phones.
U4. **First-screen gloss** on photos, articles, railroads, exam/play and the crew sheets: GCOR, the sheet code ("CI-CK1 · Rev D"), and "Engine assigned by the Yardmaster" in place of a bare "?".
U5. **Jump lists** on helix, `behind/jmri-additions`, `behind/tables-file`, plants and railroads; the build cut plans and Publication Standards on the site template. A Crew sheets link in the desktop header (owner chose the five inline links at ≥980 px; adding a sixth is a new look: ask).
U6. **Image weight:** resize `behind/layout-docs` and `ai/clinic` photos, WebP logos, sizes on lineage logos and hub thumbnails.

Also open on the card: three small content conflicts (Route 23 wording, the island-end phrase, the Kosmos start year); fix with sources once the owner answers above.

Not measured yet, so say so in the rescore: a real phone, a screen reader, colour contrast. Contrast can be measured headless (axe or a computed-style pass) as part of the rescore.

Close: one site deploy (`./www/scripts/deploy_hartrailroad.sh` from the main checkout, compare Build counts with 1,436 files), then the rescore as "How to measure again" on the card says (three `site-reviewer` UX slices plus the Content and value pass), `report-cards` skill for the score and master page.

## Result (2026-11-28 11:50)

Done. 15 PRs merged (#1402 to #1416, hart-54's #1412 among them); the site deployed from `50a8b5ea` at 11:24 (1,449 files, was 1,436). Website UX 7.6 to 7.8, Agent experience 8.3 (unchanged). What is left is on the two cards' revisit lists in [report-cards](../../../../wiki/report-cards.md). Dashboard: https://claude.ai/artifact/B4oe3HUApQg4BPPuXfj6QN
