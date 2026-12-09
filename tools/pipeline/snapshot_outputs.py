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
its files are never written; uncommitted changes are not in the snapshot (when REV is HEAD it says how many tracked
paths are uncommitted, submodule pointers left out). Every git and step command runs with no GIT_* variable from the
caller (clean_env: a hook's GIT_DIR would point it at another repo). In the copy:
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
then exits 1, with what was built still kept. A step that is skipped (the panels step with no plugin) also makes it
exit 1, naming why: the snapshot is incomplete. The output list is worked out before the steps; when it cannot be
(the copy's map or site_views.py fails), an "outputs" step is recorded as failed, the files git status shows changed
are still kept, snapshot.json is still written, and snapshot exits 1. The steps run with HART_SML_AUTO_DISCOVER=0 (the panels step never
starts PanelPro), SCHEMATIC_REQUIRED=1, HART_TABLES and SCHEMATIC_PLUGIN unset, and fixed HART_DEPLOY_* facts, so
the package's cats/deploy_stamp.txt names no commit, date or machine.

What is kept, under DIR/outputs/<repo path> (output_paths; no list here names an output by hand except PARKED):
    - every output of every step of tools/pipeline/panels.toml, the panels manifest build_panels.sh runs (globs
      matched in the copy): tables.xml, both CATS desks, the schematic draft and station sheets, the layer files
    - every box the copy's pipeline map (`python3 tools/ops/build_pipeline_map.py --json` run in the copy, so the
      map is the commit's) draws a link to from the publications writers (PUBLICATION_WRITERS): docs/ops, the station map assets, www/data/crew.json
    - every view `python3 www/scripts/site_views.py --list` names: the site's generated JSON and the map page
    - PARKED: jmri/layouts/hart/ctc, the USS CTC machine's GUIObjects.xml and icons, kept as committed; its builder,
      gen_ctc_track_plan.py, is parked with it and no step runs it
    - any other file the steps changed or added in the copy (git status there), so an output no list names is
      still kept
DIR/snapshot.json lists each kept file (path under DIR, size, sha256), the commit, each step's result and any
tracked file a step deleted, so a later compare needs neither a rebuild nor the files.

compare takes two snapshot folders, or a folder and a snapshot.json, or two snapshot.json files: it exits 0 when both
hold the same files with the same bytes, the same step results and the same deleted files, and 1 otherwise, naming
each file added, removed or changed (2: a side is not a snapshot). A step that is not "ok" on either side is a
difference too, even when both sides failed or skipped it alike: two incomplete snapshots prove nothing. logs/,
snapshot.json and the files snapshot never keeps (SKIP_PARTS, .pyc) are not compared as files.

A Makefile target is to follow (the coordinator adds it): `make snapshot DIR=<folder> [REV=<rev>] [PACKAGE=1]` and
`make snapshot-compare A=<folder> B=<folder>`, the snapshot under a heavy slot (tools/agent/capacity.py heavy --).
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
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
MAP_BUILDER = "tools/ops/build_pipeline_map.py"
DESCRIPTION = "Snapshot every generated output of a commit into a folder, or compare two snapshots byte for byte."
# never kept or compared: Python's caches, Finder's files, and a git folder a glob's walk would enter
SKIP_PARTS = frozenset({"__pycache__", ".DS_Store", ".git"})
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


def clean_env() -> dict[str, str]:
    """This process's environment without GIT_* variables, for every git and step command."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, env=clean_env(), capture_output=True, text=True, check=False)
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


def map_graph(copy: Path) -> dict[str, Any]:
    """The copy's pipeline map as its own builder derives it (--json, run in the copy with the copy's hartlib): the
    builder's root is fixed when it is imported, so it cannot be loaded here for another checkout."""
    done = subprocess.run(
        [sys.executable, MAP_BUILDER, "--json"], cwd=copy, env=clean_env(), capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise SnapshotError(f"{MAP_BUILDER} --json failed in the copy: {done.stderr.strip() or done.returncode}")
    try:
        graph = json.loads(done.stdout)
    except ValueError as err:
        raise SnapshotError(f"{MAP_BUILDER} --json printed no graph: {err}") from err
    if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list) or "edges" not in graph:
        raise SnapshotError(f"{MAP_BUILDER} --json printed no graph with nodes and edges")
    return graph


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


def publication_outputs(copy: Path) -> list[str]:
    """The publications' outputs, from the copy's pipeline map."""
    return written_by(map_graph(copy), PUBLICATION_WRITERS)


def site_view_outputs(copy: Path) -> list[str]:
    """The site's generated views, as the copy's site_views.py lists them."""
    done = subprocess.run(
        [sys.executable, SITE_VIEWS, "--list"], cwd=copy, env=clean_env(), capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise SnapshotError(f"{SITE_VIEWS} --list failed: {done.stderr.strip()}")
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def output_paths(copy: Path) -> list[str]:
    """Every output path or glob snapshot keeps for the commit checked out at `copy` (module docstring)."""
    paths: list[str] = []
    for group in (panel_outputs(copy / PANELS_TOML), publication_outputs(copy), site_view_outputs(copy), PARKED):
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


def resolve(source: Path, rev: str) -> str:
    """The full commit id `rev` names in `source`."""
    return git("rev-parse", "--verify", f"{rev}^{{commit}}", cwd=source).strip()


def uncommitted_paths(source: Path, commit: str) -> int:
    """How many tracked paths in `source` differ from `commit`, when `commit` is its HEAD (else 0: the checkout's
    edits say nothing about another commit); submodule pointers left out."""
    if commit != resolve(source, "HEAD"):
        return 0
    return len(git("status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all", cwd=source).splitlines())


def make_copy(source: Path, commit: str, where: Path) -> tuple[Path, list[str]]:
    """A clone of `source` at `commit` in `where`/repo, with the plugin, origin/main and the hart-ops venv as the module
    docstring says. Returns the copy and the paths made in it that are not the commit's files."""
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
    return copy, made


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
    env = {k: v for k, v in clean_env().items() if k not in ("HART_TABLES", "SCHEMATIC_PLUGIN")}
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
    commit = resolve(source, rev)
    dest.mkdir(parents=True, exist_ok=True)
    uncommitted = uncommitted_paths(source, commit)
    if uncommitted:
        print(f"note: {uncommitted} uncommitted tracked path(s) in {source} are not in the snapshot")
    where = Path(tempfile.mkdtemp(prefix="hart-snapshot-"))
    try:
        copy, made = make_copy(source, commit, where)
        shot = Snapshot(commit, uncommitted=uncommitted)
        try:  # the list before the steps, from the commit's own files: a build that breaks it still keeps its files
            paths = outputs(copy)
            listed = None
        except SnapshotError as err:
            paths, listed = [], StepResult("outputs", "failed", why=str(err))
            print(f"== outputs: failed ({err}); keeping only the files the steps changed", flush=True)
        shot.steps = [run_step(s, copy, dest) for s in steps]
        if listed is not None:
            shot.steps.insert(0, listed)
        changed, shot.deleted = changed_in(copy, made)
        shot.files = keep(copy, [*paths, *changed], dest)
        if (dest / PACKAGE).is_dir():
            for f in files_under(dest, PACKAGE):
                shot.files[f] = file_digest(dest / f)
        shot.files = dict(sorted(shot.files.items()))
        write_manifest(dest / MANIFEST_NAME, shot)
        return shot
    finally:
        if keep_copy and (where / "repo").is_dir():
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
        if p.is_file() and rel != MANIFEST_NAME and not rel.startswith(f"{LOGS}/") and _kept(rel):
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
        oa, ob = steps_a.get(name), steps_b.get(name)
        if oa != ob:
            lines.append(f"step {name}: {_outcome(oa)} in A, {_outcome(ob)} in B")
        elif oa is not None and oa[0] != "ok":
            lines.append(f"step {name}: {_outcome(oa)} in both A and B, so neither holds what it builds")
    lines += [f"deleted only in A {p}" for p in sorted(set(sa.deleted) - set(sb.deleted))]
    lines += [f"deleted only in B {p}" for p in sorted(set(sb.deleted) - set(sa.deleted))]
    return lines


def _outcome(o: tuple[str, int | None] | None) -> str:
    if o is None:
        return "not run"
    return o[0] if o[1] is None else f"{o[0]} (exit {o[1]})"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=DESCRIPTION)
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
    print(f"{len(shot.files)} files of commit {shot.commit[:12]} in {args.dir}, {round(time.monotonic() - start)} s")
    return snapshot_exit(shot, args.dir / LOGS)


def snapshot_exit(shot: Snapshot, logs: Path) -> int:
    """1, naming each step that failed or was skipped and why, when the snapshot is incomplete; else 0."""
    bad = [s for s in shot.steps if s.status != "ok"]
    for s in bad:
        why = s.why or f"its log is {logs / f'{s.name}.log'}"
        print(f"not built: {s.name}, {_outcome(s.outcome())}: {why}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
