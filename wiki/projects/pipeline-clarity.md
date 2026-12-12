# Pipeline clarity (2026-12-11)

Status: done (2026-12-12)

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

Plan change, 2026-12-11: the map has 594 script boxes; we fold Factory by default with dive-in, audit the lone scripts, merge small Factory scripts (P-10 to P-12). P-3 scope: import links from code, file links hand-kept with a staleness check.

Answers to the passes' open questions (2026-12-11):

- **Wiring:** re-scoped to a Documents domain that reads masters and builds documents; `sml_snapshot.py` moves to Layout.
- **`archive/`:** kept as it is and left off the map (no archive boxes).
- **Parked dispatcher and USS data:** moved under `jmri/layouts/hart/parked/`.
- **Operations Pro and roster folders:** owned by Ops in `domains.toml`; runtime paths unchanged.
- **Layout fact checks:** one Layout runner with one parse; Factory keeps repo-wide checks only.
- **Retired pipeline pages** (`jmri-anyrail.md`): moved to `archive/history/wiki/pipelines/`.
- **Tool and reference pages:** in the same index, with a `kind` column.
- **Pipeline numbers:** dropped; pipelines are cited by name.
- **Speed matching:** live, page rewritten, the two leftovers noted.
- **Intake banner:** the owner isn't sure whether the plugin conversion happened; the lane checks and reports before changing the banner.
- **Speed matching showcase:** ends at the roster (`write_profile.py` → DecoderPro roster → `pull_roster.sh` → `jmri/layouts/hart/roster`).
- **Missing map edges:** the three are added before the presets.
- **Showcases 7 and 8:** a short page each in `wiki/pipelines/`.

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
6. **Parked features in one place.** 26 parked scripts are still in `jmri/layouts/hart/scripts`; `jmri/layouts/hart/parked/dispatcher` holds 377 tracked files and the CTC folder 72. About a day.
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

## Showcase pipelines for the next map (advisor, 2026-12-11)

The owner noted that the first presets under Start (Schematic, Layout Editor, tables.xml, CTC desk) are nearly the same chain; they share three to five boxes each. Proposal: eight showcases that share at most two boxes with each other (the site ship tail aside), each running from a person or outside system to a host or output, every box on them live.

| # | Showcase | Why it is interesting | Main line |
|---|---|---|---|
| 1 | Track plan to dispatcher's desk | One drawing becomes the CATS desk | today's CTC desk preset |
| 2 | An operating session, saved | Live state comes back from the Pi into git | today's Operations preset |
| 3 | Car photo to car card | A photo becomes a printed card | today's Car cards preset |
| 4 | Speed matching | A loco timed on the real layout becomes a public page | `step_runner.py` → Pi speed logs → `dashsources.py` → `export_site_runs.py` → `www/data/speedmatch` |
| 5 | Signals proven in a twin | A second JMRI checks every signal route and feeds the mast sheets | `tables.xml` → `tools/signal_twin/` → `sml_snapshot.py` → `sml_resolved.json` → `lcos_head_rules.py` → `www/data/lcos-sheets.json` |
| 6 | Live signal bus | Firmware, radio, the Windows box and the broker | owner → `external/lcos-bridge` → Windows → broker → Pi |
| 7 | Crew sheets to the website | Ops data reaches visitors | crew master → `build_crew_json.py` → `www/data/crew.json` → site build and ship → visitors |
| 8 | The factory watching itself | Agent lanes and report cards become the status page | `factory/agent/lanes.py` → `factory/status/` → site ship → visitors |

Today's presets: Layout Editor, tables.xml and Device master merge into one "Track plan to JMRI tables"; CTC desk, Operations and Car cards become showcases 1–3; Website build restarts at the crew master as 7; Schematic stays, below the showcases; Wiring is repointed at `lcos_nodes.csv` → `write_inventory.py` → the inventory workbook (today it repeats the device chain); Agent docs becomes a reference. Menu: showcases 1–8, a divider, then Track plan to JMRI tables, Schematic, Wiring, the tools (mimic, Crew Call) and Agent docs.

