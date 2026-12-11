# ADR-005 — Public equipment names (switch / signal / track)

- **Status:** Accepted (CTC-number convert + SML Discover + NX Discover 2026-08-27). Amended 2026-11-20 by ADR-029: see the note below the context
- **Date:** 2026-08-20
- **Deciders:** lnevo
- **Amends:** [ADR-002](ADR-002-naming-contract.md) — **Barn** is Switch 7 / 7b; **West Yard** is the yard at Brick; signal names are numbers with `Mast`/`Head` prefixes; plates **W-1 / W-2**, **S-R** (run-through) and **S-1…S-4**, **EH-1 / EH-2 / EH-3**

## Context

Public names grew as geographic sentences (`West Yard West East Main Ext`) because West Yard was the first CATS plant drawn well. Switch numbers 100–119 are already the railroad. MQTT system names (`M2T408`, `IH438`) are hardware and must stay.

> **Amended 2026-11-20 by ADR-029.** The mapping source of record is `jmri/layouts/hart/data/devices.csv`. A rename is made in a row's `user_name`; `public_name_map.csv` was retired (R9e): its hardware, DCC, control point and wiring comment sit in the `pnm_` columns of `devices.csv`. The alias history (the `current` != `proposed` rows) is dropped, and `apply_public_names.py`, `apply_public_names_tree.py` and `sync_public_name_map.py` are retired with it. The sections below record how the names were first applied.

