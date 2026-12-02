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

4 masts, 6 heads: 0 wired, 6 planned. Order: by plant (switch), then mast, top head first.

### Mast 40LA, head T

Head 40LA Top (`IH:HART:C1:40LA_Top`), two-searchlight, faces Track K-1 into OS Switch 39 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 0 (UID 32, packed IH1132) | plan: README.md |
| Port A (Stop) | plan: 8 (C11-OU2-1) | plan: README.md |
| Port B (Approach) | none | plan: README.md, the head does not light this lamp |
| Port C (Clear) | none | plan: README.md, the head does not light this lamp |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 39 (Node: 1 Turnout: 2) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 39 (Node: 1 Block: 4) -> Remote 11 (Node 1) (rule: the OS and the block the route leaves into)
- BS Switch 35b (Node: 1 Block: 5) -> Remote 12 (Node 1) (rule: the OS and the block the route leaves into)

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
| LCOS signal | plan: 1 (UID 33, packed IH1133) | plan: README.md |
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
- BS Switch 35b (Node: 1 Block: 5) -> Remote 12 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 39 Diverged, into OS Switch 35b; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 39 Diverged, into OS Switch 35b; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24L, Mast 34L.
Beyond the next plant, route not shown here: Mast 24L, Mast 34L.

### Mast 40LB, head T

Head 40LB Top (`IH:HART:C1:40LB_Top`), two-searchlight, faces Track Helix Outer into OS Switch 39 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 2 (UID 34, packed IH1134) | plan: README.md |
| Port A (Stop) | plan: 16 (C11-OU3-1) | plan: README.md |
| Port B (Approach) | plan: 17 (C11-OU3-2) | plan: README.md |
| Port C (Clear) | plan: 18 (C11-OU3-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 39 (Node: 1 Turnout: 2) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 39 (Node: 1 Block: 4) -> Remote 11 (Node 1) (rule: the OS and the block the route leaves into)
- BS Switch 35b (Node: 1 Block: 5) -> Remote 12 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 39 Main, into OS Switch 35b; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 39 Main, into OS Switch 35b; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24L, Mast 34L.
Beyond the next plant, route not shown here: Mast 24L, Mast 34L.

### Mast 40LB, head B

Head 40LB Bottom (`IH:HART:C1:40LB_Bottom`), two-searchlight, faces Track Helix Outer into OS Switch 39 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 3 (UID 35, packed IH1135) | plan: README.md |
| Port A (Stop) | plan: 19 (C11-OU3-4) | plan: README.md |
| Port B (Approach) | plan: 20 (C11-OU3-5) | plan: README.md |
| Port C (Clear) | plan: 21 (C11-OU3-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 39 (Node: 1 Turnout: 2) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 39 (Node: 1 Block: 4) -> Remote 11 (Node 1) (rule: the OS and the block the route leaves into)
- BS Switch 35b (Node: 1 Block: 5) -> Remote 12 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | - |
| Diverging Approach | yellow | B (Approach) | - |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 24L, Mast 34L.
Beyond the next plant, route not shown here: Mast 24L, Mast 34L.

### Mast 67, single head

Head 67 (`IH:HART:C1:67`), one-searchlight, faces Track K-2 into Track K-1 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 5 (UID 37, packed IH1137) | plan: README.md |
| Port A (Stop) | plan: 27 (C11-OU4-4) | plan: README.md |
| Port B (Approach) | plan: 28 (C11-OU4-5) | plan: README.md |
| Port C (Clear) | plan: 29 (C11-OU4-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | - | device master |
| Aligned | - | rule: no plant |
| OR aspect | Approach | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS K-1 (Node: 1 Block: 1) -> Remote 8 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | - |
| Approach | yellow | B (Approach) | - |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 40LA.
Beyond the next plant, route not shown here: Mast 40LA.

### Mast 68, single head

Head 68 (`IH:HART:C1:68`), one-searchlight, faces Track K-1 into Track K-2 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 4 (UID 36, packed IH1136) | plan: README.md |
| Port A (Stop) | plan: 24 (C11-OU4-1) | plan: README.md |
| Port B (Approach) | plan: 25 (C11-OU4-2) | plan: README.md |
| Port C (Clear) | plan: 26 (C11-OU4-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | - | device master |
| Aligned | - | rule: no plant |
| OR aspect | Approach | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS K-2 (Node: 1 Block: 2) -> Remote 9 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | - |
| Approach | yellow | B (Approach) | - |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 38LB.
Beyond the next plant, route not shown here: Mast 38LB.
