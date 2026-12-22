#!/usr/bin/env hart-python
# why: the import links of the pipeline map (ADR-037): from each Python file a script imports to the script, "gen": "imports"
# why: modules are looked up under the repo root, tools/hartlib/src, ops/lib, the script folder and each folder above it
# why: "quiet": true marks an import link the page draws only beside a focused box; map_imports_drawn.csv lists the ones drawn always (they replaced hand links)
# why: importlib, sys.path edits, Jython 2 sources and child-process calls stay hand-kept links, and so does a pair a hand link draws

from __future__ import annotations

import ast
import csv
import hashlib
import json
import os
import subprocess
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


def _walk(tree: ast.AST) -> list[tuple[int, str, tuple[str, ...]]]:
    out: list[tuple[int, str, tuple[str, ...]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend((0, a.name, ()) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.append((node.level, node.module or "", tuple(a.name for a in node.names)))
    return out


# why: JOB 32 step 4. The import statements of a file are a function of its text alone, so they are kept by the text's
# why: hash (the parse of 560 files is most of the map's 2.3 s); the file holds a key of this file's bytes and the
# why: Python version, so an edit here or another Python drops every entry. reuse(False), the --full build, reads none.
_REUSE = [True]
_SAVED: list[dict[str, list] | None] = [None]
_USED: dict[str, list] = {}


def reuse(on: bool) -> None:
    _REUSE[0], _SAVED[0] = on, None
    _USED.clear()


def _store_path() -> Path | None:
    try:
        from hartlib.core import paths as hart_paths

        return hart_paths.cache_dir("map-imports") / "names.json"
    except (
        ImportError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ):  # why: no checkout to resolve: parse each file
        return None


def _code_key() -> str:
    return hashlib.sha256(Path(__file__).read_bytes() + repr(sys.version_info[:2]).encode()).hexdigest()


def _saved() -> dict[str, list]:
    if _SAVED[0] is None:
        _SAVED[0] = {}
        path = _store_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path and _REUSE[0] else {}
            if data.get("code") == _code_key() and isinstance(data.get("names"), dict):
                _SAVED[0] = data["names"]
        except (OSError, ValueError, AttributeError):
            pass
    return _SAVED[0]


def _names(text: str) -> list[tuple[int, str, tuple[str, ...]]]:
    key = hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()
    row = _saved().get(key)
    if not (isinstance(row, list) and all(isinstance(r, list) and len(r) == 3 for r in row)):
        row = [[lv, mod, list(names)] for lv, mod, names in _walk(ast.parse(text))]
    _USED[key] = row
    return [(lv, mod, tuple(names)) for lv, mod, names in row]


def save() -> None:
    # why: only the files this run read are kept, so a deleted file does not pile up; a failed write is not an error
    path = _store_path()
    if not path or not _USED:
        return
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({"code": _code_key(), "names": _USED}), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)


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
        found = _names((root / script).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return []
    out: list[str] = []
    for level, module, names in found:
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
    save()
    return {**data, "edges": [*data["edges"], *new]}


def read_drawn(path: Path = DRAWN) -> set[tuple[str, str]]:
    try:
        with path.open(encoding="utf-8", newline="") as fh:
            return {(r["from"], r["to"]) for r in csv.DictReader(fh)}
    except (OSError, KeyError) as err:
        raise MapImportsError(f"cannot read {path.name}: {err}") from err
