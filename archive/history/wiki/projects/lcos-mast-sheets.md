# LCOS mast sheets

Status: done (2026-12-03)

Closed 2026-12-03: the build of the standard as code, the open items and the rulings index continue on [LCOS standard as code](../../../../wiki/projects/lcos-standard-build.md).

One sheet per mast that sets the field LCOS Signal Manager to match the JMRI signal mast logic, and LCOS signal numbers with no gaps.

## Owner rulings (2026-12-01)

1. **Signal numbers run without gaps, in board order.** Each node's heads are numbered 0, 1, 2 ... in board-pin order; 6LB on C4 stays signal 0 (UID 32, `IH432`), the one head set up in the field. The packed ID is the UID (node x 100 + 32 + signal), so both move together. Source: the head tables in [`docs/wiring/README.md`](../../../../docs/wiring/README.md); the node pages and the v86 workbook are rebuilt from them.
2. **Only 6LB is set up in a node's Signal Manager.** Every other head is a plan, so the renumbering changes documents only.
3. **The mast sheets go on the website library page.** One tab per mast, drawn as it stands (single or two heads, high or dwarf). Under the drawing: three columns (signal and ports, blocks, turnout), then the LCOS matrix beside the JMRI logic: aspects across the top, conditions below; N/R for a turnout, X/- for a block. This replaces the Markdown format of the data review's ruling 25. Mockup of Mast 2L: shown to the owner 2026-12-01 (private page).
4. **LCOS facts (owner):** a block checkbox sets Stop or Approach on a head, not only Stop; a head can include more than one switch.

5. **Two heads are two LCOS signals (owner, 2026-12-01).** LCOS has no two-head rule: each head is its own signal with its own turnouts and blocks. Follow JMRI as closely as LCOS logic allows, so the field signals make sense on their own. A head lights for the routes where JMRI's aspect lights it (Clear and Approach the top head, the Diverging aspects the bottom head; Mast 2L toward W-2 is Diverging Approach in the twin of 2026-11-29).
6. **Approach blocks are the next signal's blocks** (owner, 2026-12-01).
7. **The page reads a stored snapshot, not a rebuild (owner, 2026-12-01).** The JMRI side comes from the signal twin's dump (`sml_dump.json`, every pair's blocks, sensors and turnout states as JMRI resolved them) and its clear-case aspects (`scenarios.json`), stored in the repo and refreshed only by `make twin` after a signal change. Staging first; the snapshot holds every level, so main and upper follow without new work.

8. **A block applies to the whole head, never to one route (owner, 2026-12-01).** That is why a two-head mast splits its routes between its heads: each head carries the routes JMRI lights it for, and its blocks are the union of those routes' blocks. Where JMRI watches a block on only some of a head's routes, the sheet lists it as a difference.

9. **How an LCOS head works (owner, 2026-12-01).** "There's a check box for all the turnouts to pick, then for each one you select if it's clear when main or diverging, else it's approach or stop. Signals start out green and the permissions are applied. Stop overrides approach." A head starts at Clear; each checked turnout has one clear position and an aspect when it is not there (Stop by default); each checked block sets Approach or Stop when occupied; the most restrictive wins, with no OR between routes. So a head checks a turnout only when every route it keeps needs it in one position. When the routes JMRI lights a head for need its own plant switch both ways, it keeps those that agree with the position most of them need (on a tie Main for a top or single head, Diverged for a bottom head), and each dropped route is a difference: Mast 2L B keeps 8RA and 8RB (Switch 1 R) and drops W-2. `tools/wiring/lcos_head_rules.py` computes each route's LCOS outcome from these settings beside JMRI's. From the vendor's pages (beaglebay.com/duinogear/docs/signal-manager/ and /multiple-signals-example/): a turnout's off-position aspect can be Approach, once used for the turnouts the next signal needs on every one of its routes, which ruling 10 drops; a signal reads only blocks and turnouts, never another signal. "Motion only" (safe alignment ANY) waits until the owner confirms the turnouts report motion (`USE_MOTION_ONLY`); until then a turnout a head's routes need either way stays unchecked and is listed as a difference.
10. **Approach comes only from the next signal's blocks (owner, 2026-12-01).** A head no longer checks the next signal's turnouts (the "Approach when off" turnouts added after the vendor docs): a check acts on every route of the head (ruling 8), so Switch 7 reversed would give 2L B Approach while it is lined toward 8RB, and they confused the sheet. Where JMRI drops to Approach because the next signal's route is not set, the sheet lists it as a difference (`approach_occupancy_only`). Each turnout on the sheet carries its reason: "own route" (checked, Stop when off its clear position) or a reason it is not checked (ruling 11 for a split); a route JMRI lights a head for but LCOS drops (2L B toward W-2) is marked in the JMRI matrix "LCOS can't give this head this route".
11. **A head watches only up to where its routes split (owner, 2026-12-01, corrected the same day).** "Mast 2L needs to take switch 5 into account when switch 1 is thrown. We can't have both routes of block detection; the block detection doesn't know which route we're set." Correction: "If Brick Plane or Switch 5 is occupied then 2L head B needs to be at stop, not approach. If Switch 5 is normal it should be clear, but if it's thrown it should be diverging signal." When a head's kept routes need a later switch both ways, its Stop blocks are those all its kept routes share up to and including that switch's OS block; nothing past it is watched and it has no Approach block; it checks the split switch, clear Normal, Approach when not (tagged "split: Normal clear, Reverse Approach"). 2L B: Switch 1 R (Stop when off), Switch 5 N (Approach when off); Stop BS Switch 1, BS Brick-Plane, BS Switch 5. A head whose routes do not split keeps ruling 6. The sheet lists what JMRI watches past the split, and the next signal, as a difference (`split`). The LCOS matrix gives each Stop or Approach condition its own column, no "any other case"; the JMRI one spells out its Stop cases.

