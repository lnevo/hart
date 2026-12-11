"""Writer-owns rule of check_boundaries: wiki/projects/pipeline-clarity.md, "Architecture pass"."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import domains

# why: a target in no domain's paths that holds no tracked file (media/, .cursor/) has no owner to name
NONE = "none"
# why: only these boxes hold files; hosts, people, outside systems and other scripts are exempt
FILE_KINDS = frozenset({"output", "structured", "unstructured"})


def owners_of(path: str, files: Mapping[str, str]) -> frozenset[str]:
    path = path.rstrip("/")
    if path in files:
        return frozenset({files[path]})
    return frozenset(o for f, o in files.items() if f.startswith(path + "/"))


def writes(data: Mapping[str, Any]) -> list[tuple[str, str]]:
    nodes = {n["id"]: n for n in data["nodes"]}
    out: set[tuple[str, str]] = set()
    for e in data["edges"]:
        a, b = nodes.get(e["from"]), nodes.get(e["to"])
        if not a or not b or e.get("side") or a["kind"] != "generator" or b["kind"] not in FILE_KINDS:
            continue
        if a.get("path") and b.get("path"):
            out.add((a["path"].rstrip("/"), b["path"].rstrip("/")))
    return sorted(out)


def _domains(path: str, files: Mapping[str, str], manifest: domains.Manifest) -> frozenset[str]:
    return owners_of(path, files) or frozenset({manifest.lane_of(path, files) or NONE})


def judge(
    pairs: Iterable[tuple[str, str]], files: Mapping[str, str], manifest: domains.Manifest
) -> list[tuple[str, str, str, str]]:
    out = []
    for script, target in pairs:
        wrote, into = _domains(script, files, manifest), _domains(target, files, manifest)
        if domains.NO_DOMAIN in wrote | into:
            continue
        # why: a folder script can span domains; the first of its domains that does not own all of the target is named
        hit = next(((w, sorted(into - {w})) for w in sorted(wrote) if into - {w}), None)
        if hit:
            out.append((script, target, hit[0], hit[1][0]))
    return out
