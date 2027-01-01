"""Reading the schematic's layer files as written: a file or a section, checked, with no track names filled in. It sits
below hartlib.layout.track_names; hartlib.layout.layer_files, which makes the named views, gives its names too."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import paths
from . import permanent_numbers
from ..core.errors import FactsError, HartlibError
from ..core.files import read_bytes

SCHEMATIC = paths.LAYOUT_DATA / "schematic"
KINDS = ("plan_overrides", "preferences", "signals")
GENERATED = "plan_generated"  # the generated half of plan_overrides: same sections, written by three builders
PREFS_GENERATED = "preferences_generated"  # the generated half of preferences: written by build_station_sets.py
GENERATED_OF = {"plan_overrides": GENERATED, "preferences": PREFS_GENERATED}  # hand kind -> its generated kind
SECTIONS = "_sections"  # the key a combined file holds, true (the plugin's layers.SECTIONS)


class LayerFileError(HartlibError, ValueError):
    """A layer file or section cannot be read or written as asked; the message names the file and section."""


def path(kind: str, data: Path = SCHEMATIC) -> Path:
    """The one file of `kind`: <data>/<kind>.json."""
    if kind not in KINDS and kind not in GENERATED_OF.values():
        raise LayerFileError(f"layer kind {kind!r}: the layer files are {', '.join((*KINDS, *GENERATED_OF.values()))}")
    return Path(data) / f"{kind}.json"


def parse(text: str, kind: str, where: str) -> dict:
    """The whole file from its text, checked. `where` names it in errors (a path, or path@commit)."""
    try:
        whole = json.loads(text)
    except ValueError as exc:
        raise LayerFileError(f"{where}: not JSON ({exc})") from exc
    if not isinstance(whole, dict) or whole.get(SECTIONS) is not True:
        raise LayerFileError(f'{where}: not a layer file of sections (it needs "{SECTIONS}": true)')
    bad = sorted(k for k, v in whole.items() if not k.startswith("_") and not isinstance(v, dict))
    if bad:
        raise LayerFileError(f"{where}: section(s) {', '.join(bad)} are not objects")
    return whole


def read_file(kind: str, data: Path = SCHEMATIC) -> dict:
    """The whole file of `kind`, notes included, checked; the old per-sheet files must be gone. In a hand file each
    permanent number is read as the switch number or ID it is now (permanent_numbers.filled), and a relabel place's
    `alias`, a letter, as its label and that letter ("7B")."""
    whole = _as_written(kind, data)
    if kind not in GENERATED_OF:
        return whole
    data = Path(data)
    numbers = permanent_numbers.read(permanent_numbers.beside(data))
    try:
        whole = {
            k: v if k.startswith("_") else _filled(v, numbers, f"{path(kind, data)}[{k}]") for k, v in whole.items()
        }
    except FactsError as exc:
        raise LayerFileError(str(exc)) from exc
    for place in _places(whole):
        if place.get("alias") in ("A", "B"):
            place["alias"] = f"{place['label']}{place['alias']}"
    return whole


def _filled(value: Any, numbers: Mapping[str, permanent_numbers.Numbered], where: str) -> Any:
    if isinstance(value, str):
        return permanent_numbers.filled(value, numbers, where)
    if isinstance(value, list):
        return [_filled(v, numbers, where) for v in value]
    if not isinstance(value, dict):
        return value
    out = {}
    for k, v in value.items():
        note = k.startswith("_")
        out[k if note else permanent_numbers.filled(k, numbers, where)] = v if note else _filled(v, numbers, where)
    return out


def _places(whole: dict) -> list[dict[str, Any]]:
    edits = [e for k, s in whole.items() if not k.startswith("_") for e in s.get("edits") or ()]
    return [p for e in edits if isinstance(e, dict) for p in e.get("places") or () if isinstance(p, dict)]


def _as_written(kind: str, data: Path) -> dict:
    p = path(kind, data)
    stale = sorted(f.name for f in Path(data).glob(f"*.{kind}.json") if f.name != "sheet.preferences.json")
    if (Path(data) / "sheet.preferences.json").exists() and kind == "preferences":
        raise LayerFileError(
            f"sheet.preferences.json beside {p.name}: the page's preferences are the main_upper "
            f"section of {p.name}; move its keys there and delete it"
        )
    if stale:
        raise LayerFileError(
            f"{', '.join(stale)} beside {p.name}: move each into its section of {p.name} and "
            "delete it (the plugin stops on an input with both)"
        )
    try:
        text = read_bytes(p).decode("utf-8")
    except OSError as exc:
        raise LayerFileError(f"{p}: cannot be read ({exc.strerror or exc})") from exc
    return parse(text, kind, str(p))


def sheets(kind: str, data: Path = SCHEMATIC) -> list[str]:
    """The section names of the file of `kind`, in file order."""
    return [k for k in read_file(kind, data) if not k.startswith("_")]


def section_of(whole: Mapping[str, Any], sheet: str, where: str) -> dict[str, Any]:
    if not isinstance(sheet, str) or not sheet or sheet.startswith("_"):
        raise LayerFileError(f"{where}: {sheet!r} is no sheet name (a name starting with _ is a note)")
    if sheet not in whole:
        have = [k for k in whole if not k.startswith("_")]
        raise LayerFileError(f"{where}: no section {sheet!r} (it has {', '.join(have) or 'none'})")
    section = whole[sheet]
    if not isinstance(section, dict):
        raise LayerFileError(f"{where}: section {sheet!r} is {type(section).__name__}, not an object")
    return section


def read(kind: str, sheet: str, data: Path = SCHEMATIC) -> dict:
    """The section `sheet` of the file of `kind`. LayerFileError if the file or the section is missing."""
    return section_of(read_file(kind, data), sheet, str(path(kind, data)))
