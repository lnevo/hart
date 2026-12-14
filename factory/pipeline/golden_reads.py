#!/usr/bin/env hart-python
"""What a base build's step read, from its traced stamps: Lane G2 of wiki/projects/ci-repeat-work.md (D1214-e17c)."""

from __future__ import annotations

import json
import shutil
from collections.abc import Container, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import manifest

STAMP_VERSION = 1  # why: factory/audit/traced_read.py VERSION; another format is not read
STATE_KEYS = ("files", "missing", "dirs", "present")
PANELS_TOML = "factory/pipeline/panels.toml"
# why: the trace hook runs inside every traced process and is not in its own read set (traced.HOOK_FILES)
HOOK = ("factory/audit/traced.py", "factory/audit/traced_read.py", "factory/audit/trace_hook/")


def folder(logs: Path, step: str) -> Path:
    return logs / f"{step}.reads"


def save(copy: Path, reads: str, dest: Path) -> int:
    # why: the stamps are in the throwaway copy; kept beside the step's log, which the compare leaves out
    found = sorted((copy / reads).glob("*.json")) if reads else []
    if found:
        dest.mkdir(parents=True, exist_ok=True)
    for f in found:
        shutil.copyfile(f, dest / f.name)
    return len(found)


def stamped_parts(root: Path) -> frozenset[str]:
    # why: panel_stamps.py stamps the "step" entries of panels.toml; a guard writes nothing and has no stamp
    try:
        data, _shown = manifest.read(root / PANELS_TOML)
    except manifest.ManifestError:
        return frozenset()
    entries = data.get("step", [])
    return frozenset(str(s.get("name", "")) for s in entries if isinstance(s, dict) and s.get("mode") == "step")


def _under(path: str, top: str) -> bool:
    return top in (".", "") or path == top or path.startswith(top.rstrip("/") + "/")


@dataclass(frozen=True)
class Reads:
    files: frozenset[str]  # why: read, probed absent or stat'ed: the exact path matters
    dirs: frozenset[str]  # why: listed: only a file added or removed below one changes its names (traced listing)
    gits: tuple[tuple[str, ...], ...]  # why: the read-only git commands a step ran, replayed by the stamp

    def reader(self, path: str, moved: bool) -> str:
        if path in self.files or any(_under(f, path) for f in self.files):
            return "a step read it"
        if moved and any(_under(path, d) for d in self.dirs):
            return "a step listed its folder"
        if any(path.startswith(h) if h.endswith("/") else path == h for h in HOOK):
            return "it is trace hook code"
        if any(_under(path, a.replace("{root}/", "")) for argv in self.gits for a in argv[1:] if "/" in a):
            return "a step's git command names it"
        if any(not names_its_paths(argv) for argv in self.gits):
            return "a step's git command lists paths it does not name"
        return ""


def names_its_paths(argv: Sequence[str]) -> bool:
    # why: fail safe: a stamp's git row is (cwd, "git", "-C", dir, subcommand, ...); it reads only the paths it names
    # when they are plain repo paths (no glob, no REV:path), or it is rev-parse HEAD / --git-common-dir
    rest = list(argv[1:])
    if rest[:1] == ["git"]:
        rest = rest[1:]
    while rest[:1] == ["-C"]:
        rest = rest[2:]
    if not rest:
        return False
    cmd, words = rest[0], [w for w in rest[1:] if not w.startswith("-")]
    if cmd == "rev-parse":
        return words in ([], ["HEAD"])
    return (
        cmd in ("ls-files", "ls-tree", "diff", "log", "show")
        and bool(words)
        and all("/" in w and not any(c in w for c in "*?[:") for w in words)
    )


def load(where: Path, parts: Iterable[str]) -> Reads | str:
    # why: the union of the stamps in `where`, one per part, or why they cannot answer (then the step is built)
    files: set[str] = set()
    dirs: set[str] = set()
    gits: list[tuple[str, ...]] = []
    for part in sorted(parts) or ["(no part listed)"]:
        try:
            stamp = json.loads((where / f"{part}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return f"the base kept no stamp of {part}"
        if not isinstance(stamp, dict) or not isinstance(state := stamp.get("state"), dict):
            return f"the stamp of {part} is not in a known format"
        if stamp.get("version") != STAMP_VERSION:
            return f"the stamp of {part} is not in a known format"
        if any(not isinstance(state.get(k), dict) for k in STATE_KEYS) or not isinstance(stamp.get("git", []), list):
            return f"the stamp of {part} is not in a known format"
        if stamp.get("programs"):
            return f"{part} ran {', '.join(map(str, stamp['programs']))}, which the trace cannot see"
        files |= {n for k in ("files", "missing", "present") for n in state[k]}
        dirs |= set(state["dirs"])
        gits += [tuple(map(str, g)) for g in stamp.get("git", [])]
    return Reads(frozenset(files), frozenset(dirs), tuple(gits))


def unread(where: Path, parts: Iterable[str], paths: Iterable[str], kept: Container[str]) -> str:
    # why: "" only when the stamps show no part read any of `paths`; else the first one and why it counts as read
    # why: `kept` holds the paths both sides have (edited in place); any other was added or removed
    reads = load(where, parts)
    if isinstance(reads, str):
        return reads
    return next((f"{p} may be read: {why}" for p in paths if (why := reads.reader(p, p not in kept))), "")