**Ruling 13: split heads (owner, 2026-12-01), amending ruling 11.** From the staging search of better setting combinations:

- **A split head still watches the next signals' blocks.** Its kept routes' next signals' blocks (those the next signal watches on every one of its own pairs, ruling 6) are Approach, as on a head with no split; Stop on its own blocks still stops at the split. The cost: Approach when another kept route's next block is occupied (`approach_every_route`).
- **A route of the mast the head does not light, past the split,** gets a check on the first switch where it leaves the head's kept routes: clear where the kept routes go, Stop when set toward it. 34L B: Switch 13 clear Reverse, Stop when Normal, so it stays red toward 8LA; it also stops 34L B toward 2L while Switch 13 is Normal (`unlit_route_check`).
- **The split switch's Approach side is the bumper side:** clear Normal, unless every kept route on the Normal side ends at a bumper and one on the Reverse side does not; then clear Reverse. 34L B: Switch 23 clear Reverse, Approach on Normal, so the bumper routes show yellow, as in JMRI. 2L B keeps Switch 5 Normal (ruling 11).
- Not taken: Stop on the kept routes' own blocks past the split (the search's proposal 4), and the search's "check the split switch only where its branch has later switches the head leaves unchecked", which would uncheck Switch 5 on 2L B against ruling 11. 2L B gets no mast-specific settings: its route toward 6R comes back with Masts 2R and 6R, and the same rules apply.

**Ruling 14: bumper routes past a split (owner, 2026-12-02), amending ruling 13.** On the clear side of a split, where a kept route to a bumper leaves the kept routes to a mast, the head checks that switch: clear toward the mast, Approach toward the bumper. The routes then show Approach as JMRI does (120RA B, 120RB B, 222LB B, 222R B, 226RB B). Where the check lands on a switch another kept route does not cross, that route shows Approach while the switch is set toward the bumper (222R B toward Mast 212LA with Switch 207 Reverse), listed as a difference (`bumper_side_check`). `tools/wiring/lcos_bumper_side.py` finds the switch from the route data: the first switch on each clear-side bumper route where it leaves every clear-side route to a mast (tagged "bumper side: Normal clear, Reverse Approach"). The difference lists only a route whose LCOS aspect the check changes; one already at Approach (a route on the other side of the split, or a bumper route) is not listed.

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

**Ruling 16: remote blocks by node (owner, 2026-12-03).** A node has 8 remote block slots (8 to 15), shared by every head on it: a remote block entered once serves all its heads, so the limit is per node, not per head. Each node takes the remote blocks closest to its signals that fit without a conflict (two blocks on one slot, or more than 8): required Stop first, then required Approach, then optional blocks, closest to the signal first, a block several heads share before one only one head needs. Slots are numbered in that order from 8, not 8 + the block's number on its own node (the old Legend rule, which collided). An optional block that does not fit is listed on the sheet as not entered. Remote turnouts follow the same rule: 8 slots per node, shared by its heads (owner, 2026-12-03). Staging fits today: C13 8 (3 optional), C11 7, C12 6, C1 2.

