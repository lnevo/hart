# LCOS layout inventory changelog (v85 to v86)

Change log of the LCOS layout inventory from v85 on, frozen history now that v86 is written from wiring.csv.

(History, frozen: v86 is written from `jmri/layouts/hart/data/wiring.csv` since 2026-11-20; see the 2026-11-20 entry.) Source of truth then: hart occupancy + Digicon CSVs (`occupancy_bindings.csv`, `signal_wiring.csv`, `signal_head_plan.csv`, `signal_mast_plan.csv`). Desktop snapshot of v84 is in `archive/data/wiring-imported/` (moved 2026-11-20).


## 2026-12-30 — every signal head has three pins

Every head is wired red, yellow and green (owner, 2026-12-30). Pins added: 108R Bottom C33-OU2-6; 124R Bottom C32-OU2-6; 126LA Bottom C32-OU3-6; 126LB Top C32-OU4-2 and OU4-3. 126LB Bottom moved from C32-OU4-2 to 4 to C32-OU4-4 to 6. No other pin and no signal number changed, and nothing in the field moved.

## 2026-12-30 — unused main level nodes removed

C14, C21, C22, C23, C43, C53 and C133 had nothing assigned and are gone from `lcos_nodes.csv` (owner, 2026-12-30), so from v86, `Wiring_Schematic.pptx` and the website's wiring viewer. The main level nodes left are C24, C31, C32, C33 and C42. No device moved.

## 2026-12-29 — wiring deck rebuilt

`Wiring_Schematic.pptx` is rebuilt from the current data (plan 5.6I); the lower level nodes read "Lower" where they read "Staging".

## 2026-11-20 — v86 written from the repo's wiring source

`LCOS_Layout_Inventory_v86.xlsx` is no longer v85 with rows added: `tools/wiring/write_inventory.py` writes it from scratch from `devices.csv`, `jmri/layouts/hart/data/wiring.csv` (the physical wiring source) and `lcos_nodes.csv`. Staging holds what is wired (owner, 2026-11-20): 20 turnouts, 40 feedback inputs, 20 fascia buttons (C13's three for Switches 7, 11 and 9 planned on IN2-1 to 3, not connected yet, owner 2026-11-21), a calibration relay on each node with detectors (the relay that resets the DCC power so the detectors calibrate: C1, C2, C3, C4 and C12 in, C13's port reserved), Head 6LB and 43 detectors with 2 spare inputs. The buttons and relays have no JMRI device and are `button` and `calibration` rows of `wiring.csv` (`relay` for any other relay). Gone from staging: the old Digicon head plan (101 searchlight pins), the S3 signal LEDs, C2's freed buttons and feedback inputs (their devices are on C12), the reserved pins and C11's helix blocks (not in JMRI). Corrected: node 13's OU2-1 to 6 carry the motors of Switches 7, 11 and 9 (the Engine House reuse of node 13), the detector names are the panel's, and Mast 6LB is Switch 5's normal exit (it stands on the closed leg). The Power District column is blank: the old districts were never mapped (owner, 2026-11-21). Main and upper rows are unchanged; the Nodes sheet lists every node of `lcos_nodes.csv`, unused ones too, with M1 (main radio) and D5 (DCC). v85, `signals_asbuilt_abs_v2.xlsx` and `signals_split_v8.xlsx` are frozen history; the v84 import and the refresh chain are in `archive/`.

## 2026-11-15 — v86: main and upper levels from the device map

`LCOS_Layout_Inventory_v86.xlsx` is v85 with the main and upper levels of plan 5.3b, written by `tools/wiring/add_main_upper_levels.py` from the main and upper rows of `jmri/layouts/hart/data/devices.csv` (`tools/schematic/build_device_map.py`). The August 2026 upper-deck plan, drawn for an older track plan, is gone: nodes C14, C21, C22, C23, C24 and C32 with Switches 61 to 91, and C11's motor outputs OU1-1 to 6 (C11 keeps its helix blocks). In their place: 13 nodes (upper C14, C21, C22, C23, C24, C41, C44, C54; main C33, C34, C42, C43, C52; C32 is no longer used), 41 turnouts (DCC 120 to 160), their feedback, 35 main-line detectors and 39 home masts. Radio addresses come from v85 (upper) and the owner's node grid `media/hart-research/wiring-drafts/lcos-node-grid-2025-10-06c.xlsx` (main). Boards follow this README: turnouts on 12V boards from OU1, heads R/Y/G on 5V boards after them, pin 8 of the first 5V board for detector calibration, at most four DNOU8 boards per node. All placeholders: nothing is wired and `tables.xml` is not patched. Staging rows and DigiconSignals are unchanged. Every main and upper row is shaded light blue (owner, 2026-11-15).
## 2026-11-07 (evening) — Princess signal letters follow the roles

