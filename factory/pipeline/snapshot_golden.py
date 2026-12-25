#!/usr/bin/env hart-python
"""The golden check in make ready: Lane G0 of wiki/projects/repo-trim.md (D1213-8624), per-step reuse in G0c."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import os
import functools
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/pipeline", "factory/agent")
import golden_counts as gc
import golden_renames as gr
import timing_rows
import snapshot_outputs as so

DESCRIPTION = (
    "The golden check: rebuild the outputs a change could affect and compare them with the base's (main). Only the "
    "build steps whose inputs changed are built; the rest come from the base's cached build, and a change no step "
    "reads builds nothing. Exit 1 naming each file that differs and its kind."
)


def cache_key(tree: str, engine: Iterable[Path]) -> str:
    h = hashlib.sha256()
    for path in engine:
        h.update(path.read_bytes())
    return f"{tree}-{h.hexdigest()[:12]}"


def entry(source: Path, rev: str, cache: Path, engine: Iterable[Path]) -> Path:
    # why: keyed by the tree the builds read, so a merge commit with the PR head's tree reuses make ready's build
    return cache / cache_key(so.git("rev-parse", "--verify", f"{rev}^{{tree}}", cwd=source).strip(), engine)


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


REUSED = "reused from base (inputs unchanged)"
ISOLATED = ".iso"
SKIPPED = "golden contract: no build step's inputs changed, skipped"
RUNNER = "golden"  # why: lane T6a of wiki/projects/timings.md; the step-timings rows of each project step built


def covers(globs: Iterable[str], path: str) -> bool:
    # why: a glob, or a plain path that names the file or a folder above it
    return any(path == g or path.startswith(f"{g}/") or so.manifest_base.glob_regex(g).fullmatch(path) for g in globs)


def changed_files(source: Path, base: str, head: str) -> tuple[str, ...]:
    # why: -z: a quoted name (non-ASCII, core.quotepath) would match no stamp path and pass as unread
    a, b = so.resolve(source, base), so.resolve(source, head)
    text = so.git("diff", "--name-only", "--no-renames", "-z", a, b, cwd=source)
    return tuple(name for name in text.split("\0") if name)


def modified_files(source: Path, base: str, head: str) -> frozenset[str]:
    # why: the paths the PR changed in place (git's M rows); an added, deleted, moved or retyped file is not one
    a, b = so.resolve(source, base), so.resolve(source, head)
    parts = so.git("diff", "--no-renames", "--name-status", "-z", a, b, cwd=source).split("\0")
    return frozenset(name for status, name in zip(parts[0::2], parts[1::2], strict=False) if status == "M")


def renames(source: Path, base: str, head: str) -> gr.Renames:
    # why: G0d (D1213-81b2): the PR's own moves, from git's rename rows (data, not agent text); -l0: no rename limit
    a, b = so.resolve(source, base), so.resolve(source, head)
    diff = so.git("diff", "-M", "-l0", "--name-status", "-z", a, b, cwd=source)
    trees = [so.git("ls-tree", "-r", "-z", "--name-only", rev, cwd=source).split("\0") for rev in (a, b)]
    try:
        return gr.Renames.from_git(diff, *trees)
    except ValueError as err:
        raise so.SnapshotError(f"git diff -M {a[:12]} {b[:12]}: {err}") from err


def counts(source: Path, base: str, head: str) -> gc.Counts:
    # why: G0e (D1213-7af2): the PR's own added and deleted files, from git's A and D rows (data, not agent text)
    a, b = so.resolve(source, base), so.resolve(source, head)
    diff = so.git("diff", "--no-renames", "--name-status", "-z", a, b, cwd=source)
    tree = so.git("ls-tree", "-r", "-z", "--name-only", a, cwd=source).split("\0")
    try:
        return gc.Counts.from_git(diff, tree)
    except ValueError as err:
        raise so.SnapshotError(f"git diff --no-renames {a[:12]} {b[:12]}: {err}") from err


def needs_build(changed: Iterable[str], steps: Iterable[so.BuildStep], contract: so.Contract) -> bool:
    # why: owner (G0c): a change that no build step reads, such as a wiki or docs edit, builds nothing at all
    changed, steps = tuple(changed), tuple(steps)
    if any(not s.inputs for s in steps):
        return True
    return any(covers(s.inputs, p) for s in steps for p in changed) or any(covers(so.PARKED, p) for p in changed)


@dataclass(frozen=True)
class Reuse:
    # why: a head step builds only when the diff or an earlier step changed what it reads; else it takes the base's

    base: Path
    shot: so.Snapshot
    changed: tuple[str, ...]
    steps: tuple[so.BuildStep, ...]
    contract: so.Contract
    # why: isolated files of a step (golden.toml) that the diff only modified are checked on their own, not rebuilt;
    # why: only a head does this, since its result is kept for the compare and not as the base's truth (partial)
    modified: frozenset[str] = frozenset()
    partial: list[str] = dataclasses.field(default_factory=list)
    # why: the base's text of each modified isolated file, handed to the check as {snapshot}/base/<path> so it can
    # why: tell a change that moves other outputs (a page that goes noindex leaves the sitemap) from one that does not
    before: dict[str, str] = dataclasses.field(default_factory=dict)

    def isolated(self, step: so.BuildStep) -> tuple[str, ...]:
        return tuple(sorted(p for p in self.changed if p in self.modified and covers(step.isolated, p)))

    def why_build(self, step: so.BuildStep, owned: dict[str, dict[str, str]]) -> str:
        done = next((s for s in self.shot.steps if s.name == step.name), None)
        if not step.inputs:
            return "it declares no inputs"
        if done is None or done.status != "ok" or step.name not in self.shot.owned:
            return "the base holds no output of it"
        dirty = set(self.changed) - set(self.isolated(step))
        for name, files in owned.items():  # why: an earlier step built here wrote something the base's did not
            base = self.shot.owned.get(name, {})
            dirty |= {p for p in files.keys() | base.keys() if files.get(p) != base.get(p)}
        mine = self.shot.owned[step.name]
        hit = next((p for p in sorted(dirty) if covers(step.inputs, p) or p in mine), None)
        if hit:
            return f"{hit} changed"
        for p, sha in mine.items():
            if sha and self.shot.files.get(f"{so.OUTPUTS}/{p}", (0, ""))[1] != sha:
                return f"the base holds no copy of {p}"
        return ""

    @staticmethod
    def inside(root: Path, path: Path) -> bool:
        return path.resolve().is_relative_to(root)

    def __call__(
        self, step: so.BuildStep, copy: Path, dest: Path, owned: dict[str, dict[str, str]]
    ) -> so.StepResult | None:
        why = self.why_build(step, owned)
        inside = copy.resolve()
        if not why and (
            out := next((p for p in self.shot.owned[step.name] if not self.inside(inside, copy / p)), None)
        ):
            why = f"{out} leaves the copy (a linked folder)"  # why: never write through a link into a checkout
        pages = self.isolated(step) if not why else ()
        if pages and (failed := self.check_pages(step, copy, dest, pages, self.before)):
            why = f"its isolated pages failed their check ({failed})"
        if why:
            print(f"== {step.name}: built, {why}", flush=True)
            return None
        if pages:
            self.partial.append(step.name)
            print(f"== {step.name}: {len(pages)} isolated page(s) checked on their own: {', '.join(pages)}", flush=True)
        for p, sha in self.shot.owned[step.name].items():
            target = copy / p
            if not sha:
                if target.is_file() or target.is_symlink():
                    target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.base / so.OUTPUTS / p, target)  # why: a later step may write it; never link the cache
        if step.keep:
            for f in so.files_under(self.base, step.keep):
                (dest / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.base / f, dest / f)
        (dest / so.LOGS).mkdir(parents=True, exist_ok=True)
        (dest / so.LOGS / f"{step.name}.log").write_text(f"{REUSED}: {self.base.name}\n", encoding="utf-8")
        print(f"== {step.name}: {REUSED}", flush=True)
        done = next(s for s in self.shot.steps if s.name == step.name)
        return so.StepResult(step.name, "ok", done.exit, 0.0, why=REUSED)

    @staticmethod
    def check_pages(
        step: so.BuildStep, copy: Path, dest: Path, pages: tuple[str, ...], before: dict[str, str] | None = None
    ) -> str:
        # why: the step's own page stages and checks on those pages alone (prepare_site.py --pages); "" when they pass
        (dest / so.LOGS).mkdir(parents=True, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix="hart-isolated-")
        try:
            for name, text in (before or {}).items():
                (Path(tmp) / "base" / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / "base" / name).write_text(text, encoding="utf-8", newline="")
            fill = {"{snapshot}": tmp, "{python}": sys.executable}
            argv = [functools.reduce(lambda a, kv: a.replace(*kv), fill.items(), arg) for arg in step.isolated_argv]
            with (dest / so.LOGS / f"{step.name}-isolated.log").open("w", encoding="utf-8") as log:
                done = subprocess.run(
                    [*argv, *pages], cwd=copy, env=so.step_env(), stdout=log, stderr=subprocess.STDOUT, check=False
                )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return "" if done.returncode == 0 else f"exit {done.returncode}, log {so.LOGS}/{step.name}-isolated.log"


def step_lines(side: str, folder: Path) -> list[str]:
    try:
        steps = so.read_manifest(folder / so.MANIFEST_NAME).steps
    except so.SnapshotError:
        return []
    return [f"{side} {s.name}: {REUSED if s.why == REUSED else f'built {round(s.seconds)} s'}" for s in steps]


def record_steps(shot: so.Snapshot, log: Path | None = None) -> None:
    # why: one row per step this build ran (a reused, skipped or listing step has a why and no row): its seconds, ok or
    # why: failed, mode built, commit=; timing_rows adds host= and, inside make ready, run=. The rows are stamped when
    # why: the snapshot ends: snapshot_outputs.py, which runs the steps, is at its line limit
    for s in shot.steps:
        if s.why:
            continue
        timing_rows.note(s.name, "built", f"commit={shot.commit[:12]}", runner=RUNNER)
        timing_rows.record(RUNNER, s.name, s.seconds, s.status, log)


def cached(source: Path, rev: str, cache: Path, build: so.Build, engine: Iterable[Path]) -> tuple[Path, str]:
    commit = so.resolve(source, rev)
    folder = entry(source, commit, cache, engine)
    if all_ok(folder):
        os.utime(folder)  # why: prune keeps the entries used last
        return folder, "reused"
    start = time.monotonic()
    work = cache / f".{folder.name}.{os.getpid()}"
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)  # why: an entry with a failed step is built again, never reused
    cache.mkdir(parents=True, exist_ok=True)
    try:
        record_steps(so.snapshot(source, work, commit, build))
    except BaseException:  # why: an interrupted or failed build leaves no work folder behind
        shutil.rmtree(work, ignore_errors=True)
        raise
    if partial := getattr(build.reuse, "partial", []):
        # why: a head with isolated pages holds the base's copy of them, so it is never a base itself: it is kept
        # why: apart (.iso, which no lookup reads) and replaced by every run, since it also depends on its base
        folder = folder.with_name(folder.name + ISOLATED)
        shutil.rmtree(folder, ignore_errors=True)
    try:
        work.rename(folder)
    except OSError:  # why: another run filled the entry meanwhile; this run's copy goes
        shutil.rmtree(work, ignore_errors=True)
    how = f"built in {round(time.monotonic() - start)} s"
    return folder, how + (f", isolated pages of {', '.join(partial)} checked on their own" if partial else "")


def newest_ancestor(source: Path, commit: str, cache: Path, engine: Iterable[Path]) -> tuple[Path, str] | None:
    suffix = cache_key("", engine)
    if not cache.is_dir():
        return None
    try:
        revs = so.git("log", "--max-count=500", "--skip=1", "--format=%H %T", commit, cwd=source).split("\n")
    except so.SnapshotError:
        return None
    pairs = (line.split() for line in revs if line.strip())
    return next(((cache / f"{t}{suffix}", h) for h, t in pairs if all_ok(cache / f"{t}{suffix}")), None)


def from_ancestor(
    source: Path, commit: str, build: so.Build, gate: Gate, contract: so.Contract
) -> tuple[so.Build, str]:
    if all_ok(entry(source, commit, gate.cache, gate.engine)) or not (
        found := newest_ancestor(source, commit, gate.cache, gate.engine)
    ):
        return build, ""
    ref, old = found
    reuse = Reuse(
        ref, so.read_manifest(ref / so.MANIFEST_NAME), changed_files(source, old, commit), tuple(build.steps), contract
    )
    return dataclasses.replace(build, reuse=reuse), old


@dataclass(frozen=True)
class Gate:
    cache: Path = so.GOLDEN_CACHE
    contract: so.Contract | None = None  # why: None reads golden.toml
    engine: tuple[Path, ...] = tuple(so.ROOT / e for e in so.ENGINE)
    build: so.Build | None = None  # why: None builds what the contract names


def golden(source: Path, base: str, gate: Gate | None = None, head: str = "HEAD") -> tuple[list[str], list[str]]:
    gate = gate or Gate()
    contract = gate.contract or so.default_contract()
    build = gate.build or so.contract_build(contract)
    cache = gate.cache
    moves = renames(source, base, head)  # why: a git row it cannot read fails before any build
    found = counts(source, base, head)
    base_build, old = from_ancestor(source, so.resolve(source, base), build, gate, contract)
    a, how_a = cached(source, base, cache, base_build, gate.engine)
    try:
        shot = so.read_manifest(a / so.MANIFEST_NAME)
    except so.SnapshotError:
        shot = so.Snapshot(commit="")  # why: a base without its manifest reuses nothing
    changed = changed_files(source, base, head)
    modified = modified_files(source, base, head)
    before = {  # why: only files an isolated glob covers; a file the base cannot show is left out and the check refuses it
        p: so.git("show", f"{so.resolve(source, base)}:{p}", cwd=source)
        for p in sorted(modified)
        if any(covers(step.isolated, p) for step in build.steps)
    }
    reuse = Reuse(a, shot, changed, tuple(build.steps), contract, modified, before=before)
    b, how_b = cached(source, head, cache, dataclasses.replace(build, reuse=reuse), gate.engine)
    ids = [so.resolve(source, rev)[:12] for rev in (base, head)]  # why: the notes name commits; entries are trees
    notes = [f"base {ids[0]}: {how_a}", f"head {ids[1]}: {how_b}"]
    if old and how_a != "reused":
        used = [x.name for x in so.read_manifest(a / so.MANIFEST_NAME).steps if x.why == REUSED]
        notes.insert(1, f"base built from cached ancestor {old[:12]}, reused steps: {', '.join(used) or 'none'}")
    notes += [
        *(step_lines("base", a) if how_a != "reused" else []),
        *(step_lines("head", b) if how_b != "reused" else []),
    ]
    lines = so.compare(a, b, notes, contract, gc.Explain(moves, found, changed))
    if moves:
        notes.append(moves.summary(notes))
    if any(n.startswith(gc.EXPLAINED) for n in notes):
        notes.append(found.summary(notes))
    prune(cache, so.CACHE_KEEP, (a, b))
    return lines, notes


def has_contract(source: Path, base: str) -> bool:
    # why: a base before the contract was built by other builders and clocks, so its compare would fail on them
    return bool(so.git("ls-tree", "--name-only", so.resolve(source, base), "--", so.GOLDEN_TOML, cwd=source).strip())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=DESCRIPTION)
    ap.add_argument("--base", required=True, help="the base commit, as make ready gives it: the PR's merge base")
    ap.add_argument("--head", default="HEAD", help="the commit to check (default %(default)s)")
    ap.add_argument("--cache", type=Path, default=so.GOLDEN_CACHE, help="the cache folder (default %(default)s)")
    args = ap.parse_args(argv)
    try:
        if not has_contract(so.ROOT, args.base):
            print(f"golden contract: skipped, the base {args.base[:12]} has no {so.GOLDEN_TOML} (the PR that adds it)")
            return 0
        contract = so.default_contract()
        if not needs_build(changed_files(so.ROOT, args.base, args.head), so.contract_build(contract).steps, contract):
            print(SKIPPED)
            return 0
        lines, notes = golden(so.ROOT, args.base, Gate(args.cache), args.head)
    except so.SnapshotError as err:
        print(f"snapshot_golden.py: {err}", file=sys.stderr)
        return 2
    print("\n".join(notes))
    print("\n".join(lines) if lines else "golden contract: the outputs equal the base's")
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())
