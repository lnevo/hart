#!/usr/bin/env hart-python
"""Build the www layout index from live repo data.

    python3 jmri/build/site/build_layout_index.py          # render the PNG, stamp it, write the local JSON
    python3 jmri/build/site/build_layout_index.py --check  # build in memory; exit 1 if a check fails

Uses the same LE geometry + overview transform as jmri/layouts/hart/scripts/render_le_layout.py
so hotspot pixels align with assets/layout/HART_le_schematic.png.

www/data/layout-index.json is built where it is used, not committed (ADR-036): the site build
(prepare_site.py, through site_package.py) and the local preview (serve_portal.py, when it starts) call
index_text(). The PNG stays committed; it carries the hash of what it is drawn from (png_stamp.py), so --check
finds a PNG that needs re-rendering without drawing it.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import NamedTuple, TypedDict

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import devices as device_master  # noqa: E402
from hartlib.layout import names, railroad_facts  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.core import paths as core_paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402

hartlib.root.use("jmri/build/site")
import png_stamp  # noqa: E402

PORTAL = hartlib.root.REPO_ROOT / "www"
ROOT = paths.REPO_ROOT

PANEL = paths.TABLES_XML
NAMES = device_master.MASTER
STATIONS = paths.LAYOUT_DATA / "schematic" / "stations.csv"  # its desk areas, with switches.csv: station_group_rows
OUT_JSON = PORTAL / "data/layout-index.json"
SCHEMATIC = PORTAL / "assets/layout/HART_le_schematic.png"
RENDER = paths.LAYOUT_SCRIPTS / "render_le_layout.py"
# the renderer's parts, which it imports from beside it (render_le_layout.SOURCES): hashed with it into the PNG's stamp
RENDER_PARTS = (paths.LAYOUT_SCRIPTS / "render_le_geometry.py", paths.LAYOUT_SCRIPTS / "render_le_draw.py")

PAD = 34
TOP = 78
TARGET_W = 2000
BUILD = "python3 jmri/build/site/build_layout_index.py"


class LayoutIndexError(Exception):
    """The layout index cannot be built, or what was built fails a check; the message says why."""


class NameRecord(TypedDict, total=False):
    """A row of the device master, as the index joins it ({} when a device has none)."""

    current: str
    proposed: str
    cp: str
    hardware: str
    comment: str


class Device(TypedDict, total=False):
    """A layout device read from tables.xml ({} when a name has none)."""

    kind: str
    userName: str
    mqtt: str  # its MQTT address, "" for internal hardware
    comment: str


class Item(TypedDict):
    """One entry of layout-index.json; x and y are None for a device the panel does not draw."""

    id: str
    kind: str
    x: float | None
    y: float | None
    systemName: str
    publicName: str
    cp: str
    hardware: str
    mqtt: str
    comment: str
    block: str


def load_render_mod() -> ModuleType:
    spec = importlib.util.spec_from_file_location("render_le_layout", RENDER)
    if spec is None or spec.loader is None:
        raise LayoutIndexError(f"cannot load {RENDER}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def switch_area(row: device_master.MasterRow, areas: Sequence[tuple[str, str]]) -> str:
    """The places of a main level device: the stations of stations.csv that hold its switch (a mast's switch, or the
    ones its name gives: Track 101-103), as the lower level goes by desk area, ";" between. Its control points are numbers until the owner names
    them, and a hand-thrown switch is in none."""
    numbers = [row.switch] if row.switch else re.findall(r"\b1\d\d\b", row.user_name)
    return ";".join(dict.fromkeys(cp for n in numbers if (cp := cp_for(f"Switch {n}", areas, ""))))


def load_names(path: Path) -> tuple[dict[str, NameRecord], dict[str, NameRecord]]:
    """({system name: record}, {user name: record}) of the device master's rows, every level: its user name
    (current and proposed, as the page keys them), cp, system name (hardware) and JMRI comment
    (hartlib.layout.devices.comment_of)."""
    by_hw: dict[str, NameRecord] = {}
    by_name: dict[str, NameRecord] = {}
    areas = load_cps(STATIONS)
    for row in device_master.load(path):
        rec: NameRecord = {
            "current": row.user_name,
            "proposed": row.user_name,
            "cp": device_master.place(row) if row.level_cell == railroad_facts.LOWER_LEVEL else switch_area(row, areas),
            "hardware": row.system_name,
            "comment": device_master.comment_of(row),
        }
        if row.system_name:
            by_hw.setdefault(row.system_name, rec)
        by_name.setdefault(row.user_name, rec)
    return by_hw, by_name


ADDRESS = re.compile(r"^(?:M2[ST]|IH)(\d+)$")  # hardware systems whose number is an MQTT address


def node_comment(el: ET.Element) -> bool:
    # "Node: ..." first, or after a wired head's place ("Plane | Switch 5 | Node: 4 ...")
    return re.search(r"(?:^| \| )Node: ", tables.text(el, "comment")) is not None


def add_device(out: dict[str, Device], el: ET.Element, kind: str) -> None:
    sn = tables.system_name(el)
    m = ADDRESS.match(sn)
    out[sn] = {
        "kind": kind,
        "userName": tables.user_name(el),
        "mqtt": m.group(1) if m else "",
        "comment": tables.text(el, "comment"),
    }


def add_sensors(root: ET.Element, out: dict[str, Device]) -> dict[str, str]:
    """The MQTT occupancy and feedback sensors; returns occupancy sensor user name or system name -> MQTT address
    ("" for internal sensors)."""
    detectors: dict[str, str] = {}
    for el in tables.sensors(root):
        sn = tables.system_name(el)
        m = ADDRESS.match(sn)
        number = m.group(1) if m else ""
        detectors[sn] = detectors[tables.user_name(el)] = number
        if m and sn.startswith("M2S") and node_comment(el):
            add_device(out, el, "occupancy" if "Block:" in tables.text(el, "comment") else "feedback")
    return detectors


def add_turnouts(root: ET.Element, out: dict[str, Device]) -> dict[str, str]:
    """The MQTT turnouts and the DCC mirror ones; returns each mirror's "Node: n Turnout: k" text."""
    pair: dict[str, str] = {}
    for el in tables.turnouts(root):
        sn = tables.system_name(el)
        if sn.startswith("M2T"):
            add_device(out, el, "turnout")
        elif sn.startswith("MTT"):
            add_device(out, el, "lcc turnout")
            pair[sn] = names.first_group(tables.text(el, "comment"))
    return pair


