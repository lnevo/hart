#!/usr/bin/env hart-python
# why: a hand-kept link between a script and a file box is stale when neither the script nor a file it imports names the file (ADR-037)
# why: a stale link not in map_stale_baseline.csv fails; a baseline row that is no longer stale fails too, so the baseline only shrinks

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
BASELINE = ROOT / "factory" / "pipeline" / "map_stale_baseline.csv"
FILE_KINDS = {"structured", "unstructured", "output"}
# why: external/ holds git submodules; CI leaves them out and the Windows remote checks them in, so a link from a script there would judge differently by checkout
SUBMODULES = ("external/",)


def _text(path: str, root: Path, cache: dict[str, str]) -> str:
    if path not in cache:
        try:
            cache[path] = (root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            cache[path] = ""
    return cache[path]


def stale_links(data: dict[str, Any], imported: Any, root: Path = ROOT) -> list[tuple[str, str]]:
    nodes = {n["id"]: n for n in data["nodes"]}
    known = {n["path"] for n in data["nodes"] if str(n.get("path", "")).endswith(".py")}
    cache: dict[str, str] = {}
    out: set[tuple[str, str]] = set()
    for e in data["edges"]:
        if e.get("gen") or e.get("side") == "pointer":
            continue
        a, b = nodes.get(e["from"]), nodes.get(e["to"])
        if not a or not b:
            continue
        for script, target in ((a, b), (b, a)):
            if script.get("kind") != "generator" or target.get("kind") not in FILE_KINDS or not target.get("path"):
                continue
            sp = script.get("path", "")
            if not sp or sp.startswith(SUBMODULES) or not (root / sp).is_file():
                continue
            tp = target["path"].rstrip("/")
            pat = _pattern(tp)
            files = [sp, *(imported(sp, known, root) if sp.endswith(".py") else [])]
            if not any(pat.search(_text(f, root, cache)) for f in files):
                out.add((script["id"], target["id"]))
    return sorted(out)


def read_baseline(path: Path = BASELINE) -> set[tuple[str, str]]:
    if not path.exists():
        return set()
    with path.open(encoding="utf-8", newline="") as fh:
        return {(r["from"], r["to"]) for r in csv.DictReader(fh)}


def write_baseline(rows: list[tuple[str, str]], path: Path = BASELINE) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["from", "to"])
        w.writerows(sorted(rows))


def problems(stale: list[tuple[str, str]], baseline: set[tuple[str, str]]) -> list[str]:
    now = set(stale)
    out = [
        f"link {a!r} -> {b!r}: the script and the files it imports never name the file; fix or drop the link in the lane file"
        for a, b in sorted(now - baseline)
    ]
    out += [
        f"{BASELINE.name} lists {a!r} -> {b!r}, which is no longer stale or no longer drawn; delete the row"
        for a, b in sorted(baseline - now)
    ]
    return out


def check(data: dict[str, Any], imported: Any) -> list[str]:
    return problems(stale_links(data, imported), read_baseline())


# why: a one-word name or a common file name matches in too many scripts, so it needs its full path or a quoted string
GENERIC = {"index.html", "settings.json", "README.md", "AGENTS.md", "package.json", "config.json", "data.json"}


def _pattern(tp: str) -> re.Pattern[str]:
    name = Path(tp).name
    edge = r"(?<![\w.\-])(?:{})(?![\w\-]|\.\w)"
    full = re.escape(tp)
    if name in GENERIC or not re.search(r"[._\-]", name):
        quoted = rf"[\"']{re.escape(name)}[\"']"
        return re.compile(f"{edge.format(full)}|{quoted}")
    return re.compile(edge.format(f"{full}|{re.escape(name)}"))
