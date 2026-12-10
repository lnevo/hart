"""Facts for the session 4 designs, read from the repo's source files (never typed in here).

Control points: the interlockings of every level, read through hartlib (railroad_facts.read_interlockings).
Jobs: www/data/briefing.json, section "jobs" (the crew board order the primer prints).
Job colours and the colour key: ops/hart-ops/data/crew.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
BRIEFING = ROOT / "www/data/briefing.json"
CREW = ROOT / "ops/hart-ops/data/crew.json"
LEVEL_NAMES = {"1": "Staging", "2": "Main", "3": "Upper"}
# The primer calls the yardmaster and dispatcher jobs by title; crew.json codes them by sheet.
ALIAS = {"Yardmaster": "YM-01", "Dispatcher": "DS-01"}


def control_points() -> list[dict]:
    """One dict per interlocking: name, level name, switch numbers (strings), in file order (read through hartlib)."""
    from hartlib.layout import railroad_facts

    return [
        {"name": i.name, "level": LEVEL_NAMES[str(i.level)], "switches": list(i.switches)}
        for i in railroad_facts.read_interlockings(railroad_facts.Sources.under().interlockings)
    ]


def board_jobs() -> list[dict]:
    """The jobs of the primer's crew board, in its order, each with its colour ids where crew.json has the job."""
    sections = json.loads(BRIEFING.read_text())["sections"]
    jobs = next(s for s in sections if s.get("id") == "jobs")["jobs"]
    colours = {j["code"]: j.get("colors", []) for j in json.loads(CREW.read_text())["jobs"]}
    return [
        {"code": j["code"], "name": j["name"], "colors": colours.get(ALIAS.get(j["code"], j["code"]), [])} for j in jobs
    ]


def colour_key() -> list[dict]:
    """The destination colours of crew.json: id, label, hex, ink, dest, train."""
    return json.loads(CREW.read_text())["colors"]