def add_signals(root: ET.Element, out: dict[str, Device]) -> None:
    for el in tables.signal_heads(root):
        if tables.system_name(el).startswith("IH") and node_comment(el):
            add_device(out, el, "signal head")
    for el in tables.masts(root):
        add_device(out, el, "signal mast")


def add_blocks(
    root: ET.Element, out: dict[str, Device], detectors: dict[str, str], master: device_master.Index
) -> None:
    for el in tables.blocks(root):
        if tables.text(el, "comment").startswith("Hidden"):
            continue
        # its kind is its device-master role, never its name (hand-off row 8)
        # a device not on the layout yet (no level, no role: its beans come from its jmri_bean) is a plain block
        name = tables.user_name(el)
        add_device(out, el, "block" if master.is_unplaced("block", name) or not master.is_os(name) else "os block")
        out[tables.system_name(el)]["mqtt"] = detectors.get(tables.text(el, "occupancysensor"), "")


def address_order(out: dict[str, Device], pair: dict[str, str]) -> dict[str, Device]:
    """Address order (node, port), a block or DCC mirror after its sensor or turnout, masts last."""
    turnout_at = {names.first_group(d["comment"]): d["mqtt"] for sn, d in out.items() if sn.startswith("M2T")}

    def key(entry: tuple[str, Device]) -> tuple[int, bool, bool]:
        sn, d = entry
        addr = d["mqtt"] or turnout_at.get(pair.get(sn, ""), "")
        late = sn in pair or d["kind"] in ("block", "os block")
        return (int(addr) if addr.isdigit() else 10**9, late, not sn.startswith("IB:AUTO"))

    return dict(sorted(out.items(), key=key))


def load_devices(path: Path = PANEL, master_files: device_master.Files | None = None) -> dict[str, Device]:
    """Device rows read from tables.xml: system name -> {kind, userName, mqtt, comment}. A block's kind is its row's
    role in the device master (`master_files`, the repo's when None), never its name.

    Covers the layout hardware only: MQTT occupancy and feedback sensors, turnouts
    (MQTT and the DCC mirror), signal heads, signal masts, and the detected track blocks
    (not the hidden throat blocks). Internal lamps, lever and CTC sensors are left out.
    """
    root = tables.read(path)
    master = device_master.index(master_files)
    out: dict[str, Device] = {}
    detectors = add_sensors(root, out)
    pair = add_turnouts(root, out)
    add_signals(root, out)
    add_blocks(root, out, detectors, master)
    return address_order(out, pair)


