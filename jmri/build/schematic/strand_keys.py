from __future__ import annotations

import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("jmri/build/schematic")
import le_common as lc
import le_names as ln
import publish_draft as pd
from hartlib.layout import device_ids, layer_files, track_names
from schematic import plan_tracks
from schematic.plan_tracks import Band, Bands, Joined, Leg
from strand_records import Beyond, Ref, LowerLevelMapError

SHEET = "lower"  # the lower level's section of the layer files (plan_overrides.json, signals.json)
TRACK_RE = re.compile(r"Track (\S+?(?: #\d+)?)(?: (\d+)/(\d+))?")  # a track by its piece (piece_refs), k-th of n blocks


class NameStore(NamedTuple):
    section: Mapping[str, Any]
    owner: Mapping[tuple[str, str], str] | None = None
    data: Path | None = None


def crossover_halves(band: Band) -> dict[str, str]:
    """{node: other half} for each switch that is half of a single crossover (two switches of one label joined C to C,
    build_layout_le.crossover_strands)."""
    out: dict[str, str] = {}
    for sid in ln.crossover_strands(band):
        u, v = band["strands"][sid]["src"][0], band["strands"][sid]["dst"][0]
        out[u], out[v] = v, u
    return out


def end_key(band: Band, end: Leg, beyond: Beyond | None = None) -> str:
    """A run's end (node, port) by what survives a new export: a switch's label and leg ("17C", "121AB", a double
    crossover's "225D"), "helix" for a helix end, the far side's key for a connector (`beyond`: a function of the end,
    band_refs), "end" for any other track end (a bumper). LowerLevelMapError on a connector with no `beyond`."""
    d = band["nodes"][end[0]]
    if d["kind"] in ("switch", "dx"):
        return f"{lc.bare(d.get('label'))}{end[1]}"
    if d.get("sub") == "helix":
        return "helix"
    if d.get("sub") == "link":
        if beyond is None:
            raise LowerLevelMapError(f"connector {end[0]}: a run ends at it, and nothing says what is beyond it")
        return beyond(end)
    return "end"


def band_refs(bands: Bands, joined: Joined, bi: int) -> dict[str, Ref]:
    """piece_refs of band `bi` of `bands` (the solved schematic), a run that ends at a connector keyed by the switch
    and leg where the run beyond it, on the band `joined` (the plugin's partners: {(band, node): (band, node)}) gives,
    ends: one track cut by a connector has one key on both bands. LowerLevelMapError on a connector `joined` does not
    pair, or one whose run beyond ends at another connector."""

    def beyond(end: Leg) -> str:
        if (bi, end[0]) not in joined:
            raise LowerLevelMapError(f"{bands[bi][0]}: connector {end[0]} is joined to no other band")
        bj, m = joined[(bi, end[0])]
        other = bands[bj][1]
        for start, _chain, stop in plan_tracks.runs(other):
            far = stop if start[0] == m else start if stop[0] == m else None
            if far is not None:
                if other["nodes"][far[0]].get("sub") == "link":
                    raise LowerLevelMapError(f"{bands[bj][0]}: the run from connector {m} ends at another connector")
                return end_key(other, far)
        raise LowerLevelMapError(f"{bands[bj][0]}: no run reaches connector {m}")

    return piece_refs(bands[bi][1], beyond)


def strand_names(bands: Bands, joined: Joined, bi: int, store: NameStore) -> dict[str, str]:
    """{strand id: its track's name, without "Track "} of every strand of band `bi` the name store names, looked up
    by the strand's ID part (band_refs) in hartlib.layout.track_names (piece_names over `store.section`, the hand plan_overrides
    section of the band's drawing; `store.owner`, owner_names of `store.data`, default publish_draft.DATA), never read off the
    drawing. A strand of no named track has none."""
    return _names_by_ref(band_refs(bands, joined, bi), store, bands[bi][0])


def lower_level_names(
    band: Band, data: Path, section: Mapping[str, Any] | None = None, owner: Mapping[tuple[str, str], str] | None = None
) -> dict[str, str]:
    """strand_names of the lower level band alone (`band`, no connector: piece_refs), from the schematic folder `data`
    the band was solved from: the lower level's hand section there (`section`, default) and the owner rows beside it
    (`owner`, default)."""
    if section is None:
        try:
            section = layer_files.read("plan_overrides", SHEET, data)
        except layer_files.LayerFileError as exc:
            raise LowerLevelMapError(str(exc)) from exc
    return _names_by_ref(piece_refs(band), NameStore(section, owner, data), "lower level")


def _names_by_ref(refs: Mapping[str, Ref], store: NameStore, where: str) -> dict[str, str]:
    """{strand id: its track's name} of each strand of `refs` whose piece the name store names
    (track_names.piece_names); LowerLevelMapError naming `where` when the names do not read."""
    section, owner, data = store
    try:
        got = track_names.piece_names(
            section, {piece for piece, _rev in refs.values()}, owner, pd.DATA if data is None else data
        )
    except track_names.TrackNameError as exc:
        raise LowerLevelMapError(f"{where}: {exc}") from exc
    return {sid: got[piece] for sid, (piece, _rev) in refs.items() if piece in got}