The closed leg of Switches 39 / 37 is the main, so the two-head heads (C11 OU2 `1132`/`1135`, C1 OU4 `139`/`140`) are now **Mast 40LA / 38LA** (Heads `40LA Top/Bottom`, `38LA Top/Bottom`) and the dwarfs (`1136`, `143`) are **Mast 40LB / 38LB**. Ports, nodes and packed IDs are unchanged; only the names on the rows moved. No field hardware is installed yet. See [ADR-017](../../../../wiki/decisions/ADR-017-princess-track-name-swap.md) item 9.

## 2026-11-07 — Princess track names swapped

Track names at Switches 39/37 swapped (stubs are now McKees Rocks / McKeesport, loop legs K-1 / K-2); masts, ports and sensors unchanged. See [ADR-017](../../../../wiki/decisions/ADR-017-princess-track-name-swap.md). Workbooks regenerated by `refresh_wiring_docs.py`.

## 2026-09-08 — C13 Barn motors on OU2; Digicon 8LA/8LB on OU3

Switch **7 / 11 / 9** motors move from **C13-OU3** to **C13-OU2** (12V). Former OU2 Digicon (**8LA** T+B, **8LB** R/Y) moves to **OU3**; **8LB** G stays **OU4-7**. Switch **7 / 11 / 13** are **TWOSENSOR** (FB on C13 IN1 for 7/11, C4 IN1 for 13). Switch 9 stays DIRECT until FB is commissioned. `tables/new_tables.xml` + hart `output/tables.xml` updated from Pi store. Signal Manager plan regen: [`docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx`](../../../../docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx).

## 2026-09-05 — Stop / Approach / Clear pin order (R then Y then G)

Field wiring is consecutive increasing LCOS ports **Stop → Approach → Clear** (R/Y/G). Docs had Clear on the first pin and Stop on the last; Stop and Clear ports are swapped on every disc. Example: Node 4 Signal 0 (Mast 6LB T) is now Stop port 8 (C4-OU2-1), Approach 9, Clear 10 (C4-OU2-3). Packed MQTT IDs unchanged. `tables.xml` not patched.

LCOS Signal Manager punch list: [`docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx`](../../../../docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx) — **Main** vs **Diverged**, and **OR Stop** vs **Approach**, per disc. Two-head top = Main/Stop; bottom = Diverged/Stop. Diverge dwarfs = Diverged/Stop. Balloon 2035/2036 = — / Approach.

## 2026-08-29 — Upper deck Switch 61+ / clear leftover S2

Upper plants are Switch 61, 63, 65… with even signal numbers 62L, 64R, 66RA… (same odd/even split as the lower deck). Old SW127/NIX/S4-1 labels are gone from the inventory. Leftover East End `S2-6`/`S2-7` RGB on C2 is cleared; C2-OU3 stays because 24RB needs three pins. `tables.xml` not patched.

## 2026-08-29 — Drop C3 leftover S3; CP4–CP6 heads

C3 leftover CP3 RGB is gone; **C3-OU3** removed (OU2 stays for block-sensor cal). Switch 15–21 have no signal faces. `signals_split_v8` switch columns use CTC names. Remaining `S4-*`/`S5-*`/`S6-*` LEDs are defined heads on CP4/CP5/CP6; S4-4+S4-5 share SW138, S5-6 is DJE reverse, S5-7 is SW124 reverse. `tables.xml` not patched.

## 2026-08-29 — 40LA together; 2035/2036 apart

40LA is three consecutive pins on C11-OU3. Balloon dwarfs 2035/2036 are separate objects; 2035 takes the leftover trio. Desktop wiring pack refreshed so C1-OU1 shows Switch 35/37/39 (not 113–115). `tables.xml` not patched.

## 2026-08-29 — CTC switch names + keep dwarfs on leftover pins

Inventory Switch 100–119 labels are live CTC numbers (Switch 35 not 113). 38LA G/Y move off C1-OU4 onto unused OU3-7/8 (R stays OU2-7). 24RB is three consecutive pins on C2-OU3. `tables.xml` not patched.

## 2026-08-29 — Restore mangled upper-deck SW1xx names

v84 “renamed for linear6” concatenated `1` or `100` onto helix/upper-deck plant IDs (`SW127` → `Switch 1127`, `SW138` → `Switch 10038`). Restored to `SW124`–`SW129`, `SW138`–`SW150`. Those are not CTC numbers (Switch 27/29 stay East End). Lower-deck DCC 100–119 unchanged. `tables.xml` not patched.

## 2026-08-29 — Block-sensor calibration on first 5V OU pin 8

Every node with occupancy detectors reserves pin 8 of its first 5V DNOU8 for detector calibration current. Digicon lamps that were on C2-OU1-8, C4-OU2-8, C11-OU2-8, and C12-OU2-8 moved to the next leftover pin. Relays on C3/C14/C21–C24 first-5V-OU-8 need a new channel. `tables.xml` not patched.

## 2026-08-29 — Cabinets follow plants

Digicon heads move onto the box already at the plant: **C4** Brick+Plane (packed `4xx` now matches radio 4), **C13** Barn, **C12** East End 34 (`12xx`) with motors 107–112, **C2** west-end overflow (24 only), **C1** Princess 36+38, **C11** Princess 40 + balloon. **C3** is 103–106 motors, no heads. New 5V OU4 on C1/C4/C13 only. `tables.xml` not patched.

