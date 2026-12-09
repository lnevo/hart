#!/usr/bin/env python3
"""snapshot_outputs.py

Snapshot every generated output a code move could change, and compare two snapshots byte for byte (Lane W0 of
wiki/projects/platform-modularity.md). A move PR shows the compare of a snapshot of its base and one of its head.

    python3 tools/pipeline/snapshot_outputs.py snapshot DIR [--rev REV] [--package] [--keep]
    python3 tools/pipeline/snapshot_outputs.py compare A B

snapshot rebuilds the outputs of one commit (REV, default HEAD) in a temporary copy and keeps them in DIR, which
must be empty or missing. It rebuilds rather than copies the checkout's files: a move that changes an output shows
only when the output is built again, and the checkout's own files are whatever the last build left. The copy is a
`git clone --shared` of the checkout in a temporary folder, at REV, so the checkout, its index, its worktree list and
its files are never written; uncommitted changes are not in the snapshot (it says how many there are). In the copy:
the schematic-maps plugin is a clone of the checkout's submodule at the commit's pin (no plugin there: the panels
step is skipped, and the snapshot says so), refs/remotes/origin/main is the checkout's origin/main (the draft
publish step reads main's published files), ops/hart-ops/.venv links to the checkout's when it has one, and the
cache (.cache/hart in the copy, unless HART_CACHE_DIR is set) starts cold. The copy is removed afterwards; --keep
leaves it and prints its path.

The build steps (BUILD_STEPS), in this order, each in the copy:
    panels         bash tools/schematic/build_panels.sh --full, what `make panels FULL=1` runs
    publications   bash tools/ops/rebuild_publications.sh, what `make publications` runs
    site-data      python3 www/scripts/site_views.py, what `make site-data` runs
    package        with --package only: bash tools/hosts/sync_hart_package.sh --stage-only DIR/package, the host
                   packages built and kept in DIR/package/pi and DIR/package/win; nothing is sent and no host is asked
Every step runs, and one that fails is recorded with its exit code (DIR/logs/<step>.log holds its output); snapshot
then exits 1, with what was built still kept. The steps run with HART_SML_AUTO_DISCOVER=0 (the panels step never
starts PanelPro), SCHEMATIC_REQUIRED=1, HART_TABLES and SCHEMATIC_PLUGIN unset, and fixed HART_DEPLOY_* facts, so
the package's cats/deploy_stamp.txt names no commit, date or machine.

What is kept, under DIR/outputs/<repo path> (output_paths; no list here names an output by hand except PARKED):
    - every output of every step of tools/pipeline/panels.toml, the panels manifest build_panels.sh runs (globs
      matched in the copy): tables.xml, both CATS desks, the schematic draft and station sheets, the layer files
    - every box the pipeline map (tools/pipeline/map/, derived by tools/ops/build_pipeline_map.py) draws a link to
      from the publications writers (PUBLICATION_WRITERS): docs/ops, the station map assets, www/data/crew.json
    - every view `python3 www/scripts/site_views.py --list` names: the site's generated JSON and the map page
    - PARKED: jmri/layouts/hart/ctc, the USS CTC machine's GUIObjects.xml and icons, kept as committed; its builder,
      gen_ctc_track_plan.py, is parked with it and no step runs it
    - any other file the steps changed or added in the copy (git status there), so an output no list names is
      still kept
DIR/snapshot.json lists each kept file (path under DIR, size, sha256), the commit, each step's result and any
tracked file a step deleted, so a later compare needs neither a rebuild nor the files.

compare takes two snapshot folders, or a folder and a snapshot.json, or two snapshot.json files: it exits 0 when both
hold the same files with the same bytes, the same step results and the same deleted files, and 1 otherwise, naming
each file added, removed or changed (2: a side is not a snapshot). logs/ and snapshot.json are not compared as files.

A Makefile target is to follow (the coordinator adds it): `make snapshot DIR=<folder> [REV=<rev>] [PACKAGE=1]` and
`make snapshot-compare A=<folder> B=<folder>`, the snapshot under a heavy slot (tools/agent/capacity.py heavy --).
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("tools/pipeline")
import manifest

ROOT = hartlib.root.REPO_ROOT
MANIFEST_NAME = "snapshot.json"
LOGS = "logs"
OUTPUTS = "outputs"
PACKAGE = "package"
PLUGIN = "external/model-railroad-skills"
VENV = "ops/hart-ops/.venv"
PANELS_TOML = "tools/pipeline/panels.toml"
SITE_VIEWS = "www/scripts/site_views.py"
# the map boxes that write the publications: make publications' script, the folder of scripts it runs, and the
# crew.json writer it runs last
PUBLICATION_WRITERS = (
    "tools/ops/rebuild_publications.sh",
    "ops/hart-ops/publications",
    "ops/hart-ops/publications/build_crew_json.py",
)
# kept as committed: no step builds it while the USS CTC machine is parked (map box jmri/layouts/hart/ctc)
PARKED = ("jmri/layouts/hart/ctc",)
SKIP_PARTS = frozenset({"__pycache__", ".DS_Store"})
# the facts the package's deploy stamp is written from (tools/hosts/deploy/common.sh deploy_facts), fixed
DEPLOY_FACTS = {
    "HART_DEPLOY_COMMIT": "snapshot",
    "HART_DEPLOY_BRANCH": "snapshot",
    "HART_DEPLOY_DIRTY": "no",
    "HART_DEPLOY_DIRTY_PATHS": "0",
    "HART_DEPLOY_SOURCE": "snapshot",
    "HART_DEPLOY_REDEPLOY_FROM": "none",
    "HART_DEPLOY_DATE": "snapshot",
    "HART_DEPLOY_FROM": "snapshot",
}


class SnapshotError(Exception):
    """A snapshot that cannot be made or read; the message says why."""


@dataclass(frozen=True)
class BuildStep:
    name: str
    argv: tuple[str, ...]  # run in the copy; {package} is DIR/package
    needs_plugin: bool = False


BUILD_STEPS = (
    BuildStep("panels", ("bash", "tools/schematic/build_panels.sh", "--full"), needs_plugin=True),
    BuildStep("publications", ("bash", "tools/ops/rebuild_publications.sh")),
    BuildStep("site-data", ("python3", SITE_VIEWS)),
)
PACKAGE_STEP = BuildStep("package", ("bash", "tools/hosts/sync_hart_package.sh", "--stage-only", "{package}"))


@dataclass(frozen=True)
class StepResult:
    name: str
    status: str  # "ok", "failed" or "skipped"
    exit: int | None = None
    seconds: float = 0.0
    why: str = ""

    def outcome(self) -> tuple[str, int | None]:
        """What compare compares: not the time a step took."""
        return self.status, self.exit


@dataclass
class Snapshot:
    """What snapshot.json holds."""

    commit: str
    files: dict[str, tuple[int, str]] = field(default_factory=dict)  # path under DIR -> (size, sha256)
    steps: list[StepResult] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)  # tracked files a step deleted in the copy
    uncommitted: int = 0  # uncommitted tracked paths in the checkout, not in the snapshot


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SnapshotError(f"git {' '.join(args)} in {cwd} failed: {done.stderr.strip() or done.returncode}")
    return done.stdout


def file_digest(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return path.stat().st_size, h.hexdigest()


def _kept(rel: str) -> bool:
    return not any(part in SKIP_PARTS or part.endswith(".pyc") for part in rel.split("/"))


def files_under(root: Path, rel: str) -> list[str]:
    """The files at repo path `rel` in `root`: the file itself, every file in a folder (sorted), or the files a
    manifest glob matches; [] when nothing is there."""
    if manifest.is_glob(rel):
        head = rel[: min(rel.index(c) for c in "*?" if c in rel)].rpartition("/")[0]
        pattern = manifest.glob_regex(rel)
        return [p for p in files_under(root, head) if pattern.fullmatch(p)]
    base = root / rel
    if base.is_file():
        return [rel] if _kept(rel) else []
    if not base.is_dir():
        return []
    found = (p.relative_to(root).as_posix() for p in base.rglob("*") if p.is_file())
    return sorted(p for p in found if _kept(p))


# ---- the output list -------------------------------------------------------------------------------------------


def panel_outputs(panels_toml: Path) -> list[str]:
    """Every output path or glob of every step of a panels manifest, in file order (read as manifest.py reads it)."""
    try:
        data, _shown = manifest.read(panels_toml)
    except manifest.ManifestError as err:
        raise SnapshotError(str(err)) from err
    out: list[str] = []
    for step in data.get("step", []):
        for item in step.get("outputs", []):
            path = item if isinstance(item, str) else item.get("path", "")
            if path and path not in out:
                out.append(path)
    return out


def _load_map_builder() -> ModuleType:
    path = ROOT / "tools/ops/build_pipeline_map.py"
    spec = importlib.util.spec_from_file_location("build_pipeline_map", path)
    if spec is None or spec.loader is None:
        raise SnapshotError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def written_by(graph: dict[str, Any], writers: Iterable[str]) -> list[str]:
    """The paths of the boxes the map links to from the boxes at `writers`: links with no side (a side link carries
    no content) to a box that is not itself a script."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    ids = {n["id"] for n in graph["nodes"] if n.get("path") in set(writers)}
    out: list[str] = []
    for e in graph["edges"]:
        target = nodes.get(e["to"], {})
        path = target.get("path", "")
        if e["from"] in ids and not e.get("side") and target.get("kind") != "generator" and path and path not in out:
            out.append(path)
    return out


