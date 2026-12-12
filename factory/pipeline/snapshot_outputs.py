#!/usr/bin/env hart-python
"""Snapshot and byte-compare every generated output: ADR-044, Lane W0 of wiki/projects/platform-modularity.md."""

from __future__ import annotations

import argparse
import filecmp
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/pipeline", "factory/agent")
import git_cmd
import manifest

ROOT = hartlib.root.REPO_ROOT
MANIFEST_NAME = "snapshot.json"
LOGS = "logs"
OUTPUTS = "outputs"
PACKAGE = "package"
PLUGIN = "external/model-railroad-skills"
VENV = "ops/hart-ops/.venv"
HART_ENV = "tools/env/hart.env"
OFFICE = (".docx", ".pptx", ".xlsx")
PANELS_TOML = "factory/pipeline/panels.toml"
SITE_VIEWS = "www/scripts/site_views.py"
# why: the map boxes that write the publications: make publications' script, its scripts folder, the crew.json writer
PUBLICATION_WRITERS = (
    "ops/hart-ops/bin/rebuild_publications.sh",
    "ops/hart-ops/publications",
    "ops/hart-ops/publications/build_crew_json.py",
)
# why: kept as committed: no step builds it while the USS CTC machine is parked (map box jmri/layouts/hart/parked/ctc)
PARKED = ("jmri/layouts/hart/parked/ctc",)
MAP_BUILDER = "factory/repo/build_pipeline_map.py"
DESCRIPTION = "Snapshot every generated output of a commit into a folder, or compare two snapshots byte for byte."
# why: never kept or compared: Python's caches, Finder's files, and a git folder a glob's walk would enter
SKIP_PARTS = frozenset({"__pycache__", ".DS_Store", ".git"})
# why: the facts the package's deploy stamp is written from (tools/hosts/deploy/common.sh deploy_facts), fixed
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
    pass


@dataclass(frozen=True)
class BuildStep:
    name: str
    argv: tuple[str, ...]
    needs_plugin: bool = False


BUILD_STEPS = (
    BuildStep("panels", ("bash", "jmri/build/schematic/build_panels.sh", "--full"), needs_plugin=True),
    BuildStep("publications", ("bash", "ops/hart-ops/bin/rebuild_publications.sh")),
    BuildStep("site-data", (sys.executable, SITE_VIEWS)),
)
PACKAGE_STEP = BuildStep("package", ("bash", "tools/hosts/sync_hart_package.sh", "--stage-only", "{package}"))


@dataclass(frozen=True)
class StepResult:
    name: str
    status: str
    exit: int | None = None
    seconds: float = 0.0
    why: str = ""

    def outcome(self) -> tuple[str, int | None]:
        return self.status, self.exit


@dataclass
class Snapshot:
    commit: str
    files: dict[str, tuple[int, str]] = field(default_factory=dict)
    steps: list[StepResult] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    uncommitted: int = 0
    content: dict[str, str] = field(default_factory=dict)


def clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git_failed(f: git_cmd.GitFailure) -> str | BaseException:
    # why: a git that cannot start raises its own OSError; a clone has no time limit
    return f.cause or f"{f.command} in {f.cwd} failed: {f.stderr.strip() or f.code}"


git = functools.partial(git_cmd.git, error=SnapshotError, say=_git_failed, strip=False, timeout=None, env=clean_env)


def file_digest(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return path.stat().st_size, h.hexdigest()


def zip_content(path: Path) -> str | None:
    # why: python-docx and python-pptx stamp each zip entry with the build time, so two builds never match byte for byte
    h = hashlib.sha256()
    try:
        with zipfile.ZipFile(path) as z:
            for info in sorted(z.infolist(), key=lambda i: i.filename):
                data = z.read(info)
                h.update(f"{info.filename}\0{len(data)}\0".encode())
                h.update(data)
    except (OSError, zipfile.BadZipFile):
        return None
    return h.hexdigest()


def office_content(root: Path, files: Iterable[str]) -> dict[str, str]:
    found = {f: zip_content(root / f) for f in files if f.endswith(OFFICE)}
    return {f: c for f, c in found.items() if c is not None}


def _kept(rel: str) -> bool:
    return not any(part in SKIP_PARTS or part.endswith(".pyc") for part in rel.split("/"))


def files_under(root: Path, rel: str) -> list[str]:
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


def panel_outputs(panels_toml: Path) -> list[str]:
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
    return written_by(map_graph(copy), PUBLICATION_WRITERS)


def site_view_outputs(copy: Path) -> list[str]:
    done = subprocess.run(
        [sys.executable, SITE_VIEWS, "--list"], cwd=copy, env=clean_env(), capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise SnapshotError(f"{SITE_VIEWS} --list failed: {done.stderr.strip()}")
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def output_paths(copy: Path) -> list[str]:
    paths: list[str] = []
    for group in (panel_outputs(copy / PANELS_TOML), publication_outputs(copy), site_view_outputs(copy), PARKED):
        paths += [p for p in group if p not in paths]
    return paths


def changed_in(copy: Path, ignore: Iterable[str] = ()) -> tuple[list[str], list[str]]:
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
            i += 1  # why: the old path follows a rename or copy
        if path in skip or not _kept(path):
            continue
        (deleted if "D" in code else changed).append(path)
    return sorted(changed), sorted(deleted)


def resolve(source: Path, rev: str) -> str:
    return git("rev-parse", "--verify", f"{rev}^{{commit}}", cwd=source).strip()


def uncommitted_paths(source: Path, commit: str) -> int:
    if commit != resolve(source, "HEAD"):
        return 0
    return len(git("status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all", cwd=source).splitlines())


def make_copy(source: Path, commit: str, where: Path) -> tuple[Path, list[str]]:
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
    settings = machine_settings(source)
    if settings and not (copy / HART_ENV).exists():
        # why: gitignored, so the clone lacks it, and sync_hart_package.sh stops without this machine's settings
        (copy / HART_ENV).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(settings, copy / HART_ENV)
        made.append(HART_ENV)
    return copy, made


def machine_settings(source: Path) -> Path | None:
    own = source / HART_ENV
    if own.is_file():
        return own
    # why: a worktree with none reads the main checkout's, as tools/env/load_env.sh does
    try:
        common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=source).strip())
    except SnapshotError:
        return None
    main = common.parent / HART_ENV
    return main if main.is_file() else None


