"""cats_panel.py's block and track naming on main and upper (levels 2 and 3): each drawn strand's trial key and
balloon loop halves (name_loop_halves, placeholder), the drawing keys read from the device master (drawn_keys,
part_blocks, block_names) and the device map's name of a desk block (device_name). cats_panel_dark.py and
cats_panel_signals.py name their blocks through these."""

import copy
import hashlib
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import build_device_map as bdm
from hartlib.layout import devices, drawing_keys, level_devices
from hartlib.core import paths as core_paths
from hartlib.layout.railroad_facts import FactsError

from cats_panel_facts import DEVICE_MAP, CatsPanelError, DeviceMap, Facts
from cats_panel_bound import Bands, BlockKey


def xover_corners(name: str, F: Facts) -> list[str]:
    """The device map's corner blocks of double crossover OS block `name` ("OS Switch <n>" -> "OS Switch <n>a" to
    "<n>d"), or []. The desk draws each corner as a block of its own and the middle of the X as `name`, which the
    device map has no row for (level_switch_bindings)."""
    return [f"{name}{c}" for c in "abcd" if f"{name}{c}" in F.device.blocks]


def loop_half_edge(edge: str, half: int) -> str:
    """The edge level_signals gives one half of a balloon loop drawn from plan edge `edge` ("e33" -> "e33~1"): a
    suffix of its own, so it never reads as a connector's or helix's x/y piece (the plugin's mast_piece and
    mileposts read those); the strand keeps its plan edge as `plan_edge`."""
    return f"{edge}~{half}"


def plan_edge(strand: Mapping[str, Any]) -> str:
    """The plan edge a drawn strand comes from: the edge level_signals kept before naming a loop half
    (`plan_edge`), else its own, with a connector's or helix's x/y piece suffix dropped."""
    return re.sub(r"(?<=\d)[xy]$", "", strand.get("plan_edge", strand["edge"]))


def placeholder(strand: Mapping[str, Any]) -> str:
    """The device map trial name of a drawn main or upper strand: its switch-and-leg key ("Track 107B-107C #1"), which
    name_loop_halves gives it (`trial`). CatsPanelError on a strand with none: a band name_loop_halves did not key."""
    if "trial" not in strand:
        raise CatsPanelError(
            f"strand {strand['edge']} has no trial key: the bands were not read through name_loop_halves"
        )
    return strand["trial"]


def name_loop_halves(bands: Bands, device: DeviceMap | None = None) -> Bands:
    """A copy of `bands` as the device map holds them. Each main and upper strand carries its trial key (`trial`,
    read by placeholder): the switch-and-leg key of its piece (staging_device_map.band_refs, one grammar for every
    level; strand_placeholders, one desk block per strand; CatsPanelError on a connector the plugin's
    partners do not pair). Each balloon loop is two desk blocks: each half's strand is named by its device map
    block less "Track " (the plugin parts a turnback between two differently named tracks in the middle of its run,
    and labels each half) and marked with its half (`loop_half`). The plugin prints a track's track_labels label
    (the helix tracks' McKees Rocks and McKeesport) in place of its name."""
    import build_layout_le as bl

    keys = drawn_keys(device)
    out = copy.deepcopy(bands)
    _key_strands(out, bl)
    _name_halves(out, keys, bl)
    return out


def _key_strands(out: Bands, bl: ModuleType) -> None:
    """Give each main and upper strand of `out` its trial key (`trial`: the first switch-and-leg key of its piece,
    staging_device_map.band_refs and strand_placeholders), in place. CatsPanelError naming the band on a connector
    the plugin's partners do not pair."""
    import staging_device_map as sdm

    _sheet, le_mod, _core = bl.plugin()
    joined = le_mod.partners(out)
    for bi, (title, band, _) in enumerate(out):
        if not bdm.band_level(title):
            continue
        try:
            refs = sdm.band_refs(out, joined, bi)
        except sdm.StagingMapError as exc:
            raise CatsPanelError(f"{title}: {exc}") from exc
        for sid, ref in refs.items():  # one desk block per strand on main and upper
            band["strands"][sid]["trial"] = sdm.strand_placeholders(ref)[0]


