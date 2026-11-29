"""check_stamps.py's declaration tables: the folder groups, what each unit job kind reads (BY_KIND), the files a
test reads past its kind (EXTRA), the masters the data checks' tests read (SIDECAR_MASTERS, ENTITY_MASTERS) and the
jobs that run jobs (RUNS_JOBS). check_stamps.py imports this file from its own folder and names each table as its own
(check_stamps.BY_KIND); check_tables there checks their keys. Data only: this file imports nothing."""
from __future__ import annotations

# Folder groups. TOOLS is the code and its tests; LAYOUT the shared source and generated data every build reads.
TOOLS = ("tools/**/*",)
LAYOUT = ("jmri/**/*", "cats/**/*")
# Under .claude/: the code (settings, hooks, commands, the skills' scripts and pages) is in CODE. The skills' and
# subagents' Markdown is AGENT_DOCS, declared only by the tests that read it, so a change to it alone is docs
# (tools/ci/changed_kind.py CLAUDE_DOCS) and the docs path runs those tests (tools/ci/docs_unit_tests.py). A test
# checks that every tracked file under .claude/ is in one of the two.
CLAUDE_CODE = (".claude/*", ".claude/hooks/**/*", ".claude/commands/**/*", ".claude/skills/**/*.sh",
               ".claude/skills/**/*.html")
AGENT_DOCS = (".claude/skills/**/*.md", ".claude/agents/**/*.md")
REPO_FILES = ("Makefile", "AGENTS.md", "requirements.txt", ".github/**/*", ".githooks/**/*", *CLAUDE_CODE,
              ".cursor/**/*", ".vscode/**/*")
CODE = (*TOOLS, *LAYOUT, *REPO_FILES)       # what a unit job reads unless it says more
SITE = ("www/**/*", "ops/**/*", "docs/**/*", "wiki/**/*", "media/**/*", "archive/**/*", "external/**/*")
EVERYTHING = ("**/*",)
# The files of ops/hart-ops/data/ that unit-hart-ops reads (a trace of the whole suite, the sts-helpers tests
# included): the rest of that folder (trains.csv, locos.csv, the queues, the sidecars) is not its input.
UNIT_HART_OPS_DATA = ("HART_MergedCarRoster.xml", "HART_Spot_Waybills.csv", "OperationsCarRoster.xml",
                      "OperationsEngineRoster.xml", "crew.json", "image_metadata.csv", "industries.csv",
                      "industry_history.csv", "industry_notes.csv", "loco_models.csv", "roads.csv", "spot_assignments.csv",
                      "spot_usages.csv")