def publication_outputs() -> list[str]:
    """The publications' outputs, from this checkout's pipeline map."""
    builder = _load_map_builder()
    try:
        graph = builder.graph()
    except builder.GraphError as err:
        raise SnapshotError(f"pipeline map: {err}") from err
    return written_by(graph, PUBLICATION_WRITERS)


def site_view_outputs(copy: Path) -> list[str]:
    """The site's generated views, as the copy's site_views.py lists them."""
    done = subprocess.run([sys.executable, SITE_VIEWS, "--list"], cwd=copy, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SnapshotError(f"{SITE_VIEWS} --list failed: {done.stderr.strip()}")
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def output_paths(copy: Path) -> list[str]:
    """Every output path or glob snapshot keeps for the commit checked out at `copy` (module docstring)."""
    paths: list[str] = []
    for group in (panel_outputs(copy / PANELS_TOML), publication_outputs(), site_view_outputs(copy), PARKED):
        paths += [p for p in group if p not in paths]
    return paths


def changed_in(copy: Path, ignore: Iterable[str] = ()) -> tuple[list[str], list[str]]:
    """The files git status shows changed or added in `copy`, and those deleted; submodules and `ignore` left out."""
    text = git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=all", cwd=copy)
    words = text.split("\0")
    changed: list[str] = []
    deleted: list[str] = []
    skip = set(ignore)
    i = 0
    while i < len(words):
        entry = words[i]
        i += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if "R" in code or "C" in code:
            i += 1  # the old path follows a rename or copy
        if path in skip or not _kept(path):
            continue
        (deleted if "D" in code else changed).append(path)
    return sorted(changed), sorted(deleted)


# ---- the copy and the build ------------------------------------------------------------------------------------


def make_copy(source: Path, rev: str, where: Path) -> tuple[Path, str, list[str]]:
    """A clone of `source` at `rev` in `where`/repo, with the plugin, origin/main and the hart-ops venv as the module
    docstring says. Returns the copy, the commit and the paths made in it that are not the commit's files."""
    commit = git("rev-parse", "--verify", f"{rev}^{{commit}}", cwd=source).strip()
    copy = where / "repo"
    git("clone", "--quiet", "--shared", "--no-checkout", str(source), str(copy), cwd=where)
    git("-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", commit, cwd=copy)
    made: list[str] = []
    try:
        main = git("rev-parse", "--verify", "refs/remotes/origin/main", cwd=source).strip()
    except SnapshotError:
        main = ""
    if main:
        git("update-ref", "refs/remotes/origin/main", main, cwd=copy)
    plugin_git = plugin_source(source)
    pin = git("ls-tree", commit, PLUGIN, cwd=source).split()
    if plugin_git and len(pin) >= 3 and pin[1] == "commit":
        target = copy / PLUGIN
        if target.is_dir() and not any(target.iterdir()):
            target.rmdir()
        git("clone", "--quiet", "--shared", "--no-checkout", str(plugin_git), str(target), cwd=where)
        try:
            git("-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", pin[2], cwd=target)
        except SnapshotError:
            shutil.rmtree(target)
            target.mkdir()
    if (source / VENV).is_dir() and not (copy / VENV).exists():
        (copy / VENV).symlink_to(source / VENV)
        made.append(VENV)
    return copy, commit, made


def plugin_source(source: Path) -> Path | None:
    """The git folder of the checkout's plugin submodule, or None when it is not checked out."""
    folder = source / PLUGIN
    if not (folder / ".git").exists():
        return None
    try:
        return Path(git("rev-parse", "--absolute-git-dir", cwd=folder).strip())
    except SnapshotError:
        return None


def has_plugin(copy: Path) -> bool:
    return (copy / PLUGIN / "plugins/schematic-maps/bin/schematic").exists()


def step_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("HART_TABLES", "SCHEMATIC_PLUGIN")}
    env.update(DEPLOY_FACTS, HART_SML_AUTO_DISCOVER="0", SCHEMATIC_REQUIRED="1")
    return env