> **Amended 2026-11-22 (owner, PR #950):** bean comments in `tables.xml` read data first. A mast names East or West after its place, a wired head carries its mast's place before its node, and a block's detector leads (`Block 1-1 / M2S100; …`).

## Decision — one grammar

| Kind | Pattern | Example |
|------|---------|---------|
| Switch | `Switch <n>` | `Switch 1` (CTC odd; DCC stays old number in comment) |
| Switch OS block | `OS Switch <n>[a\|b]` (occupancy `BS Switch <n>`) | `OS Switch 1`, `OS Switch 7b` |
| Track body | `Track <Name>` | `Track Scale`, `Track S-R` |
| Occupancy sensor | `BS …` (comment `Node: 4 Block: 1`) | `BS Switch 3`, `BS S-R` |
| Main between CPs | `Track <west>–<east>` | `Track Brick-Plane` |
| Yard track | `Track` + plate | `Track W-1`, `Track S-3`, `Track EH-1` |
| Stub | `Track` + letter-number | `Track W-1` (2026-11-07: Princess names swapped, see ADR-017) |
| Signal mast | `Mast <n><L\|R>[A\|B]` or `Mast` + 4-digit field | `Mast 8LA`, `Mast 2L`, `Mast 2035` |
| Signal head | `Head` + mast, or + ` Top` / ` Bottom` | `Head 2L Top`, `Head 2035` |
| Feedback | `FB Switch <n> N\|R` | `FB Switch 1 N` |
| LCC switch alias | `DCC Switch <n>` | `DCC Switch 1` (`MTT100`; same FB as MQTT `Switch 1`; comment omits DCC) |

**L** = westbound (USS signal lever Left). **R** = eastbound (Right).  
**A/B** only when that lever lists two masts.  
**Numbering:** switches are odd, signals even; a signal at Switch *n* is Mast *n*+1. Hidden bumper masts (virtual masts at buffer stops) are outside it: `Bumper <track>`, the track they end less `Track ` (`Bumper W-1`, `Bumper 101 Spur 1`; owner ruling 47, 2026-11-29, ADR-024). The four-digit Princess field signals (2035 / 2036, absolute permissive block) are outside it by owner choice.  
Princess balloon intermediates: field **2035** (was 120L) and **2036** (was 120R).

## Live inventory (2026-08-27)

CTC-number convert applied to `output/tables.xml` / `hart_prod.xml`. Live userNames match the device-map grammar (`Switch 1`, `Mast 2L`, `OS Switch 1`, `Track S-R`, `BS McKees Rocks`, `Mast 2035`/`Mast 2036`). Occupancy lookups (`occupancysensor`, LE/USS jewels) use `BS …`; occupancy comments are `Node: 4 Block: 1`. MQTT turnout comments are `Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2` (LCC aliases omit DCC; it is in `systemName`). Heads are `Node: 4 Signal: 6 | OU: 3 Ports: 1,2,3` (pipe between OU groups on spills). Feedback is `Node: 4 Sensor: 3 | IN: 1 Ports: 1`. Mast comments are `Brick | Switch 1 | West` (CP plus the switch that lamp protects, then the way it faces; Princess intermediates stay CP-only). A wired head reads its mast's place first (`Plane | Switch 5 | Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3`). Track-block comments put the detector first, without the word occupancy (`Block 1-1 / M2S100; Princess balloon, Track K-1`), with live names (`Track Barn`, `Switch 7`); the data-first order is the owner's, 2026-11-22, written by `hartlib.tables_build` (the device master keeps `occupancy Block …` after the text). Dispatcher station blocks keep the `stop` contract. (Parked 2026-11-22 with the stations topic: no block comment carries `stop` today; [`docs/parked/UNPARK.md`](../../docs/parked/UNPARK.md).) USS CTC internals (`IS*:`) keep frozen systemNames; userNames are live (`CTC 1 lever`). CTC editor fields store those user names, because the editor’s combo boxes list display names and a system-name value falls through to the first sensor. Dispatcher MoveTo sensors are `MoveToTrack_<station>_stored`. MQTT `systemName`s and `ISNX:*` unchanged. Native SML re-Discovered 2026-08-27 (**33 sources / 93 dests**). NX re-Discovered same day (**39 pairs**, SML mode). CTC Logic smoke: 20 columns / 23 SIDI masts.

## Pre-convert baselines (2026-08-20 snapshot is git history)

Live recapture was **2026-08-26**. The baseline snapshots (`data/baselines/`) and `capture_public_name_baseline.py` were removed on 2026-11-25 (owner): tables.xml is built from the device master, which holds the names. Both stay in git history.

| Artifact | What it locks |
|----------|----------------|
| Stock Discover / Stage 1 in a sandbox, stored pairs vs the previous tables | native SML dests vs previous tables |
| `audit_panel_contracts.py` | working / deployment / standalone drift = 0 |
| `check_hart_phase02.py` | Phase 0–2 (public names are live `OS Switch 7b`) |
| `validate_cats_panel.py` | Live masters PASS |

After a rename: `systemName` columns identical; public strings follow the CSV `proposed`; occupancy comments stay `Node: N Block: M`.

## Mapping SoR

`jmri/layouts/hart/data/public_name_map.csv`, retired 2026-11-20 (ADR-029). The source of record is now the device master, `hartlib.devices`: [`devices_generated.csv`](../../jmri/layouts/hart/data/devices_generated.csv) and the owner's cells in [`devices_field.csv`](../../jmri/layouts/hart/data/devices_field.csv) (ADR-039); see the amendment at the top. This section records the file as it was.

Until its retirement, identity rows were `current` == `proposed` == live userName, with Device-map text in **`comment`** and a turnout's DCC address in **`dcc`** (from 2026-11-14; `hartlib.names` put it back as the comment's second group for JMRI). Historical alias rows kept pre-convert names. The file was rebuilt with `sync_public_name_map.py` (from the HART Device map canvas + live `tables.xml`), and a rename pass edited **`proposed`** on the live identity rows. A rename now edits a row's `user_name` in the device master. ADR-002’s `block_display_names.csv` is a live-name index, not the apply map.

## Attack (executed 2026-08-21)

Cutover from `public_name_map.csv` via `apply_public_names.py` (text-safe, longest-first). Hardware ids unchanged. CTC-number convert + SML Discover + NX Discover + CTC Logic smoke + `--pi --win` done 2026-08-27. Node 13 occupancy walk-down is done (EH-1/EH-3 MQTT channels stay swapped vs geographic labels). Do not change MQTT topics.

1. Walk-down node 13 (done: 1301=OS Switch 11, 1304=EH-3, 1305=EH-2, 1306=EH-1, 1307=OS Switch 9). Live map: `Block 13-7` / M2S1306 = EH-1, `Block 13-5` / M2S1304 = EH-3. Freeze the CSV.  
2. `apply_public_names.py` for beans that have **no generator**: JMRI `userName` on blocks / masts / heads in `tables.xml`, plus CTC SIDI / TRL dest strings already stored there. Turnouts already match.  
3. For generated panels: **change the script, then regenerate** — do not string-replace the output. USS diagram = `gen_ctc_track_plan.py`. CATS desks = `jmri/build/schematic/build_cats_panel.py` (`wire_digicon.py` archived 2026-11-18).  
4. Update look-up scripts and data CSVs (polish, validators, occupancy/signal CSVs) so they key on the new names.  
5. Re-discover SML (dests are mast userNames) and NX (`run_nx_discover.sh`; `ISNX:*` stays frozen).  
6. `check_hart_phase02.py` + `validate_cats_panel.py` + load PanelPro + Run CTC Logic.  
7. Deploy `--pi --win`. Do not change MQTT topics.

