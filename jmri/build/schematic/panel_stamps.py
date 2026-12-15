#!/usr/bin/env hart-python

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from importlib.abc import Loader
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
STORE = ROOT / ".cache" / "panel-stamps"
PLUGIN_MARK = "plugins/schematic-maps/bin/schematic"
CODE_LIST = Path(__file__).with_name("panel_code.csv")
USAGE = (
    "usage: panel_stamps.py snapshot FILE | record NAME --trace LOG [--snapshot FILE] [CMD ...] | why NAME [CMD ...]"
    " | unstampable | forget NAME"
)


def _module_at(name: str, path: Path) -> tuple[ModuleType, Loader]:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path} as {name}")
    return importlib.util.module_from_spec(spec), spec.loader


def _load_traced() -> ModuleType:
    if "_hart_traced" in sys.modules:
        return sys.modules["_hart_traced"]
    mod, loader = _module_at("_hart_traced", ROOT / "factory" / "audit" / "traced.py")
    sys.modules["_hart_traced"] = mod
    loader.exec_module(mod)
    return mod


traced = _load_traced()


def _code_patterns() -> tuple[str, ...]:
    rows = CODE_LIST.read_text(encoding="utf-8").splitlines()[1:]
    return (*(r.strip() for r in rows if r.strip()), *traced.HOOK_FILES)


CODE = _code_patterns()


@dataclass(frozen=True)
class Step:
    outputs: tuple[str, ...]
    publishes: bool = False
    programs: dict[str, tuple[str, ...]] = field(default_factory=dict)


def _load_manifest() -> ModuleType:
    if "pipeline_manifest" not in sys.modules:
        mod, loader = _module_at("pipeline_manifest", ROOT / "factory" / "pipeline" / "manifest.py")
        sys.modules["pipeline_manifest"] = mod
        try:
            loader.exec_module(mod)
        except BaseException:
            del sys.modules["pipeline_manifest"]
            raise
    return sys.modules["pipeline_manifest"]


class StepsError(Exception):
    pass


_STEPS: dict[str, Step] | None = None


def steps() -> dict[str, Step]:
    global _STEPS
    if _STEPS is None:
        manifest = _load_manifest()
        try:
            listed = manifest.panel_steps()
        except manifest.ManifestError as err:
            raise StepsError(str(err)) from err
        found = {
            s.name: Step(tuple(o.path for o in s.outputs), s.publishes, {p: tuple(g) for p, g in s.programs})
            for s in listed
            if s.mode == "step"
        }
        if not found:
            raise StepsError(f"{manifest.PANELS} lists no step")
        _STEPS = found
    return _STEPS


def __getattr__(name: str) -> dict[str, Step]:
    if name == "STEPS":
        return steps()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


SKIP_PARTS = {"__pycache__", ".DS_Store"}


def expand(patterns: Iterable[str], root: Path = ROOT) -> list[Path]:
    found: set[Path] = set()
    for pat in patterns:
        for p in root.glob(pat):
            if p.is_file() and not SKIP_PARTS & set(p.relative_to(root).parts):
                found.add(p)
    return sorted(found)


def _glob_match(rel: str, pat: str) -> bool:
    out, i = "", 0
    while i < len(pat):
        if pat.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pat.startswith("**", i):
            out += ".*"
            i += 2
        elif pat[i] == "*":
            out += "[^/]*"
            i += 1
        elif pat[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pat[i])
            i += 1
    return re.fullmatch(out, rel) is not None


def _git(*args: str, cwd: Path) -> str:
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "git-unavailable"
    return r.stdout.strip() if r.returncode == 0 else f"git-failed:{r.returncode}"


def _tree_state(folder: Path) -> str:
    diff = subprocess.run(["git", "diff", "HEAD"], cwd=folder, capture_output=True, timeout=60)
    return "|".join(
        (
            _git("rev-parse", "HEAD", cwd=folder),
            _git("status", "--porcelain", cwd=folder),
            hashlib.sha256(diff.stdout).hexdigest(),
        )
    )


def plugin_submodule(root: Path = ROOT) -> tuple[str, str] | None:
    for line in _git("ls-tree", "-r", "HEAD", cwd=root).splitlines():
        meta, _, path = line.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[0] == "160000" and (root / path / PLUGIN_MARK).is_file():
            return path, parts[2]
    return None


def plugin_state(root: Path = ROOT) -> str:
    trial = os.environ.get("SCHEMATIC_PLUGIN", "")
    pin = plugin_submodule(root)
    plugin = Path(trial) if trial else root / pin[0] if pin else None
    if plugin is None or not plugin.is_dir():
        return f"{trial}|no-plugin"
    return f"{trial}|{_tree_state(plugin)}"


def unstampable(root: Path = ROOT) -> str | None:
    if os.environ.get("HART_TABLES"):
        return f"HART_TABLES is set ({os.environ['HART_TABLES']}): the steps run on another tables file"
    if os.environ.get("SCHEMATIC_PLUGIN"):
        plugin = Path(os.environ["SCHEMATIC_PLUGIN"])
        return None if plugin.is_dir() else f"SCHEMATIC_PLUGIN={plugin} is not a folder"
    pin = plugin_submodule(root)
    if pin is None:
        return "the schematic-maps plugin submodule is not checked out"
    pinned = pin[1]
    have = _git("rev-parse", "HEAD", cwd=root / pin[0])
    if pinned != have:
        return f"the schematic-maps plugin is at {have[:8]}, not its pinned commit {pinned[:8]}"
    return None


class Job(NamedTuple):
    label: str
    cmd: Sequence[str]
    patterns: Sequence[str]
    publishes: bool = False
    extra: str = ""


class Place(NamedTuple):
    root: Path = ROOT
    store: Path = STORE