# job-name prefix -> patterns (tools/check.sh is always added): what a CHECK_AUDIT run saw each unit job read
# (`check_stamps.py audit-report DIR`), widened to whole folders. Other manifest jobs fall back to MANIFEST_CHECK.
BY_KIND: dict[str, tuple[str, ...]] = {
    "public-text": EVERYTHING,
    # ruff (a program the trace cannot see) reads every .py and ruff.toml, and skips what .gitignore files ignore; the
    # version is requirements.txt's pin
    "ruff": ("**/*.py", "ruff.toml", "requirements.txt", ".gitignore", "**/.gitignore"),
    "portal": (*CODE, *SITE),
    # its node scripts (www/scripts/tests/*.js, build_exam_answers.js, build_play_answers.js) read only www/, and a
    # package.json on the way up from them (none today) would set how node loads them. Outside www/ its Python reads
    # the pages' sources (docs/ops, the helix models, the pipeline map, docs/INDEX.md, the inventory workbook in
    # docs/wiring), the crew master and the waybill data the crew pages use, and the card and publication code. The
    # wiki and agent-doc Markdown it reads for the repo guide and the map lanes is in its trace only (docs-path files,
    # left off on purpose: tests/test_check_stamps.py NARROWED). www/ stays whole: node and the deploy script's bash
    # run untraced, so this declaration is its stamp, and its Python and node read files in most of www/'s folders
    "unit-portal": (*CODE, "www/**/*", "package.json", "docs/INDEX.md", "docs/ops/**/*", "docs/benchwork/**/*",
                    "docs/pipeline-map/**/*", "docs/wiring/*.xlsx", "ops/hart-ops/AGENTS.md",
                    "ops/hart-ops/card_pipeline/**/*", "ops/hart-ops/publications/**/*", "ops/station_maps/**/*",
                    "ops/hart-ops/data/crew.json",
                    "ops/hart-ops/data/HART_Spot_Waybills.csv", "ops/hart-ops/data/industries.csv",
                    "ops/hart-ops/data/spot_assignments.csv"),
    # the car cards and publications (it starts no program): their code, tests, assets and logos, the station map
    # scripts, the masters and Operations Pro rosters below, the gitignored photo folders car_paths probes, its pinned
    # test packages (CI installs them), the documents in docs/ops it rebuilds and compares, the site's crew.json, and
    # the STS seed in external/sts-helpers
    "unit-hart-ops": (*CODE, "ops/hart-ops/card_pipeline/**/*", "ops/hart-ops/publications/**/*",
                      "ops/hart-ops/tests/**/*", "ops/hart-ops/operator_logos/**/*", "ops/station_maps/**/*",
                      *(f"ops/hart-ops/data/{name}" for name in UNIT_HART_OPS_DATA), "ops/hart-ops/requirements*.txt",
                      "ops/car-cards/**/*", "ops/hart-ops/CarImagesCardFill*/**/*", "docs/ops/**/*",
                      "www/data/crew.json", "external/sts-helpers/**/*"),
    # build_panels.sh (bash, untraced) runs stand-in steps in test_build_panels; test_panel_stamps runs every real
    # step under its own audit hook (untraced here too). Outside CODE those steps read only what the schematic step
    # does: docs/ops, the crew master and industries.csv through the publications code, the station map pages and
    # the site's crew.json and publications.json (tools/pipeline/panels.toml, step "schematic")
    "unit-schematic": (*CODE, "docs/ops/**/*", "docs/pipeline-map/pipeline_map.json", "wiki/pipelines/**/*",
                       "www/crew/maps/**/*", "www/data/crew.json", "www/data/publications.json",
                       "ops/hart-ops/data/crew.json", "ops/hart-ops/data/industries.csv",
                       "ops/hart-ops/publications/**/*"),
    # test_levels_page compares the article it builds; nothing under docs/ is read
    "unit-anyrail": (*CODE, "www/build/**/*"),
    # every tracked .py (test_block_lengths), and the car pipeline's masters its tests read, with their .columns.csv
    "unit-hartlib": (*CODE, "**/*.py", *(f"ops/hart-ops/data/{n}.csv" for n in (
        "roads", "loco_models", "HART_Spot_Waybills", "image_metadata*", "car_queue*", "loco_queue*",
        "sts_*", "industries", "locos*"))),
    "unit-mimic": CODE,
    # build_hart_trains imports locos.cats_engine from the car pipeline (data review R6)
    "unit-cats": (*CODE, "ops/hart-ops/card_pipeline/**/*"),
    "unit-jmri-scripts": CODE,
    "unit-jmri": CODE,
    "unit-hosts": CODE,
    "unit-guards": CODE,
}
# What a manifest job with no BY_KIND line falls back to after a program the trace cannot see: every file. A
# Python step that starts no such program is keyed on its trace alone.
MANIFEST_CHECK = EVERYTHING
# Job names check.sh no longer runs, whose stamps every current-batch drops: "static" (the read-only checks as
# one job until ADR-037 stage 4b) and "panels" (build_panels.sh --check as one job until stage 6).
RETIRED = ("static", "panels")

# The masters outside CODE that the data checks' tests read on the real checkout: those with a sidecar
# (tools/ops/check_data.py master_files), and docs/data/entities.csv with the CSV masters it names
# (hartlib.hand_tables.master_files). tests/test_unit_declarations.py checks each list against its source.
SIDECAR_MASTERS = ("docs/data/prototype_tracks.csv",
                   "docs/wiring/lcos/lcos_signal_logic.csv", "docs/wiring/lcos/lcos_signal_plan_notes.csv",
                   "ops/hart-ops/data/HART_Spot_Waybills.csv", "ops/hart-ops/data/car_queue.csv",
                   "ops/hart-ops/data/image_metadata.csv", "ops/hart-ops/data/industries.csv",
                   "ops/hart-ops/data/industry_history.csv", "ops/hart-ops/data/industry_notes.csv",
                   "ops/hart-ops/data/loco_models.csv", "ops/hart-ops/data/loco_queue.csv",
                   "ops/hart-ops/data/locos.csv", "ops/hart-ops/data/roads.csv",
                   "ops/hart-ops/data/spot_assignments.csv", "ops/hart-ops/data/spot_usages.csv",
                   "ops/hart-ops/data/sts_jobs.csv", "ops/hart-ops/data/sts_locations.csv",
                   "ops/hart-ops/data/sts_shipments.csv", "ops/hart-ops/data/sts_stations.csv",
                   "ops/hart-ops/data/trains.csv", "www/scripts/archive_catalogue.csv",
                   "www/scripts/layout_docs_labels.csv")