def run_step(step: BuildStep, copy: Path, dest: Path) -> StepResult:
    if step.needs_plugin and not has_plugin(copy):
        why = f"no schematic-maps plugin: {PLUGIN} is not checked out at the commit's pin in the checkout"
        print(f"== {step.name}: skipped ({why})", flush=True)
        return StepResult(step.name, "skipped", why=why)
    argv = [a.replace("{package}", str(dest / PACKAGE)) for a in step.argv]
    (dest / LOGS).mkdir(parents=True, exist_ok=True)
    print(f"== {step.name}: {' '.join(argv)}", flush=True)
    start = time.monotonic()
    with (dest / LOGS / f"{step.name}.log").open("w", encoding="utf-8") as log:
        done = subprocess.run(argv, cwd=copy, env=step_env(), stdout=log, stderr=subprocess.STDOUT, check=False)
    seconds = round(time.monotonic() - start, 1)
    status = "ok" if done.returncode == 0 else "failed"
    print(f"   {step.name}: {status} (exit {done.returncode}), {seconds} s", flush=True)
    return StepResult(step.name, status, done.returncode, seconds)


def keep(copy: Path, paths: Iterable[str], dest: Path) -> dict[str, tuple[int, str]]:
    """Copy each file at `paths` (repo paths or globs) from the copy to DEST/outputs; their entries for the manifest."""
    files: dict[str, tuple[int, str]] = {}
    for rel in paths:
        for f in files_under(copy, rel):
            name = f"{OUTPUTS}/{f}"
            if name in files:
                continue
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(copy / f, target)
            files[name] = file_digest(target)
    return files


