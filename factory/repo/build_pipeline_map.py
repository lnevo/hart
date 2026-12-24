#!/usr/bin/env hart-python
"""build_pipeline_map.py

Derive and check the pipeline map graph from its declarations (factory/pipeline/map/, read by
factory/pipeline/map_sources.py) and the generated lanes. No graph file and no page is committed or built (ADR-037,
2026-11-29 amendment); the graph is read by factory/ci/changed_kind.py, factory/pipeline/manifest_base.py and
factory/audit/check_boundaries.py.

    python3 factory/repo/build_pipeline_map.py --check    derive the graph and check it; write nothing; a box whose
                                                       path git does not track is a warning
    python3 factory/repo/build_pipeline_map.py --json     print the derived graph (domains, presets, nodes, edges)
--graph takes another declarations folder, or a graph as one JSON file (the tests' fixtures); nothing is written back.

Three lanes are generated from the files (GENERATED): the agent-doc lane ("gen": "agent-docs", factory/repo/agent_docs_map.py),
the manifest lane (each check.sh step's script and its links, "gen": "manifest", factory/pipeline/map_lane.py) and the
import links between scripts ("gen": "imports", factory/pipeline/map_imports.py). The rest is declared by hand in
factory/pipeline/map/<lane>.toml; --check fails a hand link from a script to a file the script no longer names
(factory/pipeline/map_stale.py).

A node's `path` should exist in the checkout unless the node says `"local": true` (a gitignored mirror or a file made
on a host). A node marked `"runner": true` only runs other steps (factory/check.sh, build_panels.sh). An edge may carry
`"side"`, one of SIDES, for a link that carries no content on to the next step.
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
GRAPH = ROOT / "factory" / "pipeline" / "map"  # the declarations the graph is derived from

KINDS = {
    "structured": ("Structured data", "#dbeafe", "#1e40af"),
    "unstructured": ("Unstructured source", "#fef3c7", "#92400e"),
    "generator": ("Generator / script", "#dcfce7", "#166534"),
    "output": ("Generated output", "#f3e8ff", "#6b21a8"),
    "external": ("External tool / repo", "#e5e7eb", "#374151"),
    "host": ("Host / runtime", "#fee2e2", "#991b1b"),
    "human": ("Hand work", "#fce7f3", "#9d174d"),
}


class GraphError(Exception):
    pass


def _load(name: str, path: Path) -> ModuleType:
    """The module at path, loaded under name."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    # why: a dataclass in the module looks itself up in sys.modules
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


AGENT_DOCS = _load("agent_docs_map", Path(__file__).resolve().with_name("agent_docs_map.py"))
MANIFEST_LANE = _load("map_lane", ROOT / "factory" / "pipeline" / "map_lane.py")
IMPORTS_LANE = _load("map_imports", ROOT / "factory" / "pipeline" / "map_imports.py")
STALE = _load("map_stale", ROOT / "factory" / "pipeline" / "map_stale.py")
DOMAINS = _load("domains", ROOT / "factory" / "pipeline" / "domains.py")
SOURCES = _load("map_sources", ROOT / "factory" / "pipeline" / "map_sources.py")
PRESETS = _load("pipeline_map_presets", Path(__file__).resolve().with_name("pipeline_map_presets.py"))
presets_problems = PRESETS.presets_problems
# the graph's record types and fixed sets live in map_lane.py
if TYPE_CHECKING:
    from factory.pipeline.map_lane import Edge, Graph, Node
else:
    Node, Edge, Graph = MANIFEST_LANE.Node, MANIFEST_LANE.Edge, MANIFEST_LANE.Graph
SIDES = MANIFEST_LANE.SIDES  # an edge's "side": why it carries no content on the main flow
STATUSES = MANIFEST_LANE.STATUSES
if tuple(KINDS) != MANIFEST_LANE.NODE_KINDS:
    raise GraphError(f"KINDS {tuple(KINDS)} and map_lane.NodeKind {MANIFEST_LANE.NODE_KINDS} must list the same kinds")
# each generated lane's "gen" mark -> the file that generates it
GENERATED = {
    AGENT_DOCS.GEN: "factory/repo/agent_docs_map.py",
    MANIFEST_LANE.GEN: "factory/pipeline/map_lane.py, from factory/pipeline/checks.toml",
    IMPORTS_LANE.GEN: "factory/pipeline/map_imports.py, from the scripts' import statements",
}


@functools.cache
def tracked_paths() -> frozenset[str]:
    """Every git-tracked file in the repo and every folder that holds one, so the check is the same on any clone."""
    out = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, text=True)
    paths: set[str] = set()
    for f in filter(None, out.split("\0")):
        parts = f.split("/")
        paths.update("/".join(parts[:k]) for k in range(1, len(parts) + 1))
    return frozenset(paths)


