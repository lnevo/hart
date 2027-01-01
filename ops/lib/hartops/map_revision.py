"""The facts the publications shelf and the station map pages take from elsewhere, filled in when the site is built.

The station maps are drawn from the system schematic, so the site gives them the schematic's revision and date. The
title block's `revision` and `date` in the page's preferences (title_block: the main_upper section of
preferences.json, the last input's; hartlib.layout.layer_files) are the only source. The crew sheets, TT-23 and EQ-01
take theirs, and their source files, from the crew master. site_files() returns the filled files for
jmri/build/site/site_package.py; the committed files leave these facts out, and this module writes nothing:

- data/publications.json: the `revision` of SM-01 and of each current station map entry, and the `revision` and
  `source` of each entry whose `pub` is a job, the timetable or the scale sheet of the crew master;
- crew/maps/<id>/index.html: the publication line each current map page shows before its script runs.

The archive pages (www/crew/maps/archive/) and the archive fields of each map in crew.json (`revision`,
`effective`) describe the earlier hand-drawn sheets and come from the crew master unchanged.

crew_master imports only hartops.operations from hartlib (its callers pass the title block's values in), so importing
it here makes no cycle; it is ops code and stays in ops/hart-ops/publications, loaded from there when site_files()
runs.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from hartlib.layout import layer_files
from hartlib.layout import paths
from .title_block import fields

REPO = paths.REPO_ROOT
WWW = REPO / "www"
PUB_LINE = re.compile(r'(<p class="sheet-pub" id="page-pub">)([^<]*)(</p>)')
CREW_PUB = REPO / "ops/hart-ops/publications"  # crew_master.py, which builds the site's crew.json


def pub_line(pub: str, rev: str, effective: str) -> str:
    return f"Publication {pub} · Revision {rev} · Effective {effective}"


def _load(path: Path) -> Any:  # JSON as json.loads returns it
    return json.loads(path.read_text(encoding="utf-8"))


def _crew_master() -> ModuleType:
    """crew_master, from ops/hart-ops/publications; the folder goes at the end of sys.path, so its bare module names
    (crew_master, crew_schema) never shadow another module's."""
    if str(CREW_PUB) not in sys.path:
        sys.path.append(str(CREW_PUB))
    return importlib.import_module("crew_master")


def _publications(pubs: dict[str, Any], crew: dict[str, Any], pages: dict[str, Any], rev: str) -> str:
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
    when the crew master does not build or a file does not hold the place to fill."""
    rev, effective = fields(prefs)
    crew = json.loads(_crew_master().build((rev, effective)))
    pages = {f"crew/maps/{m['id']}/index.html": m for m in crew["maps"]}
    out = {"data/publications.json": _publications(_load(www / "data/publications.json"), crew, pages, rev)}
    for rel, m in pages.items():
        text = (www / rel).read_text(encoding="utf-8")
        if len(PUB_LINE.findall(text)) != 1:
            raise ValueError(f"{rel}: expected one page-pub line")
        line = pub_line(m["pub"], rev, effective)
        out[rel] = PUB_LINE.sub(rf"\g<1>{line}\g<3>", text)
    return {rel: text.encode("utf-8") for rel, text in out.items()}
