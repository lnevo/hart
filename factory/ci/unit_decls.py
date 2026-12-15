"""The unit jobs' declarations: the files each check.sh unit job may read. factory/ci/changed_kind.py reads them to
decide whether a data change is light (no unit job reads it), and factory/ci/docs_unit_tests.py to pick the unit tests
the docs-only path runs. A job is named "<kind>" or "<kind> <test file>[.Class]", as factory/check.sh queues it."""

from __future__ import annotations

import csv
from pathlib import Path

# Folder groups. TOOLS is the code and its tests; LAYOUT the shared source and generated data every build reads.
TOOLS = ("tools/**/*", "factory/**/*")
LAYOUT = ("jmri/**/*", "cats/**/*")
# Under .claude/: the code (settings, hooks, commands, the skills' scripts and pages) is in CODE. The skills' and
# subagents' Markdown is AGENT_DOCS, declared only by the tests that read it, so a change to it alone is docs
# (factory/ci/changed_kind.py CLAUDE_DOCS) and the docs path runs those tests (factory/ci/docs_unit_tests.py). A test
# checks that every tracked file under .claude/ is in one of the two.
CLAUDE_CODE = (
    ".claude/*",
    ".claude/hooks/**/*",
    ".claude/commands/**/*",
    ".claude/workflows/**/*",
    ".claude/skills/**/*.sh",
    ".claude/skills/**/*.html",
)
AGENT_DOCS = (".claude/skills/**/*.md", ".claude/agents/**/*.md")
REPO_FILES = (
    "Makefile",
    "AGENTS.md",
    "requirements.txt",
    ".github/**/*",
    ".githooks/**/*",
    *CLAUDE_CODE,
    ".cursor/**/*",
    ".vscode/**/*",
)
CODE = (*TOOLS, *LAYOUT, "ops/lib/**/*", *REPO_FILES)  # what a unit job reads unless it says more
SITE = ("www/**/*", "ops/**/*", "docs/**/*", "wiki/**/*", "media/**/*", "archive/**/*", "external/**/*")
# why: what runs any unit job in CI (declared() adds factory/check.sh); path_gate.py skips a GATED kind on a PR
RUNNER = (
    ".python-version",
    "requirements*.txt",
    "ops/hart-ops/requirements*.txt",
    ".github/**/*",
    "factory/ci/**/*",
    "factory/bin/**/*",
    "factory/audit/trace_hook/**/*",
    "Makefile",
    ".gitmodules",
)
# why: the layout suites' shared reads in traced runs of each (2026-12-15), screenshot.py imported through hartlib
LAYOUT_READS = (
    *RUNNER,
    *LAYOUT,
    "tools/hartlib/**/*",
    "ops/lib/**/*",
    "tools/mqtt/**/*",
    "docs/wiring/scripts/**/*.py",
    "external/model-railroad-skills",
    "external/model-railroad-skills/**/*",
    "archive/data/panels/**/*",
    "www/scripts/screenshot.py",
)
GATED = ("unit-hosts", "unit-jmri", "unit-jmri-scripts", "unit-schematic", "unit-cats", "unit-anyrail", "unit-wiring")
# The files of ops/hart-ops/data/ that unit-hart-ops reads (a trace of the whole suite, the sts-helpers tests
# included): the rest of that folder (trains.csv, the queues, the sidecars) is not its input.
UNIT_HART_OPS_DATA = (
    "HART_MergedCarRoster.xml",
    "HART_Spot_Waybills.csv",
    "OperationsCarRoster.xml",
    "crew.json",
    "image_metadata.csv",
    "industries.csv",
    "industry_history.csv",
    "loco_models.csv",
    "locos.csv",
    "roads.csv",
    "spot_assignments.csv",
    "spot_usages.csv",
)
# why: the one list of test folders (random_order.SUITES, test_unit_imports), each with its check.sh job or None
FOLDERS_CSV = Path(__file__).with_name("unit_folders.csv")
TEST_FOLDERS: dict[str, str | None] = {
    row["folder"]: row["job"] or None for row in csv.DictReader(FOLDERS_CSV.read_text(encoding="utf-8").splitlines())
}
# unit job kind -> patterns (with factory/check.sh): a traced run's reads, widened to folders; CODE when not below.
BY_KIND: dict[str, tuple[str, ...]] = {
    # its node scripts (www/scripts/tests/*.js, build_exam_answers.js, build_play_answers.js) read only www/, and a
    # package.json on the way up from them (none today) would set how node loads them. Outside www/ its Python reads
    # the pages' sources (docs/ops, the helix models, the pipeline map, the inventory workbook in
    # docs/wiring), the crew master and the waybill data the crew pages use, and the card and publication code. The
    # wiki and agent-doc Markdown it reads for the repo guide and the map lanes is in its trace only (docs-path files,
    # left off on purpose). www/ stays whole: node and the deploy script's bash run untraced, and its Python and node
    # read files in most of www/'s folders
    "unit-portal": (
        *CODE,
        "www/**/*",
        "package.json",
        "docs/ops/**/*",
        "docs/benchwork/**/*",
        "docs/pipeline-map/**/*",
        "docs/wiring/*.xlsx",
        "ops/hart-ops/AGENTS.md",
        "ops/hart-ops/card_pipeline/**/*",
        "ops/hart-ops/publications/**/*",
        "ops/station_maps/**/*",
        "ops/hart-ops/data/crew.json",
        "ops/hart-ops/data/HART_Spot_Waybills.csv",
        "ops/hart-ops/data/industries.csv",
        "ops/hart-ops/data/spot_assignments.csv",
    ),
    # the car cards and publications (it starts no program): their code, tests, assets and logos, the station map
    # scripts, the masters and Operations Pro rosters below, the gitignored photo folders car_paths probes, its pinned
    # test packages (CI installs them), the documents in docs/ops it rebuilds and compares, the site's crew.json, and
    # the STS seed in external/sts-helpers
    "unit-hart-ops": (
        *CODE,
        "ops/hart-ops/card_pipeline/**/*",
        "ops/hart-ops/publications/**/*",
        "ops/hart-ops/tests/**/*",
        "ops/hart-ops/operator_logos/**/*",
        "ops/station_maps/**/*",
        *(f"ops/hart-ops/data/{name}" for name in UNIT_HART_OPS_DATA),
        "ops/hart-ops/requirements*.txt",
        "ops/car-cards/**/*",
        "ops/hart-ops/CarImagesCardFill*/**/*",
        "docs/ops/**/*",
        "www/data/crew.json",
        "external/sts-helpers/**/*",
    ),
    # build_panels.sh (bash, untraced) runs stand-in steps in test_build_panels; test_panel_stamps runs every real
    # step under its own audit hook (untraced here too). Outside CODE those steps read only what the schematic step
    # does: docs/ops, the crew master and industries.csv through the publications code, the station map pages and
    # the site's crew.json and publications.json (factory/pipeline/panels.toml, step "schematic")
    "unit-schematic": (
        *CODE,
        *LAYOUT_READS,
        "docs/ops/**/*",
        "factory/pipeline/map/**/*",
        "wiki/pipelines/**/*",
        "www/crew/maps/**/*",
        "www/data/crew.json",
        "www/data/publications.json",
        "ops/hart-ops/data/crew.json",
        "ops/hart-ops/data/industries.csv",
        "ops/hart-ops/publications/**/*",
    ),
    # test_levels_page compares the article it builds; nothing under docs/ is read
    "unit-anyrail": (*LAYOUT_READS, "www/build/**/*"),
    # every tracked .py (test_block_lengths), and the car pipeline's masters its tests read, with their .columns.csv
    "unit-hartlib": (
        *CODE,
        "**/*.py",
        *(
            f"ops/hart-ops/data/{n}.csv"
            for n in (
                "roads",
                "loco_models",
                "HART_Spot_Waybills",
                "image_metadata*",
                "car_queue*",
                "loco_queue*",
                "sts_*",
                "industries",
                "locos*",
            )
        ),
    ),
    # build_hart_trains imports locos.cats_engine from the car pipeline (data review R6)
    # why: its tests run the deploy scripts (bash, untraced) over the repo: all code, the paths the deploy ships
    # (tools/hosts/live_paths.txt), the hart-ops shell tools and STS helpers it calls
    "unit-hosts": (
        *CODE,
        *LAYOUT_READS,
        "ops/hart-ops/bin/**/*",
        "ops/packages/**/*",
        "ops/crew-call/**/*",
        "external/jmri-cs105-roster-sync/**/*",
    ),
    "unit-cats": (*LAYOUT_READS, "ops/hart-ops/card_pipeline/**/*", "tools/hosts/**/*"),
    # why: traced: the deploy scripts and the Pi's script list, the speed page (docs/jmri reads are its EXTRA lines)
    "unit-jmri": (*LAYOUT_READS, "tools/hosts/**/*", "www/ai/speed-runs.html"),
    "unit-jmri-scripts": (*LAYOUT_READS, "docs/wiring/README.md", "docs/wiring/lcos-staging-plan.json"),
    "unit-wiring": LAYOUT_READS,
}
LISTED_KINDS = frozenset(BY_KIND)
for _job in filter(None, TEST_FOLDERS.values()):
    BY_KIND.setdefault(_job.split(" ", 1)[0], CODE)
