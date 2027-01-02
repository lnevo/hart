"""The area and topic of one code file, for the Code Size page.

The areas are the seven domains of wiki/platform.md, by path; a topic is what the file is for, by path and name.
"""

from __future__ import annotations

import re

OTHER = "Other"  # why: a path no rule knows still counts and shows, and never fails the feed

AREAS = {
    "Core": ("tools/hartlib/", "tools/env/"),
    "Layout": (
        *("jmri/", "cats/", "tools/signal_twin/", "tools/cats/", "tools/hartlib/src/hartlib/layout/"),
        *("docs/jmri/", "docs/ctc/", "docs/parked/", "docs/ops/schematic-system-draft", "docs/ops/stations/"),
        *("docs/wiring/lcos/lcos_signal_logic", "docs/wiring/lcos/lcos_signal_plan_notes"),
        "docs/wiring/scripts/sml_snapshot.py",
    ),
    "Control": (
        "tools/hosts/",
        "tools/mqtt/",
        "tools/mqtt-mimic/",
        "tools/hartlib/src/hartlib/control/",
        "docs/hosts/",
    ),
    "Operations": (
        *("ops/", "docs/ops/", "jmri/layouts/hart/operations/", "jmri/layouts/hart/roster/"),
        "jmri/resources/roster/",
    ),
    "Documents": ("docs/wiring/", "docs/ap/", "docs/benchwork/"),
    "Site": ("www/", "docs/website/", "docs/ctc/history/", "tools/ctc_history/"),
    "Factory": (
        *("factory/", ".claude/", ".github/", ".githooks/", ".vscode/", "wiki/", "docs/agent/", "docs/report-cards/"),
        *("docs/pipeline-map/", "tools/api-jobs/", "Makefile"),
    ),
}
PREFIXES = sorted(((p, area) for area, ps in AREAS.items() for p in ps), key=lambda row: -len(row[0]))

# why: the first match wins, so a narrow purpose stands above the wide folder it lives in
SUBJECTS = [
    (name, re.compile(pattern, re.IGNORECASE))
    for name, pattern in (
        ("Speed matching", r"speed_?match|speed_?runs?|speed_?profile"),
        (
            "Agents and sessions",
            r"^\.claude/|^factory/agent/|^tools/api-jobs|^www/scripts/ux_|/test_ux_|test_(guards|decisions|housekeeping"
            r"|clear_|session|launch_log|capacity|api_pace|age_prune|held_prune|inflight|lanes|owner_notify|tab_title"
            r"|report_cards|statusline|pool_|crew_archive|proposed|job_|subagent|codex|events|retired|advisor)",
        ),
        (
            "Status and build times",
            r"^factory/status|^www/admin|^www/astro/src/.*/admin|build_times|test_status|test_portal_(inputs|skip)|admin_|check_admin|rules_page",
        ),
        (
            "Shipping",
            r"^factory/(ship|land)|test_(ship|land|ready)|ship_land|deploy_hartrailroad|test_deploy_(script|guards)",
        ),
        ("Checks and tests", r"^factory/|^\.github/|^Makefile$"),
        ("Computers", r"^tools/(hosts|env)"),
        ("Signals", r"signal|mast|(^|/)(test_)?sml|head_(rules|plan|ports)|aspect|bumper"),
        ("Wiring", r"^docs/wiring|lcos|wiring|node_|pin_"),
        ("Site pages", r"share_card|glossary"),
        (
            "Car cards and rosters",
            r"card|/cars?_|test_cars|car_image|crop|intake|roster|loco|fleet|engine_lookup|backdrop",
        ),
        ("Publications", r"station_?map|station_sets|publications|ooxml|primer|_sheet|docs/ops|packages"),
        ("Trains", r"^ops/|(^|[/_])sts([_/.]|$)|waybill|operations|crew|train|dispatcher|switch_list"),
        ("Photos and history", r"photo|archive|gallery|album|lineage|ctc_history|film"),
        ("Games and study", r"^www/(play|exam|option)|exam|play_|game"),
        ("Track plan", r"benchwork|helix|anyrail|plan_lengths|track_plan|build-plans"),
        ("Site pages", r"^www/|jmri/build/site"),
        ("Computers", r"deploy|panelpro"),
        ("Messages and sensors", r"mqtt|sensor|mimic|occupancy|detector"),
        ("Dispatcher desks", r"cats"),
        ("Panels and track diagrams", r"^jmri/build|tables|panel|schematic|^tools/hartlib/src/hartlib/layout"),
        ("Layout scripts", r"^jmri/"),
    )
]
# why: where a subject is a poor name inside an area, the name it has there
IN_AREA = {
    "Layout": {
        "Car cards and rosters": "Trains and rosters",
        "Trains": "Trains and rosters",
        "Computers": "Layout scripts",
        "Publications": "Panels and track diagrams",
        "Site pages": "Layout pages",
    },
    "Site": {
        "Agents and sessions": "Page checks",
        "Signals": "Games and study",
        "Status and build times": "Admin and build times",
        "Shipping": "Site deploys",
        "Track plan": "Plans, maps and wiring",
        "Publications": "Plans, maps and wiring",
        "Wiring": "Plans, maps and wiring",
        "Car cards and rosters": "Fleet and crews",
        "Trains": "Fleet and crews",
    },
}
CREW = re.compile(r"crew|yardmaster|operator_|ops_masters|operating_instructions|dispatcher_train_list|dispatch_yard")


def area_of(path: str) -> str:
    return next((area for prefix, area in PREFIXES if path.startswith(prefix)), OTHER)


def control_topic(path: str) -> str:
    if path.startswith("tools/mqtt"):
        return "Messages and sensors"
    if re.search(r"deploy|stage_harness", path):
        return "Deploys"
    return "Signal checks" if "sml_qa" in path else "Layout computers"


def operations_topic(path: str, subject: str) -> str:
    if subject == "Car cards and rosters" or "waybill" in path:
        return "Car cards and rosters"
    if CREW.search(path):
        return "Crew instructions and lists"
    if re.search(r"station_map|station_compass|map_revision", path):
        return "Station maps"
    if subject == "Publications" or "industry_facts" in path:
        return "Publications"
    return "Trains and traffic"


def topic_of(path: str, area: str) -> str:
    subject = next((name for name, pattern in SUBJECTS if pattern.search(path)), OTHER)
    if area == "Core":
        return "Setup" if path.startswith("tools/env/") else "Shared library"
    if area == "Control":
        return control_topic(path)
    if area == "Operations":
        return operations_topic(path, subject)
    if area == "Documents" and path.startswith("docs/benchwork/"):
        return "Benchwork"
    if area == "Layout" and subject == "Signals" and "master" in path:
        return "Panels and track diagrams"
    if area == "Site" and "deploy_" in path and subject != "Agents and sessions":
        return "Site deploys"
    return IN_AREA.get(area, {}).get(subject, subject)
