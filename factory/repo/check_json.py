#!/usr/bin/env hart-python
"""Check the hand-kept JSON files that builds read against a schema each (ADR-039, decision 3; docs/data/sidecars.md).

A column sidecar describes a CSV; these files are nested JSON, so each has a schema here instead (SCHEMAS). A schema
states only what the readers depend on: the keys they need, the types they take and the values they allow. Each
reader still makes its own deeper checks (an XML snippet that parses, a track ID the name store has).

    jmri/layouts/hart/data/schematic/plan_overrides.json   hartlib.layout.layer_files, plan_bands.band_places, track_names,
                                                           build_layout_docs.py (staging scale_ratio)
    jmri/layouts/hart/data/schematic/preferences.json      hartlib.layout.layer_files, map_revision (revision, date),
                                                           host_screen.py, track_names.pref_section, build_staging_sets
    jmri/layouts/hart/data/schematic/panel_items.json      hartlib.layout.hand_lists.read_panel_items, panel_items.load
    www/scripts/published-files.json                       portal_common, make_share_cards, serve_portal,
                                                           prepare_github_pages, factory/audit/portal_inputs
    gallery.json, invites.json, share-cards.json, provenance.json, party_logo_map.json: the hand-kept site and logo maps

A schema node is a dict with a `type`:
  object  keys {name: node}; required (names); other (the node of every key not in keys, or None: none allowed);
          closed (no key outside keys, notes included); key (a node every key must pass); unique (for an array of
          objects: the field no two share). A key starting with _ is a note and goes unchecked unless keys names it
          or the object is closed.
  array   items (the node of each item); prefix (nodes of the first items, in order); min and max (its length).
  str     values (the allowed ones); pattern (a regex the whole value matches); file (yes: a file under the repo root).
  int, number (int or float, never bool), bool, any, const (`value`).
Any node may carry `check`, fn(value) -> a problem or None, for a rule between fields: with_rule(node, fn).

Each problem names the file and the key path (main_upper.host_screen.size[1]).

    python3 factory/repo/check_json.py              check every file in SCHEMAS (exit 1 on a problem)
    python3 factory/repo/check_json.py PATH ...     check only these files (each must be in SCHEMAS)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Literal, TypedDict, TypeVar, Union

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
from hartlib.layout import (  # noqa: E402  the layout files' paths are theirs (check_data_readers)
    hand_lists,
    layer_files,
)

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# A cross-field rule: the value (already shape-checked against its node, so of the node's type) -> a problem or None.
Rule = Callable[[Any], "str | None"]


# A schema node: a dict whose "type" says which other keys it holds (the module docstring lists them). Each type
# has its own TypedDict, and Schema is their union tagged by "type".
class _Node(TypedDict, total=False):
    check: Rule | None  # optional on every node type


class ObjectNode(_Node):
    type: Literal["object"]
    keys: dict[str, Schema]
    required: tuple[str, ...]
    other: Schema | None
    closed: bool
    key: Schema | None


class ArrayNode(_Node):
    type: Literal["array"]
    items: Schema
    prefix: list[Schema]
    min: int
    max: int | None
    unique: str | None


class StrNode(_Node):
    type: Literal["str"]
    values: tuple[str, ...] | None
    pattern: str | None
    file: bool
    nonempty: bool


class IntNode(_Node):
    type: Literal["int"]
    min: int | None
    max: int | None


class NumberNode(_Node):
    type: Literal["number"]
    above: float | None
    min: float | None


class BoolNode(_Node):
    type: Literal["bool"]


class AnyNode(_Node):
    type: Literal["any"]


class ConstNode(_Node):
    type: Literal["const"]
    value: object


Schema = Union[ObjectNode, ArrayNode, StrNode, IntNode, NumberNode, BoolNode, AnyNode, ConstNode]
N = TypeVar("N", ObjectNode, ArrayNode, StrNode, IntNode, NumberNode, BoolNode, AnyNode, ConstNode)


# ---------------------------------------------------------------- schema nodes


def obj(
    keys: dict[str, Schema] | None = None,
    required: Iterable[str] = (),
    other: Schema | None = None,
    closed: bool = False,
    key: Schema | None = None,
) -> ObjectNode:
    return {
        "type": "object",
        "keys": keys or {},
        "required": tuple(required),
        "other": other,
        "closed": closed,
        "key": key,
        "check": None,
    }


def arr(
    items: Schema | None = None,
    prefix: Iterable[Schema] = (),
    min: int = 0,
    max: int | None = None,  # noqa: A002
    unique: str | None = None,
) -> ArrayNode:
    return {
        "type": "array",
        "items": items or ANY,
        "prefix": list(prefix),
        "min": min,
        "max": max,
        "unique": unique,
        "check": None,
    }


def text(
    values: Iterable[str] | None = None,
    pattern: str | None = None,
    file: bool = False,
    nonempty: bool = False,
) -> StrNode:
    return {
        "type": "str",
        "values": tuple(values) if values else None,
        "pattern": pattern,
        "file": file,
        "nonempty": nonempty,
        "check": None,
    }


def whole(lo: int | None = None, hi: int | None = None) -> IntNode:
    return {"type": "int", "min": lo, "max": hi}


def number(above: float | None = None, lo: float | None = None) -> NumberNode:
    return {"type": "number", "above": above, "min": lo}


BOOL: BoolNode = {"type": "bool"}
ANY: AnyNode = {"type": "any"}


def const(value: object) -> ConstNode:
    return {"type": "const", "value": value}


def with_rule(node: N, rule: Rule) -> N:
    ruled = node.copy()
    ruled["check"] = rule
    return ruled


# ---------------------------------------------------------------- the checker


def _step(path: str, key: str | int) -> str:
    if isinstance(key, int):
        return f"{path}[{key}]"
    k = str(key)
    part = k if IDENT.fullmatch(k) else json.dumps(k)
    return f"{path}.{part}" if path and IDENT.fullmatch(k) else (f"{path}[{part}]" if path else part)


def _kind(v: object) -> str:
    return {dict: "an object", list: "an array", str: "text", bool: "true or false", type(None): "null"}.get(
        type(v), "a number" if isinstance(v, (int, float)) else type(v).__name__
    )


def _const(value: object, node: ConstNode, path: str, at: str, root: Path) -> list[str]:
    if value != node["value"] or type(value) is not type(node["value"]):
        return [f"{at}: must be {json.dumps(node['value'])}, not {json.dumps(value)}"]
    return []


def _bool(value: object, node: BoolNode, path: str, at: str, root: Path) -> list[str]:
    return [] if isinstance(value, bool) else [f"{at}: must be true or false, not {_kind(value)}"]


def _int(value: object, node: IntNode, path: str, at: str, root: Path) -> list[str]:
    if isinstance(value, bool) or not isinstance(value, int):
        return [f"{at}: must be a whole number, not {_kind(value)}"]
    lo, hi = node["min"], node["max"]
    if (lo is not None and value < lo) or (hi is not None and value > hi):
        return [
            f"{at}: {value} is not from {lo} to {hi}"
            if lo is not None and hi is not None
            else f"{at}: {value} is above {hi}"
            if hi is not None
            else f"{at}: {value} is below {lo}"
        ]
    return []


def _number(value: object, node: NumberNode, path: str, at: str, root: Path) -> list[str]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return [f"{at}: must be a number, not {_kind(value)}"]
    out = []
    if node["above"] is not None and not value > node["above"]:
        out.append(f"{at}: {value} is not above {node['above']}")
    if node["min"] is not None and value < node["min"]:
        out.append(f"{at}: {value} is below {node['min']}")
    return out


def _str(value: object, node: StrNode, path: str, at: str, root: Path) -> list[str]:
    if not isinstance(value, str):
        return [f"{at}: must be text, not {_kind(value)}"]
    out = []
    if node["nonempty"] and not value.strip():
        out.append(f"{at}: is empty")
    if node["values"] and value not in node["values"]:
        out.append(f"{at}: {value!r} is not one of {', '.join(node['values'])}")
    if node["pattern"] and not re.fullmatch(node["pattern"], value):
        out.append(f"{at}: {value!r} does not match {node['pattern']}")
    if node["file"] and not (root / value).is_file():
        out.append(f"{at}: {value} is not a file in the repo")
    return out


def _array(value: object, node: ArrayNode, path: str, at: str, root: Path) -> list[str]:
    if not isinstance(value, list):
        return [f"{at}: must be an array, not {_kind(value)}"]
    out = []
    if len(value) < node["min"] or (node["max"] is not None and len(value) > node["max"]):
        want = (
            f"{node['min']}"
            if node["max"] == node["min"]
            else f"{node['min']} to {node['max']}"
            if node["max"] is not None
            else f"at least {node['min']}"
        )
        out.append(f"{at}: has {len(value)} items, needs {want}")
    for i, item in enumerate(value):
        sub = node["prefix"][i] if i < len(node["prefix"]) else node["items"]
        out += problems(item, sub, _step(path, i), root)
    if node["unique"]:
        seen: set[str] = set()
        for i, item in enumerate(value):
            if isinstance(item, dict) and node["unique"] in item:
                v = json.dumps(item[node["unique"]])
                if v in seen:
                    out.append(f"{_step(path, i)}.{node['unique']}: {v} is given twice")
                seen.add(v)
    return out


def _object(value: object, node: ObjectNode, path: str, at: str, root: Path) -> list[str]:
    if not isinstance(value, dict):
        return [f"{at}: must be an object, not {_kind(value)}"]
    out = [f"{_step(path, name)}: is required" for name in node["required"] if name not in value]
    for k, v in value.items():
        if node["key"] is not None:
            out += [f"{_step(path, k)} (the key): {p.split(': ', 1)[1]}" for p in problems(k, node["key"], "x", root)]
        if k in node["keys"]:
            out += problems(v, node["keys"][k], _step(path, k), root)
        elif k.startswith("_") and not node["closed"]:
            continue
        elif node["other"] is not None and not node["closed"]:
            out += problems(v, node["other"], _step(path, k), root)
        else:
            allowed = ", ".join(node["keys"]) or "none"
            out.append(f"{_step(path, k)}: is not a key here (keys: {allowed})")
    return out


def _shape(value: object, node: Schema, path: str, at: str, root: Path) -> list[str]:
    """The shape problems of `value` against `node`: the check for the node's type (the tag narrows the node)."""
    if node["type"] == "any":
        return []
    if node["type"] == "const":
        return _const(value, node, path, at, root)
    if node["type"] == "bool":
        return _bool(value, node, path, at, root)
    if node["type"] == "int":
        return _int(value, node, path, at, root)
    if node["type"] == "number":
        return _number(value, node, path, at, root)
    if node["type"] == "str":
        return _str(value, node, path, at, root)
    if node["type"] == "array":
        return _array(value, node, path, at, root)
    if node["type"] == "object":
        return _object(value, node, path, at, root)
    # a node written by hand with a type none of the helpers above makes
    raise ValueError(f"schema node type {node['type']!r}")


