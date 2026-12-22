#!/usr/bin/env hart-python
"""Snapshot and byte-compare every generated output: ADR-044, Lane W0 of wiki/projects/platform-modularity.md."""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import filecmp
import functools
import hashlib
import importlib
import io
import json
import os
import re
import xml.etree.ElementTree as ET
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
from hartlib.core.files import BUILD_TIME_ENV
from hartlib.core.paths import cache_dir, main_checkout

hartlib.root.use("factory/pipeline", "factory/agent")
import git_cmd
import golden_fingerprint as gf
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
OFFICE_DATES = re.compile(rb"(<dcterms:(created|modified)\b[^>]*>)[^<]*(</dcterms:\2>)")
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
    keep: str = ""  # why: a folder under the snapshot the step writes into ({snapshot}/<keep>), kept file by file
    outputs: tuple[str, ...] = ()  # why: kept even when the build leaves them unchanged against the commit
    inputs: tuple[str, ...] = ()  # why: globs of the files it reads; none means it is never reused from a base
    isolated: tuple[str, ...] = ()  # why: inputs whose edit changes only their own output; see golden.toml
    isolated_argv: tuple[str, ...] = ()


@dataclass(frozen=True)
class Kind:
    name: str
    paths: tuple[str, ...] = ()
    module: str = ""  # why: structure: the module whose main([old, new]) exits 0 when the structure is the same
    source: tuple[str, ...] = ()  # why: source kinds: the globs it is built from; it differs only when the diff has one
    follow: gf.Rules = ()  # why: fingerprint: each entry name's globs (golden_fingerprint.py)


@dataclass(frozen=True)
class Contract:
    steps: tuple[BuildStep, ...] = ()
    links: tuple[str, ...] = ()
    submodules: tuple[str, ...] = ()
    kinds: tuple[Kind, ...] = ()
    inputs: tuple[tuple[str, tuple[str, ...]], ...] = ()  # why: [inputs]: the globs of each built-in step

    def kind_of(self, path: str) -> Kind:
        return next((k for k in self.kinds if any(manifest.glob_regex(g).fullmatch(path) for g in k.paths)), BYTES)


BYTES = Kind("bytes")
GOLDEN_TOML = "factory/pipeline/golden.toml"
GOLDEN_CACHE = Path.home() / ".cache/hart/golden"
CACHE_KEEP = 10  # why: snapshots kept in the cache; each holds a whole site build, and parallel lanes share it
# why: a change to any of these builds a new cache entry; snapshot_golden.py decides which steps a head reuses
ENGINE = (
    "factory/pipeline/snapshot_outputs.py",
    "factory/pipeline/snapshot_golden.py",
    GOLDEN_TOML,
)
FIXED_TIME = "946684800"  # why: 2000-01-01 UTC; a zip holds no time before 1980, so 0 breaks the Office builders


def _strings(table: dict[str, Any], key: str, where: str) -> tuple[str, ...]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise SnapshotError(f"{where}: {key} must be a list of strings")
    return tuple(value)


def read_contract(path: Path) -> Contract:
    try:
        data, shown = manifest.read(path)
    except manifest.ManifestError as err:
        raise SnapshotError(str(err)) from err
    steps, kinds = [], []
    for i, s in enumerate(data.get("step", [])):
        where = f"{shown} step {i + 1}"
        if not isinstance(s.get("name"), str) or not _strings(s, "argv", where):
            raise SnapshotError(f"{where}: needs a name and an argv")
        keep = s.get("keep", "")
        if not isinstance(keep, str):
            raise SnapshotError(f"{where}: keep must be a folder name")
        outputs, reads = _strings(s, "outputs", where), _strings(s, "inputs", where)
        iso, check = _strings(s, "isolated", where), _strings(s, "isolated_argv", where)
        if bool(iso) != bool(check):
            raise SnapshotError(f"{where}: isolated and isolated_argv go together")
        steps.append(BuildStep(s["name"], _strings(s, "argv", where), keep=keep, outputs=outputs, inputs=reads,
                               isolated=iso, isolated_argv=check))  # fmt: skip
    for i, k in enumerate(data.get("kind", [])):
        where = f"{shown} kind {i + 1}"
        if k.get("name") not in COMPARATORS:
            raise SnapshotError(f"{where}: name must be one of {', '.join(sorted(COMPARATORS))}")
        module = k.get("module", "")
        if k["name"] == "structure" and not (isinstance(module, str) and module):
            raise SnapshotError(f"{where}: a structure kind names its module")
        source = _strings(k, "source", where)
        if k["name"] in SOURCE_KINDS and not source:
            raise SnapshotError(f"{where}: a source kind names its source globs")
        kinds.append(Kind(k["name"], _strings(k, "paths", where), module, source, gf.rules(k, where, SnapshotError)))
    links = _strings(data.get("links", {}), "paths", f"{shown} links")
    submodules = _strings(data.get("submodules", {}), "paths", f"{shown} submodules")
    table = data.get("inputs", {})
    inputs = tuple((name, _strings(table, name, f"{shown} inputs")) for name in table)
    return Contract(tuple(steps), links, submodules, tuple(kinds), inputs)


