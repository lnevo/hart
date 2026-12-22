#!/usr/bin/env hart-python
"""Domain boundaries of imports and repo path strings: wiki/decisions/ADR-044-platform-domains.md."""

from __future__ import annotations

import argparse
import ast
import csv
import importlib.util
import io
import re
import sys
import time
import typing
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from dataclasses import field as dataclass_field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core import fingerprint  # noqa: E402

hartlib.root.use("factory/pipeline", "factory/audit")
import domains  # noqa: E402
import manifest_base  # noqa: E402
import ratchet_base  # noqa: E402
import boundary_writes  # noqa: E402
import scan_cache  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
BASELINE = "factory/audit/boundaries_baseline.csv"
NOTICE = "NOTICE: boundaries: "
MANIFEST = "factory/pipeline/map/domains.toml"
WRITES_MODULE = "factory/audit/boundary_writes.py"
FIELDS = ["from", "to", "kind", "reason"]
# why: a base commit from before the reason column holds the three-column form
OLD_FIELDS = FIELDS[:3]
KINDS = ("import", "path", "write")
CORE = "core"
# why: a base domains.toml from before free_reads (Factory's id was then "agents") let all of Factory read freely; the constant must stay "agents", because it names an id in old base files
FACTORY = "agents"
HARTLIB_SRC = "tools/hartlib/src"
JYTHON = frozenset({"jmri", "java"})
GLOB_CHARS = re.compile(r"[*?\[]")
SLASHES = re.compile(r"/{2,}")
SYS_PATH = re.compile(r"^sys\.path\.(?:insert|append|extend)$")
PICKED = (ast.Constant, ast.BinOp, ast.Call)
JOINS = re.compile(r"^(?:(?:os\.)?path\.join|(?:pathlib\.)?(?:Pure)?(?:Posix)?Path)$")
IMPORT_ERRORS = frozenset({"ImportError", "ModuleNotFoundError"})
PY2_STRING = re.compile(r"""["']([^"'\n]*/[^"'\n]*)["']""")
COMMENT = re.compile(r"""^((?:[^"'#]|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')*)#.*$""")
TRIPLE = re.compile(r'"""[\s\S]*?"""|' + r"'''[\s\S]*?'''")
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
BODIES = (ast.Module, *DEFS)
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
    free: frozenset[str] = frozenset()
    # why: a folder shared through an exclude in domains.toml has no one owner, so its files are judged; parents such as docs are not
    mixed: Mapping[str, frozenset[str]] = dataclass_field(default_factory=dict)

    def path(self, text: str) -> str | None:
        cut = GLOB_CHARS.search(text)
        p = text[: cut.start()].rpartition("/")[0] if cut else text
        p = SLASHES.sub("/", p.strip()).removeprefix("./").strip("/")
        return p if "/" in p and (p in self.owner or p in self.mixed) else None

    def module(self, dotted: str, bases: Iterable[str]) -> str | None:
        tail = dotted.replace(".", "/")
        for base in bases if dotted else ():
            stem = f"{base}/{tail}" if base else tail
            found = next((c for c in (f"{stem}.py", f"{stem}/__init__.py", stem) if c in self.owner), None)
            if found:
                return found
        return None

    def published(self, target: str, domain: str) -> bool:
        # why: a published folder shares its code and data, not its tests; a tests folder is published only by name
        return any(
            target == e or (target.startswith(e + "/") and "tests" not in target[len(e) + 1 :].split("/"))
            for e in self.publishes.get(domain, ())
        )

    def judge_mixed(self, reach: Reach, src: str) -> Crossing | None:
        # why: a reach of a shared folder names no file; it is foreign only when the source owns none of the folder
        owners = self.mixed[reach.target]
        if src in owners:
            return None
        dst = next((d for d in sorted(owners - {CORE}) if not self.published(reach.target, d)), None)
        return Crossing(reach, src, dst) if dst else None

    def judge(self, reach: Reach) -> Crossing | None:
        src, dst = self.owner.get(reach.source), self.owner.get(reach.target)
        if src not in (None, domains.NO_DOMAIN) and reach.target in self.mixed:
            return None if reach.kind == "path" and reach.source in self.free else self.judge_mixed(reach, src)
        if src is None or dst is None or src == domains.NO_DOMAIN or dst in (src, CORE):
            return None
        if reach.kind == "path" and reach.source in self.free:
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
    cut = [manifest_base.glob_regex(g) for d in manifest.domains for g in d.exclude]
    shared = {p.rpartition("/")[0] for p in files if any(r.fullmatch(p) for r in cut)}
    mixed = {f: frozenset(s) for f, s in seen.items() if f in shared and len(s) > 1 and "" not in s}
    publishes = {d.id: d.publishes for d in manifest.domains}
    return Repo(owner, publishes, domains.free_readers(files, manifest), mixed)


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else ""


