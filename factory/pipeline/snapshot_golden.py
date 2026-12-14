#!/usr/bin/env hart-python
"""The golden check in make ready: Lane G0 of wiki/projects/repo-trim.md (D1213-8624), per-step reuse in G0c."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/pipeline")
import golden_counts as gc
import golden_reads
import golden_renames as gr
import snapshot_outputs as so

# why: G1 (D1214-e17c): 3 days of merges (some 70 a day); the cache keeps 10 entries, and a far diff builds most steps
ANCESTORS = 200
DESCRIPTION = (
    "The golden check: rebuild the outputs a change could affect and compare them with the base's (main). Only the "
    "build steps whose inputs changed are built; the rest come from the base's cached build, and a change no step "
    "reads builds nothing. A base not in the cache starts the same way from the nearest cached build of an ancestor "
    f"(the last {ANCESTORS} first-parent commits). Exit 1 naming each file that differs and its kind."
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
SKIPPED = "golden contract: no build step's inputs changed, skipped"


def covers(globs: Iterable[str], path: str) -> bool:
    # why: a glob, or a plain path that names the file or a folder above it
    return any(path == g or path.startswith(f"{g}/") or so.manifest.glob_regex(g).fullmatch(path) for g in globs)


def changed_files(source: Path, base: str, head: str) -> tuple[str, ...]:
    # why: -z: a quoted name (non-ASCII, core.quotepath) would match no stamp path and pass as unread
    a, b = so.resolve(source, base), so.resolve(source, head)
    text = so.git("diff", "--name-only", "--no-renames", "-z", a, b, cwd=source)
    return tuple(name for name in text.split("\0") if name)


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


def uncovered(
    changed: Iterable[str], steps: Iterable[so.BuildStep], contract: so.Contract, owned: Iterable[str] = ()
) -> list[str]:
    steps, held = tuple(steps), set(owned)
    return [
        p
        for p in changed
        if p not in held and not covers(contract.ignored, p) and not any(covers(s.inputs, p) for s in steps)
    ]


def needs_build(changed: Iterable[str], steps: Iterable[so.BuildStep], contract: so.Contract) -> bool:
    # why: owner (G0c): a change that no build step reads, such as a wiki or docs edit, builds nothing at all
    changed, steps = tuple(changed), tuple(steps)
    if any(not s.inputs for s in steps):
        return True
    if any(covers(s.inputs, p) for s in steps for p in changed):
        return True
    return bool(contract.fallback and uncovered(changed, steps, contract))


@dataclass(frozen=True)
class Reuse:
    # why: a head step builds only when the diff or an earlier step changed what it reads; else it takes the base's

    base: Path
    shot: so.Snapshot
    changed: tuple[str, ...]
    steps: tuple[so.BuildStep, ...]
    contract: so.Contract
    parts: Callable[[so.BuildStep], Iterable[str]] = lambda step: ()  # why: the parts each must have a stamp of
    edited: frozenset[str] = (
        frozenset()
    )  # why: changed files both sides hold; none known means each was added or removed

    def why_build(self, step: so.BuildStep, owned: dict[str, dict[str, str]]) -> str:
        done = next((s for s in self.shot.steps if s.name == step.name), None)
        if not step.inputs:
            return "it declares no inputs"
        if done is None or done.status != "ok" or step.name not in self.shot.owned:
            return "the base holds no output of it"
        dirty = set(self.changed)
        for name, files in owned.items():  # why: an earlier step built here wrote something the base's did not
            base = self.shot.owned.get(name, {})
            dirty |= {p for p in files.keys() | base.keys() if files.get(p) != base.get(p)}
        mine = self.shot.owned[step.name]
        hit = next((p for p in sorted(dirty) if covers(step.inputs, p) or p in mine), None)
        if hit:
            return f"{hit} changed"
        if step.name == self.contract.fallback:
            held = {p for files in self.shot.owned.values() for p in files}
            loose = uncovered(self.changed, self.steps, self.contract, held)
            # why: G2 (D1214-e17c): the base's traced stamps show whether the step read a file no inputs name
            stamps = golden_reads.folder(self.base / so.LOGS, step.name)
            if loose and (unsure := golden_reads.unread(stamps, self.parts(step), loose, self.edited)):
                return f"{loose[0]} is no step's input, and {unsure}"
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
        if why:
            print(f"== {step.name}: built, {why}", flush=True)
            return None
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
        stamps = golden_reads.folder(self.base / so.LOGS, step.name)
        if stamps.is_dir():  # why: G1: a reused step read what the base's did, so a later head still finds its stamps
            shutil.copytree(stamps, golden_reads.folder(dest / so.LOGS, step.name), dirs_exist_ok=True)
        print(f"== {step.name}: {REUSED}", flush=True)
        done = next(s for s in self.shot.steps if s.name == step.name)
        return so.StepResult(step.name, "ok", done.exit, 0.0, why=REUSED)


def edited(source: Path, base: str, head: str) -> frozenset[str]:
    # why: the M rows only; an added, deleted or retyped file can change a folder listing a step made
    a, b = so.resolve(source, base), so.resolve(source, head)
    words = so.git("diff", "--no-renames", "--name-status", "-z", a, b, cwd=source).removesuffix("\0").split("\0")
    if len(words) % 2:  # why: rows it cannot pair count as added or removed, so a listing still builds the step
        return frozenset()
    return frozenset(path for code, path in zip(words[::2], words[1::2], strict=True) if code == "M")


def parts(source: Path) -> Callable[[so.BuildStep], frozenset[str]]:
    return lambda step: golden_reads.stamped_parts(source) if step.reads else frozenset()


def parts_at(source: Path, commit: str) -> Callable[[so.BuildStep], frozenset[str]]:
    # why: the parts the ancestor stamped are those in the base's panels.toml, not the checkout's
    def at(step: so.BuildStep) -> frozenset[str]:
        if not step.reads:
            return frozenset()
        try:
            text = so.git("show", f"{commit}:{golden_reads.PANELS_TOML}", cwd=source)
        except so.SnapshotError:
            return frozenset()  # why: no parts means no stamp is found, so the step is built
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / golden_reads.PANELS_TOML).parent.mkdir(parents=True)
            (Path(tmp) / golden_reads.PANELS_TOML).write_text(text, encoding="utf-8")
            return golden_reads.stamped_parts(Path(tmp))

    return at


def nearest(source: Path, commit: str, cache: Path, engine: Iterable[Path]) -> Path | None:
    # why: the closest first-parent ancestor of the base with a whole cached build from the same engine
    suffix = cache_key("", engine)
    held = {p.name.removesuffix(suffix) for p in cache.glob(f"*{suffix}") if not p.name.startswith(".")}
    if not held:
        return None
    revs = so.git("rev-list", "--first-parent", f"--max-count={ANCESTORS + 1}", commit, "--", cwd=source).split()
    return next((cache / f"{r}{suffix}" for r in revs[1:] if r in held and all_ok(cache / f"{r}{suffix}")), None)


def base_build(source: Path, base: str, build: so.Build, gate: Gate, contract: so.Contract) -> tuple[so.Build, str]:
    # why: a base not cached starts from the nearest cached ancestor and builds only the steps its diff touches
    commit = so.resolve(source, base)
    if all_ok(gate.cache / cache_key(commit, gate.engine)):
        return build, ""
    if not (start := nearest(source, commit, gate.cache, gate.engine)):
        return build, ""
    try:
        shot = so.read_manifest(start / so.MANIFEST_NAME)
    except so.SnapshotError:
        return build, ""
    if not shot.commit or not start.name.startswith(f"{shot.commit}-"):
        return build, ""  # why: a manifest of another commit than its key is no evidence of either
    os.utime(start)  # why: prune keeps the entries used last
    changed, moved = changed_files(source, shot.commit, commit), edited(source, shot.commit, commit)
    reuse = Reuse(start, shot, changed, tuple(build.steps), contract, parts_at(source, commit), moved)
    return dataclasses.replace(build, reuse=reuse), f", from the cached {shot.commit[:12]}"


def step_lines(side: str, folder: Path) -> list[str]:
    try:
        steps = so.read_manifest(folder / so.MANIFEST_NAME).steps
    except so.SnapshotError:
        return []
    return [f"{side} {s.name}: {REUSED if s.why == REUSED else f'built {round(s.seconds)} s'}" for s in steps]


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


def golden(source: Path, base: str, gate: Gate | None = None, head: str = "HEAD") -> tuple[list[str], list[str]]:
    gate = gate or Gate()
    contract = gate.contract or so.default_contract()
    build = gate.build or so.contract_build(contract)
    cache = gate.cache
    moves = renames(source, base, head)  # why: a git row it cannot read fails before any build
    found = counts(source, base, head)
    start, since = base_build(source, base, build, gate, contract)
    a, how_a = cached(source, base, cache, start, gate.engine)
    how_a += since if how_a != "reused" else ""
    try:
        shot = so.read_manifest(a / so.MANIFEST_NAME)
    except so.SnapshotError:
        shot = so.Snapshot(commit="")  # why: a base without its manifest reuses nothing
    changed = changed_files(source, base, head)
    reuse = Reuse(a, shot, changed, tuple(build.steps), contract, parts(source), edited(source, base, head))
    b, how_b = cached(source, head, cache, dataclasses.replace(build, reuse=reuse), gate.engine)
    notes = [f"base {a.name[:12]}: {how_a}", f"head {b.name[:12]}: {how_b}"]
    notes += [
        *(step_lines("base", a) if how_a != "reused" else []),
        *(step_lines("head", b) if how_b != "reused" else []),
    ]
    lines = so.compare(a, b, notes, contract, gc.Explain(moves, found))
    if moves:
        notes.append(moves.summary(notes))
    if any(n.startswith(gc.EXPLAINED) for n in notes):
        notes.append(found.summary(notes))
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