BUILD_STEPS = (
    BuildStep("publications", ("bash", "ops/hart-ops/bin/rebuild_publications.sh")),
    BuildStep("site-data", (sys.executable, SITE_VIEWS)),
)
PACKAGE_STEP = BuildStep(
    "package", ("bash", "tools/hosts/sync_hart_package.sh", "--stage-only", "{package}"), keep=PACKAGE
)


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
    owned: dict[str, dict[str, str]] = field(default_factory=dict)  # why: step -> copy path -> sha256, "" deleted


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
    # why: the Office builders stamp each zip entry with the clock, and openpyxl docProps/core.xml's dcterms dates too
    h = hashlib.sha256()
    try:
        with zipfile.ZipFile(path) as z:
            for info in sorted(z.infolist(), key=lambda i: i.filename):
                data = OFFICE_DATES.sub(rb"\1\3", z.read(info))
                h.update(f"{info.filename}\0{len(data)}\0".encode() + data)
    except (OSError, zipfile.BadZipFile):
        return None
    return h.hexdigest()


def office_content(root: Path, files: Iterable[str]) -> dict[str, str]:
    return {f: c for f in files if f.endswith(OFFICE) and (c := zip_content(root / f)) is not None}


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
    for group in (publication_outputs(copy), site_view_outputs(copy), PARKED):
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


def link_ignored(source: Path, copy: Path, links: Iterable[str]) -> list[str]:
    # why: gitignored, so the clone lacks them; read from the main checkout, as a worktree links media/ (D1213-3c44)
    made: list[str] = []
    main = main_checkout(source)
    for rel in links:
        found = next((p for p in (main / rel, source / rel) if p.exists()), None)
        if found is None or (copy / rel).exists() or (copy / rel).is_symlink():
            continue
        (copy / rel).parent.mkdir(parents=True, exist_ok=True)
        (copy / rel).symlink_to(found.resolve())
        made.append(rel)
    return made


def make_copy(source: Path, commit: str, where: Path, build: Build | None = None) -> tuple[Path, list[str]]:
    build = build or Build()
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
    for rel in dict.fromkeys((PLUGIN, *build.submodules)):
        clone_submodule(source, commit, copy, rel)
    if (source / VENV).is_dir() and not (copy / VENV).exists():
        (copy / VENV).symlink_to(source / VENV)
        made.append(VENV)
    settings = machine_settings(source)
    if settings and not (copy / HART_ENV).exists():
        # why: gitignored, so the clone lacks it, and sync_hart_package.sh stops without this machine's settings
        (copy / HART_ENV).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(settings, copy / HART_ENV)
        made.append(HART_ENV)
    return copy, made + link_ignored(source, copy, build.links)


def machine_settings(source: Path) -> Path | None:
    own = source / HART_ENV
    if own.is_file():
        return own
    # why: a worktree with none reads the main checkout's, as tools/env/load_env.sh does
    main = main_checkout(source) / HART_ENV
    return main if main != own and main.is_file() else None


def submodule_source(source: Path, rel: str) -> Path | None:
    # why: a worktree leaves submodules empty; the main checkout holds them, as it holds media/
    for folder in dict.fromkeys((source / rel, main_checkout(source) / rel)):
        if not (folder / ".git").exists():
            continue
        try:
            return Path(git("rev-parse", "--absolute-git-dir", cwd=folder).strip())
        except SnapshotError:
            continue
    return None