def plugin_source(source: Path) -> Path | None:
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
    files: dict[str, tuple[int, str]] = {}
    for rel in paths:
        for f in files_under(copy, rel):
            name = f"{OUTPUTS}/{f}"
            if name in files or f == HART_ENV:
                continue
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(copy / f, target)
            files[name] = file_digest(target)
    return files


@dataclass(frozen=True)
class Build:
    steps: Sequence[BuildStep] = BUILD_STEPS
    outputs: Callable[[Path], list[str]] = output_paths


def snapshot(source: Path, dest: Path, rev: str = "HEAD", build: Build = Build(), keep_copy: bool = False) -> Snapshot:
    steps, outputs = build.steps, build.outputs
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
        try:  # why: the list before the steps, from the commit's own files: a build that breaks it still keeps its files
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
        shot.content = office_content(dest, shot.files)
        write_manifest(dest / MANIFEST_NAME, shot)
        return shot
    finally:
        if keep_copy and (where / "repo").is_dir():
            print(f"the copy is kept: {where / 'repo'}")
        else:
            shutil.rmtree(where, ignore_errors=True)


def write_manifest(path: Path, shot: Snapshot) -> None:
    data = {
        "made_by": "factory/pipeline/snapshot_outputs.py",
        "commit": shot.commit,
        "uncommitted": shot.uncommitted,
        "steps": [
            {"name": s.name, "status": s.status, "exit": s.exit, "seconds": s.seconds, "why": s.why} for s in shot.steps
        ],
        "deleted": shot.deleted,
        "files": [
            {"path": p, "size": size, "sha256": sha} | ({"zip_content": shot.content[p]} if p in shot.content else {})
            for p, (size, sha) in shot.files.items()
        ],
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
            content={f["path"]: f["zip_content"] for f in data["files"] if "zip_content" in f},
        )
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise SnapshotError(f"{path}: not a snapshot manifest: {err}") from err


def load_side(path: Path) -> tuple[Snapshot, Path | None]:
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
    shot.content = office_content(path, shot.files)
    return shot, path


def compare(a: Path, b: Path, notes: list[str] | None = None) -> list[str]:
    sa, da = load_side(a)
    sb, db = load_side(b)
    lines = [f"removed {p}" for p in sorted(sa.files.keys() - sb.files.keys())]
    lines += [f"added {p}" for p in sorted(sb.files.keys() - sa.files.keys())]
    for p in sorted(sa.files.keys() & sb.files.keys()):
        same = sa.files[p] == sb.files[p]
        if same and da is not None and db is not None:
            same = filecmp.cmp(da / p, db / p, shallow=False)
        if not same and p in sa.content and sa.content.get(p) == sb.content.get(p):
            if notes is not None:
                notes.append(f"same content (zip timestamps differ) {p}")
            continue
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
            notes: list[str] = []
            lines = compare(args.a, args.b, notes)
            if notes:
                print("\n".join(notes))
            print("\n".join(lines) if lines else f"identical: {args.a} and {args.b}")
            return 1 if lines else 0
        steps = (*BUILD_STEPS, PACKAGE_STEP) if args.package else BUILD_STEPS
        start = time.monotonic()
        shot = snapshot(ROOT, args.dir.resolve(), args.rev, Build(steps), keep_copy=args.keep)
    except SnapshotError as err:
        print(f"snapshot_outputs.py: {err}", file=sys.stderr)
        return 2
    print(f"{len(shot.files)} files of commit {shot.commit[:12]} in {args.dir}, {round(time.monotonic() - start)} s")
    return snapshot_exit(shot, args.dir / LOGS)


def snapshot_exit(shot: Snapshot, logs: Path) -> int:
    bad = [s for s in shot.steps if s.status != "ok"]
    for s in bad:
        why = s.why or f"its log is {logs / f'{s.name}.log'}"
        print(f"not built: {s.name}, {_outcome(s.outcome())}: {why}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
