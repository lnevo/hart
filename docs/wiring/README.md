# HART LCOS wiring documentation

The LCOS wiring documentation, refreshed against current public names and Digicon searchlight heads. This folder is the only copy: the old `~/Desktop/HART/Wiring Documentation` bench copy was retired on 2026-11-09 (ADR-007). Root `.gitignore` still ignores a repo-root `Wiring Documentation/` folder so an old checkout is not committed by accident.

## Current files

| File | Role |
|------|------|
| [`LCOS_Layout_Inventory_v86.xlsx`](LCOS_Layout_Inventory_v86.xlsx) | Current inventory of every level, an output only: `docs/wiring/scripts/write_inventory.py` writes it from the wiring model (nobody edits it, and no script reads it as input; only `write_inventory.py --check` opens it, to compare; ADR-039). The lower level is what JMRI has wired, from `jmri/layouts/hart/data/wiring.csv` (the physical wiring source, owner 2026-11-20); main and upper are the draft `jmri/build/schematic/build_device_map.py` gives them, shaded light blue on the Nodes, DNOU8, DNIN8, TurnoutSummary and BlockSensors sheets. **Node ID = C{radio Address}**; **Legacy Node ID** is a lower level node's old sequential label. On **TurnoutSummary** a lower level crossover (Switches 7, 23 and 35: one turnout, two OS blocks) has one row per half, labelled `Switch 7 (OS Switch 7)` and `Switch 7 (OS Switch 7b)`, each with its own entry and exit signal slots (a mast goes to the half it faces into, its `protects` column); both rows repeat the turnout's feedback and button and carry the turnout's own name in the **JMRI Turnout** column, which the site viewer and the slide deck group the halves by (owner, 2026-11-21). Every other switch has one row. The **DigiconSignals** sheet is `wiring.csv`'s wired heads, one row per lamp pin, then the planned heads of the node tables below (on their DNOU8 pins too, noted "planned, not connected") and a portless row for each "not placed" head (`docs/wiring/scripts/head_plan.py`, 2026-11-29). The site's wiring viewer shows them with a planned or not placed badge, and filters by zone, level and node. |
| [`LCOS_Layout_Inventory_v85.xlsx`](../../archive/data/wiring/LCOS_Layout_Inventory_v85.xlsx) | History, frozen: the lower level inventory as the old refresh wrote it from the v84 import, with the old signal plan's ports. Archived 2026-11-25 with the signal split, its only reader. Its generator is in `archive/code/wiring-refresh/`. |
| [`Wiring_Schematic.pptx`](Wiring_Schematic.pptx) | One slide per client node, written by `create_wiring_schematic_ppt.py` from the wiring model: the inventory's sheets as `write_inventory.py` builds them in memory, never the v86 file (2026-11-25). |
| [`Layout Documentation.pptx`](Layout%20Documentation.pptx) | History, superseded: the hand-drawn track bus, power district, bus wiring and node slides. Kept in place (owner, 2026-11-22). `www/behind/layout-docs.html` replaces it: it began as the SOQ's text and drawings and is now maintained on its own (`www/scripts/build_layout_docs.py`). |
| [`terminal_blocks.md`](terminal_blocks.md) | Terminal block wiring recovered from an October 2025 draft. Not verified against the railroad. |
| [`signals_asbuilt_abs_v2.xlsx`](signals_asbuilt_abs_v2.xlsx) | History, frozen: the lower-deck Digicon ABS matrix of the old signal plan (100L, 117LA, 114LA, …). |
| [`signals_split_v8.xlsx`](../../archive/data/wiring/signals_split_v8.xlsx) | Archived 2026-11-25 (owner: the signals and their rules are generated for the whole layout), with the last `signal-splits.json`. Frozen Nov 2025 **planned RGB** matrix. Lower-deck switch columns use CTC names. Upper-deck plants are Switch 61+ / heads 62L…. Historical `S4-1` IDs are in Notes. |
| [`archive/data/wiring-imported/`](../../archive/data/wiring-imported/) | Unmodified Desktop snapshots (v84, asbuilt v1, split v8, v84 changelog), moved to the archive on 2026-11-20. Sequential C1–C13 IDs. |