def _updated(folder: Path) -> str:
    """The date of the last commit that changed the declarations in `folder` (YYYY-MM-DD), or "" when git cannot say:
    the page's "updated" line."""
    try:
        done = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", "."], cwd=folder, capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def read(path: Path) -> Graph:
    """The graph: derived from a declarations folder (the hand-kept part, map_sources.read_sources, with the
    generated lanes added by regenerate()), or read from one JSON file (a test fixture) as it is. Not yet checked
    further: validate does that."""
    if path.is_dir():
        try:
            hand = cast(Graph, SOURCES.read_sources(path, _updated(path)))
        except SOURCES.SourcesError as err:
            raise GraphError(str(err)) from err
        return regenerate(hand)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as err:
        raise GraphError(f"cannot read the graph {path}: {err.strerror}") from err
    except json.JSONDecodeError as err:
        raise GraphError(f"the graph {path} is not valid JSON: {err}") from err
    if not isinstance(data, dict):
        raise GraphError("the graph must be a JSON object")
    for key in ("domains", "nodes", "edges"):
        if not isinstance(data.get(key), list):
            raise GraphError(f"the graph needs a {key!r} list")
        bad = [item for item in data[key] if not isinstance(item, dict)]
        if bad:
            raise GraphError(f"every entry of {key!r} must be an object: {bad[0]!r}")
    bad_paths = [n for n in data["nodes"] if not isinstance(n.get("path", ""), str)]
    if bad_paths:
        raise GraphError(f"a node's path must be text: {bad_paths[0]!r}")
    return cast(Graph, data)  # JSON: the lists are checked here, their entries by validate()


def hand_kept(path: Path = GRAPH) -> Graph:
    """The hand-kept part of the graph alone (no generated lane): what the step manifest checks its domains and local
    boxes against, without the lanes that are built from the manifest."""
    try:
        return cast(Graph, SOURCES.read_sources(path))
    except SOURCES.SourcesError as err:
        raise GraphError(str(err)) from err


def edge_key(e: Edge) -> tuple[str, str]:
    """What names an edge: its two ends (the graph holds one edge per pair)."""
    return (e["from"], e["to"])


def graph_text(data: Graph) -> str:
    """The graph as JSON (--json)."""
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def regenerate(data: Graph) -> Graph:
    """The graph with its generated lanes (GENERATED) rebuilt from the files, in map_sources.order's order: the
    agent-doc lane first, since the manifest lane leaves to it the links it already draws."""
    try:
        data = AGENT_DOCS.regenerate(data)
    except AGENT_DOCS.AgentDocsMapError as err:
        raise GraphError(f"agent-doc lane: {err}") from err
    try:
        fresh: Graph = MANIFEST_LANE.regenerate(data)
    except MANIFEST_LANE.MapLaneError as err:
        raise GraphError(f"manifest lane: {err}") from err
    try:
        fresh = IMPORTS_LANE.regenerate(fresh)
    except IMPORTS_LANE.MapImportsError as err:
        raise GraphError(f"import lane: {err}") from err
    # why: an agent doc box sits in the lane of the domain that owns its folder
    manifest, files, lanes = DOMAINS.load(), tracked_files(), {d["id"] for d in fresh["domains"]}
    for n in fresh["nodes"]:
        if n.get("gen") == AGENT_DOCS.GEN and (lane := manifest.lane_of(n["path"], files)) in lanes:
            n["domain"] = lane
    return cast(Graph, SOURCES.order(fresh))


def tracked_files() -> frozenset[str]:
    return cast(frozenset[str], DOMAINS.manifest_base.tracked_files())


def lane_problems(data: Graph) -> list[str]:
    lanes = cast(list[str], DOMAINS.lane_problems(data["nodes"], tracked_files(), DOMAINS.load()))
    return lanes + cast(list[str], PRESETS.page_problems(data.get("presets", []), ROOT))


def load(path: Path = GRAPH) -> Graph:
    """The checked graph: derived from the declarations by default (read, validate)."""
    return validate(read(path))


@functools.cache
def graph() -> Graph:
    """This checkout's checked graph, derived once per process. Readers must not change it."""
    return load(GRAPH)


def path_warnings(data: Graph) -> list[str]:
    """One line per box whose path git does not track and that is not marked "local": a declaration left behind
    by a move or a delete. A warning, not a failure (ADR-037, 2026-11-29 amendment)."""
    return [
        f"node {n['id']!r}: path {n['path']} does not exist in git (fix or drop its declaration in "
        f"factory/pipeline/map/{n.get('domain')}.toml, or mark it local = true if it is a gitignored mirror, a "
        f"submodule file or made on a host)"
        for n in data["nodes"]
        if n.get("path") and not n.get("local") and n["path"].rstrip("/") not in tracked_paths()
    ]


