#!/usr/bin/env hart-python

from __future__ import annotations

import fnmatch
import posixpath
import re
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.files import GitError, tracked_files  # noqa: E402

hartlib.root.use("factory/audit")
from verdict import fail, verdict  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HARTLIB_DIR = "tools/hartlib"
SCAN_GLOBS = (
    "**/pyproject.toml",
    "**/requirements*.txt",
    "**/setup.cfg",
    "**/setup.py",
    "**/uv.toml",
    "**/uv.lock",
    "**/*.pth",
)
TOML_FILES = ("pyproject.toml", "uv.toml", "uv.lock")
NAMES = re.compile(r"hartlib", re.I)
REQ_NAME = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
COMMENT = re.compile(r"(?:^|\s)#")
EDITABLE = re.compile(r"^\s*(?:-e|--editable)(?:\s+|=)")
PATH_STARTS = (".", "/", "file:")
REQ_LISTS = (
    ("project", "dependencies"),
    ("build-system", "requires"),
    ("tool", "uv", "dev-dependencies"),
    ("tool", "uv", "constraint-dependencies"),
    ("tool", "uv", "override-dependencies"),
)
REQ_TABLES = (("project", "optional-dependencies"), ("dependency-groups",), ("tool", "pdm", "dev-dependencies"))
POETRY_TABLES = (("tool", "poetry", "dependencies"), ("tool", "poetry", "dev-dependencies"))
FIX = (
    "hartlib is never installed in a virtual environment (wiki/rulings.toml R60, ADR-044 amendment of 2026-12-09): "
    "remove it. Scripts load it with the bootstrap lines in tools/hartlib/README.md; a venv holds third-party "
    "packages only"
)
TOP = PurePosixPath(".")


def _is_hartlib_name(name: str) -> bool:
    return re.sub(r"[-_.]+", "-", name.strip()).lower() == "hartlib"


def points_at_hartlib(value: str, base: PurePosixPath = TOP) -> bool:
    path = value.strip().replace("\\", "/")
    if HARTLIB_DIR in path:
        return True
    path = re.sub(r"^file:(//)?", "", path)
    resolved = posixpath.normpath(posixpath.join(base.as_posix(), path))
    return resolved == HARTLIB_DIR or resolved.startswith(HARTLIB_DIR + "/")


def names_hartlib(requirement: str, base: PurePosixPath = TOP) -> bool:
    requirement = EDITABLE.sub("", requirement)
    match = REQ_NAME.match(requirement)
    if match is not None and _is_hartlib_name(match.group(1)):
        return True
    target = requirement.split("@", 1)[1] if "@" in requirement else requirement
    target = target.split(";", 1)[0].strip()
    return HARTLIB_DIR in target or (target.startswith(PATH_STARTS) and points_at_hartlib(target, base))


def _dig(data: object, keys: tuple[str, ...]) -> object:
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _spec_paths(value: object) -> Iterator[str]:
    for entry in [value] if isinstance(value, dict) else value if isinstance(value, list) else ():
        if isinstance(entry, dict):
            yield from (str(v) for v in entry.values())


def _glob_takes_in_hartlib(pattern: str, base: PurePosixPath) -> bool:
    return fnmatch.fnmatchcase(HARTLIB_DIR, posixpath.normpath(posixpath.join(base.as_posix(), pattern)))


def _named_specs(table: object, where: str, base: PurePosixPath) -> list[str]:
    if not isinstance(table, dict):
        return []
    return [
        f"{where}: {name}"
        for name, spec in table.items()
        if _is_hartlib_name(name) or any(points_at_hartlib(s, base) for s in _spec_paths(spec))
    ]


def toml_problems(data: dict, rel: str) -> list[str]:
    if PurePosixPath(rel).name == "uv.toml":
        data = {"tool": {"uv": data}}
    base = PurePosixPath(rel).parent
    found = []
    for keys in REQ_LISTS:
        found += [f"{'.'.join(keys)}: {s}" for s in _strings(_dig(data, keys)) if names_hartlib(s, base)]
    for table_keys in REQ_TABLES:
        table = _dig(data, table_keys)
        for group, value in table.items() if isinstance(table, dict) else ():
            found += [f"{'.'.join(table_keys)}.{group}: {s}" for s in _strings(value) if names_hartlib(s, base)]
    found += _named_specs(_dig(data, ("tool", "uv", "sources")), "tool.uv.sources", base)
    for keys in POETRY_TABLES:
        found += _named_specs(_dig(data, keys), ".".join(keys), base)
    groups = _dig(data, ("tool", "poetry", "group"))
    for group, value in groups.items() if isinstance(groups, dict) else ():
        found += _named_specs(_dig(value, ("dependencies",)), f"tool.poetry.group.{group}.dependencies", base)
    workspace = _dig(data, ("tool", "uv", "workspace"))
    if isinstance(workspace, dict):
        excluded = any(_glob_takes_in_hartlib(e, base) for e in _strings(workspace.get("exclude")))
        members = [m for m in _strings(workspace.get("members")) if _glob_takes_in_hartlib(m, base)]
        found += [] if excluded else [f"tool.uv.workspace.members: {m}" for m in members]
    return found


def lock_problems(data: dict) -> list[str]:
    packages = data.get("package", [])
    return [f"package {p.get('name')}" for p in packages if isinstance(p, dict) and names_hartlib(str(p.get("name")))]


def text_problems(text: str) -> list[str]:
    lines = (COMMENT.split(line, maxsplit=1)[0].strip() for line in text.splitlines())
    return [code for code in lines if code and NAMES.search(code)]


def problems(rel: str, text: str) -> list[str]:
    name = PurePosixPath(rel).name
    if name not in TOML_FILES:
        return text_problems(text)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        return [f"does not parse as TOML ({err})"]
    return lock_problems(data) if name == "uv.lock" else toml_problems(data, rel)


def main(root: Path = ROOT) -> int:
    try:
        files = tracked_files(root, *(f":(glob){g}" for g in SCAN_GLOBS))
    except GitError as err:
        return fail(f"FAIL: {err}", 1, stdout=True)
    failures = []
    for rel in files:
        try:
            text = (root / rel).read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError) as err:
            failures.append(f"{rel}: cannot be read ({err})")
            continue
        failures += [f"{rel}: {p}" for p in problems(rel, text)]
    ok = f"OK: none of {len(files)} tracked packaging file(s) installs hartlib"
    head = "FAIL: a tracked packaging file installs hartlib into a virtual environment:"
    return verdict(failures, ok, head=head, prefix="  ", hint=FIX)


if __name__ == "__main__":
    sys.exit(main())
