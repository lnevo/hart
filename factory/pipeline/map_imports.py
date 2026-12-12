#!/usr/bin/env hart-python
# why: the import links of the pipeline map (ADR-037): from each Python file a script imports to the script, "gen": "imports"
# why: modules are looked up under the repo root, tools/hartlib/src, ops/lib, the script folder and each folder above it
# why: "quiet": true marks an import link the page draws only beside a focused box; map_imports_drawn.csv lists the ones drawn always (they replaced hand links)
# why: importlib, sys.path edits, Jython 2 sources and child-process calls stay hand-kept links, and so does a pair a hand link draws

from __future__ import annotations

import ast
import csv
import sys
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
GEN = "imports"
LABEL = "imports"
HARTLIB_SRC = "tools/hartlib/src"
# why: the domain libraries a script reaches with hartlib.root.use("ops/lib"); H2 adds "jmri/lib"
LIB_FOLDERS = ("ops/lib",)


class MapImportsError(Exception):
    pass


DRAWN = ROOT / "factory" / "pipeline" / "map_imports_drawn.csv"


def _names(tree: ast.AST) -> list[tuple[int, str, tuple[str, ...]]]:
    out: list[tuple[int, str, tuple[str, ...]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend((0, a.name, ()) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.append((node.level, node.module or "", tuple(a.name for a in node.names)))
    return out


def _roots(script: str, level: int) -> list[str]:
    folder = Path(script).parent
    if level:
        up = folder
        for _ in range(level - 1):
            up = up.parent
        return [up.as_posix().removeprefix(".")]
    near = [p.as_posix() for p in [folder, *folder.parents] if p.as_posix() != "."]
    return [*near, "", HARTLIB_SRC, *LIB_FOLDERS]


def _candidates(root: str, module: str, names: tuple[str, ...]) -> list[str]:
    base = "/".join(part for part in (root, *module.split(".")) if part)
    found = [f"{base}.py", f"{base}/__init__.py"] if module else [f"{root}/__init__.py".lstrip("/")]
    found.extend(f"{base}/{n}.py".lstrip("/") for n in names)
    return found


def imported_files(script: str, known: set[str], root: Path = ROOT) -> list[str]:
    try:
        tree = ast.parse((root / script).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return []
    out: list[str] = []
    for level, module, names in _names(tree):
        for r in _roots(script, level):
            hits = [c for c in _candidates(r, module, names) if c in known and c != script]
            if hits:
                out.extend(h for h in hits if h not in out)
                break
    return out


def regenerate(data: dict[str, Any], root: Path = ROOT) -> dict[str, Any]:
    by_path = {n["path"]: n["id"] for n in data["nodes"] if str(n.get("path", "")).endswith(".py")}
    drawn = {(e["from"], e["to"]) for e in data["edges"]}
    drawn |= {(b, a) for a, b in drawn}
    new = []
    loud = read_drawn()
    for script, sid in by_path.items():
        for imp in imported_files(script, set(by_path), root):
            pair = (by_path[imp], sid)
            if pair not in drawn:
                drawn.add(pair)
                quiet = pair not in loud
                new.append(
                    {"from": pair[0], "to": pair[1], "label": LABEL, "gen": GEN, **({"quiet": True} if quiet else {})}
                )
    return {**data, "edges": [*data["edges"], *new]}


def read_drawn(path: Path = DRAWN) -> set[tuple[str, str]]:
    try:
        with path.open(encoding="utf-8", newline="") as fh:
            return {(r["from"], r["to"]) for r in csv.DictReader(fh)}
    except (OSError, KeyError) as err:
        raise MapImportsError(f"cannot read {path.name}: {err}") from err