## 2026-08-29 — Mast-local pin shuffle

Each 2-head mast now occupies 6 consecutive pins on one DNOU8 so that board can sit next to the mast. Neighbor dwarfs use leftover pins (one-pin spill to the adjacent cluster when a plant needs 9). Packed MQTT IDs unchanged. C3 relay leaves OU2-8 (now 6LA Y); relocate to OU3-8. C2-OU2-8 and C11-OU2-8 stay relays. Full table: [`README.md`](../../../../docs/wiring/README.md#digicon-heads-and-ou-boards). `tables.xml` not patched.

## 2026-08-29 — Second discs + four 5V OU4 boards

Two-head masts are two 3-pin LCOS objects (T + B) on the same radio. New **5V DNOU8 OU4** on **C1, C2, C3, C13**. C1 also reuses OU2-8 (was relay) so 24 pins cover 24 lamps. C11 36RB Bottom uses leftover OU3 (no new board). Dwarfs stay one 3-pin disc. Packed MQTT: bottoms use the historical adjacent UID (433, 439, 1333, …). Full disc × OU × G/Y/R table: [`README.md`](../../../../docs/wiring/README.md#digicon-heads-and-ou-boards). `tables.xml` not patched.

## 2026-11-14 — Old node labels retired

Every enclosure and board is now labelled with its radio-address ID (owner). The wiring schematic deck no longer prints "(was C3)" in its titles, and the website's wiring viewer and `wiring-inventory.json` drop the old labels. The inventory keeps its **Legacy Node ID** column as history only.

## 2026-08-29 — Node ID = radio Address

Enclosure labels now match the Nodes **Address**: `C2` is radio 2 (East End signals), `C12` is radio 12 (East End turnouts 107–112). Old sequential C1–C13 / D1 IDs are in **Legacy Node ID** (v84 snapshot unchanged). Helix DCC is **D5**. Packed MQTT numbers are unchanged (Plane/Brick heads stay `4xx` on C3). Princess **C1**; overflow **C11**; Barn **C13**; Plane/Brick **C3**.

## 2026-08-28 — 3-pin remap (wiring only; tables.xml not updated)

One `STOP/APPROACH/CLEAR` head per mast (G/Y/R). Packed MQTT node = radio Address. **No D5 (was D1) signal ports** (DCC radio 5). Princess interlocking on **C1**; **36RB + 2035/2036** overflow **C11** (`IH1132`–`IH1134`). East End on **C2** (`IH232`–`IH237`); **OU1 as 5V** (no turnout motors). Barn on **C13**. Plane/Brick **C3** (packed 432/434/436/437/438). Review CSVs before JMRI tables.

## 2026-08-25 — EH-1 / EH-3 occupancy

C5-B3-1 (`Block 13-5` / M2S1304) is **EH-3** (track T11). C5-B4-1 (`Block 13-7` / M2S1306) is **EH-1** (track T9). MQTT ids in Notes are unchanged. Re-run `create_wiring_schematic_ppt.py` (python-pptx) to refresh the C5 slide.

## Changes vs v84
- **BlockSensors (lower deck):** Public names — Scale (was Yard T1), Barn (was Yard T6), S-1…S-5, W-1/W-2, EH-1…EH-3 (by MQTT `Block n-n`, which also unswapped v84’s T9/T11 labels on C5-B3/B4), OS 100… without the turnout-as-block names. Occupancy sensors remain `Block n-n` in Notes.
- **Signals (the v84 “pending revision”):** Overlay Digicon searchlight heads on the ports in `signal_wiring.csv` (C4 Plane/Brick, C1 Barn 117, C7 East End, D1 Princess including new 114LA/115LA). Previous RGB `Sx-y G/Y/R` labels kept in DNOU8 Notes.
- **D1:** Added OU2/OU3 Princess searchlight rows (12 heads).
- **TurnoutSummary:** Lower-deck 100–117 / 110–115 faces named Digicon (100L, 117LA, …). R/Y/G port columns now hold head 1/2/3 ports, not lamp colors.
- **DigiconSignals** sheet generated from the CSVs.
- Regenerated **Wiring_Schematic.pptx**.
- **signals_asbuilt_abs_v2.xlsx** rebuilt from the same CSVs (Digicon names, Scale/Barn, new Princess dwarfs). **Princess** / **all_logic** now include 114LA, 115LA, 114R, 115R (K-1/K-2 westbound + A48 balloon). **signals_split_v8.xlsx** kept as the frozen RGB plan (README sheet added).

## Still true from v84b
- MQTT occupancy (`Block n-n`, `M2T12xx`) already used Address.
- Confirm physical board IDs for C13 yard motors/FB (ASSUMED in v84 as C5).
- Upper-deck RGB (`S4-*`…`S6-*`) is still the planned matrix, not Digicon.
