#!/usr/bin/env python3
"""map_sources.py

The hand-kept part of the pipeline map, read from its declarations in factory/pipeline/map/ (ADR-037, 2026-11-29
amendment): no graph file is committed. factory/repo/build_pipeline_map.py adds the generated lanes and derives the
graph at run time.

    domains.toml        the lanes, top to bottom ([[domain]]: id, label, color); also ADR-044's manifest (domains.py)
    presets.toml        the page's Start presets ([[preset]]); only the map pages read them
    <domain id>.toml    one file per lane: its hand-kept boxes ([[node]]: id, label, kind, status, domain,
                        path, local, runner, desc, and `links`, the links out of the box: to, label, side) and the hand-kept
                        links out of a box another lane generates ([[link]]: from, to, label, side)

A box's lane is the file it is in, and the file is the domain that owns the box's path (build_pipeline_map.lane_problems
checks it). A box with no path names its domain with `domain`; so may a box whose path no single domain owns. The graph
lists the boxes lane by lane, in file order, and each box's links after the links of the boxes before it (order()); the
layout breaks cycles in that order, so a file keeps its order.

    python3 factory/pipeline/map_sources.py      print how many boxes and links each lane file declares
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
SOURCES = ROOT / "factory" / "pipeline" / "map"
DOMAINS = "domains.toml"
PRESETS = "presets.toml"
NODE_KEYS = ("id", "label", "kind", "status", "domain", "path", "local", "runner", "desc", "links")
LINK_KEYS = ("to", "label", "side")
EDGE_KEYS = ("from", "to", "label", "side")
DOMAINS_FILE_KEYS = ("domain", "no_domain")
DOMAIN_KEYS = ("id", "label", "color", "lane", "paths", "publishes", "free_reads", "exclude")
LANE_KEYS = ("id", "label", "color")
# the generated lanes' marks, in the order their entries follow the hand-kept ones (order())
LANE_RANK = {None: 0, "manifest": 1, "agent-docs": 2}


class SourcesError(Exception):
    """A declaration file cannot be read; the message names the file and the entry."""


def _read(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as err:
        raise SourcesError(f"cannot read {_shown(path)}: {err.strerror}") from err
    except tomllib.TOMLDecodeError as err:
        raise SourcesError(f"{_shown(path)} is not valid TOML: {err}") from err


def _shown(path: Path) -> str:
    p = path.resolve()
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(path)


def _table_list(data: dict[str, Any], key: str, where: Path) -> list[dict[str, Any]]:
    items = data.get(key, [])
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise SourcesError(f"{_shown(where)}: {key} must be a list of tables ([[{key}]])")
    return items


def _unknown(entry: dict[str, Any], keys: tuple[str, ...], what: str, where: Path) -> None:
    extra = sorted(set(entry) - set(keys))
    if extra:
        raise SourcesError(f"{_shown(where)}: {what} has unknown keys {', '.join(extra)} (known: {', '.join(keys)})")


def _lanes(data: dict[str, Any], where: Path) -> list[dict[str, Any]]:
    domains = []
    for d in _table_list(data, "domain", where):
        _unknown(d, DOMAIN_KEYS, f"domain {d.get('id')!r}", where)
        if not (isinstance(d.get("id"), str) and d["id"]):
            raise SourcesError(f"{_shown(where)}: every [[domain]] needs an id")
        if not isinstance(d.get("lane", True), bool):
            raise SourcesError(f"{_shown(where)}: domain {d['id']!r}: lane must be true or false")
        if d.get("lane", True):
            domains.append({k: d[k] for k in LANE_KEYS if k in d})
    return domains


def read_sources(folder: Path = SOURCES, updated: str = "") -> dict[str, Any]:
    """The hand-kept graph (updated, domains, presets, nodes, edges) from the declarations in `folder`, in order()'s
    order. SourcesError when a file cannot be read, a table has an unknown key, or a lane file is missing or extra."""
    data = _read(folder / DOMAINS)
    _unknown(data, DOMAINS_FILE_KEYS, "the file", folder / DOMAINS)
    domains = _lanes(data, folder / DOMAINS)
    presets_data = _read(folder / PRESETS) if (folder / PRESETS).exists() else {}
    _unknown(presets_data, ("preset",), "the file", folder / PRESETS)
    presets = _table_list(presets_data, "preset", folder / PRESETS)
    ids = [d.get("id") for d in domains]
    if not all(isinstance(i, str) and i for i in ids):
        raise SourcesError(f"{_shown(folder / DOMAINS)}: every [[domain]] needs an id")
    expected = {f"{i}.toml" for i in ids} | {DOMAINS, PRESETS}
    extra = sorted(p.name for p in folder.glob("*.toml") if p.name not in expected)
    if extra:
        raise SourcesError(
            f"{_shown(folder)}: {', '.join(extra)} is no lane of {DOMAINS}; add the lane or move "
            f"its entries into a lane's file"
        )
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for dom in ids:
        path = folder / f"{dom}.toml"
        if not path.exists():
            raise SourcesError(f"{_shown(path)} is missing: {DOMAINS} lists the lane {dom!r}")
        lane = _read(path)
        _unknown(lane, ("node", "link"), "the file", path)
        for n in _table_list(lane, "node", path):
            _unknown(n, NODE_KEYS, f"node {n.get('id')!r}", path)
            links = n.get("links", [])
            if not isinstance(links, list) or not all(isinstance(e, dict) for e in links):
                raise SourcesError(f"{_shown(path)}: node {n.get('id')!r}: links must be a list of tables")
            if "domain" in n and n["domain"] != dom:
                raise SourcesError(
                    f"{_shown(path)}: node {n.get('id')!r} names the domain {n['domain']!r}; move it to {n['domain']}.toml"
                )
            if "domain" not in n and not n.get("path"):
                raise SourcesError(f"{_shown(path)}: node {n.get('id')!r} has no path; name its domain: domain = {dom!r}")
            node: dict[str, Any] = {k: n[k] for k in ("id", "label", "kind", "status") if k in n}
            node["domain"] = dom
            node.update({k: n[k] for k in ("desc", "path", "local", "runner") if k in n})
            nodes.append(node)
            for e in links:
                _unknown(e, LINK_KEYS, f"a link of node {n.get('id')!r}", path)
                edges.append({"from": n.get("id"), **{k: e[k] for k in LINK_KEYS if k in e}})
        for e in _table_list(lane, "link", path):
            _unknown(e, EDGE_KEYS, f"link {e.get('from')!r} -> {e.get('to')!r}", path)
            edges.append({k: e[k] for k in EDGE_KEYS if k in e})
    graph = {"updated": updated, "domains": domains, "presets": presets, "nodes": nodes, "edges": edges}
    return order(graph)


def order(graph: dict[str, Any]) -> dict[str, Any]:
    """The graph with its boxes lane by lane (the domains' order), hand-kept first, then each generated lane's
    (LANE_RANK), each group in the order given; and its links grouped by their from box in that order, hand-kept
    first. Sorting is stable, so the declarations' order is kept within each group."""
    rank = {d["id"]: i for i, d in enumerate(graph["domains"])}
    lanes = len(rank)

    def lane_rank(entry: dict[str, Any]) -> int:
        return LANE_RANK.get(entry.get("gen"), len(LANE_RANK))

    nodes = sorted(graph["nodes"], key=lambda n: (rank.get(n.get("domain"), lanes), lane_rank(n)))
    at = {n.get("id"): i for i, n in enumerate(nodes)}
    edges = sorted(graph["edges"], key=lambda e: (at.get(e.get("from"), len(at)), lane_rank(e)))
    return {**graph, "nodes": nodes, "edges": edges}


def main() -> int:
    try:
        graph = read_sources()
    except SourcesError as err:
        print(f"map sources: {err}", file=sys.stderr)
        return 1
    for d in graph["domains"]:
        boxes = {n["id"] for n in graph["nodes"] if n["domain"] == d["id"]}
        links = sum(e.get("from") in boxes for e in graph["edges"])
        print(f"{d['id']}.toml: {len(boxes)} boxes, {links} links out of them")
    print(f"{PRESETS}: {len(graph['presets'])} presets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