def clone_submodule(source: Path, commit: str, copy: Path, rel: str) -> None:
    found = submodule_source(source, rel)
    pin = git("ls-tree", commit, rel, cwd=source).split()
    if not found or len(pin) < 3 or pin[1] != "commit":
        return
    target = copy / rel
    if target.is_dir() and not any(target.iterdir()):
        target.rmdir()
    git("clone", "--quiet", "--shared", "--no-checkout", str(found), str(target), cwd=copy)
    try:
        git("-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", pin[2], cwd=target)
    except SnapshotError:
        shutil.rmtree(target)
        target.mkdir()


def has_plugin(copy: Path) -> bool:
    return (copy / PLUGIN / "plugins/schematic-maps/bin/schematic").exists()


def step_env() -> dict[str, str]:
    env = {k: v for k, v in clean_env().items() if k not in ("HART_TABLES", "SCHEMATIC_PLUGIN")}
    env.update(DEPLOY_FACTS, HART_SML_AUTO_DISCOVER="0", SCHEMATIC_REQUIRED="1")
    env[BUILD_TIME_ENV] = FIXED_TIME  # why: every dated build writes the same stamp (hartlib.core.files.build_time)
    # why: a copy is its own main checkout, so its cache would start empty; the main checkout's keeps photo runs warm
    env["HART_CACHE_DIR"] = str(cache_dir(""))
    return env


def run_step(step: BuildStep, copy: Path, dest: Path) -> StepResult:
    if step.needs_plugin and not has_plugin(copy):
        why = f"no schematic-maps plugin: {PLUGIN} is not checked out at the commit's pin in the checkout"
        print(f"== {step.name}: skipped ({why})", flush=True)
        return StepResult(step.name, "skipped", why=why)
    fill = {"{package}": str(dest / PACKAGE), "{snapshot}": str(dest), "{python}": sys.executable}
    argv = [functools.reduce(lambda a, kv: a.replace(*kv), fill.items(), arg) for arg in step.argv]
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


# why: (step, copy, snapshot folder, what the earlier steps wrote) -> a result when it put a base's outputs in place
Reuser = Callable[[BuildStep, Path, Path, dict[str, dict[str, str]]], "StepResult | None"]


@dataclass(frozen=True)
class Build:
    steps: Sequence[BuildStep] = BUILD_STEPS
    outputs: Callable[[Path], list[str]] = output_paths
    links: Sequence[str] = ()
    submodules: Sequence[str] = ()  # why: cloned at the commit's pin, as the plugin is
    reuse: Reuser | None = None  # why: None builds every step


def contract_build(contract: Contract, package: bool = False) -> Build:
    builtin = dict(contract.inputs)
    names = {s.name for s in (*BUILD_STEPS, PACKAGE_STEP, *contract.steps)}
    if unknown := sorted(set(builtin) - names):
        raise SnapshotError(f"{GOLDEN_TOML}: no build step is named {', '.join(unknown)}")
    steps = (*BUILD_STEPS, *contract.steps, *((PACKAGE_STEP,) if package else ()))
    steps = tuple(dataclasses.replace(s, inputs=builtin.get(s.name, s.inputs)) for s in steps)
    return Build(steps, links=contract.links, submodules=contract.submodules)


def _written(copy: Path, listed: Iterable[str], made: Iterable[str]) -> dict[str, tuple[int, int] | None]:
    changed, deleted = changed_in(copy, made)
    state: dict[str, tuple[int, int] | None] = dict.fromkeys(deleted)
    for p in dict.fromkeys([*(f for rel in listed for f in files_under(copy, rel)), *changed]):
        try:
            st = (copy / p).stat()
        except OSError:
            state[p] = None
            continue
        state[p] = (st.st_size, st.st_mtime_ns)
    return state


