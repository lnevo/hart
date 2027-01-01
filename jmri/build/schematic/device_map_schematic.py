"""The drawing as the device map reads it (build_device_map.py): its tracks with their names (named_tracks), the
owner's block splits (split_tracks, split_edges), its balloon loop halves, its block layers and home masts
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
import block_layer  # noqa: E402  the one block process for every level
import device_map_inputs as inputs  # noqa: E402  read_pins, which this gives its tracks
import le_common  # noqa: E402  band_key: the plugin's key for a band, which rotate_bands lists
import mast_plan  # noqa: E402  the one mast process for every level
import block_override_rows  # noqa: E402  read_block_splits
import mast_rule  # noqa: E402  running_tracks
from device_map_inputs import CPS, LOWER_LEVEL_SHEET  # noqa: E402
from map_error import MapError  # noqa: E402
from mast_rule import HomeMast  # noqa: E402
from block_layer import Runs  # noqa: E402
from plan_bands import band_levels, read_helix_tracks  # noqa: E402
from schematic.plan_tracks import Band, Bands, Joined, Track, end_label  # noqa: E402
from hartlib.layout import layer_files, railroad  # noqa: E402

base = railroad.switch_number
natural = railroad.natural
Posts = dict[tuple[int, str, str], str]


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
    return {leg: f"OS Switch {number}{corner.lower()}" for leg, corner in sorted(corners.items())}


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
    return block_layer.overrides_path(bdm.OVERRIDES.parent)


def helix_tracks() -> dict[str, Any]:
    """read_helix_tracks of OVERRIDES as it is when called (a test may patch it)."""
    bdm = builder()
    return read_helix_tracks(bdm.OVERRIDES)


def split_tracks(path: Path | None = None, found: list[Track] | None = None) -> set[str]:
    """The main and upper track names block_overrides.csv splits into two blocks at their turnback (the owner's choice,
    not a rule: block_override_rows.read_block_splits): each row's end switches resolved to the generated name in `found` (tracks
    with names; default: the solved schematic's) at build time, so a renumbered switch moves its row with it."""
    bdm = builder()
    return block_override_rows.read_block_splits(
        path or block_overrides(), named_tracks() if found is None else found, bdm.LEVELS
    )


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
    (block_layer.tracks and name_tracks: the name store's by the strands' IDs, a helix track's helix block, else the
    end-switch rule); the solved schematic's bands when none are given."""
    bdm = builder()
    if bands is None:
        bands, joined, _runs, _corners = bdm.solve()
    if overrides is None:
        overrides = layer_files.read("plan_overrides", bdm.SHEET, bdm.OVERRIDES.parent)
    found = block_layer.tracks(
        bands, joined, band_levels(overrides), block_layer.NameSource(bdm.OVERRIDES.parent, naming.owner)
    )
    block_layer.name_tracks(found, helix_tracks() if naming.helix is None else naming.helix)
    return found


def split_edges(path: Path | None = None, found: list[Track] | None = None) -> dict[str, str]:
    """{plan edge: track name} of the main and upper split tracks (block_layer.split_edges over block_overrides.csv):
    each name resolved to the one plan edge its track is drawn on, in `found` (tracks with names; default: the solved
    schematic's), at build time. Stops on a name no track has, or a track drawn on more than one plan edge (a split
    needs one track folded at one turnback)."""
    bdm = builder()
    found = named_tracks() if found is None else found
    # a block_overrides.csv with no main or upper split gives no drawing key: no splits
    return block_layer.split_edges(found, bdm.LEVELS, path or block_overrides(), bdm.OVERRIDES.parent).get(
        bdm.SHEET, {}
    )


def read_pins(
    path: Path | None = None,
    found: list[Track] | None = None,
    split: set[str] | None = None,
    ids: dict[str, str] | None = None,
) -> dict[str, inputs.Pin]:
    """device_map_inputs.read_pins over `found` (tracks with names; default named_tracks, the solved schematic's),
    `split` (default split_tracks of `found`) and `ids` ({block id: name} of this build's tracks, for a pin given by
    id): the tracks its pins resolve against, which the readers do not solve."""
    found = named_tracks() if found is None else found
    return inputs.read_pins(path, found, split_tracks(found=found) if split is None else split, ids)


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


