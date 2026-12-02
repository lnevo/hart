# LCOS Signal Manager, Node C4

The Signal Manager settings of the signal heads on Node C4, written by `tools/wiring/build_lcos_node_pages.py`
from the live data; edit the sources, not this page. The list of nodes is in [index.md](index.md).

One section per head on this node, in the order the Signal Manager screens ask for them: signal and ports, aligned
turnout and OR aspect, the blocks that force Stop, then the aspects the head lights. A head is on the node that
drives its lamps: the node `wiring.csv` wires it to, else the node `docs/wiring/README.md` plans its mast on, else its
plant's turnout node. Each value names the file it comes from. A head not wired yet shows its planned ports from
`docs/wiring/README.md`, marked "plan"; values the old Legend's rules give are marked "rule"; values no source holds
print as `-`. Ports are the Signal Manager's numbers ((board - 1) x 8 + pin - 1); block checkboxes are local B-1 on
this node and remote 8 + B-1 on another.

## Node C4

7 masts, 9 heads: 1 wired, 8 planned. Order: by plant (switch), then mast, top head first.

### Mast 2L, head T

Head 2L Top (`IH:HART:C1:2L_Top`), two-searchlight, faces Track Main West into OS Switch 1 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 2 (UID 34, packed IH434) | plan: README.md |
| Port A (Stop) | plan: 16 (C4-OU3-1) | plan: README.md |
| Port B (Approach) | plan: 17 (C4-OU3-2) | plan: README.md |
| Port C (Clear) | none | plan: README.md, the head does not light this lamp |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 1 (Node: 4 Turnout: 0) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)
- BS Switch 3 (Node: 4 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | yellow | B (Approach) | Switch 1 Main, into OS Switch 3; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 1 Main, into OS Switch 3; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 6R, Bumper W-1, Bumper W-2.
Beyond the next plant, route not shown here: Bumper W-1, Bumper W-2.

### Mast 2L, head B

Head 2L Bottom (`IH:HART:C1:2L_Bottom`), two-searchlight, faces Track Main West into OS Switch 1 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 4 (UID 36, packed IH436) | plan: README.md |
| Port A (Stop) | plan: 19 (C4-OU3-4) | plan: README.md |
| Port B (Approach) | plan: 20 (C4-OU3-5) | plan: README.md |
| Port C (Clear) | plan: 21 (C4-OU3-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 1 (Node: 4 Turnout: 0) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)
- BS Brick-Plane (Node: 4 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 1 Diverged, into Track Brick-Plane, to Mast 6R; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 1 Diverged, into Track Brick-Plane, to Mast 6R; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 6R, Bumper W-1, Bumper W-2.
Beyond the next plant, route not shown here: Bumper W-1, Bumper W-2.

### Mast 2R, single head

Head 2R (`IH:HART:C1:2R`), one-searchlight, faces Track Brick-Plane into OS Switch 1 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 3 (UID 35, packed IH435) | plan: README.md |
| Port A (Stop) | plan: 18 (C4-OU3-3) | plan: README.md |
| Port B (Approach) | plan: 22 (C4-OU3-7) | plan: README.md |
| Port C (Clear) | plan: 23 (C4-OU3-8) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 1 (Node: 4 Turnout: 0) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)
- BS Main West (Node: 2 Block: 1) -> Remote 8 (Node 2) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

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
| LCOS signal | plan: 5 (UID 37, packed IH437) | plan: README.md |
| Port A (Stop) | plan: 24 (C4-OU4-1) | plan: README.md |
| Port B (Approach) | plan: 25 (C4-OU4-2) | plan: README.md |
| Port C (Clear) | plan: 26 (C4-OU4-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 3 (Node: 4 Turnout: 1) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 3 (Node: 4 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)
- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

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
| LCOS signal | plan: 6 (UID 38, packed IH438) | plan: README.md |
| Port A (Stop) | plan: 27 (C4-OU4-4) | plan: README.md |
| Port B (Approach) | plan: 28 (C4-OU4-5) | plan: README.md |
| Port C (Clear) | plan: 29 (C4-OU4-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 3 (Node: 4 Turnout: 1) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 3 (Node: 4 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)
- BS Switch 1 (Node: 4 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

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
| LCOS signal | plan: 1 (UID 33, packed IH433) | plan: README.md |
| Port A (Stop) | plan: 11 (C4-OU2-4) | plan: README.md |
| Port B (Approach) | plan: 12 (C4-OU2-5) | plan: README.md |
| Port C (Clear) | plan: 13 (C4-OU2-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 5 (Node: 4 Turnout: 2) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 5 (Node: 4 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)
- BS Brick-Plane (Node: 4 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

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

**Aspects this head lights, and Stop**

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
| LCOS signal | plan: 7 (UID 39, packed IH439) | plan: README.md |
| Port A (Stop) | plan: 32 (C4-OU5-1) | plan: README.md |
| Port B (Approach) | plan: 33 (C4-OU5-2) | plan: README.md |
| Port C (Clear) | plan: 34 (C4-OU5-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 5 (Node: 4 Turnout: 2) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 5 (Node: 4 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)
- BS East Ext (Node: 4 Block: 7) -> Local 6 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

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
| LCOS signal | plan: 8 (UID 40, packed IH440) | plan: README.md |
| Port A (Stop) | plan: 35 (C4-OU5-4) | plan: README.md |
| Port B (Approach) | plan: 36 (C4-OU5-5) | plan: README.md |
| Port C (Clear) | plan: 37 (C4-OU5-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 5 (Node: 4 Turnout: 2) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 5 (Node: 4 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)
- BS Scale (Node: 4 Block: 8) -> Local 7 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 5 Diverged, into Track Scale, to Mast 8RA; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 5 Diverged, into Track Scale, to Mast 8RA; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 8RA, Mast 8RB.