def _parts(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return [*_parts(node.left), *_parts(node.right)]
    if not isinstance(node, ast.Call):
        return [node]
    args = [p for a in node.args for p in _parts(a)]
    if isinstance(node.func, ast.Attribute) and node.func.attr == "joinpath":
        return [*_parts(node.func.value), *args]
    return args if JOINS.match(_dotted(node.func)) else [node]


def _runs(node: ast.AST, seen: set[int]) -> Iterator[tuple[int, str]]:
    run: list[ast.Constant] = []
    for part in [*_parts(node), None]:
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


def _docstring(node: ast.AST) -> int | None:
    first = node.body[0] if isinstance(node, BODIES) and node.body else None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return id(first.value)
    return None


def _use_names(nodes: list[ast.AST]) -> set[str]:
    names = {"use", "root.use", "hartlib.root.use"}
    for n in nodes:
        if isinstance(n, ast.ImportFrom) and n.module == "hartlib" and not n.level:
            names |= {f"{a.asname}.use" for a in n.names if a.name == "root" and a.asname}
        elif isinstance(n, ast.ImportFrom) and n.module == "hartlib.root" and not n.level:
            names |= {a.asname or a.name for a in n.names if a.name == "use"}
        elif isinstance(n, ast.Import):
            names |= {f"{a.asname}.use" for a in n.names if a.name == "hartlib.root" and a.asname}
    return names


def _is_sys_path(target: ast.AST) -> bool:
    return _dotted(target.value if isinstance(target, ast.Subscript) else target) == "sys.path"


def _root_args(nodes: list[ast.AST]) -> list[ast.AST]:
    names = _use_names(nodes)
    out: list[ast.AST] = []
    for n in nodes:
        if isinstance(n, ast.Call) and (SYS_PATH.match(name := _dotted(n.func)) or name in names):
            out += n.args
        elif isinstance(n, ast.Assign) and any(map(_is_sys_path, n.targets)):
            out.append(n.value)
    return out


def strings(nodes: list[ast.AST]) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    seen = {i for n in nodes if (i := _docstring(n)) is not None}
    roots = [found for arg in _root_args(nodes) for node in walk(arg) for found in _runs(node, seen)]
    picked = [n for n in nodes if type(n) in PICKED]
    return [found for node in picked for found in _runs(node, seen)], roots


def _up(folder: str, levels: int) -> str:
    return folder.rsplit("/", levels)[0] if levels and folder.count("/") >= levels else ("" if levels else folder)


Fact = tuple[int, int, int, str, list[str]]


def _imported(fact: Fact, here: str, bases: list[str], repo: Repo) -> list[str]:
    _, is_from, level, mod, names = fact
    if not is_from:
        return [t for name in names if (t := repo.module(name, bases))]
    if level:
        bases = [_up(here, level - 1)]
    found = [repo.module(f"{mod}.{name}".strip("."), bases) or repo.module(mod, bases) for name in names]
    return list(dict.fromkeys(t for t in found if t))


def _guarded(node: ast.Try) -> bool:
    types = [h.type for h in node.handlers if h.type is not None]
    names = {_dotted(e) for t in types for e in (t.elts if isinstance(t, ast.Tuple) else [t])}
    return bool(names & IMPORT_ERRORS)


def _module_level(tree: ast.Module) -> Iterator[tuple[int, str]]:
    stack: list[ast.AST] = list(tree.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            yield from ((node.lineno, r) for r in _roots(node))
        elif isinstance(node, ast.Try) and _guarded(node):
            stack.extend([*node.handlers, *node.orelse, *node.finalbody])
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


def tree_facts(tree: ast.Module) -> dict[str, list[typing.Any]]:
    # why: only what the file says, not the repo, so the cache stays valid when other files are added
    nodes = walk(tree)
    paths, roots = strings(nodes)
    imports = [n for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom))]
    return {
        "paths": [list(p) for p in paths],
        "roots": [s for _, s in roots],
        "imports": [
            [n.lineno, 1, n.level, n.module or "", [a.name for a in n.names]]
            if isinstance(n, ast.ImportFrom)
            else [n.lineno, 0, 0, "", [a.name for a in n.names]]
            for n in imports
        ],
        "hartlib": [n.lineno for n in imports if "hartlib" in _roots(n)],
        "top": sorted({r for _, r in _module_level(tree)}),
        "loose": [],
    }


