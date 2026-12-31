"""The schematic's layer files: one file per kind, a section per sheet.

jmri/layouts/hart/data/schematic/ holds plan_overrides.json, preferences.json and signals.json. Each is a JSON object
with "_sections": true, a "_note", and one section per sheet, keyed by the sheet's
input name (`lower`, `main_upper`: publish_draft.INPUTS).
The schematic-maps plugin (0.1.49 and later) reads the same files by itself; every hart script that reads or writes a
section goes through this module, so the JSON formatting and the checks are in one place.

    layer_files.read("plan_overrides", "lower")                    the lower section (LayerFileError if missing)
    layer_files.Section("preferences", "main_upper").read()        the same, as a value a caller can pass around
    layer_files.texts({("plan_overrides", "lower"): {...}})        {file: the whole text with those sections replaced}

Checks, each a LayerFileError naming the file: the file is a readable JSON object with "_sections": true; every key
not starting with "_" holds an object; no old per-sheet file <sheet>.<kind>.json lies beside it (the plugin would
stop on it too, and a reader here would not see it); a section asked for exists (no section is created by a write:
a new sheet is added by hand, with its note).

plan_overrides.json holds the owner's hand edits only. What build_station_sets.py, build_main_route.py and
build_device_map.py write goes to plan_generated.json (same sections; GENERATED below; T6b). `read` and `read_file`
of "plan_overrides" give the hand file. `merged` / `merged_section` give the view every output is drawn from: the
hand keys, then the generated keys the hand section lacks (a hand value wins), and then the track names of the name
store (hartlib.layout.track_names: the plugin's `name` edit, flagged main by the generated `name_main` runs, the names of
the `end` edit and `left_end`), which plan_overrides.json does not hold. `view` writes that merged view as a folder the schematic plugin reads with
`--data`. A generated write goes through `generated_texts` / `write_generated`, which replace only the keys given
and never touch the hand file.

preferences.json is split the same way: build_station_sets.py writes the lower level's `detail_sheets` (from sheets.csv)
to preferences_generated.json (GENERATED_OF), merged under preferences.json by the same rule. preferences.json names
tracks by block ID; `merged(data, "preferences")` gives that view with each track key's
names (prefs_named: hartlib.layout.track_names.pref_section), and stops on a hand section that names a track
(track_names.pref_problems). `view` puts both merged files in the plugin's folder.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Mapping
from typing import Any
from dataclasses import dataclass
from pathlib import Path

from . import paths
from ..core import fingerprint
from ..core import paths as core_paths
from . import permanent_numbers
from . import track_names
from ..core.errors import FactsError, HartlibError
from ..core.files import read_bytes

SCHEMATIC = paths.LAYOUT_DATA / "schematic"
KINDS = ("plan_overrides", "preferences", "signals")
GENERATED = "plan_generated"  # the generated half of plan_overrides: same sections, written by three builders
PREFS_GENERATED = "preferences_generated"  # the generated half of preferences: written by build_station_sets.py
GENERATED_OF = {"plan_overrides": GENERATED, "preferences": PREFS_GENERATED}  # hand kind -> its generated kind
NAME_MAIN = track_names.NAME_MAIN  # the lower level's generated key: the runs of its main lines (build_main_route.py)
SECTIONS = "_sections"  # the key a combined file holds, true (the plugin's layers.SECTIONS)
DESK_MIN_CELLS = (
    "desk_min_cells"  # preferences: the CATS desks' min_cells entries, each in place of the sheet's for its run
)
DESK_OFFSETS = {  # preferences: entries laid over the sheet's for the CATS desks; null takes one out
    "desk_column_offset": "column_offset",
    "desk_row_offset": "row_offset",
    "desk_station_side": "station_side",
}
DESK_BAND_SHIFT = "desk_band_shift"  # preferences: {band: cells} a band stands right of its place on the CATS desks
DESK_HELIX_TO_LABELS = "desk_helix_to_labels"  # preferences: false leaves a section's "HELIX TO" labels off the desks
DESK_HELIX_RUN = (
    "desk_helix_run"  # preferences: {helix tag: cells} a section's helix tracks run on past the sheet's end
)
DESK_HELIX_NAME = "desk_helix_name"  # preferences: {helix tag: cells} a helix track's name stands nearer its coil
DESK_LINK_RUN = "desk_link_run"  # preferences: {band: cells} its tracks that end at a connector to another band run on
DESK_LINK_LABEL = "desk_link_label"  # preferences: {band: LOC_NAME} of its connector labels, in the cell past the end
DESK_LEFT_COLUMNS = "desk_left_columns"  # preferences: empty columns put in at the left edge of the CATS desks
DESK_KEYS = (
    DESK_MIN_CELLS,
    *DESK_OFFSETS,
    DESK_BAND_SHIFT,
    DESK_HELIX_TO_LABELS,
    DESK_HELIX_RUN,
    DESK_HELIX_NAME,
    DESK_LINK_RUN,
    DESK_LINK_LABEL,
    DESK_LEFT_COLUMNS,
)
HELIX_TO_LABELS = "helix_to_labels"  # preferences: false prints the helix tag alone on the sheets and the LE panels
# why: hart's own keys, out of the plugin's view so a change never re-solves the sheet
HART_ONLY = {
    "plan_overrides": ("direction_breaks", "_direction_breaks"),
    "preferences": (*DESK_KEYS, "_desk_look", HELIX_TO_LABELS, "_helix_to_labels"),
}


def plugin_view(kind: str, whole: dict) -> dict:
    drop = HART_ONLY.get(kind, ())
    return {k: {x: v for x, v in s.items() if x not in drop} if isinstance(s, dict) else s for k, s in whole.items()}


def _run(hint: list) -> str:
    """The run a min_cells entry [end, end, cells, more...] is for: everything but its cells."""
    ends, more = hint[:2], hint[3:]
    return json.dumps([ends, more], sort_keys=True)


def with_desk_runs(whole: dict) -> dict:
    """The preferences `whole` as the CATS desks are solved with them: each section's desk_min_cells added to its
    min_cells, in place of an entry for the same run (so a run can be shorter than the sheet's), its DESK_OFFSETS laid over the sheet's."""
    out = {}
    for k, section in whole.items():
        s = out[k] = dict(section) if isinstance(section, dict) else section
        if not isinstance(s, dict):
            continue
        if DESK_MIN_CELLS in s:
            own = {_run(hint) for hint in s[DESK_MIN_CELLS]}
            s["min_cells"] = [*(h for h in s.get("min_cells", []) if _run(h) not in own), *s[DESK_MIN_CELLS]]
        for desk, key in DESK_OFFSETS.items():
            if desk in s:
                laid = {**s.get(key, {}), **s[desk]}
                s[key] = {switch: by for switch, by in laid.items() if by is not None}
    return out


class LayerFileError(HartlibError, ValueError):
    """A layer file or section cannot be read or written as asked; the message names the file and section."""


def path(kind: str, data: Path = SCHEMATIC) -> Path:
    """The one file of `kind`: <data>/<kind>.json."""
    if kind not in KINDS and kind not in GENERATED_OF.values():
        raise LayerFileError(f"layer kind {kind!r}: the layer files are {', '.join((*KINDS, *GENERATED_OF.values()))}")
    return Path(data) / f"{kind}.json"


def dumps(whole: dict) -> str:
    """The text of a layer file: one-space indent, UTF-8 as written, a final newline."""
    return json.dumps(whole, indent=1, ensure_ascii=False) + "\n"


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


def texts(updates: Mapping[tuple[str, str], dict], data: Path = SCHEMATIC) -> dict[Path, str]:
    """{file: its whole text with the given sections replaced} for every file `updates` touches; other sections and
    the notes are kept as they are, and so is a key whose value is the one read_file gives (its permanent numbers
    stay). `updates`: {(kind, sheet): new section}. Each section must exist already."""
    by_kind: dict[str, dict[str, dict]] = {}
    for (kind, sheet), section in updates.items():
        if not isinstance(section, dict):
            raise LayerFileError(
                f"{path(kind, data).name} section {sheet!r}: must be an object, not {type(section).__name__}"
            )
        by_kind.setdefault(kind, {})[sheet] = section
    out = {}
    for kind, new in by_kind.items():
        if kind in GENERATED_OF.values():
            raise LayerFileError(f"{path(kind, data).name} is written key by key: use generated_texts")
        p = path(kind, data)
        whole, filled = _as_written(kind, data), read_file(kind, data)
        for sheet, section in new.items():
            written, was = section_of(whole, sheet, str(p)), filled[sheet]
            whole[sheet] = {k: written[k] if k in was and was[k] == v else v for k, v in section.items()}
        out[p] = dumps(whole)
    return out


def write(updates: Mapping[tuple[str, str], dict], data: Path = SCHEMATIC) -> list[Path]:
    """Write texts(updates); returns the files whose text changed (the others are left untouched)."""
    changed = []
    for p, text in texts(updates, data).items():
        if p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
            changed.append(p)
    return changed


PLAN_GENERATED_FILE = f"{GENERATED}.json"


def merge(hand: dict, generated: dict) -> dict:
    """The whole view of a kind (plan_overrides or preferences) from the hand file's and the generated file's contents: per section the hand
    keys, then the generated keys the hand section lacks. The generated `name_main` is not a key of the view: `named`
    puts it on the `name` edit it makes."""
    out = dict(hand)
    for k, g in generated.items():
        if k.startswith("_"):
            out.setdefault(k, g)
            continue
        sec = out[k] = dict(out.get(k, {}))
        for key, val in g.items():
            if key != NAME_MAIN:
                sec.setdefault(key, val)
    return out


def named(whole: dict, generated: dict, data: Path = SCHEMATIC, main: bool = True) -> dict:
    """`whole` (the merged plan_overrides) with each sheet's track names from the name store put where the plugin
    reads them (hartlib.layout.track_names.plugin_section: the `name` edit, the `end` names, `left_end`), the `name` edit's
    main flags the generated `name_main` runs (none with `main` false: build_main_route.py, which writes them, reads
    the plan without its own last output). LayerFileError for a hand section that holds a name or a name the
    plan does not draw."""
    out = dict(whole)
    for sheet in track_names.PLAN_GRAPHS:
        if sheet not in out:
            continue
        runs = generated.get(sheet, {}).get(NAME_MAIN, []) if main else []
        try:
            out[sheet] = track_names.plugin_section(sheet, out[sheet], runs, data=data)
        except (track_names.TrackNameError, OSError, KeyError) as exc:
            raise LayerFileError(f"the track names of {PLAN_OVERRIDES_FILE}[{sheet}]: {exc}") from exc
    return out


PLAN_OVERRIDES_FILE = "plan_overrides.json"


def generated_kind(kind: str) -> str:
    """The generated kind merged under the hand kind `kind` (plan_overrides or preferences)."""
    if kind not in GENERATED_OF:
        raise LayerFileError(f"layer kind {kind!r} has no generated layer (those that do: {', '.join(GENERATED_OF)})")
    return GENERATED_OF[kind]


def merged(data: Path = SCHEMATIC, kind: str = "plan_overrides", main: bool = True) -> dict:
    """The whole view of `kind` (its generated file under the hand file). A folder with no generated file of that
    kind (a test's copy of the data) has nothing generated. Only plan_generated.json may hold `name_main`."""
    gen_kind = generated_kind(kind)
    hand = read_file(kind, data)
    gen = read_file(gen_kind, data) if path(gen_kind, data).exists() else {}
    if gen_kind != GENERATED:
        flagged = sorted(k for k, v in gen.items() if not k.startswith("_") and NAME_MAIN in v)
        if flagged:
            raise LayerFileError(
                f"{path(gen_kind, data).name}[{', '.join(flagged)}]: {NAME_MAIN} belongs in {PLAN_GENERATED_FILE}"
            )
    whole = merge(hand, gen) if gen else hand
    return named(whole, gen, data, main) if kind == "plan_overrides" else prefs_named(whole, hand, data)


def prefs_named(whole: dict, hand: dict, data: Path = SCHEMATIC, missing: str = track_names.KEEP) -> dict:
    """`whole` (the merged preferences) with each sheet's track keys, which name tracks by block ID, given the tracks'
    names from the name store (hartlib.layout.track_names.pref_section: min_cells, turnbacks, track_labels and the label
    options' track lists), each on its sheet's levels. An ID no block has yet is kept as it is (`missing` KEEP): the
    generated names are the device-map step's output, which the steps before it (and its own solve) cannot wait for;
    unnamed_preferences, run by the device-master check after device-map, stops on one. LayerFileError for a hand
    section that names a track (track_names.pref_problems), a clash, or with `missing` STOP an unnamed ID."""
    out = dict(whole)
    for sheet, section in whole.items():
        if sheet.startswith("_") or not isinstance(section, dict):
            continue
        bad = track_names.pref_problems(hand.get(sheet, {}))
        if bad:
            raise LayerFileError(f"{PREFERENCES_FILE}[{sheet}]: " + "; ".join(bad))
        try:
            out[sheet] = track_names.pref_section(sheet, section, data=data, missing=missing)
        except (track_names.TrackNameError, OSError) as exc:
            raise LayerFileError(f"the track names of {PREFERENCES_FILE}[{sheet}]: {exc}") from exc
    return out


def unnamed_preferences(data: Path = SCHEMATIC) -> list[str]:
    """Why preferences.json's track keys cannot all be named: each block ID the name store has no block for on its
    sheet's levels (decision 3: a new export dropped it, or it is mistyped), and every other problem prefs_named
    stops on. [] when every ID is named. The device-master check runs it after the device-map step has written
    devices_generated.csv, whose generated names the view reads."""
    hand = read_file("preferences", data)
    gen_kind = GENERATED_OF["preferences"]
    gen = read_file(gen_kind, data) if path(gen_kind, data).exists() else {}
    try:
        prefs_named(merge(hand, gen) if gen else hand, hand, data, track_names.STOP)
    except LayerFileError as exc:
        return [str(exc)]
    return []


PREFERENCES_FILE = "preferences.json"


def merged_section(sheet: str, data: Path = SCHEMATIC) -> dict:
    """One sheet's section of `merged`: what every output is drawn from."""
    return section_of(merged(data), sheet, f"{PLAN_OVERRIDES_FILE}+{PLAN_GENERATED_FILE}")


def generated_texts(updates: Mapping[str, dict], data: Path = SCHEMATIC, kind: str = GENERATED) -> dict[Path, str]:
    """{the generated file of `kind` (plan_generated unless given): its whole text} with each sheet's given keys
    replaced (a new key goes last); the keys a builder does not own stay as they are. `updates`: {sheet: {key:
    value}}. The hand file is never touched."""
    if kind not in GENERATED_OF.values():
        raise LayerFileError(f"{kind!r} is no generated layer (those are {', '.join(GENERATED_OF.values())})")
    p = path(kind, data)
    whole = read_file(kind, data)
    for sheet, keys in updates.items():
        sec = dict(section_of(whole, sheet, str(p)))
        sec.update(keys)
        whole[sheet] = sec
    return {p: dumps(whole)}


def write_generated(updates: Mapping[str, dict], data: Path = SCHEMATIC, kind: str = GENERATED) -> list[Path]:
    """Write generated_texts(updates, data, kind); returns the file when its text changed."""
    changed = []
    for p, text in generated_texts(updates, data, kind).items():
        if p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
            changed.append(p)
    return changed


def _names_tracks(kind: str, data: Path) -> bool:
    """Whether the merged view of `kind` differs from its hand file (the name store fills its track names in). With
    no generated file, a folder with no preferences.json, or one that is not a layer file (the plugin does not read
    it either), has nothing to fill; plan_overrides.json must be there."""
    if kind == "preferences":
        try:
            whole = json.loads(read_bytes(path(kind, data)))
        except (OSError, ValueError):
            return False
        if not isinstance(whole, dict) or whole.get(SECTIONS) is not True:
            return False
    return plugin_view(kind, merged(data, kind)) != _as_written(kind, data)


def view(data: Path = SCHEMATIC, desk: bool = False) -> Path:
    """A folder the schematic plugin reads as its `--data`: `data` itself when nothing is generated or named there, else a
    stable folder under core_paths.cache_dir("plan-merged") holding the merged plan_overrides.json and preferences.json
    (each kind whose generated file is there) and links to the rest of `data`. A file is rewritten only when its
    bytes change, so every mtime and path stays put (the plugin's cache keys on content and relative paths)."""
    data = Path(data).resolve()
    # plan_overrides.json is merged whenever the name store adds to it (its track names), generated file or not, and
    # preferences.json whenever it names a track by ID (_names_tracks)
    wholes = {
        kind: merged(data, kind)
        for kind, gen in GENERATED_OF.items()
        if path(gen, data).exists() or _names_tracks(kind, data)
    }
    if not wholes:
        return data
    if desk and "preferences" in wholes:
        wholes["preferences"] = with_desk_runs(wholes["preferences"])
    whole_texts = {f"{kind}.json": dumps(plugin_view(kind, whole)) for kind, whole in wholes.items()}
    root = core_paths.cache_dir("plan-merged") / fingerprint.key(f"{data}#desk" if desk else str(data))[:12]
    root.mkdir(parents=True, exist_ok=True)
    os.utime(root)  # why: a view's folder mtime is its last use, which _prune_views keeps by
    keep = set(whole_texts)
    skip = keep | {f"{gen}.json" for gen in GENERATED_OF.values()}
    for entry in data.iterdir():
        if entry.name in skip:
            continue
        keep.add(entry.name)
        link = root / entry.name
        if link.is_symlink() and Path(os.readlink(link)) == entry:
            continue
        tmp_link = root / f".{entry.name}.{os.getpid()}.link"  # swapped in whole: another process may be reading
        tmp_link.unlink(missing_ok=True)
        tmp_link.symlink_to(entry)
        os.replace(tmp_link, link)
    for name, text in whole_texts.items():
        target = root / name  # a link left by an older view (preferences.json was one) is replaced
        if target.is_symlink() or not target.exists() or target.read_text(encoding="utf-8") != text:
            tmp = root / f".{name}.{os.getpid()}.tmp"  # one name per process, replaced whole
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, target)
    for stale in root.iterdir():
        if stale.name not in keep and not stale.name.startswith("."):
            stale.unlink()
    _prune_views(root)
    return root


VIEWS_KEPT = 20
VIEW_GRACE_S = 600  # why: a view another process made or used in the last 10 minutes may still be read
_VIEW_NAME = re.compile(r"[0-9a-f]{12}")


def _prune_views(current: Path) -> None:
    views = []
    for entry in current.parent.iterdir():
        if entry == current or entry.is_symlink() or not _VIEW_NAME.fullmatch(entry.name):
            continue
        try:
            views.append((entry.stat().st_mtime, entry))
        except OSError:
            continue
    now = time.time()
    for mtime, old in sorted(views, reverse=True)[VIEWS_KEPT - 1 :]:
        if now - mtime >= VIEW_GRACE_S and old.is_dir():
            _remove_view(old)


def _remove_view(folder: Path) -> None:
    # why: full paths, not shutil.rmtree's dir_fd names, which repo_read_only() reads as files in the repo
    for entry in folder.iterdir():
        try:
            entry.unlink()
        except OSError:
            continue
    try:
        folder.rmdir()
    except OSError:
        pass  # why: another process wrote to it meanwhile; the next prune takes it


@dataclass(frozen=True)
class Section:
    """One sheet's section of one layer file, as a value a caller can hand on (the page's preferences, say)."""

    kind: str
    sheet: str
    data: Path = SCHEMATIC

    @property
    def path(self) -> Path:
        return path(self.kind, self.data)

    @property
    def name(self) -> str:
        """How messages name it: preferences.json[main_upper]."""
        return f"{self.path.name}[{self.sheet}]"

    def read(self) -> dict:
        return read(self.kind, self.sheet, self.data)

    def of(self, text: str, where: str | None = None) -> dict:
        """This section out of a whole file's text (the file at another commit, say)."""
        return section_of(parse(text, self.kind, where or str(self.path)), self.sheet, where or str(self.path))

    def text_with(self, section: dict) -> str:
        """The whole file's text with this section replaced."""
        return texts({(self.kind, self.sheet): section}, self.data)[self.path]

    def write(self, section: dict) -> bool:
        """Replace this section in its file; True if the file changed."""
        return bool(write({(self.kind, self.sheet): section}, self.data))