def _name_halves(out: Bands, keys: drawing_keys.Keys, bl: ModuleType) -> None:
    """Mark each balloon loop half's strand of `out` with its half (`loop_half`) and name it by its device map
    block less "Track " (`keys`, drawn_keys), in place. CatsPanelError on a half with no block row."""
    for title, band, _ in out:
        if not bdm.band_level(title):
            continue
        try:
            halves = bdm.loop_halves(band, bl.runs)
        except bdm.MapError as exc:
            raise CatsPanelError(f"{title}: {exc}") from exc
        for sid, half in halves.items():
            band["strands"][sid]["loop_half"] = half
            trial = placeholder(band["strands"][sid])
            row, stored_name = keys.row(trial), keys.name(trial)
            if row is None or stored_name is None or row["layer"] != "block":
                raise CatsPanelError(f"{title}: balloon loop half {trial} has no block row in {DEVICE_MAP.name}")
            band["strands"][sid]["name"] = stored_name.removeprefix("Track ")  # the name store's, by its ID


def drawn_keys(device: DeviceMap | None = None) -> drawing_keys.Keys:
    """The main and upper drawing keys (hartlib.layout.drawing_keys: each schematic piece's device by ID, named from the
    merged view, the name store) of the master `device` was read from (a Facts.device; None: the committed master).
    CatsPanelError on a device made in memory (no path: its rows hold no parts and no ids, so the desk would mix it with
    the committed master), and naming the file on keys that do not read as one device per piece. A device map's
    master is read once per content of its files (_master_state: the desk build asks for every block), and only the
    latest read of each master is kept; the committed master is read each call."""
    if device is None:
        path = DEVICE_MAP
    elif getattr(device, "path", None):
        path = device.path
    else:
        raise CatsPanelError(
            "cats_panel.drawn_keys: the device map was made in memory and names no master to read the drawing keys of"
        )
    state = None if device is None else _master_state(Path(path))
    if state is not None and state[0] in _DRAWN_KEYS and _DRAWN_KEYS[state[0]][0] == state[1]:
        return _DRAWN_KEYS[state[0]][1]
    try:
        keys = drawing_keys.read(level_devices.LEVELS, path)
    except (drawing_keys.DrawingKeyError, FactsError) as exc:
        raise CatsPanelError(f"{core_paths.rel(path)}: {exc}") from exc
    if state is not None:
        _DRAWN_KEYS[state[0]] = (state[1], keys)  # replaces the master's older read
    return keys


MasterState = tuple[Path, str]
_DRAWN_KEYS: dict[Path, tuple[str, drawing_keys.Keys]] = {}  # master path -> (content hash, its keys): the latest only


def _master_state(path: Path) -> MasterState:
    """The master at `path` and a SHA-256 of the name and bytes of each file of it (the two files hartlib.layout.devices
    merges, in the master's folder): a key that changes when either file's content does, whatever its size or time."""
    digest = hashlib.sha256()
    for f in (path.parent / name for name in (devices.FIELD_FILE, devices.GENERATED_FILE)):
        if f.exists():
            data = f.read_bytes()
            digest.update(f"{f.name}\0{len(data)}\0".encode())
            digest.update(data)
    return path.resolve(), digest.hexdigest()


def part_blocks(device: DeviceMap | None = None) -> dict[str, tuple[str, str]]:
    """{trial name: (part name, the block it is part of)} of the main and upper parts (the device master's part_of: a
    link inside an OS block), which the device maps leave out: a block of its own on
    the desk, bound to its OS block's sensor. Read through drawn_keys, which stops on a key two rows give, from the
    master `device` was read from; a device map made in memory (a test's, no path) holds no part."""
    if device is not None and not getattr(device, "path", None):
        return {}
    keys = drawn_keys(device)
    return {
        k: (keys.rows[i]["user_name"], keys.rows[i]["part_of"])
        for k, i in keys.ids.items()
        if keys.rows[i]["role"] == "part"
    }


def block_names(device: DeviceMap | None, parts: bool | None = None) -> dict[str, str]:
    """{drawing key: block name} of the main and upper block rows of `device` (a Facts.device): read through the one
    reader (drawn_keys: by device ID, the name store's name; parts alone when `parts` is True, none when False, both
    when None), so a block is found by its ID, not by its row's own cells. A device map made
    in memory (a test's, no path, no parts) by its rows' trial cells."""
    if device is not None and not getattr(device, "path", None):
        return {} if parts else {t: n for n, r in device.blocks.items() for t in r.trial}
    return dict(drawn_keys(device).of("block", parts=parts))