def code_lines(text: str) -> list[str]:
    text = TRIPLE.sub(lambda m: "\n" * m.group().count("\n"), text)
    return [COMMENT.sub(r"\1", line) for line in text.splitlines()]


def py2_module(text: str) -> tuple[ast.Module, list[tuple[int, str]]]:
    body: list[ast.stmt] = []
    loose: list[tuple[int, str]] = []
    for n, line in enumerate(code_lines(text), 1):
        try:
            part = ast.parse(line.strip())
        except (SyntaxError, ValueError):
            loose.append((n, line))
            continue
        body += ast.increment_lineno(part, n - 1).body
    return ast.Module(body=body, type_ignores=[]), loose


def file_facts(text: str) -> dict[str, list[typing.Any]]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        tree, loose = py2_module(text)
        facts = tree_facts(tree)
        facts["loose"] = [[n, m.group(1)] for n, line in loose for m in PY2_STRING.finditer(line)]
        return facts
    return tree_facts(tree)


def facts_of(text: str, cache: scan_cache.ScanCache | None) -> dict[str, list[typing.Any]]:
    if cache is None:
        return file_facts(text)
    facts: dict[str, list[typing.Any]] = cache.compute(
        fingerprint.key(text), lambda: file_facts(text), ("paths", "imports", "top")
    )
    return facts


def resolve(rel: str, facts: Mapping[str, list[typing.Any]], repo: Repo) -> tuple[list[Reach], list[str]]:
    here = rel.rpartition("/")[0]
    bases = [s.strip().removeprefix("./").strip("/") for s in facts["roots"]] + [here, HARTLIB_SRC]
    reaches = [Reach(rel, line, p, "path") for line, s in facts["paths"] if (p := repo.path(s))]
    for fact in facts["imports"]:
        reaches += [Reach(rel, fact[0], t, "import") for t in _imported(fact, here, bases, repo)]
    reaches += [Reach(rel, n, p, "path") for n, s in facts["loose"] if (p := repo.path(s))]
    return reaches, refusals(rel, set(facts["top"]), facts["hartlib"])


def scan(rel: str, text: str, repo: Repo) -> tuple[list[Reach], list[str]]:
    return resolve(rel, file_facts(text), repo)


def crossings(
    repo: Repo, texts: dict[str, str], cache: scan_cache.ScanCache | None = None
) -> tuple[list[Crossing], list[str]]:
    found: list[Crossing] = []
    refused: list[str] = []
    for rel in sorted(texts):
        if repo.owner.get(rel, domains.NO_DOMAIN) == domains.NO_DOMAIN:
            continue
        reaches, bad = resolve(rel, facts_of(texts[rel], cache), repo)
        refused += bad
        found += [c for r in reaches if (c := repo.judge(r))]
    return found, refused


def read_reasons(text: str, label: str = BASELINE) -> dict[Key, str]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames not in (FIELDS, OLD_FIELDS):
        raise BoundariesError(f"{label}: the header must be {','.join(FIELDS)}")
    rows = [((r["from"], r["to"], r["kind"]), (r.get("reason") or "").strip()) for r in reader]
    bad = [k for k, _ in rows if k[2] not in KINDS or not all(k)]
    if bad:
        raise BoundariesError(f"{label}: a row needs from, to and a kind of {' or '.join(KINDS)}: {bad[0]}")
    out = dict(rows)
    if len(out) != len(rows):
        raise BoundariesError(f"{label}: a row is listed twice")
    return out


