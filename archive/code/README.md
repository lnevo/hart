# Retired code

Scripts and tools that were taken out of use. Nothing here runs, and the paths inside them are the ones they had when they ran, so most would fail if started from here.

| Folder | Was |
|---|---|
| `anyrail-prototype/` | The first AnyRail plan reader, from `tools/anyrail/prototype/` |
| `ap-electrical/` | The electrical drawing and SOQ build scripts and the SOQ source (`soq.html`, `soq.css`, since 2026-12-15), from `docs/ap/electrical/`; kept as a reference for a future AP certification |
| `benchwork-docs-scripts/` | The main-level and staging-level drawing scripts, from `docs/benchwork/` |
| `benchwork-tools/` | Helix, main-level and station-map 3D generators, from `tools/benchwork/` |
| `card-pipeline/` | Car-card scripts that `bin/cars` replaced, from `ops/hart-ops/card_pipeline/` |
| `cats-scripts/` | Old CATS desk builders (Digicon, CP panels, West Yard sheets) |
| `f-root-review/` | The local review desk for the old Desktop files, from `www/` |
| `jmri-scripts/` | Old JMRI scripts for the linear layouts and the hart panel |
| `mqtt-scripts/` | `sync_mqtt_turnouts_from_fb.py`, which published retained turnout state from the FB sensors and skipped Switch 7, 9, 11 and 13 as not FB-driven; those are wired now; from `tools/mqtt/`; retired 2026-12-15 |
| `nexttrain-dispatcher/` | The NextTrain dispatcher workbook export |
| `parked/` | The parked Entry/Exit, Dispatcher System and USS CTC scripts and notes, from `jmri/layouts/hart/parked/`, `jmri/layouts/hart/scripts/reconcile_dispatcher_stations.py` and `jmri/scripts/generate_nx_pairs.py`; archived 2026-12-13 (and on 2026-12-22 the USS board generator `gen_ctc_track_plan.py` with `ctc_plan_edit.py`, `ctc_plan_icons.py`, `ctc_plan_xml.py`, `uss_switch_only_columns.py`, `layout_facts_uss.py` and their tests, audit Q2 A), with the revival guide in `docs/parked/UNPARK.md`. The data (`tables_parked.xml`, traininfo, CTC icons) stays in `jmri/layouts/hart/parked/` because the build and the checks read it (`hartlib.layout.parked`) |
| `pi-os/` | The Pi's trixie SD card image build and the Wi-Fi watchdog file, from `tools/hosts/pi-os/`, with `PI_OS_REBUILD.md` from `docs/hosts/`; archived 2026-12-13 (the watchdog is on the Pi already, no deploy ships from here) |
| `roster-sync/` | The DecoderPro roster copy from the Pi to the Mac and Windows and its helpers, from `tools/hosts/`; retired once the repo held the roster master (ADR-039) |
| `schematic-experiments/` | A one-band schematic solver experiment |
| `speedmatching/` | Speed-match and profile scripts, from `docs/jmri/speedmatching/` |
| `sts-seed/` | `apply_hart_seed.sh`, the hart-ops wrapper that ran the sts-helpers seed generator, and `sts_helpers_root.sh`, which found the sts-helpers checkout for it, from `ops/hart-ops/bin/`; retired with the STS seed on 2026-12-09 |
| `status-split/` | The one-time STATUS.md to `wiki/status/` split (ADR-038) and its test, from `tools/ops/` |
| `tables-scripts/` | Two old tables.xml scripts |
| `trim-catches/` | The repo-trim catch count (`trim_catches.py`: catches per check step from GitHub runs; `trim_factory.py`: criterion 14, which steps to retire) and their tests, from `factory/audit/`; kept for a recount, retired 2026-12-22 (audit Q10) |
| `waybill-wb001/` | The HART-WB-001 spot waybill deck: `generate_waybill_cards.py`, `waybill_data.py`, `waybill_deck.py`, `waybill_sheet.py`, the card template `card_template_waybill.py`, `hartlib.waybills` (as `hartlib_waybills.py`), their tests and goldens (kept for reference; not collected and cannot run from here), from `ops/hart-ops/card_pipeline/`, `ops/hart-ops/tests/` and `tools/hartlib/`; retired by data review ruling 4 (2026-11-28) |
| `wiring-refresh/` | The wiring workbook refresh scripts, from `tools/wiring/` |