Not showcases: waybills (no edge from the live STS to `cc_waybill_api.py`), the CTC film (`docs/ctc/history` has no reader), the mimic (starts at the device master again), Crew Call (shares 7's tail), the LCOS wiring master (`docs/wiring/lcos/nodes` has no reader).

Map gaps to fix first: no edge from `jmri_cmd_watcher.py` to the speed runners or logs, so 4 can't start at the Mac; `www/library/lcos-sheets.html` → `lcos-sheets.json` points backwards, so 5 can't end on the page; no edge from `factory/agent/ready.py` to GitHub CI.

Open questions for the owner, recommended first:

1. Speed matching ends at: (a) the site page; (b) the roster (`write_profile.py` → DecoderPro roster → `pull_roster.sh` → `jmri/layouts/hart/roster`).
2. The three missing edges: (a) added before the presets; (b) ship shorter lines now.
3. Showcases 7 and 8 have no pipeline page: (a) short pages written; (b) point at `www/README.md` and the dashboard skill.

Not checked by the advisor: the edges of lines 1 and 3 (today's presets), whether each flow ran recently (taken from box status).

## AX side lanes (2026-12-11)

The agent-experience card fell from 9.554 to 9.358, mostly on `lane_first_time_share` (56% to 47%) after a hard merge cycle. That measure recovers as new lanes land first time, and the ratchet doesn't record a drop not caused by code until it has gone unfixed for 7 days, so no `drops.csv` row is written. Meanwhile the owner chose three other improvements:

| Lane | What | Who | State |
|------|------|-----|-------|
| AX-0 | Memory: 3 dead path references fixed (`memory_dead_refs` 3 to 0), some install detail trimmed | this session | done (private files) |
| AX-1 | Fewer false guard blocks (`false_block_share` 6.5%, score 8.7): the 2–3 guards that block legitimate work most, each with a test | process-engineer | merged |
| AX-2 | Sharper review findings (`findings_confirmed_share` 65%, score 8.4): reviews show the failing input so more findings survive `finding-verifier` | process-engineer | merged |
| AX-3 | False guard blocks, round 2 (`false_block_share` 6.2%, score 8.8): mine today's guard block log, rank the patterns that blocked legitimate commands, fix the top 2–3 with a test each. Estimate: to about 3%, score about 9.4, ax about +0.02 as the window rolls | process-engineer, high review | AX-1 merged | merged #2228 |
| AX-4 | Review findings that come back WRONG (`findings_confirmed_share` 66%, score 8.5). Today's WRONG verdicts were mostly: design stated in a comment, test or project page flagged as a bug; a stale reading of an earlier commit; work a later lane already owns. Tighten the review brief so a finding must quote the head line and check stated intent first. Estimate: to about 80%, score about 9.3, ax about +0.03 as reviews run | process-engineer | AX-2 merged | merged #2226 |


## Next (hand-off from hart-61, 2026-12-11 23:30)

State: every planned lane has merged (P-1 to P-11, P-5C #2307, AX-0 to AX-4), and P-12 is closed as covered. Crossings are 189. The owner asked for a hand-off to the cleared session named "repo-trim" (d2ece7), which takes over with `make takeover PROJECT=pipeline-clarity`.

1. **P-7b: fold `phase02` into the Layout runner.** It is running in the lane workflow, which hart-61 leaves to finish: branch `agent/claude/p-7b`, worktree `.claude/worktrees/wf_00e78c5e-ce4-1`, no PR yet when this was written, ETA 2026-12-12 01:46.
   - It removes the `phase02` step from `factory/pipeline/checks.toml`, which is shared, and adds an 8th check to `factory/audit/check_layout_runner.py`.
   - Its PR body starts "Lane P-7b of wiki/projects/pipeline-clarity.md". The successor lands it.
   - Before landing, apply the interim merge rules: `make sync-main` whenever main has moved, then `factory/ci/guards.sh` in the PR's worktree. After a red `check`, rerun the failed tests before pushing again. Rebuild `boundaries_baseline.csv` with `check_boundaries.py --list` rather than hand-merging it.
2. **Close-out**, after P-7b merges: `make close-project PROJECT=pipeline-clarity`, with a `## Retro`. The command prints the agent outcomes and a template. Carry these into "What to fix", each naming a lane:
   - The lane workflow ignored a lane's `review: "high"` and ran a low review on P-10's map change.
   - In P-5C's fix round, the lane workflow passed `TITLE="undefined"` to `make ready`. The fix commits were titled "undefined" and left unpushed, and the lead squashed and shipped them.
   - ~~Switch `bin/cars` over to the car-cards plugin.~~ Superseded: the owner chose no switch (2026-12-11); see P-13.
   - P-10's three nits go to whichever project next touches the map: a library fold can be named after a host that isn't live, the drawn-count test sets limits on live data, and an opened fold can't be re-closed on its own.
   - "none": two crossings are kept with a reason. `fleet-gallery.json` appends, and moving it to Ops would split the `www/**` scopes of R15, R25 and R34. `panel-evolution` isn't byte-stable.
3. **Done in this hand-off's PR:** the "convert first" banner is gone from `wiki/pipelines/intake-stages.md`, because the conversion is done.
4. **Q2, decided by the desk as a docs call:** `schematic-panels.md` keeps its steps table as the one list of the build steps, because `jmri/build/schematic/tests/test_build_panels.py` reads it. Restated steps elsewhere get cut (P-9 cut them from `wiring-docs.md`). The test doesn't change.

Watch-outs:
- The ruling scopes for `docs/wiring/scripts` are listed by prefix, because `sml_snapshot.py` belongs to layout and still sits there. repo-trim restores the single glob when it moves the file.
- `map_stale.py` skips `side = "pointer"` links.
- A lane review of a `domains.toml` or boundary change can come out "low" in the lane workflow. Run `/code-review high` on those.
- Heavy test runs go to `make remote`.


## Lessons so far (2026-12-11)

What worked:
- **Advisor replans.** The P-5 replan cut about 20 serial PRs to 4 by fixing crossings through ownership in `domains.toml` instead of moving files.
- **One lane at a time on shared files.** A fixed order agreed in messages (`factory/pipeline/map/`: R2, P-6 map fixes, P-5A, W1, P-10) kept the shared map files clean.
- **Package proof before a deploy change.** P-6b staged the base and the branch with no host and compared the two file lists (278 identical). The owner's move then needed no Pi change.
- **A finding-verifier on every review finding.** Some findings came back wrong or half-wrong; only confirmed ones were fixed.

What broke, and why:
- **Lane workflow review depth.** It rated P-5A (`domains.toml` and boundary-check logic) "low", and its one reviewer returned nothing. A separate `/code-review high` found 3 real weaknesses. Path-based risk misses config that changes what a check enforces.
- **`boundaries_baseline.csv` conflicts.** Every crossing PR edits this one shared file, so the second to land always conflicts. Fix it by regenerating with `check_boundaries.py --list`, never by hand-merging.
- **Write rows come from map edges, not only code.** P-5B2 first changed producers only, and no rows moved. The row goes away only when the map edge changes too.
- **Import direction.** Producers can't import `site_views.py` (site doesn't publish it). `site_views.py` imports the producers instead.
- **Ownership moves reach the rulings.** Moving `sml_snapshot.py` to layout made 12 ruling scope globs span two domains, and CI failed on it.
- **Heavy tests on the Mac.** One lane held the heavy slot for over 20 minutes at load 15. Run them with `make remote`.
- **`make ready` blocked by the machine.** The `.venv` removal broke mypy and ruff lookups for every session for a while.
- **A done agent can loop notifications.** It flooded the lead after its PR was pushed. Stop it with TaskStop.

- **A browser check catches what a review misses.** P-10's lane review rated it low and found nothing. Opening the built map in Chrome found an "undefined" badge on every folded box.
- **Check a lane's list against other projects' lanes before launching it.** P-12's merge list was almost all already owned by repo-trim F1, F2 and J1 and by P-7, so it closed with no PR.
- **A planned deletion can change.** F2 was expected to delete `phase02` and kept it instead. P-7, briefed to leave it out, then left a gap, which P-7b fills.
- **The project page check wants the Status's first word to be exactly `active`.** "active," and "active." fail `coordinator-lines`; "active (...)" passes.

What I'd change:
- Brief crossing lanes to edit code and map edges together, and to regenerate the baseline after `make sync-main`.
- Run `/code-review high` by hand on any change to `domains.toml`, `check_boundaries.py` or `map_stale.py`, whatever the workflow rates it.
- Check rulings scope (`test_check_rulings_scope.py`) locally before shipping an ownership change.
- Keep one heavy test run per lane, on Windows.

## Lanes

Plan change, 2026-12-11: P-5 replanned from about 20 serial PRs to 4 (advisor; the open questions were settled as process calls through Dispatch).

Each lane is its own worktree and PR, and this session lands it. Before launching a lane, run `make orient`, `make inflight` and `make capacity CAN=edit`. Tell every session before editing a shared file (`factory/checks.toml`, `check.sh`, `unit_decls.py`). Overlapping work goes in the order it started. ETAs count from the lane's launch.

| Lane | Work and files | Agent | After | ETA | PR | State |
|---|---|---|---|---|---|---|
| P-1 | Map facts. Fix the reversed links (`panel_window_sizes.py` → `tables.xml` in `hosts.toml`, `www/library/lcos-sheets.html` → `lcos-sheets.json` in `website.toml`). Add the three missing links (`jmri_cmd_watcher.py` to the speed runners and logs, `factory/agent/ready.py` to GitHub CI). `domains.toml`: Wiring becomes Documents (owns no master), Ops owns `jmri/layouts/hart/operations` and `roster`, Layout owns `docs/ops/schematic-system-draft.*` and `docs/ops/stations`, a thin Core lane, no `archive/` boxes. Files: `factory/pipeline/map/*.toml`, `factory/pipeline/domains.py`, its tests, `wiki/platform.md` lines on Wiring, Core and `extras` | tool-fixer | — | 3 h | | merged #2171 |
| P-2 | Lane = owning domain. `lane(box) = domains.owner(box.path)`; a box with no path names its domain; `extras.toml` is split among the lanes and removed. Files: `factory/pipeline/map/`, `factory/repo/build_pipeline_map.py`, `map_lane.py`, tests | tool-fixer | P-1 | 1–2 days | | merged #2187 |
| P-3 | Script boxes and links built from the code; hosts, people, outside systems and descriptions stay hand-kept. First check whether `factory/audit/traced.py` can supply reads for scripts outside `check.sh`, and report before building if not. Files: `factory/pipeline/map_sources.py`, `build_pipeline_map.py`, the lane TOMLs shrink | tool-fixer | P-2 | 2–3 days | | merged #2196 |
| P-4 | Writer-owns check: a file's owner, its lane and the owner of every script that writes it agree. Starts with a list of the 35 crossing writes that may only shrink. Files: `factory/audit/check_boundaries.py`, its test | tool-fixer | P-1 | 1 day | | merged #2190 |
| P-5 | Writers moved to their owners in four PRs (P-5A, B0, B1, B2), with no `git mv` ([detail](#p-5-plan)) | tool-fixer (A), site-builder (B0), data-lane (B1, B2) | A after repo-trim R2 and P-6's map paths; B0 at the first free edit slot; B1 and B2 side by side after B0, landed in turn | A and B0 2026-12-11 20:00; B1 and B2 2026-12-12 13:00 | #2307 | A #2256, B0 #2247, B1 #2280, B2 #2272 and C #2307 merged |
| P-6 | Parked code in `jmri/layouts/hart/parked/`: the 26 parked scripts in `jmri/layouts/hart/scripts/`, the dispatcher folder (377 files) and the USS/CTC data (72). Check first that nothing deployed or run reads the old paths (`sync_hart_package.sh`, hosts). Files: those folders, readers' paths, map boxes | tool-fixer | P-2 | 1 day | | merged #2241; P-6b #2255 merged |
| P-7 | Layout fact checks as one Layout runner with one parse: `phase02`, `panel-contracts`, `sml-invariants`, `wiring-crosswalk`, `layout-facts`, `railroad-facts`, `devices`, `devices-one-path`, `digicon-disabled`, `parked`. Compare their assertions before merging; no check is lost. Edits `factory/checks.toml` (shared: tell every session first) | tool-fixer | P-6 | 2–3 days | #2305 | merged #2305 (`layout-runner`, 7 checks; `phase02` kept separate by F2) |
| P-8 | Presets as the single record of a pipeline: `page`, `kind` (pipeline, tool, reference), computed status, and a check that every page has a preset and every preset a page. The 8 showcases, the merged "Track plan to JMRI tables", Wiring repointed at the inventory, Agent docs as a reference, the menu order, a Parked entry under Start, map links as `#focus=<id>&line=1`. Speed matching ends at the roster. Files: `presets.toml`, `pipeline_map_presets.py`, `pipeline_map_view_lanes.js`, the check | tool-fixer | P-1, P-2 | 1–2 days | | merged #2201 |
| P-9 | Pipeline pages. Index built from the presets, numbers dropped and cited by name, tools and references in the same index. `tables.xml` wording fixed in `switch-facts.md`, `public-names.md`, `uss-ctc.md`, `native-sml.md`. `speed-matching.md` rewritten as live with the two leftovers, and `dispatcher-system.md`'s synthetic claim. Restated steps cut from `schematic-panels.md` and `wiring-docs.md`. `car-cards.md` merged into `car-workflow.md`. `jmri-anyrail.md` moved to `archive/history/wiki/pipelines/`. Short pages for showcases 7 and 8. Intake banner: check whether the plugin conversion happened and report before changing it. `wiki/platform.md` trimmed | docs-keeper | P-8 | 1 day | #2297 | merged #2297 |
| P-10 | Factory folded in the default map view: Factory shows as a few boxes (checks, agents, CI, status) that open on click to the full scripts, so it can still be explored in depth; library modules fold into the scripts that import them. View only, no file moves. Target: about 550 boxes drawn by default instead of about 935 | tool-fixer | P-3, P-8 | 1 day | #2289 | merged #2289: 919 to 566 boxes drawn |
| P-11 | Audit of the about 150 scripts with one drawn link or none: each marked dead, merge or keep, with evidence. Read-only; deletions go to the owner. Repo-trim is told first, since it overlaps | repo-auditor | none | half a day | done: [pipeline-clarity-lone-scripts.csv](pipeline-clarity-lone-scripts.csv), 152 scripts: 1 dead, 3 unknown, 26 merge, 52 alive but missing map links, 70 keep. Most are helper modules imported by one parent; the dead row goes to repo-trim S1 | |
| P-12 | Small Factory scripts merged into fewer modules (agent, audit, status), led by P-11's merge list. One PR per area, with no behaviour change | tool-fixer | P-11 | 2–3 days |  | closed: repo-trim F1, F2 and J1 own 15 of the 26 merge rows; the layout-facts rows went with P-7; the rest are outside Factory |
| P-5C | P-5 leftovers: `map_revision.py`'s 3 `www/` rows through `publish_draft`, `site_gallery` appends, `evolution.py` | tool-fixer | P-5B | half a day | #2307 | merged #2307: 193 to 189 crossings |
| P-13 | `bin/cars` on the car-cards plugin (owner, 2026-12-11, through the desk): the conversion is done, but `bin/cars review` and `ops/hart-ops/card_pipeline/intake_stages.py` still run the old intake. First a read-only plan for the owner (where the converted pipeline lives, what still calls `card_pipeline/`, what goes and what replaces it); deletions wait for the owner's yes. Then retire the old intake path or point it at the plugin, update `wiki/pipelines/intake-stages.md`, tests green; tell repo-trim's lead when it lands (code-size target). Files: `ops/hart-ops/bin/cars`, `ops/hart-ops/card_pipeline/`, its tests, the page | repo-auditor (plan), then data-lane, high review | plan: none; build: P-7b and the owner's yes | plan 1 h; build 2–3 h | | ended: no switch; optimization planned (owner, 2026-12-11: `card_pipeline` stays HART's source of truth, the plugin is a generic export) |
| P-7b | `phase02` folded into the Layout runner as an 8th check; its step leaves `checks.toml` | tool-fixer | P-7, F2 | 2–3 h | | running (`agent/claude/p-7b`), ETA 2026-12-12 01:46 |

Order: P-1 first; then P-2 and P-4 can run side by side; P-3, P-6 and P-8 after P-2; P-5 after P-4 (P-5A after repo-trim R2, then P-10, because both touch `factory/pipeline/map/`); P-7 after P-6; P-9 last. P-10 after P-3 and P-8; P-11 any time; P-12 after P-11. At most one lane at a time touches `factory/pipeline/map/`.

### P-5 plan

Writers moved to their owners, shrinking P-4's list (36 write rows). No `git mv`: each crossing is fixed by ownership in `factory/pipeline/map/domains.toml` (paths, exclude, publishes) or by a map edge, and writes into `www/` go through `www/scripts/site_views.py`. Each PR regenerates `check_boundaries.py --list`, and the new list must be a subset of the old. Lanes: **P-5A**, ownership and map edges, 23 rows, one generated PR with a high review. **P-5B0**, `site_views.py` writes the tracked files and folders, with a byte-identical site test. **P-5B1**, Ops, 5 rows. **P-5B2**, Layout 3, Documents 3 (including `map_revision.py`, whose design is settled in the brief) and Control 1. Untracked outputs (`media/**`, `.deploy-manifest.json`, 9 rows) get an `outputs` key per domain. `sml_snapshot.py` changes owner now; repo-trim moves the file. The speed-match row (`export_site_runs.py`) goes to repo-trim J2

## Retro

Agent outcomes: 144 lane PRs closed: 144 merged (0 re-landed, 12 lanes in a series), 0 closed unmerged; first-time share 1.0; 197 guard blocks (subagent_guard: interpreter-code 50, subagent_guard: git-write 47, subagent_guard: expansion-program 22): 188 real, 9 false (9.0 a day), 0 not sorted, 0 from tests; 24 review findings, 18 confirmed by finding-verifier (share 0.75), 10 lines with no count; 0 turn-limit stops. (Counted by time across the factory, not by project.)

What worked:

- Advisor replans: P-5 went from about 20 serial PRs to 4 by fixing crossings through ownership in `domains.toml` instead of moving files.
- One lane at a time on `factory/pipeline/map/`, in an order agreed in messages, kept the shared map files clean.
- Package proof before a deploy change (P-6b: 278 identical files), so the parked move needed no Pi change.
- A finding-verifier on every review finding; only confirmed findings were fixed.
- The Layout fact checks ended as one runner with one parse: P-7 (#2305) took 7, P-7b (#2341) folded in `phase02`, 8 checks with nothing lost.
- Hand-off by the project page's Next list: the successor took over and closed from it with no other notes.

Close-out decisions (owner, through the desk):

- The intake "convert first" banner came out in the hand-off (#2340); the conversion is done.
- `schematic-panels.md` keeps its steps table as the one list of the build steps, and its test (`test_build_panels.py`) is unchanged. No other page restates the list: P-9 cut it from `wiring-docs.md`, and the rest name a single step.

What to fix, each a lane, a PR or none:

- F34 (process-followups, #2344): the lane workflow ignored a lane's `review: "high"` and ran a low review on P-10's map change; path-based risk also rated P-5A's `domains.toml` change "low".
- F35 (process-followups, #2344): in P-5C's fix round the lane workflow passed `TITLE="undefined"` to `make ready`; the fix commits were titled "undefined" and left unpushed.
- P-13: no switch (owner, 2026-12-11). `card_pipeline/` stays HART's source of truth and the car-cards plugin is a generic export for other layouts; the intake page says so. The advisor's optimization plan became [car-cards-optimize](car-cards-optimize.md), lanes CO-L1 to CO-L5.
- P-10's nits, for the next project that touches the map (a library fold can be named after a host that isn't live; the drawn-count test sets limits on live data; an opened fold can't be re-closed on its own): none
- Crossings kept with a reason (`fleet-gallery.json` appends, so moving it would split the `www/**` scopes of R15, R25 and R34; `panel-evolution` isn't byte-stable): none