ENTITY_MASTERS = ("docs/data/entities.csv", "docs/data/prototype_tracks.csv",
                  "docs/wiring/lcos/lcos_signal_logic.csv",
                  "docs/wiring/lcos/lcos_signal_plan_notes.csv", "ops/hart-ops/data/HART_Spot_Waybills.csv",
                  "ops/hart-ops/data/image_metadata.csv", "ops/hart-ops/data/industries.csv",
                  "ops/hart-ops/data/industry_history.csv", "ops/hart-ops/data/loco_models.csv",
                  "ops/hart-ops/data/locos.csv", "ops/hart-ops/data/roads.csv",
                  "ops/hart-ops/data/spot_assignments.csv", "ops/hart-ops/data/spot_usages.csv",
                  "ops/hart-ops/data/sts_jobs.csv", "ops/hart-ops/data/sts_locations.csv",
                  "ops/hart-ops/data/sts_shipments.csv", "ops/hart-ops/data/sts_stations.csv",
                  "ops/hart-ops/data/trains.csv", "ops/hart-ops/docs/print/waybills/HART_CC_Waybill_Inventory.csv",
                  "www/scripts/archive_catalogue.csv")

# "kind test" (the test file, before any ".Class") -> patterns added to its kind's: the files that read the site.
EXTRA: dict[str, tuple[str, ...]] = {
    # cs105_roster_sync.sh (bash) refuses when the submodule is not checked out, and the test skips on that answer
    "unit-hosts test_pi_ssh_scripts": ("external/jmri-cs105-roster-sync/**/*",),
    # build_layout_index.py --check (the PNG stamp of the schematic) and check.sh's start, whose verdict
    # (tools/ci/changed_kind.py) reads the pipeline map
    "unit-guards test_check_sh_tables": ("www/scripts/**/*", "www/assets/layout/*.png",
                                         "docs/pipeline-map/pipeline_map.json"),
    # tools/ops/status_counts.py reads wiki/status/ (ADR-038); its git status only compares the tree before and after
    # the www/scripts table writers it runs are .py files
    "unit-guards test_hart_tables_writers": ("wiki/status/**/*", "tools/ops/status_counts.py", "www/scripts/*.py"),
    # it lists the STL folder to check every file there is classified
    "unit-guards test_helix_stl_index": ("www/scripts/*.py", "docs/benchwork/helix/stl/**/*"),
    # git ls-files "*.sh" "*.ps1" "*.py": those files anywhere in the checkout, nothing else
    "unit-guards test_jmri_process_patterns": ("**/*.sh", "**/*.ps1", "**/*.py"),
    # the map build draws the agent-doc lane from the wiki and docs/INDEX.md too (tools/ops/agent_docs_map.py)
    # the map build also reads .gitmodules (the submodule nodes) and lists ops/hart-ops/card_pipeline (a folder node
    # of the map, docs/pipeline-map/pipeline_map.json)
    "unit-guards test_pipeline_map": ("docs/pipeline-map/**/*", "www/scripts/**/*", "wiki/**/*",
                                      "docs/INDEX.md", "ops/hart-ops/AGENTS.md", ".gitmodules",
                                      "ops/hart-ops/card_pipeline/**/*", *AGENT_DOCS),
    # the map and the entry files outside CODE (www/scripts/deploy_hartrailroad.sh); its output roots are in CODE
    "unit-guards test_pipeline_map_coverage": ("docs/pipeline-map/**/*", "www/scripts/**/*", "wiki/**/*",
                                               "docs/INDEX.md", "ops/hart-ops/AGENTS.md", *AGENT_DOCS),
    # the step manifest's loader checks domains, edge sides and local nodes against the map (manifest.repo())
    "unit-guards test_pipeline_manifest": ("docs/pipeline-map/pipeline_map.json",),
    # and its DocsUnitTests list every tracked file under .claude/ (CLAUDE_CODE or AGENT_DOCS, never neither)
    "unit-guards test_check_docs_only": ("docs/pipeline-map/pipeline_map.json", ".claude/**/*"),
    # check_sh_problems takes the steps' scripts from manifest.repo(), which reads the map
    "unit-guards test_stamp_gate": ("docs/pipeline-map/pipeline_map.json",),
    # it loads changed_kind's declarations, the map's boxes among them
    "unit-guards test_unit_declarations": ("docs/pipeline-map/pipeline_map.json",),
    # SkipConditionTest reads every tracked tests/test*.py (git ls-files), ops/ and www/ included: .py files only
    "unit-guards test_stamps_keys": ("**/*.py",),
    # the scanners' scan lists against the manifest: the map (manifest.repo()), the site build's sources and imports
    # and check_hand_tables' scan list, whose CSV masters entities.csv names (hartlib.hand_tables.master_files)
    "unit-guards test_manifest_scans": ("docs/pipeline-map/pipeline_map.json", "docs/data/entities.csv",
                                        "www/scripts/**/*", "ops/hart-ops/card_pipeline/**/*", *AGENT_DOCS),
    "unit-guards test_agent_docs_map": ("docs/pipeline-map/**/*", "www/scripts/**/*", "wiki/**/*", "docs/INDEX.md",
                                        "ops/hart-ops/AGENTS.md", ".gitmodules", *AGENT_DOCS),
    # it builds the committed map with both lanes, as test_agent_docs_map does
    "unit-guards test_map_lane": ("docs/pipeline-map/**/*", "www/scripts/**/*", "wiki/**/*", "docs/INDEX.md",
                                  "ops/hart-ops/AGENTS.md", ".gitmodules", *AGENT_DOCS),
    # the agent-doc cells it checks are in the wiki (home.md, the decisions, pipelines, projects, STATUS.md)
    # and check_agent_docs.py's PATTERNS hold .claude/**, the skills and subagents included
    "unit-guards test_agent_docs_cells": ("wiki/**/*", *AGENT_DOCS),
    # check_ai_speak.DEFAULT_GLOBS (a test keeps the two the same): it lists their folders and fails a glob that
    # matches nothing
    "unit-guards test_ai_speak": ("www/ai/*.html", "www/library/*.html", "www/behind/*.html", "www/guides/*.html",
                                  "www/ap/*.html", "www/exam/index.html", "www/exam/run.html"),
    # check_public_text.py imports private_name from ops/hart-ops/card_pipeline (on sys.path)
    "unit-guards test_public_text": ("ops/hart-ops/card_pipeline/**/*",),
    # both read the real wiki/status/ entries (ADR-038); test_status_merge also merges under .gitattributes
    "unit-guards test_status_merge": ("wiki/status/**/*", "tools/ops/status_counts.py", ".gitattributes"),
    "unit-guards test_status_counts": ("wiki/status/**/*", "tools/ops/status_counts.py"),
    # the merge drivers run under the repo's own .gitattributes in a scratch repo
    "unit-guards test_merge_pipeline_map": (".gitattributes",),
    "unit-guards test_portal_inputs": ("www/scripts/**/*",),
    # the drawings it compares in docs/ops, and hartlib.map_revision's pages: www/data/crew.json from the crew master
    # (ops/hart-ops/data/crew.json through ops/hart-ops/publications), publications.json and the map pages
    "unit-guards test_publish_draft": ("docs/ops/**/*", "ops/hart-ops/data/crew.json", "ops/hart-ops/publications/**/*",
                                       "www/data/**/*", "www/crew/**/*"),
    "unit-guards test_site_device_names": ("www/assets/layout/*.png", "www/scripts/**/*"),  # the PNG stamp, ADR-036
    "unit-guards test_write_inventory": ("docs/wiring/LCOS_Layout_Inventory_v*.xlsx",),  # write_inventory.OUT
    # TheRepo checks every sidecar git lists (check_data.SCAN_GLOBS) against its master, and builds the map's step
    "unit-guards test_check_data": ("**/*.columns.csv", *SIDECAR_MASTERS, "docs/pipeline-map/pipeline_map.json"),
    # Repo runs check_hand_tables.py on the checkout: entities.csv and the CSV masters it names
    "unit-guards test_check_hand_tables": ENTITY_MASTERS,
    # the gallery against the loco master and the photo metadata
    "unit-guards test_check_fleet_gallery": ("ops/hart-ops/data/locos.csv", "ops/hart-ops/data/image_metadata.csv",
                                             "www/data/fleet-gallery.json"),
    # check_locos.py on the checkout, and publish on copies of the master and the queue
    "unit-guards test_check_locos": ("ops/hart-ops/data/locos.csv", "ops/hart-ops/data/locos.columns.csv",
                                     "ops/hart-ops/data/loco_queue.csv"),
    "unit-guards test_check_roster": ("ops/hart-ops/data/locos.csv",),
    "unit-guards test_check_json": ("www/scripts/published-files.json",),
    # the step manifest's writers against the map's boxes (manifest.repo())
    "unit-guards test_manifest_writers": ("docs/pipeline-map/pipeline_map.json",),
    # the map's lines, facets and step times on the committed map and docs/pipeline-map/timings.json
    "unit-guards test_pipeline_map_eff": ("docs/pipeline-map/pipeline_map.json", "docs/pipeline-map/timings.json"),
    "unit-guards test_pipeline_map_facets": ("docs/pipeline-map/pipeline_map.json", "docs/pipeline-map/timings.json"),
    "unit-guards test_pipeline_map_line": ("docs/pipeline-map/pipeline_map.json",),
    "unit-guards test_step_timings": ("docs/pipeline-map/timings.json",),
    # its run of orient.py's short form on the checkout lists wiki/projects/ and reads each page's status
    "unit-guards test_orient": ("wiki/projects/*.md",),
    # it runs check_data_readers.py over every tracked .py (docs/, ops/ and www/ included)
    "unit-guards test_check_data_readers": ("**/*.py",),
    # the card pipeline's car tools and the host packages' files it compares with the hosts' copies
    "unit-hosts test_host_copies": ("ops/hart-ops/card_pipeline/**/*", "ops/packages/**/*"),
    # the roster master's link to the loco master
    "unit-hosts test_roster_master": ("ops/hart-ops/data/locos.csv",),
    # test_docs_index, test_live_paths and test_pull_tables run their tools in scratch trees only: no line here
    "unit-jmri test_infer_block_lengths": ("docs/jmri/speedmatching/profile-2026-11-08/block_events.csv",),
    "unit-jmri test_speedmatch": ("docs/jmri/speedmatching/profile-2026-11-08/block_events.csv",),
    "unit-jmri test_speedmatch_distance": ("docs/jmri/speedmatching/RUNBOOK.md",),
    # the speed table from the 2026-11-08 profile's laps and results
    "unit-jmri test_speedmatch_speed_table": ("docs/jmri/speedmatching/profile-2026-11-08/manual_laps.csv",
                                              "docs/jmri/speedmatching/profile-2026-11-08/results.csv"),
    # the committed track-length page it compares
    "unit-jmri test_export_track_lengths": ("docs/jmri/TRACK_LENGTHS.md",),
    # the website page shares the live page's ids; its node run reads stdin only
    "unit-jmri test_speedmatch_site_export": ("www/ai/speed-runs.html",),
}
# "kind test" of EXTRA -> the -k filter tools/ci/docs_unit_tests.py runs it with: the one class that reads docs
DOCS_K: dict[str, str] = {"unit-jmri test_speedmatch_distance": "RunnerSource.",
                          "unit-guards test_check_docs_only": "DocsUnitTests.",
                          "unit-guards test_agent_docs_map": "AgentFrontMatter."}  # RUNBOOK.md's log tags


