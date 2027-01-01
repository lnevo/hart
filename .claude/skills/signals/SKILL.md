---
name: signals
description: Use when anything about signals comes up: mast placement, names, logic or heads. Use for HART signals end to end: mast placement, facing and mast names, Signal Mast Logic on HART, and LCOS heads (a mast plan, JMRI-to-LCOS gaps, which node drives a mast, LCOS Signal Manager settings, the LCOS mast sheets, signal types, pins, signal numbers and UIDs, heads on OU boards, or a vendor (Beagle Bay) signal feature).
---

# HART signals

An index of where HART's signal rules live. Generic JMRI behaviour is in the plugin skills: `model-railroad-skills:jmri-sml-nx` (facing and protected blocks, mast slots, Signal Mast Logic discovery, NX) and `model-railroad-skills:jmri-panel-xml` (panel and tables XML edits). This skill does not repeat them.

## Masts: placement, facing and names

- **Placement** is a rule, one process for every level: the schematic plugin's `mast_rule.py`, run by its `mast_plan.py` (`external/model-railroad-skills/plugins/schematic-maps/schematic/`), with HART's input from `jmri/build/schematic/mast_inputs.py`; `build_masts.py` writes `jmri/layouts/hart/data/schematic/masts.csv`. Where masts go, heads and type, intermediates and virtual bumper masts: [ADR-024](../../../wiki/decisions/ADR-024-signals-by-rule.md). Every mast is stock Basic, no aspects disabled: [ADR-011](../../../wiki/decisions/ADR-011-basic-signals.md).
- **Facing:** `build_layout_le.py` binds each mast in the Layout Editor slot that resolves to its facing and protected blocks; Digicon panel lamps tip into the block on their edge. HART cases (the K-1/K-2 balloon, 114/115 C): [`docs/ctc/SIGNAL_FACING.md`](../../../docs/ctc/SIGNAL_FACING.md).
- **Names** follow the US&S lever plan; intermediates by milepost; hidden masts `Bumper <track>`: [`docs/jmri/MAST_NAMES.md`](../../../docs/jmri/MAST_NAMES.md), checked by `PYTHONPATH=tools/hartlib/src:jmri/lib python3 -m hartlib.layout.devices check`. Masts keep their names; a rename is the owner's call.

## Signal Mast Logic

- Stock JMRI discovery writes every pair; no prediction tool is built, and a disagreement is raised only when the owner finds one (R10). Mechanics: `model-railroad-skills:jmri-sml-nx`.
- Discover run, inputs and outputs (`discovered_sml.xml`): [native SML](../../../wiki/pipelines/native-sml.md).
- Validation by hand in a twin JMRI: `make twin` (about 10 minutes), then `make sml-snapshot RUN=<run>` for `sml_resolved.json`: [signal twin](../../../wiki/pipelines/signal-twin.md).

## JMRI masts to Digicon heads to LCOS heads

JMRI masts are SignalHeadSignalMasts on Virtual heads; a wired head's IH number is the packed radio node x 100 + slot from `wiring.csv`, and the field head is an LCOS signal on that node: [Digicon signal beans](../../../wiki/pipelines/digicon-signal-beans.md). The LCOS side is below.

## Who does what

- `schematic-builder` places and edits masts (the rule, the device master, the panel build).
- `panel-tracer` diagnoses a mast that shows the wrong aspect, read-only.
- The `advisor` skill takes a hard signalling rule that should generalise, before the owner decides.

## LCOS signal heads

JMRI drives the field heads and its signal mast logic is the reference. Each head is also set up in its node's LCOS Signal Manager, so it shows sensible aspects on its own; LCOS follows JMRI as closely as its logic allows. Only Mast 6LB is set up in the field; every other head is a plan, so a change there changes documents only.

### Where the rules are

- How a head works, its settings and each head's plant switch: [`docs/wiring/README.md`](../../../docs/wiring/README.md), "LCOS Signal Manager (Unheld)"; board and pin rules under "Digicon heads and OU boards".
- Owner rulings 1 to 14, the bench results and the pin-mapping decisions: [LCOS mast sheets](../../../archive/history/wiki/projects/lcos-mast-sheets.md) (archived). The rulings index, rulings 15 and 16 in full, and any new ruling (numbered and dated): [LCOS standard as code](../../../wiki/projects/lcos-standard-build.md). When that project closes, the rulings move to the wiring README, and this skill's links move with them.

### The rules, briefly

- **One head, one LCOS signal.** LCOS has no two-head rule. A head starts at Clear; each checked turnout and block lowers it; the most restrictive wins; there is no OR between routes. A check acts on every route of the head.
- **Routes by head.** A head carries the routes JMRI lights it for; its blocks are the union of those routes' blocks. Approach comes only from the next signal's blocks. Where routes split at a later switch, the head watches up to the split and checks the split switch (rulings 11 and 13), and the switch where a clear-side bumper route leaves the mast routes (ruling 14).
- **Every gap from JMRI is listed** on the sheet as a difference, never hidden; "less restrictive" (LCOS greener than JMRI) is the case to drive to zero.
- **Signal types and pins (owner, 2026-12-30).** Every head is wired red, yellow and green, but shows only the lamps JMRI lights on it; the others stay dark until a route uses them. An aspect can drive another aspect's pin (ruling 12): a head JMRI keeps red is STOP/CLEAR with Clear on the red pin; a head JMRI shows only red or yellow is STOP/APPROACH/CLEAR with Clear on the yellow pin, and so is a capped head (ruling 17); every other head has Clear on green. A head of the lower level board plan has Clear on green whatever JMRI shows (ruling 15: 2R T and 40LA T).
- **Numbering.** Each node's signals run 0, 1, 2 ... in board-pin order with no gaps; the UID is node x 100 + 32 + signal. 6LB stays signal 0 on C4.
- **Boards.** A mast's heads go on one OU board where they fit, may span boards of one node, never two nodes; a mast goes on the node that drives its switch, and when that node is full, whole switches move to another node of the same zone (its area, on any level; ruling 19 as amended). A node address is a radio route, not an area (`lcos_route_problems`).
- **Vendor facts (bench, 2026-12-01).** "Motion only" works only with servo turnouts, so it stays off (`USE_MOTION_ONLY`). A signal reads blocks and turnouts, never another signal.

### Tools

- `docs/wiring/scripts/lcos_head_rules.py` builds the sheets data from the stored SML snapshot; tests in `docs/wiring/scripts/tests/test_lcos_head_rules.py`. The page is `www/library/lcos-sheets.html`.
- The JMRI side is `jmri/layouts/hart/data/schematic/sml_resolved.json`, refreshed only after a signal change: `make twin` (about 10 minutes, by hand), then `make sml-snapshot RUN=<run>`.
- Node pages and the workbook: `docs/wiring/scripts/build_lcos_node_pages.py`. Wiring flows one way (`make wiring-freeze`); never edit `wiring.csv` by hand.

Signal and mast changes in JMRI go through the source data and SML discovery, never a patched `tables.xml`; the panel and desk need the owner's approval (panel-approval skill). The owner sets field Signal Manager settings from the sheet; agents never command field devices.
