# Pipeline clarity (2026-12-11)

Status: planning. Starts after the Windows build work is done and this plan is finished.

The owner asked the advisor (Fable) for a first impression of what would make the architecture, and our view of it, simpler and clearer. Two further advisor passes followed: one on the architecture (domains, overlapping pipelines, dead code) and one on the map page and the pipeline pages, read as a first-time reader would. Their findings are added here before the lanes are written.

## First impression (advisor, 2026-12-11)

The map's lanes don't follow ownership. About 221 of 924 boxes sit in a lane other than their owning domain (`factory/pipeline/map/domains.toml`), 120 of them in `extras`. 806 of the boxes and 1,544 of 2,058 links are written by hand in about 9,450 lines of TOML, although slim-down chose "built from the code, not kept by hand" ([slim-down](slim-down.md)).

1. **Lane = owning domain; `extras` retired.** `lane(box) = domains.owner(box.path)`; a box with no path (`host:`, `ext:`, `human:`) names its domain. `factory/pipeline/map/extras.toml` (1,120 lines) is split among the lanes. The drawing will move.
2. **Script boxes and links generated from the code.** Hosts, people, outside systems and descriptions stay hand-kept. Example of drift: `factory/pipeline/map/hosts.toml` links `tools/hosts/panel_window_sizes.py` to `tables.xml` with the label "reads", so the map can show it as a writer of the one tables file. Not yet checked: whether `factory/audit/traced.py` can supply reads for scripts outside `check.sh`.
3. **One pipeline index built from the map.** `wiki/pipelines/README.md` is a third list beside the 7 domains and the 10 presets, with gaps in its numbering, two retired rows and stale status (speed matching says Parked; [the project](speedmatching.md) is done). Presets get a `page` key and the table is built from them.
4. **Parked code in one folder.** 30 parked boxes, most in `jmri/layouts/hart/scripts/` beside live scripts; four of them still read `tables.xml`. The folder, `jmri/layouts/hart/parked/`, becomes the status.
5. **Trim `wiki/pipelines/schematic-panels.md`.** Its per-row sections restate the 17 steps in `factory/pipeline/panels.toml`; keep the input layers and decisions. Judged from the headings only.

## Owner's choices (2026-12-11)

- **Lanes:** one lane per owning domain; `extras` goes.
- **Core and `archive/`:** a thin Core lane; archive boxes are not drawn.
- **Hand-kept share:** script boxes and links generated from the code; hosts, people, outside systems and descriptions hand-kept.
- **Parked scripts:** moved to `jmri/layouts/hart/parked/`.

## Architecture pass (advisor, 2026-12-11)

Keep the seven domains, with one rule added: a file has one owner, and only its owner writes it. For every file box, its owner in `domains.toml`, its map lane and the owner of every script that writes it are the same; other domains reach it only through `publishes`. A failure is fixed by moving the script or reassigning the path, never by an exception. Hosts, people and outside systems are exempt. Today 35 write edges cross domains. Six boundaries hold; Wiring doesn't, because its masters belong to Layout and its runtime to Control.

Writes that cross domains today, for example:

| File | Owner | Written by |
|---|---|---|
| `jmri/layouts/hart/operations`, `roster` | Layout | Ops (`bin/cars`, `pull_ops.sh`, `pull_roster.sh`) |
| `www/data/crew.json`, `fleet-gallery.json` | Site | Ops |
| `docs/ctc/history` | Wiring | Site (`tools/ctc_history/film*.py`) |
| `docs/ops/schematic-system-draft.*`, `docs/ops/stations` | Ops | Layout (`publish_draft.py`) |
| `sml_resolved.json` | Layout | Wiring (`docs/wiring/scripts/sml_snapshot.py`) |
| `docs/jmri/TRACK_LENGTHS.md` | Wiring | Layout |
| `jmri/resources/jmri-web/mimic/mimic_layout.json` | Layout | Control |

`tables.xml` passes: its two writers, `build_tables.py` and `template_edit.py`, are both Layout, once the reversed `panel_window_sizes.py` link is fixed.

1. **Writer-owns check** in `factory/audit/check_boundaries.py`, with a starting list of exceptions that may only shrink. About a day; each fix after that is a lane.
2. **Wiring re-scoped to Documents,** a reader that builds documents and owns no master. Its lane draws 30 Layout files and 14 Control files today. `sml_snapshot.py` moves to Layout. About half a day.
3. **Ops and Layout given the folders they write.** Ops owns `jmri/layouts/hart/operations` and `roster`; Layout owns `docs/ops/schematic-system-draft.*` and `docs/ops/stations`. Runtime paths don't change (ADR-044 decision 8). Removes 8 crossings. About half a day.
4. **Layout fact checks moved out of Factory and merged.** About ten checks parse the same masters (`tables.xml` and the device CSVs) from four folders: `phase02`, `panel-contracts`, `sml-invariants`, `wiring-crosswalk`, `layout-facts`, `railroad-facts`, `devices`, `devices-one-path`, `digicon-disabled`, `parked`. They become one Layout runner with one parse. The advisor compared their inputs, not their assertions. 2–3 days.
5. **One writer for site data, the site build.** Ops, Layout and Wiring scripts write `www/data/*` and `www/behind` directly (15 edges). Each publishes in its own domain and `www/scripts/site_views.py` builds the site copy, as ADR-036 already does for `tables-browser.json`. About 2 days.
6. **Parked features in one place.** 26 parked scripts are still in `jmri/layouts/hart/scripts`; `jmri/layouts/hart/dispatcher` holds 377 tracked files and the CTC folder 72. About a day.
7. **Deletion of `archive/` (the owner decides).** 605 tracked files (code 182, data 286, history 136). Nothing runs them; git keeps their history. Live code cites `archive/history/` pages in comments, and CI only excludes the folder.
8. **Speed matching in one home.** 33 boxes under `jmri/layouts/hart/scripts/speedmatch` write into Wiring (`docs/jmri/speedmatching`) and Site (`www/data/speedmatch`); their outputs get one Layout folder. About a day.