def read_list(text: str, label: str = BASELINE) -> list[Key]:
    return list(read_reasons(text, label))


def write_list(keys: Iterable[Key], reasons: Mapping[Key, str] | None = None) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows((*k, (reasons or {}).get(k, "")) for k in sorted(set(keys)))
    return out.getvalue()


def kept_reasons(path: Path) -> dict[Key, str]:
    try:
        return read_reasons(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def message(c: Crossing) -> str:
    r, src, dst = c.reach, c.source_domain, c.target_domain
    if r.kind == "write":
        none = boundary_writes.NONE
        fix = (
            f"put {r.target} in a domain's paths in {MANIFEST}"
            if dst == none
            else f"put {r.source} in a domain's paths in {MANIFEST}"
            if src == none
            else f"move {r.source} into {dst}, or give {r.target} to {src} in {MANIFEST}"
        )
        where = "in no domain's paths" if dst == none else f"owned by {dst}"
        by = "a script in no domain's paths" if src == none else f"a script of {src}"
        return f"{r.source}: {by} writes {r.target}, which is {where}. A file has one owner and only its owner writes it: {fix}"
    verb = "imports" if r.kind == "import" else "names"
    if dst == domains.NO_DOMAIN:
        return (
            f"{r.source}:{r.line}: {verb} {r.target}, which is in no domain ({domains.NO_DOMAIN} in {MANIFEST}, "
            f"such as archive/: nothing there runs). Copy what {src} needs into {src}, or drop the reach"
        )
    return (
        f"{r.source}:{r.line}: {verb} {r.target}, which crosses from {src} into {dst}; {dst} does not publish it. "
        f"Use a file {dst} publishes, add {r.target} to {dst}'s publishes in {MANIFEST}, or move it into {src}"
    )


def compare(
    found: list[Crossing],
    listed: list[Key],
    base: frozenset[Key] | None,
    allowance: Allowance | None = None,
    seeding: bool = False,
) -> list[str]:
    allowance = allowance or Allowance()
    first: dict[Key, Crossing] = {}
    for c in sorted(found, key=lambda c: c.reach.line):
        first.setdefault(c.key, c)
    out = [message(c) for k, c in sorted(first.items()) if k not in listed]
    out += [
        f"{BASELINE} lists {src} -> {dst} ({kind}), which no longer occurs; remove the row (the list only shrinks)"
        for src, dst, kind in listed
        if (src, dst, kind) not in first
    ]
    out += [  # why: owner Q5 and lead 12-21; an import row added is a ratchet's notice, a path or write row still fails
        f"{NOTICE if kind == 'import' else ''}{BASELINE} lists {src} -> {dst} ({kind}), which its copy at the base commit does not, and no allowance "
        f"applies: it is no renamed file's row (git diff -M against the base), and "
        f"{allowance.why.get((src, dst, kind), 'the domain rules were not compared')}. The list only shrinks: a new "
        "crossing goes through a published file"
        for src, dst, kind in listed
        if base is not None
        and (src, dst, kind) not in base
        and (src, dst, kind) not in allowance.passed
        and not (seeding and kind == "write")
    ]
    return out


@dataclass(frozen=True)
class Before:
    rules: str | None
    copies: Mapping[str, str | None]


@dataclass(frozen=True)
class Allowance:
    passed: frozenset[Key] = frozenset()
    why: Mapping[Key, str] = dataclass_field(default_factory=dict)


def _stated(manifest: domains.Manifest) -> domains.Manifest:
    if any(d.free_reads is not None for d in manifest.domains):
        return manifest
    free = tuple(replace(d, free_reads=("**",)) if d.id == FACTORY else d for d in manifest.domains)
    return replace(manifest, domains=free)


def _base_repo(tracked: Iterable[str], rules: str | None) -> Repo | str:
    if rules is None:
        return f"the base commit has no {MANIFEST}, so no change to the domain rules can explain it"
    try:
        return build(tracked, _stated(domains.parse(rules, f"{MANIFEST} at the base commit")))
    except domains.DomainsError as err:
        return f"the base commit's {MANIFEST} does not load ({err}), so no change to the domain rules can be judged"


def _keys(repo: Repo, src: str, text: str | None) -> set[Key]:
    return {c.key for c in crossings(repo, {src: text})[0]} if text is not None else set()


def _why_not(k: Key, rules: Repo | str, made: set[Key], flagged: set[Key]) -> str:
    if isinstance(rules, str):
        return rules
    unowned = [p for p in k[:2] if p not in rules.owner]
    if unowned:
        return f"{unowned[0]} is in no domain under the base commit's {MANIFEST}"
    if k not in made:
        return (
            f"the base commit's copy of {k[0]} does not make this reach (a new file or a new reach gets no allowance)"
        )
    if k in flagged:
        return f"the base commit's {MANIFEST} makes it a crossing too, so no change to the domain rules explains it"
    return ""


def rule_changes(new: list[Key], tracked: Iterable[str], head: Repo, was: Before) -> Allowance:
    rules = _base_repo(tracked, was.rules)
    srcs = {k[0] for k in new}
    made = {s: _keys(head, s, was.copies.get(s)) for s in srcs}
    flagged = {s: _keys(rules, s, was.copies.get(s)) if isinstance(rules, Repo) else set() for s in srcs}
    why = {k: _why_not(k, rules, made[k[0]], flagged[k[0]]) for k in new}
    return Allowance(frozenset(k for k, w in why.items() if not w), {k: w for k, w in why.items() if w})


def before(new: list[Key]) -> Before:
    base = ratchet_base.resolve(ROOT)
    old = ratchet_base.sources(ROOT, base)
    files = {k[0]: old.get(k[0], k[0]) for k in new}
    got = ratchet_base.texts(ROOT, base, [MANIFEST, *files.values()])
    return Before(got[MANIFEST], {p: got[o] for p, o in files.items()})


def moves(
    new: Iterable[Key],
    gone: Iterable[Key],
    copies: Mapping[str, str | None],
    repo: Repo,
    owner: Callable[[str], str | None],
) -> dict[Key, Key]:
    # why: a row moves only within its domain; a trade across domains would add a new domain pair
    left = sorted(gone)
    out: dict[Key, Key] = {}
    for k in sorted(new):
        for g in left:
            text = copies.get(g[0])
            if g[1:] != k[1:] or text is None or owner(g[0]) is None or owner(g[0]) != owner(k[0]):
                continue
            if any((r.target, r.kind) == g[1:] for r in resolve(g[0], file_facts(text), repo)[0]):
                out[k] = g
                left.remove(g)
                break
    return out


def removed(listed: list[Key], base: frozenset[Key]) -> tuple[list[Key], dict[str, str | None]]:
    # why: base holds a renamed file's row under both names; its old name is kept, not removed
    at = ratchet_base.resolve(ROOT)
    old = ratchet_base.sources(ROOT, at)
    kept = set(listed) | {(old.get(a, a), old.get(t, t), kind) for a, t, kind in listed}
    gone = sorted(base - kept)
    return gone, ratchet_base.texts(ROOT, at, sorted({g[0] for g in gone}))


def moved(pairs: Mapping[Key, Key]) -> list[str]:
    return [
        f"{NOTICE}{BASELINE}: the row {a} -> {t} ({kind}) moved with its code to {b}; one row removed for one added"
        for (b, _, _), (a, t, kind) in sorted(pairs.items())
    ]


def allowed(ruled: frozenset[Key]) -> str:
    files = sorted({k[0] for k in ruled})
    return (
        f"{len(ruled)} row(s) new against the base commit pass: the base commit's copy of each file already made "
        f"the reach, and it is a crossing under this PR's {MANIFEST} and not under the base commit's, so the "
        f"change to the domain rules made it one ({len(files)} file(s): "
        f"{', '.join(files[:3])}{', ...' if len(files) > 3 else ''})"
    )


def map_writes(tracked: Iterable[str], manifest: domains.Manifest) -> list[Crossing]:
    spec = importlib.util.spec_from_file_location("build_pipeline_map", ROOT / "factory/repo/build_pipeline_map.py")
    assert spec is not None and spec.loader is not None
    build_map = importlib.util.module_from_spec(spec)
    sys.modules["build_pipeline_map"] = build_map
    try:
        spec.loader.exec_module(build_map)
        data = build_map.graph()
    except (ImportError, SyntaxError, getattr(build_map, "GraphError", ImportError)) as err:
        raise BoundariesError(f"pipeline map: {err}") from err
    return write_crossings(data, tracked, manifest)


def write_crossings(data: Mapping[str, object], tracked: Iterable[str], manifest: domains.Manifest) -> list[Crossing]:
    files = {p: o for p in tracked if (o := manifest.owner(p))}
    found = boundary_writes.judge(boundary_writes.writes(data), files, manifest)
    return [Crossing(Reach(s, 0, t, "write"), w, f) for s, t, w, f in found]


def sources(tracked: Iterable[str]) -> dict[str, str]:
    return {
        p: (ROOT / p).read_text(encoding="utf-8", errors="replace")
        for p in tracked
        if p.endswith(".py") and (ROOT / p).is_file()
    }


def renamed(listed: list[Key], keys: frozenset[Key], old: dict[str, str]) -> frozenset[Key]:
    return keys | {k for k in listed if (old.get(k[0], k[0]), old.get(k[1], k[1]), k[2]) in keys}


def base_keys(listed: list[Key]) -> frozenset[Key] | None:
    base = ratchet_base.resolve(ROOT)
    text = ratchet_base.texts(ROOT, base, [BASELINE])[BASELINE]
    if text is None:
        return None
    keys = frozenset(read_list(text, f"{BASELINE} at base {base[:12]}"))
    return keys if keys.issuperset(listed) else renamed(listed, keys, ratchet_base.sources(ROOT, base))


def seeding(base: frozenset[Key] | None) -> bool:
    # why: only the commit that adds boundary_writes.py seeds the write rows; every later base holds the module
    if base is None:
        return False
    return ratchet_base.texts(ROOT, ratchet_base.resolve(ROOT), [WRITES_MODULE])[WRITES_MODULE] is None


def run(listed: list[Key], base: frozenset[Key] | None) -> tuple[list[str], int, frozenset[Key]]:
    manifest = domains.load()
    tracked = manifest_base.tracked_files()
    head = build(tracked, manifest)
    cache = scan_cache.ScanCache("boundaries", Path(__file__))
    found, refused = crossings(head, sources(tracked), cache)
    cache.save()
    found += map_writes(tracked, manifest)
    new = [k for k in listed if base is not None and k not in base and k[2] != "write"]
    allowance = rule_changes(new, tracked, head, before(new)) if new else Allowance()
    left = [k for k in new if k not in allowance.passed]
    pairs = moves(left, *removed(listed, base), head, manifest.owner) if left and base is not None else {}
    both = replace(allowance, passed=allowance.passed | frozenset(pairs))
    owned = [f"domains: {p}" for p in domains.problems(tracked, manifest)]
    bad = owned + refused + moved(pairs) + compare(found, listed, base, both, seeding(base))
    return bad, len({c.key for c in found}), allowance.passed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Imports and repo path strings that cross a domain of domains.toml")
    ap.add_argument(
        "--list",
        action="store_true",
        help=f"print today's crossings in the form of {BASELINE}, keeping the reasons it gives",
    )
    args = ap.parse_args(argv)
    start = time.monotonic()
    try:
        if args.list:
            tracked = manifest_base.tracked_files()
            manifest = domains.load()
            found, _ = crossings(build(tracked, manifest), sources(tracked))
            found += map_writes(tracked, manifest)
            print(write_list((c.key for c in found), kept_reasons(ROOT / BASELINE)), end="")
            return 0
        listed = read_list((ROOT / BASELINE).read_text(encoding="utf-8"))
        bad, count, ruled = run(listed, base_keys(listed))
    except (OSError, BoundariesError, domains.DomainsError, manifest_base.ManifestError, ratchet_base.BaseError) as err:
        print(f"boundaries: {err}", file=sys.stderr)
        return 2
    for line in bad:
        print(line if line.startswith(NOTICE) else f"FAIL {line}")
    if any(not line.startswith(NOTICE) for line in bad):
        return 1
    print(f"OK: {count} crossing(s), each in {BASELINE} ({time.monotonic() - start:.1f} s)")
    if ruled:
        print(allowed(ruled))
    return 0


if __name__ == "__main__":
    sys.exit(main())
