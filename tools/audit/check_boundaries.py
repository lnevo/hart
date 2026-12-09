#!/usr/bin/env python3
"""Domain boundaries of imports and repo path strings: wiki/decisions/ADR-044-platform-domains.md."""

from __future__ import annotations

import argparse
import ast
import csv
import io
import re
import sys
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/pipeline", "tools/audit")
import domains  # noqa: E402
import manifest_base  # noqa: E402
import ratchet_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
BASELINE = "tools/audit/boundaries_baseline.csv"
MANIFEST = "tools/pipeline/map/domains.toml"
FIELDS = ["from", "to", "kind"]
KINDS = ("import", "path")
CORE = "core"
# why: ADR-044's domain table lets Factory read any domain's files; it still imports only Core
READS_ALL = frozenset({"agents"})
HARTLIB_SRC = "tools/hartlib/src"
JYTHON = frozenset({"jmri", "java"})
GLOB_CHARS = re.compile(r"[*?\[]")
SYS_PATH = re.compile(r"^(?:sys\.path\.(?:insert|append|extend)|(?:(?:hartlib\.)?root\.)?use)$")
PY2_IMPORT = re.compile(r"^[ \t]*(?:from[ \t]+([\w.]+)[ \t]+import|import[ \t]+([\w., \t]+))", re.M)
PY2_STRING = re.compile(r"""["']([^"'\n]*/[^"'\n]*)["']""")
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
Key = tuple[str, str, str]


class BoundariesError(Exception):
    pass


@dataclass(frozen=True)
class Reach:
    source: str
    line: int
    target: str
    kind: str


@dataclass(frozen=True)
class Crossing:
    reach: Reach
    source_domain: str
    target_domain: str

    @property
    def key(self) -> Key:
        return (self.reach.source, self.reach.target, self.reach.kind)


@dataclass(frozen=True)
class Repo:
    owner: dict[str, str]
    publishes: dict[str, tuple[str, ...]]

    def path(self, text: str) -> str | None:
        cut = GLOB_CHARS.search(text)
        p = text[: cut.start()].rpartition("/")[0] if cut else text
        p = p.strip().removeprefix("./").strip("/")
        return p if "/" in p and p in self.owner else None

    def module(self, dotted: str, bases: Iterable[str]) -> str | None:
        tail = dotted.replace(".", "/")
        for base in bases if dotted else ():
            stem = f"{base}/{tail}" if base else tail
            found = next((c for c in (f"{stem}.py", f"{stem}/__init__.py", stem) if c in self.owner), None)
            if found:
                return found
        return None

    def published(self, target: str, domain: str) -> bool:
        return any(target == e or target.startswith(e + "/") for e in self.publishes.get(domain, ()))

    def judge(self, reach: Reach) -> Crossing | None:
        src, dst = self.owner.get(reach.source), self.owner.get(reach.target)
        if src is None or dst is None or src == domains.NO_DOMAIN or dst in (src, CORE):
            return None
        if reach.kind == "path" and src in READS_ALL:
            return None
        return None if self.published(reach.target, dst) else Crossing(reach, src, dst)


def _folders(path: str) -> list[str]:
    return [path.rsplit("/", k)[0] for k in range(1, path.count("/") + 1)]


def build(tracked: Iterable[str], manifest: domains.Manifest) -> Repo:
    files = {p: manifest.owner(p) or "" for p in tracked}
    seen: dict[str, set[str]] = {}
    for path, owner in files.items():
        for folder in _folders(path):
            seen.setdefault(folder, set()).add(owner)
    owner = {p: o for p, o in files.items() if o}
    owner.update({f: next(iter(s)) for f, s in seen.items() if len(s) == 1 and "" not in s})
    return Repo(owner, {d.id: d.publishes for d in manifest.domains})


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else ""


def _chain(node: ast.expr) -> list[ast.expr]:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return [*_chain(node.left), *_chain(node.right)]
    return [node]


def _runs(node: ast.AST, seen: set[int]) -> Iterator[tuple[int, str]]:
    if not isinstance(node, (ast.BinOp, ast.Constant)) or id(node) in seen:
        return
    run: list[ast.Constant] = []
    for part in [*_chain(node), None] if isinstance(node, ast.BinOp) else [node, None]:
        if isinstance(part, ast.Constant) and isinstance(part.value, str) and id(part) not in seen:
            run.append(part)
            seen.add(id(part))
        elif run:
            yield run[0].lineno, "/".join(str(c.value) for c in run)
            run = []