def _owned(copy: Path, before: dict[str, Any], after: dict[str, Any]) -> dict[str, str]:
    # why: what a step wrote or deleted in the copy, so a later head can take it from this snapshot unbuilt
    gone = object()
    moved = sorted(p for p in before.keys() | after.keys() if before.get(p, gone) != after.get(p, gone))
    return {p: file_digest(copy / p)[1] if (copy / p).is_file() else "" for p in moved}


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
        copy, made = make_copy(source, commit, where, build)
        shot = Snapshot(commit, uncommitted=uncommitted)
        try:  # why: the list before the steps, from the commit's own files: a build that breaks it still keeps its files
            paths = outputs(copy)
            listed = None
        except SnapshotError as err:
            paths, listed = [], StepResult("outputs", "failed", why=str(err))
            print(f"== outputs: failed ({err}); keeping only the files the steps changed", flush=True)
        watched = [*paths, *(p for s in steps for p in s.outputs)]
        state = _written(copy, watched, made)
        reuse = build.reuse if listed is None else None  # why: without the output list no step's files are known
        for s in steps:
            done = reuse(s, copy, dest, shot.owned) if reuse else None
            shot.steps.append(done or run_step(s, copy, dest))
            state, before = _written(copy, watched, made), state
            shot.owned[s.name] = _owned(copy, before, state)
        if listed is not None:
            shot.steps.insert(0, listed)
        changed, shot.deleted = changed_in(copy, made)
        named = [p for s in steps for p in s.outputs]
        shot.files = keep(copy, [*paths, *named, *changed], dest)
        for folder in dict.fromkeys([PACKAGE, *(s.keep for s in steps if s.keep)]):
            for f in files_under(dest, folder):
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
        "owned": shot.owned,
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
            steps=[StepResult(s["name"], s["status"], s.get("exit"), s.get("seconds", 0.0), s.get("why", ""))
                   for s in data["steps"]],  # fmt: skip
            deleted=list(data.get("deleted", [])),
            uncommitted=int(data.get("uncommitted", 0)),
            content={f["path"]: f["zip_content"] for f in data["files"] if "zip_content" in f},
            owned={str(k): dict(v) for k, v in data.get("owned", {}).items()},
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


@dataclass(frozen=True)
class Pair:
    path: str
    a: Snapshot
    b: Snapshot
    da: Path | None
    db: Path | None
    path_a: str = ""  # why: G0d; the base's path when the PR's renames moved the file, else path
    explain: Any = None  # why: compare's renames (golden_counts.Explain), whose sourced() reads the PR's diff

    @property
    def pa(self) -> str:
        return self.path_a or self.path

    def same_bytes(self) -> bool:
        same = self.a.files[self.pa] == self.b.files[self.path]
        if same and self.da is not None and self.db is not None:
            same = filecmp.cmp(self.da / self.pa, self.db / self.path, shallow=False)
        return same

    def both(self) -> tuple[Path, Path] | None:
        return None if self.da is None or self.db is None else (self.da / self.pa, self.db / self.path)


# why: a comparator gives (same, note): the note says why a normalised compare called it the same, or how it differs
Comparator = Callable[[Pair, Kind], tuple[bool, str]]


def by_bytes(pair: Pair, kind: Kind) -> tuple[bool, str]:
    return pair.same_bytes(), ""


def by_names(pair: Pair, kind: Kind) -> tuple[bool, str]:
    return True, ""  # why: D1213-3c44; present on both sides is enough, added and removed files are still named


def by_zip(pair: Pair, kind: Kind) -> tuple[bool, str]:
    if pair.same_bytes():
        return True, ""
    content = pair.a.content.get(pair.pa)
    same = content is not None and content == pair.b.content.get(pair.path)
    return same, "same content (zip timestamps differ)" if same else ""


def load_module(rel: str) -> Any:
    hartlib.root.use(str(Path(rel).parent))
    return importlib.import_module(Path(rel).stem)


def by_structure(pair: Pair, kind: Kind) -> tuple[bool, str]:
    # why: R63 (D1212-2a35): main([old, new]) exits 0 on the same structure; outside the panel the file must match
    if pair.same_bytes():
        return True, ""
    if (both := pair.both()) is None:
        return False, "no files to read"
    out = io.StringIO()
    try:
        mod = load_module(kind.module)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = mod.main([str(p) for p in both])
        rest = [_outside_panel(mod, p) for p in both] if code == 0 else []
    except (ImportError, OSError, ValueError, AttributeError, ET.ParseError, SystemExit) as err:  # why: fails closed
        return False, f"cannot compare the structure: {err}"
    if code != 0:
        return False, " ".join(out.getvalue().split())[:300]
    if rest[0] != rest[1]:
        return False, "the same panel structure, but the file differs outside the panel"
    return True, "same panel structure (R63), the drawing moved"