def snapshot(
    source: Path,
    dest: Path,
    rev: str = "HEAD",
    steps: Sequence[BuildStep] = BUILD_STEPS,
    outputs: Callable[[Path], list[str]] = output_paths,
    keep_copy: bool = False,
) -> Snapshot:
    """Build `steps` for `rev` of `source` in a temporary copy and keep `outputs` and every changed file in `dest`."""
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise SnapshotError(f"{dest} is not an empty folder")
    dest.mkdir(parents=True, exist_ok=True)
    uncommitted = git("status", "--porcelain", "--untracked-files=no", cwd=source).splitlines()
    if uncommitted:
        print(f"note: {len(uncommitted)} uncommitted tracked path(s) in {source} are not in the snapshot")
    where = Path(tempfile.mkdtemp(prefix="hart-snapshot-"))
    try:
        copy, commit, made = make_copy(source, rev, where)
        shot = Snapshot(commit, uncommitted=len(uncommitted))
        shot.steps = [run_step(s, copy, dest) for s in steps]
        changed, shot.deleted = changed_in(copy, made)
        shot.files = keep(copy, [*outputs(copy), *changed], dest)
        if (dest / PACKAGE).is_dir():
            for f in files_under(dest, PACKAGE):
                shot.files[f] = file_digest(dest / f)
        shot.files = dict(sorted(shot.files.items()))
        write_manifest(dest / MANIFEST_NAME, shot)
        return shot
    finally:
        if keep_copy:
            print(f"the copy is kept: {where / 'repo'}")
        else:
            shutil.rmtree(where, ignore_errors=True)


# ---- the manifest and compare ----------------------------------------------------------------------------------


def write_manifest(path: Path, shot: Snapshot) -> None:
    data = {
        "made_by": "tools/pipeline/snapshot_outputs.py",
        "commit": shot.commit,
        "uncommitted": shot.uncommitted,
        "steps": [
            {"name": s.name, "status": s.status, "exit": s.exit, "seconds": s.seconds, "why": s.why} for s in shot.steps
        ],
        "deleted": shot.deleted,
        "files": [{"path": p, "size": size, "sha256": sha} for p, (size, sha) in shot.files.items()],
    }
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def read_manifest(path: Path) -> Snapshot:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Snapshot(
            commit=data["commit"],
            files={f["path"]: (f["size"], f["sha256"]) for f in data["files"]},
            steps=[
                StepResult(s["name"], s["status"], s.get("exit"), s.get("seconds", 0.0), s.get("why", ""))
                for s in data["steps"]
            ],
            deleted=list(data.get("deleted", [])),
            uncommitted=int(data.get("uncommitted", 0)),
        )
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise SnapshotError(f"{path}: not a snapshot manifest: {err}") from err


