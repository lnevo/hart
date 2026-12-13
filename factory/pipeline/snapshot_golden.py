#!/usr/bin/env hart-python
"""The golden contract in make ready: Lane G0 of wiki/projects/repo-trim.md (D1213-8624)."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/pipeline")
import snapshot_outputs as so

DESCRIPTION = (
    "Compare the snapshot of HEAD with the snapshot of a base commit, each built once and kept in a cache keyed by "
    "its commit and the engine (snapshot_outputs.py and golden.toml); exit 1 naming each file and its kind."
)


def cache_key(commit: str, engine: Iterable[Path]) -> str:
    h = hashlib.sha256()
    for path in engine:
        h.update(path.read_bytes())
    return f"{commit}-{h.hexdigest()[:12]}"


def all_ok(folder: Path) -> bool:
    try:
        return all(s.status == "ok" for s in so.read_manifest(folder / so.MANIFEST_NAME).steps)
    except so.SnapshotError:
        return False


STALE_WORK_S = 86400  # why: no cold build runs a day, so a work folder that old is a leftover


def running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def stale_work(folder: Path) -> bool:
    """A work folder `.<key>.<pid>` whose run has ended, or one older than STALE_WORK_S."""
    pid = folder.name.rsplit(".", 1)[-1]
    if pid.isdigit() and int(pid) != os.getpid() and not running(int(pid)):
        return True
    return time.time() - folder.stat().st_mtime > STALE_WORK_S


def prune(cache: Path, keep: int, kept: Iterable[Path]) -> None:
    held = {p.resolve() for p in kept}
    for work in (p for p in cache.iterdir() if p.is_dir() and p.name.startswith(".")):
        if stale_work(work):
            shutil.rmtree(work, ignore_errors=True)
    found = (p for p in cache.iterdir() if p.is_dir() and not p.name.startswith("."))  # why: a dot entry is a build
    entries = sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)
    for old in [p for p in entries if p.resolve() not in held][max(0, keep - len(held)) :]:
        shutil.rmtree(old, ignore_errors=True)


def cached(source: Path, rev: str, cache: Path, build: so.Build, engine: Iterable[Path]) -> tuple[Path, str]:
    commit = so.resolve(source, rev)
    folder = cache / cache_key(commit, engine)
    if all_ok(folder):
        os.utime(folder)  # why: prune keeps the entries used last
        return folder, "reused"
    start = time.monotonic()
    work = cache / f".{folder.name}.{os.getpid()}"
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)  # why: an entry with a failed step is built again, never reused
    cache.mkdir(parents=True, exist_ok=True)
    try:
        so.snapshot(source, work, commit, build)
    except BaseException:  # why: an interrupted or failed build leaves no work folder behind
        shutil.rmtree(work, ignore_errors=True)
        raise
    try:
        work.rename(folder)
    except OSError:  # why: another run filled the entry meanwhile; this run's copy goes
        shutil.rmtree(work, ignore_errors=True)
    return folder, f"built in {round(time.monotonic() - start)} s"


@dataclass(frozen=True)
class Gate:
    cache: Path = so.GOLDEN_CACHE
    contract: so.Contract | None = None  # why: None reads golden.toml
    engine: tuple[Path, ...] = tuple(so.ROOT / e for e in so.ENGINE)
    build: so.Build | None = None  # why: None builds what the contract names


def golden(source: Path, base: str, gate: Gate | None = None) -> tuple[list[str], list[str]]:
    gate = gate or Gate()
    contract = gate.contract or so.default_contract()
    build = gate.build or so.contract_build(contract)
    cache = gate.cache
    a, how_a = cached(source, base, cache, build, gate.engine)
    b, how_b = cached(source, "HEAD", cache, build, gate.engine)
    notes = [f"base {a.name[:12]}: {how_a}", f"head {b.name[:12]}: {how_b}"]
    lines = so.compare(a, b, notes, contract)
    prune(cache, so.CACHE_KEEP, (a, b))
    return lines, notes


def has_contract(source: Path, base: str) -> bool:
    # why: a base before the contract was built by other builders and clocks, so its compare would fail on them
    return bool(so.git("ls-tree", "--name-only", so.resolve(source, base), "--", so.GOLDEN_TOML, cwd=source).strip())


def applies(text: str, contract: so.Contract | None = None) -> bool:
    return any(p in text for p in (contract or so.default_contract()).projects)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=DESCRIPTION)
    ap.add_argument("--base", required=True, help="the base commit, as make ready gives it: the PR's merge base")
    ap.add_argument("--cache", type=Path, default=so.GOLDEN_CACHE, help="the cache folder (default %(default)s)")
    args = ap.parse_args(argv)
    try:
        if not has_contract(so.ROOT, args.base):
            print(f"golden contract: skipped, the base {args.base[:12]} has no {so.GOLDEN_TOML} (the PR that adds it)")
            return 0
        lines, notes = golden(so.ROOT, args.base, Gate(args.cache))
    except so.SnapshotError as err:
        print(f"snapshot_golden.py: {err}", file=sys.stderr)
        return 2
    print("\n".join(notes))
    print("\n".join(lines) if lines else "golden contract: the outputs equal the base's")
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())