def _outside_panel(mod: Any, path: Path) -> bytes:
    root = mod.tables.loads(path.read_bytes()).root
    panel = mod.tables.layout_editor(root, mod.PANEL)
    for parent in root.iter():
        if panel is not None and panel in list(parent):
            parent.remove(panel)
            break
    return ET.tostring(root)


COMPARATORS: dict[str, Comparator] = {
    "bytes": by_bytes,
    "names": by_names,
    "zip": by_zip,
    "structure": by_structure,
    "source": lambda p, k: (by_zip if p.path.endswith(OFFICE) else by_bytes)(p, k),  # why: differs only with its source
    "fingerprint": gf.by_fingerprint,  # why: D1222-9106; follows its inputs, not its bytes
    "source-names": by_names,  # why: the same source rule for added and removed files, but the bytes are not compared
}
SOURCE_KINDS = ("source", "source-names")


@functools.cache
def default_contract() -> Contract:
    return read_contract(ROOT / GOLDEN_TOML)


def compare(
    a: Path, b: Path, notes: list[str] | None = None, contract: Contract | None = None, renames: Any = None
) -> list[str]:
    # why: G0d (D1213-81b2): renames, a golden_renames.Renames, pairs moved outputs and maps old paths in text to new
    contract = contract or default_contract()
    sa, da = load_side(a)
    sb, db = load_side(b)
    moved = renames.pairs(sa.files, sb.files) if renames else {}
    lines = _only_on_one_side("removed", sa.files.keys() - sb.files.keys() - moved.keys(), contract, renames, notes)
    lines += _only_on_one_side(
        "added", sb.files.keys() - sa.files.keys() - set(moved.values()), contract, renames, notes
    )
    for p in sorted(sa.files.keys() & sb.files.keys() | moved.keys()):
        q = moved.get(p, p)
        kind = contract.kind_of(q)
        pair = Pair(q, sa, sb, da, db, p, renames)
        same, note = COMPARATORS[kind.name](pair, kind)
        if not same and (why := _sourced(kind, renames, q)):
            same, note = True, why  # why: not behind `if renames`: an admin-only PR has no moves or counts
        if renames:
            same, note = renames.recheck(pair, kind.name, same, note)
        if same and note and notes is not None:
            notes.append(f"{note} {q} ({kind.name})")
        if not same:
            lines.append(f"changed {q} ({kind.name})" + (f": {note}" if note else ""))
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


def _only_on_one_side(
    how: str, paths: Iterable[str], contract: Contract, renames: Any, notes: list[str] | None
) -> list[str]:
    lines = []
    for p in sorted(paths):
        if why := _sourced(contract.kind_of(p), renames, p):
            if notes is not None:
                notes.append(f"{why} {how} {p} (source)")
        else:
            lines.append(f"{how} {p}")
    return lines


def _sourced(kind: Kind, renames: Any, path: str) -> str:
    # why: a source kind differs only when the PR's diff (golden_counts.Explain.changed) touches its source globs, any
    # why: site/X when it touches www/X (not with * or ?: glob_regex wildcards); no diff (CLI, bare Renames): bytes
    www = ("www/" + path.removeprefix("site/"),) if path.startswith("site/") and not {"*", "?"} & set(path) else ()
    hit = renames.sourced(kind.source * (kind.name in SOURCE_KINDS) + www) if hasattr(renames, "sourced") else ""
    return f"the PR changes {hit}:" if hit else ""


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
    cmp_ = sub.add_parser(
        "compare", help=f"compare two snapshots by each file's kind ({GOLDEN_TOML}); exit 1 naming each difference"
    )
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
        start = time.monotonic()
        build = contract_build(default_contract(), args.package)
        shot = snapshot(ROOT, args.dir.resolve(), args.rev, build, keep_copy=args.keep)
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