def load_side(path: Path) -> tuple[Snapshot, Path | None]:
    """A snapshot folder (its files read from disk, the steps from its manifest when it has one) or a snapshot.json;
    the folder is returned for a byte compare."""
    if path.is_file():
        return read_manifest(path), None
    if not path.is_dir():
        raise SnapshotError(f"{path} is neither a snapshot folder nor a {MANIFEST_NAME}")
    shot = read_manifest(path / MANIFEST_NAME) if (path / MANIFEST_NAME).is_file() else Snapshot(commit="")
    shot.files = {}
    for p in sorted(path.rglob("*")):
        rel = p.relative_to(path).as_posix()
        if p.is_file() and rel != MANIFEST_NAME and not rel.startswith(f"{LOGS}/"):
            shot.files[rel] = file_digest(p)
    return shot, path


def compare(a: Path, b: Path) -> list[str]:
    """One line per difference between snapshots `a` and `b`; [] when they are the same."""
    sa, da = load_side(a)
    sb, db = load_side(b)
    lines = [f"removed {p}" for p in sorted(sa.files.keys() - sb.files.keys())]
    lines += [f"added {p}" for p in sorted(sb.files.keys() - sa.files.keys())]
    for p in sorted(sa.files.keys() & sb.files.keys()):
        same = sa.files[p] == sb.files[p]
        if same and da is not None and db is not None:
            same = filecmp.cmp(da / p, db / p, shallow=False)
        if not same:
            lines.append(f"changed {p}")
    steps_a = {s.name: s.outcome() for s in sa.steps}
    steps_b = {s.name: s.outcome() for s in sb.steps}
    for name in sorted(steps_a.keys() | steps_b.keys()):
        if steps_a.get(name) != steps_b.get(name):
            lines.append(f"step {name}: {_outcome(steps_a.get(name))} in A, {_outcome(steps_b.get(name))} in B")
    lines += [f"deleted only in A {p}" for p in sorted(set(sa.deleted) - set(sb.deleted))]
    lines += [f"deleted only in B {p}" for p in sorted(set(sb.deleted) - set(sa.deleted))]
    return lines


def _outcome(o: tuple[str, int | None] | None) -> str:
    if o is None:
        return "not run"
    return o[0] if o[1] is None else f"{o[0]} (exit {o[1]})"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[2])
    sub = ap.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot", help="rebuild one commit's outputs in a temporary copy and keep them in DIR")
    snap.add_argument("dir", type=Path)
    snap.add_argument("--rev", default="HEAD", help="the commit to build (default HEAD)")
    snap.add_argument("--package", action="store_true", help="also build the host packages (--stage-only)")
    snap.add_argument("--keep", action="store_true", help="keep the temporary copy and print its path")
    cmp_ = sub.add_parser("compare", help="compare two snapshots byte for byte; exit 1 naming each difference")
    cmp_.add_argument("a", type=Path)
    cmp_.add_argument("b", type=Path)
    args = ap.parse_args(argv)
    try:
        if args.command == "compare":
            lines = compare(args.a, args.b)
            print("\n".join(lines) if lines else f"identical: {args.a} and {args.b}")
            return 1 if lines else 0
        steps = (*BUILD_STEPS, PACKAGE_STEP) if args.package else BUILD_STEPS
        start = time.monotonic()
        shot = snapshot(ROOT, args.dir.resolve(), args.rev, steps, keep_copy=args.keep)
    except SnapshotError as err:
        print(f"snapshot_outputs.py: {err}", file=sys.stderr)
        return 2
    bad = [s.name for s in shot.steps if s.status != "ok"]
    print(
        f"{len(shot.files)} files of commit {shot.commit[:12]} in {args.dir}, {round(time.monotonic() - start)} s"
        + (f"; not built: {', '.join(bad)} (logs in {args.dir / LOGS})" if bad else "")
    )
    return 1 if any(s.status == "failed" for s in shot.steps) else 0


if __name__ == "__main__":
    sys.exit(main())