LCOS Signal Manager punch list (ports + Main/Diverged + OR): [`docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx`](../../docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx). Source table: [`docs/wiring/lcos/lcos_signal_logic.csv`](../../docs/wiring/lcos/lcos_signal_logic.csv).
LCOS Signal Manager reference, one page per node: [`docs/wiring/lcos/nodes/index.md`](lcos/nodes/index.md), written by `docs/wiring/scripts/build_lcos_node_pages.py`. A head not wired yet shows the ports the node tables below plan for it, marked "plan".

Source of truth for Digicon ports: the head rows of [`jmri/layouts/hart/data/wiring.csv`](../../jmri/layouts/hart/data/wiring.csv) (`signal_wiring.csv` is folded into it, 2026-11-21). Public block names: the device master ([`devices_field.csv`](../../jmri/layouts/hart/data/devices_field.csv)) / [ADR-005](../../wiki/decisions/ADR-005-public-equipment-names.md).

**Enclosure = radio Address.** Cabinets sit with their plants: **C4** Brick+Plane, **C13** Barn, **C12** East End 34, **C2** East End west 24, **C1** Princess west (36+38), **C11** Princess east (40). **C3** is Switch 15–21 motors only (no Digicon heads). Packed MQTT = radio. Never **D5**.

**Signal numbers:** each node's heads are LCOS signals 0, 1, 2 ... in board-pin order with no gaps; packed ID = node x 100 + 32 + signal. 6LB on C4 stays signal 0 (`IH432`), the one head set up in the field (owner, 2026-12-01).

**Calibration relay:** every node that has occupancy detectors has a relay that resets the DCC power so the detectors calibrate, on **pin 8 of its first 5V DNOU8** by the rule (owner, 2026-11-21). The lower level's are `calibration` rows of `jmri/layouts/hart/data/wiring.csv`; main and upper's follow the rule. First 5V board is the lowest-numbered OU on the 5V rail (OU1 when that board is 5V; otherwise OU2).

**Power districts** are not mapped: the inventory's names were old, not real (owner, 2026-11-21).

**Detection** depends on current draw (2026-11-12): standing locos with lights off, and cars, are often not detected (K-1, K-2, Barn and the engine house tracks), and a starting loco can make its block pulse.

## Digicon heads and OU boards

Pin-level source: the head rows of [`jmri/layouts/hart/data/wiring.csv`](../../jmri/layouts/hart/data/wiring.csv), one row per disc (node, LCOS signal, board, its three ports). Each disc is one `STOP/APPROACH/CLEAR` object (a pinned-red head `STOP/CLEAR`) wired **R then Y then G** on increasing LCOS ports (Port A Stop, B Approach, C Clear). **T** = top, **B** = bottom, blank = dwarf. A mast's heads go on one DNOU8 where they fit (6 consecutive pins for a 2-head mast, three for a single head), which makes wiring easier and lets that board sit next to the mast; when they do not fit, a head or mast may span OU boards of the same node, never two nodes (owner, 2026-12-01). Every mast in the tables below is on one board (since 2026-11-29, when the owner moved 6LA, 8LB, 32R, 67, 24RB and 38LB off split boards).

**Every head has three pins, red, yellow and green** (owner, 2026-12-30), whether or not JMRI lights all three today. This replaces the 2026-12-01 rule that a head has only the pins it lights. What a head shows does not change with its pins: a lamp JMRI never lights on it is wired and stays dark until a route uses it. In LCOS a head JMRI shows only red or yellow has Clear on the yellow pin (108R B, 124R B and 126LA B), and a head JMRI keeps red has Clear on the red pin (126LB T). The heads of the lower level tables below have Clear on the green pin, also 2R T and 40LA T, where JMRI never lights green.

**Every head goes in its own zone** (owner, 2026-12-01): an OU board is added only where a zone needs it, and a board is dropped only when it is left empty. On main and upper a mast's heads go on the node that drives its switch (an intermediate mast: the node of its control point's switches); when that node cannot hold them, whole switches move to another node of the same zone, the level and `area` of [`lcos_nodes.csv`](../../jmri/layouts/hart/data/schematic/lcos_nodes.csv), never to the other level (owner, 2026-12-04, ruling 19 of [LCOS standard as code](../../wiki/projects/lcos-standard-build.md)). The board rule above still holds: a mast goes on one board where it fits, otherwise across OU boards of the same node, never two nodes.