# The masters outside CODE that the data checks' tests read on the real checkout: those with a sidecar
# (factory/repo/check_data.py master_files), and factory/data/entities.csv with the CSV masters it names
# (hartlib.hand_tables.master_files). tests/test_unit_declarations.py checks each list against its source.
SIDECAR_MASTERS = (
    "docs/wiring/lcos/lcos_signal_logic.csv",
    "docs/wiring/lcos/lcos_signal_plan_notes.csv",
    "ops/hart-ops/data/HART_Spot_Waybills.csv",
    "ops/hart-ops/data/car_queue.csv",
    "ops/hart-ops/data/image_metadata.csv",
    "ops/hart-ops/data/industries.csv",
    "ops/hart-ops/data/industry_history.csv",
    "ops/hart-ops/data/loco_models.csv",
    "ops/hart-ops/data/loco_queue.csv",
    "ops/hart-ops/data/locos.csv",
    "ops/hart-ops/data/roads.csv",
    "ops/hart-ops/data/spot_assignments.csv",
    "ops/hart-ops/data/spot_usages.csv",
    "ops/hart-ops/data/sts_car_codes.csv",
    "ops/hart-ops/data/sts_jobs.csv",
    "ops/hart-ops/data/sts_locations.csv",
    "ops/hart-ops/data/sts_shipments.csv",
    "ops/hart-ops/data/sts_stations.csv",
    "ops/hart-ops/data/trains.csv",
    "ops/hart-ops/docs/print/waybills/HART_CC_Waybill_Inventory.csv",
    "www/scripts/archive_catalogue.csv",
    "www/scripts/layout_docs_labels.csv",
    "www/scripts/repo_guide_submodules.csv",
)
ENTITY_MASTERS = (
    "docs/wiring/lcos/lcos_signal_logic.csv",
    "docs/wiring/lcos/lcos_signal_plan_notes.csv",
    "ops/hart-ops/data/HART_Spot_Waybills.csv",
    "ops/hart-ops/data/image_metadata.csv",
    "ops/hart-ops/data/industries.csv",
    "ops/hart-ops/data/industry_history.csv",
    "ops/hart-ops/data/loco_models.csv",
    "ops/hart-ops/data/locos.csv",
    "ops/hart-ops/data/roads.csv",
    "ops/hart-ops/data/spot_assignments.csv",
    "ops/hart-ops/data/spot_usages.csv",
    "ops/hart-ops/data/sts_car_codes.csv",
    "ops/hart-ops/data/sts_jobs.csv",
    "ops/hart-ops/data/sts_locations.csv",
    "ops/hart-ops/data/sts_shipments.csv",
    "ops/hart-ops/data/sts_stations.csv",
    "ops/hart-ops/data/trains.csv",
    "ops/hart-ops/docs/print/waybills/HART_CC_Waybill_Inventory.csv",
    "www/scripts/archive_catalogue.csv",
)

