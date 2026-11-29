# LCOS Signal Manager, Node C4: sample of the proposed format

Sample for the owner (data review R11, ruling 13), written by `tools/wiring/build_lcos_node_sample.py` from the
live data. It is a proposal; the reference in `docs/wiring/lcos/` is unchanged.

What changes against the current reference (`lcos_signal_manager_config_plan.xlsx`, one 23-column row per head on
the By Signal sheet, the rules on the Legend sheet, block and turnout numbers on two index sheets):

- One page per node, one section per head, so the page can sit beside the node while the screens are set.
- Fields in the order the Signal Manager asks for them (signal and ports, aligned turnout and OR aspect, blocks),
  each with the file it comes from, so a value can be checked at its source.
- Port numbers, Node:id and the checkbox number (local B-1, remote 8+B-1) are worked out on the page, not left to
  the Legend's formulas.
- Each aspect is listed with the lamp, the port it lights and the JMRI route and destination that give it, so the
  LCOS sentence and the JMRI logic can be compared aspect by aspect.
- Every head of the node is listed, wired or not; the xlsx lists only the heads `wiring.csv` has wired. Values the
  data does not hold yet print as `-`; values from the Legend's rules are marked "rule".

## Node C4

7 masts, 9 heads, 1 wired. Order: by plant (switch), then mast, top head first.

### Mast 2L, head T

Head 2L Top (`IH:HART:C1:2L_Top`), two-searchlight, faces Track Main West into OS Switch 1 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - (not wired; CTC board plans no packed head) | mast_cells.csv |
| Port A (Stop) | - | no head row in wiring.csv |
| Port B (Approach) | - | no head row in wiring.csv |
| Port C (Clear) | - | no head row in wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 1 (Node: 4 Turnout: 0) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)
- BS Switch 3 (Node: 4 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 1 Main, into OS Switch 3; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 1 Main, into OS Switch 3; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 6R, Mast 4LA, Mast 4LB.
Beyond the next plant, route not shown here: Mast 4LA, Mast 4LB.

### Mast 2L, head B

Head 2L Bottom (`IH:HART:C1:2L_Bottom`), two-searchlight, faces Track Main West into OS Switch 1 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - (not wired; CTC board plans no packed head) | mast_cells.csv |
| Port A (Stop) | - | no head row in wiring.csv |
| Port B (Approach) | - | no head row in wiring.csv |
| Port C (Clear) | - | no head row in wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 1 (Node: 4 Turnout: 0) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)
- BS Brick-Plane (Node: 4 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 1 Diverged, into Track Brick-Plane, to Mast 6R; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 1 Diverged, into Track Brick-Plane, to Mast 6R; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 6R, Mast 4LA, Mast 4LB.
Beyond the next plant, route not shown here: Mast 4LA, Mast 4LB.

### Mast 2R, single head

Head 2R (`IH:HART:C1:2R`), one-searchlight, faces Track Brick-Plane into OS Switch 1 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - (not wired; CTC board plans no packed head) | mast_cells.csv |
| Port A (Stop) | - | no head row in wiring.csv |
| Port B (Approach) | - | no head row in wiring.csv |
| Port C (Clear) | - | no head row in wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 1 (Node: 4 Turnout: 0) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)
- BS Main West (Node: 2 Block: 1) -> Remote 8 (Node 2) (rule: the OS and the block the route leaves into)

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 1 Diverged, into Track Main West, to Mast 24RA; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 1 Diverged, into Track Main West, to Mast 24RA; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24RA.

### Mast 4RA, single head

Head 4RA (`IH:HART:C1:4RA`), one-low, faces Track W-1 into OS Switch 3 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - (not wired; CTC board plans IH436) | mast_cells.csv |
| Port A (Stop) | - | no head row in wiring.csv |
| Port B (Approach) | - | no head row in wiring.csv |
| Port C (Clear) | - | no head row in wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 3 (Node: 4 Turnout: 1) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 3 (Node: 4 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)
- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 3 Main, into OS Switch 1; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 3 Main, into OS Switch 1; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24RA.
Beyond the next plant, route not shown here: Mast 24RA.

