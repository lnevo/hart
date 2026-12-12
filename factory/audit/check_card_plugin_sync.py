#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import ast
import copy
import csv
import hashlib
import io
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LEDGER = "ops/hart-ops/card_plugin_sync.csv"
HART_DIR = "ops/hart-ops/card_pipeline"
PLUGIN_DIR = "external/model-railroad-skills/plugins/car-cards/cards"
COLUMNS = ["hart_function", "plugin_function", "status", "hart_hash", "plugin_hash", "note"]
STATUSES = frozenset({"same", "by-design", "pending-upstream", "pending-port"})
DESCRIPTION = (
    f"Fail when a function {LEDGER} lists changed in HART's card_pipeline or in the car-cards plugin without its row "
    "changing. Each side is read as text (ast, never imported) and the whole function is hashed: decorators, argument "
    "names, defaults and body, with the docstring, name and type annotations left out. "
    "The plugin side is skipped when the submodule is not checked out. --write sets the hashes of every row."
)


@dataclass(frozen=True)
class Side:
    name: str
    folder: Path


def function_text_hash(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    fn = copy.deepcopy(fn)
    body = fn.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        if isinstance(body[0].value.value, str):
            body = body[1:]
    fn.body = body or [ast.Pass()]
    fn.name = "f"
    fn.returns = None
    a = fn.args
    for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]:
        if arg is not None:
            arg.annotation = None
    text = ast.unparse(fn)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def find_function(tree: ast.Module, dotted: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    scope: list[ast.stmt] = tree.body
    *outer, last = dotted.split(".")
    for name in outer:
        cls = next((n for n in scope if isinstance(n, ast.ClassDef) and n.name == name), None)
        if cls is None:
            return None
        scope = cls.body
    return next((n for n in scope if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == last), None)


def function_hash(folder: Path, ref: str, cache: dict[Path, ast.Module]) -> str | None:
    module, _, dotted = ref.partition(".")
    path = folder / f"{module}.py"
    if not dotted or not path.is_file():
        return None
    if path not in cache:
        cache[path] = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    fn = find_function(cache[path], dotted)
    return None if fn is None else function_text_hash(fn)


def read_ledger(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != COLUMNS:
            raise ValueError(
                f"{path.name}: columns must be {','.join(COLUMNS)}, not {','.join(reader.fieldnames or [])}"
            )
        return list(reader)


def write_ledger(path: Path, rows: Iterable[dict[str, str]]) -> None:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")


def problems(rows: list[dict[str, str]], sides: list[Side], write: bool = False) -> list[str]:
    out: list[str] = []
    seen: set[tuple[str, str]] = set()
    cache: dict[Path, ast.Module] = {}
    for n, row in enumerate(rows, 2):
        where = f"{LEDGER} line {n} ({row['hart_function']})"
        pair = (row["hart_function"], row["plugin_function"])
        if pair in seen:
            out.append(f"{where}: the pair is listed twice")
        seen.add(pair)
        if row["status"] not in STATUSES:
            out.append(f"{where}: status {row['status']!r} is not one of {', '.join(sorted(STATUSES))}")
        for side in sides:
            ref = row[f"{side.name}_function"]
            now = function_hash(side.folder, ref, cache)
            if now is None:
                out.append(f"{where}: {side.name} function {ref} is not in {side.folder.name}/")
            elif write:
                row[f"{side.name}_hash"] = now
            elif row[f"{side.name}_hash"] != now:
                out.append(
                    f"{where}: {side.name} function {ref} changed (hash {now}, the row has "
                    f"{row[f'{side.name}_hash'] or 'none'}). Compare it with its pair, set status, then run "
                    f"factory/audit/check_card_plugin_sync.py --write"
                )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=DESCRIPTION)
    ap.add_argument("--write", action="store_true", help="set every row's hashes to the functions as they are now")
    ap.add_argument("--plugin", type=Path, help=f"the plugin's cards/ folder (default {PLUGIN_DIR})")
    args = ap.parse_args(argv)
    ledger = ROOT / LEDGER
    rows = read_ledger(ledger)
    sides = [Side("hart", ROOT / HART_DIR)]
    plugin = args.plugin or ROOT / PLUGIN_DIR
    if plugin.is_dir():
        sides.append(Side("plugin", plugin))
    else:
        print(f"card plugin sync: {plugin} is not checked out; the plugin side is skipped")
    found = problems(rows, sides, write=args.write)
    if args.write:
        write_ledger(ledger, rows)
        print(f"card plugin sync: wrote the hashes of {len(rows)} rows ({', '.join(s.name for s in sides)})")
    for line in found:
        print(line)
    if found:
        return 1
    if not args.write:
        print(f"card plugin sync: {len(rows)} rows agree ({', '.join(s.name for s in sides)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
