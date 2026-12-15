# Hidden bumper mast names: a proposal

Three naming schemes for the 29 hidden bumper masts, outside the lever plan, for the owner to pick from before any rename (data review lane R12, 2026-11-29).

**Status:** the owner picked scheme C, `Bumper <track>` (data review ruling 47, 2026-11-29), and it is being built: the grammar in `hartlib.layout.level_devices` and `hartlib.layout.level_masts`, `mast_plan` step 3, the ADR-005 and ADR-024 amendments, and the rebuilt outputs. Each mast keeps its system name by its mast ID (`device_map_level_masts.virtual_memory`), so `retired_virtual_masts.csv` gains no row and `virtual_system_names` needs no separate old-to-new map.

The owner ruled (data review ruling 9, 2026-11-29) that the hidden virtual bumper masts are renamed outside the lever plan, with a scheme of their own, as the intermediates are (Mast 67, Mast A83, Mast B92, named by milepost). A bumper mast has no real signal and no lever. JMRI needs it only as the destination of a home mast's Signal Mast Logic where a route ends at a buffer stop (ADR-024, "Virtual masts"). Today each one is named as a home mast from the switch its track leaves (`jmri/build/schematic/mast_plan.py`, step 3). So Mast 120RC stands beside the two real home signals at Switch 119, Mast 120RA and Mast 120RB, and reads as a third lamp on lever 120R.

## The hidden bumper masts

Every hidden mast in the device master (`devices_generated.csv`, role `hidden`, an `IF$vsm:basic:one-low($n)` VirtualSignalMast) faces a buffer stop: 29 in all, 5 on staging, 10 on main and 14 on upper. The switch is the leading number of the mast ID (`mast:block:<switch>...`). "Destination of" lists the home masts whose Signal Mast Logic in `output/tables.xml` ends at the mast.

