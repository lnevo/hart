"""The plan overrides read strictly: the helix tracks, the track labels drawn for them and a sheet's section of
plan_overrides.json (hartlib.railroad_facts gives these names too)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import layer_files, track_names
from .errors import FactsError


@dataclass(frozen=True)
class HelixTrack:
    """A helix track: one JMRI block, `block` ("Track <plan name>", the ordinary rule), from its staging switch up the
    helix to its main or upper switch (`level_switch`, the label the drawing prints: 131A), under the plan's name
    `helix`, and `shown`, the name drawn for it (track_labels)."""

    helix: str
    block: str
    staging_switch: str
    level_switch: str
    shown: str


TRACK_LABELS = "track_labels"  # preferences.json[main_upper]: {plan name: label drawn}, the schematic-maps preference
#                                 (the hand file keys it by the staging helix block's ID; layer_files.merged names it)


def _helix_sections(path: Path) -> tuple[Mapping[str, Any], Mapping[str, Any], Mapping[str, Any]]:
    """The staging and main_upper sections of the plan overrides `path`, as merged with their track names, and the
    main_upper preferences' track labels as the name store names them. FactsError on a file, section or label the
    layer files or the name store refuse."""
    folder = path.parent
    try:
        whole = layer_files.merged(folder)  # the names of the staging helix ends are the name store's
        staging = layer_files.section_of(whole, "staging", path.name)
        upper = layer_files.section_of(whole, "main_upper", path.name)
        # track_labels keyed by block ID in the hand file, named by the name store as the merged view names them;
        # only that key, so the helix tracks' owner names are all that is read (no generated name is needed)
        hand = layer_files.read("preferences", "main_upper", folder)
        own = {TRACK_LABELS: hand.get(TRACK_LABELS, {})}
        bad = track_names.pref_problems(own)  # a plan name put back is refused here too
        if bad:
            raise FactsError("helix tracks: preferences.json[main_upper]: " + "; ".join(bad))
        prefs = track_names.pref_section("main_upper", own, data=folder)
    except track_names.TrackNameError as exc:
        raise FactsError(f"helix tracks: {exc}") from exc
    except layer_files.LayerFileError as exc:
        raise FactsError(f"helix tracks: {exc}") from exc
    return staging, upper, prefs


def _helix_feet(staging: Mapping[str, Any], path: Path) -> dict[str, str]:
    """{helix track name: its staging switch} of the staging section's `end` edits of kind helix. FactsError on
    one not of five fields, an empty name and a name given twice."""
    feet: dict[str, str] = {}
    for e in staging.get("edits", []):
        if e.get("op") != "end":
            continue
        for end in e.get("ends", []):
            if not (isinstance(end, list) and len(end) > 3 and end[3] == "helix"):
                continue  # not a helix end: the plugin checks the other kinds
            if len(end) != 5:
                raise FactsError(f"{path.name}[staging]: helix end edit {end!r} is not [switch, leg, name, helix, to]")
            ref, _leg, name, _sub, _to = end
            if not name or name in feet:
                raise FactsError(
                    f"{path.name}[staging]: helix end at Switch {ref} is named {name!r}: give each "
                    "helix track one name, once"
                )
            feet[name] = str(ref)
    return feet


def _helix_tops(upper: Mapping[str, Any], path: Path) -> dict[str, str]:
    """{helix track name: its main or upper switch} of the main_upper section's `helix` map, in its order.
    FactsError on a `helix` that is no map, an empty name and a name given twice."""
    tops: dict[str, str] = {}
    helix = upper.get("helix")
    if not isinstance(helix, dict):
        raise FactsError(f"{path.name}[main_upper]: `helix` is a map of switch to helix track name, not {helix!r}")
    for ref, name in helix.items():
        if not name or name in tops:
            raise FactsError(
                f"{path.name}[main_upper]: helix entry {ref} is named {name!r}: give each helix track one name, once"
            )
        tops[name] = str(ref)
    return tops


def read_helix_tracks(path: Path) -> dict[str, HelixTrack]:
    """{plan helix track name: HelixTrack}, in the order of the main_upper `helix` map, from the plan overrides
    `path` (plan_overrides.json, as merged with its track names: layer_files.merged) and the preferences beside it. A
    helix track is a staging `end` edit of kind helix (its staging switch, and its name from the name store) and an entry of main_upper's `helix` map (its main or upper switch, the same
    plan name); its block is "Track <plan name>", as every named track's is; its `shown` name is its label in
    preferences.json[main_upper] track_labels (the schematic-maps plugin's sheet-wide preference, which every output
    honours), else the plan name. Stops (FactsError, naming the file and section) on a helix end edit not of five
    fields, an empty name, a name given twice in a section, the two sections naming different helix tracks, none at
    all, or track_labels not an object of non-empty strings."""
    staging, upper, prefs = _helix_sections(path)
    feet = _helix_feet(staging, path)
    tops = _helix_tops(upper, path)
    if not tops or set(feet) != set(tops):
        raise FactsError(
            f"{path.name}: the staging helix ends name {sorted(feet)}, main_upper's helix map "
            f"{sorted(tops)}; each helix track is one track with one name on both"
        )
    labels = track_labels(prefs)
    return {name: HelixTrack(name, f"Track {name}", feet[name], tops[name], labels.get(name, name)) for name in tops}


def track_labels(prefs: Mapping[str, Any]) -> dict[str, str]:
    """{plan name: label drawn} of a preferences section's track_labels ({} when unset). FactsError on a value that is
    not an object of non-empty strings; the plugin checks each key against the sheet's tracks."""
    labels = prefs.get(TRACK_LABELS, {})
    if not isinstance(labels, dict) or not all(
        isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() for k, v in labels.items()
    ):
        raise FactsError(
            f"preferences.json[main_upper] {TRACK_LABELS}: {labels!r} is not an object of plan name to "
            "label, both non-empty"
        )
    return dict(labels)