### Mast 4RB, single head

Head 4RB (`IH:HART:C1:4RB`), one-low, faces Track W-2 into OS Switch 3 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - (not wired; CTC board plans IH437) | mast_cells.csv |
| Port A (Stop) | - | no head row in wiring.csv |
| Port B (Approach) | - | no head row in wiring.csv |
| Port C (Clear) | - | no head row in wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 3 (Node: 4 Turnout: 1) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 3 (Node: 4 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)
- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 3 Diverged, into OS Switch 1; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 3 Diverged, into OS Switch 1; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24RA.
Beyond the next plant, route not shown here: Mast 24RA.

### Mast 6LA, single head

Head 6LA (`IH:HART:C1:6LA`), one-searchlight, faces Track Scale into OS Switch 5 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - (not wired; CTC board plans IH434) | mast_cells.csv |
| Port A (Stop) | - | no head row in wiring.csv |
| Port B (Approach) | - | no head row in wiring.csv |
| Port C (Clear) | - | no head row in wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 5 (Node: 4 Turnout: 2) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 5 (Node: 4 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)
- BS Brick-Plane (Node: 4 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 5 Diverged, into Track Brick-Plane, to Mast 2R; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 5 Diverged, into Track Brick-Plane, to Mast 2R; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 2R.

### Mast 6LB, single head

Head 6LB (`IH432`), one-searchlight, faces Track East Ext into OS Switch 5 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | 0 (UID 32, packed IH432) | wiring.csv |
| Port A (Stop) | 8 (C4-OU2-1) | wiring.csv |
| Port B (Approach) | 9 (C4-OU2-2) | wiring.csv |
| Port C (Clear) | 10 (C4-OU2-3) | wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 5 (Node: 4 Turnout: 2) | device master |
| Aligned | Main | lcos_signal_logic.csv |
| OR aspect | Stop | lcos_signal_logic.csv |

**Screen 3: blocks that force Stop**

- main (lcos_signal_plan_notes.csv): BS Switch 5 (Node: 4 Block: 5) -> Local 4; BS Brick-Plane (Node: 4 Block: 6) -> Local 5
- diverge (lcos_signal_plan_notes.csv): BS Switch 5 (Node: 4 Block: 5) -> Local 4; BS Scale (Node: 4 Block: 8) -> Local 7

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 5 Main, into Track Brick-Plane, to Mast 2R; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 5 Main, into Track Brick-Plane, to Mast 2R; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 2R.

### Mast 6R, head T

Head 6R Top (`IH:HART:C1:6R_Top`), two-searchlight, faces Track Brick-Plane into OS Switch 5 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - (not wired; CTC board plans no packed head) | mast_cells.csv |
| Port A (Stop) | - | no head row in wiring.csv |
| Port B (Approach) | - | no head row in wiring.csv |
| Port C (Clear) | - | no head row in wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 5 (Node: 4 Turnout: 2) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 5 (Node: 4 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)
- BS East Ext (Node: 4 Block: 7) -> Local 6 (rule: the OS and the block the route leaves into)

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 5 Main, into Track East Ext, to Mast 8RB; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 5 Main, into Track East Ext, to Mast 8RB; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 8RA, Mast 8RB.

### Mast 6R, head B

Head 6R Bottom (`IH:HART:C1:6R_Bottom`), two-searchlight, faces Track Brick-Plane into OS Switch 5 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - (not wired; CTC board plans no packed head) | mast_cells.csv |
| Port A (Stop) | - | no head row in wiring.csv |
| Port B (Approach) | - | no head row in wiring.csv |
| Port C (Clear) | - | no head row in wiring.csv |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 5 (Node: 4 Turnout: 2) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 5 (Node: 4 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)
- BS Scale (Node: 4 Block: 8) -> Local 7 (rule: the OS and the block the route leaves into)

**Aspects and what drives them**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 5 Diverged, into Track Scale, to Mast 8RA; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 5 Diverged, into Track Scale, to Mast 8RA; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 8RA, Mast 8RB.
