"""The unit jobs' declarations: the files each check.sh unit job may read. factory/ci/select_checks.py uses them to pick
the unit jobs a pull request runs. A job is named "<kind>" or "<kind> <test file>[.Class]", as factory/check.sh queues
it. The kinds of check.sh's LOCAL_KINDS declare nothing: CI runs a few files of them, every time."""

from __future__ import annotations

import csv
from pathlib import Path

# Folder groups. TOOLS is the code and its tests; LAYOUT the shared source and generated data every build reads.
TOOLS = ("tools/**/*", "factory/**/*")
LAYOUT = ("jmri/**/*", "cats/**/*")
# Under .claude/: the code (settings, hooks, commands, the skills' scripts and pages) is in CODE. The skills' and
# subagents' Markdown is not: a change to it alone is docs (factory/ci/changed_kind.py CLAUDE_DOCS).
CLAUDE_CODE = (
    ".claude/*",
    ".claude/hooks/**/*",
    ".claude/commands/**/*",
    ".claude/workflows/**/*",
    ".claude/skills/**/*.sh",
    ".claude/skills/**/*.html",
)
REPO_FILES = (
    "Makefile",
    "AGENTS.md",
    "requirements.txt",
    ".github/**/*",
    ".githooks/**/*",
    *CLAUDE_CODE,
    ".vscode/**/*",
)
CODE = (*TOOLS, *LAYOUT, "ops/lib/**/*", *REPO_FILES)  # what a unit job reads unless it says more
# why: the unit kinds' traced reads and their groups, rows in unit_reads.csv (no check holds a table to a CSV): "@NAME" is a group
READS: dict[str, tuple[str, ...]] = {"CODE": CODE, "LAYOUT": LAYOUT, "REPO_FILES": REPO_FILES}
for _row in csv.DictReader(Path(__file__).with_name("unit_reads.csv").read_text(encoding="utf-8").splitlines()):
    _p = _row["pattern"]
    READS[_row["name"]] = (*READS.get(_row["name"], ()), *(READS[_p[1:]] if _p.startswith("@") else (_p,)))
RUNNER, LAYOUT_READS = READS["RUNNER"], READS["LAYOUT_READS"]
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
# why: the one list of test folders (test_unit_imports), each with its check.sh job or None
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
    # build_panels.sh (bash, untraced) runs stand-in steps in test_build_panels. Outside CODE the real steps read
    # only what the schematic step
    # does: docs/ops, the crew master and industries.csv through the publications code, the station map pages and
    # the site's crew.json and publications.json (factory/pipeline/panels.toml, step "schematic")
    "unit-schematic": (
        *CODE,
        *LAYOUT_READS,
        "docs/ops/**/*",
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
    "unit-cats": (*LAYOUT_READS, "ops/hart-ops/card_pipeline/**/*", "tools/hosts/**/*"),
}
BY_KIND.update({k: v for k, v in READS.items() if k.startswith("unit-")})
LISTED_KINDS = frozenset(BY_KIND)
for _job in filter(None, TEST_FOLDERS.values()):
    BY_KIND.setdefault(_job.split(" ", 1)[0], CODE)


def declared(name: str) -> tuple[str, ...] | None:
    """The patterns unit job `name` may read (its kind's and factory/check.sh), or None for a job of no kind in BY_KIND."""
    pats = BY_KIND.get(name.split(" ", 1)[0])
    if pats is None:
        return None
    return tuple(dict.fromkeys((*pats, "factory/check.sh")))
