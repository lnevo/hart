"""The folder, submodule and module names and file counts library/repository-guide.html states, read from git's
index; www/scripts/repo_guide_page.py describes them and fills the page."""

from __future__ import annotations

import configparser
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT  # noqa: E402

ROOT = REPO_ROOT


class Values(TypedDict):
    folders: list[str]  # top-level tracked folders but the dot folders
    submodules: list[str]  # paths in .gitmodules
    layout: list[str]  # folders under jmri/layouts/hart/
    modules: list[str]  # hartlib and hartops modules
    scripts: int
    ops: int


def _git(*args: str, root: Path) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def _index(root: Path) -> list[str]:
    """Every path in git's index: what the next commit holds, so check.sh before a commit sees what CI will."""
    return [p for p in _git("ls-files", "-z", root=root).split("\0") if p]


def _dirs(files: list[str], under: str) -> set[str]:
    """The folders directly under `under` ("" for the top) that hold an indexed file."""
    depth = under.count("/")
    return {p.split("/")[depth] for p in files if p.startswith(under) and p.count("/") > depth}


def gather(root: Path = ROOT) -> Values:
    files = _index(root)
    gm = configparser.ConfigParser()
    gm.read_string(_git("show", ":.gitmodules", root=root))
    lib = "tools/hartlib/src/hartlib/"
    ops_lib = "ops/lib/hartops/"  # why: Operations' modules, once hartlib.ops: described with the hartlib modules
    mods = {
        Path(p).stem for p in files if p.startswith(lib) and p.endswith(".py") and p[len(lib) :].count("/") <= 1
    } | {Path(p).stem for p in files if p.startswith(ops_lib) and p.endswith(".py") and "/" not in p[len(ops_lib) :]}
    mods -= {"__init__"}
    found = counts(files)
    return Values(
        folders=sorted(d for d in _dirs(files, "") if not d.startswith(".")),
        submodules=[gm[s]["path"] for s in gm.sections()],
        layout=sorted(_dirs(files, "jmri/layouts/hart/")),
        modules=sorted(mods),
        scripts=found["scripts"],
        ops=found["ops"],
    )


def counts(files: Iterable[str]) -> dict[str, int]:
    # why: a pure function of the file list, so the golden check (factory/pipeline/golden_counts.py) can run it
    files = list(files)
    return {
        # why: files directly in scripts/, not its tests or speedmatch folders
        "scripts": sum(1 for p in files if p.startswith("jmri/layouts/hart/scripts/") and p.count("/") == 4),
        "ops": sum(1 for p in files if p.startswith("jmri/layouts/hart/operations/") and p.endswith(".xml")),
    }
