from __future__ import annotations

from collections.abc import Callable
from typing import Any

import hartlib.root

ROOT = hartlib.root.REPO_ROOT


def _taskbar_below_height(v: dict) -> str | None:
    return None if v["taskbar"] < v["size"][1] else f"taskbar {v['taskbar']} is not less than the height {v['size'][1]}"


def _no_window_keys(section: dict) -> str | None:
    own = sorted(k for k in ("le_window", "cats_window") if k in section)
    return f"{', '.join(own)} is set from host_screen (host_screen.apply), not by hand" if own else None


POINTS = ("top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right")


SET_BY_BUILD = ("class", "name", "x", "y", "panelwidth", "panelheight", "windowwidth", "windowheight")


def _anchor_rule(a: dict) -> str | None:
    if a["to"] != "origin" and "at" not in a:
        return f"a {a['to']} anchor needs at, one of {', '.join(POINTS)}"
    if (a["to"] == "block") != ("block" in a):
        return "a block anchor names its block, no other does"
    return None


def _member_rule(m: dict) -> str | None:
    if "right" in m:
        return (
            "right places a label by its right edge and measures its size: give no dx or size"
            if "dx" in m or "size" in m
            else None
        )
    return None if "size" in m else "needs size [w, h] (or right in place of dx and size)"


def _item_rule(it: dict) -> str | None:
    if ("members" in it) == ("xml" in it):
        return "give xml and size, or members"
    if "xml" in it and "size" not in it:
        return "an item with xml needs size [w, h]"
    return None


def _no_build_attributes(attrs: dict) -> str | None:
    own = sorted(set(attrs) & set(SET_BY_BUILD))
    return f"{', '.join(own)} are the build's to set" if own else None


def _site_path(rel: str) -> str | None:
    parts = rel.split("/")
    if rel.startswith("/") or rel.startswith("www/") or any(p in ("", ".", "..") for p in parts):
        return f"{rel!r} is not a path inside the site (relative to www/, no empty, . or .. part)"
    return None


def _repo_path(rel: str) -> str | None:
    parts = rel.split("/")
    if rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
        return f"{rel!r} is not a path from the repo root"
    return None


def _file_under(folder: str) -> Callable[[Any], str | None]:
    return lambda rel: None if (ROOT / folder / rel).is_file() else f"{rel} is not a file under {folder}/"


def _twice(values: list, what: str) -> str | None:
    seen, twice = set(), []
    for v in values:
        if v in seen:
            twice.append(v)
        seen.add(v)
    return f"{what} given twice: {', '.join(map(str, twice))}" if twice else None


def _gallery_albums(g: dict) -> str | None:
    counts = {a["id"]: 0 for a in g["albums"]}
    for it in g["items"]:
        if it["album"] not in counts:
            return f"item {it['id']!r} is in album {it['album']!r}, which albums does not list"
        counts[it["album"]] += 1
    wrong = [f"{a['id']} {a['count']} (has {counts[a['id']]})" for a in g["albums"] if a["count"] != counts[a["id"]]]
    return f"album count is not its items: {', '.join(wrong)}" if wrong else None