def walk(tree: ast.AST) -> list[ast.AST]:
    out = [tree]
    for node in out:
        for field in node._fields:
            value = getattr(node, field, None)
            if isinstance(value, list):
                out.extend(v for v in value if isinstance(v, ast.AST))
            elif isinstance(value, ast.AST):
                out.append(value)
    return out


def strings(nodes: list[ast.AST]) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    seen = {id(n.value) for n in nodes if isinstance(n, ast.Expr)}
    roots = [
        found
        for call in nodes
        if isinstance(call, ast.Call) and SYS_PATH.match(_dotted(call.func))
        for arg in call.args
        for node in ast.walk(arg)
        for found in _runs(node, seen)
    ]
    picked = [n for n in nodes if type(n) is ast.Constant or (type(n) is ast.BinOp and type(n.op) is ast.Div)]
    return [found for node in picked for found in _runs(node, seen)], roots


def _up(folder: str, levels: int) -> str:
    return folder.rsplit("/", levels)[0] if levels and folder.count("/") >= levels else ("" if levels else folder)


def _imported(node: ast.AST, here: str, bases: list[str], repo: Repo) -> list[str]:
    if isinstance(node, ast.Import):
        return [t for a in node.names if (t := repo.module(a.name, bases))]
    if not isinstance(node, ast.ImportFrom):
        return []
    if node.level:
        bases = [_up(here, node.level - 1)]
    mod = node.module or ""
    found = [repo.module(f"{mod}.{a.name}".strip("."), bases) or repo.module(mod, bases) for a in node.names]
    return list(dict.fromkeys(t for t in found if t))


def _module_level(tree: ast.Module) -> Iterator[tuple[int, str]]:
    stack: list[ast.AST] = list(tree.body)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Import):
            yield from ((node.lineno, a.name.split(".")[0]) for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.lineno, node.module.split(".")[0]
        elif not isinstance(node, DEFS):
            stack.extend(ast.iter_child_nodes(node))


def refusals(rel: str, top: set[str], hartlib_lines: Iterable[int]) -> list[str]:
    java = " and ".join(sorted(top & JYTHON))
    return [
        f"{rel}:{line}: imports hartlib in a script that imports {java}; Jython inside JMRI has no hartlib "
        "(ADR-021): read a generated output instead, or move the hartlib code into a CPython script"
        for line in (sorted(hartlib_lines) if java else ())
    ]


def _roots(node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [a.name.split(".")[0] for a in node.names]
    return [] if node.level else [(node.module or "").split(".")[0]]


def scan_tree(rel: str, tree: ast.Module, repo: Repo) -> tuple[list[Reach], list[str]]:
    nodes = walk(tree)
    paths, roots = strings(nodes)
    here = rel.rpartition("/")[0]
    bases = [s.strip().removeprefix("./").strip("/") for _, s in roots] + [here, HARTLIB_SRC]
    reaches = [Reach(rel, line, p, "path") for line, s in paths if (p := repo.path(s))]
    imports = [n for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom))]
    for node in imports:
        reaches += [Reach(rel, node.lineno, t, "import") for t in _imported(node, here, bases, repo)]
    hartlib_lines = [n.lineno for n in imports if "hartlib" in _roots(n)]
    return reaches, refusals(rel, {r for _, r in _module_level(tree)}, hartlib_lines)


def scan_py2(rel: str, text: str, repo: Repo) -> tuple[list[Reach], list[str]]:
    here = rel.rpartition("/")[0]
    reaches: list[Reach] = []
    top: set[str] = set()
    hartlib_lines: list[int] = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in PY2_IMPORT.finditer(line):
            names = [m.group(1)] if m.group(1) else [w.split()[0] for w in m.group(2).split(",") if w.split()]
            top |= {name.split(".")[0] for name in names}
            hartlib_lines += [n] * any(name.split(".")[0] == "hartlib" for name in names)
            reaches += [Reach(rel, n, t, "import") for name in names if (t := repo.module(name, [here]))]
        reaches += [Reach(rel, n, p, "path") for m in PY2_STRING.finditer(line) if (p := repo.path(m.group(1)))]
    return reaches, refusals(rel, top, hartlib_lines)