The staging heads reviewed with the owner (2L, 8RA, 8RB, 34L, 36RB, 40LA) are stored as a plan in [`docs/wiring/lcos-staging-plan.json`](../../../../docs/wiring/lcos-staging-plan.json) (each head's node, ports and Signal Manager settings), not yet built by `tools/wiring/lcos_head_rules.py`: the sheets show the plan only in a local preview until the standard is code (its own module, with the per-switch calls: track pick, change of line, yard). Nothing is wired or set in a node.

Each head in `www/data/lcos-sheets.json` carries `compare` (cases, matching JMRI, less restrictive, more cautious) and each node a total; the page shows both. With ruling 13, staging matches JMRI in 118 of 128 cases (107 before), none less restrictive (10 before); every level 455 of 506 (414), 19 less restrictive (57), all on main and upper: bumper routes on the clear side of a split, beside a route to a mast on that side (120RA B, 120RB B, 222LB B, 222R B, 226RB B): green where JMRI shows yellow. With ruling 14, on the snapshot of 2026-12-02 03:01 (2R and 6R restored): staging 125 of 134, none less restrictive, 9 more cautious (unchanged); every level 481 of 512 (462 before), none less restrictive (19 before), 31 more cautious (unchanged).

Masts 2R and 6R are restored (owner, 2026-12-01, ADR-024 amendment): 2L B's diverging route now ends at 6R, so its head no longer has to watch both legs past Switch 5; the 2L, 6LA and 6LB sheets come from the twin run of 2026-12-01 23:07. Until the pin cleanup places their staging heads on C4 (2R S, 6R T, 6R B), the sheet check lets them have no node (owner, 2026-12-01: a temporary exemption, `NOT_ON_A_BOARD_YET` in `tools/wiring/lcos_head_rules.py`).

## Signal setup findings (2026-12-01)

These drive the wiring finalisation ([`docs/wiring/README.md`](../../../../docs/wiring/README.md#finalize-wiring-what-is-left)) and the upper-level naming that follows it.

**Lamps each head can show** (from the live sheets data, `www/data/lcos-sheets.json`; JMRI = the twin's aspects, LCOS = the head's settings under rulings 9 to 11):

| Head | JMRI | LCOS as planned | Why |
|---|---|---|---|
| 40LA T | red only | red only | both 40LA routes are Diverging, so only the bottom head lights |
| 2L T | red, yellow | red, green | its one route ends at Bumper W-1, a permanent Stop in JMRI, so JMRI never gives it Clear |
| every other staging head | red, yellow, green | red, yellow, green | |

Main and upper (a wiring draft): 15 of 76 heads miss a colour in JMRI, 10 red only (the other no-route heads) and 5 red and yellow only (likely bumper routes).

**Decisions:**

- **40LA becomes a single-head mast (owner, 2026-12-01; superseded by ruling 12: 40LA T is pinned red).** Its top head never lights. This is a JMRI change (`masts.csv` mast type, `tables.xml`, panels, CATS desk, discovered SML, then `make twin`, `make sml-snapshot` and a layout deploy), and the mast then shows Clear and Approach where it showed Diverging Clear and Diverging Approach (a single searchlight has no Diverging aspects). Its freed pins and signal number on C11 are renumbered by the board-order rule (ruling 1). The panel and desk change is approved by the owner before deploy.
- **38LA and 38LB need nothing:** single heads with one route each. 36RA and 36RB light both heads.

**Ways to make an LCOS head show fewer colours** (vendor: [signal-manager](https://beaglebay.com/duinogear/docs/signal-manager/), [multiple-signals-example](https://beaglebay.com/duinogear/docs/multiple-signals-example/)):

- Six signal types: STOP/OFF, STOP/CLEAR, APPROACH/OFF, STOP/APPROACH/OFF, APPROACH/CLEAR, STOP/APPROACH/CLEAR. A signal shows its CLEAR or OFF aspect when no Stop or Approach condition holds, so STOP/APPROACH/OFF goes dark, not yellow, on a clear route.
- Ports can be combined per aspect (up to 3 ports, defaults A Stop, B Approach, C Clear). Untested here: an aspect mapped to another port, e.g. Clear lighting port B (yellow), or every aspect lighting port A (always red).
- A lamp that never changes can be hard-wired to its supply through its resistor, with no LCOS pin.
- **2L T proposal:** STOP/APPROACH/CLEAR with Clear mapped to port B, so it shows yellow when clear and red otherwise, as JMRI does; wire red and yellow only. Or STOP/APPROACH/OFF if its OFF aspect can drive port B. Decided by the bench test.

**Bench test (owner, on C4 where 6LB is set up; a spare signal number):**

1. STOP/APPROACH/OFF, nothing occupied: dark or yellow? Can OFF be set to drive port B?
2. STOP/APPROACH/CLEAR with Clear mapped to port B: yellow when clear, red when a checked block is occupied?
3. Every aspect mapped to port A: always red, whatever the blocks and turnouts do?
4. Motion only (ruling 9, off until confirmed): with a checked turnout set Motion only, does the signal change while the turnout throws?

The results decide 2L T, the red-only and red-yellow heads on main and upper, and whether Motion only is switched on (`USE_MOTION_ONLY` in `tools/wiring/lcos_head_rules.py`).

**Bench results (owner, 2026-12-01):**

- Motion only does nothing with HART's turnouts (it is for servo turnouts), so it stays off (`USE_MOTION_ONLY = False`); a switch a head's routes need both ways keeps the split rule (ruling 11).
- An aspect can drive another aspect's pin: Clear assigned to the Stop pin worked, on a 2-aspect STOP/CLEAR and on a 3-aspect STOP/APPROACH/CLEAR signal.
- Proposed from that: a head JMRI keeps red is a STOP/CLEAR signal with Clear on the red pin (always red, one lamp wired), which makes the 40LA single-head change unnecessary; a head JMRI shows only red or yellow (2L T) is a STOP/CLEAR signal with Clear on the yellow pin (two lamps); every other head stays STOP/APPROACH/CLEAR on three pins. Awaiting the owner's yes; Clear on the yellow pin to be checked when 2L T is wired.

**Pin mapping decisions (owner, 2026-12-01), ruling 12:**

- A head JMRI only ever shows red or yellow (2L T) is a 3-aspect STOP/APPROACH/CLEAR signal with Clear on the yellow pin, so it still takes JMRI's Approach command (JMRI drives the heads) and shows yellow for Approach and Clear; red and yellow wired, no green.
- A head JMRI keeps red is a STOP/CLEAR signal with Clear on the red pin: always red, red wired only. 40LA T: pinned red as the prototype would sign it (a fixed red top head over a working bottom head keeps the diverging-speed reading of a signal whose routes are all diverging), instead of the single-head change, confirmed by the owner.
- The same rule applies to the main and upper heads when they are wired.
- Each head keeps its 3 planned pins; the unused ones stay free (owner: keep them reserved, with a report).
- The sheets show it: per head its type, each port's lamp and aspects, the lamps to wire and its free pins (`signal` in `www/data/lcos-sheets.json`, `Setup` in `tools/wiring/lcos_head_rules.py`); the LCOS outcome lights the mapped lamp. Main and upper heads take their pins from the device map when the README plan has none.

**Pins freed by ruling 12** (staging from the README head tables; main and upper from the device map draft, which moves when those control points are frozen):

| Node | Head | JMRI lamps | Setup | Pins freed |
|---|---|---|---|---|
| C4 | 2L T | red, yellow | 3-aspect, Clear on yellow | OU3-3 |
| C11 | 40LA T | red | pinned red | OU2-2, OU2-3 |
| C14 | 220R T | red | pinned red | OU1-2, OU1-3 |
| C21 | 226RA T, 226RB T | red, yellow | Clear on yellow | OU2-3, OU3-3 |
| C23 | 202R T, 204RB T | red | pinned red | OU2-2, OU2-3, OU4-2, OU4-3 |
| C33 | 108LB T | red | pinned red | OU4-2, OU4-3 |
| C41 | 228RB T, 230LB T | red | pinned red | OU1-2, OU1-3, OU3-2, OU3-3 |
| C42 | 124LB T; 124LA B | red; red, yellow | pinned red; Clear on yellow | OU4-2, OU4-3; OU3-6 |
| C43 | 110L T, 112L T, 118L T | red | pinned red | OU1-2, OU1-3, OU2-2, OU2-3, OU3-2, OU3-3 |
| C52 | 126RB T | red, yellow | Clear on yellow | OU2-3 |
| (none) | 120RB T | red, yellow | Clear on yellow | not placed yet |

27 pins in all, in ones and twos. A head is best on 3 consecutive pins of one board, so they hold no new head as they stand; they could save a board only if a node's heads are re-planned, which matters for the heads still waiting for room.

### Boards a reshuffle could save

Board rule (owner, 2026-12-01): a mast's heads go on one OU board where they fit, for easier wiring, and may span OU boards of the same node when they must, never two nodes (README, Digicon heads and OU boards).

A proposal, not a plan: ruling 12 keeps each head's 3 pins reserved for now, and a reshuffle is the owner's choice. Counted per node on the 5V head boards only, with each head on its ruling-12 pins (pinned red 1, Clear on yellow 2, others 3), the calibration relay on pin 8 of a detector node's first 5V board, C2's relay on OU2-8, the 12V motor boards untouched and 6LB unmoved. **One board** keeps every mast on one board (preferred); **spanning** lets a head or mast span OU boards of its node. Staging from the README head tables; main and upper from the device map draft (`devices_generated.csv`), which moves when those control points are frozen.

| Node | 5V boards today | One board | Spanning | Board removed, or what it would hold instead |
|---|---|---|---|---|
| C4 | 3 | 3 | 3 | none: 17 head pins and the calibration pin need 18, over two boards' 16 (6LB stays on OU2-1 to OU2-3) |
| C11 | 3 | 3 | 3 | none: 16 head pins and the calibration pin need 17 |
| C1, C2, C12, C13 | 3, 2, 2, 3 | same | same | none: no pins freed |
| C14 | 4 | 3 | 3 | OU4: 222LA moves to OU1-5 to OU1-7 beside 220R (220R B on OU1-2 to OU1-4) |
| C23 | 3 | 2 | 2 | OU4: 204RA on OU2-1 to OU2-6 beside the calibration pin, 202R and 204RB together on OU3 (4 pins each) |
| C41 | 4 | 3 | 3 | OU4: B92 beside 228RB on OU1-5 to OU1-7, B93 beside 230LB on OU3-5 to OU3-7, 230LA on OU2 |
| C43 | 4 | 3 | 3 | OU4: 110L and 112L share OU1, 118L on OU2, 120RA on OU3; or keep OU4 and place CP 107's waiting heads instead: 120RB (5 pins) on OU4 with A84, A83 beside 118L on OU2 |
| C52 | 4 | 4 | 3 | spanning only (23 pins, and no two of its masts fit one board): OU4 goes; or keep it and place 132RA or 132RB (6 pins) in its 9 free pins |
| C21 | 3 | 3 | 3 | none (17 pins); OU3-6 to OU3-8 beside 226RB could hold 242L, a helix head with no room yet |
| C42 | 2 | 2 | 2 | none (10 pins); spanning, its 6 free pins (OU3-6, OU3-7, OU4-5 to OU4-8) could hold 132RA or 132RB |
| C22, C24, C33, C54 | 2, 3, 2, 3 | same | same | none: too few pins freed to empty a board |

**Totals.** One board: 0 on staging, 4 on main and upper (C14, C23, C41, C43), 4 in all. Spanning: 0 on staging, 5 on main and upper (C52 added), 5 in all. No staging node is saved either way: C4 is 2 pins over two boards and C11 1 pin over, and 6LB, the one wired head, does not move.

**Heads with no room.** On the draft, 9 heads still have none (120RB T+B, A83, A84, 132RA T+B, 132RB T+B, 242L; the README's list of 14 predates the mainline-only turnout rule, which placed 222LB, 230LB, B92 and B93). One board: the reshuffle could place 5 of them (CP 107's four on C43, 242L on C21) and still save 3 boards (C14, C23, C41); CP 127's 132RA and 132RB find no room. Spanning: all 9 could be placed (132RA on C42 across OU3 and OU4, 132RB on C52 keeping its OU4) and 3 boards still saved (C14, C23, C41).

## Handover (2026-12-01, hart-b6 to hart-da)

Rulings 1 to 13 above are the spec; the lanes are on the status portal (project lcos-mast-sheets). Owner decisions not yet in a ruling, all 2026-12-01:

- **Restore Masts 2R and 6R:** Track Brick-Plane is a signalled block again, and a train may stretch through it (reverses 2026-11-29). 6R at Switch 5, two heads (East Ext toward 8RB, Scale toward 8RA); 2R at Switch 1, one head, toward Main West.
- **Clear the pins this round:** each head gets only the pins it lights (1 pinned red, 2 red and yellow, else 3); replaces ruling 12's 3 reserved pins.
- **Place every head in its own zone,** adding OU boards where a zone needs them and dropping only boards left empty. Main and upper nodes are not segregated: a head may go on any node in its zone to balance pins before a board is added. Record both in `docs/wiring/README.md` beside the board rule.
- **Proposal 4** (Stop on a route's own blocks past a split) is not accepted.
- **Zones for the 9 heads with no room (2026-12-02):** 120RB, A83 and A84 (CP 107) go in level 2 West (C43); 132RA and 132RB in level 2 North (C42, and a new OU5 on C52); 242L in level 3 Helix (C21), as the board-count projection placed them.
- **A head's pin count comes from the SML snapshot (2026-12-02):** the device map reads each head's lamps from `sml_resolved.json`, so after a mast change the twin and `make sml-snapshot` run before the device map. Chosen over a lamp column in the source data.

Lanes (status portal ids):

1. 2-L1, running: `schematic-builder` restores 2R and 6R on `agent/claude/brick-plane-2r-6r` (source data, panels, SML discovery, `tables.xml`, CATS desk, ADR-024 amendment, remote `check.sh`, `/code-review high`); stops at a PR. The owner approves the panel and the desk (panel-approval skill) before the merge.
2. 2-L5: #1568 (ruling 13) queued in `make land`, ticket 194.
3. 2-L2, after 2-L1 merges: the C4 board plan (6R on a new OU5, 2R on OU3-3/7/8), the pin cleanup on every staging node (signals renumbered in board order, 6LB stays signal 0) and in the main and upper device map (`tools/schematic/build_device_map.py`), every head placed in its zone, the v86 workbook, and a per-node board count before and after for the owner.
4. 2-L3: `make twin`, then `make sml-snapshot RUN=<run>`; the sheets rebuild (2L B now reaches 6R; 6LA and 6LB reach 2R).
5. 2-L4: landers review each PR, merges by `make land`, the website deploy, and the layout deploy (Pi and Windows) only on the owner's go, after `make ops-pull` / `tables-pull` as the deploy skill says. 6LB's LCOS setup changes in the field (its next signal becomes 2R): the owner sets it from its sheet.

Open: none. The 19 less-restrictive cases on main and upper (bumper routes beside a route to a mast on 120RA B, 120RB B, 222LB B, 222R B, 226RB B) are covered by ruling 14. Staging has none.

## Handover (2026-12-02, hart-da to hart-64)

Lanes 2-L1 to 2-L3 are merged: Masts 2R and 6R restored (#1575, owner approved the panel and both desks), the pin cleanup on staging (#1576) and main and upper (#1583, 34 to 32 5V boards, all 9 heads placed), the SML snapshot after the twin run of 2026-12-02 03:01 (#1585, 168 pairs, 0 failed). The website is deployed (sheets in dark mode, 2R and 6R live). The merge queue is empty and no PR of this project is open.

Left:

1. **Layout deploy (Pi and Windows), on the owner's go only.** It ships 2R, 6R, the new device addresses in `tables.xml` and both CATS desks. Before it, `make ops-pull` and `tables-pull` as the deploy skill says; after it, the owner sets 6LB's LCOS setup in the field from its sheet (its next signal becomes 2R).
2. **Portal stamp audit:** the website build step reads `masts.csv` and `sml_resolved.json` through `lcos_head_rules` without declaring them; warn-only now, it fails a `CHECK_AUDIT` or the weekly full run. Add both to the portal step's `quiet_inputs` in `tools/pipeline/checks.toml` (shared file) and to `PORTAL_PAGES` in `test_manifest_scans`.
3. **19 less-restrictive cases** on main and upper (bumper routes on the clear side of a split: 120RA B, 120RB B, 222LB B, 222R B, 226RB B) are covered by ruling 14 (0 left); the owner has a page of every case that differs (31 of 512 after ruling 14).
4. **Three PLAUSIBLE findings from #1583's review,** none reachable on today's data: a mast with no control point under the relaxed zone invariant, span mode over 3 or more boards, and the device map's and the sheets' digicon sets drifting apart.
5. **At project close:** the rulings move to `docs/wiring/README.md`, and the `lcos-signals` folder skill (`tools/wiring/.claude/skills/lcos-signals/`) moves its links with them.
6. **Field wiring:** the v86 workbook and node pages are a plan; nothing in the field changed.

Process notes from this round: both build lanes hit the 80-turn limit even in two stages. Split placement code and the regeneration (`make panels`, goldens, workbook) into separate lanes, each with a lander after.

## Handover (2026-12-02, hart-64 to hart-1e)

The hand-off file is `.claude/progress/lcos-mast-sheets-handoff.md` (main checkout, not in git). Ruling 15 is the owner's standard; the sheets carry it as a plan. Next, before wiring: the owner changes the mast sheet (a per-head panel in the vendor Signal Manager form's order, to copy from), then the standard becomes code.

## Session notes (2026-12-03, hart-1e)

Branch `agent/claude/lcos-standard-plan`, pushed, not merged: the owner is still changing the mast sheet. Done this round, on the page:

- **LCOS form panel**, one per head, in the vendor Signal Manager's order and showing only what gets ticked: signal type and ports (Port, LCOS port, Aspect, Pin), turnouts to tick (#, Clear if aligned, Or set aspect, Turnout with its address beside it and the reason under it), blocks to tick (#, Aspect, Block, Detector). One table, equal columns that never wrap; the last grows only as its text needs. MAIN = Normal (N), DIVERGENT = Reverse (R).
- The mast drawing sits at the top of each sheet; its three tables are gone. A lamp is clickable and switches to its head's tab.
- LCOS matrices: a block gives only Stop or Approach, so no block marks under the Clear columns.
- 34L T checks no blocks past Switch 13. `docs/wiring/lcos-staging-plan.json` holds the staging heads' plan (2L T's green on C4-OU2-7, a placeholder pin).

Before merge: drop the `PREVIEW ONLY` loader and `www/data/lcos-sheets-original.json`; the 2L swap mockup (top head toward 6R, bottom toward W-1/W-2) is preview data only, not in the plan file.

## Next session (owner, 2026-12-03 18:50)

Process for the build, agreed with the owner:

0. Start with the bookkeeping (owner, 2026-12-03): close this project (Status: done, its open items carried over, page archived with the old rulings) and open a new project page for the build of the LCOS standard as code, with its own line on the dashboard (`dashboard` skill). The rulings index and the review table live on the new page.
1. Merge the `advisor` agent and `/advisor` skill to main first, in their own small PR (agents load from the main checkout).
2. The reviewed staging plan (`docs/wiring/lcos-staging-plan.json`) is the test fixture: the code must reproduce it. Approved main and upper sheets become fixtures the same way.
3. The page gets one review table of every "proposed" call (call, sheet link, recommended answer), for the owner to rule in one pass by letter.
4. Small PRs: start the code on a new branch from this one (or merge this one first); order code and tests, sheets, then the swap branch (1, 33, 227, 229) and its twin. One heavy job at a time; Opus for the logic module, Sonnet for page work, Fable only for a narrow question.
5. Clean up this page: archive rulings 1 to 14 and the old handovers to `wiki/projects/archive/` (or the planned `docs/wiring/README.md` move), and keep an index of rulings at the top.

Advisor proposal for main and upper (2026-12-03, not ruled; prototype in `.claude/progress/lcos-advisor/` in the main checkout, not in git): one tree walk per mast; the picking switch picks the head; a later switch is classed by its legs (both to bumpers: track pick; one to bumpers: yard, clear toward the mast, else Approach; both to masts: change of line only through both halves of a crossover, else track pick); a switch every route crosses one way is checked, else Stop at an interlocking, Approach at a yard. It reproduces the 11 reviewed staging heads. Its four recommendations go on the sheets as proposed: light the ten top heads JMRI never lights by the picking switch; check Switch 203 (Normal clear, else Approach) on 222LB T and 222R B; heads whose routes all end in undetected spurs get two lamps; move heads to their plant's node where C23 (11), C52 (10) and C14 (9) pass 8 remote blocks.

## Open

- **Remote slot numbers:** settled by ruling 16; the code assigns them (Steps 5).
- **Switch 1 and 33 swap (owner, 2026-12-03: yes, if the twin bears it out).** Making the main leg Normal on Switch 1 and Switch 33 changes only 2L and 34L in JMRI. Do it in one branch: the LCOS command and feedback, the drawing legs in the schematic data, `make panels`, a new discovery and twin run, the switch facts and CATS labels. The owner changes the field wiring only after the twin run matches what the sheets expect. Switches 17 and 29 do not swap: they are the top of a yard ladder, though their signalled routes run Reverse (owner, 2026-12-03). Switches 227 and 229 swap too, as a pair (proposed by the advisor on Fable, taken as the working guess by the owner, 2026-12-03; the owner confirms from the 226RA and 226RB sheets after the twin run): the peninsula loop is the counted upper main (`schematic/main_lines.csv`, "the peninsula loop runs 241 and 227 and back to 225"), its Reverse legs carry high Masts 228RB and 230LB toward B92 and B93, and its Normal legs carry dwarf Masts 228RA and 230LA into the yard, whose ladder starts at Switch 231 (`switches.csv`: 231 to 239 "Yard spur/throat/ladder"). After the swap: 226RA and 226RB green on the top head toward B92 or B93, yellow into the yard. The swap branch carries all four switches: 1, 33, 227, 229.
- **The principle (ruling 15) as code,** after the sheet changes: the owner-settings override in its own module (`lcos_head_rules.py` is near its 800-line limit).
- **Pins: optimize in the longer plan (owner, 2026-12-03).** 2L T's green on C4-OU2-7 and the other plan pins are placeholders until a pin pass.

- No-route heads on main and upper: pinned red under ruling 12 when their control points are wired (108LB T, 110L T, 112L T, 118L T, 124LB T, 202R T, 204RB T, 220R T, 228RB T, 230LB T).

## Steps

1. Renumber the heads in board order, and add a test that each node's signal numbers run from 0 with no gaps or repeats. Done in #1552, C11 and C12 too (not in board order before); `SignalNumbers` in `test_build_lcos_node_pages.py` holds it.
2. The snapshot: an extractor from a twin run folder, and the per-head LCOS rules derived from it, with tests. Built: `tools/wiring/sml_snapshot.py` writes `jmri/layouts/hart/data/schematic/sml_resolved.json` (`make sml-snapshot RUN=<run folder>`; `--check` fails on a mast added, removed or renamed since), and `tools/wiring/lcos_head_rules.py` builds `www/data/lcos-sheets.json` from it, a site view (ADR-036): per head its routes, Stop and Approach blocks, LCOS settings and differences, per mast an All view, and a node picker; tests in `test_lcos_head_rules.py`. The committed snapshot is from the 2026-12-01 run (166 pairs); its one disabled pair is Mast 6LB to Mast 24RA, so 6LB, the one head set up in the field, has no SML route.
3. A fresh `make twin` (the last run predates the Mast 2R and 6R drop). Done 2026-12-01, stored by `make sml-snapshot`.
4. The website library page: a node picker, mast tabs, All / Top / Bottom; approved by the owner on the real page before it is published.
5. **The standard as code (planned 2026-12-03, for the session after 19:00).** A new module `tools/wiring/lcos_standard.py` (ruling 15), so `lcos_head_rules.py` (793 lines) does not pass its limit: per head, the picking switch, the switches that only pick a track (unchecked), change of line and yard calls (yellow), Stop blocks through the first unchecked switch's OS, Approach on the next block of each route, the rest optional. Then `lcos_remote_slots.py` (ruling 16): per node, fill slots 8 to 15 in the ruling's order. Tests first against the reviewed staging plan (`docs/wiring/lcos-staging-plan.json` is the expected output for 2L, 8RA, 8RB, 34L, 36RB, 40LA); then the sheets read the module and the `PREVIEW ONLY` loader and `lcos-sheets-original.json` go. Staging only: main and upper wait until the owner has discussed them (owner, 2026-12-03). Ruling 15 applies to main and upper too, split heads included: the picking switch picks the head there as in staging (owner, 2026-12-03). The owner sorts main and upper switches (track pick, change of line, yard or spur) from the sheets, not in advance: the code takes the picking switch and route order from the schematic, proposes a call for each switch past it (a spur to a bumper: yard; two routes that rejoin: track pick; a route between levels: change of line), and each sheet marks those calls "proposed" until the owner rules. The owner then reviews the main and upper sheets on the page.
6. **Switch 1 and 33 swap**, its own branch after Step 5, so the twin run checks both.
