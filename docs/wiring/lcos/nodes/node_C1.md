# LCOS Signal Manager, Node C1

The Signal Manager settings of the signal heads on Node C1, written by `docs/wiring/scripts/build_lcos_node_pages.py`
from the live data; edit the sources, not this page. The list of nodes is in [index.md](index.md).

One section per head on this node, in the order the Signal Manager screens ask for them: signal and ports, aligned
turnout and OR aspect, the blocks that force Stop, then the aspects the head lights. A head is on the node that
drives its lamps: the node `wiring.csv` wires it to, else the node `docs/wiring/README.md` plans its mast on, else its
plant's turnout node. Each value names the file it comes from. A head not wired yet shows its planned ports from
`docs/wiring/README.md`, marked "plan"; values the old Legend's rules give are marked "rule"; values no source holds
print as `-`. Ports are the Signal Manager's numbers ((board - 1) x 8 + pin - 1); block checkboxes are local B-1 on
this node and remote 8 + B-1 on another.

## Node C1

6 masts, 8 heads: 0 wired, 8 planned. Order: by plant (switch), then mast, top head first.

### Mast 36RA, head T

Head 36RA Top (`IH:HART:C1:36RA_Top`), two-searchlight, faces Track West Ext into OS Switch 35b (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 0 (UID 32, packed IH132) | plan: README.md |
| Port A (Stop) | plan: 8 (C1-OU2-1) | plan: README.md |
| Port B (Approach) | plan: 9 (C1-OU2-2) | plan: README.md |
| Port C (Clear) | plan: 10 (C1-OU2-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 35 (Node: 1 Turnout: 0) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 35b (Node: 1 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)
- BS Switch 35a (Node: 1 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 35 Main, into OS Switch 35a; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 35 Main, into OS Switch 35a; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 68, Mast 132RA.
Beyond the next plant, route not shown here: Mast 68, Mast 132RA.

### Mast 36RA, head B

Head 36RA Bottom (`IH:HART:C1:36RA_Bottom`), two-searchlight, faces Track West Ext into OS Switch 35b (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 1 (UID 33, packed IH133) | plan: README.md |
| Port A (Stop) | plan: 11 (C1-OU2-4) | plan: README.md |
| Port B (Approach) | plan: 12 (C1-OU2-5) | plan: README.md |
| Port C (Clear) | plan: 13 (C1-OU2-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 35 (Node: 1 Turnout: 0) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 35b (Node: 1 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)
- BS Switch 35a (Node: 1 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | - |
| Diverging Approach | yellow | B (Approach) | - |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 68, Mast 132RA.
Beyond the next plant, route not shown here: Mast 68, Mast 132RA.

### Mast 36RB, head T

Head 36RB Top (`IH:HART:C1:36RB_Top`), two-searchlight, faces Track East Lead into OS Switch 35a (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 2 (UID 34, packed IH134) | plan: README.md |
| Port A (Stop) | plan: 16 (C1-OU3-1) | plan: README.md |
| Port B (Approach) | plan: 17 (C1-OU3-2) | plan: README.md |
| Port C (Clear) | plan: 18 (C1-OU3-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 35 (Node: 1 Turnout: 0) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 35a (Node: 1 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)
- BS Switch 37 (Node: 1 Block: 3) -> Local 2 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 35 Main, into OS Switch 37; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 35 Main, into OS Switch 37; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 67, Mast 68, Mast 132RA, Mast 132RB.
Beyond the next plant, route not shown here: Mast 67, Mast 68, Mast 132RA, Mast 132RB.

### Mast 36RB, head B

Head 36RB Bottom (`IH:HART:C1:36RB_Bottom`), two-searchlight, faces Track East Lead into OS Switch 35a (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 3 (UID 35, packed IH135) | plan: README.md |
| Port A (Stop) | plan: 19 (C1-OU3-4) | plan: README.md |
| Port B (Approach) | plan: 20 (C1-OU3-5) | plan: README.md |
| Port C (Clear) | plan: 21 (C1-OU3-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 35 (Node: 1 Turnout: 0) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 35a (Node: 1 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)
- BS Switch 35b (Node: 1 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 35 Diverged, into OS Switch 35b; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 35 Diverged, into OS Switch 35b; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 67, Mast 68, Mast 132RA, Mast 132RB.
Beyond the next plant, route not shown here: Mast 67, Mast 68, Mast 132RA, Mast 132RB.

### Mast 38LA, single head

Head 38LA (`IH:HART:C1:38LA`), one-searchlight, faces Track Helix Inner into OS Switch 37 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 4 (UID 36, packed IH136) | plan: README.md |
| Port A (Stop) | plan: 24 (C1-OU4-1) | plan: README.md |
| Port B (Approach) | plan: 25 (C1-OU4-2) | plan: README.md |
| Port C (Clear) | plan: 26 (C1-OU4-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 37 (Node: 1 Turnout: 1) | device master |
| Aligned | Main | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 37 (Node: 1 Block: 3) -> Local 2 (rule: the OS and the block the route leaves into)
- BS Switch 35a (Node: 1 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 37 Main, into OS Switch 35a; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 37 Main, into OS Switch 35a; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 34L.
Beyond the next plant, route not shown here: Mast 34L.

### Mast 38LB, single head

Head 38LB (`IH:HART:C1:38LB`), one-searchlight, faces Track K-2 into OS Switch 37 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 5 (UID 37, packed IH137) | plan: README.md |
| Port A (Stop) | plan: 27 (C1-OU4-4) | plan: README.md |
| Port B (Approach) | plan: 28 (C1-OU4-5) | plan: README.md |
| Port C (Clear) | plan: 29 (C1-OU4-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 37 (Node: 1 Turnout: 1) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 37 (Node: 1 Block: 3) -> Local 2 (rule: the OS and the block the route leaves into)
- BS Switch 35a (Node: 1 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 37 Diverged, into OS Switch 35a; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 37 Diverged, into OS Switch 35a; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 34L.
Beyond the next plant, route not shown here: Mast 34L.

### Mast 67, single head

Head 67 (`IH:HART:C1:67`), one-searchlight, faces Track K-2 into Track K-1 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 7 (UID 39, packed IH139) | plan: README.md |
| Port A (Stop) | plan: 35 (C1-OU5-4) | plan: README.md |
| Port B (Approach) | plan: 36 (C1-OU5-5) | plan: README.md |
| Port C (Clear) | plan: 37 (C1-OU5-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | - | device master |
| Aligned | - | rule: no plant |
| OR aspect | Approach | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS K-1 (Node: 1 Block: 1) -> Local 0 (rule: the OS and the block the route leaves into)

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
| LCOS signal | plan: 6 (UID 38, packed IH138) | plan: README.md |
| Port A (Stop) | plan: 32 (C1-OU5-1) | plan: README.md |
| Port B (Approach) | plan: 33 (C1-OU5-2) | plan: README.md |
| Port C (Clear) | plan: 34 (C1-OU5-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | - | device master |
| Aligned | - | rule: no plant |
| OR aspect | Approach | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS K-2 (Node: 1 Block: 2) -> Local 1 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | - |
| Approach | yellow | B (Approach) | - |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 38LB.
Beyond the next plant, route not shown here: Mast 38LB.