def scan(rel: str, text: str, repo: Repo) -> tuple[list[Reach], list[str]]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return scan_py2(rel, text, repo)
    return scan_tree(rel, tree, repo)


def crossings(repo: Repo, texts: dict[str, str]) -> tuple[list[Crossing], list[str]]:
    found: list[Crossing] = []
    refused: list[str] = []
    for rel in sorted(texts):
        if repo.owner.get(rel, domains.NO_DOMAIN) == domains.NO_DOMAIN:
            continue
        reaches, bad = scan(rel, texts[rel], repo)
        refused += bad
        found += [c for r in reaches if (c := repo.judge(r))]
    return found, refused


def read_list(text: str) -> list[Key]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != FIELDS:
        raise BoundariesError(f"{BASELINE}: the header must be {','.join(FIELDS)}")
    rows = [(r["from"], r["to"], r["kind"]) for r in reader]
    bad = [r for r in rows if r[2] not in KINDS or not all(r)]
    if bad:
        raise BoundariesError(f"{BASELINE}: a row needs from, to and a kind of {' or '.join(KINDS)}: {bad[0]}")
    if len(set(rows)) != len(rows):
        raise BoundariesError(f"{BASELINE}: a row is listed twice")
    return rows


def write_list(keys: Iterable[Key]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(sorted(set(keys)))
    return out.getvalue()


def message(c: Crossing) -> str:
    r, src, dst = c.reach, c.source_domain, c.target_domain
    verb = "imports" if r.kind == "import" else "names"
    return (
        f"{r.source}:{r.line}: {verb} {r.target}, which crosses from {src} into {dst}; {dst} does not publish it. "
        f"Use a file {dst} publishes, add {r.target} to {dst}'s publishes in {MANIFEST}, or move it into {src}"
    )


def compare(found: list[Crossing], listed: list[Key], base_rows: int | None) -> list[str]:
    first: dict[Key, Crossing] = {}
    for c in sorted(found, key=lambda c: c.reach.line):
        first.setdefault(c.key, c)
    out = [message(c) for k, c in sorted(first.items()) if k not in listed]
    out += [
        f"{BASELINE} lists {src} -> {dst} ({kind}), which no longer occurs; remove the row (the list only shrinks)"
        for src, dst, kind in listed
        if (src, dst, kind) not in first
    ]
    if base_rows is not None and len(listed) > base_rows:
        out.append(
            f"{BASELINE} has {len(listed)} rows and had {base_rows} at the base commit: the list only shrinks; "
            "a new crossing goes through a published file instead"
        )
    return out


def sources(tracked: Iterable[str]) -> dict[str, str]:
    return {
        p: (ROOT / p).read_text(encoding="utf-8", errors="replace")
        for p in tracked
        if p.endswith(".py") and (ROOT / p).is_file()
    }


def base_rows() -> int | None:
    base = ratchet_base.resolve(ROOT)
    text = ratchet_base.texts(ROOT, base, [BASELINE])[BASELINE]
    return None if text is None else len(read_list(text))


def run(listed: list[Key], rows_at_base: int | None) -> tuple[list[str], int]:
    manifest = domains.load()
    tracked = manifest_base.tracked_files()
    found, refused = crossings(build(tracked, manifest), sources(tracked))
    owned = [f"domains: {p}" for p in domains.problems(tracked, manifest)]
    return owned + refused + compare(found, listed, rows_at_base), len({c.key for c in found})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Imports and repo path strings that cross a domain of domains.toml")
    ap.add_argument("--list", action="store_true", help=f"print today's crossings in the form of {BASELINE}")
    args = ap.parse_args(argv)
    start = time.monotonic()
    try:
        if args.list:
            tracked = manifest_base.tracked_files()
            found, _ = crossings(build(tracked, domains.load()), sources(tracked))
            print(write_list(c.key for c in found), end="")
            return 0
        listed = read_list((ROOT / BASELINE).read_text(encoding="utf-8"))
        bad, count = run(listed, base_rows())
    except (OSError, BoundariesError, domains.DomainsError, manifest_base.ManifestError, ratchet_base.BaseError) as err:
        print(f"boundaries: {err}", file=sys.stderr)
        return 2
    for line in bad:
        print(f"FAIL {line}")
    if bad:
        return 1
    print(f"OK: {count} crossing(s), each in {BASELINE} ({time.monotonic() - start:.1f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
