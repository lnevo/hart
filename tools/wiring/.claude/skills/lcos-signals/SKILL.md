---
name: lcos-signals
description: Use when a task sets up, plans, compares or wires LCOS signal heads: the LCOS Signal Manager settings, the LCOS mast sheets, signal types and pin mapping, signal numbers and UIDs, placing heads on OU boards, freeing pins or boards, how close LCOS comes to the JMRI signal mast logic, or a vendor (Beagle Bay) signal feature.
---

# LCOS signal heads

JMRI drives the field heads and its signal mast logic is the reference. Each head is also set up in its node's LCOS Signal Manager, so it shows sensible aspects on its own; LCOS follows JMRI as closely as its logic allows. Only Mast 6LB is set up in the field; every other head is a plan, so a change there changes documents only.

## Where the rules are

- How a head works, its settings and each head's plant switch: [`docs/wiring/README.md`](../../../../../docs/wiring/README.md), "LCOS Signal Manager (Unheld)"; board and pin rules under "Digicon heads and OU boards".
- Owner rulings 1 to 14, the bench results and the pin-mapping decisions: [LCOS mast sheets](../../../../../archive/history/wiki/projects/lcos-mast-sheets.md) (archived). The rulings index, rulings 15 and 16 in full, and any new ruling (numbered and dated): [LCOS standard as code](../../../../../wiki/projects/lcos-standard-build.md). When that project closes, the rulings move to the wiring README, and this skill's links move with them.

## The rules in short

- **One head, one LCOS signal.** LCOS has no two-head rule. A head starts at Clear; each checked turnout and block lowers it; the most restrictive wins; there is no OR between routes. A check acts on every route of the head.
- **Routes by head.** A head carries the routes JMRI lights it for; its blocks are the union of those routes' blocks. Approach comes only from the next signal's blocks. Where routes split at a later switch, the head watches up to the split and checks the split switch (rulings 11 and 13), and the switch where a clear-side bumper route leaves the mast routes (ruling 14).
- **Every gap from JMRI is listed** on the sheet as a difference, never hidden; "less restrictive" (LCOS greener than JMRI) is the case to drive to zero.
- **Signal types and pins (ruling 12 and after).** An aspect can drive another aspect's pin. A head JMRI keeps red is STOP/CLEAR with Clear on the red pin (one lamp wired); a head JMRI shows only red or yellow keeps STOP/APPROACH/CLEAR with Clear on the yellow pin (two lamps); every other head uses three pins. Each head gets only the pins it lights.
- **Numbering.** Each node's signals run 0, 1, 2 ... in board-pin order with no gaps; the UID is node x 100 + 32 + signal. 6LB stays signal 0 on C4.
- **Boards.** A mast's heads go on one OU board where they fit, may span boards of one node, never two nodes; a mast goes on the node that drives its switch, and when that node is full, whole switches move to another node of the same zone (its area, on any level; ruling 19 as amended). A node address is a radio route, not an area (`lcos_route_problems`).
- **Vendor facts (bench, 2026-12-01).** "Motion only" works only with servo turnouts, so it stays off (`USE_MOTION_ONLY`). A signal reads blocks and turnouts, never another signal.

## Tools

- `tools/wiring/lcos_head_rules.py` builds the sheets data from the stored SML snapshot; tests in `tools/audit/tests/test_lcos_head_rules.py`. The page is `www/library/lcos-sheets.html`.
- The JMRI side is `jmri/layouts/hart/data/schematic/sml_resolved.json`, refreshed only after a signal change: `make twin` (about an hour, by hand), then `make sml-snapshot RUN=<run>`.
- Node pages and the workbook: `tools/wiring/build_lcos_node_pages.py`. Wiring flows one way (`make wiring-freeze`); never edit `wiring.csv` by hand.

Signal and mast changes in JMRI go through the source data and SML discovery, never a patched `tables.xml`; the panel and desk need the owner's approval (panel-approval skill). The owner sets field Signal Manager settings from the sheet; agents never command field devices.
