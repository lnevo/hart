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
COLUMNS = [
    "hart_function",
    "plugin_function",
    "status",
    "hart_hash",
    "plugin_hash",
    "hart_consts",
    "plugin_consts",
    "note",
]
STATUSES = frozenset({"same", "by-design", "pending-upstream", "pending-port"})
DESCRIPTION = (
    f"Fail when a function {LEDGER} lists changed in HART's card_pipeline or in the car-cards plugin without its row "
    "changing. Each side is read as text (ast, never imported) and the whole function is hashed: decorators, argument "
    "names, defaults and body, with the docstring, name and type annotations left out. "
    "The module constants a function reads (a name assigned at the top of its module or imported from a sibling "
    "module, and the settings an attribute chain such as crop_settings.CROP.span.x reaches) are fingerprinted by "
    "value in the hart_consts and plugin_consts columns, empty when it reads none, so a changed value fails too. "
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


def parse_module(path: Path, cache: dict[Path, ast.Module]) -> ast.Module | None:
    if not path.is_file():
        return None
    if path not in cache:
        cache[path] = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return cache[path]


# why: `Y0, Y1 = 0.36, 0.90` binds two constants; each name gets its own element when the value has the same shape, otherwise the whole value.
def target_names(target: ast.expr, value: ast.expr) -> dict[str, ast.stmt]:
    if isinstance(target, ast.Name):
        return {target.id: ast.Assign(targets=[target], value=value)}
    if not isinstance(target, (ast.Tuple, ast.List)):
        return {}
    parts: list[ast.expr] = [value] * len(target.elts)
    if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts):
        parts = list(value.elts)
    out: dict[str, ast.stmt] = {}
    for elt, part in zip(target.elts, parts):
        out.update(target_names(elt, part))
    return out


def module_names(tree: ast.Module) -> dict[str, ast.stmt]:
    out: dict[str, ast.stmt] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                out.update(target_names(t, node.value))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            out[node.target.id] = node
        elif isinstance(node, ast.ClassDef):
            out[node.name] = node
        elif isinstance(node, ast.ImportFrom) and node.level <= 1:
            out.update({(a.asname or a.name): node for a in node.names})
        elif isinstance(node, ast.Import):
            out.update({(a.asname or a.name): node for a in node.names})
    return out


def local_names(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    out = {a.arg for a in ast.walk(fn.args) if isinstance(a, ast.arg)}
    return out | {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def attribute_chains(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[list[str]]:
    out: list[list[str]] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, (ast.Attribute, ast.Name)):
            chain: list[str] = []
            cur: ast.AST = node
            while isinstance(cur, ast.Attribute):
                chain.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name) and isinstance(cur.ctx, ast.Load):
                out.append([cur.id, *reversed(chain)])
                return
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(fn)
    return out


# why: `frame = CROP.frame` binds a settings object once; later `frame.x` reads follow the source chain. A name bound more than once is not resolved.
def local_aliases(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, list[str]]:
    stores: dict[str, int] = {}
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            stores[n.id] = stores.get(n.id, 0) + 1
    out: dict[str, list[str]] = {}
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            name = n.targets[0].id
            chain: list[str] = []
            cur: ast.expr = n.value
            while isinstance(cur, ast.Attribute):
                chain.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name) and chain and stores[name] == 1 and cur.id != name:
                out[name] = [cur.id, *reversed(chain)]
    return out


def field_default(cls: ast.ClassDef, name: str, call: ast.Call | None) -> ast.expr | None:
    for kw in call.keywords if call else []:
        if kw.arg == name:
            return kw.value
    for node in cls.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            v = node.value
            if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "field":
                for kw in v.keywords:
                    if kw.arg == "default":
                        return kw.value
                    if kw.arg == "default_factory":
                        return ast.Call(func=kw.value, args=[], keywords=[])
                return None
            return v
    return None


# why: a dataclass instance still standing at the end of the chain (a whole-object use, or a settings object bound to a local alias) gets every field default and constructor keyword fingerprinted, nested settings included.
def expand_instance(tree: ast.Module, value: ast.expr, depth: int = 0) -> list[str]:
    if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)) or depth > 4:
        return []
    cls = module_names(tree).get(value.func.id)
    if not isinstance(cls, ast.ClassDef):
        return []
    out: list[str] = []
    for node in cls.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            default = field_default(cls, name, value)
            if default is not None:
                out.append(f"{value.func.id}.{name}={ast.unparse(default)}")
                out.extend(expand_instance(tree, default, depth + 1))
    out.extend(f"{value.func.id}({kw.arg})={ast.unparse(kw.value)}" for kw in value.keywords if kw.arg)
    return out


