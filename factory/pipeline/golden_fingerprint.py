#!/usr/bin/env hart-python
"""Fingerprint kind for the golden check: lane golden-fix of wiki/projects/timings.md (D1222-9106)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import manifest_base

Rules = tuple[tuple[str, tuple[str, ...]], ...]  # why: (entry name glob, the globs of the files it follows), in order
Sourced = Callable[[tuple[str, ...]], str]  # why: golden_counts.Explain.sourced: the first diff path a glob matches
FOLLOWED = ("inputs", "sheets")


def rules(kind: dict[str, Any], where: str, error: type[Exception]) -> Rules:
    # why: golden.toml's [kind.follow]: { "<entry glob>" = ["<file glob>", ...] }; {key} in a file glob is the entry
    follow = kind.get("follow", {})
    if not isinstance(follow, dict) or not all(
        isinstance(v, list) and v and all(isinstance(g, str) and g for g in v) for v in follow.values()
    ):
        raise error(f"{where}: follow maps entry names to lists of file globs")
    if (kind.get("name") == "fingerprint") != bool(follow):
        raise error(f"{where}: a fingerprint kind, and only it, names its follow globs")
    return tuple((str(k), tuple(v)) for k, v in follow.items())


def followed_by(follow: Rules, key: str) -> tuple[str, ...]:
    # why: the first entry glob that matches wins; a key no rule names follows nothing, so it may not differ
    hit = next((globs for pat, globs in follow if manifest_base.glob_regex(pat).fullmatch(key)), ())
    return tuple(g.replace("{key}", key) for g in hit)


def sheet_sha(path: Path) -> str:
    # why: publish_draft._sha: CRLF read as LF, so a checkout on Windows hashes the same
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _load(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(isinstance(data.get(k, {}), dict) for k in FOLLOWED):
        raise ValueError("not a fingerprint object with inputs and sheets tables")
    return data


def _differ(a: dict[str, Any], b: dict[str, Any], table: str) -> list[str]:
    old, new = a.get(table, {}), b.get(table, {})
    return [k for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)]


def _input(key: str, follow: Rules, sourced: Sourced | None, kept: bool) -> tuple[str, str]:
    # why: (why it may differ, why not): it differs only with a diff path its follow globs match, or with kept sheets
    globs = followed_by(follow, key)
    hit = (sourced(globs) or ("no sheet changed" if globs and kept else "")) if sourced else ""
    return (f"{key} ({hit})", "") if hit else ("", f"inputs entry {key} differs and the PR changes no file it follows")


def _sheet(key: str, value: Any, folder: Path) -> tuple[str, str]:
    # why: (why it may differ, why not): a sheets entry differs only to the head's own sheet (None: the sheet is gone)
    sheet = folder / key
    if folder.resolve() not in sheet.resolve().parents:
        return "", f"sheets entry {key} leaves the fingerprint's folder"
    try:
        now = sheet_sha(sheet) if sheet.is_file() else None
    except OSError as err:
        return "", f"cannot read sheet {key}: {err}"
    return (f"{key} (the head's sheet)", "") if now == value else ("", f"sheets entry {key} differs from the head's")


def _sheets_kept(a: dict[str, Any], b: dict[str, Any], folders: tuple[Path, Path]) -> bool:
    sheets = b.get("sheets", {})
    same = bool(sheets) and a.get("sheets") == sheets
    return same and all(_sheet(k, v, folder)[0] for k, v in sheets.items() for folder in folders)


def compare(old: Path, new: Path, follow: Rules, sourced: Sourced | None) -> tuple[bool, str]:
    # why: (same, note) for two fingerprint files, each in its side's copy of the folder that holds the sheets
    folder = new.parent
    try:
        a, b = _load(old), _load(new)
    except (OSError, ValueError) as err:
        return False, f"cannot read the fingerprint: {err}"
    # why: version and _note are publish_draft.py's own text, so they follow the script entry's globs
    other = sorted(k for k in a.keys() | b.keys() if k not in FOLLOWED and a.get(k) != b.get(k))
    script = sourced(followed_by(follow, "script")) if other and sourced else ""
    if other and not script:
        return False, f"{', '.join(other)} differ and the PR changes no file the script entry follows"
    found = [(f"{', '.join(other)} ({script})", "")] if other else []
    kept = _sheets_kept(a, b, (old.parent, folder))
    found += [_input(k, follow, sourced, kept) for k in _differ(a, b, "inputs")]
    found += [_sheet(k, b.get("sheets", {}).get(k), folder) for k in _differ(a, b, "sheets")]
    if fail := next((no for _, no in found if no), ""):
        return False, fail
    return True, f"the fingerprint follows its inputs: {', '.join(ok for ok, _ in found)}:"


def by_fingerprint(pair: Any, kind: Any) -> tuple[bool, str]:
    # why: snapshot_outputs' comparator (a Pair and a Kind); the file's folder in the head holds the sheets it names
    if pair.same_bytes():
        return True, ""
    if (both := pair.both()) is None:
        return False, "no files to read"
    return compare(*both, kind.follow, getattr(pair.explain, "sourced", None))
