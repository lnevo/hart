# LCOS mast sheets

Status: active
Claimed: agent/claude/lcos-mast-sheets, /Users/lnevo/hart/.claude/worktrees/lcos-mast-sheets, since 2026-12-01 00:32

One sheet per mast that sets the field LCOS Signal Manager to match the JMRI signal mast logic, and LCOS signal numbers with no gaps.

## Owner rulings (2026-12-01)

1. **Signal numbers run without gaps, in board order.** Each node's heads are numbered 0, 1, 2 ... in board-pin order; 6LB on C4 stays signal 0 (UID 32, `IH432`), the one head set up in the field. The packed ID is the UID (node x 100 + 32 + signal), so both move together. Source: the head tables in [`docs/wiring/README.md`](../../docs/wiring/README.md); the node pages and the v86 workbook are rebuilt from them.
2. **Only 6LB is set up in a node's Signal Manager.** Every other head is a plan, so the renumbering changes documents only.
3. **The mast sheets go on the website library page.** One tab per mast, drawn as it stands (single or two heads, high or dwarf). Under the drawing: three columns (signal and ports, blocks, turnout), then the LCOS matrix beside the JMRI logic: aspects across the top, conditions below; N/R for a turnout, X/- for a block. This replaces the Markdown format of the data review's ruling 25. Mockup of Mast 2L: shown to the owner 2026-12-01 (private page).
4. **LCOS facts (owner):** a block checkbox sets Stop or Approach on a head, not only Stop; a head can include more than one switch.

5. **Two heads are two LCOS signals (owner, 2026-12-01).** LCOS has no two-head rule: each head is its own signal with its own turnouts and blocks. Follow JMRI as closely as LCOS logic allows, so the field signals make sense on their own. A head lights for the routes where JMRI's aspect lights it (Clear and Approach the top head, the Diverging aspects the bottom head; Mast 2L toward W-2 is Diverging Approach in the twin of 2026-11-29).
6. **Approach blocks are the next signal's blocks** (owner, 2026-12-01).
7. **The page reads a stored snapshot, not a rebuild (owner, 2026-12-01).** The JMRI side comes from the signal twin's dump (`sml_dump.json`, every pair's blocks, sensors and turnout states as JMRI resolved them) and its clear-case aspects (`scenarios.json`), stored in the repo and refreshed only by `make twin` after a signal change. Staging first; the snapshot holds every level, so main and upper follow without new work.

8. **A block applies to the whole head, never to one route (owner, 2026-12-01).** That is why a two-head mast splits its routes between its heads: each head carries the routes JMRI lights it for, and its blocks are the union of those routes' blocks. Where JMRI watches a block on only some of a head's routes, the sheet lists it as a difference.

9. **How an LCOS head works (owner, 2026-12-01).** "There's a check box for all the turnouts to pick, then for each one you select if it's clear when main or diverging, else it's approach or stop. Signals start out green and the permissions are applied. Stop overrides approach." A head starts at Clear; each checked turnout has one clear position and an aspect when it is not there (Stop by default); each checked block sets Approach or Stop when occupied; the most restrictive wins, with no OR between routes. So a head checks a turnout only when every route it keeps needs it in one position. When the routes JMRI lights a head for need its own plant switch both ways, it keeps those that agree with the position most of them need (on a tie Main for a top or single head, Diverged for a bottom head), and each dropped route is a difference: Mast 2L B keeps 8RA and 8RB (Switch 1 R) and drops W-2. `tools/wiring/lcos_head_rules.py` computes each route's LCOS outcome from these settings beside JMRI's. From the vendor's pages (beaglebay.com/duinogear/docs/signal-manager/ and /multiple-signals-example/): a turnout's off-position aspect can be Approach, once used for the turnouts the next signal needs on every one of its routes, which ruling 10 drops; a signal reads only blocks and turnouts, never another signal. "Motion only" (safe alignment ANY) waits until the owner confirms the turnouts report motion (`USE_MOTION_ONLY`); until then a turnout a head's routes need either way stays unchecked and is listed as a difference.
10. **Approach comes only from the next signal's blocks (owner, 2026-12-01).** A head no longer checks the next signal's turnouts (the "Approach when off" turnouts added after the vendor docs): a check acts on every route of the head (ruling 8), so Switch 7 reversed would give 2L B Approach while it is lined toward 8RB, and they confused the sheet. Where JMRI drops to Approach because the next signal's route is not set, the sheet lists it as a difference (`approach_occupancy_only`). Each turnout on the sheet carries its reason: "own route" (checked, Stop when off its clear position) or "not checked: needed both ways" (2L B's Switch 5); a route JMRI lights a head for but LCOS drops (2L B toward W-2) is marked in the JMRI matrix "LCOS can't give this head this route".

## Open

- Which blocks set Approach. Proposed: the blocks the next signal itself watches for Stop, so the head drops to Approach when the next signal goes to Stop, as JMRI's signal mast logic does. A bumper is a permanent Stop in JMRI (2L's Main routes end at Bumpers W-1 and W-2, so JMRI shows only Approach there).
- Two-head masts entered from a leg (40LA, 40LB at Switch 39): which head lights (Open work in [`home.md`](../home.md)).

## Steps

1. Renumber the heads in board order, and add a test that each node's signal numbers run from 0 with no gaps or repeats. Done in #1552, C11 and C12 too (not in board order before); `SignalNumbers` in `test_build_lcos_node_pages.py` holds it.
2. The snapshot: an extractor from a twin run folder, and the per-head LCOS rules derived from it, with tests. Built: `tools/wiring/sml_snapshot.py` writes `jmri/layouts/hart/data/schematic/sml_resolved.json` (`make sml-snapshot RUN=<run folder>`; `--check` fails on a mast added, removed or renamed since), and `tools/wiring/lcos_head_rules.py` builds `www/data/lcos-sheets.json` from it, a site view (ADR-036): per head its routes, Stop and Approach blocks, LCOS settings and differences, per mast an All view, and a node picker; tests in `test_lcos_head_rules.py`. The committed snapshot is from the 2026-12-01 run (166 pairs); its one disabled pair is Mast 6LB to Mast 24RA, so 6LB, the one head set up in the field, has no SML route.
3. A fresh `make twin` (the last run predates the Mast 2R and 6R drop). Done 2026-12-01, stored by `make sml-snapshot`.
4. The website library page: a node picker, mast tabs, All / Top / Bottom; approved by the owner on the real page before it is published.
