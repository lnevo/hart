# Not pending

Two states, kept apart.

- **Parked**: set aside to revisit. Kept off every to-do and what's-left list, and not raised or reported. Only the owner unparks an item; an agent never does.
- **Pending**: waiting to go, or paused. Listed on what's-left, each with its reason.

The `whats-left` skill reads this page: it drops every parked item and lists every pending one with its reason. Add a row when the owner parks something ("never list this") or says an item waits; chat memory is not shared between sessions, this page is. When a pending item starts, delete its row.

## Parked: features

| Item | Rule | Recorded instead | Owner date |
|------|------|------------------|------------|
| Entry/Exit (NX), the stock Dispatcher System, the USS CTC machine | Never list as a to-do. Unparking is the owner's call. | `jmri/layouts/hart/parked/`, `archive/code/parked/`, [`docs/parked/UNPARK.md`](../docs/parked/UNPARK.md) | 2026-11-17 |
| Warnings that come only from a parked element (launcher warnings on parked tables, refreshing `tables_parked.xml`, swapped USS icons, stale Digicon-era names in parked docs) | Do not fix or report as a finding; add to the unpark doc. | [`docs/parked/UNPARK.md`](../docs/parked/UNPARK.md) | 2026-11-21 |
| Occupancy lamps and station clusters on the Layout Editor panel | Part of the parked Dispatcher. Never list lamp placement as a loose end; do not fix, test-pin or rework it. A lamp-offset check is skipped with that reason, not loosened. | `jmri/layouts/hart/parked/` | 2026-11-21 |
| Five USS CTC redraw leftovers: masts 4RA, 4RB and 2L facing differently from the CATS desk; signal icons over the OS jewel edge at switches 7, 23a and 33; six pairs of touching jewels; the Windows apply skipping the Start Up retarget with a warning when no Python is found; the permission-mode notice | Accepted as they are. Never list as pending; revisit only if the owner raises one. | `FACING_EXCEPTIONS` in `test_ctc_signal_heads.py`; [`docs/parked/UNPARK.md`](../docs/parked/UNPARK.md) | 2026-11-11 |
| The old Dispatcher "facing direction inverted" story | It was a wrong setting, not a stock bug or a mast issue. Keep it off the site and guides. | History only in [`STATUS_LOG.md`](../archive/history/wiki/STATUS_LOG.md) | 2026-11-12 |

## Parked: decisions not to re-raise