# "kind test" -> folders the job only lists (a bare exists-or-not look; no file in them is read), left out of the stamp.
LISTED_ONLY: dict[str, tuple[str, ...]] = {
    "unit-hosts test_deploy_preflight": ("www",),
}


# The quick jobs tests/test_check_stamps.py runs under CHECK_AUDIT: one of each kind of folder a job tests.
AUDIT_SAMPLE = ("unit-hartlib", "unit-mimic", "unit-anyrail", "unit-cats", "unit-jmri-scripts",
                "unit-guards test_turnout_startup", "unit-hosts test_load_env", "unit-jmri test_speedmatch_distance")
# "kind test" -> the jobs it runs through a check.sh of its own (bash, untraced: its stamp falls back to its
# declaration): what their declarations name (its AuditTest checks they cover what each read), and RUNS_JOBS_ALSO:
# .gitmodules (check.sh's start-up) and .gitignore (git check-ignore and ls-files). The rest of the start-up reads
# tools/, except portal_inputs.py, whose answer only names the portal job, which CHECK_ONLY leaves out of that run.
RUNS_JOBS: dict[str, tuple[str, ...]] = {
    "unit-guards test_check_stamps": AUDIT_SAMPLE,
}
RUNS_JOBS_ALSO = (".gitmodules", ".gitignore")