New 5V **OU4** on C1 / C4 / C13 only, and a new 5V **OU5** on C4 for Mast 6R (owner, 2026-12-01) and on C1 for Masts 82 and 81 (67 and 68 until 2026-12-28; owner, 2026-12-03, ruling 17 of [LCOS standard as code](../../wiki/projects/lcos-standard-build.md)).

The head tables follow the heads of [`masts.csv`](../../jmri/layouts/hart/data/schematic/masts.csv): 6LB, 8RA, 24L, 34R and 38LA are single heads and 40LB has two (aligned 2026-11-29; the pins a dropped bottom head held are spare). Rows marked "not placed" have no free pins on their node yet.

### C4 — Brick + Plane (radio 4, packed `4xx`)

OU1 stays 12V motors Switch 1 / 3 / 5 / 13 (this box is already at the plant). Place **OU2** at Switch 5 (6LB, 6LA), **OU3** at Switch 1 (2R, 2L), **OU4** at Brick west (4LA/4LB), **OU5** at Switch 5 (6R).

| Board | Rail | Assignment |
|-------|------|------------|
| OU1 | 12V | Switch 1, 3, 5, 13 motors |
| OU2 | 5V | 6LB, 6LA, 2R T's green (OU2-7); **OU2-8 block-sensor cal** |
| OU3 | 5V | 2R T (OU3-1/2), 2L (OU3-3, OU3-7, OU3-8), 2R B (OU3-4 to OU3-6) |
| **OU4** | 5V **new** | 4LA, 4LB; OU4-7/8 spare |
| **OU5** | 5V **new** | 6R T+B; OU5-7/8 spare |

Only `IH432` (Mast 6LB) is programmed and in the field. Every other head is internal (`IH:HART:C1:*` lower level, `IH:HART:C3:*` main and upper), so nothing unwired reaches MQTT; the others are planned when the owner wires them.

| Mast | Disc | Packed | R (Stop) | Y (Approach) | G (Clear) |
|------|------|--------|----------|--------------|-----------|
| 6LB | | `IH432` | OU2-1 | OU2-2 | OU2-3 |
| 6LA | | `IH433` | OU2-4 | OU2-5 | OU2-6 |
| 2R | T | `IH434` | OU3-1 | OU3-2 | OU2-7 |
| 2L | | `IH435` | OU3-3 | OU3-7 | OU3-8 |
| 2R | B | `IH436` | OU3-4 | OU3-5 | OU3-6 |
| 4LA | | `IH437` | OU4-1 | OU4-2 | OU4-3 |
| 4LB | | `IH438` | OU4-4 | OU4-5 | OU4-6 |
| 6R | T | `IH439` | OU5-1 | OU5-2 | OU5-3 |
| 6R | B | `IH440` | OU5-4 | OU5-5 | OU5-6 |

Masts 2L and 6R are back (owner, 2026-12-01, ADR-024): Track Brick-Plane, between the Brick and Plane interlockings, is a signalled block between them that a train may stretch through. Their heads are internal; 2L takes OU3-3, OU3-7 and OU3-8 around 2R B, and 6R a new OU5 (owner, 2026-12-01). 2R T has three lamps (owner, 2026-12-03, ruling 15): red and yellow on OU3-1 and OU3-2, green on OU2-7, so OU3-3 is free for 2L. 6LA stays on OU2-4 to OU2-6 (owner, 2026-11-29); OU2-7 is 2R T's green.

### C13 — Barn (radio 13)

Place **OU1** with 8RA and 8LB, **OU4** with 8RB (left), **OU3** with 8LA (right). **OU2** is 12V motors for Switch 7 / 11 / 9 (TWOSENSOR FB on IN1). 8LB is on OU1-4 to OU1-6, one board (owner, 2026-11-29).

| Board | Rail | Assignment |
|-------|------|------------|
| OU1 | 5V | 8RA, 8LB; OU1-7 spare; **OU1-8 block-sensor cal** |
| OU2 | 12V | Switch 7, 11, 9 motors |
| OU3 | 5V | 8LA T+B; OU3-7/8 spare |
| **OU4** | 5V **new** | 8RB T+B; OU4-7/8 spare |