| Item | Rule | Recorded instead | Owner date |
|------|------|------------------|------------|
| New cars and locomotives to photograph or take in (intake) | Never list as outstanding or backlog; the owner starts intake when ready. | Runbook in [`pipelines/intake-stages.md`](pipelines/intake-stages.md) | 2026-11-09 |
| Periodic LCOS subscription replay proposal (event 125) | Dropped. Never list or revive from old docs; check the archived `STATUS_LOG.md` before moving old open items into live pages. | [`STATUS_LOG.md`](../archive/history/wiki/STATUS_LOG.md) | 2026-10-31 |
| Camera car identification (OCR plus image comparison) | Written up, never a to-do. Pick up only when the owner raises it. | [`archive/history/docs/ops/CAMERA_CAR_ID.md`](../archive/history/docs/ops/CAMERA_CAR_ID.md) | 2026-11-16 |
| Web server move leftovers: deleting the old server's final snapshot, the panel's own certificate, mail for one of the other hosted sites, a cloud budget alarm (names in the owner's private notes) | The move is closed. Never list these as pending; take one up only if the owner raises it. | private notes | 2026-11-23 |
| JMRI 5.19.2 (the test release with the MQTT race fix) and removing the MQTT overlay | Never list as waiting or pending. The hosts move to the 5.20 production release, a while off; the overlay goes then. | [ADR-034](decisions/ADR-034-jmri-mqtt-race-overlay.md) | 2026-11-27 |
| The clinic's venue ("From One Chat to a Crew") | Never list as pending or an open owner decision; the owner books it. | [`projects/future-directions.md`](../archive/history/wiki/projects/future-directions.md), E | 2026-11-28 |
| A pipeline-map check that flags hovered lines lighting 50 or more boxes (untagged hubs, side links or runners) | Built only if the map gets noisy again. Never list as pending. | None; the hover stop rules are in `factory/repo/pipeline_map_layout.js` | 2026-11-22 |
| CATS label edge cases from the schematic-maps plugin (title fallback row, `trim_columns`, `--band` page prefs, two window validators, `--window` alone) | Nice-to-have. Never list; take up only if the owner asks or a desk hits one. | None; not tracked | 2026-11-18 |
| `signal_coordinator.py` blocking `runOnLayout` (the 30 s bulk-set timeout cannot fire live) | Accepted. Never list; revisit only if a hang is actually seen. | None; not tracked | 2026-11-20 |
| Scale track and OS 7 detector gap (23 cm of Scale on OS 7's detector) | Matters only for speed profiling. Never list as a follow-up or mismatch; never suggest moving the rail gap. | Level unification step 5 in [`level-unification-handoff.md`](../archive/history/wiki/projects/level-unification-handoff.md) | 2026-11-20 |
| Diamond P&OC herald on the Railroads 2000-2008 lineage card | Kept by the owner's choice. Do not flag it as an error or propose a wordmark. | None; not tracked | 2026-11-12 |
| Link card for the speed-runs article on the AI hub page | Rejected. Do not propose hub cards for single articles or list this as a website item. | The article is linked from the Locomotives topic only (`www/ai/speed-runs.html`) | 2026-11-18 |
| MRE Electrical SOQ | Submitted and frozen, and out of the pipeline (owner, 2026-11-22). Never rebuild, refill or "tidy" it or its inputs, and never list its build as broken. Evaluator changes are one-off hand edits, noted in `docs/ap/electrical/README.md`. Its tests were removed and nothing builds or tests it (owner, 2026-11-25); its frozen check and ruling R49 were retired and its source archived (R49 withdrawn 2026-12-15). The layout documentation page is maintained on its own and follows the live data. | [`docs/ap/electrical/README.md`](../docs/ap/electrical/README.md) | 2026-11-15 |
| LCOS mimic publishing fake feedback on the Pi's live broker | Accepted. Never list as a risk or loose end; do not propose a separate broker for the owner's environments. | None; not tracked | 2026-11-12 |
| Site wording about JMRI and CATS | Say they are stock installs as plain fact. Never "almost stock", and no sections that defend the approach. | None; a writing rule | 2026-11-12 |
| Helix-top intermediate signals (A75/B75) | Dropped; the home signals at 127 and 131 (129 and 135 before the 2026-11-19 renumber) govern the helix. Never list or re-propose them. | [ADR-024](decisions/ADR-024-signals-by-rule.md) (ADR-031 superseded) | 2026-11-19 |
| The Main West turnback (AnyRail draft 3) | Dropped and its branch deleted. Never propose it again. | [ADR-026](decisions/ADR-026-anyrail-5-3c-master-plan.md) | 2026-11-20 |
| Further Layout Editor text-size steps (condensed-font metrics, helix label size, step C3) | Dropped after step C1 and the 14 px station names shipped (#898). The topic is closed; never list or propose it. | None; not tracked | 2026-11-21 |
| Stock JMRI and CATS operating risks (MQTT startup race, CATS load risk) | Leave out of any "what is pending" answer. They are standing notes, not open work. | [`MQTT_STARTUP_RACE.md`](../docs/jmri/MQTT_STARTUP_RACE.md); Load safety in [`HART_DIGICON_SYSTEM.md`](../docs/ctc/HART_DIGICON_SYSTEM.md) | 2026-11-01 |
| CPython repo tools in `jmri/layouts/hart/scripts/` beside the Jython scripts JMRI runs (19 of 39 files on 2026-11-23) | Leave them there; do not propose moving them. | Architecture review of 2026-11-23 (`archive/history/wiki/STATUS_LOG.md`) | 2026-11-23 |
| An audit that a Jython script never imports `hartlib` | Not needed; do not propose it. The rule stays in AGENTS.md and the scripts' comments. | Architecture review of 2026-11-23 (`archive/history/wiki/STATUS_LOG.md`) | 2026-11-23 |

## Pending: waiting to go

Listed on what's-left under Pending, each with its reason. Not next; do not raise the follow-up lists in what's-next answers.

| Item | Waiting for | Recorded in | Owner date |
|------|-------------|-------------|------------|
| Operations Pro build follow-up (R1-R8, plugin fixes P1-P19) | A side project: no start date; the owner starts it when ready. | [`docs/ops/OPSPRO_FOLLOWUP.md`](../docs/ops/OPSPRO_FOLLOWUP.md); Open work in [`home.md`](home.md) | 2026-11-21 |
| Speed matching follow-ups (decoder read-back, loop 2 lap survey) | A future goal: no start date. | Open work in [`home.md`](home.md); [`projects/speedmatching.md`](../archive/history/wiki/projects/speedmatching.md) | 2026-11-21 |

## Parked: watch-only items

| Item | Rule | Recorded instead | Owner date |
|------|------|------------------|------------|
| Power districts and terminal blocks (the empty Power District column in the LCOS inventory, the unverified `docs/wiring/terminal_blocks.md`) | Not important for now. Never list them as data gaps or to-dos in the data-masters work. | None; not tracked | 2026-11-25 |
| Pi LCC serial write timeouts right after PanelPro shutdown | Ignore. Report LCC serial trouble only if it shows while JMRI runs, or if a shutdown hangs and needs a kill. | None; not tracked | 2026-11-12 |
| WiThrottle "null readLine()" warnings on the Pi every 5 minutes | From the Mac's own netmon.py cron (outside the repo) probing port 12090; harmless. Never list or chase it. | None; not tracked | 2026-11-27 |

<!-- ready2 trial, closed unmerged -->