# ---------------------------------------------------------------- inputs: the main and upper plan's overrides


@dataclass(frozen=True)
class PlanOverrides:
    """A sheet's section of plan_overrides.json (main_upper unless read_plan_overrides is given another) (hartlib.layer_files). `data` is the whole section
    (build_device_map.py writes it back with its control_points and stations keys); `relabel` maps a plan switch label
    to the owner's switch number."""

    path: Path
    data: dict
    edits: tuple[dict, ...]
    relabel: dict[str, str]
    sheet: str = "main_upper"

    SHEET = "main_upper"

    @property
    def name(self) -> str:
        """How messages name it: plan_overrides.json[<the sheet read>]."""
        return f"{self.path.name}[{self.sheet}]"

    @property
    def helix(self) -> list:
        return list(self.data.get("helix", []))


def read_plan_overrides(path: Path, sheet: str = PlanOverrides.SHEET) -> PlanOverrides:
    """The `sheet` section of the plan overrides file `path` (a plan_overrides.json). Stops on a file or section
    hartlib.layer_files refuses, edits that are not a list of {op: ...}, or not exactly one relabel edit."""
    where = f"{path.name}[{sheet}]"
    if path.name != layer_files.path("plan_overrides", path.parent).name:
        raise FactsError(f"{path}: the plan overrides are plan_overrides.json, a section per sheet")
    try:
        data = layer_files.read("plan_overrides", sheet, path.parent)
    except layer_files.LayerFileError as exc:
        raise FactsError(f"{where}: not a readable layer section ({exc})") from exc
    edits = data.get("edits")
    if not isinstance(edits, list) or not all(isinstance(e, dict) and isinstance(e.get("op"), str) for e in edits):
        raise FactsError(f"{where}: `edits` is a list of objects with an `op`")
    relabels = [e for e in edits if e["op"] == "relabel"]
    if len(relabels) != 1 or not isinstance(relabels[0].get("map"), dict):
        raise FactsError(f"{where}: {len(relabels)} relabel edits; it needs exactly one, with a `map`")
    return PlanOverrides(path, data, tuple(edits), dict(relabels[0]["map"]), sheet)