| Mast | Disc | Packed | R (Stop) | Y (Approach) | G (Clear) |
|------|------|--------|----------|--------------|-----------|
| 8RA | | `IH1332` | OU1-1 | OU1-2 | OU1-3 |
| 8LB | | `IH1333` | OU1-4 | OU1-5 | OU1-6 |
| 8LA | T | `IH1334` | OU3-1 | OU3-2 | OU3-3 |
| 8LA | B | `IH1335` | OU3-4 | OU3-5 | OU3-6 |
| 8RB | T | `IH1336` | OU4-1 | OU4-2 | OU4-3 |
| 8RB | B | `IH1337` | OU4-4 | OU4-5 | OU4-6 |

### C12 — East End 34 (radio 12, packed `12xx`)

Same box as Switch 25–33. Place **OU2+OU3** at 34. 32R is on OU3-4 to OU3-6, one board (owner, 2026-11-29).

| Board | Rail | Assignment |
|-------|------|------------|
| OU1 | 12V | Switch 25, 27, 29, 31 motors |
| OU2 | 5V | 34L T+B; OU2-7 spare; **OU2-8 block-sensor cal** |
| OU3 | 5V | 34R, 32R; OU3-7/8 spare |
| OU4 | 12V | Switch 23, 33 motors |

| Mast | Disc | Packed | R (Stop) | Y (Approach) | G (Clear) |
|------|------|--------|----------|--------------|-----------|
| 34L | T | `IH1232` | OU2-1 | OU2-2 | OU2-3 |
| 34L | B | `IH1233` | OU2-4 | OU2-5 | OU2-6 |
| 34R | | `IH1234` | OU3-1 | OU3-2 | OU3-3 |
| 32R | | `IH1235` | OU3-4 | OU3-5 | OU3-6 |

### C2 — East End west overflow (radio 2, packed `2xx`)

C2 sits on the **west end of East End** — 24RA / 24L / 24RB only. 24RB is on OU2-4 to OU2-6 beside 24L, so C2 needs two boards, not three (owner, 2026-11-29).

| Board | Rail | Assignment |
|-------|------|------------|
| OU1 | 5V | 24RA T+B; OU1-7 spare; **OU1-8 block-sensor cal** |
| OU2 | 5V | 24L, 24RB; OU2-7 spare; **OU2-8 relay** |

| Mast | Disc | Packed | R (Stop) | Y (Approach) | G (Clear) |
|------|------|--------|----------|--------------|-----------|
| 24RA | T | `IH232` | OU1-1 | OU1-2 | OU1-3 |
| 24RA | B | `IH233` | OU1-4 | OU1-5 | OU1-6 |
| 24L | | `IH234` | OU2-1 | OU2-2 | OU2-3 |
| 24RB | | `IH235` | OU2-4 | OU2-5 | OU2-6 |

### C1 — Princess west (radio 1, packed `1xx`)

Place **OU2+OU3** at Switch 35 (36RA / 36RB), **OU4** at Switch 37 (38LA, 38LB), **OU5** at the balloon (81, 82). 38LB is on OU4-4 to OU4-6, one board (owner, 2026-11-29). Masts 82 and 81 moved here from C11 OU4 for C11's remote block slots (owner, 2026-12-03); a plan, nothing in the field changed.

| Board | Rail | Assignment |
|-------|------|------------|
| OU1 | 12V | Switch 35, 37, 39 motors; OU1-7/8 reserved |
| OU2 | 5V | 36RA T+B; OU2-7 spare; **OU2-8 block-sensor cal** |
| OU3 | 5V | 36RB T+B; OU3-7/8 spare |
| **OU4** | 5V **new** | 38LA, 38LB; OU4-7/8 spare |
| **OU5** | 5V **new** | 81, 82; OU5-7/8 spare |

| Mast | Disc | Packed | R (Stop) | Y (Approach) | G (Clear) |
|------|------|--------|----------|--------------|-----------|
| 36RA | T | `IH132` | OU2-1 | OU2-2 | OU2-3 |
| 36RA | B | `IH133` | OU2-4 | OU2-5 | OU2-6 |
| 36RB | T | `IH134` | OU3-1 | OU3-2 | OU3-3 |
| 36RB | B | `IH135` | OU3-4 | OU3-5 | OU3-6 |
| 38LA | | `IH136` | OU4-1 | OU4-2 | OU4-3 |
| 38LB | | `IH137` | OU4-4 | OU4-5 | OU4-6 |
| 81 | | `IH138` | OU5-1 | OU5-2 | OU5-3 |
| 82 | | `IH139` | OU5-4 | OU5-5 | OU5-6 |