| Level | Mast | ID | System name | Switch | Track it faces, to its buffer stop | JMRI comment | Destination of |
|---|---|---|---|---|---|---|---|
| 1 | Mast 4LA | `mast:block:3B-end:west` | `$1001` | 3 | Track W-1 | Brick \| Switch 3 | Mast 2L |
| 1 | Mast 4LB | `mast:block:3C-end:west` | `$1002` | 3 | Track W-2 | Brick \| Switch 3 | Mast 2L |
| 1 | Mast 10LA | `mast:block:9B-end:west` | `$1006` | 9 | Track EH-2 | Engine House \| Switch 9 | Mast 34L |
| 1 | Mast 10LB | `mast:block:9C-end:west` | `$1007` | 9 | Track EH-3 | Engine House \| Switch 9 | Mast 34L |
| 1 | Mast 12L | `mast:block:11B-end:west` | `$1005` | 11 | Track EH-1 | Engine House \| Switch 11 | Mast 34L |
| 2 | Mast 102RA | `mast:block:101AA-end:east` | `$2001` | 101 | Track 101 Spur 1 | Peninsula \| buffer stop | Mast 120RA, Mast 120RB |
| 2 | Mast 102RB | `mast:block:101BB-end:east` | `$2002` | 101 | Track 101 Spur 2 | Peninsula \| buffer stop | Mast 120RA, Mast 120RB |
| 2 | Mast 104R | `mast:block:103BB-end:east` | `$2003` | 103 | Track 103 Spur | Peninsula \| buffer stop | Mast 120RA, Mast 120RB |
| 2 | Mast 114RA | `mast:block:113B-end:east` | `$2004` | 113 | Track 113 Spur 1 | West \| buffer stop | Mast 120RA, Mast 120RB |
| 2 | Mast 114RB | `mast:block:113C-end:east` | `$2005` | 113 | Track 113 Spur 2 | West \| buffer stop | Mast 120RA, Mast 120RB |
| 2 | Mast 116R | `mast:block:115B-end:east` | `$2006` | 115 | Track 115 Spur | West \| buffer stop | Mast 120RA, Mast 120RB |
| 2 | Mast 120RC | `mast:block:119BB-end:east` | `$2007` | 119 | Track 119 Spur | CP 107 \| buffer stop | Mast 120RB |
| 2 | Mast 122R | `mast:block:121AA-end:east` | `$2008` | 121 | Track 121 Spur | North \| buffer stop | Mast 126RA, Mast 126RB |
| 2 | Mast 130LA | `mast:block:129B-end:west` | `$2009` | 129 | Track 129 Spur 1 | North \| buffer stop | Mast 124LA, Mast 124LB |
| 2 | Mast 130LB | `mast:block:129C-end:west` | `$2010` | 129 | Track 129 Spur 2 | North \| buffer stop | Mast 124LA, Mast 124LB |
| 3 | Mast 206L | `mast:block:205B-end:west` | `$3001` | 205 | Track 205 Spur | West \| buffer stop | Mast 222LB, Mast 222R |
| 3 | Mast 210LA | `mast:block:209B-end:west` | `$3003` | 209 | Track 209 Spur 1 | West \| buffer stop | Mast 222LB, Mast 222R |
| 3 | Mast 210LB | `mast:block:209C-end:west` | `$3002` | 209 | Track 209 Spur 2 | West \| buffer stop | Mast 222LB, Mast 222R |
| 3 | Mast 214L | `mast:block:213C-end:west` | `$3004` | 213 | Track 213 Spur | Peninsula \| buffer stop | Mast 222LB, Mast 222R |
| 3 | Mast 216LA | `mast:block:215B-end:west` | `$3006` | 215 | Track 215 Spur 1 | Peninsula \| buffer stop | Mast 222LB, Mast 222R |
| 3 | Mast 216LB | `mast:block:215C-end:west` | `$3005` | 215 | Track 215 Spur 2 | Peninsula \| buffer stop | Mast 222LB, Mast 222R |
| 3 | Mast 232L | `mast:block:231B-end:west` | `$3007` | 231 | Track 231 Spur | Helix \| buffer stop | Mast 226RA, Mast 226RB |
| 3 | Mast 236R | `mast:block:235C-end:east` | `$3008` | 235 | Track 235 Spur | Helix \| buffer stop | Mast 226RA, Mast 226RB |
| 3 | Mast 240L | `mast:block:239B-end:west` | `$3009` | 239 | Track 239 Spur | Helix \| buffer stop | Mast 226RA, Mast 226RB |
| 3 | Mast 242R | `mast:block:241C-end:east` | `$3010` | 241 | Track 241 Spur | Helix \| buffer stop | Mast 226RA, Mast 226RB |
| 3 | Mast 244RA | `mast:block:243AB-end:east` | `$3012` | 243 | Track 243 Spur 1 | Helix \| buffer stop | Mast 226RA, Mast 226RB |
| 3 | Mast 244RB | `mast:block:243BA-end:east` | `$3011` | 243 | Track 243 Spur 2 | Helix \| buffer stop | Mast 226RA, Mast 226RB |
| 3 | Mast 246LA | `mast:block:245AB-end:west` | `$3014` | 245 | Track 245 Spur 1 | Helix \| buffer stop | Mast 226RA, Mast 226RB |
| 3 | Mast 246LB | `mast:block:245BA-end:west` | `$3013` | 245 | Track 245 Spur 2 | Helix \| buffer stop | Mast 226RA, Mast 226RB |

## What keys on the user name