def problems(value: object, node: Schema, path: str = "", root: Path = ROOT) -> list[str]:
    """Every problem of `value` against `node`, each "path: what is wrong" ("top level" for the root)."""
    at = path or "top level"
    out = _shape(value, node, path, at, root)
    # a cross-field rule runs only on a value whose own shape passed (it indexes its keys): fix shape errors first
    rule = node.get("check")
    if not out and rule:
        msg = rule(value)
        if msg:
            out.append(f"{at}: {msg}")
    return out


# ---------------------------------------------------------------- plan_overrides.json


def _relabel_map(edit: dict) -> str | None:
    if edit.get("op") == "relabel" and not isinstance(edit.get("map"), dict):
        return "a relabel edit needs a map, an object of plan label to switch label"
    return None


PLAN_EDIT = with_rule(
    obj({"op": text(nonempty=True), "map": obj(other=text())}, required=("op",), other=ANY), _relabel_map
)
BAND = obj(
    {"name": text(nonempty=True), "level": whole(1, 3), "below": number(above=0)}, required=("name", "level"), other=ANY
)
PLAN_SECTION_KEYS: dict[str, Schema] = {
    "_layer": whole(),
    "edits": arr(PLAN_EDIT),  # track_names, store_split, build_signals: each edit's op
    "level": whole(1, 3),  # plan_bands.band_places: a one-band input's level
    "level_title": text(nonempty=True),  # and its band title
    "levels": obj({"bands": arr(BAND, min=1, unique="name"), "assign": obj(other=number())}, other=ANY),
    "helix": obj(other=text(pattern=r"block:.+")),  # {helix junction: its helix track's block ID} (device_map_inputs)
    "mast_prefix": text(),  # cats_panel, render_le_layout
    "scale_ratio": number(above=0),  # build_layout_docs.car_inches
    "left_end": text(pattern=r"block:.+"),  # track_names: staging's left end, by block ID
}
PLAN_OVERRIDES = obj(
    {
        "_sections": const(True),
        "_note": text(),
        "staging": obj(PLAN_SECTION_KEYS, required=("level", "level_title", "scale_ratio"), other=ANY),
        "main_upper": obj(PLAN_SECTION_KEYS, required=("levels",), other=ANY),
    },
    required=("_sections", "staging", "main_upper"),
    other=obj(other=ANY),
)  # a further sheet is an object