def load_cps(path: Path, switches: Path = paths.LAYOUT_DATA / "switches.csv") -> list[tuple[str, str]]:
    """(OS block number, control point) pairs, e.g. ("23a", "East End"), from the desk areas of stations.csv, every
    level's (the lower level's only so far; a switch number is unique railroad-wide, so the levels cannot mix)."""
    pairs = []
    for row in railroad_facts.station_group_rows(path, switches):
        for part in row["switches"].split(","):
            if part:
                pairs.append((part, row["cp_name"]))
    return pairs


def cp_for(public: str, pairs: Sequence[tuple[str, str]], fallback: str) -> str:
    """The control point of a switch: its device master place, else the desk area whose switch list names it."""
    if fallback:
        return fallback
    bare = public.replace("Switch ", "").strip()
    return next((cp for token, cp in pairs if token == bare), "")


class Overview(NamedTuple):
    """Panel coordinates to pixels on the schematic, as render_le_layout.render_view draws its overview
    (xmin=None)."""

    bx0: float
    by0: float
    scale: float
    width: int
    height: int

    def x(self, v: float) -> float:
        return PAD + (v - self.bx0) * self.scale

    def y(self, v: float) -> float:
        return TOP + (v - self.by0) * self.scale


def overview_xy(
    turnouts: Sequence[dict], segs: Sequence[tuple], signals: Sequence[dict], stations: Sequence[dict]
) -> Overview:
    """The overview window around every turnout, track segment, signal and station label."""
    pts = []
    for a, b, _m, _bl in segs:
        pts += [a, b]
    for t in turnouts:
        pts.append(t["cen"])
    for s in signals:
        pts.append((s["x"], s["y"]))
    for s in stations:
        pts.append((s["x"], s["y"]))
    if not pts:
        raise LayoutIndexError(f"no geometry in {PANEL}")
    bx0 = min(p[0] for p in pts) - PAD
    bx1 = max(p[0] for p in pts) + PAD
    by0 = min(p[1] for p in pts) - PAD
    by1 = max(p[1] for p in pts) + PAD
    scale = max((TARGET_W - 2 * PAD) / (bx1 - bx0), 1.0)
    return Overview(bx0, by0, scale, int((bx1 - bx0) * scale + 2 * PAD), int((by1 - by0) * scale + TOP + PAD))


def refresh_schematic() -> None:
    SCHEMATIC.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(RENDER), str(PANEL), str(SCHEMATIC)]
    print("render:", " ".join(cmd))
    # a failed render must stop the run: the stamp records the render inputs, so --check would pass on an old PNG
    if subprocess.run(cmd).returncode:
        raise LayoutIndexError(f"render failed: {RENDER.name} {PANEL}")


def render_inputs_sha256(geometry: object) -> str:
    """What the schematic PNG is drawn from: the panel geometry the renderer reads, and the renderer with its parts.

    Recorded in the PNG (png_stamp) and the JSON so --check finds a PNG that needs re-rendering without drawing it
    (the renderer's fonts differ by machine, so its pixels cannot be compared in CI).
    """
    h = hashlib.sha256(repr(geometry).encode("utf-8"))
    for source in (RENDER, *RENDER_PARTS):
        h.update(source.read_bytes())
    return h.hexdigest()


def build() -> dict:
    """The layout index from its sources. LayoutIndexError when a source is missing or cannot be read (a tables.xml
    that is not XML, a device master or stations.csv hartlib refuses)."""
    try:
        return _build()
    except (ET.ParseError, railroad_facts.FactsError, ValueError, OSError) as err:
        raise LayoutIndexError(f"cannot build the layout index from its sources: {type(err).__name__}: {err}") from err


class ItemNames(NamedTuple):
    """The names and text of one index entry."""

    system_name: str
    public: str
    cp: str
    hardware: str
    mqtt: str
    comment: str
    block: str


def item(id_: str, kind: str, xy: tuple[float, float] | None, fields: ItemNames) -> Item:
    """One index entry; xy None for a device the panel does not draw."""
    return {
        "id": id_,
        "kind": kind,
        "x": round(xy[0], 1) if xy else None,
        "y": round(xy[1], 1) if xy else None,
        "systemName": fields.system_name,
        "publicName": fields.public,
        "cp": fields.cp,
        "hardware": fields.hardware,
        "mqtt": fields.mqtt,
        "comment": fields.comment,
        "block": fields.block,
    }