- **JMRI.** `output/tables.xml` names the 29 masts 249 times: the `virtualsignalmast` userName, every Signal Mast Logic `destinationMast` and `destinationSignalMast` (SML destinations are user names, ADR-005), the `westboundsignalmast` or `eastboundsignalmast` of each Layout Editor END_BUMPER point, and the hidden `signalmasticon` on each panel. The system names (`$1001` to `$3014`) do not change in any scheme.
- **SML.** `data/schematic/discovered_sml.xml` holds stock discovery's result by user name. `build_tables.py` merges it and `tools/signal_twin/scenarios.py` reads its pairs. A rename needs stock discovery again in a sandbox (`run_sml_discover.sh`) or the same old-to-new map applied to that file, then `sync_signals.py --check`.
- **CATS.** The desks (`cats/panels/HART_CTC.xml`, `HART_ABS.xml` and their bindings) name no hidden mast. No desk changes in any scheme.
- **Panels.** Nothing visible changes, because the icons are hidden. The Layout Editor approval fingerprint (`approved_le_panel.sha256`) still changes: its 29 hidden `signalmasticon` lines, the END_BUMPER lines that name a bumper mast, and the whole-document hash. The `cats-ctc` and `cats-abs` fingerprints stay as they are. An agent records the new le-panel fingerprint (`check_approved.py --approve`) once the owner approves; there is no new look to approve.
- **Dispatcher traininfo.** 160 files in `jmri/layouts/hart/parked/dispatcher/traininfo/` name a staging bumper mast (4LA, 4LB, 10LA, 10LB or 12L) in their transit names. The builders do not write them.
- **Name rules.** `hartlib.layout.level_masts.name_breaks` holds a hidden mast to the lever rules. `level_masts.MAST_USER` and `HEAD_USER`, `level_devices.MAST_USER` and `sync_signals.is_mast` accept only lever and milepost names. `level_devices.LEVEL_USER` puts a name on main or upper by a three-digit number after the prefix. ADR-005 ("Hidden Dispatcher virtual masts follow the same rule") and ADR-024 ("Named as a home mast from the switch the track to the buffer stop leaves") each need an amendment.
- **Ordinals.** `mast_plan.virtual_system_names` keeps each system name by the old user name. A rename that changed only the naming rule would read all 29 masts as dropped and stop the build ("add each to retired_virtual_masts.csv"); done that way it would retire 29 ordinals and hand out 29 new system names. The rename instead gives `virtual_system_names` an old-to-new map for one rebuild, so every mast keeps its ordinal and `retired_virtual_masts.csv` gains no row. Its 19 retired names keep their lever form, and no scheme below reuses one.
- **Tests.** These test files name a bumper mast: `tools/hartlib/tests/` (test_device_ids, test_devices, test_level_masts, test_mast_names, test_tables, test_tables_build, test_tables_sml), `jmri/build/schematic/tests/` (test_device_map_masts, test_le_tables, test_mast_plan, test_masts_every_level, test_masts_file, test_sync_signals, fixtures/main_upper_beans.txt), `jmri/layouts/hart/scripts/tests/` (test_layout_facts, test_render_le_layout), `tools/mqtt-mimic/tests/` (test_lcos_mqtt_mimic, test_native_sml_qa) and `www/scripts/tests/test_build_cats_layout_index.py`.

Every scheme rewrites, through `make panels`, the 29 mast rows of `devices_generated.csv`, `masts.csv`, `tables.xml`, `discovered_sml.xml` and `docs/jmri/MAST_NAMES.md`.

## Mileposts do not reach the spurs

A milepost name like the intermediates' was checked first. The milepost count (`mast_plan.node_mileposts`) runs along each level's main route, and of the switches above only Switch 119 is on it (119A at MP 8.106). The other spurs leave switches that are off the count, so a milepost name would need a new rule for measuring a spur, and two spurs from one switch (101 Spur 1 and 101 Spur 2) would share a milepost. No scheme below is by milepost for that reason.

## The schemes

| Scheme | Named from | Grammar |
|---|---|---|
| A (recommended) | the track it ends, plus End | `Mast <track> End` |
| B | the switch the track leaves, X for no lever, A or B for two spurs | `Mast <odd switch>X[A\|B]` |
| C | the track it ends, under a prefix that is not Mast | `Bumper <track>` |