# ---------------------------------------------------------------- preferences.json


def _taskbar_below_height(v: dict) -> str | None:
    return None if v["taskbar"] < v["size"][1] else f"taskbar {v['taskbar']} is not less than the height {v['size'][1]}"


def _no_window_keys(section: dict) -> str | None:
    own = sorted(k for k in ("le_window", "cats_window") if k in section)
    return f"{', '.join(own)} is set from host_screen (host_screen.apply), not by hand" if own else None


MIN_CELLS = arr(prefix=(text(nonempty=True), text(nonempty=True), whole(1)), items=text(pattern=r"block:.+"), min=3)
PREF_SECTION_KEYS: dict[str, Schema] = {
    "_layer": whole(),
    "title": arr(text()),
    "min_cells": arr(MIN_CELLS),  # [from, to, cells, track ID ...] (track_names._map_pref_tracks)
    "turnbacks": arr(text(pattern=r"block:.+")),
    "track_labels": obj(other=text(), key=text(pattern=r"block:.+")),
    "le_labels": obj(other=ANY),
    "le_band_labels": obj(other=obj(other=ANY)),
}
HOST_SCREEN = with_rule(
    obj({"size": arr(whole(1), min=2, max=2), "taskbar": whole(0)}, required=("size", "taskbar"), closed=True),
    _taskbar_below_height,
)
PREFERENCES = obj(
    {
        "_sections": const(True),
        "_note": text(),
        # build_staging_sets.py writes staging's detail_sheets to preferences_generated.json: a hand one would win
        "staging": with_rule(
            obj(
                {
                    **PREF_SECTION_KEYS,
                    "detail_sheets": with_rule(
                        ANY,
                        lambda v: (
                            "staging's detail_sheets is generated (preferences_generated.json); a hand value would hide it"
                        ),
                    ),
                },
                other=ANY,
            ),
            _no_window_keys,
        ),
        "main_upper": with_rule(
            obj(
                {
                    **PREF_SECTION_KEYS,
                    "revision": whole(0),  # map_revision.fields: the title block
                    "date": text(pattern=r"\d{4}-\d{2}-\d{2}"),
                    "host_screen": HOST_SCREEN,  # host_screen.window
                    "detail_sheets": obj(other=arr(text(nonempty=True))),
                },
                required=("revision", "date", "host_screen"),
                other=ANY,
            ),
            _no_window_keys,
        ),
    },
    required=("_sections", "staging", "main_upper"),
    other=with_rule(obj(other=ANY), _no_window_keys),
)


