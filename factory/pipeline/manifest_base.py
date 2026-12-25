"""manifest_base.py

What both step manifests (factory/pipeline/checks.toml and panels.toml) are read and checked with: ManifestError, the
Edge every input and output becomes, the Repo of tracked files the paths are checked against, the glob and path
rules, and reading a manifest file's [[step]] tables. factory/pipeline/manifest.py is the entry point and
re-exports every name here; load it, not this module (its docstring says what the loader checks).
"""

from __future__ import annotations

import functools
import importlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "factory" / "pipeline" / "checks.toml"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
PROGRAM_RE = re.compile(r"[a-z0-9][a-z0-9_.-]*")
# The paths a manifest may name that git does not track: files the site build and the website deploy write
LOCAL = (
    ".deploy-manifest.json",
    "www/data/layout-index-cats.json",
    "www/data/layout-index.json",
    "www/data/tables-browser.json",
    "www/data/wiring-inventory.json",
)


class ManifestError(Exception):
    """A manifest, or the git it is checked against, that cannot be used; the message says where."""


@dataclass(frozen=True)
class Edge:
    path: str
    label: str = ""
    side: str = ""


@dataclass(frozen=True)
class Repo:
    """What a manifest is checked against: the tracked files and folders, and the untracked paths it may name (LOCAL)."""

    files: frozenset[str]
    folders: frozenset[str]
    local: frozenset[str]

    @functools.cached_property
    def _sorted(self) -> tuple[str, ...]:
        return tuple(sorted(self.files | self.folders))

    def matches(self, pattern: str) -> bool:
        """Whether a path or glob names a tracked file or folder, or is one of the untracked paths in `local`."""
        if pattern in self.local:
            return True
        if not is_glob(pattern):
            return pattern in self.files or pattern in self.folders
        rx = glob_regex(pattern)
        return any(rx.fullmatch(p) for p in self._sorted)

    def matches_file(self, pattern: str) -> bool:
        """Whether a glob matches a tracked file (not only a folder)."""
        rx = glob_regex(pattern)
        return any(rx.fullmatch(p) for p in self.files)


def repo_from(tracked: frozenset[str] | set[str], graph: dict | None = None, local: tuple[str, ...] = LOCAL) -> Repo:
    """A Repo from tracked file paths (folders are derived) and the untracked paths a manifest may name. `graph` is
    not read: map_lane.py, beside this file, passes the map's data until plan D's lane D2 deletes it."""
    files = frozenset(tracked)
    folders = frozenset(p.rsplit("/", k)[0] for p in files for k in range(1, p.count("/") + 1))
    overlap = files & folders
    if overlap:
        raise ManifestError(f"git lists {sorted(overlap)[0]} as a file and as a folder")
    return Repo(files, folders, frozenset(local))


def tracked_files() -> frozenset[str]:
    """This checkout's tracked files (git ls-files) that are on disk; ManifestError when git fails or lists none."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, timeout=60, check=False
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise ManifestError(f"git ls-files could not run in {ROOT}: {err}") from err
    if out.returncode != 0:
        raise ManifestError(f"git ls-files failed in {ROOT}: {out.stderr.strip() or f'exit {out.returncode}'}")
    # a tracked file deleted from the checkout but not yet from the index is gone for the runner: not counted
    tracked = frozenset(p for p in out.stdout.split("\0") if p and (ROOT / p).exists())
    if not tracked:
        raise ManifestError(f"git ls-files lists no file in {ROOT}")
    return tracked


def repo() -> Repo:
    """This checkout: its tracked files (tracked_files) and LOCAL."""
    return repo_from(tracked_files())


@functools.cache
def glob_regex(pattern: str) -> re.Pattern[str]:
    """A glob as a regex over repo paths: ** crosses folders, * and ? stay within one; anything else is literal."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:[^/]+/)*", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out)


def path_problem(path: object) -> str | None:
    """Why `path` is not a plain repo path (from the root, POSIX, no ./ or ../, no trailing /), or None."""
    if not isinstance(path, str) or not path:
        return f"{path!r} is not a path"
    if path.startswith("/") or "\\" in path:
        return f"{path} is not a path from the repo root"
    if any(part in ("", ".", "..") for part in path.split("/")):
        return f"{path} has an empty, ./ or ../ segment (write it from the repo root)"
    if path != path.strip():
        return f"{path!r} has spaces at its ends"
    return None


def _shown(path: Path) -> str:
    """`path` from the repo root when it is inside it, else as given."""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def read(path: Path = MANIFEST) -> tuple[dict, str]:
    """The manifest file as TOML, unchecked, and its name for messages; ManifestError when it cannot be read."""
    shown = _shown(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as err:
        raise ManifestError(f"{shown}: cannot read it: {err.strerror or err}") from err
    except UnicodeDecodeError as err:
        raise ManifestError(f"{shown}: not UTF-8 text: {err}") from err
    for name in ("tomllib", "tomli"):
        try:
            toml = importlib.import_module(name)
            break
        except ImportError:
            continue
    else:
        raise ManifestError(f"{shown}: reading it needs Python 3.11 or later (tomllib), or tomli")
    try:
        return toml.loads(text), shown
    except toml.TOMLDecodeError as err:
        raise ManifestError(f"{shown}: not valid TOML: {err}") from err


def _entries(data: dict, shown: str) -> list[dict]:
    """The [[step]] tables of a manifest read as TOML, unchecked beyond that; ManifestError when there are none."""
    other = sorted(set(data) - {"step"})
    if other:
        raise ManifestError(f"{shown}: only [[step]] tables belong here, not {', '.join(other)}")
    raw = data.get("step")
    if raw is None or raw == []:
        raise ManifestError(f"{shown}: no [[step]] in it; a manifest with no steps would run nothing")
    if not isinstance(raw, list) or not all(isinstance(s, dict) for s in raw):
        raise ManifestError(f"{shown}: step must be [[step]] tables")
    return raw


def is_glob(pattern: str) -> bool:
    return any(c in pattern for c in "*?")


def _path_list_problems(paths: list, where: Repo) -> list[str]:
    out = []
    for p in paths:
        why = path_problem(p)
        if why:
            out.append(why)
        elif not where.matches(p):
            out.append(f"{p} names no tracked file or folder and is not in LOCAL (factory/pipeline/manifest_base.py)")
    dup = sorted({p for p in paths if isinstance(p, str) and paths.count(p) > 1})
    if dup:
        out.append(f"{', '.join(dup)} listed twice")
    return out


def field_problems(entry: dict, fields: dict[str, tuple[type, bool]]) -> list[str]:
    out = [f"{key}: not a field (fields: {', '.join(fields)})" for key in sorted(set(entry) - set(fields))]
    for key, (kind, required) in fields.items():
        if key not in entry:
            if required:
                out.append(f"{key}: missing")
        elif not isinstance(entry[key], kind) or (kind is str and not entry[key].strip()):
            out.append(
                f"{key}: must be {'true or false' if kind is bool else 'a ' + kind.__name__}"
                f"{'' if kind is not str else ' with text'}, not {entry[key]!r}"
            )
    return out


def _edges(items: list) -> tuple[Edge, ...]:
    return tuple(
        Edge(i, "", "") if isinstance(i, str) else Edge(i["path"], i.get("label", ""), i.get("side", "")) for i in items
    )