def digest(job: Job, root: Path = ROOT) -> str:
    label, cmd, patterns, publishes, extra = job
    h = hashlib.sha256()

    def put(tag: str, text: str) -> None:
        h.update(f"{tag}\0{text}\0".encode())

    put("step", label)
    put("cmd", " ".join(cmd))
    put("python", f"{sys.version_info[:3]} {os.path.realpath(sys.executable)} {os.environ.get('PYTHONPATH', '')}")
    put("schematic-required", os.environ.get("SCHEMATIC_REQUIRED", ""))
    put("plugin", plugin_state(root))
    if extra:
        put("extra", extra)
    if publishes:
        put("merge-base", _git("merge-base", "HEAD", "origin/main", cwd=root))
    for p in expand(patterns, root):
        put(p.relative_to(root).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest())
    return h.hexdigest()


def allowed(name: str, programs: list[str]) -> tuple[list[str], list[str]]:
    rules = steps()[name].programs
    ok = [p for p in programs if any(k.lower() in p.lower() for k in rules)]
    return ok, [p for p in programs if p not in ok]


def key(name: str, cmd: Sequence[str], root: Path, programs: list[str], gits: list[list[str]]) -> str:
    step = steps()[name]
    extra_pats = [
        pat for k, pats in step.programs.items() if any(k.lower() in p.lower() for p in programs) for pat in pats
    ]
    extra = f"programs={','.join(programs)}\ngit={','.join(traced.git_replay(gits, str(root)))}"
    return digest(Job(name, cmd, (*step.outputs, *CODE, *extra_pats), step.publishes, extra), root)


def _file(name: str, store: Path) -> Path:
    return store / f"{name}.json"


def why_not_current(name: str, cmd: Sequence[str] = (), root: Path = ROOT, store: Path = STORE) -> str | None:
    reason = unstampable(root)
    if reason:
        return reason
    stamp = traced.load(_file(name, store))
    if not stamp:
        return "no stamp"
    return traced.mismatch(stamp, key(name, cmd, root, stamp.get("programs", []), stamp.get("git", [])), str(root))


def is_current(name: str, cmd: Sequence[str] = (), root: Path = ROOT, store: Path = STORE) -> bool:
    return why_not_current(name, cmd, root, store) is None


def snapshot(root: Path = ROOT) -> str:
    return traced.snapshot(root, plugin_state(root))


def record(
    name: str,
    trace_log: str | os.PathLike[str],
    cmd: Sequence[str] = (),
    place: Place = Place(),
    before: str | None = None,
) -> str | None:
    root, store = place
    reason = unstampable(root)
    if reason is None and before is not None and before != snapshot(root):
        reason = "HEAD, origin/main or the plugin changed while the step ran"
    if reason is None:
        t = traced.parse(trace_log)
        reason = traced.problem(t)
        if reason is None:
            from_main = _main_checkout(root)
            programs, gits = traced.untraced(t, str(root), (from_main,) if from_main else ())
            ok, bad = allowed(name, programs)
            if bad:
                reason = f"ran {', '.join(bad)}, which the trace cannot see and STEPS does not declare"
            else:
                rs = traced.read_set(t, str(root))
                late = traced.changed_since(
                    t, rs, str(root), [p.relative_to(root).as_posix() for p in expand(CODE, root)]
                )
                if late:
                    reason = f"{late[0]} changed while the step ran"
                else:
                    k = key(name, cmd, root, ok, gits)
                    traced.save(_file(name, store), traced.make_stamp(k, t, str(root), programs=ok, git=gits))
                    return None
    forget(name, store)
    return reason


def _main_checkout(root: Path) -> str | None:
    common = _git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=root)
    if common.startswith("git-"):
        return None
    return str(Path(common).parent)


def forget(name: str, store: Path = STORE) -> None:
    _file(name, store).unlink(missing_ok=True)
    (store / f"{name}.sha256").unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["unstampable"]:
        reason = unstampable()
        if reason:
            print(reason)
        return 1 if reason else 0
    if len(argv) == 2 and argv[0] == "snapshot":
        Path(argv[1]).write_text(snapshot() + "\n")
        return 0
    if len(argv) < 2 or argv[0] not in ("record", "forget", "why"):
        print(USAGE, file=sys.stderr)
        return 2
    action, name, rest = argv[0], argv[1], argv[2:]
    if action == "forget":
        return _forget_cli(name)
    unknown = _unknown_step(name)
    if unknown is not None:
        return unknown
    if action == "why":
        print(why_not_current(name, rest) or "current")
        return 0
    if action == "record":
        return _record_cli(name, rest)
    forget(name)
    return 0


def _forget_cli(name: str) -> int:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        print(f"panel_stamps.py: {name!r} is not a step name", file=sys.stderr)
        return 2
    forget(name)
    return 0


def _unknown_step(name: str) -> int | None:
    try:
        known = steps()
    except StepsError as err:
        print(f"panel_stamps.py: {err}", file=sys.stderr)
        return 2
    if name not in known:
        print(f"panel_stamps.py: no step {name!r} (known: {', '.join(known)})", file=sys.stderr)
        return 2
    return None


def _record_cli(name: str, rest: list[str]) -> int:
    if rest[:1] != ["--trace"] or len(rest) < 2:
        print("panel_stamps.py record NAME --trace LOG [--snapshot FILE] [CMD ...]", file=sys.stderr)
        return 2
    log, rest = rest[1], rest[2:]
    before = None
    if rest[:1] == ["--snapshot"] and len(rest) >= 2:
        snap = Path(rest[1])
        before, rest = (snap.read_text().strip() if snap.is_file() else "missing"), rest[2:]
    reason = record(name, log, rest, before=before)
    if reason:
        print(f"   {name}: not stamped: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