### C11 — Princess east (radio 11, packed `11xx`)

Place **OU2** at Switch 39 (40LA), **OU3** at 40LB. Masts 82 and 81 (67 and 68 until the mileposts turned round on 2026-12-28, 2035 and 2036 before the lower level signal rule of 2026-11-19) are separate one-head intermediates on K-1/K-2; `wiring.csv` has no head row for either, so their node is this plan's C1, on C1 OU5 (owner, 2026-12-03; they were on a new C11 OU4 from 2026-11-29). 40LB's two heads take OU3-1 to OU3-6.

| Board | Rail | Assignment |
|-------|------|------------|
| OU1 | 12V | Switch 67 / 63 / 65 motors (was SW129 / SW127 / SW138); OU1-7/8 spare |
| OU2 | 5V | 40LA T (OU2-1 to OU2-3) and B; OU2-7 spare; **OU2-8 block-sensor cal** |
| OU3 | 5V | 40LB T+B; OU3-7/8 spare |

| Mast | Disc | Packed | R (Stop) | Y (Approach) | G (Clear) |
|------|------|--------|----------|--------------|-----------|
| 40LA | T | `IH1132` | OU2-1 | OU2-2 | OU2-3 |
| 40LA | B | `IH1133` | OU2-4 | OU2-5 | OU2-6 |
| 40LB | T | `IH1134` | OU3-1 | OU3-2 | OU3-3 |
| 40LB | B | `IH1135` | OU3-4 | OU3-5 | OU3-6 |

`signals_split_v8.xlsx` is archived (2026-11-25); the signals come from the generated mast plan and signal rule.

### LCOS Signal Manager (Unheld)

