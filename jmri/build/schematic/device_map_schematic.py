"""The drawing as the device map reads it (build_device_map.py): its tracks with their names (named_tracks), the
owner's block splits (split_edges), its balloon loop halves, its block layers (the schematic plugin's block rules,
schematic.block_layer, with block_overrides.csv's rows and the name store's names) and home masts
(main_upper_layer, lower_level_layer, home_and_posts), its double crossovers' corners (dx_corners, xover_corners,
corner_blocks_of), its helix blocks (helix_tracks, check_helix_ends), a line block's role (line_role) and the control
points' plan_overrides.json keys (labels_by_level, overrides_keys).

The builder's paths and the levels they give (OVERRIDES, SHEET, LEVELS, band_level) and its solve() are read from
build_device_map when a function runs (builder()), as they are then (a test may patch them): that module imports this
one, so this one does not import it at load.
"""

from __future__ import annotations

import functools
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import device_map_inputs as inputs  # noqa: E402  read_pins, which this gives its tracks
import le_common  # noqa: E402  band_key: the plugin's key for a band, which rotate_bands lists
import block_override_rows  # noqa: E402
import mast_inputs  # noqa: E402
import strand_keys  # noqa: E402  the name store's names by the strands' IDs
from device_map_inputs import CPS, LOWER_LEVEL_SHEET  # noqa: E402
from map_error import MapError  # noqa: E402
from plan_bands import HELIX_SOURCE, band_levels, read_helix_tracks  # noqa: E402
from schematic import block_layer, mast_rule, plan_tracks  # noqa: E402  the one block process for every level
from schematic.block_overrides import mast_exceptions  # noqa: E402
from schematic.block_overrides import split_edges as splits_of  # noqa: E402
from schematic.mast_rule import Drawn, HomeMast, Rules  # noqa: E402
from schematic.plan_tracks import Band, Bands, Joined, Levels, Track, edge_key, end_label  # noqa: E402
from hartlib.layout import layer_files, railroad  # noqa: E402

base = railroad.switch_number
natural = railroad.natural
Posts = dict[tuple[int, str, str], str]
OS_PREFIX = "OS Switch "  # an OS block's name is this and its switch number


def builder() -> ModuleType:
    """build_device_map, imported on first use (it imports this module): its paths, levels and solve() as they are
    when called (a test may patch them)."""
    import build_device_map

    return build_device_map


def labels_by_level(bands: Bands) -> dict[int, set[str]]:
    bdm = builder()
    out: defaultdict[int, set[str]] = defaultdict(set)
    for title, band, _ in bands:
        lv = bdm.band_level(title)
        if lv:
            out[lv] |= {d["label"] for d in band["nodes"].values() if d["kind"] in ("switch", "dx")}
    return out


def overrides_keys(
    cps: Sequence[railroad.Interlocking], by_level: Mapping[int, set[str]]
) -> dict[str, dict[str, list[str]]]:
    """control_points for plan_overrides.json's main_upper section: each control point lists the labels of its
    switches on its own level's band (both halves of a crossover there, one half when the other is on the
    other band), as the band prints them: a moved switch keeps its star ("223*"), which station bars match on."""
    cp_out = {}
    for cp in cps:
        have = by_level[cp.level]
        refs = []
        for s in cp.switches:
            mine = sorted(lb for lb in have if base(lb) == s)
            if not mine:
                raise MapError(f"{cp.name}: switch {s} is not on the level {cp.level} band")
            refs += mine
        cp_out[cp.name] = {"switches": refs}
    return cp_out


def xover_corners(number: str, corners: Mapping[str, str]) -> dict[str, str]:
    """{schematic leg: OS block} of a double crossover's four corner blocks, named by the Layout Editor corner each
    leg reaches (`corners`, {leg: corner}: dx_corners); see the module text."""
    if sorted(corners) != list("ABCD") or sorted(corners.values()) != list("ABCD"):
        raise MapError(f"double crossover {number}: legs to corners {corners} is not one corner per leg")
    return {leg: f"{OS_PREFIX}{number}{corner.lower()}" for leg, corner in sorted(corners.items())}