# "kind test" (the test file, before any ".Class") -> patterns added to its kind's: the files that read the site.
EXTRA: dict[str, tuple[str, ...]] = {
    # cs105_roster_sync.sh (bash) refuses when the submodule is not checked out, and the test skips on that answer
    "unit-hosts test_pi_ssh_scripts": ("external/jmri-cs105-roster-sync/**/*",),
    # build_layout_index.py --check (the PNG stamp of the schematic) and check.sh's start, whose verdict
    # (factory/ci/changed_kind.py) reads the pipeline map
    "unit-guards test_check_sh_tables": ("www/scripts/**/*", "www/assets/layout/*.png", "factory/pipeline/map/**/*"),
    # the www/scripts table writers it runs are .py files
    "unit-guards test_hart_tables_writers": ("www/scripts/*.py",),
    # it lists the STL folder to check every file there is classified
    "unit-guards test_helix_stl_index": ("www/scripts/*.py", "docs/benchwork/helix/stl/**/*"),
    # git ls-files "*.sh" "*.ps1" "*.py": those files anywhere in the checkout, nothing else
    "unit-guards test_jmri_process_patterns": ("**/*.sh", "**/*.ps1", "**/*.py"),
    # the map build draws the agent-doc lane from the wiki and docs/INDEX.md too (factory/repo/agent_docs_map.py)
    # the map build also reads .gitmodules (the submodule nodes) and lists ops/hart-ops/card_pipeline (a folder node
    # of the map, declared in factory/pipeline/map/)
    "unit-guards test_pipeline_map": (
        "docs/pipeline-map/**/*",
        "www/scripts/**/*",
        "wiki/**/*",
        "docs/INDEX.md",
        "ops/hart-ops/AGENTS.md",
        ".gitmodules",
        "ops/hart-ops/card_pipeline/**/*",
        *AGENT_DOCS,
    ),
    # the step manifest's loader checks domains, edge sides and local nodes against the map (manifest.repo())
    "unit-guards test_pipeline_manifest": ("factory/pipeline/map/**/*",),
    # and its DocsUnitTests list every tracked file under .claude/ (CLAUDE_CODE or AGENT_DOCS, never neither)
    "unit-guards test_check_docs_only": ("factory/pipeline/map/**/*", ".claude/**/*"),
    # check_sh_problems takes the steps' scripts from manifest.repo(), which reads the map
    # it loads changed_kind's declarations, the map's boxes among them
    "unit-guards test_unit_declarations": ("factory/pipeline/map/**/*",),
    "unit-guards test_unit_imports": ("factory/pipeline/map/**/*", "**/*.py"),
    # the scanners' scan lists against the manifest: the map (manifest.repo()), the site build's sources and imports
    # and check_hand_tables' scan list, whose CSV masters entities.csv names (hartlib.hand_tables.master_files)
    "unit-guards test_manifest_scans": (
        "factory/pipeline/map/**/*",
        "www/scripts/**/*",
        "ops/hart-ops/card_pipeline/**/*",
        *AGENT_DOCS,
    ),
    "unit-guards test_agent_docs_map": (
        "docs/pipeline-map/**/*",
        "www/scripts/**/*",
        "wiki/**/*",
        "docs/INDEX.md",
        "ops/hart-ops/AGENTS.md",
        ".gitmodules",
        *AGENT_DOCS,
    ),
    # it builds the committed map with both lanes, as test_agent_docs_map does
    "unit-guards test_map_lane": (
        "docs/pipeline-map/**/*",
        "www/scripts/**/*",
        "wiki/**/*",
        "docs/INDEX.md",
        "ops/hart-ops/AGENTS.md",
        ".gitmodules",
        *AGENT_DOCS,
    ),
    # the agent-doc cells it checks are in the wiki (home.md, the decisions, pipelines, projects)
    # and check_agent_docs.py's PATTERNS hold .claude/**, the skills and subagents included
    "unit-guards test_agent_docs_cells": ("wiki/**/*", *AGENT_DOCS),
    # check_ai_speak.DEFAULT_GLOBS (a test keeps the two the same): it lists their folders and fails a glob that
    # matches nothing
    "unit-guards test_ai_speak": (
        "www/ai/*.html",
        "www/library/*.html",
        "www/behind/*.html",
        "www/ap/*.html",
        "www/exam/index.html",
        "www/exam/run.html",
    ),
    # check_public_text.py imports private_name from ops/hart-ops/card_pipeline (on sys.path)
    "unit-guards test_public_text": ("ops/hart-ops/card_pipeline/**/*",),
    "unit-guards test_portal_inputs": ("www/scripts/**/*",),
    # the drawings it compares in docs/ops, and hartops.map_revision's pages: www/data/crew.json from the crew master
    # (ops/hart-ops/data/crew.json through ops/hart-ops/publications), publications.json and the map pages
    "unit-guards test_publish_draft": (
        "docs/ops/**/*",
        "ops/hart-ops/data/crew.json",
        "ops/hart-ops/publications/**/*",
        "www/data/**/*",
        "www/crew/**/*",
    ),
    "unit-guards test_site_device_names": ("www/assets/layout/*.png", "www/scripts/**/*"),  # the PNG stamp, ADR-036
    "unit-guards test_write_inventory": ("docs/wiring/LCOS_Layout_Inventory_v*.xlsx",),  # write_inventory.OUT
    # TheRepo checks every sidecar git lists (check_data.SCAN_GLOBS) against its master, and builds the map's step
    "unit-guards test_check_data": ("**/*.columns.csv", *SIDECAR_MASTERS, "factory/pipeline/map/**/*"),
    # Repo runs check_hand_tables.py on the checkout: entities.csv and the CSV masters it names
    "unit-guards test_check_hand_tables": ENTITY_MASTERS,
    # the gallery against the loco master and the photo metadata
    "unit-guards test_check_fleet_gallery": (
        "ops/hart-ops/data/locos.csv",
        "ops/hart-ops/data/image_metadata.csv",
        "www/data/fleet-gallery.json",
    ),
    # check_locos.py on the checkout, and publish on copies of the master and the queue
    "unit-guards test_check_locos": (
        "ops/hart-ops/data/locos.csv",
        "ops/hart-ops/data/locos.columns.csv",
        "ops/hart-ops/data/loco_queue.csv",
    ),
    "unit-guards test_check_roster": ("ops/hart-ops/data/locos.csv",),
    "unit-guards test_check_json": (
        "ops/hart-ops/operator_logos/party_logo_map.json",
        "www/data/gallery.json",
        "www/data/invites.json",
        "www/scripts/provenance.json",
        "www/scripts/published-files.json",
        "www/scripts/share-cards.json",
    ),
    # the step manifest's writers against the map's boxes (manifest.repo())
    "unit-guards test_manifest_writers": ("factory/pipeline/map/**/*",),
    # the map's lines, facets and step times on the committed map and docs/pipeline-map/timings.json
    "unit-guards test_pipeline_map_eff": ("factory/pipeline/map/**/*", "docs/pipeline-map/timings.json"),
    "unit-guards test_pipeline_map_facets": ("factory/pipeline/map/**/*", "docs/pipeline-map/timings.json"),
    "unit-guards test_pipeline_map_line": ("factory/pipeline/map/**/*",),
    "unit-guards test_step_timings": ("docs/pipeline-map/timings.json",),
    # its run of orient.py's short form on the checkout lists wiki/projects/ and reads each page's status, and the
    # dashboard check reads the report cards' master beside them
    "unit-guards test_orient": ("wiki/projects/*.md", "docs/report-cards/scores.json"),
    # it runs check_data_readers.py over every tracked .py (docs/, ops/ and www/ included)
    "unit-guards test_check_data_readers": ("**/*.py",),
    # the card pipeline's car tools and the host packages' files it compares with the hosts' copies
    "unit-hosts test_host_copies": ("ops/hart-ops/card_pipeline/**/*", "ops/packages/**/*"),
    "unit-hosts test_operating": ("wiki/decisions/ADR-025-operating-flag.md",),  # why: traced, it quotes the ADR
    # the roster master's link to the loco master
    "unit-hosts test_roster_master": ("ops/hart-ops/data/locos.csv",),
    # test_docs_index, test_live_paths and test_pull_tables run their tools in scratch trees only: no line here
    "unit-jmri test_infer_block_lengths": ("docs/jmri/speedmatching/profile-2026-11-08/block_events.csv",),
    "unit-jmri test_speedmatch": ("docs/jmri/speedmatching/profile-2026-11-08/block_events.csv",),
    "unit-jmri test_speedmatch_distance": ("docs/jmri/speedmatching/RUNBOOK.md",),
    # the speed table from the 2026-11-08 profile's laps and results
    "unit-jmri test_speedmatch_speed_table": (
        "docs/jmri/speedmatching/profile-2026-11-08/manual_laps.csv",
        "docs/jmri/speedmatching/profile-2026-11-08/results.csv",
    ),
    # the committed track-length page it compares
    "unit-jmri test_export_track_lengths": ("docs/jmri/TRACK_LENGTHS.md",),
    # the website page shares the live page's ids; its node run reads stdin only
    "unit-jmri test_speedmatch_site_export": ("www/ai/speed-runs.html",),
}
# why: rows of EXTRA kept in a CSV, a table in code may not grow (check_hand_tables): job, pattern
for _row in csv.DictReader((Path(__file__).with_name("unit_extra.csv")).read_text(encoding="utf-8").splitlines()):
    EXTRA[_row["job"]] = (*EXTRA.get(_row["job"], ()), _row["pattern"])
