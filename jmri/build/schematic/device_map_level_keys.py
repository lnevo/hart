"""Every level's trial keys; never import build_device_map at load (wiki/pipelines/schematic-panels.md)."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping

import block_layer
import id_pieces
import staging_device_map as sdm
from map_error import MapError
from plan_bands import Band, Bands, HelixEntry
from plan_tracks import Joined, Track
from staging_records import Ref
from device_map_inputs import Places
from device_map_staging_switches import WRITER, MasterRow
from hartlib.layout import device_ids, devices, railroad

natural = railroad.natural


def part_row(level: str, name: str, part: block_layer.Part, trial: str, device_id: str = "") -> MasterRow:
    """The master row of a part (block_layer.Layer.parts): a piece of track inside another block, part_of naming it,
    with no occupancy row or detector of its own (hartlib.layout.devices: role part). It is a JMRI block of its own on every
    level, its sensor its OS block's: main and upper's the Layout Editor build makes (assignment
    none here); staging_rows gives staging's their bean names (part_bean_names, assignment virtual). `device_id`: its
    block ID from the plan ends its trial name has (staging_keys, level_keys)."""
    t = part["track"]
    row = dict.fromkeys(devices.COLUMNS, "")
    row.update(
        level=level,
        layer="block",
        role="part",
        id=device_id,
        user_name=name,
        assignment="none",
        trial_name=trial,
        notes=f"a piece of the {t['cm']} cm track from Switch {' to Switch '.join(end_switches(t))}, part of "
        f"{part['part_of']} ({part['why']})",
        part_of=part["part_of"],
        written_by=WRITER,
    )
    row["description"] = devices.describe(row)
    return row


def end_switches(track: Track) -> list[str]:
    """The numbers of the switches at a track's ends, in number order (a track between two legs of one switch:
    once)."""
    sws = {v for k, v in track["ends"] if k == "sw"}
    if None in sws:
        raise MapError(f"a track with ends {track['ends']}: a switch end with no number")
    return sorted((v for v in sws if v is not None), key=natural)


def staging_trials(band: Band, lay: block_layer.Layer, bi: int) -> dict[str, str]:
    """{row name: trial_name} of staging's block rows in its drawing's keys (staging_device_map.placeholders: switch
    numbers and legs, which survive a new export): a row's OS placeholders, then its track pieces in strand order,
    each "Track <piece>" or, for the k-th of a piece's n rows from the piece's first end, "Track <piece> k/n"."""
    return staging_keys(band, lay, bi)[0]


def staging_keys(
    band: Band, lay: block_layer.Layer, bi: int, pins: Mapping[str, int] | None = None
) -> tuple[dict[str, str], dict[str, str]]:
    """({row name: trial_name} (staging_trials), {row name: device ID}) of staging's block rows, both from the same
    plan ends (hartlib.layout.device_ids): an OS block's ID is its switch's (staging_device_map.os_keys: os:<n>, or
    os:<n>:A-<end> of a crossover half), even when a piece of track lies inside it; any other row's is block: and
    its pieces' keys, in key order. MapError on a row that two switches' OS blocks share."""
    _turnouts, _os_ph, refs = sdm.placeholders(band)
    got: defaultdict[str, list[str]] = defaultdict(list)
    ids: dict[str, str] = {}
    bad: list[str] = []
    for n, (ph, oid) in sdm.os_keys(band).items():
        row = lay.bands[bi]["os"][n]
        got[row].append(ph)
        if ids.setdefault(row, oid) != oid:
            bad.append(f"{row} is the OS block of {ids[row]} and {oid}")
    counts = id_pieces.drawn(piece for piece, _rev in refs.values())
    for row, keys in piece_keys({bi: lay.rows[bi]}, {bi: refs}, {bi: set()}).items():
        got[row] += [ph for ph, _k in keys]
        if row not in ids:
            parts = id_pieces.pinned(
                [k for _ph, k in keys], counts, counts if pins is None else pins, f"staging block {row}"
            )
            ids[row] = device_ids.block_id(parts)
    if bad:
        raise MapError("staging OS blocks: " + "; ".join(bad))
    return {row: ", ".join(phs) for row, phs in got.items()}, ids


BandRows = Mapping[int, Mapping[str, list[str]]]  # {band index: {strand: [row, ...] from its first end]}
BandRefs = Mapping[int, Mapping[str, Ref]]  # {band index: {strand: (piece reference, against)}}


def piece_trials(rows: BandRows, refs: BandRefs, inside: Mapping[int, set[str]]) -> dict[str, list[str]]:
    """{row name: its track placeholders, in key order} of the layer rows of some bands (`rows`: {band index: {strand:
    [row, ...] from the strand's first end]}, block_layer.Layer.rows), each strand keyed by `refs` ({band index:
    staging_device_map.piece_refs or band_refs}): "Track <piece>", or "Track <piece> k/n" for the k-th of its n rows
    from the piece's first end (staging_device_map.strand_placeholders, the rule every reader keys by). A strand whose
    rows are all in `inside` ({band index: OS blocks}) is inside a crossover and keyed by its OS block's own
    placeholder, not here. One grammar for every level; a key drawn on two bands (a track cut by a
    connector) is listed once. MapError on a strand with rows but no key."""
    return {row: [ph for ph, _k in keys] for row, keys in piece_keys(rows, refs, inside).items()}


def piece_keys(rows: BandRows, refs: BandRefs, inside: Mapping[int, set[str]]) -> dict[str, list[tuple[str, str]]]:
    """{row name: [(track placeholder, device-ID part)], in placeholder key order}: piece_trials' placeholders, each
    with the ID part of the same piece, k and n (staging_device_map.strand_ids, hartlib.layout.device_ids.strand_key)."""
    got: defaultdict[str, dict[str, str]] = defaultdict(dict)
    for bi, band_rows in rows.items():
        for sid, names in band_rows.items():
            if set(names) <= inside[bi]:
                continue
            if sid not in refs[bi]:
                raise MapError(
                    f"strand {sid} of band {bi} has blocks {names} but no piece key (staging_device_map.piece_refs)"
                )
            ref = refs[bi][sid]
            for row, key, part in zip(names, sdm.strand_placeholders(ref, len(names)), sdm.strand_ids(ref, len(names))):
                got[row][key] = part
    return {row: sorted(phs.items(), key=lambda kv: natural(kv[0])) for row, phs in got.items()}


def level_trials(bands: Bands, joined: Joined, lay: block_layer.Layer) -> dict[str, str]:
    """{row name: trial_name} of the main and upper track, half and part rows of `lay` (main_upper_layer), in the
    switch-and-leg keys staging's rows have (piece_trials over staging_device_map.band_refs), which survive a new
    export. A strand inside a crossover is its OS block's ("OS Switch <n>", written by os_rows)."""
    return level_keys(bands, joined, lay)[0]


def level_keys(
    bands: Bands, joined: Joined, lay: block_layer.Layer, pins: Mapping[str, int] | None = None
) -> tuple[dict[str, str], dict[str, str]]:
    """({row name: trial_name} (level_trials), {row name: device ID}) of the main and upper track, half and part rows
    of `lay`, both from the same plan ends: the ID is block: and the row's pieces' keys (hartlib.layout.device_ids)."""
    try:
        refs = {bi: sdm.band_refs(bands, joined, bi) for bi in lay.rows}
    except sdm.StagingMapError as exc:
        raise MapError(str(exc)) from exc
    inside = {bi: set(b["os"].values()) for bi, b in lay.bands.items()}
    keys = piece_keys(lay.rows, refs, inside)
    counts = id_pieces.drawn(piece for r in refs.values() for piece, _rev in r.values())
    return (
        {row: ", ".join(ph for ph, _k in ks) for row, ks in keys.items()},
        {
            row: device_ids.block_id(
                id_pieces.pinned([k for _ph, k in ks], counts, counts if pins is None else pins, f"block {row}")
            )
            for row, ks in keys.items()
        },
    )


def helix_ends(helix: Mapping[str, HelixEntry]) -> dict[str, set[str]]:
    """{helix block: its two end switches, staging's and the main or upper one's number} (`helix`:
    read_helix_tracks): a helix block is one block across the levels, so each level's row of it has both ends.
    MapError on a level switch that does not start with its number."""
    out: dict[str, set[str]] = {}
    for plan, h in helix.items():
        m = re.match(r"\d+", h["level_switch"])
        if m is None:
            raise MapError(f"helix track {plan}: level_switch {h['level_switch']!r} is no switch number")
        out[h["block"]] = {h["staging_switch"], m.group(0)}
    return out


def line_cp(
    block: str, level: str | int, track: Track, places: Places, helix_ends: Mapping[str, set[str]] | None = None
) -> str:
    """The cp of the level `level` row of a line block (devices.LINE_ROLES) on `track` (a mast_rule track: its
    `ends`; a helix block's ends from `helix_ends` too, which its drawing on one level does not reach): the places of
    the switches at its two ends and the stations whose `tracks` name it, each once, joined by railroad.DEVICE_LIST
    (a block in none: empty). The row's own level's places come first, then the nearer levels' (a helix block's main
    and upper rows read "CP 127;Princess", its staging row "Princess;CP 127"), each level's in Places.order: a reader
    that wants one place takes the first."""
    sws = set(end_switches(track)) | (helix_ends or {}).get(block, set())
    got = {p for v in sws for p in places.of.get(v, ())} | set(places.tracks.get(block, ()))
    return railroad.DEVICE_LIST.join(sorted(got, key=lambda p: (abs(places.level[p] - int(level)), places.order[p])))