# ---------------------------------------------------------------- panel_items.json

POINTS = ("top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right")
SIZE = arr(number(lo=0), min=2, max=2)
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


ANCHOR = with_rule(
    obj(
        {
            "to": text(("origin", "drawing", "block")),
            "at": text(POINTS),
            "block": text(nonempty=True),
            "dx": number(),
            "dy": number(),
        },
        required=("to",),
        closed=True,
    ),
    _anchor_rule,
)
MEMBER = with_rule(
    obj(
        {"dx": number(), "dy": number(), "xml": text(nonempty=True), "size": SIZE, "right": number()},
        required=("xml",),
        closed=True,
    ),
    _member_rule,
)
ITEM = with_rule(
    obj(
        {
            "id": text(nonempty=True),
            "anchor": ANCHOR,
            "xml": text(nonempty=True),
            "size": SIZE,
            "members": arr(MEMBER, min=1),
            "note": text(),
        },
        required=("id", "anchor"),
        closed=True,
    ),
    _item_rule,
)
PANEL_ITEMS = obj(
    {
        "_note": text(),
        "attributes": with_rule(obj(other=text()), _no_build_attributes),
        "drawing_options": text(pattern=r"(?s)\s*<layoutTrackDrawingOptions\b.*"),
        "items": arr(ITEM, min=1, unique="id"),
    },
    required=("items", "attributes"),
    closed=True,
)