Deploy is fine as it is: one entry, `sync_hart_package.sh`, over ordered steps in `tools/hosts/deploy/`.

Open questions for the owner, recommended first:

1. Wiring domain: (a) re-scoped to Documents, a reader only; (b) folded into Layout, leaving six domains; (c) left as it is.
2. `archive/`: (a) delete `code/` and `history/`, keep `data/`; (b) delete it all; (c) keep it.
3. Parked dispatcher and USS data (449 files): (a) kept under `parked/` so it can be unparked; (b) moved to `archive/`; (c) deleted.
4. Operations Pro and roster folders: (a) Ops owns them in `domains.toml`; (b) Layout owns them and the Ops pull scripts move to Layout.
5. Layout fact checks: (a) one Layout runner; (b) moved without merging; (c) left in Factory.

Not checked by the advisor: whether the fact checks overlap in what they assert, whether `jmri/**` splits without overlapping globs, and whether anything live needs `archive/` (taken from its README). This session found no code that runs from it, but 41 pages in `wiki/`, `docs/` and `AGENTS.md` link into `archive/history/` (finished projects, superseded ADRs), so deleting `history/` would break those links.

## Map and pages pass (advisor, 2026-12-11)

A first-time reader can find what writes `tables.xml` on the map but not in the pages, can't find a pipeline by name on the map, and can't see parked boxes unless they open the filters. Proposal: one `[[preset]]` in `factory/pipeline/map/presets.toml` is the single record of a pipeline (label, `page`, `kind` = pipeline, tool or reference, focus, main line). Status is computed from the boxes (parked if the focus box is parked, part parked if any line box is, otherwise live), and pages carry no status line or pipeline number. A check fails on a page without a preset or a preset without a page. The index and pages link to the map as `#focus=<id>&line=1`.

1. **A preset for every pipeline, and the index built from them.** There are 10 presets and 20 pages. 13 pipelines have no preset, and 4 presets (tables.xml, Device master, Operations, Agent docs) have no page.
2. **Pages and map linked both ways.** Today no page links to the map and no box names a page. The map opens on seven lanes and a 10-step tour with no pipeline names in view. Code: `factory/repo/pipeline_map_view_lanes.js`.
3. **What the pages say about `tables.xml` fixed.** The map and ADR-029 say it is generated, but `switch-facts.md` says "JMRI owns `tables.xml`", `public-names.md` says "while PanelPro owns that file", and `uss-ctc.md` and the lead of `native-sml.md` say the same. Also the reversed `panel_window_sizes.py` link (first impression, item 2).
4. **Parked shown on the map.** The 30 parked boxes are hidden until Filters > status is ticked. A "Parked" entry is added under Start.
5. **`speed-matching.md` rewritten.** It still says "Status: Parked", synthetic profiles, "adapt for HART"; `dispatcher-system.md` repeats the synthetic claim.
6. **Restated steps cut from `schematic-panels.md`** (about 7,600 words; its 17-row Run table restates `panels.toml`) and from `wiring-docs.md`. Build the table from the manifest's `desc` or link the preset.
7. **Car pages merged.** `car-cards.md` (25 lines) goes into `car-workflow.md`; `intake-stages.md` still opens with a 2026-11-12 "convert first" banner; `switch-facts.md` becomes a reference page.
8. **`wiki/platform.md` trimmed.** Its `extras` and Core lines go stale with the owner's choices, and "Home today" restates the manifest.

Open questions for the owner, recommended first:

1. Retired pages such as `jmri-anyrail.md`: (a) move to `archive/history/wiki/pipelines/`, a deletion from the live folder; (b) keep with a hand-written status; (c) a one-line stub.
2. Tools and reference pages (twin, mimic, switch facts): (a) same index with a `kind` column; (b) a separate folder; (c) leave.
3. Pipeline numbers (gaps, no 10): (a) drop them and cite pipelines by name; (b) renumber; (c) keep.
4. Speed matching status: (a) live, with the two leftovers noted; (b) done and archived; (c) parked.
5. Intake "convert to the plugin first" banner: (a) still true, kept as a note; (b) done, removed.

Not checked by the advisor: the viewer clicked through past the opening view, page-by-page comparison with `checks.toml`, all of `intake-stages.md` and `schematic-panels.md`.

## Lanes

To be written once the owner answers the ten open questions above.
