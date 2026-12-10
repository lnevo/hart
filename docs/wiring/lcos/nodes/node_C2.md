# LCOS Signal Manager, Node C2

The Signal Manager settings of the signal heads on Node C2, written by `docs/wiring/scripts/build_lcos_node_pages.py`
from the live data; edit the sources, not this page. The list of nodes is in [index.md](index.md).

One section per head on this node, in the order the Signal Manager screens ask for them: signal and ports, aligned
turnout and OR aspect, the blocks that force Stop, then the aspects the head lights. A head is on the node that
drives its lamps: the node `wiring.csv` wires it to, else the node `docs/wiring/README.md` plans its mast on, else its
plant's turnout node. Each value names the file it comes from. A head not wired yet shows its planned ports from
`docs/wiring/README.md`, marked "plan"; values the old Legend's rules give are marked "rule"; values no source holds
print as `-`. Ports are the Signal Manager's numbers ((board - 1) x 8 + pin - 1); block checkboxes are local B-1 on
this node and remote 8 + B-1 on another.

## Node C2

3 masts, 4 heads: 0 wired, 4 planned. Order: by plant (switch), then mast, top head first.

### Mast 24L, single head

Head 24L (`IH:HART:C1:24L`), one-searchlight, faces Track West Ext into OS Switch 23a (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 2 (UID 34, packed IH234) | plan: README.md |
| Port A (Stop) | plan: 8 (C2-OU2-1) | plan: README.md |
| Port B (Approach) | plan: 9 (C2-OU2-2) | plan: README.md |
| Port C (Clear) | plan: 10 (C2-OU2-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 23 (Node: 12 Turnout: 4) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 23a (Node: 12 Block: 4) -> Remote 11 (Node 12) (rule: the OS and the block the route leaves into)
- BS Switch 23b (Node: 12 Block: 6) -> Remote 13 (Node 12) (rule: the OS and the block the route leaves into)
- BS Main West (Node: 2 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 23 Main, into OS Switch 23b / Track Main West; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 23 Main, into OS Switch 23b / Track Main West; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 2L.
Beyond the next plant, route not shown here: Mast 2L.

### Mast 24RA, head T

Head 24RA Top (`IH:HART:C1:24RA_Top`), two-searchlight, faces Track Main West into OS Switch 23a (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 0 (UID 32, packed IH232) | plan: README.md |
| Port A (Stop) | plan: 0 (C2-OU1-1) | plan: README.md |
| Port B (Approach) | plan: 1 (C2-OU1-2) | plan: README.md |
| Port C (Clear) | plan: 2 (C2-OU1-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 23 (Node: 12 Turnout: 4) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 23a (Node: 12 Block: 4) -> Remote 11 (Node 12) (rule: the OS and the block the route leaves into)
- BS West Ext (Node: 1 Block: 8) -> Remote 15 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 23 Main, into Track West Ext, to Mast 36RA; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 23 Main, into Track West Ext, to Mast 36RA; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 36RA, Mast 36RB.
Beyond the next plant, route not shown here: Mast 36RB.

### Mast 24RA, head B

Head 24RA Bottom (`IH:HART:C1:24RA_Bottom`), two-searchlight, faces Track Main West into OS Switch 23a (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 1 (UID 33, packed IH233) | plan: README.md |
| Port A (Stop) | plan: 3 (C2-OU1-4) | plan: README.md |
| Port B (Approach) | plan: 4 (C2-OU1-5) | plan: README.md |
| Port C (Clear) | plan: 5 (C2-OU1-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 23 (Node: 12 Turnout: 4) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 23a (Node: 12 Block: 4) -> Remote 11 (Node 12) (rule: the OS and the block the route leaves into)
- BS Switch 23b (Node: 12 Block: 6) -> Remote 13 (Node 12) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 23 Diverged, into OS Switch 23b; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 23 Diverged, into OS Switch 23b; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 36RA, Mast 36RB.
Beyond the next plant, route not shown here: Mast 36RB.

### Mast 24RB, single head

Head 24RB (`IH:HART:C1:24RB`), one-low, faces Track S-R into OS Switch 23b (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 3 (UID 35, packed IH235) | plan: README.md |
| Port A (Stop) | plan: 11 (C2-OU2-4) | plan: README.md |
| Port B (Approach) | plan: 12 (C2-OU2-5) | plan: README.md |
| Port C (Clear) | plan: 13 (C2-OU2-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 23 (Node: 12 Turnout: 4) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 23b (Node: 12 Block: 6) -> Remote 13 (Node 12) (rule: the OS and the block the route leaves into)
- BS Switch 23a (Node: 12 Block: 4) -> Remote 11 (Node 12) (rule: the OS and the block the route leaves into)
- BS Switch 31 (Node: 12 Block: 7) -> Remote 14 (Node 12) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 23 Main, into OS Switch 23a / OS Switch 31; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 23 Main, into OS Switch 23a / OS Switch 31; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 36RB.
Beyond the next plant, route not shown here: Mast 36RB.