class Sources(NamedTuple):
    """What the items are joined from: the device master's names, the panel's devices, the desk areas."""

    by_hw: dict[str, NameRecord]
    by_name: dict[str, NameRecord]
    devices: dict[str, Device]
    by_user: dict[str, str]  # device user name -> system name
    cps: list[tuple[str, str]]


def turnout_items(turnouts: Sequence[dict], ov: Overview, src: Sources, on_panel: set[str]) -> list[Item]:
    out = []
    for i, t in enumerate(turnouts):
        tn = t.get("tn") or ""
        rec: NameRecord = src.by_hw.get(tn) or {}
        dsn = tn if tn in src.devices else src.by_user.get(tn, "")
        on_panel.add(dsn)
        dev: Device = src.devices.get(dsn) or {}
        if not rec:
            un = dev.get("userName") or ""
            rec = src.by_name.get(un) or {}
        public = rec.get("proposed") or rec.get("current") or tn or t.get("ident") or ""
        block = t.get("block") or ""
        cp = cp_for(public, src.cps, rec.get("cp") or "")
        if not cp and block.startswith("OS "):
            cp = block
        out.append(
            item(
                f"to-{t.get('ident') or i}",
                "turnout",
                (ov.x(t["cen"][0]), ov.y(t["cen"][1])),
                ItemNames(
                    tn,
                    public,
                    cp,
                    rec.get("hardware") or tn,
                    str(dev.get("mqtt") or ""),
                    rec.get("comment") or (dev.get("comment") or ""),
                    block,
                ),
            )
        )
    return out


def signal_items(signals: Sequence[dict], ov: Overview, src: Sources, on_panel: set[str]) -> list[Item]:
    out = []
    for i, s in enumerate(signals):
        mast = s.get("name") or ""
        on_panel.add(mast if mast in src.devices else src.by_user.get(mast, ""))
        rec: NameRecord = src.by_name.get(mast) or src.by_hw.get(mast) or {}
        out.append(
            item(
                f"sig-{i}",
                "signal",
                (ov.x(s["x"]), ov.y(s["y"])),
                ItemNames(
                    mast,
                    rec.get("proposed") or rec.get("current") or mast,
                    rec.get("cp") or "",
                    rec.get("hardware") or "",
                    "",
                    rec.get("comment") or "",
                    "",
                ),
            )
        )
    return out


def item_kind(device_kind: str) -> str:
    """The index's kind for a device the panel does not draw."""
    k = device_kind.lower()
    if "turnout" in k:
        return "turnout"
    if "signal" in k or "mast" in k or "head" in k:
        return "signal"
    if "occup" in k or "block" in k:
        return "occupancy"
    return "sensor"


def device_items(src: Sources, on_panel: set[str]) -> list[Item]:
    """The devices in tables.xml that no turnout or signal on the panel stands for, unplaced."""
    out = []
    for sn, dev in src.devices.items():
        if sn in on_panel:
            continue
        un = (dev.get("userName") or sn).strip()
        rec: NameRecord = src.by_hw.get(sn) or src.by_name.get(un) or {}
        out.append(
            item(
                f"dev-{sn}",
                item_kind(dev.get("kind") or ""),
                None,
                ItemNames(
                    sn,
                    rec.get("proposed") or rec.get("current") or un,
                    rec.get("cp") or "",
                    rec.get("hardware") or sn,
                    str(dev.get("mqtt") or ""),
                    rec.get("comment") or (dev.get("comment") or ""),
                    "",
                ),
            )
        )
    return out


def counts(items: Sequence[Item]) -> dict[str, int]:
    by = {k: sum(1 for it in items if it["kind"] == k) for k in ("turnout", "signal", "occupancy", "sensor")}
    return {**by, "mapped": sum(1 for it in items if it.get("x") is not None), "total": len(items)}