def piece_refs(band: Band, beyond: Beyond | None = None) -> dict[str, Ref]:
    """{strand id: (its piece reference, whether the strand runs against it)} of every strand of `band` outside a
    lower-level-style single crossover (two switches of one label joined C to C; their insides carry no blocks):
    "<end>-<end>" of its run (end_key, the lower first; `beyond` keys a connector end, band_refs) and " #<i>" when the
    run has several pieces. Stops when two runs share ends, which could not be told apart."""
    out: dict[str, Ref] = {}
    seen: dict[str, str] = {}
    for start, chain, stop in plan_tracks.runs(band, ln.crossover_strands(band)):
        a, b = end_key(band, start, beyond), end_key(band, stop, beyond)
        flip = track_names.end_order(b) < track_names.end_order(a)
        run = f"{b}-{a}" if flip else f"{a}-{b}"
        if run in seen:
            raise LowerLevelMapError(f"tracks {seen[run]} and {chain[0][0]} both run {run}: name them apart")
        seen[run] = chain[0][0]
        pieces = chain[::-1] if flip else chain
        for i, (sid, rev) in enumerate(pieces, 1):
            out[sid] = (run if len(pieces) == 1 else f"{run} #{i}", rev != flip)
    return out


def placeholders(band: Band) -> tuple[dict[str, str], dict[str, str], dict[str, Ref]]:
    """({switch node: turnout placeholder}, {switch node: OS placeholder}, {strand id: (piece reference, reversed)})
    of the lower level band (piece_refs). Inner crossover strands carry none (the plugin draws them inside the
    crossover). A crossover half is told apart by where the run from its leg A goes."""
    refs = piece_refs(band)
    turnouts = {n: f"Switch {label}" for n, (label, _half) in _switch_halves(band).items()}
    os_ = {n: ph for n, (ph, _id) in os_keys(band).items()}
    return turnouts, os_, refs


def os_keys(band: Band) -> dict[str, tuple[str, str]]:
    """{switch node: (its OS placeholder, its OS block's device ID)} of the lower level band: "OS Switch <n>" and
    os:<n> of a plain switch; "OS <n> A-<end>" and os:<n>:A-<end> of a crossover half, by where the run from its leg
    A goes (hartlib.layout.device_ids: the plan has no corner letter for a lower level half)."""
    out: dict[str, tuple[str, str]] = {}
    for n, (label, half) in _switch_halves(band).items():
        out[n] = (
            (f"OS {label} A-{half}", device_ids.os_id(label, f"A-{half}"))
            if half
            else (f"OS Switch {label}", device_ids.os_id(label))
        )
    if len({ph for ph, _id in out.values()}) != len(out):
        raise LowerLevelMapError(f"two crossover halves have one key: {sorted(ph for ph, _id in out.values())}")
    return out


def _switch_halves(band: Band) -> dict[str, tuple[str, str]]:
    """{switch node: (its label, the end its leg A runs to when it is a crossover half, else "")}."""
    halves = crossover_halves(band)
    leg_a: dict[tuple[str, str], str] = {}
    for start, _chain, stop in plan_tracks.runs(band, ln.crossover_strands(band)):
        leg_a[tuple(start)], leg_a[tuple(stop)] = end_key(band, stop), end_key(band, start)
    out: dict[str, tuple[str, str]] = {}
    for n, d in sorted(band["nodes"].items()):
        if d["kind"] == "dx":
            raise LowerLevelMapError(
                f"lower level switch {d.get('label')}: a double crossover, which the lower level has none of"
            )
        if d["kind"] != "switch":
            continue
        label = lc.bare(d.get("label"))
        if not re.fullmatch(r"\d+", label or ""):
            raise LowerLevelMapError(f"lower level switch node {n}: label {d.get('label')!r} is no switch number")
        if n in halves and (n, "A") not in leg_a:
            raise LowerLevelMapError(f"crossover half {label} at {n}: no run leaves its leg A to tell it apart by")
        out[n] = (label, leg_a[(n, "A")] if n in halves else "")
    return out


def track_placeholder(piece: str, k: int, count: int) -> str:
    """The trial key of the k-th of a piece's `count` blocks ("Track 5C-7B", or "Track 5C-7B 1/2" of two)."""
    return f"Track {piece}" if count == 1 else f"Track {piece} {k}/{count}"


def strand_placeholders(ref: Ref, count: int = 1) -> list[str]:
    """The trial keys of a strand's `count` blocks, from the strand's first end as drawn: `ref` is its (piece, whether
    it runs against the piece) from piece_refs or band_refs, and the k-th of n blocks is counted from the piece's
    first end (track_placeholder). The one rule the writer (build_device_map.piece_trials) and every reader key a
    strand by. ValueError on a count under 1."""
    if count < 1:
        raise ValueError(f"a strand carries at least one block, not {count}")
    piece, against = ref
    keys = [track_placeholder(piece, k, count) for k in range(1, count + 1)]
    return keys[::-1] if against else keys


def strand_ids(ref: Ref, count: int = 1) -> list[str]:
    """The device-ID parts (hartlib.layout.device_ids.strand_key) of a strand's `count` blocks, in the order
    strand_placeholders gives their keys: the same piece, k and n."""
    if count < 1:
        raise ValueError(f"a strand carries at least one block, not {count}")
    piece, against = ref
    keys = [device_ids.strand_key(piece, k, count) for k in range(1, count + 1)]
    return keys[::-1] if against else keys


def piece_of(key: str) -> tuple[str, int, int]:
    """(piece, k, n) of a track trial key ("Track 37C-39C #2 1/2" -> ("37C-39C #2", 1, 2); one block: k = n = 1).
    LowerLevelMapError on a key that is no track key."""
    m = TRACK_RE.fullmatch(key)
    if not m:
        raise LowerLevelMapError(f"{key!r} is no track trial key (Track <end>-<end>[ #i][ k/n])")
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m.group(2) else (m.group(1), 1, 1)