# why: a name imported from a sibling module is read there, and a dataclass instance such as crop_settings.CROP is followed through the attributes to the field default; an instance left at the end is expanded to its field values, so a settings change shows.
def constant_piece(
    folder: Path, tree: ast.Module, chain: list[str], cache: dict[Path, ast.Module], depth: int = 0
) -> str | None:
    root, *attrs = chain
    node = module_names(tree).get(root)
    if node is None or depth > 3:
        return None
    if isinstance(node, ast.Import):
        sub = parse_module(folder / f"{node.names[0].name}.py", cache)
        return constant_piece(folder, sub, attrs, cache, depth + 1) if sub and attrs else None
    if isinstance(node, ast.ImportFrom):
        orig = next(a.name for a in node.names if (a.asname or a.name) == root)
        if node.module is None:
            sub = parse_module(folder / f"{orig}.py", cache)
            return constant_piece(folder, sub, attrs, cache, depth + 1) if sub and attrs else None
        sub = parse_module(folder / f"{node.module}.py", cache)
        return constant_piece(folder, sub, [orig, *attrs], cache, depth + 1) if sub else None
    if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
        return None
    value: ast.expr = node.value
    walked = [root]
    for attr in attrs:
        cls = None
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
            found = module_names(tree).get(value.func.id)
            cls = found if isinstance(found, ast.ClassDef) else None
        field = field_default(cls, attr, value if isinstance(value, ast.Call) else None) if cls else None
        if field is None:
            break
        value = field
        walked.append(attr)
    return "\n".join([f"{'.'.join(walked)}={ast.unparse(value)}", *expand_instance(tree, value)])


def constants_fingerprint(
    fn: ast.FunctionDef | ast.AsyncFunctionDef, folder: Path, tree: ast.Module, cache: dict[Path, ast.Module]
) -> str:
    skip = local_names(fn)
    aliases = local_aliases(fn)
    chains = [aliases[c[0]] + c[1:] if c[0] in aliases else c for c in attribute_chains(fn)]
    pieces = {
        piece
        for chain in chains
        if chain[0] not in skip
        for piece in [constant_piece(folder, tree, chain, cache)]
        if piece
    }
    if not pieces:
        return ""
    return hashlib.sha256("\n".join(sorted(pieces)).encode("utf-8")).hexdigest()[:12]


def function_hash(folder: Path, ref: str, cache: dict[Path, ast.Module]) -> tuple[str, str] | None:
    module, _, dotted = ref.partition(".")
    tree = parse_module(folder / f"{module}.py", cache)
    if not dotted or tree is None:
        return None
    fn = find_function(tree, dotted)
    return None if fn is None else (function_text_hash(fn), constants_fingerprint(fn, folder, tree, cache))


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
                continue
            if write:
                row[f"{side.name}_hash"], row[f"{side.name}_consts"] = now
                continue
            redo = "Compare it with its pair, set status, then run factory/audit/check_card_plugin_sync.py --write"
            if row[f"{side.name}_hash"] != now[0]:
                out.append(
                    f"{where}: {side.name} function {ref} changed (hash {now[0]}, the row has "
                    f"{row[f'{side.name}_hash'] or 'none'}). {redo}"
                )
            if row.get(f"{side.name}_consts", "") != now[1]:
                out.append(
                    f"{where}: {side.name} function {ref} reads module constants that changed (fingerprint "
                    f"{now[1] or 'none'}, the row has {row.get(f'{side.name}_consts') or 'none'}). {redo}"
                )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=DESCRIPTION)
    ap.add_argument(
        "--write",
        action="store_true",
        help="set every row's hashes and constants fingerprints to the functions as they are now",
    )
    ap.add_argument("--plugin", type=Path, help=f"the plugin's cards/ folder (default {PLUGIN_DIR})")
    args = ap.parse_args(argv)
    ledger = ROOT / LEDGER
    rows = read_ledger(ledger)
    if not rows:
        print(f"card plugin sync: {LEDGER} has no rows")
        return 1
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
