# LCOS Signal Manager, Node C11

The Signal Manager settings of the signal heads on Node C11, written by `tools/wiring/build_lcos_node_pages.py`
from the live data; edit the sources, not this page. The list of nodes is in [index.md](index.md).

One section per head on this node, in the order the Signal Manager screens ask for them: signal and ports, aligned
turnout and OR aspect, the blocks that force Stop, then the aspects the head lights. A head is on the node that
drives its lamps: the node `wiring.csv` wires it to, else the node `docs/wiring/README.md` plans its mast on, else its
plant's turnout node. Each value names the file it comes from. A head not wired yet shows its planned ports from
`docs/wiring/README.md`, marked "plan"; values the old Legend's rules give are marked "rule"; values no source holds
print as `-`. Ports are the Signal Manager's numbers ((board - 1) x 8 + pin - 1); block checkboxes are local B-1 on
this node and remote 8 + B-1 on another.

## Node C11

2 masts, 4 heads: 0 wired, 2 planned. Order: by plant (switch), then mast, top head first.

### Mast 40LA, head T

Head 40LA Top (`IH:HART:C1:40LA_Top`), two-searchlight, faces Track K-1 into OS Switch 39 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 0 (UID 32, packed IH1132) | plan: README.md |
| Port A (Stop) | plan: 8 (C11-OU2-1) | plan: README.md |
| Port B (Approach) | plan: 9 (C11-OU2-2) | plan: README.md |
| Port C (Clear) | plan: 10 (C11-OU2-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 39 (Node: 1 Turnout: 2) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 39 (Node: 1 Block: 4) -> Remote 11 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | - |
| Approach | yellow | B (Approach) | - |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24L, Mast 34L.
Beyond the next plant, route not shown here: Mast 24L, Mast 34L.

### Mast 40LA, head B

Head 40LA Bottom (`IH:HART:C1:40LA_Bottom`), two-searchlight, faces Track K-1 into OS Switch 39 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 3 (UID 35, packed IH1135) | plan: README.md |
| Port A (Stop) | plan: 11 (C11-OU2-4) | plan: README.md |
| Port B (Approach) | plan: 12 (C11-OU2-5) | plan: README.md |
| Port C (Clear) | plan: 13 (C11-OU2-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 39 (Node: 1 Turnout: 2) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 39 (Node: 1 Block: 4) -> Remote 11 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 39 Diverged, into -; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 39 Diverged, into -; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24L, Mast 34L.
Beyond the next plant, route not shown here: Mast 24L, Mast 34L.

### Mast 40LB, head T

Head 40LB Top (`IH:HART:C1:40LB_Top`), two-searchlight, faces Track Helix Outer into OS Switch 39 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - | no row for this head in wiring.csv or README.md; README.md plans Mast 40LB on C11 as single head |
| Port A (Stop) | - | as LCOS signal |
| Port B (Approach) | - | as LCOS signal |
| Port C (Clear) | - | as LCOS signal |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 39 (Node: 1 Turnout: 2) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 39 (Node: 1 Block: 4) -> Remote 11 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 39 Main, into -; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 39 Main, into -; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24L, Mast 34L.
Beyond the next plant, route not shown here: Mast 24L, Mast 34L.

### Mast 40LB, head B

Head 40LB Bottom (`IH:HART:C1:40LB_Bottom`), two-searchlight, faces Track Helix Outer into OS Switch 39 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | - | no row for this head in wiring.csv or README.md; README.md plans Mast 40LB on C11 as single head |
| Port A (Stop) | - | as LCOS signal |
| Port B (Approach) | - | as LCOS signal |
| Port C (Clear) | - | as LCOS signal |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 39 (Node: 1 Turnout: 2) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 39 (Node: 1 Block: 4) -> Remote 11 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | - |
| Diverging Approach | yellow | B (Approach) | - |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24L, Mast 34L.
Beyond the next plant, route not shown here: Mast 24L, Mast 34L.
