"""The numbers and lists pages state about the checkout, one JSON file a page in the site package. The site build
fills its pages from these files and does not publish them."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import json
import subprocess
from pathlib import Path

import agents_facts
import jmri_additions_facts
import layout_docs_facts
import repo_guide_facts
import tables_data
import tables_facts

FOLDER = "page-values"
# name -> (the page in the site it fills, what works its values out from the checkout)
PAGES: dict[str, tuple[str, Callable[[], object]]] = {
    "tables-file": ("behind/tables-file.html", tables_facts.gather),
    "jmri-additions": ("behind/jmri-additions.html", jmri_additions_facts.gather),
    "repository-guide": ("library/repository-guide.html", repo_guide_facts.gather),
    "layout-docs": ("behind/layout-docs.html", layout_docs_facts.gather),
    "agents": ("behind/agents.html", agents_facts.gather),
}
# what a gather raises when the checkout cannot give the values; the page that reads them decides what that stops
ERRORS = (
    tables_data.BrowserDataError,
    tables_facts.PageError,
    jmri_additions_facts.PageError,
    agents_facts.PageError,
    layout_docs_facts.PageError,
    subprocess.CalledProcessError,
    OSError,
    ValueError,
)


def rel(name: str) -> str:
    return f"{FOLDER}/{name}.json"


def write(folder: Path, names: Iterable[str] | None = None) -> list[str]:
    """Write the values of each page in `names` (all by default) into the package `folder`, or why they could not be
    worked out; returns the paths written."""
    made = []
    for name in PAGES if names is None else names:
        try:
            data = {"values": PAGES[name][1]()}
        except ERRORS as err:
            data = {"error": str(err)}
        out = folder / rel(name)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
        made.append(rel(name))
    return made


def get(name: str, error: type[Exception], folder: Path | None = None):
    """The values of page `name` from the package `folder`, raising `error` with the reason the package holds instead;
    with no folder, worked out from the checkout now."""
    if folder is None:
        return PAGES[name][1]()
    data = json.loads((folder / rel(name)).read_text(encoding="utf-8"))
    if "error" in data:
        raise error(data["error"])
    return data["values"]