def validate(data: Graph) -> Graph:
    """The graph, or GraphError naming every problem. Whether each path is tracked is path_warnings', not this."""
    for key in ("domains", "nodes", "edges"):
        if not isinstance(data.get(key), list):
            raise GraphError(f"the graph needs a {key!r} list")
    for d in data["domains"]:
        missing = [k for k in ("id", "label", "color") if not d.get(k)]
        if missing:
            raise GraphError(f"domain {d} lacks {', '.join(missing)}")
    domains = [d["id"] for d in data["domains"]]
    if len(set(domains)) != len(domains):
        raise GraphError("a domain id is repeated")
    if not data.get("nodes"):
        raise GraphError("the graph has no nodes")
    problems, ids = node_problems(data["nodes"], domains)
    edge_list, seen_edges, linked = edge_problems(data["edges"], ids)
    problems += edge_list
    for nid in sorted(ids - linked):
        problems.append(f"node {nid!r} has no links; link it or remove it")
    problems += presets_problems(data.get("presets", []), ids, seen_edges)  # the page's start-here buttons
    if problems:
        raise GraphError("\n".join(problems))
    return data


def node_problems(nodes: list[Node], domains: list[str]) -> tuple[list[str], set[str]]:
    problems: list[str] = []
    ids: set[str] = set()
    paths: dict[str, str] = {}
    for n in nodes:
        if not n.get("id"):
            problems.append(f"a node has no id: {n}")
            continue
        nid = n["id"]
        if not n.get("label"):
            problems.append(f"node {nid!r} has no label")
        if nid in ids:
            problems.append(f"node {nid!r} is listed twice")
        ids.add(nid)
        if n.get("kind") not in KINDS:
            problems.append(f"node {nid!r}: kind {n.get('kind')!r} is not one of {', '.join(KINDS)}")
        if n.get("status", "live") not in STATUSES:
            problems.append(f"node {nid!r}: status {n.get('status')!r} is not one of {', '.join(STATUSES)}")
        if n.get("domain") not in domains:
            problems.append(f"node {nid!r}: domain {n.get('domain')!r} is not a listed domain")
        problems += node_path_problems(nid, n.get("path", ""), paths)
    return problems, ids


def node_path_problems(nid: str, p: str, paths: dict[str, str]) -> list[str]:
    problems = []
    if p and (Path(p).is_absolute() or ".." in Path(p).parts):
        problems.append(f"node {nid!r}: path {p} is outside the repo")
    if p and p.rstrip("/") in paths:
        problems.append(f"node {nid!r}: path {p} is already node {paths[p.rstrip('/')]!r}")
    if p:
        paths[p.rstrip("/")] = nid
    return problems


def edge_problems(edges: list[Edge], ids: set[str]) -> tuple[list[str], set[tuple[str, str]], set[str]]:
    problems = []
    seen_edges = set()
    linked: set[str] = set()
    for e in edges:
        if not e.get("from") or not e.get("to"):
            problems.append(f"an edge lacks a from or to end: {e}")
            continue
        linked.update((e["from"], e["to"]))
        for end in ("from", "to"):
            if e[end] not in ids:
                problems.append(f"edge {e['from']} -> {e['to']}: {end} end is not a node")
        ends = edge_key(e)
        if ends in seen_edges:
            problems.append(f"edge {e['from']} -> {e['to']} is listed twice")
        seen_edges.add(ends)
        if e["from"] == e["to"]:
            problems.append(f"edge {e['from']} points at itself")
        if "side" in e and e["side"] not in SIDES:
            problems.append(f"edge {e['from']} -> {e['to']}: side {e['side']!r} is not one of {', '.join(SIDES)}")
    return problems, seen_edges, linked


def shown(path: Path) -> str:
    p = path.resolve()
    return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[2])
    ap.add_argument(
        "--check", action="store_true", help="derive and check the graph; write nothing; warn on untracked paths"
    )
    ap.add_argument("--json", action="store_true", help="print the derived graph as JSON and write nothing")
    ap.add_argument("--graph", type=Path, default=GRAPH, help="a declarations folder, or a graph as one JSON file")
    args = ap.parse_args(argv)
    if args.check and args.json:
        ap.error("--check and --json are two questions; ask one")
    try:
        data = load(args.graph) if args.graph.is_dir() else validate(regenerate(read(args.graph)))
        if (
            args.check
            and args.graph == GRAPH
            and (wrong := lane_problems(data) + STALE.check(data, IMPORTS_LANE.imported_files))
        ):
            raise GraphError("\n".join(wrong))
    except GraphError as err:
        print(f"{shown(args.graph)}: the graph has problems:\n{err}", file=sys.stderr)
        return 1
    if args.json:
        sys.stdout.write(graph_text(data))
        return 0
    warnings = path_warnings(data) if args.graph.is_dir() else []
    for line in warnings:
        print(f"pipeline map: warning: {line}", file=sys.stderr)
    extra = f", {len(warnings)} warnings" if warnings else ""
    print(f"pipeline map: the graph derives ({len(data['nodes'])} nodes, {len(data['edges'])} edges{extra})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