def _build() -> dict:
    for path, what in ((PANEL, "panel"), (NAMES, "names"), (STATIONS, "stations")):
        if not path.is_file():
            raise LayoutIndexError(f"missing {what}: {path}")
    if not SCHEMATIC.is_file():
        raise LayoutIndexError(f"missing {core_paths.rel(SCHEMATIC)}: run {BUILD} to render it, and commit it")
    geometry = load_render_mod().load_geometry(PANEL)
    _pp, _legs, turnouts, segs, signals, stations = geometry
    ov = overview_xy(turnouts, segs, signals, stations)
    by_hw, by_name = load_names(NAMES)
    devices = load_devices(PANEL)
    src = Sources(
        by_hw, by_name, devices, {d["userName"]: sn for sn, d in devices.items() if d["userName"]}, load_cps(STATIONS)
    )
    on_panel: set[str] = set()  # device system names already drawn from the panel, so no dev- item repeats them
    items = turnout_items(turnouts, ov, src, on_panel) + signal_items(signals, ov, src, on_panel)
    items += device_items(src, on_panel)
    try:
        width, height = png_stamp.size(SCHEMATIC)  # the PNG the hotspots sit on
    except png_stamp.PngError as err:
        raise LayoutIndexError(str(err)) from err
    return {
        "source": {
            "workspace": "hart",
            # the checkout's file, also when HART_TABLES points PANEL at a candidate copy elsewhere
            "panel": core_paths.rel(paths.REPO_TABLES_XML),
            "names": str(NAMES.relative_to(ROOT)),
            "devices": core_paths.rel(paths.REPO_TABLES_XML),
        },
        "image": {
            "path": "assets/layout/HART_le_schematic.png",
            "width": width,
            "height": height,
            "scale": ov.scale,
            "inputs_sha256": render_inputs_sha256(geometry),
        },
        "items": items,
        "counts": counts(items),
    }


def problems(payload: dict) -> list[str]:
    """What is wrong with a built index: no items, counts that do not add up, repeated ids, or a PNG whose stamp is
    not the hash of what it is drawn from now (re-render it)."""
    out = []
    items = payload.get("items") or []
    if not items:
        out.append("the index has no items")
    ids = [it.get("id") for it in items]
    if len(set(ids)) != len(ids):
        out.append("repeated item ids: " + ", ".join(sorted({i for i in ids if ids.count(i) > 1}, key=str)[:10]))
    counts = payload.get("counts") or {}
    if counts.get("total") != len(items):
        out.append(f"counts.total is {counts.get('total')}, the index has {len(items)} items")
    if not counts.get("mapped"):
        out.append("no item has a place on the schematic (counts.mapped is 0)")
    want = (payload.get("image") or {}).get("inputs_sha256")
    try:
        have = png_stamp.stamp(SCHEMATIC)
    except png_stamp.PngError as err:
        out.append(str(err))
    else:
        if have != want:
            out.append(
                f"{core_paths.rel(SCHEMATIC)} was drawn from other inputs (its stamp is {have}, they hash to "
                f"{want}): run {BUILD} and commit the PNG"
            )
    return out


def index_text(payload: dict | None = None) -> str:
    """The checked layout-index.json text of `payload` (built now when None). LayoutIndexError when it cannot be
    built or fails a check."""
    payload = build() if payload is None else payload
    bad = problems(payload)
    if bad:
        raise LayoutIndexError(f"{core_paths.rel(OUT_JSON)} fails its checks:\n  " + "\n  ".join(bad))
    return json.dumps(payload, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--check",
        action="store_true",
        help="build in memory and write nothing; exit 1 if the index fails a check or the PNG "
        "(by its render stamp) is stale",
    )
    args = ap.parse_args(argv)
    if not args.check:
        # never render the public site's schematic from a HART_TABLES candidate the owner has not approved
        paths.exit_if_overridden(Path(__file__).name)
    try:
        if args.check:
            text = index_text()
            print(
                f"{core_paths.rel(OUT_JSON)} builds and passes its checks "
                f"({len(json.loads(text)['items'])} items, the PNG's render stamp is current)"
            )
            return 0
        refresh_schematic()
        payload = build()
        png_stamp.write_stamp(SCHEMATIC, payload["image"]["inputs_sha256"])
        text = index_text(payload)
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(text, encoding="utf-8")
    except (LayoutIndexError, png_stamp.PngError, OSError) as err:
        print(err, file=sys.stderr)
        return 1
    c = json.loads(text)["counts"]
    print(
        f"wrote {core_paths.rel(SCHEMATIC)} (to commit) and {core_paths.rel(OUT_JSON)} (not committed) "
        f"total={c['total']} mapped={c['mapped']} to={c['turnout']} sig={c['signal']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