def dx_corners(bands: Bands, le_mod: ModuleType, page: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """{switch number: {schematic leg: Layout Editor corner}} of each double crossover on the main and upper bands,
    as the plugin draws it (le.double_corners; a band in the page's rotate_bands is turned)."""
    bdm = builder()
    out = {}
    for title, band, _ in bands:
        if not bdm.band_level(title):
            continue
        for n, d in band["nodes"].items():
            if d["kind"] == "dx":
                # rotate_bands lists the plugin's band keys (le_common.band_key), not levels
                turned = le_common.band_key(title) in page.get("rotate_bands", ())
                out[base(d["label"])] = le_mod.double_corners(band, n, turned)
    return out


def block_overrides() -> Path:
    """block_overrides.csv beside plan_overrides.json, as OVERRIDES is when called (a test may patch it): the one path
    every reader here takes for every kind of its rows (splits, track pieces, crossover halves)."""
    bdm = builder()
    return bdm.OVERRIDES.parent / block_override_rows.OVERRIDES_NAME


def helix_tracks() -> dict[str, Any]:
    """read_helix_tracks of OVERRIDES as it is when called (a test may patch it)."""
    bdm = builder()
    return read_helix_tracks(bdm.OVERRIDES)


class TrackNaming(NamedTuple):
    """named_tracks' names beside the rule: read_helix_tracks, hartlib.layout.track_names.owner_names (None: OVERRIDES')."""

    helix: Mapping[str, Mapping[str, str]] | None = None
    owner: Mapping[str, str] | None = None


def named_tracks(
    bands: Bands | None = None,
    joined: Joined | None = None,
    overrides: Mapping[str, Any] | None = None,
    naming: TrackNaming = TrackNaming(),
) -> list[Track]:
    """The track entries of the bands `overrides` names (default: the main and upper bands) with their names
    (block_layer.name_tracks: the name store's by the strands' IDs, a helix track's helix block, else the end-switch
    rule); the solved schematic's bands when none are given. MapError on a track up the helix whose one plan name is
    not a helix track's (each helix track is one block across levels, so both its pieces need the one name)."""
    bdm = builder()
    if bands is None:
        bands, joined, _corners = bdm.solve()
    if overrides is None:
        overrides = layer_files.read("plan_overrides", bdm.SHEET, bdm.OVERRIDES.parent)
    levels = band_levels(overrides)
    found = plan_tracks.tracks(bands, joined, dict.fromkeys(levels.values(), "H"), levels)
    _store_names(found, bands, joined, levels, strand_keys.NameStore(overrides, naming.owner, bdm.OVERRIDES.parent))
    _check_helix_names(found, helix_tracks() if naming.helix is None else naming.helix)
    block_layer.name_tracks(found)
    return found


def _store_names(
    found: Sequence[Track], bands: Bands, joined: Joined, levels: Levels, store: strand_keys.NameStore
) -> None:
    """Give each track of `found` its `names`, {(band index, strand): name}: the name store's for its strands on every
    band of `levels` (a track cut by a connector is one entry), looked up by their IDs, never the drawing's."""
    named: dict[tuple[str, int, str], str] = {}
    for bi, (title, band, _) in enumerate(bands):
        if title in levels:
            try:
                got = strand_keys.strand_names(bands, joined, bi, store)
            except strand_keys.LowerLevelMapError as exc:
                raise MapError(f"the track names of {title!r}: {exc}") from exc
            named |= {(edge_key(band["strands"][sid]["edge"]), bi, sid): nm for sid, nm in got.items()}
    for t in found:
        edges = {edge_key(bands[t["band"]][1]["strands"][sid]["edge"]) for sid in t["strands"]}
        t["names"] = {(bi, sid): nm for (edge, bi, sid), nm in named.items() if edge in edges}


def _check_helix_names(found: Sequence[Track], helix: Mapping[str, Any]) -> None:
    bad = []
    for t in found:
        names = sorted({block_layer.given_name(t, t["band"], sid) for sid in t["strands"]} - {""})
        if any(k == "helix" for k, _v in t["ends"]) and (len(names) != 1 or names[0] not in helix):
            bad.append(
                f"level {t['level']}: the track up the helix from Switch "
                f"{', '.join(v for k, v in t['ends'] if k == 'sw' and v)} has plan name(s) {names or 'none'}, "
                f"which is not a helix track of {HELIX_SOURCE.name} ({', '.join(sorted(helix))})"
            )
    if bad:
        raise MapError("; ".join(bad))


def split_edges(path: Path | None = None, found: list[Track] | None = None) -> dict[str, str]:
    """{plan edge: track name} of the main and upper tracks block_overrides.csv splits into two blocks at their
    turnback (the owner's choice, not a rule): each row's end switches resolved in `found` (tracks with names; default:
    the solved schematic's) at build time, so a renumbered switch moves its row with it."""
    found = named_tracks() if found is None else found
    return splits_of(found, builder().LEVELS, block_override_rows.read_overrides(path or block_overrides()))


def read_pins(
    path: Path | None = None,
    found: list[Track] | None = None,
    split: set[str] | None = None,
    ids: dict[str, str] | None = None,
) -> dict[str, inputs.Pin]:
    """device_map_inputs.read_pins over `found` (tracks with names; default named_tracks, the solved schematic's),
    `split` (default split_edges' names of `found`) and `ids` ({block id: name} of this build's tracks, for a pin given by
    id): the tracks its pins resolve against, which the readers do not solve."""
    found = named_tracks() if found is None else found
    return inputs.read_pins(path, found, set(split_edges(found=found).values()) if split is None else split, ids)


def half_blocks() -> dict[tuple[int, str], str]:
    """{(level, plan label of the half's switch): its OS block} of the main and upper crossover halves
    block_overrides.csv gives blocks of their own (kind crossover_half keyed by plan letter: (3, "211A"): OS Switch
    211a); plan_lengths, le_names, cats_panel, build_masts and device_map_plant read it, per desk block or mast row,
    so the file is read once for each path and version of it (a test may patch OVERRIDES or rewrite the file)."""
    path = block_overrides()
    return dict(_half_blocks_of(path, path.stat().st_mtime_ns))


@functools.lru_cache(maxsize=8)
def _half_blocks_of(path: Path, _version: int) -> tuple[tuple[tuple[int, str], str], ...]:
    """half_blocks of the block_overrides.csv at `path` as it was at `_version` (its mtime), as pairs."""
    rows = block_override_rows.read_block_overrides(path, ("crossover_half",))
    return tuple(
        ((int(r["level"]), f"{r['switch_a']}{r['half'].upper()}"), r["block"]) for r in rows if not r["switch_b"]
    )


def loop_halves(band: Band, split: Mapping[str, str] | None = None) -> dict[str, int]:
    """{strand id: 1 or 2} of each balloon loop and split track of a main or upper `band` (block_layer.loop_halves);
    `split`: split_edges (default: block_overrides.csv's)."""
    return block_layer.loop_halves(band, split_edges() if split is None else split, block_overrides().name)


def main_upper_layer(
    bands: Bands, found: list[Track], corners: dict[str, dict[str, str]], posts: Posts, overrides: Path | None = None
) -> block_layer.Layer:
    """The plugin's block layer of the main and upper levels, as mast_plan.plan reads it (`bands`, `cm`) and build()
    writes its rows, from their tracks `found`, the double crossovers' `corners` (corner_blocks_of), the home masts'
    `posts` (home_and_posts) and block_overrides.csv (`overrides`, default block_overrides())."""
    given = block_override_rows.read_overrides(overrides or block_overrides())
    return block_layer.layer(bands, found, builder().LEVELS, given, corners=corners, posts=posts, os_prefix=OS_PREFIX)


def lower_level_layer(
    bands: Bands, joined: Joined, exceptions: Path | None = None
) -> tuple[block_layer.Layer, int, list[Track]]:
    """(the plugin's block layer of the lower level band, its band index, its tracks): the one block process over the
    lower level's drawing and block_overrides.csv (`exceptions`, default block_overrides()), every kind of its rows
    from that one file."""
    bdm = builder()
    given = block_override_rows.read_overrides(exceptions or block_overrides())
    overrides = layer_files.read("plan_overrides", LOWER_LEVEL_SHEET, bdm.OVERRIDES.parent)
    levels = band_levels(overrides)
    found = named_tracks(bands, joined, overrides)
    try:
        cps = railroad.read_interlockings(CPS, (1,))
    except railroad.FactsError as exc:
        raise MapError(str(exc)) from exc
    cp_of = {s: r.name for r in cps for s in r.switches}
    _home, posts = home_and_posts(
        mast_inputs.drawn(bands, joined, found, levels),
        Rules(
            cp_of,
            mast_inputs.LONG_CM,
            split=frozenset(splits_of(found, levels, given).values()),
            no_train=railroad.no_train_pairs(cps),
            given=mast_exceptions(found, levels, given),
        ),
    )
    lay = block_layer.layer(bands, found, levels, given, posts=posts, os_prefix=OS_PREFIX)
    if len(lay.bands) != 1:
        raise MapError(f"the lower level is drawn on {len(lay.bands)} bands; its trial names need one")
    return lay, next(iter(lay.bands)), found


def home_and_posts(drawn: Drawn, rules: Rules) -> tuple[list[HomeMast], Posts]:
    """(mast_rule.home_masts of `drawn`'s levels, mast_rule.home_posts of them): the home masts stand where the track
    rule puts them, before any block is known, and the block layer reads where they stand (a link a mast faces from its
    own switch joins the OS block at its other end). One step for every level."""
    home = mast_rule.home_masts(drawn, rules)
    return home, mast_rule.home_posts(home)


def corner_blocks_of(bands: Bands, corners: Mapping[str, Mapping[str, str]] | None) -> dict[str, dict[str, str]]:
    """{switch: {schematic leg: corner block}} of each double crossover on the main and upper bands (xover_corners
    over `corners`, dx_corners). MapError on a double crossover with no corners given."""
    bdm = builder()
    corners = corners or {}
    dxs = {
        base(d["label"])
        for title, band, _ in bands
        if bdm.band_level(title)
        for d in band["nodes"].values()
        if d["kind"] == "dx"
    }
    if dxs - set(corners):
        raise MapError(f"double crossover {', '.join(sorted(dxs - set(corners), key=natural))}: no corners given")
    return {s: xover_corners(s, corners[s]) for s in dxs}


def check_helix_ends(
    bands: Bands, joined: Joined, found: Sequence[Track], helix: Mapping[str, Mapping[str, str]]
) -> None:
    """Stop unless each track up the helix ends at the switch plan_overrides.json gives it (level_switch, the label the
    drawing prints: 101, 125), so the file cannot give a helix track the other one's block."""
    if not helix:
        return
    want = {v["block"]: v["level_switch"] for v in helix.values()}
    bad = []
    for t in found:
        if not any(k == "helix" for k, _v in t["ends"]):
            continue
        labels = [end_label(bands, joined, t["band"], n) for (n, _p), (k, _v) in zip(t["legs"], t["ends"]) if k == "sw"]
        if t["name"] not in want or labels != [want[t["name"]]]:
            bad.append(
                f"{t['name']} runs from switch {', '.join(labels) or 'none'}, plan_overrides.json says "
                f"{want.get(t['name'], 'nothing')}"
            )
    drawn = {t["name"] for t in found}
    bad += [f"{b} is drawn on neither the main nor the upper band" for b in want if b not in drawn]
    if bad:
        raise MapError("helix tracks: " + "; ".join(bad))


def line_role(t: Track, half: int | None) -> str:
    """The role (hartlib.layout.devices.ROLES) of a line block of track entry `t`, from its ends (plan_tracks.end_ref: sw,
    helix, bumper), never its name: helix for a track up the helix, loop_half for a half of a balloon loop, spur for a
    switch at one end and a buffer stop at the other, track for a switch at each end (a split track's halves are track
    blocks, as the whole track would be). MapError, naming the track, on any other pair of ends."""
    kinds = sorted(k for k, _v in t["ends"])
    if "helix" in kinds:
        return "helix"
    if t["loop"]:
        if half is None:
            raise MapError(f"{t['name']}: a balloon loop is two blocks, one per half; this one has none")
        return "loop_half"
    if kinds == ["bumper", "sw"]:
        return "spur"
    if kinds == ["sw", "sw"]:
        return "track"
    raise MapError(
        f"{t['name']}: a line block ends at {' and '.join(kinds) or 'nothing'}; a track runs from a switch "
        "to a switch, a buffer stop or the helix"
    )