Each disc is one object, lit on ports A, B, C (STOP, APPROACH, CLEAR). It starts at **CLEAR** and each check applies on top; the most restrictive wins (**STOP** over **APPROACH** over **CLEAR**), with no OR between routes. Each checked turnout has a safe alignment (**MAIN**, **DIVERGED**, or ANY, "Motion only", which acts only while the turnout moves) and the aspect it sets when it is not there (**STOP** or **APPROACH**), and a head can check more than one switch. Each checked block sets **STOP** or **APPROACH** on the head when occupied. A signal reads only local and remote blocks and turnouts, never another signal's aspect, so a head follows the next signal through that signal's blocks and the turnouts it always needs (APPROACH when off). The vendor numbers remote objects from 8 without giving the mapping; the sheets keep the old Legend's rule (local index, remote 8 + index). Motion only is not used until the turnouts are known to report motion. Sources: owner, 2026-12-01 (rulings 4 and 9 of [LCOS mast sheets](../../archive/history/wiki/projects/lcos-mast-sheets.md)); the vendor's [Signal Manager](https://beaglebay.com/duinogear/docs/signal-manager/) and [multiple signals example](https://beaglebay.com/duinogear/docs/multiple-signals-example/) pages. The table below is each head's plant switch: Aligned is its clear position, OR the aspect when the switch is not there. This is wiring/config only (`tables.xml` not patched). Packed MQTT IDs are the head tables above, in board order (owner, 2026-12-01).

| Mast | Head | Aligned | OR | Plant |
|------|------|---------|----|-------|
| 6LB | | Main | Stop | Switch 5 |
| 6LA | | Diverged | Stop | Switch 5 Scale dwarf |
| 2R | T | Main | Stop | Switch 1 |
| 2R | B | Diverged | Stop | Switch 1 |
| 2L | | Diverged | Stop | Switch 1 |
| 4LA | | Main | Stop | Switch 3 W-1 |
| 4LB | | Diverged | Stop | Switch 3 W-2 |
| 6R | T | Main | Stop | Switch 5 |
| 6R | B | Diverged | Stop | Switch 5 |
| 8RA | | Main | Stop | Switch 7 Scale |
| 8RB | T | Main | Stop | Switch 7 |
| 8RB | B | Diverged | Stop | Switch 7 |
| 8LA | T | Main | Stop | Switch 7 |
| 8LA | B | Diverged | Stop | Switch 7 |
| 8LB | | Diverged | Stop | Switch 7 Barn dwarf |
| 24RA | T | Main | Stop | Switch 23 |
| 24RA | B | Diverged | Stop | Switch 23 |
| 24L | | Main | Stop | Switch 23 |
| 24RB | | Diverged | Stop | Switch 23 S-R |
| 32R | | Diverged | Stop | Switch 31 ladder |
| 34L | T | Main | Stop | Switch 33 |
| 34L | B | Diverged | Stop | Switch 33 |
| 34R | | Diverged | Stop | Switch 33 Main East |
| 36RA | T | Main | Stop | Switch 35 |
| 36RA | B | Diverged | Stop | Switch 35 |
| 36RB | T | Main | Stop | Switch 35 |
| 36RB | B | Diverged | Stop | Switch 35 |
| 38LA | | Main | Stop | Switch 37 Helix Inner |
| 38LB | | Diverged | Stop | Switch 37 K-2 |
| 40LA | T | Main | Stop | Switch 39 |
| 40LA | B | Diverged | Stop | Switch 39 |
| 40LB | T | Main | Stop | Switch 39 Helix Outer |
| 40LB | B | Main | Stop | Switch 39 Helix Outer (unused-head marker) |
| 82 | | — | Approach | K-1 balloon |
| 81 | | — | Approach | K-2 balloon |

Two-head **B** is the unused-head marker (red on a lined main). Do not set Approach as the off-position aspect on a home or dwarf — that paints yellow when the turnout is against the signal.

Calibration relays (the relay on each node with detectors that resets the DCC power so the detectors calibrate): the lower level's are the `calibration` rows of [`jmri/layouts/hart/data/wiring.csv`](../../jmri/layouts/hart/data/wiring.csv); main and upper's are pin 8 of each detector node's first 5V board, by the device map's rule.

### Main and upper nodes

The nodes, boards and pins of the main and upper levels are the device map's draft (`jmri/build/schematic/build_device_map.py`, the shaded rows of v86), from the node list in `jmri/layouts/hart/data/schematic/lcos_nodes.csv`. A control point's wiring becomes static once it is wired and frozen (`make wiring-freeze CP="CP 123"`). The interlockings on the main route carry placeholder names "CP <lowest switch>" (main 101, 107, 115, 123; source `interlockings.csv`), detection is on the main line only (17 detectors), only mainline turnouts are wired (a switch with a leg on a main track of the main route, `main_lines.csv`; every other main and upper switch is hand-thrown and has no node, motor or feedback pins, only its virtual turnout and DCC twin; the lower level keeps every switch wired; owner, 2026-11-30; the owner's exceptions are the `wired` column of `switches.csv`, so far Switch 121, the long-siding crossover), and the DCC addresses 120 to 158 are drafts until the owner freezes the wiring (owner, 2026-11-15). Each head takes three pins on its mast's node in `mast_nodes.csv`, a node of its zone (level and area, ruling 19); an unlisted mast tries a board in use on its plant's node, then on the zone's other nodes, then adds one board (up to OU5), and spans a node's boards only when no node has room for a board. The August 2026 upper-deck plan (Switches 61 to 91 on C14, C21 to C24 and C32) is gone; it is in v85, frozen history.

## Finalize wiring: what is left

What stands between the main and upper levels' draft wiring and their being in service (owner, 2026-11-21; moved here from the Owed entry of the status page, which links to this section):

- **Place every head.** Done in the draft: every main and upper head has a node, a board and three pins in its zone. A control point with an unplaced head cannot be frozen; `test_the_committed_map_places_every_main_and_upper_head` in `jmri/build/schematic/tests/test_build_device_map.py` fails if one is left out again.
- **Map the power districts.** None is recorded on any level (owner, 2026-11-21).
- **Before the first swap:** a turnout, detector or head swap is one owner-row edit (its `jmri_name`, the LCOS address; the assignment follows the name, a turnout's alias and feedback and a head's mast follow it); it changes the SML discovery base and the desks' approval fingerprints. The PanelPro smoke test takes a swapped detector's field sensor; a detector and a head swapped by their field rows passed `make panelpro-test` in a sandbox (#1113) ([Left after the plan](../../archive/history/wiki/projects/naming-layers-handoff.md#left-after-the-plan), 2026-11-25).
- **Wire, freeze and swap, control point by control point** (the planned main-line detectors with them): wire it as the device map has it, `make wiring-freeze CP="CP 123"`, then swap its virtual devices for the physical ones through the device map (`jmri_name`), with stock SML discovery and the owner's approval of the panel and desks. Wiring flows one way (rules, proposal in the generated rows, `make wiring-freeze`, `wiring.csv`, device map), and `check_wiring_frozen.py` fails when `wiring.csv` changes any other way.

## Refresh

```bash
make panels    # runs build_device_map.py (device-map step): the device master's wiring cells, the lower level's from wiring.csv
python3 docs/wiring/scripts/write_inventory.py        # v86 (factory/check.sh fails while it is stale)
make site-data                                 # the website's wiring viewer data in www/, for a plain web server; serve_portal.py builds its own at start
# needs python-pptx:
python3 docs/wiring/scripts/create_wiring_schematic_ppt.py
```

The three outputs come from one model and do not depend on each other: `write_inventory.workbook()` builds the inventory's sheets in memory from the device master, `wiring.csv` (`hartlib.layout.wiring`), `lcos_nodes.csv` and `signal_head_plan.csv`. `write_inventory.py` saves them as v86; the viewer JSON and the deck read the same sheets from memory, so they never wait on a v86 refresh and never read a stale one (ADR-039).

A wiring change is a row of `jmri/layouts/hart/data/wiring.csv` (`hartlib.layout.wiring`): a lower level device moved or added, or a main or upper device once it is wired. When a main or upper control point is wired as the device map has it, freeze it: `make wiring-freeze CP="CP 123"` (`jmri/build/schematic/freeze_wiring.py`) copies its turnouts, feedback, heads and detectors into `wiring.csv` as wired rows, and `build_device_map.py` keeps those values from then on. A control point with a head the board rule could not place cannot be frozen until that head has a place. Refresh only after the JMRI XML is applied, so the workbooks match the live beans. For Signal Manager punching, use `docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx`.

The node grid, the floor plan of the room with each LCOS radio address in its square, is [`node_grid.csv`](node_grid.csv): a cell is empty (floor), `bench`, `node 043` (an address on the benchwork) or `live 02` (a node in service). Edit it, then write its workbook, [`LCOS_Node_Grid.xlsx`](LCOS_Node_Grid.xlsx); the `node-grid` check fails while the workbook is stale. The site build draws the grid on `www/behind/bridge.html` and the Layout documentation page from the same file. It began as the owner's `lcos-node-grid-2025-10-06c.xlsx` (local media), which nothing reads now.

```bash
python3 docs/wiring/scripts/node_grid_svg.py
```

## History: what v85 changed vs Desktop v84 (frozen)

v85 and its refresh from the v84 import are history since 2026-11-20: v86 is written from `wiring.csv`, and the v84 snapshots and the refresh code are in `archive/data/wiring-imported/` and `archive/code/wiring-refresh/`.


- Lower-deck **BlockSensors** names follow the panel: Scale, Barn, S-1…S-5, W-1/W-2, EH-1…EH-3, OS 100… (MQTT `Block n-n` stays in Notes).
- **DNOU8** ports listed in `signal_wiring.csv` are overlayed as searchlight heads (replacing planned RGB on those ports). Previous RGB label is kept in Notes.
- **D1-OU2/OU3** Princess rows were a mistaken overlay (D1 is DCC radio 5, now labeled **D5**). Princess is on C1; do not recreate D5 signal boards.
- Upper-deck RGB is labeled as defined heads on CP4 / CP5 / CP6 using CTC numbers from 62 up (`64R`, `70RB`, …). 66RA+66RB share Switch 65; 70RB is Switch 69 reverse; 74RB is Switch 73 reverse.
- **Node ID = radio Address**. Digicon heads: C4 Brick+Plane, C13 Barn, C12 East End 34, C2 East End west 24, C1 Princess west, C11 Princess east. v84 sequential C1–C13 IDs live in **Legacy Node ID** and `archive/data/wiring-imported/`.