# "kind test" of EXTRA -> the -k filter factory/ci/docs_unit_tests.py runs it with: the one class that reads docs
DOCS_K: dict[str, str] = {
    "unit-jmri test_speedmatch_distance": "RunnerSource.",
    "unit-guards test_check_docs_only": "DocsUnitTests.",
    "unit-guards test_agent_docs_map": "AgentFrontMatter.",
}  # RUNBOOK.md's log tags


def test_key(name: str) -> str | None:
    """ "kind test" for job `name` ("unit-hosts test_deploy_gates.SomeTest" -> "unit-hosts test_deploy_gates"), or
    None for a job named by its kind alone."""
    parts = name.split(" ", 2)
    return f"{parts[0]} {parts[1].split('.')[0]}" if len(parts) > 1 else None


def declared(name: str) -> tuple[str, ...] | None:
    """The patterns unit job `name` may read (its kind's, its test file's EXTRA line and factory/check.sh), or None for
    a job of no kind in BY_KIND."""
    pats = BY_KIND.get(name.split(" ", 1)[0])
    if pats is None:
        return None
    tk = test_key(name)
    extra = EXTRA.get(tk, ()) if tk else ()
    return tuple(dict.fromkeys((*pats, *extra, "factory/check.sh")))


def check_tables() -> None:
    """Every EXTRA and DOCS_K key is "<kind in BY_KIND> <test file>". Raises ValueError."""
    for label, table in (("EXTRA", EXTRA), ("DOCS_K", DOCS_K)):
        for tk in table:
            parts = tk.split(" ")
            if len(parts) != 2 or parts[0] not in BY_KIND or not parts[1]:
                raise ValueError(f'unit_decls.{label}: {tk!r} is not "<kind in BY_KIND> <test file>"')