# ---------------------------------------------------------------- published-files.json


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


# {site path: the one repo file the build copies there}; prepare_github_pages stops on a missing source
PUBLISHED_FILES = obj(other=with_rule(text(file=True), _repo_path), key=with_rule(text(nonempty=True), _site_path))


def _file_under(folder: str) -> Rule:
    return lambda rel: None if (ROOT / folder / rel).is_file() else f"{rel} is not a file under {folder}/"


DATE = r"\d{4}-\d{2}-\d{2}"
SLUG = r"[a-z0-9]+(-[a-z0-9]+)*"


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


GALLERY_ALBUM = obj(
    {"id": text(nonempty=True), "label": text(nonempty=True), "count": whole(0)},
    required=("id", "label", "count"),
    closed=True,
)
GALLERY = with_rule(
    obj(
        {
            "title": text(nonempty=True),
            "lede": text(),
            "albums": arr(GALLERY_ALBUM, unique="id"),
            "items": with_rule(
                arr(
                    obj(
                        {
                            "id": text(pattern=SLUG),
                            "album": text(nonempty=True),
                            "src": text(nonempty=True),
                            "title": text(),
                            "caption": text(),
                            "credit": text(),
                            "date": text(pattern=DATE),
                        },
                        required=("id", "album", "src", "title", "caption"),
                        closed=True,
                    ),
                    unique="id",
                ),
                lambda items: _twice([it["src"] for it in items], "src"),
            ),
        },
        required=("title", "albums", "items"),
        closed=True,
    ),
    _gallery_albums,
)


TEXTS = arr(text(nonempty=True), min=1)
INVITES = obj(
    {
        "title": text(nonempty=True),
        "lede": text(),
        "sessions": arr(
            obj(
                {
                    "id": text(nonempty=True),
                    "title": text(nonempty=True),
                    "when": text(nonempty=True),
                    "body": TEXTS,
                    "jobs": TEXTS,
                },
                required=("id", "title", "when", "body", "jobs"),
                closed=True,
            ),
            min=1,
            unique="id",
        ),
    },
    required=("title", "sessions"),
    closed=True,
)


SHARE_IMAGE = with_rule(text(pattern=r"assets/.+\.(jpg|png)"), _file_under("www"))
SHARE_LINK = obj(
    {"image": SHARE_IMAGE, "alt": text(nonempty=True), "from": text(nonempty=True)},
    required=("image", "alt", "from"),
    closed=True,
)
SHARE_CARDS = obj(
    {
        "cards": obj(
            other=obj(
                {
                    **SHARE_LINK["keys"],
                    "shared": BOOL,
                    "rows": arr(
                        obj({"kind": text(nonempty=True), "name": text(nonempty=True)}, ("kind", "name"), closed=True),
                        min=1,
                    ),
                },
                required=("image", "alt", "from"),
                closed=True,
            ),
            key=with_rule(text(), _site_path),
        ),
        "links": obj(other=SHARE_LINK, key=text(nonempty=True)),
    },
    required=("cards",),
    closed=True,
)


