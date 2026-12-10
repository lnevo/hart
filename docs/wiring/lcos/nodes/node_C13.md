# LCOS Signal Manager, Node C13

The Signal Manager settings of the signal heads on Node C13, written by `docs/wiring/scripts/build_lcos_node_pages.py`
from the live data; edit the sources, not this page. The list of nodes is in [index.md](index.md).

One section per head on this node, in the order the Signal Manager screens ask for them: signal and ports, aligned
turnout and OR aspect, the blocks that force Stop, then the aspects the head lights. A head is on the node that
drives its lamps: the node `wiring.csv` wires it to, else the node `docs/wiring/README.md` plans its mast on, else its
plant's turnout node. Each value names the file it comes from. A head not wired yet shows its planned ports from
`docs/wiring/README.md`, marked "plan"; values the old Legend's rules give are marked "rule"; values no source holds
print as `-`. Ports are the Signal Manager's numbers ((board - 1) x 8 + pin - 1); block checkboxes are local B-1 on
this node and remote 8 + B-1 on another.

## Node C13

4 masts, 6 heads: 0 wired, 6 planned. Order: by plant (switch), then mast, top head first.

### Mast 8LA, head T

Head 8LA Top (`IH:HART:C1:8LA_Top`), two-low, faces Track Barn into OS Switch 7 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 2 (UID 34, packed IH1334) | plan: README.md |
| Port A (Stop) | plan: 16 (C13-OU3-1) | plan: README.md |
| Port B (Approach) | plan: 17 (C13-OU3-2) | plan: README.md |
| Port C (Clear) | plan: 18 (C13-OU3-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 7 (Node: 13 Turnout: 0) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 7 (Node: 13 Block: 3) -> Local 2 (rule: the OS and the block the route leaves into)
- BS Scale (Node: 4 Block: 8) -> Remote 15 (Node 4) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 7 Main, into Track Scale, to Mast 6LA; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 7 Main, into Track Scale, to Mast 6LA; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 6LB, Mast 6LA.
Beyond the next plant, route not shown here: Mast 6LB.

### Mast 8LA, head B

Head 8LA Bottom (`IH:HART:C1:8LA_Bottom`), two-low, faces Track Barn into OS Switch 7 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 3 (UID 35, packed IH1335) | plan: README.md |
| Port A (Stop) | plan: 19 (C13-OU3-4) | plan: README.md |
| Port B (Approach) | plan: 20 (C13-OU3-5) | plan: README.md |
| Port C (Clear) | plan: 21 (C13-OU3-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 7 (Node: 13 Turnout: 0) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 7 (Node: 13 Block: 3) -> Local 2 (rule: the OS and the block the route leaves into)
- BS Switch 7b (Node: 13 Block: 4) -> Local 3 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 7 Diverged, into OS Switch 7b; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 7 Diverged, into OS Switch 7b; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 6LB, Mast 6LA.
Beyond the next plant, route not shown here: Mast 6LB.

### Mast 8LB, single head

Head 8LB (`IH:HART:C1:8LB`), one-searchlight, faces Track Main East into OS Switch 7b (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 1 (UID 33, packed IH1333) | plan: README.md |
| Port A (Stop) | plan: 3 (C13-OU1-4) | plan: README.md |
| Port B (Approach) | plan: 4 (C13-OU1-5) | plan: README.md |
| Port C (Clear) | plan: 5 (C13-OU1-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 7 (Node: 13 Turnout: 0) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 7b (Node: 13 Block: 4) -> Local 3 (rule: the OS and the block the route leaves into)
- BS Switch 7 (Node: 13 Block: 3) -> Local 2 (rule: the OS and the block the route leaves into)
- BS East Ext (Node: 4 Block: 7) -> Remote 14 (Node 4) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 7 Main, into OS Switch 7 / Track East Ext; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 7 Main, into OS Switch 7 / Track East Ext; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 6LB.
Beyond the next plant, route not shown here: Mast 6LB.

### Mast 8RA, single head

Head 8RA (`IH:HART:C1:8RA`), one-searchlight, faces Track Scale into OS Switch 7 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 0 (UID 32, packed IH1332) | plan: README.md |
| Port A (Stop) | plan: 0 (C13-OU1-1) | plan: README.md |
| Port B (Approach) | plan: 1 (C13-OU1-2) | plan: README.md |
| Port C (Clear) | plan: 2 (C13-OU1-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 7 (Node: 13 Turnout: 0) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 7 (Node: 13 Block: 3) -> Local 2 (rule: the OS and the block the route leaves into)
- BS Switch 7b (Node: 13 Block: 4) -> Local 3 (rule: the OS and the block the route leaves into)
- BS Barn (Node: 13 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 7 Main, into OS Switch 7b / Track Barn; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 7 Main, into OS Switch 7b / Track Barn; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24RB, Mast 32R.
Beyond the next plant, route not shown here: Mast 24RB, Mast 32R.

### Mast 8RB, head T

Head 8RB Top (`IH:HART:C1:8RB_Top`), two-searchlight, faces Track East Ext into OS Switch 7b (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 4 (UID 36, packed IH1336) | plan: README.md |
| Port A (Stop) | plan: 24 (C13-OU4-1) | plan: README.md |
| Port B (Approach) | plan: 25 (C13-OU4-2) | plan: README.md |
| Port C (Clear) | plan: 26 (C13-OU4-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 7 (Node: 13 Turnout: 0) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 7b (Node: 13 Block: 4) -> Local 3 (rule: the OS and the block the route leaves into)
- BS Main East (Node: 2 Block: 3) -> Remote 10 (Node 2) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 7 Main, into Track Main East, to Mast 34R; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 7 Main, into Track Main East, to Mast 34R; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24RB, Mast 32R, Mast 34R.
Beyond the next plant, route not shown here: Mast 24RB, Mast 32R.

### Mast 8RB, head B

Head 8RB Bottom (`IH:HART:C1:8RB_Bottom`), two-searchlight, faces Track East Ext into OS Switch 7b (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 5 (UID 37, packed IH1337) | plan: README.md |
| Port A (Stop) | plan: 27 (C13-OU4-4) | plan: README.md |
| Port B (Approach) | plan: 28 (C13-OU4-5) | plan: README.md |
| Port C (Clear) | plan: 29 (C13-OU4-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 7 (Node: 13 Turnout: 0) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 7b (Node: 13 Block: 4) -> Local 3 (rule: the OS and the block the route leaves into)
- BS Switch 7 (Node: 13 Block: 3) -> Local 2 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 7 Diverged, into OS Switch 7; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 7 Diverged, into OS Switch 7; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24RB, Mast 32R, Mast 34R.
Beyond the next plant, route not shown here: Mast 24RB, Mast 32R.
