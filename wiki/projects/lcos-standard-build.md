# LCOS standard as code

Status: paused (2026-12-05, by the owner; picked back up when the owner is ready)
Coordinator: hart-1e, since 2026-12-03 18:55
Goal: Builds the LCOS signal standard as code, so the website's mast sheets come from the same code that sets up the nodes. The rulings and overflow checks are done; next are the detector and mast-move change, then a layout deploy on the owner's go.

Builds the LCOS standard (ruling 15) and the per-node remote slots (ruling 16) as code, so the mast sheets on the website library page come from the code, not from a plan kept by hand. Opened 2026-12-03 when [LCOS mast sheets](../../archive/history/wiki/projects/lcos-mast-sheets.md) closed; the rulings below are the spec.

## Rulings

Rulings 1 to 14 are on the [archived page](../../archive/history/wiki/projects/lcos-mast-sheets.md#owner-rulings-2026-12-01); 15 to 17 and 19 are in full below. Where a later ruling amends an earlier one, the later one holds.

| # | Ruling | Date |
|---|--------|------|
| 1 | Signal numbers run without gaps, in board order; 6LB on C4 stays signal 0 | 2026-12-01 |
| 2 | Only 6LB is set up in a node's Signal Manager; every other head is a plan | 2026-12-01 |
| 3 | The mast sheets go on the website library page, one tab per mast | 2026-12-01 |
| 4 | A block checkbox sets Stop or Approach; a head can include more than one switch | 2026-12-01 |
| 5 | Two heads are two LCOS signals; a head lights for the routes where JMRI's aspect lights it | 2026-12-01 |
| 6 | Approach blocks are the next signal's blocks | 2026-12-01 |
| 7 | The page reads a stored snapshot (`sml_resolved.json`), refreshed by `make twin` | 2026-12-01 |
| 8 | A block applies to the whole head, never to one route | 2026-12-01 |
| 9 | How an LCOS head works: starts at Clear, checked turnouts and blocks restrict, most restrictive wins | 2026-12-01 |
| 10 | Approach comes only from the next signal's blocks, never its turnouts | 2026-12-01 |
| 11 | A head watches only up to where its routes split (amended by 13 and 15) | 2026-12-01 |
| 12 | Pin mapping: a head JMRI keeps red is pinned red; red-and-yellow heads put Clear on yellow | 2026-12-01 |
| 13 | Split heads still watch the next signals' blocks; unlit routes get a check; Approach on the bumper side | 2026-12-01 |
| 14 | Bumper routes past a split: check the switch, clear toward the mast, Approach toward the bumper | 2026-12-02 |
| 15 | The LCOS standard (below) | 2026-12-02, 03 |
| 16 | Remote blocks and turnouts by node, 8 slots each (below) | 2026-12-03 |
| 17 | Remote slot overflow: drop optional, then next-signal Approach; moves by OU board (below) | 2026-12-03 |
| 19 | Signals stay on a node of their switch's zone; whole switches move (below) | 2026-12-04 |

**Ruling 15: the LCOS standard (owner, 2026-12-02 and 03), replacing the "split on the first switch, change JMRI" direction of 2026-12-02.** JMRI stays stock: speeds cannot tune it (stock `DefaultSignalMastLogic` calls a route diverging when any turnout on it is thrown, whatever its speed), so LCOS follows its own standard and each sheet lists where the two differ. PR #1595 is closed by this ruling.

- **What a head says:** how to run until the next place the driver is told again (the next signal or the end of the track).
- **The picking switch picks the head:** the switch where the mast's routes first part between its heads; Normal (main) lights the top head, Reverse the bottom. A switch every route of the head needs, whose other leg is no route of the mast, is checked like it (lined, otherwise Stop). Past the picking switch, a switch that only picks a track says nothing new and is unchecked; blocks cover it (36RB: 37, 39; 8RA and 8RB B: 15).
- **Red:** the route is not lined through the interlocking, or its own blocks are occupied.
- **Yellow:** a change of line at a switch past the picking switch (34L T, Switch 23 Reverse toward 2L); into a yard or the Engine House (34L T, Switch 13 Reverse); a yard switch ahead set against the route, where a mast would show Stop (the prototype's Restricting; 8RA, Switch 13 Reverse); the first block ahead occupied.
- **Green:** none of these.
- **Blocks:** Stop on the blocks from the mast through the OS of the first unchecked switch; a one-route head stops on its whole route. Approach on the first block past them on each route. Every further block to the end of the route is listed as optional; the owner adds them later. Each acts on the whole head (ruling 8).
- **Three lamps** on every head that lights a route. 2L T gets its green on C4-OU2-7 (port 14); 40LA T keeps C11-OU2-1 to 3.
- **Form wording (owner, 2026-12-03):** the vendor form's MAIN is Normal (N), DIVERGENT is Reverse (R). Each head's sheet opens with an LCOS form panel in the form's order (signal and ports, aspect to port map, local and remote blocks 0 to 15, local and remote turnouts 0 to 15), every slot shown, to copy into the node's Signal Manager.
- **Sheet order of blocks:** Stop, then Approach; within each, local, remote, optional local, optional remote.
- **Main and upper (owner, 2026-12-03):** ruling 15 applies there too, split heads included: the picking switch picks the head as in staging. The owner sorts main and upper switches (track pick, change of line, yard or spur) from the sheets, not in advance (see the review table).

**Ruling 16: remote blocks by node (owner, 2026-12-03).** A node has 8 remote block slots (8 to 15), shared by every head on it: a remote block entered once serves all its heads, so the limit is per node, not per head. Each node takes the remote blocks closest to its signals that fit without a conflict (two blocks on one slot, or more than 8): required Stop first, then required Approach, then optional blocks, closest to the signal first, a block several heads share before one only one head needs. Slots are numbered in that order from 8, not 8 + the block's number on its own node (the old Legend rule, which collided). An optional block that does not fit is listed on the sheet as not entered. Remote turnouts follow the same rule: 8 slots per node, shared by its heads. Staging fits today: C13 8 (2 optional), C11 7, C12 6, C1 2.

**Ruling 17: remote slot overflow (owner, 2026-12-03, the advisor's picks).** Each node fills its remote slots in ruling 16's order. Past 8, the node drops optional blocks first, then next-signal Approach blocks, farthest first; an approved head's block is kept. A head that loses its next-signal Approach block shows yellow at most and keeps its three pins, so a later move restores green. A Stop block, an own-route Approach block or an approved head's block past 8 is an error, and only then is a move required. A move is counted in OU boards, not masts: masts that share a board move together, and a move stays within its zone (amended by ruling 19). Any other move stays printed as proposed, for the pin pass. On main and upper the device map takes remote-slot fit as a placement constraint; that part is not built yet and is the next lane.

**Ruling 19: signals stay in their switch's zone (owner, 2026-12-04: "The signals need to stay on a node in the same zone as the location of the turnouts"; the advisor's plan).** A mast's heads go on the node that drives its switch; an intermediate mast goes on the node of its control point's switches. When that node cannot hold all its masts, whole switches move, every mast of a switch together, to another node of the same zone (its area, on any level; amended below), never to another zone; each mast off its switch's node says why in notes. `jmri/layouts/hart/data/schematic/mast_nodes.csv` holds the placement, and `build_device_map.py` stops on a mast off its home's zone, a switch's masts on two nodes, or a mast off its home with empty notes. The BS 107 Loop 2 detector stays on its West node, C53 since the amendment (the ruling covers signals only). Ruling 17's moves count main and upper as one zone per area, and a proposed move never takes a node past 5 OU boards (`lcos_remote_slots.propose_moves`); a cap alone moves nothing.

**Ruling 19, amended (owner, 2026-12-04; R46).** The owner's words: "C41 and C11 could be combined. Also the next address would be C31 not C41"; "we have C32 with nothing being used and a C52. Rebalance C22, C42, C52 and utilize C32 or remove C52"; "same for c34 and c44, we have c24 and no C14", "Node 4 lives on the Peninsula, C14 should be associated with that zone"; "split c33 and c44 better, that's way too much on that node" (read as C33 and C43); "If you need another node in west, go ahead".
- **A zone is an area, on any level.** A device tries its own level's nodes of the area first, then the area's other level (`Nodes.zone`, `lcos_remote_slots.zones`). Staging's nodes stay as built.
- **Addresses** follow the Beagle Bay address doc (step-4-node-addresses): an octal radio route from the master 00, the last digit the level-1 hub and each digit before it a child 1 to 5. The digits do not set the area; a child should sit near its parent. `lcos_route_problems` fails on an address that is not a route or whose parent is not listed; a child in another area than its parent's is a warning only (`check_device_master.py`).
- **Stage 1, renames only (this change):** C41 is C31, C52 is C32, C54 is C14 (Peninsula), and the West node that was C14 is C53; C34, C44 and the unused upper C32 are dropped. Layout, slots and caps are as before: 11 main and upper nodes, 40 boards. C41 does not go into C11: C11 has one free remote block slot, and C41's masts 230LA and 230LB need four more Stop blocks there (the advisor's check).
- **Stage 2, whole switches:** `jmri/layouts/hart/data/schematic/switch_nodes.csv` puts a switch's turnout on a node of its zone, and its feedback, OS detectors and masts follow. Helix: C21 227, 229; C31 225, 241. North: C22 123, 223; C32 127, 131; C42 121, 125. Peninsula: C14 211; C24 217. West: C33 107, 109, 111, 117; C43 119 with A83 and A84; C23 203, 221; C53 201, 219. Every mast is on its switch's node. Result from the real build: 0 errors, 0 caps (5 before), 43 boards on 11 nodes (40 before), no head across two boards; C23, C32 and C33 are at 5 boards. Tried and dropped: CP 107 on two nodes (caps on BS Switch 123), 131 or 125 off C32 (caps on BS Switch 119a), 201 with 119 on C43 (5 slot errors), 201 on C33 (202R left unplaced), and the 0-cap 42-board split 203, 219, 221 on C23 (head 222LA across two boards).
- **Stage 3, a new West node (owner, 2026-12-05: "add a node if you need one"; R46):** hub 03's five children are all in use, so the new node is C133, child 1 of C33. It takes Switch 111 and 117 with masts 112L and 118L; C33 keeps 107 and 109, and C43 keeps 119. Result from the real build: 0 errors, 0 caps, 45 boards on 12 nodes, with C33, C133 and C43 at 3 boards each. Moving 107 instead caps four heads of 108LA and 108LB. The bridge packs a three-digit route the same way (node times 100 plus UID).
- **Staging: blocks that won't fit (decided 2026-12-05).** Staging masts stay where they are (24L is nowhere near C1, and 8LA is far from C3), and a full node leaves out its least needed block. C2 needs 9 remote blocks and leaves out BS Switch 35b, so only 24RA T is capped (not 24RA B and 24RB). C13 needs 9 and leaves out BS Switch 33, so only 8RB T is capped (not 8LA T, 8LA B and 8LB); 8RB T was reviewed, and capping it beats capping three heads. The choices are `left_out` in `docs/wiring/lcos-staging-plan.json`. `lcos_remote_slots` drops those blocks first and proposes no move for those nodes, and each mast sheet on C2 and C13 says at the bottom that the blocks won't fit. Staging caps: 5 before, 2 now.

Main and upper calls are the advisor's picks, adopted as rulings; the owner judges main and upper from the finished sheets (owner, 2026-12-03). The advisor's dark-track rule (proposed ruling 18) was dropped by the owner on 2026-12-03; the 14 detectors it planned on spare inputs stay planned as a follow-up generator change (below).

**Sheets route schematic (owner, 2026-12-04).** Each route ends in two columns beside it, LCOS first, then JMRI, both on every route whether they agree or not.

## Review table

Every switch call the code marks "proposed" on a main or upper sheet, for the owner to rule in one pass by letter. Filled when the code proposes the calls (step 4); empty until then.

| Letter | Mast and head | Switch | Proposed call | Sheet | Recommended |
|--------|---------------|--------|---------------|-------|-------------|

## Overflow results

Built in `lcos_remote_slots.py` under ruling 17; nothing in the field changed. Masts 67 and 68 moved in the plan from C11 OU4 to a new C1 OU5: C11 holds 7 and C1 holds 4, with no error. C13 keeps 8LA until the pin pass and caps 8LA T, 8LA B and 8LB; C2 drops BS Switch 35a and caps 24RA B and 24RB.

**Accepted caps (owner, 2026-12-03).** Next-signal caps (yellow at most) are accepted where no move or detector fixes them. Main and upper today, before the generator PR below: C14 202R T, 204RB T and 220R T (BS Switch 223); C23 222R T (BS Switch 217a), 204RA T (BS Switch 223) and 204RA B (BS Switch 127); C52 224LA and 224LB (BS Switch 221a). After that PR's detectors and mast moves, the advisor's simulation left five; the build left four: 124LA T and 124LB T (C52, BS Switch 127), 128LA T (C22, BS Switch 39), 128LB B (C42, BS Switch 39). 220R T on C14 is no longer capped. Ruling 19's moves clear those four and leave five, all on C43: 112L T, 112L B, 118L T and 118L B (BS Switch 123) and A84 (BS Switch 107). Main and upper take 40 OU boards (was 38): C43 gains OU2, C52 OU4, C54 one board, and C24 drops one.

## Steps

Process agreed with the owner, 2026-12-03 18:50:

1. **Advisor agent to main** in its own small PR (agents load from the main checkout): done, #1597 (named agents raised to 11).
2. **Fixtures.** The reviewed staging plan (`docs/wiring/lcos-staging-plan.json`, heads 2L, 8RA, 8RB, 34L, 36RB, 40LA) is the test fixture: the code must reproduce it. Approved main and upper sheets become fixtures the same way.
3. **The standard as code, staging first.** A new module `tools/wiring/lcos_standard.py` (`lcos_head_rules.py` is near its 800-line limit): per head, the picking switch, the switches that only pick a track (unchecked), change of line and yard calls (yellow), Stop blocks through the first unchecked switch's OS, Approach on the next block of each route, the rest optional. Then `lcos_remote_slots.py` (ruling 16): per node, fill slots 8 to 15 in the ruling's order. Tests first against the staging plan. Then the sheets read the module, and the `PREVIEW ONLY` loader and `lcos-sheets-original.json` go (the page work is on branch `agent/claude/lcos-standard-plan`).
   Built in #1599: `lcos_standard.py` and `lcos_remote_slots.py`, tested against the 11 staging heads. The sheets read them through `lcos_sheets_data.py` (called from `lcos_head_rules.view()`): form panel, block order, optional blocks not entered, yellow-at-most caps and proposed calls on the page; the `PREVIEW ONLY` loader and `lcos-sheets-original.json` are not carried over, and the old branch's JMRI-proposed columns went with them (ruling 15 keeps JMRI stock).
4. **Main and upper, proposed.** The code takes the picking switch and route order from the schematic and proposes a call for each switch past it (a spur to a bumper: yard; two routes that rejoin: track pick; a route between levels: change of line); each sheet marks those calls "proposed", and the review table above lists them. The owner rules by letter, then reviews the main and upper sheets on the page.
5. **Switch 1, 33, 227 and 229 swap** in its own branch after step 3, with its twin run (below).

Small PRs in that order: code and tests, sheets, then the swap branch. One heavy job at a time; Opus for the logic module, Sonnet for page work, Fable (the `advisor` agent) only for a narrow question.

**Advisor proposal for main and upper (2026-12-03, not ruled;** prototype in `.claude/progress/lcos-advisor/` in the main checkout, not in git): one tree walk per mast; the picking switch picks the head; a later switch is classed by its legs (both to bumpers: track pick; one to bumpers: yard, clear toward the mast, else Approach; both to masts: change of line only through both halves of a crossover, else track pick); a switch every route crosses one way is checked, else Stop at an interlocking, Approach at a yard. It reproduces the 11 reviewed staging heads. Its four recommendations go on the sheets as proposed: light the ten top heads JMRI never lights by the picking switch; check Switch 203 (Normal clear, else Approach) on 222LB T and 222R B; heads whose routes all end in undetected spurs get two lamps; move heads to their plant's node where C23 (11), C52 (10) and C14 (9) pass 8 remote blocks.

## Open

- Remote slot overflow: ruled (ruling 17). Main and upper placement is checked, not re-placed: `make panels`' device-master guard (`tools/schematic/device_map_slots.py`) prints a warning for each node past 8 required remote blocks, with its proposed OU board moves, and for each required block with no node in the devices master, as not counted. It warns, not fails, while 11 required blocks and hand-thrown Switch 207 have no node (BS 203-207, BS 207-211, BS Switch 207, BS Switch 113, BS Switch 115, BS Switch 129, and the spurs 115, 119, 121, 129 1 and 129 2, all with no detector planned), so the counts are low. No node is over 8. Next: give those blocks nodes or rule them out of the standard, then make the warning an error.
- **Generator PR: the 14 detectors and the four mast moves.** `jmri/layouts/hart/data/schematic/mast_nodes.csv` lists every main and upper mast's node by mast ID (`hartlib.hand_lists.read_mast_nodes`); `Nodes.place_mast` tries only that node (one board, new board, span). A mast marked `12V` (132RB on C42, 120RA on C33) takes the lowest free run on its node's 12V turnout board, with dropping resistors (its head rows' notes say so), and `check_boards` allows a head on a 12V board only for those masts; `MAX_OU` stays 5. The 14 detectors are `wiring.csv` rows with status `planned` (BS 107 Loop 2 on C14 input 1, not C43); a pinned planned detector wins in every no-detector branch of `device_map_plant.py`, and a detector may sit on the other level's node of its zone (`railroad_invariants`). Placement: 132RB C42 T OU2-3,4,5, B OU2-6,7,8; 120RA C33 T OU2-3,4,5, B OU2-6,7,8; 204RB on C23 OU5 and 202R on C14 OU1 (ruling 19); the other heads on C23, C52 and C14 re-packed, and C33's other heads keep their pins with new signal numbers. The staging masts are unchanged.

Carried over from LCOS mast sheets:

- **Switch 1, 33, 227 and 229 swap (owner, 2026-12-03: yes, if the twin bears it out).** Making the main leg Normal on Switches 1 and 33 changes only 2L and 34L in JMRI. One branch: the LCOS command and feedback, the drawing legs in the schematic data, `make panels`, a new discovery and twin run, the switch facts and CATS labels. The owner changes the field wiring only after the twin run matches what the sheets expect. Switches 17 and 29 do not swap: they are the top of a yard ladder, though their signalled routes run Reverse. Switches 227 and 229 swap as a pair (the advisor's proposal, the owner's working guess; confirmed from the 226RA and 226RB sheets after the twin run): the peninsula loop is the counted upper main (`schematic/main_lines.csv`), its Reverse legs carry high Masts 228RB and 230LB toward B92 and B93, its Normal legs dwarf Masts 228RA and 230LA into the yard, whose ladder starts at Switch 231. After the swap, 226RA and 226RB show green on the top head toward B92 or B93, yellow into the yard.
- **Pins: optimize in a later pin pass (owner, 2026-12-03).** 2L T's green on C4-OU2-7 and the other plan pins are placeholders.
- **No-route heads on main and upper** are pinned red under ruling 12 when their control points are wired (108LB T, 110L T, 112L T, 118L T, 124LB T, 202R T, 204RB T, 220R T, 228RB T, 230LB T); the advisor proposes lighting them by the picking switch (above).
- **Layout deploy (Pi and Windows), on the owner's go only:** ships 2R, 6R, the new device addresses in `tables.xml` and both CATS desks. Before it, `make ops-pull` and `tables-pull`; after it, the owner sets 6LB's LCOS setup in the field from its sheet (its next signal becomes 2R).
- **Three PLAUSIBLE findings from #1583's review,** none reachable on today's data: a mast with no control point under the relaxed zone invariant, span mode over 3 or more boards, and the device map's and the sheets' digicon sets drifting apart.
- **At this project's close:** the rulings move to `docs/wiring/README.md`, and the `lcos-signals` folder skill (`tools/wiring/.claude/skills/lcos-signals/`) moves its links with them.
- **Field wiring:** the v86 workbook and node pages are a plan; nothing in the field changed.
