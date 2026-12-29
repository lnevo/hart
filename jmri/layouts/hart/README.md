# Layout: hart

**Status:** Next-gen HART panel (phases 0–2) — naming + cleanup from linear6.

**SoR:** [`archive/history/wiki/projects/hart-panel.md`](../../../archive/history/wiki/projects/hart-panel.md) · ADRs 001–003

## Principles

- **Name:** `hart` · `export JMRI_LAYOUT=hart`
- **Connectivity / positions:** from the AnyRail panel (`anyrail/hart.xml`)
- **JMRI config:** `output/tables.xml` is the one tables file (ADR-008)
- **Public names:** [ADR-005](../../../wiki/decisions/ADR-005-public-equipment-names.md) master `data/devices_field.csv` and `data/devices_generated.csv`
- Do **not** run `fit_panel_height`, `fit_panel_canvas`, or `polish_layout_geometry` (archived in `archive/code/jmri-scripts/`) unless explicitly asked

## Bootstrap

The hart layout was bootstrapped once from the AnyRail panel; that script is kept for history at `archive/code/jmri-scripts/bootstrap_hart_from_linear6.py` and is not re-run, because `tables.xml` now carries later JMRI work. A new level or panel goes through the schematic pipeline ([`wiki/pipelines/schematic-panels.md`](../../../wiki/pipelines/schematic-panels.md)); the AnyRail pipeline it replaced is history ([`archive/history/wiki/pipelines/jmri-anyrail.md`](../../../archive/history/wiki/pipelines/jmri-anyrail.md)).

For the complete live configuration, deploy/load **`output/tables.xml`**. It
contains the Layout Editor and native SML. The Dispatcher System, Entry/Exit (NX) and USS CTC data are parked since the helix-join release (November 2026) and kept in `jmri/layouts/hart/parked/` (their scripts are in `archive/code/parked/`).

| Path | Role |
|------|------|
| `anyrail/hart.xml` | Geometry source snapshot |
| `output/tables.xml` | The one tables file: Layout Editor + SML. JMRI loads it and deploy ships it |
| `data/devices_field.csv`, `data/devices_generated.csv`, `data/devices.columns.csv` | The device master for all three levels, two files merged into one view (`hartlib.layout.devices`, ADR-029 amendment): the owner's cells (field) and every row the builders make (generated), one row per device with its public name (`user_name`), JMRI names, wiring and DCC address; the column dictionary describes every column and which file holds it |
| `data/switches.csv`, `data/switches.columns.csv` | Every level's switches, one row per OS block (lower level) or switch half (main and upper): closed and thrown legs, hand and where it comes from (plan or owner), a local switch's area, and the lower level's Layout Editor turnout, CATS inversion and USS CTC lever; the column dictionary describes every column (`hartlib.layout.railroad_facts.read_switch_rows`, ADR-021) |
| `data/mast_cells.csv` | Per mast: its cell on the USS CTC board's grid (the USS CTC machine is parked; the data is kept for unparking) and its icon (read by the archived `gen_ctc_track_plan.py`); `edge`, `sig_location`, `sig_orient` are the hand-wired CATS desks' lamp placement (`check_layout_facts.py` reads them) |
| `data/uss_board_cells.csv`, `data/uss_board_plants.csv` | The USS CTC board's grid (each cell's track, label and block edges) and its switch plant cells, frozen from the hand-wired CATS desk on 2026-11-15, kept while the USS CTC machine is parked; their readers (`gen_ctc_track_plan.py`, the USS part of `check_layout_facts.py`) are in `archive/code/parked/` |

## Maintenance scripts

```bash
python3 jmri/scripts/check_hart_phase02.py
python3 jmri/layouts/hart/scripts/audit_panel_contracts.py
PYTHONPATH=tools/hartlib/src python3 -m hartlib.layout.devices check   # the device master and the files it generates agree

```

Visual scripts patch `output/tables.xml`.

**Parked:** the Dispatcher System, NX and the USS CTC machine (see [`jmri/layouts/hart/parked/README.md`](parked/README.md), which
also lists the scripts that serve them). When the Dispatcher System was parked it had 12 stations (since 2026-11-12):
Track East Lead (button "East End"), K-1, K-2, McKees Rocks, McKeesport, Scale, Barn, EH-1–3, W-1 and W-2, with
187 transits and 374 HEAD_AND_TAIL traininfo. Its operator guide,
[`dispatcher/DISPATCHER_GUIDE.md`](parked/dispatcher/DISPATCHER_GUIDE.md), applies again on unpark.

Layout Editor interaction layers are reserved as follows: signal icons level 9,
yard-ladder controls level 10, future track-side NX controls level 11, and
compact Dispatcher station status/command pairs level 12 beside their station
blocks.
Signal masts use JMRI's native AAR artwork at 1:1 icon scale. Duplicate
`Block n-n` occupancy sensor dots are intentionally omitted from the monitor;
the sensor beans remain available to Dispatcher, CTC, and signaling logic.

## CATS CTC

See [`cats/README.md`](../../../cats/README.md) and ADR-004. Layout Editor panel name is **HART**.

## Phase scope

| In (0–2 + continue) | Later |
|---------------------|--------|
| Register layout, naming, purge unused internals | Full SML in JMRI |
| OS / CP documentation + label hierarchy | NX Entry/Exit |
| Git + wiki SoR | NextTrain push / Pi cutover |
| CATS scaffold + Brick Designer guide | Live CATS interlocking |
