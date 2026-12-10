# LCOS Signal Manager, Node C12

The Signal Manager settings of the signal heads on Node C12, written by `docs/wiring/scripts/build_lcos_node_pages.py`
from the live data; edit the sources, not this page. The list of nodes is in [index.md](index.md).

One section per head on this node, in the order the Signal Manager screens ask for them: signal and ports, aligned
turnout and OR aspect, the blocks that force Stop, then the aspects the head lights. A head is on the node that
drives its lamps: the node `wiring.csv` wires it to, else the node `docs/wiring/README.md` plans its mast on, else its
plant's turnout node. Each value names the file it comes from. A head not wired yet shows its planned ports from
`docs/wiring/README.md`, marked "plan"; values the old Legend's rules give are marked "rule"; values no source holds
print as `-`. Ports are the Signal Manager's numbers ((board - 1) x 8 + pin - 1); block checkboxes are local B-1 on
this node and remote 8 + B-1 on another.

## Node C12

3 masts, 4 heads: 0 wired, 4 planned. Order: by plant (switch), then mast, top head first.

### Mast 32R, single head

Head 32R (`IH:HART:C1:32R`), one-low, faces Track 29-31 into OS Switch 31 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 3 (UID 35, packed IH1235) | plan: README.md |
| Port A (Stop) | plan: 19 (C12-OU3-4) | plan: README.md |
| Port B (Approach) | plan: 20 (C12-OU3-5) | plan: README.md |
| Port C (Clear) | plan: 21 (C12-OU3-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 31 (Node: 12 Turnout: 3) | device master |
| Aligned | Main or Diverged | rule: one head, two routes: owner to pick |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 31 (Node: 12 Block: 7) -> Local 6 (rule: the OS and the block the route leaves into)
- BS Switch 23b (Node: 12 Block: 6) -> Local 5 (rule: the OS and the block the route leaves into)
- BS Switch 29 (Node: 12 Block: 5) -> Local 4 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 31 Main, into OS Switch 23b; Switch 31 Diverged, into OS Switch 29; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 31 Main, into OS Switch 23b; Switch 31 Diverged, into OS Switch 29; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 36RB.
Beyond the next plant, route not shown here: Mast 36RB.

### Mast 34L, head T

Head 34L Top (`IH:HART:C1:34L_Top`), two-searchlight, faces Track East Lead into OS Switch 33 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 0 (UID 32, packed IH1232) | plan: README.md |
| Port A (Stop) | plan: 8 (C12-OU2-1) | plan: README.md |
| Port B (Approach) | plan: 9 (C12-OU2-2) | plan: README.md |
| Port C (Clear) | plan: 10 (C12-OU2-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 33 (Node: 12 Turnout: 5) | device master |
| Aligned | Main | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 33 (Node: 12 Block: 8) -> Local 7 (rule: the OS and the block the route leaves into)
- BS Switch 31 (Node: 12 Block: 7) -> Local 6 (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 33 Main, into OS Switch 31; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 33 Main, into OS Switch 31; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 8LB, Mast 8LA, Mast 2L, Bumper EH-1, Bumper EH-2, Bumper EH-3.
Beyond the next plant, route not shown here: Mast 8LA, Mast 2L, Bumper EH-1, Bumper EH-2, Bumper EH-3.

### Mast 34L, head B

Head 34L Bottom (`IH:HART:C1:34L_Bottom`), two-searchlight, faces Track East Lead into OS Switch 33 (westbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 1 (UID 33, packed IH1233) | plan: README.md |
| Port A (Stop) | plan: 11 (C12-OU2-4) | plan: README.md |
| Port B (Approach) | plan: 12 (C12-OU2-5) | plan: README.md |
| Port C (Clear) | plan: 13 (C12-OU2-6) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 33 (Node: 12 Turnout: 5) | device master |
| Aligned | Diverged | rule: two-head top Main, bottom Diverged |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 33 (Node: 12 Block: 8) -> Local 7 (rule: the OS and the block the route leaves into)
- BS Main East (Node: 2 Block: 3) -> Remote 10 (Node 2) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Diverging Clear | green | C (Clear) | Switch 33 Diverged, into Track Main East, to Mast 8LB; destination showing a proceed aspect |
| Diverging Approach | yellow | B (Approach) | Switch 33 Diverged, into Track Main East, to Mast 8LB; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 8LB, Mast 8LA, Mast 2L, Bumper EH-1, Bumper EH-2, Bumper EH-3.
Beyond the next plant, route not shown here: Mast 8LA, Mast 2L, Bumper EH-1, Bumper EH-2, Bumper EH-3.

### Mast 34R, single head

Head 34R (`IH:HART:C1:34R`), one-searchlight, faces Track Main East into OS Switch 33 (eastbound).

**Screen 1: signal and ports**

| Field | Value | From |
|---|---|---|
| LCOS signal | plan: 2 (UID 34, packed IH1234) | plan: README.md |
| Port A (Stop) | plan: 16 (C12-OU3-1) | plan: README.md |
| Port B (Approach) | plan: 17 (C12-OU3-2) | plan: README.md |
| Port C (Clear) | plan: 18 (C12-OU3-3) | plan: README.md |

**Screen 2: aligned turnout and OR aspect**

| Field | Value | From |
|---|---|---|
| Turnout | Switch 33 (Node: 12 Turnout: 5) | device master |
| Aligned | Diverged | rule: the leg the head faces from |
| OR aspect | Stop | rule: Stop except the balloon intermediates |

**Screen 3: blocks that force Stop**

- BS Switch 33 (Node: 12 Block: 8) -> Local 7 (rule: the OS and the block the route leaves into)
- BS East Lead (Node: 1 Block: 7) -> Remote 14 (Node 1) (rule: the OS and the block the route leaves into)

**Aspects this head lights, and Stop**

| Aspect | This head | Port lit | JMRI: route and destination |
|---|---|---|---|
| Clear | green | C (Clear) | Switch 33 Diverged, into Track East Lead, to Mast 36RB; destination showing a proceed aspect |
| Approach | yellow | B (Approach) | Switch 33 Diverged, into Track East Lead, to Mast 36RB; destination showing Stop |
| Stop | red | A (Stop) | any watched block occupied, the route not set, or no destination clear |

JMRI destinations (discovered_sml.xml, enabled): Mast 36RB.