def loop_halves(band: Band, runs: Runs, split: Mapping[str, str] | None = None) -> dict[str, int]:
    """{strand id: 1 or 2} of each balloon loop and split track of a main or upper `band` (block_layer.loop_halves);
    `split`: split_edges (default: block_overrides.csv's)."""
    return block_layer.loop_halves(band, runs, split_edges() if split is None else split, block_overrides().name)


class LayerMarks(NamedTuple):
    """main_upper_layer's split_edges, double crossover corner blocks and home mast posts (home_and_posts)."""

    split_map: dict[str, str]
    corner_blocks: dict[str, dict[str, str]]
    posts: Posts


def main_upper_layer(
    bands: Bands, runs: Runs, found: list[Track], marks: LayerMarks, overrides: Path | None = None
) -> block_layer.Layer:
    """block_layer.layer of the main and upper levels, as mast_plan.plan reads it (`bands`, `cm`) and build() writes
    its rows: `marks` and block_overrides.csv. One block per track, a balloon
    loop or split track in two halves (half 1 at the lower-numbered switch; each half's length is half the track's), a
    crossover's inside its switch's OS block, a link (under block_layer.LINK_CM between two switches) a part of an OS
    block; an OS block counts 0 cm (the boundary is at the switch's leg). `overrides`: block_overrides.csv's path
    (default block_overrides()), the file the split map was read from too."""
    bdm = builder()
    given = block_layer.Given(
        {bdm.SHEET: marks.split_map},
        block_layer.read_exceptions(found, bands, bdm.LEVELS, overrides or block_overrides()),
        corners=marks.corner_blocks,
        posts=marks.posts,
        data=bdm.OVERRIDES.parent,
    )
    return block_layer.layer(bands, runs, found, bdm.LEVELS, given)


def lower_level_layer(
    bands: Bands, joined: Joined, runs: Runs, exceptions: Path | None = None
) -> tuple[block_layer.Layer, int, list[Track]]:
    """(block_layer.layer of the lower level band, its band index, its tracks): the one block process over the lower
    level's drawing and block_overrides.csv (`exceptions`, default block_overrides()), every kind of its rows from that
    one file."""
    bdm = builder()
    exceptions = exceptions or block_overrides()
    overrides = layer_files.read("plan_overrides", LOWER_LEVEL_SHEET, bdm.OVERRIDES.parent)
    levels = band_levels(overrides)
    found = named_tracks(bands, joined, overrides)
    try:
        cps = railroad.read_interlockings(CPS, (1,))
    except railroad.FactsError as exc:
        raise MapError(str(exc)) from exc
    cp_of = {s: r.name for r in cps for s in r.switches}
    _home, posts = home_and_posts(
        mast_plan.Drawn(bands, joined, found, levels),
        mast_plan.HomeRules(
            cp_of, None, block_override_rows.read_block_splits(exceptions, found, levels), railroad.no_train_pairs(cps)
        ),
    )
    split = block_layer.split_edges(found, levels, exceptions, bdm.OVERRIDES.parent)
    given = block_layer.Given(
        split, block_layer.read_exceptions(found, bands, levels, exceptions), posts=posts, data=bdm.OVERRIDES.parent
    )
    lay = block_layer.layer(bands, runs, found, levels, given)
    if len(lay.bands) != 1:
        raise MapError(f"the lower level is drawn on {len(lay.bands)} bands; its trial names need one")
    return lay, next(iter(lay.bands)), found


def home_and_posts(drawn: mast_plan.Drawn, rules: mast_plan.HomeRules) -> tuple[list[HomeMast], Posts]:
    """(mast_plan.home_masts of `drawn`'s levels, mast_plan.home_posts of them): the home masts stand where the track
    rule puts them, before any block is known, and the block layer reads where they stand (a link a mast faces from its
    own switch joins the OS block at its other end). One step for every level."""
    home = mast_plan.home_masts(drawn, rules, mast_rule.running_tracks(drawn.bands, drawn.found, rules.cp_of))
    return home, mast_plan.home_posts(home)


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
