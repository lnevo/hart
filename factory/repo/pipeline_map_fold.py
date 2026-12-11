# why: Factory folds by where a file sits (FACTORY); a Factory box that matches none stays a box of its own
# why: a library module is a script outside Factory that nothing but imports feeds, no manifest step runs and another script imports
# why: it folds into the importer in its folder with the most imports of it, then the one with the most links, then the first by id
# why: a module imported by a folded module goes to that module's fold; a library fold is named "importer +N"
# why: a fold is {"id": "folder:fold/<name>" (a folder box, opened through view.open), "label", "ids": its boxes in graph order}

from __future__ import annotations

import posixpath
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

# why: name, label and path prefixes of a Factory fold: a file by its whole path, a folder with a trailing "/"; a box with no path is matched by its id
FACTORY: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("checks", "Checks", ("factory/audit/", "factory/check.sh")),
    (
        "agents",
        "Agents and skills",
        (
            "factory/agent/",
            ".claude/",
            ".cursor",
            "AGENTS.md",
            "factory/AGENTS.md",
            "tools/AGENTS.md",
            "wiki/AGENTS_GIT.md",
        ),
    ),
    ("ci", "CI", ("factory/ci/", "ext:github-ci")),
    ("status", "Status and reports", ("factory/status/", "ext:step-timings", "docs/report-cards", "docs/pipeline-map")),
    ("tools", "Repo and pipeline tools", ("factory/repo/", "factory/pipeline/", "factory/bin")),
    ("docs", "Wiki and docs", ("wiki/", "docs/INDEX.md")),
)
IMPORTS = "imports"
PREFIX = "folder:fold/"


def _matches(key: str, prefix: str) -> bool:
    return key.startswith(prefix) if prefix.endswith("/") else key == prefix


def factory_folds(nodes: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = []
    taken: set[str] = set()  # why: a box goes into the first fold that matches it
    for name, label, prefixes in FACTORY:
        ids = [
            n["id"]
            for n in nodes
            if n.get("domain") == "factory"
            and n["id"] not in taken
            and any(_matches(n.get("path") or n["id"], p) for p in prefixes)
        ]
        taken.update(ids)
        if len(ids) > 1:
            out.append({"id": f"{PREFIX}{name}", "label": label, "ids": ids})
    return out


def _is_library(n: Mapping[str, Any], stepped: frozenset[str]) -> bool:
    return (
        n["kind"] == "generator"
        and n.get("status", "live") == "live"
        and n["domain"] != "factory"
        and not n.get("runner")
        and n["id"] not in stepped
    )


def _hosts(
    nodes: Sequence[Mapping[str, Any]], edges: Sequence[Mapping[str, Any]], stepped: frozenset[str]
) -> dict[str, str]:
    by_id = {n["id"]: n for n in nodes}
    fed: set[str] = set()
    importers: dict[str, Counter[str]] = defaultdict(Counter)
    links: Counter[str] = Counter()
    for e in edges:
        if e.get("gen") == IMPORTS:
            importers[e["to"]][e["from"]] += 1
        else:
            fed.add(e["to"])
            links.update((e["from"], e["to"]))

    def folder(i: str) -> str:
        return posixpath.dirname(by_id[i].get("path") or "")

    out: dict[str, str] = {}
    for lib, who in importers.items():
        if lib in fed or lib not in by_id or not _is_library(by_id[lib], stepped):
            continue
        hosts = [
            h for h in who if h in by_id and by_id[h]["domain"] != "factory" and by_id[h].get("status") != "parked"
        ]
        if hosts:
            out[lib] = min(hosts, key=lambda h: (folder(h) != folder(lib), -who[h], -links[h], h))
    return out


def library_folds(
    nodes: Sequence[Mapping[str, Any]], edges: Sequence[Mapping[str, Any]], stepped: frozenset[str]
) -> list[dict[str, Any]]:
    order = {n["id"]: i for i, n in enumerate(nodes)}
    label = {n["id"]: n["label"] for n in nodes}
    target = _hosts(nodes, edges, stepped)
    members: dict[str, list[str]] = defaultdict(list)
    for lib, host in target.items():
        seen = {lib}
        while host in target and host not in seen:
            seen.add(host)
            host = target[host]
        if host not in target:
            members[host].append(lib)
    return [
        {
            "id": f"{PREFIX}lib/{host}",
            "label": f"{label[host]} +{len(libs)}",
            "ids": sorted([host, *libs], key=order.__getitem__),
        }
        for host, libs in sorted(members.items(), key=lambda kv: order[kv[0]])
    ]


def folds(
    nodes: Sequence[Mapping[str, Any]], edges: Sequence[Mapping[str, Any]], stepped: frozenset[str] = frozenset()
) -> list[dict[str, Any]]:
    return factory_folds(nodes) + library_folds(nodes, edges, stepped)