PAGE_CLASSES = ("prototype", "fiction", "hobby")
PROVENANCE = obj(
    {
        "site": obj(
            {
                "name": text(nonempty=True),
                "summary": text(nonempty=True),
                "notes": arr(text()),
                "setting": obj(other=ANY),
            },
            required=("name", "summary", "notes", "setting"),
            other=ANY,
        ),
        "classes": obj(
            {c: text(nonempty=True) for c in (*PAGE_CLASSES, "mixed")},
            required=(*PAGE_CLASSES, "mixed"),
            closed=True,
        ),
        "rules": obj(
            other=with_rule(
                obj(
                    {
                        "class": text((*PAGE_CLASSES, "mixed")),
                        "note": text(nonempty=True),
                        "parts": arr(
                            obj(
                                {"section": text(nonempty=True), "class": text(PAGE_CLASSES)},
                                required=("section", "class"),
                                closed=True,
                            ),
                            min=1,
                        ),
                        "citation": arr(text(nonempty=True), min=1),
                    },
                    required=("class",),
                    closed=True,
                ),
                lambda r: "a mixed rule names its parts" if r["class"] == "mixed" and "parts" not in r else None,
            ),
            key=text(nonempty=True),
        ),
    },
    required=("site", "classes", "rules"),
    closed=True,
)


PARTY_LOGO = with_rule(text(pattern=r"operator_logos/.+\.(png|jpg|svg)"), _file_under("ops/hart-ops"))
PARTY_LOGO_MAP = obj(
    {
        "by_party": obj(other=PARTY_LOGO, key=text(nonempty=True)),
        "by_slug": obj(other=PARTY_LOGO, key=text(pattern=r"[a-z0-9_]+")),
        "count": whole(0),
    },
    required=("by_party",),
    closed=True,
)


def _rel(path: Path) -> str:
    return Path(path).resolve().relative_to(ROOT).as_posix()


PLAN_OVERRIDES_FILE = _rel(layer_files.path("plan_overrides"))
PREFERENCES_FILE = _rel(layer_files.path("preferences"))
PANEL_ITEMS_FILE = _rel(hand_lists.PANEL_ITEMS)
SCHEMAS: dict[str, Schema] = {
    PLAN_OVERRIDES_FILE: PLAN_OVERRIDES,
    PREFERENCES_FILE: PREFERENCES,
    PANEL_ITEMS_FILE: PANEL_ITEMS,
    "www/scripts/published-files.json": PUBLISHED_FILES,
    "www/data/gallery.json": GALLERY,
    "www/data/invites.json": INVITES,
    "www/scripts/share-cards.json": SHARE_CARDS,
    "www/scripts/provenance.json": PROVENANCE,
    "ops/hart-ops/operator_logos/party_logo_map.json": PARTY_LOGO_MAP,
}


def check_file(rel: str, root: Path = ROOT, schema: Schema | None = None, path: Path | None = None) -> list[str]:
    """The problems of one file, each starting with `rel`: the file `path` (default root/rel) against `schema`
    (default SCHEMAS[rel]); a `file` rule looks under `root`."""
    schema = SCHEMAS[rel] if schema is None else schema
    try:
        value = json.loads((root / rel if path is None else path).read_text(encoding="utf-8"))
    except OSError as exc:
        return [f"{rel}: cannot read it ({exc.strerror or exc})"]
    except ValueError as exc:
        return [f"{rel}: not JSON ({exc})"]
    return [f"{rel}: {p}" for p in problems(value, schema, root=root)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="*", help="files to check, from the repo root (default: every one in SCHEMAS)")
    args = ap.parse_args(argv)

    def repo_rel(f: str) -> str:  # a path from the cwd (or absolute) as the repo-relative SCHEMAS key
        try:
            return Path(f).resolve().relative_to(ROOT.resolve()).as_posix()
        except ValueError:  # outside this repo: no schema
            return f

    files = [repo_rel(f) for f in args.files] or list(SCHEMAS)
    unknown = [f for f in files if f not in SCHEMAS]
    if unknown:
        print(f"check_json: no schema for {', '.join(unknown)} (schemas: {', '.join(SCHEMAS)})", file=sys.stderr)
        return 2
    failed = 0
    for rel in files:
        found = check_file(rel)
        failed += bool(found)
        for p in found:
            print(f"check_json: {p}", file=sys.stderr)
    print(f"check_json: {len(files) - failed} of {len(files)} files pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
