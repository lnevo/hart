# LCOS mast sheets

Status: active
Claimed: agent/claude/lcos-mast-sheets, /Users/lnevo/hart/.claude/worktrees/lcos-mast-sheets, since 2026-12-01 00:32

One sheet per mast that sets the field LCOS Signal Manager to match the JMRI signal mast logic, and LCOS signal numbers with no gaps.

## Owner rulings (2026-12-01)

1. **Signal numbers run without gaps, in board order.** Each node's heads are numbered 0, 1, 2 ... in board-pin order; 6LB on C4 stays signal 0 (UID 32, `IH432`), the one head set up in the field. The packed ID is the UID (node x 100 + 32 + signal), so both move together. Source: the head tables in [`docs/wiring/README.md`](../../docs/wiring/README.md); the node pages and the v86 workbook are rebuilt from them.
2. **Only 6LB is set up in a node's Signal Manager.** Every other head is a plan, so the renumbering changes documents only.
3. **The mast sheets go on the website library page.** One tab per mast, drawn as it stands (single or two heads, high or dwarf). Under the drawing: three columns (signal and ports, blocks, turnout), then the LCOS matrix beside the JMRI logic: aspects across the top, conditions below; N/R for a turnout, X/- for a block. This replaces the Markdown format of the data review's ruling 25. Mockup of Mast 2L: shown to the owner 2026-12-01 (private page).
4. **LCOS facts (owner):** a block checkbox sets Stop or Approach on a head, not only Stop; a head can include more than one switch.

## Open

- Which blocks set Approach. Proposed: the blocks the next signal itself watches for Stop, so the head drops to Approach when the next signal goes to Stop, as JMRI's signal mast logic does. A bumper is a permanent Stop in JMRI (2L's Main routes end at Bumpers W-1 and W-2, so JMRI shows only Approach there).
- Two-head masts entered from a leg (40LA, 40LB at Switch 39): which head lights (Open work in [`home.md`](../home.md)).

## Steps

1. Renumber the heads in board order, and add a test that each node's signal numbers run from 0 with no gaps or repeats. Done in #1552, C11 and C12 too (not in board order before); `SignalNumbers` in `test_build_lcos_node_pages.py` holds it.
2. Mast sheet builder: the HTML page per node from the same data as `tools/wiring/build_lcos_node_pages.py`, with the JMRI side from the discovered SML.
3. The website library page, approved by the owner on the real page before it is published.