### Script / data inventory

**Missing — write at convert**

| Item | Job |
|------|-----|
| `jmri/layouts/hart/scripts/apply_public_names.py` | Read the CSV; replace `current` → `proposed` on JMRI `userName` only. Dry-run first. |

**Must update before any regenerate / re-wire (live)**

| Script | Hardcoded names |
|--------|-----------------|
| `gen_ctc_track_plan.py` | `SIGNALS` mast keys; lamp labels Track Scale / T6 / Track S-R / Track East Lead |
| `parked/polish_hart_layout_editor.py` | Reads positions from `--reference`; no hard-coded mast xy since 2026-11-18 |
| `add_digicon_le_signal_icons.py` | Archived 2026-11-18 (`archive/code/jmri-scripts/`) |
| `reconcile_dispatcher_stations.py` | Station `Track East Lead` (icon xy table removed 2026-11-18) |
| `audit_panel_contracts.py` | `Track East Lead` stop contract |
| `annotate_mqtt_sensors_and_dispatcher.py` | Section graph / transit comments (`Track East Lead`, `OS Switch 7b`). Removed 2026-11-14 (one-shot) |
| `panelpro_smoke_test.py` | Station list `Track East Lead` |
| `jmri/scripts/check_hart_phase02.py` | Requires `OS Switch 7b` |
| `parked/build_ctc_full_15col.py` | SIDI mast lists (unsafe to re-run until updated) |
| `wire_digicon.py` | Archived 2026-11-18 (`archive/code/cats-scripts/`); the desks are built by `jmri/build/schematic/build_cats_panel.py` |
| `apply_sml_cats_pairs.py` | Removed 2026-11-14; wrote nothing at the end |
| `validate_cats_panel.py` | Required `OS Switch 13` / `OS Switch 9` (was Track 13 / Track 9) |
| `build_hart_signal_heads.py` | Mast userNames |
| `sim_hart_train_mqtt.py` | Route step block names. Removed 2026-11-14 (its names were stale) |
| `lcos_mqtt_mimic.py` | Groups by live CP (`Brick`, `Barn`, `Engine House`); turnout keys `Switch 1` |

**Data CSVs (same strings as XML)**

| File |
|------|
| `cats/data/occupancy_bindings.csv` (removed 2026-11-25; the device master holds the CATS blocks) |
| `archive/data/wiring/signals/signal_mast_plan.csv` (archived 2026-11-21) |
| `jmri/layouts/hart/output/signal_head_plan.csv` (moved 2026-11-21) |
| `jmri/layouts/hart/data/wiring.csv` (was `docs/wiring/signals/signal_wiring.csv`, folded in 2026-11-21) |
| `cats/data/jmri_devices.csv` (removed 2026-11-14) |
| `cats/data/plants_from_hart.csv` (removed 2026-11-14) |
| `jmri/layouts/hart/data/block_lengths.csv` |
| `jmri/layouts/hart/README.md` |

**Guides after convert:** `jmri/layouts/hart/parked/ctc/DISPATCHER_GUIDE.md`, `docs/ctc/DISPATCHER_GUIDE_CTC.md`, `jmri/layouts/hart/parked/dispatcher/DISPATCHER_GUIDE.md`. Other `docs/ctc/*` as needed.

**One-shot — do not re-run; leave or comment-only**

`revert_barn_ladder_signals.py`, `build_ctc_brick_plane.py`, `build_ctc_east_end_princess.py`, `compose_hart_sheet_west_yard2_*.py`, `patch_ctc_locking.py` (TRL dests already new Princess names; comments only).

**Do not convert**

MQTT `M2T*` / `M2S*` / `IH*` / `IF$shsm`, occupancy sensor userNames (`Block 13-5`), FB userNames (`Switch 13-1 FB N`), CTC `IS*:`, status history (`archive/history/wiki/STATUS_LOG.md`). Station label **West Yard** on the CTC gold band stays (the yard, not a CP).

## Consequences

Dispatchers say “code 117 Reverse, 117 Left” and see **Mast 8LA** / **Mast 8LB**. Maintainers still find hardware as `Block 13-3` / `M2T1308` / `IH1337`.