def device_name(bands: Bands, cats: ModuleType, keys: Iterable[BlockKey], F: Facts, log: list[str]) -> str:
    """The device map's name of the main or upper block made of block keys `keys`: the OS block of switch N for an
    OS block (a crossover's halves are one block; switches whose OS blocks the plugin merges over a track too short
    to part them take the lowest number, logged), else the device map track that holds the block's schematic tracks.
    Each is found by its drawing key through the one reader (drawn_keys, hartlib.layout.drawing_keys: by device ID, so the
    name is the name store's), not by a row's own cells."""
    named = block_names(F.device, parts=False)  # {drawing key: its block's name}
    labels = sorted({cats.label_of(bands, k) for k in keys if k[0] == "os"} - {""}, key=bdm.natural)
    if labels:
        numbers = sorted({bdm.base(lb) for lb in labels}, key=bdm.natural)
        key = _half_key(bands, cats, keys) or f"OS Switch {numbers[0]}"  # the OS block's drawing key
        name = named.get(key) or key  # a double crossover's has none: its corners do
        if len(numbers) > 1:
            log.append(
                f"switches {', '.join(numbers)} share one OS block on the desk ({name}): the track between "
                "them is too short to part them"
            )
        if name not in F.device.blocks and not xover_corners(name, F):
            raise CatsPanelError(f"{name}: no block row in {DEVICE_MAP.name}")
        return name
    return _track_name(bands, keys, F, named)


def _half_key(bands: Bands, cats: ModuleType, keys: Iterable[BlockKey]) -> str | None:
    """The drawing key of the OS block of a crossover half with one of its own (device_map_schematic.half_blocks:
    119A, OS Switch 119a), when every switch of desk block keys `keys` is such a half and all name one block; else
    None (the switch's OS Switch <n>)."""
    own = bdm.half_blocks()
    found = {
        own.get((bdm.band_level(bands[_band_of(k)][0]), cats.label_of(bands, k).rstrip("*")))
        for k in keys
        if k[0] == "os"
    }
    return found.pop() if len(found) == 1 and None not in found else None


def _track_name(bands: Bands, keys: Iterable[BlockKey], F: Facts, named: Mapping[str, str]) -> str:
    """device_name of a desk block with no OS key: the one device map block row (`named`, {drawing key: block})
    holding its schematic tracks, a part's name when its tracks are a part, or the crossover OS block of the track
    between a crossover's halves. CatsPanelError when its tracks lie in no row or in several."""
    edges: set[str] = set()
    ends: set[str] = set()
    for k in keys:
        bi, sid = k[1].split(":", 1)
        band = bands[int(bi[1:])][1]
        s = band["strands"][sid]
        edges.add(placeholder(s))
        ends |= {
            band["nodes"][e[0]].get("label") or ""
            for e in (s["src"], s["dst"])
            if band["nodes"][e[0]]["kind"] in ("switch", "dx")
        }
    rows = sorted({named[e] for e in edges if e in named})
    parts = part_blocks(F.device)
    if not rows and edges and edges <= set(parts):
        # a link inside an OS block that the desk draws as a block of its own: the part's name (its sensor is its OS
        # block's, dark_bindings)
        held = {parts[e][0] for e in edges}
        if len(held) != 1:
            raise CatsPanelError(
                f"desk block {sorted(keys)}: its tracks {', '.join(sorted(edges))} are parts "
                f"{', '.join(sorted(held))}; a desk block lies in one"
            )
        return held.pop()
    end_numbers = {bdm.base(lb) for lb in ends}
    if not rows and len(end_numbers) == 1 and len(ends) > 1:
        # the track between a crossover's halves (drawn on two bands, 127 and 131): the device map counts it in the
        # crossover's OS block
        key = f"OS Switch {end_numbers.pop()}"
        name = named.get(key) or key
        if name not in F.device.blocks:
            raise CatsPanelError(f"{name}: no block row in {DEVICE_MAP.name}")
        return name
    if len(rows) != 1 or not edges <= set(named):
        raise CatsPanelError(
            f"desk block {sorted(keys)}: the schematic tracks {', '.join(sorted(edges))} is in "
            f"{', '.join(rows) or 'no'} device map block rows; it must lie in exactly one"
        )
    return rows[0]


def _band_of(key: BlockKey) -> int:
    """The band index of a desk block key ("b<index>:...")."""
    return int(key[1].split(":", 1)[0][1:])
