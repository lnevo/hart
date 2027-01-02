"""The facts the publications shelf takes from elsewhere, filled in when the site is built.

The station maps are drawn from the system schematic, so the site gives them the schematic's revision and date. The
title block's `revision` and `date` in the page's preferences (title_block: the main_upper section of
preferences.json, the last input's; hartlib.layout.layer_files) are the only source. The crew sheets, TT-23 and EQ-01
take theirs, and their source files, from the crew master. site_files() returns the filled file for
jmri/build/site/site_package.py; the committed file leaves these facts out, and this module writes nothing:

- data/publications.json: the `revision` of SM-01 and of each current station map entry, and the `revision` and
  `source` of each entry whose `pub` is a job, the timetable or the scale sheet of the crew master.

The station map pages take the revision from crew.json (www/astro). The archive fields of each map in it (`revision`,
`effective`) describe the earlier hand-drawn sheets and come from the crew master unchanged.

crew_master imports only hartops.operations from hartlib (its callers pass the title block's values in), so importing
it here makes no cycle; it is ops code and stays in ops/hart-ops/publications, loaded from there when site_files()
runs.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from hartlib.layout import layer_files
from hartlib.layout import paths
from .title_block import fields

REPO = paths.REPO_ROOT
WWW = REPO / "www"
CREW_PUB = REPO / "ops/hart-ops/publications"  # crew_master.py, which builds the site's crew.json


def _load(path: Path) -> Any:  # JSON as json.loads returns it
    return json.loads(path.read_text(encoding="utf-8"))


def _crew_master() -> ModuleType:
    """crew_master, from ops/hart-ops/publications; the folder goes at the end of sys.path, so its bare module names
    (crew_master, crew_schema) never shadow another module's."""
    if str(CREW_PUB) not in sys.path:
        sys.path.append(str(CREW_PUB))
    return importlib.import_module("crew_master")


def _publications(pubs: dict[str, Any], crew: dict[str, Any], pages: list[str], rev: str) -> str:
    """publications.json's text with the facts of `crew` (crew.json) and the title block's revision filled in."""
    drawn = {crew["schematic"]["svg"], *pages}
    sheets = {s["pub"]: s for s in (*crew["jobs"], crew["timetable"], crew["scale"])}
    items, found = [], set()
    for item in pubs["items"]:
        if item.get("page") in drawn:
            item = {**item, "revision": rev}
            found.add(item["page"])
        elif sheet := sheets.get(item.get("pub")):
            item = {**item, "revision": sheet["revision"], "source": sheet["source"]}
        elif item.get("pub") and "revision" not in item:
            raise ValueError(f"publications.json: {item['pub']} has no revision, and the crew master has no such sheet")
        items.append(item)
    if missing := sorted(drawn - found):
        raise ValueError(f"publications.json lists no entry for {', '.join(missing)}")
    return json.dumps({**pubs, "items": items}, indent=2, ensure_ascii=False) + "\n"


def site_files(prefs: layer_files.Section | None = None, www: Path = WWW) -> dict[str, bytes]:
    """{path in the site: bytes} of every file this fills, from the committed ones under `www`. ValueError or OSError
    when the crew master does not build or a file does not hold what is filled."""
    rev, effective = fields(prefs)
    crew = json.loads(_crew_master().build((rev, effective)))
    pages = [f"crew/maps/{m['id']}/index.html" for m in crew["maps"]]
    return {"data/publications.json": _publications(_load(www / "data/publications.json"), crew, pages, rev).encode()}
