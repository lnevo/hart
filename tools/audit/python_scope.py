from __future__ import annotations

import configparser
import importlib
import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from hartlib.core import files

RUFF_CONFIG = "ruff.toml"
MYPY_CONFIG = "mypy.ini"
JYTHON_IMPORT = re.compile(r"^\s*(?:import|from)\s+(?:jmri|java|javax)\b", re.M)


class ScopeError(Exception):
    pass


def under(path: str, prefixes: Iterable[str]) -> bool:
    """True when path is one of prefixes or inside one of them."""
    parts = PurePosixPath(path).parts
    return any(parts[: len(PurePosixPath(p).parts)] == PurePosixPath(p).parts for p in prefixes)


def is_jython(text: str) -> bool:
    """True for source that imports jmri, java or javax: it runs inside JMRI."""
    return bool(JYTHON_IMPORT.search(text))


def load_toml(path: Path) -> dict[str, Any]:
    for name in ("tomllib", "tomli"):
        try:
            toml = importlib.import_module(name)
            break
        except ImportError:
            continue
    else:
        raise ScopeError(f"reading {path.name} needs Python 3.11 or later (tomllib), or tomli")
    try:
        data: dict[str, Any] = toml.loads(path.read_text(encoding="utf-8"))
    except (OSError, toml.TOMLDecodeError) as err:
        raise ScopeError(f"cannot read {path}: {err}") from err
    return data


def ruff_skips(root: Path) -> tuple[list[str], list[str]]:
    """ruff.toml's extend-exclude entries and the files its per-file-ignores give F821 (the Jython scripts)."""
    data = load_toml(root / RUFF_CONFIG)
    excludes = data.get("extend-exclude", [])
    ignores = data.get("lint", {}).get("per-file-ignores", {})
    if not isinstance(excludes, list) or not isinstance(ignores, dict):
        raise ScopeError(f"{root / RUFF_CONFIG}: extend-exclude must be a list, per-file-ignores a table")
    return [str(e).rstrip("/") for e in excludes], [str(k) for k, v in ignores.items() if "F821" in v]


def read_mypy_config(root: Path) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser()
    try:
        with open(root / MYPY_CONFIG, encoding="utf-8") as fh:
            cfg.read_file(fh)
    except (OSError, configparser.Error) as err:
        raise ScopeError(f"cannot read {root / MYPY_CONFIG}: {err}") from err
    if not cfg.has_section("mypy"):
        raise ScopeError(f"{root / MYPY_CONFIG} has no [mypy] section")
    return cfg


def mypy_exclude(root: Path) -> re.Pattern[str] | None:
    """mypy.ini's [mypy] exclude pattern, compiled; None when it sets none."""
    text = read_mypy_config(root).get("mypy", "exclude", fallback="").strip()
    try:
        return re.compile(text) if text else None
    except re.error as err:
        raise ScopeError(f"{root / MYPY_CONFIG}: exclude is not a regular expression: {err}") from err


def cpython_files(root: Path, names: Iterable[str] | None = None) -> list[str]:
    excludes, jython = ruff_skips(root)
    pattern = mypy_exclude(root)
    out = []
    for rel in files.tracked_files(root, "*.py", submodules=False) if names is None else names:
        if under(rel, excludes) or rel in jython or (pattern and pattern.search(rel)):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError as err:
            raise ScopeError(f"cannot read {root / rel}: {err}") from err
        if not is_jython(text):
            out.append(rel)
    return out