| Level | Now | Scheme A | Scheme B | Scheme C |
|---|---|---|---|---|
| 1 | Mast 4LA | Mast W-1 End | Mast 3XA | Bumper W-1 |
| 1 | Mast 4LB | Mast W-2 End | Mast 3XB | Bumper W-2 |
| 1 | Mast 10LA | Mast EH-2 End | Mast 9XA | Bumper EH-2 |
| 1 | Mast 10LB | Mast EH-3 End | Mast 9XB | Bumper EH-3 |
| 1 | Mast 12L | Mast EH-1 End | Mast 11X | Bumper EH-1 |
| 2 | Mast 102RA | Mast 101 Spur 1 End | Mast 101XA | Bumper 101 Spur 1 |
| 2 | Mast 102RB | Mast 101 Spur 2 End | Mast 101XB | Bumper 101 Spur 2 |
| 2 | Mast 104R | Mast 103 Spur End | Mast 103X | Bumper 103 Spur |
| 2 | Mast 114RA | Mast 113 Spur 1 End | Mast 113XA | Bumper 113 Spur 1 |
| 2 | Mast 114RB | Mast 113 Spur 2 End | Mast 113XB | Bumper 113 Spur 2 |
| 2 | Mast 116R | Mast 115 Spur End | Mast 115X | Bumper 115 Spur |
| 2 | Mast 120RC | Mast 119 Spur End | Mast 119X | Bumper 119 Spur |
| 2 | Mast 122R | Mast 121 Spur End | Mast 121X | Bumper 121 Spur |
| 2 | Mast 130LA | Mast 129 Spur 1 End | Mast 129XA | Bumper 129 Spur 1 |
| 2 | Mast 130LB | Mast 129 Spur 2 End | Mast 129XB | Bumper 129 Spur 2 |
| 3 | Mast 206L | Mast 205 Spur End | Mast 205X | Bumper 205 Spur |
| 3 | Mast 210LA | Mast 209 Spur 1 End | Mast 209XA | Bumper 209 Spur 1 |
| 3 | Mast 210LB | Mast 209 Spur 2 End | Mast 209XB | Bumper 209 Spur 2 |
| 3 | Mast 214L | Mast 213 Spur End | Mast 213X | Bumper 213 Spur |
| 3 | Mast 216LA | Mast 215 Spur 1 End | Mast 215XA | Bumper 215 Spur 1 |
| 3 | Mast 216LB | Mast 215 Spur 2 End | Mast 215XB | Bumper 215 Spur 2 |
| 3 | Mast 232L | Mast 231 Spur End | Mast 231X | Bumper 231 Spur |
| 3 | Mast 236R | Mast 235 Spur End | Mast 235X | Bumper 235 Spur |
| 3 | Mast 240L | Mast 239 Spur End | Mast 239X | Bumper 239 Spur |
| 3 | Mast 242R | Mast 241 Spur End | Mast 241X | Bumper 241 Spur |
| 3 | Mast 244RA | Mast 243 Spur 1 End | Mast 243XA | Bumper 243 Spur 1 |
| 3 | Mast 244RB | Mast 243 Spur 2 End | Mast 243XB | Bumper 243 Spur 2 |
| 3 | Mast 246LA | Mast 245 Spur 1 End | Mast 245XA | Bumper 245 Spur 1 |
| 3 | Mast 246LB | Mast 245 Spur 2 End | Mast 245XB | Bumper 245 Spur 2 |

### A: `Mast <track> End` (recommended)

- **Prototype.** A railroad names a bumping post by the track it ends. It has no lever number because no lever works it.
- **For.** The name says what the mast is, and no lever, milepost or switch can be read into it. It is unique, because each buffer-stop track has one buffer stop. It keeps the `Mast ` prefix, so `sync_signals` and the mast tables still find it, and `LEVEL_USER` already puts `Mast 119 Spur End` on main or upper by its number while `Mast W-1 End` stays on staging.
- **Against.** The longest names (`Mast 243 Spur 2 End`) in the JMRI SML table and the Dispatcher lists.
- **Code.** A bumper grammar `Mast (.+) End` in `level_masts` (MAST_USER, and a bumper rule in `name_breaks`: the track is the one the mast faces), in `level_devices.MAST_USER` and in `sync_signals.is_mast`. `mast_plan` step 3 names the mast from the track it faces instead of the switch.

### B: `Mast <odd switch>X[A|B]`

- **Prototype.** On a US&S lever plan the odd numbers are switch levers. The spur is known by the switch that leads to it, and X marks a name with no signal lever. The letters keep the plan order the masts have now.
- **For.** Short, like the intermediates' names, and built from facts step 3 already holds.
- **Against.** An odd number beside `Switch 119` and `OS Switch 119` reads as a switch, and X is one more code to learn.
- **Code.** As A, with the grammar `Mast \d+X[A-Z]?` and a rule that the number is the switch in the mast ID.

### C: `Bumper <track>`

- **Prototype.** The prototype puts no signal at a bumping post. The JMRI bean is a stand-in, and the name says so by leaving out Mast.
- **For.** No one reads it as a signal, in JMRI or in a list.
- **Against.** The widest change. 11 non-test files find masts by the `Mast ` prefix, `LEVEL_USER` and the ADR-005 grammar need a new prefix, and `sync_signals` does not hold these masts until it learns it. JMRI still lists them in the Signal Mast table.

## After the owner picks

One PR, probably with lane R8's desk rebuild: the `mast_plan` step 3 rule and the old-to-new ordinal map, the `hartlib.layout.level_masts` rule and report text, the ADR-024 amendment and ADR-005's line, `make panels`, stock SML discovery or the mapped `discovered_sml.xml`, `sync_signals.py --check`, the tests above, and the le-panel fingerprint for the owner to record.

## Owner gate

Pick one: (a) Scheme A, `Mast <track> End` (recommended); (b) Scheme B, `Mast <odd switch>X[A|B]`; (c) Scheme C, `Bumper <track>`; (d) another scheme.
