#!/usr/bin/env hart-python
"""Generate the USS CTC track diagram on the CATS Digicon grid (v77), frozen in uss_board_cells.csv.

20 packed columns. Occupancy jewels bind to BS userNames. Brick column 1 is N/R,
101 is L/N, 102 is L/N, 117 is LNR. Signal icons sit in the CATS desk's
SECSIGNAL cells (Masts 2035/2036 on Track K-1). Lever number plates: odd on SWITCH,
even on SIGNAL (same seats as the first 15-column machine). Every plant has an
N/R switch lever (yard ladders default Local).

    python3 jmri/layouts/hart/scripts/gen_ctc_track_plan.py
    python3 jmri/layouts/hart/scripts/gen_ctc_track_plan.py --preview media/screenshots/master4/uss_ctc_v77_preview.png
    python3 jmri/layouts/hart/scripts/gen_ctc_track_plan.py --tables jmri/layouts/hart/output/tables.xml
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import levels  # noqa: E402
from hartlib import root as hl_root  # noqa: E402
from hartlib.core import paths  # noqa: E402
from hartlib.layout import tables as hl_tables  # noqa: E402

hl_root.use("jmri/layouts/hart/scripts")
import ctc_plan_edit  # noqa: E402
import ctc_plan_icons  # noqa: E402
import layout_facts as facts  # noqa: E402
from ctc_plan_edit import (  # noqa: E402, F401  the panel text edits, re-exported as gen_ctc_track_plan.<name>
    _ctc_uid_block,
    _has_knockout_at,
    _replace_knockout_at,
    _replace_sensoricon,
    _replace_signal_lever,
    _set_sidi_lists,
    _sidi_signal_list,
    fix_brick_signal_levers,
    patch_brick_sidi,
    store_format,
)
from ctc_plan_icons import PTS_N, PTS_R, RAIL, _bresenham, _punch_black, _save_gif  # noqa: E402, F401
from ctc_plan_xml import (  # noqa: E402, F401  the XML templates, re-exported as gen_ctc_track_plan.<name>
    BG,
    CODE_BTN,
    GREEN_JEWEL,
    HEAD,
    KNOCKOUT,
    LAMP,
    LOCK_CAP,
    LOCK_TOGGLE,
    MAST,
    PLATE_NUM,
    SIG_LEVER,
    SIG_LEVER_LN,
    SIG_LEVER_NR,
    SIGNAL_PLATE_Y,
    SW_IND,
    SW_LEVER,
    SWITCH_PLATE_Y,
    TEXT,
    THIN,
    TRACK,
    TURNOUT,
    U,
)
from uss_switch_only_columns import ensure_columns  # noqa: E402

ROOT = paths.REPO_ROOT

# The board's grid: the cells of the hand-wired CATS desk, frozen on 2026-11-15 into
# jmri/layouts/hart/data/uss_board_cells.csv and uss_board_plants.csv (CATS cut-over),
# so the board reads no desk.
PLANT_CELLS = facts.load_uss_plants()
GUI_XML = ROOT / "jmri/layouts/hart/parked/ctc/GUIObjects.xml"
OUTPUT_TABLES = ROOT / "jmri/layouts/hart/output/tables.xml"
SOURCE_TABLES = ROOT / "tables/tables.xml"
THIN_DIR = ROOT / "jmri/layouts/hart/parked/ctc/icons"
JMRI_RES = Path("/Applications/JMRI/resources")


# Square cells. 20 packed tiles: 12 + 20*65 + 12 = 1324.
# USS 7" plate: gold 0–31, silver 32–36, dark diagram 38–274, silver 275–280.
# Stack (station + tracks + OS numbers) is padded equally in that dark band.
OX, OY = 8, 73
CELL_W, CELL_H = 21, 21
OS_Y = 228
STATION_Y = 51
PANEL_W, PANEL_H = 1400, 800

# Switch facts (jmri/layouts/hart/data/switches.csv). Plate N is lever column
# (N - 1) / 2; its N/R lever and lock are the CTC sensors IS<ctc_is>:* and
# IS<ctc_is + 1>:*. Columns without signal levers are switch-only; a column
# whose plate number no switch uses is drawn blank.
#
# The board is one row of columns for one level. How a second level's switches
# sit on the machine (a wider board, a second panel) is not designed yet, so
# the generator stops rather than guess.
USS_LEVELS: set[levels.Level] = {levels.STAGING}


def uss_columns(switches: dict) -> dict:
    """Lever-column tables for the USS board from the switch facts."""
    other = sorted({sw.level for sw in switches.values()} - USS_LEVELS)
    if other:
        raise SystemExit(
            f"switches.csv has level(s) {', '.join(map(str, other))}: the USS CTC board is only designed "
            f"for level(s) {', '.join(map(str, sorted(USS_LEVELS)))}; decide its layout first"
        )
    levers = {sw.uss_slot: sw for sw in switches.values()}
    n_slots = max(levers) + 1
    sw_num = {slot: sw.ctc_is for slot, sw in levers.items()}
    lock_uid = {slot: sw.ctc_is + 1 for slot, sw in levers.items()}
    return dict(
        n_slots=n_slots,
        blank=set(range(n_slots)) - set(levers),
        switch_only={slot for slot, sw in levers.items() if not sw.ctc_signals},
        sw_num=sw_num,
        lock_uid=lock_uid,
        uid_slot={**{v: k for k, v in sw_num.items()}, **{v: k for k, v in lock_uid.items()}},
    )


SWITCHES = facts.load_switches()
_COLUMNS = uss_columns(SWITCHES)
N_SLOTS = _COLUMNS["n_slots"]
BLANK_SLOTS: set[int] = _COLUMNS["blank"]
SWITCH_ONLY_SLOTS = _COLUMNS["switch_only"]
# Odd IS# that owns the N/R switch lever on each packed slot; even IS# its LOCKTOGGLE.
SLOT_SW_NUM = _COLUMNS["sw_num"]
SLOT_LOCK_UID = _COLUMNS["lock_uid"]
# IS# prefix (SwitchNumber / SignalEtcNumber) -> 20-col slot.
UID_SLOT = _COLUMNS["uid_slot"]

CREAM = dict(red=220, green=220, blue=180)
WHITE = dict(red=255, green=255, blue=255)


def uss_plants(switches: dict, plant_cells: dict) -> dict:
    """CATS frog cell -> (JMRI turnout, dot shows Normal when Thrown) on each switch's
    first OS block. The dot follows switches.csv cats_inverted alone; there are no
    per-switch overrides. Rails come from CATS track pieces; the turnouticon is only
    a points dot."""
    owner = {os_name: sw for sw in switches.values() for os_name in sw.os_blocks}
    missing = [f"{os_name} at {xy}" for xy, os_name in plant_cells.items() if os_name not in owner]
    if missing:
        raise SystemExit("uss_board_plants.csv names OS blocks with no row in switches.csv: " + ", ".join(missing))
    undrawn = sorted(set(owner) - set(plant_cells.values()))
    if undrawn:
        raise SystemExit("switches.csv OS blocks with no cell in uss_board_plants.csv: " + ", ".join(undrawn))
    return {
        xy: (owner[os_name].turnout, owner[os_name].cats_inverted)
        for xy, os_name in plant_cells.items()
        if os_name == owner[os_name].os_blocks[0]
    }


PLANTS = uss_plants(SWITCHES, PLANT_CELLS)

# Stock USS tiles (transparent copies in ctc/icons/). Offsets center the
# native GIF on the CATS cell. Slashes stay half-cell custom tiles
# at stock bar weight so frogs still meet.
STOCK_H = ("stock-h.gif", -1, 6)  # line025 24×8 on 21×21
STOCK_V = ("stock-v.gif", 6, -1)  # rotated line025 8×24
STOCK_END = ("stock-end.gif", -2, 2)  # eotwht 26×16
CELL_GIF = {
    "UPPERSLASH": "cell-us.gif",
    "LOWERSLASH": "cell-ls.gif",
    "UPPERBACKSLASH": "cell-ub.gif",
    "LOWERBACKSLASH": "cell-lb.gif",
}
# Occupancy jewels centered on these named segments (CATS cell).
CENTER_OCC = {
    "Track Brick-Plane": (6, 8),
    "Track W-1": (8, 10),
    "Track W-2": (8, 9),
    "Track Main West": (33, 6),
    "Track S-R": (33, 7),
}

# 111 crossover (Y=6/7 around the frog) shifts 3 CATS cells west onto
# CTC column 12 (slot 11, plate 23).
SHIFT_WEST = 3
SHIFT_CELLS = {(x, y) for x in range(38, 41) for y in (6, 7)}

HIDE_TRACK_LABELS = {
    "East Ext",
    "Track East Ext",
    "Track West Ext",
    "Track East Lead",
    "Track Main West",
    "Track Main East",
}
LABEL_LEFT = {"Track EH-1", "Track EH-2", "Track EH-3", "Track Barn"}
LABEL_AT = {
    "Track Helix Outer": (59, 5),
    "Track Helix Inner": (59, 8),
    "Track Barn": (21, 7),
    "Track EH-1": (21, 8),
    "Track EH-2": (21, 9),
    "Track EH-3": (21, 10),
}

# CATS has no occupancy edge on Track Main East; JMRI sensor is BS Main East.
FALLBACK_LABEL_SENSORS = {"Track Main East": ("BS Main East", "Track Main East")}

# OS occupancy-cut sits at the frog; lamp goes left/right of the points.
OS_FROG = {os_name: xy for xy, os_name in PLANT_CELLS.items()}

# (mast, cats_x, cats_y, facing, kind, IH* or None), from mast_cells.csv: cells on
# the board's grid (uss_board_cells.csv). kind "h2" draws a mast icon (two-head
# masts); "d1" draws a head icon on the mast's only head. Kinds and facings follow
# the live CATS desks' lamps (LAMP2 = h2). File order is drawing order.
SIGNALS = [(c.mast, c.x, c.y, c.uss_facing, c.uss_kind, c.uss_head or None) for c in facts.load_mast_cells()]

# control point plates: BRICK PLANE, EAST END, ... and the frozen board's own BRICK and PLANE, plates of the
# hand-wired desk for the two stations that are one, Brick Plane, since (ADR-024)
STATION_NAMES = facts.station_names() | {"BRICK", "PLANE"}
# Desk titles are not drawn on the USS board. Each desk's dated revision header
# ("DS-CTC  Rev A  Eff <date>", "DS-ABS ...") changes with every Designer save, so
# it is skipped by its "DS-" prefix.
SKIP_LABELS = {
    "HART RAILROAD",
    "NEVILLE ISLAND OPERATIONS",
    "P&CV DIVISION",
    "CTC DIGICON",
    "ABS DIGICON",
}
SKIP_PREFIXES = ("DS-",)


def _skip_label(raw: str) -> bool:
    return raw in SKIP_LABELS or raw.startswith(SKIP_PREFIXES)


SLASH = {"UPPERSLASH", "LOWERSLASH"}
BACKSLASH = {"UPPERBACKSLASH", "LOWERBACKSLASH"}


def write_cell_icons() -> None:
    ctc_plan_icons.write_cell_icons(THIN_DIR, JMRI_RES, CELL_W)


def ux(cx: int, cy: int | None = None) -> int:
    dx = -SHIFT_WEST if cy is not None and (cx, cy) in SHIFT_CELLS else 0
    return OX + (cx - 1 + dx) * CELL_W


def bar_y(cy: int) -> int:
    return OY + (cy - 5) * CELL_H


def turnout_urls(invert: bool) -> dict[str, str]:
    base = THIN + "pts"
    urls = dict(
        closed=base + "-closed.gif",
        thrown=base + "-thrown.gif",
        unknown=base + "-unknown.gif",
        inconsistent=base + "-inconsistent.gif",
    )
    if invert:
        urls["closed"], urls["thrown"] = urls["thrown"], urls["closed"]
    return urls


def sig_url(kind: str, aspect: str, facing: str) -> str:
    suf = "-w" if facing == "W" else ""
    return "preference:ctc/icons/sig-%s-%s%s.gif" % (kind, aspect, suf)


# Drawn sizes on the panel: a d1 head GIF (sig-d1-*.gif), and a Basic two-searchlight
# mast (AAR-1946 SL-2-high-abs rule-*.gif, 12x40) at the MAST template's scale 0.5.
HEAD_ICON = (12, 7)
MAST_ICON = (6, 20)
JEWEL = 21


def signal_xy(stem_x: int, bar_c: int, facing: str, kind: str) -> tuple[int, int]:
    width = MAST_ICON[0] if kind == "h2" else HEAD_ICON[0]
    x = stem_x if facing == "E" else stem_x - width + 1
    return x, bar_c - 3


def signal_pos(cx: int, cy: int, facing: str, kind: str) -> tuple[int, int]:
    """Panel x, y of the signal icon for CATS cell (cx, cy)."""
    stem_x = ux(cx, cy) + (8 if facing == "E" else 2)
    return signal_xy(stem_x, bar_y(cy) + 2, facing, kind)


_SWITCH_OS_RE = re.compile(r"^(?:OS Switch |(?:OS|Track) )\d")


def _norm_name(name: str | None) -> str:
    s = name or ""
    if s.endswith(", PA"):
        s = s[:-4]
    return {"East Ext": "Track East Ext"}.get(s, s)


def _is_switch_os(name: str) -> bool:
    """Switch occupancy cuts: OS Switch 1 / OS Switch 23a (not Track Scale / Track S-R)."""
    n = _norm_name(name)
    return n in OS_FROG or bool(_SWITCH_OS_RE.match(n))


def _jewel_xy(cx: int, cy: int) -> tuple[int, int]:
    return ux(cx, cy) + (CELL_W - 21) // 2, bar_y(cy) + (CELL_H - 21) // 2


def _throat_cell(os_cells: set[tuple[int, int]], frog: tuple[int, int]) -> tuple[int, int]:
    """Cell beside the points, not the frog and not a far signal cell."""
    fx, fy = frog
    adj = [p for p in os_cells if abs(p[0] - fx) + abs(p[1] - fy) == 1]
    left = [p for p in adj if p[0] < fx and p[1] == fy]
    if left:
        return left[0]
    vert = [p for p in adj if p[0] == fx]
    if vert:
        return vert[0]
    if frog in os_cells:
        return frog
    right = [p for p in adj if p[0] > fx and p[1] == fy]
    if right:
        return right[0]
    if os_cells:
        return min(os_cells, key=lambda p: abs(p[0] - fx) + abs(p[1] - fy))
    return frog


def _os_jewel_xy(pick: tuple[int, int], frog: tuple[int, int]) -> tuple[int, int]:
    jx, jy = _jewel_xy(*pick)
    fx, fy = frog
    if pick[0] < fx:
        jx -= 6
    elif pick[0] > fx:
        jx += 6
    elif pick[1] < fy:
        jy -= 6
    elif pick[1] > fy:
        jy += 6
    else:
        jx -= CELL_W
    return jx, jy


def signal_rects() -> list[tuple[int, int, int, int]]:
    """(x, y, w, h) of every signal icon SIGNALS draws."""
    out = []
    for _mast, cx, cy, facing, kind, _head in SIGNALS:
        x, y = signal_pos(cx, cy, facing, kind)
        w, h = MAST_ICON if kind == "h2" else HEAD_ICON
        out.append((x, y, w, h))
    return out


def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


POINTS_ICON = (9, 9)


def points_rects() -> list[tuple[int, int, int, int]]:
    """(x, y, w, h) of the turnout points indicators drawn at each plant."""
    return [(ux(cx, cy) + 5, bar_y(cy) + 5) + POINTS_ICON for cx, cy in PLANTS]


class JewelPlacer:
    """Keeps occupancy jewels off the signal icons where the track allows it.

    A jewel that covers a signal icon slides along its row to the nearest spot that
    clears every signal icon, turnout points icon and jewel. It stays inside its own
    block's stretch of that row and never passes another jewel. Where no such spot
    exists it stays put; signal icons draw above the lamps, so they stay visible."""

    def __init__(self) -> None:
        self.sigs = signal_rects()
        self.points = points_rects()
        self.taken: list[tuple[int, int, int, int]] = []

    def _hits_signal(self, x: int, y: int) -> bool:
        r = (x, y, JEWEL, JEWEL)
        return any(_overlaps(r, s) for s in self.sigs)

    def _hits_other(self, x: int, y: int) -> bool:
        r = (x, y, JEWEL, JEWEL)
        return any(_overlaps(r, o) for o in self.taken + self.points)

    def place(self, usual: tuple[int, int], row: int, block_cells: set[tuple[int, int]]) -> tuple[int, int]:
        x, y = usual
        if y < OS_Y - 5 and self._hits_signal(x, y):
            on_row = [c[0] for c in block_cells if c[1] == row] or [(x - OX) // CELL_W + 1]
            lo = min(ux(min(on_row), row), x)
            hi = max(ux(max(on_row), row), x)
            best = None
            for step_dir in (-1, 1):
                nx = x + step_dir
                while lo <= nx <= hi:
                    if any(_overlaps((nx, y, JEWEL, JEWEL), o) for o in self.taken):
                        break  # never pass another jewel
                    if not self._hits_signal(nx, y) and not self._hits_other(nx, y):
                        if best is None or abs(nx - x) < abs(best - x):
                            best = nx
                        break
                    nx += step_dir
            if best is not None:
                x = best
        self.taken.append((x, y, JEWEL, JEWEL))
        return x, y


def build_geometry(cells: dict) -> tuple[list, list, list, list]:
    turnouts = []
    tracks = []
    lamps = []
    texts = []

    for xy, (name, invert) in PLANTS.items():
        cx, cy = xy
        turnouts.append((name, ux(cx, cy) + 5, bar_y(cy) + 5, invert))

    for (x, y), cell in cells.items():
        if y < 5 or y > 12:
            continue
        kinds = set(cell["tracks"])
        if "HORIZONTAL" in kinds:
            gif, dx, dy = STOCK_H
            tracks.append((ux(x, y) + dx, bar_y(y) + dy, gif, 0))
        if "VERTICAL" in kinds:
            gif, dx, dy = STOCK_V
            tracks.append((ux(x, y) + dx, bar_y(y) + dy, gif, 0))
        for kind in kinds:
            gif = CELL_GIF.get(kind)
            if gif:
                tracks.append((ux(x, y), bar_y(y), gif, 0))
        for edge, bname, _sensor in cell["blocks"]:
            if edge == "RIGHT" and (x + 1, y) not in cells and bname:
                gif, dx, dy = STOCK_END
                tracks.append((ux(x, y) + dx, bar_y(y) + dy, gif, 0))

    # 111 shift leaves a 3-cell hole at the original frog; fill with mains.
    gif, dx, dy = STOCK_H
    for x, y in SHIFT_CELLS:
        tracks.append((OX + (x - 1) * CELL_W + dx, bar_y(y) + dy, gif, 0))

    occ: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
    name_sensor: dict[str, str] = {}
    for (x, y), cell in cells.items():
        if y < 5 or y > 12:
            continue
        for _edge, bname, sensor in cell["blocks"]:
            if not sensor:
                continue
            occ[sensor].append((x, y, bname or ""))
            n = _norm_name(bname)
            if n and not _is_switch_os(n):
                name_sensor[n] = sensor

    placed: set[str] = set()
    placer = JewelPlacer()
    for sensor, hits in occ.items():
        os_hits = [(x, y, n) for x, y, n in hits if _is_switch_os(n)]
        if not os_hits:
            continue
        os_name = os_hits[0][2]
        frog = OS_FROG.get(os_name)
        os_cells = {(x, y) for x, y, _n in os_hits}
        if frog is None:
            frog = min(os_cells)
        pick = _throat_cell(os_cells, frog)
        jx, jy = placer.place(_os_jewel_xy(pick, frog), pick[1], os_cells)
        lamps.append((sensor, jx, jy, os_name))
        placed.add(sensor)

    for (x, y), cell in cells.items():
        raw = cell["name"]
        if not raw or _skip_label(raw) or raw in STATION_NAMES:
            continue
        name = _norm_name(raw)
        sensor = name_sensor.get(name)
        tip = name
        if not sensor and raw in FALLBACK_LABEL_SENSORS:
            sensor, tip = FALLBACK_LABEL_SENSORS[raw]
        if not sensor or sensor in placed:
            continue
        cx, cy = CENTER_OCC.get(name, (x, y))
        jx, jy = placer.place(_jewel_xy(cx, cy), cy, {(h[0], h[1]) for h in occ[sensor]})
        lamps.append((sensor, jx, jy, tip))
        placed.add(sensor)

    for sensor, hits in occ.items():
        if sensor in placed:
            continue
        non_os = [(x, y, n) for x, y, n in hits if not _is_switch_os(n)]
        if not non_os:
            continue
        ys = sorted(h[1] for h in non_os)
        my = ys[len(ys) // 2]
        on_row = sorted((h for h in non_os if h[1] == my), key=lambda h: h[0])
        hx, hy, bname = on_row[len(on_row) // 2]
        name = _norm_name(bname)
        cx, cy = CENTER_OCC.get(name, (hx, hy))
        jx, jy = placer.place(_jewel_xy(cx, cy), cy, {(h[0], h[1]) for h in occ[sensor]})
        lamps.append((sensor, jx, jy, bname or sensor))
        placed.add(sensor)

    jewel_cells: set[tuple[int, int]] = set()
    for _sensor, jx, jy, _tip in lamps:
        if jy >= OS_Y - 5:
            continue
        for edge_x in (jx, jx + JEWEL - 1):
            jewel_cells.add(((edge_x - OX) // CELL_W + 1, (jy - OY) // CELL_H + 5))

    texts.append((480, 8, "HART RAILROAD - NEVILLE ISLAND", 16, dict(red=0, green=0, blue=0)))
    for (x, y), cell in cells.items():
        name = cell["name"]
        if not name or _skip_label(name):
            continue
        if name.endswith(", PA"):
            name = name[:-4]
        if name in STATION_NAMES:
            texts.append((ux(x, y), STATION_Y, name, 12, WHITE))
            continue
        if name in HIDE_TRACK_LABELS or _norm_name(name) in HIDE_TRACK_LABELS:
            continue
        lx, ly = LABEL_AT.get(name, (x, y))
        if name in LABEL_LEFT or (lx, ly) in jewel_cells:
            prefer = -1 if name in LABEL_LEFT else 1
            if (lx, ly) in jewel_cells:
                if (lx + prefer, ly) not in jewel_cells:
                    lx += prefer
                elif (lx - prefer, ly) not in jewel_cells:
                    lx -= prefer
        texts.append((ux(lx, ly) + 1, bar_y(ly) - 6, name, 8, CREAM))
    main_x = 12 + 65 * 8 + 65  # packed columns 9–10
    texts.append((main_x, bar_y(6) - 6, "Main", 8, CREAM))
    texts.append((main_x, bar_y(12) - 6, "Main", 8, CREAM))
    return turnouts, tracks, lamps, texts


def build_block(cells: dict) -> str:
    turnouts, tracks, lamps, texts = build_geometry(cells)
    parts = []
    parts.append(BG.format(x=0, u=U, gif="Panel-left-7.gif"))
    for slot in range(N_SLOTS):
        if slot in BLANK_SLOTS:
            gif = "Panel-blank-7.gif"
        elif slot in SWITCH_ONLY_SLOTS:
            gif = "Panel-switch-7.gif"
        else:
            gif = "Panel-sw-sig-7.gif"
        parts.append(BG.format(x=12 + 65 * slot, u=U, gif=gif))
    parts.append(BG.format(x=12 + 65 * N_SLOTS, u=U, gif="Panel-right-7.gif"))
    for name, x, y, invert in turnouts:
        parts.append(TURNOUT.format(name=name, x=x, y=y, **turnout_urls(invert)))
    for item in lamps:
        sensor, x, y, tip = item
        parts.append(LAMP.format(sensor=sensor, x=x, y=y, tip=tip, u=U))
    for x, y, gif, rot in tracks:
        parts.append(TRACK.format(x=x, y=y, gif=gif, rot=rot, url=THIN))
    for x, y, text, size, col in texts:
        parts.append(TEXT.format(x=x, y=y, text=text, size=size, **col))
    for name, cx, cy, facing, kind, head in SIGNALS:
        x, y = signal_pos(cx, cy, facing, kind)
        if kind == "h2":
            parts.append(MAST.format(name=name, x=x, y=y, imageset="default"))
        else:
            parts.append(
                HEAD.format(
                    name=name,
                    head=head,
                    x=x,
                    y=y,
                    stop=sig_url("d1", "stop", facing),
                    rest=sig_url("d1", "restricting", facing),
                    clr=sig_url("d1", "slow-clear", facing),
                    unk=sig_url("d1", "unknown", facing),
                )
            )
    for slot in range(N_SLOTS):
        if slot in BLANK_SLOTS:
            continue  # no switch uses this plate number: blank plate, no levers
        origin = 12 + 65 * slot
        parts.append(LOCK_TOGGLE.format(uid=SLOT_LOCK_UID[slot], x=origin + 21, u=U))
        parts.append(LOCK_CAP.format(x=origin + 48, y=536, text="Local"))
        parts.append(LOCK_CAP.format(x=origin + 48, y=560, text="Locked"))
        sw = SLOT_SW_NUM[slot]
        sig = SLOT_LOCK_UID[slot]
        parts.append(SW_IND.format(uid=sw, kind="SWNI", x=origin + 4, on="green-on", off="green-off"))
        parts.append(SW_IND.format(uid=sw, kind="SWRI", x=origin + 38, on="amber-on", off="amber-off"))
        parts.append(SW_LEVER.format(uid=sw, x=origin + 8, u=U))
        parts.append(CODE_BTN.format(uid=sig, x=origin + 21, u=U))
        nx = origin + 29
        parts.append(PLATE_NUM.format(x=nx, y=SWITCH_PLATE_Y, text=str(2 * slot + 1)))
        if slot not in SWITCH_ONLY_SLOTS:
            parts.append(PLATE_NUM.format(x=nx, y=SIGNAL_PLATE_Y, text=str(2 * slot + 2)))
    return "    " + "\n    ".join(parts) + "\n"


STRIP = [
    re.compile(r"\s*<turnouticon\b[^>]*>.*?</turnouticon>", re.S),
    re.compile(r"\s*<sensoricon\b[^>]*sensor=\"(?:Block|BS) [^\"]*\".*?</sensoricon>", re.S),
    re.compile(
        r"\s*<positionablelabel\b[^>]*>\s*<icon url=\"(?:[^\"]*USS/(?:track/block|background)/|preference:ctc/icons/)[^\"]*\".*?</positionablelabel>",
        re.S,
    ),
    re.compile(
        r"\s*<positionablelabel\b[^>]*red=\"220\" green=\"220\" blue=\"180\".*?</positionablelabel>",
        re.S,
    ),
    re.compile(
        r"\s*<positionablelabel\b[^>]*text=\"(?:%s|\d+|HART RAILROAD[^\"]*)\".*?</positionablelabel>"
        % "|".join(re.escape(n) for n in sorted(STATION_NAMES)),
        re.S,
    ),
    re.compile(r"\s*<sensoricon\b[^>]*sensor=\"IS\d+:UNLOCKEDINDICATOR\".*?</sensoricon>", re.S),
    re.compile(r"\s*<sensoricon\b[^>]*sensor=\"IS\d+:LOCKTOGGLE\".*?</sensoricon>", re.S),
    re.compile(r"\s*<positionablelabel\b[^>]*text=\"Unlocked\".*?</positionablelabel>", re.S),
    re.compile(r"\s*<positionablelabel\b[^>]*text=\"(?:Local|Locked)\".*?</positionablelabel>", re.S),
    re.compile(r"\s*<signalmasticon\b[^>]*/>", re.S),
    re.compile(r"\s*<signalmasticon\b[^>]*>.*?</signalmasticon>", re.S),
    re.compile(r"\s*<signalheadicon\b[^>]*>.*?</signalheadicon>", re.S),
    re.compile(r"\s*<sensoricon\b[^>]*sensor=\"IS\d+:LEVER\".*?</sensoricon>", re.S),
    re.compile(r"\s*<sensoricon\b[^>]*sensor=\"IS\d+:SWNI\".*?</sensoricon>", re.S),
    re.compile(r"\s*<sensoricon\b[^>]*sensor=\"IS\d+:SWRI\".*?</sensoricon>", re.S),
    re.compile(r"\s*<sensoricon\b[^>]*sensor=\"IS\d+:CB\".*?</sensoricon>", re.S),
]


def reposition_levers(text: str) -> str:
    return ctc_plan_edit.reposition_levers(text, UID_SLOT)


def apply(text: str, cells: dict, close_tag: str = "</paneleditor>") -> str:
    text = reposition_levers(text)
    text = fix_brick_signal_levers(text)
    for pat in STRIP:
        text = pat.sub("", text)
    text = re.sub(
        r'(<paneleditor\b[^>]*?) x="-?\d+" y="-?\d+" height="\d+" width="\d+"',
        r'\1 x="40" y="40" height="%d" width="%d"' % (PANEL_H, PANEL_W),
        text,
        count=1,
    )
    idx = text.rindex(close_tag)
    return text[:idx] + build_block(cells) + "  " + text[idx:]


def resolve_icon(url: str) -> Path | None:
    if url.startswith("program:resources/"):
        return JMRI_RES / url[len("program:resources/") :]
    if url.startswith("preference:ctc/icons/"):
        return THIN_DIR / url.split("/")[-1]
    return None


def render_preview(gui_text: str, out: Path) -> None:
    ctc_plan_icons.render_preview(gui_text, out, resolve_icon, PANEL_W)


def install_preference_icons() -> list[Path]:
    return ctc_plan_icons.install_preference_icons(THIN_DIR, GUI_XML)


def parked_target(path: Path) -> bool:
    """Whether `path` is the checkout's tables while the USS CTC machine is parked (hartlib.layout.parked): its panel is in
    the parked file, so the rebuild leaves the tables alone (unpark it to put a new panel in)."""
    from hartlib.layout import parked

    if "uss" in parked.PARKED and path.resolve() == OUTPUT_TABLES.resolve():
        print("%s: not changed, the USS CTC machine is parked (hartlib.layout.parked.PARKED)" % path)
        return True
    return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gui", type=Path, default=GUI_XML)
    ap.add_argument(
        "--tables",
        type=Path,
        default=None,
        help="Optional. output/tables.xml or jmri/layouts/hart/output/tables.xml — never tables/tables.xml",
    )
    ap.add_argument("--preview", type=Path, default=None)
    ap.add_argument(
        "--xml-only",
        action="store_true",
        help="write only --gui and --tables; no icon GIFs and no profile copy (tests)",
    )
    args = ap.parse_args()
    if not args.xml_only and hl_tables.jmri_running():
        sys.exit(
            "PanelPro or CATS is open: quit it first; the rebuild installs icons and GUIObjects.xml into JMRI_UserFiles"
        )
    if args.tables and args.tables.resolve() == SOURCE_TABLES.resolve():
        sys.exit("refusing to write tables/tables.xml")

    if not args.xml_only:
        write_cell_icons()
    cells = facts.load_uss_cells()
    txt = args.gui.read_text()
    new = apply(txt, cells)
    args.gui.write_text(new)
    print("%s: Digicon track plan regenerated" % args.gui)
    if not args.xml_only:
        install_preference_icons()

    pe = re.search(r"<paneleditor\b.*?</paneleditor>", new, re.S)
    assert pe, "no paneleditor in regenerated GUI"
    panel = store_format(pe.group(0))

    def embed(path: Path, replace_panel: bool) -> None:
        tables = path.read_text()
        if replace_panel:
            m = re.search(r"<paneleditor\b.*?</paneleditor>", tables, re.S)
            assert m, "no paneleditor in %s" % path
            tables = tables[: m.start()] + panel + tables[m.end() :]
        patched = patch_brick_sidi(tables)
        patched = ensure_columns(patched)
        if patched != tables or replace_panel:
            path.write_text(patched)
            print(
                "%s: %s"
                % (
                    path,
                    "paneleditor replaced, Brick SIDI updated" if replace_panel else "Brick SIDI updated",
                )
            )

    if args.tables and not parked_target(args.tables):
        embed(args.tables, replace_panel=True)
    elif not args.tables and OUTPUT_TABLES.is_file() and not parked_target(OUTPUT_TABLES):
        embed(OUTPUT_TABLES, replace_panel=True)

    if args.preview:
        render_preview(new, args.preview)


if __name__ == "__main__":
    main()
