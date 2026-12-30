#!/usr/bin/env python3
"""Draw the whole railroad as ONE continuous station map (west to east).

The five area sheets (West Yard, South Yard, East End, Shenango; the Barn is
the crossover inside the yard) join end to end: Main West and Main East run
unbroken, the S-R and S-1 to S-4 yard tracks run from the South Yard ladder straight
into the East End ladder. No "to ..." notes, no compass.

Usage (from this folder):
  python3 rebuild_station_map_full.py
Writes assets/station_map_full.png
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

PUB = Path(__file__).resolve().parent
use("ops/hart-ops/publications")

import crew_master  # noqa: E402
from plan_names import bare, printed, station  # noqa: E402
from local_station_maps.kit import (  # noqa: E402
    ARIAL_BOLD,
    BG,
    GEORGIA,
    GEORGIA_BOLD,
    _color_chip,
    _dot,
    _font,
    _label,
    _line,
    Point,
    _sw_badge,
)

OUT = PUB / "assets" / "station_map_full.png"

LW = 4
DOT_R = 15
K = 0.24  # ladder slope, dx per dy (same as the sheets)

Y0 = 160  # Main West
P_GAP = 120  # Main West to the S-R / Main East row, from the jog to Princess
R1 = 210  # Main West to Scale at Plane
W0 = Y0 + R1  # Scale row, west of the jog before the ladder
G = 120  # row pitch in the yard
S = [Y0 + P_GAP + i * G for i in range(5)]  # S-R, S-1 .. S-4 (yard, east of the jog)
ME_LOW = S[4] + 85  # Main East under the yard


class FullMapError(ValueError):
    """The map's anchors or industry colours do not fit together."""


class Fonts(NamedTuple):
    track: ImageFont.FreeTypeFont  # track names
    cp: ImageFont.FreeTypeFont  # control points
    sw: ImageFont.FreeTypeFont  # switch pills
    et: ImageFont.FreeTypeFont  # engine house tracks
    ind: ImageFont.FreeTypeFont  # industries
    spot: ImageFont.FreeTypeFont  # spot numbers
    note: ImageFont.FreeTypeFont  # off-map destinations


def load_fonts() -> Fonts:
    """The map's fonts, loaded when the map is drawn rather than on import."""
    return Fonts(
        track=_font(ARIAL_BOLD, 24),
        cp=_font(ARIAL_BOLD, 38),
        sw=_font(ARIAL_BOLD, 20),
        et=_font(ARIAL_BOLD, 18),
        ind=_font(GEORGIA_BOLD, 28),
        spot=_font(GEORGIA, 17),
        note=_font(GEORGIA, 19),
    )


def barn_crossover(sw9_x: float, row_top: float, row_bot: float) -> tuple[Point, Point]:
    """Switch 7's crossover from Scale / Barn down to Main East: 45 degrees like switch 23,
    placed so its Main East end (the dot over the Barn label) sits under switch 9."""
    return (sw9_x - (row_bot - row_top), row_top), (sw9_x, row_bot)


EH_RUN = 132  # EH-3 between switches 9 and 11 (half its first length)


def engine_lead(sw9_x: float, lead_y: float, eh: dict[int, float]) -> tuple[Point, Point, Point, Point]:
    """The engine house ladder: switch 13 at the east end of Barn, its 45 degree line up through 11 to EH-1
    (parallel with switch 7), and switch 9's 45 degree line up to EH-2. Returns the points
    sw13, sw11, EH-1 join, EH-2 join."""

    def up_left(p: Point, y: float) -> Point:
        return (p[0] - (p[1] - y), y)

    sw13 = (sw9_x + EH_RUN + (lead_y - eh[3]), lead_y)
    return sw13, up_left(sw13, eh[3]), up_left(sw13, eh[1]), up_left((sw9_x, eh[3]), eh[2])


class Anchors(NamedTuple):
    """The x positions the map is built on, west to east."""

    x_stub: float  # west ends of W-1 and W-2
    x_stub_sw: float
    xb: float  # Brick
    takeoff_x: float
    x_west_ladder: float
    turn_x: float  # Main East leaves its high row
    x_east_ladder: float
    x_lead_sw: float
    xp: float  # Princess
    x_loop_sw: float
    x_end: float  # east end of K-1 and K-2
    x_vert: float  # Shenango octagon east side
    x_tr: float  # where its corner cuts start


S_LEG, VERT = 75, 60  # Brick lead: down-left, down, down-right to Plane
CORNER = 90  # Shenango octagon corner cut
CHIP = 28
ME_HI = W0 + G  # Main East's high row, west of the yard


def anchors() -> Anchors:
    x_stub_sw = 440
    xb = x_stub_sw + 150
    takeoff_x = xb + 740
    x_west_ladder = takeoff_x + 200
    x_east_ladder = x_west_ladder + 900
    x_lead_sw = x_east_ladder + 150
    xp = x_lead_sw + 200 + P_GAP
    x_vert = xp + 804
    return Anchors(
        x_stub=40,
        x_stub_sw=x_stub_sw,
        xb=xb,
        takeoff_x=takeoff_x,
        x_west_ladder=x_west_ladder,
        turn_x=x_west_ladder - 120,
        x_east_ladder=x_east_ladder,
        x_lead_sw=x_lead_sw,
        xp=xp,
        x_loop_sw=xp + 150,
        x_end=xp + 564,
        x_vert=x_vert,
        x_tr=x_vert - CORNER,
    )


class _Pen:
    """The map's drawing calls at its rail width, dot size and fonts."""

    def __init__(self, d: ImageDraw.ImageDraw, fonts: Fonts) -> None:
        self.d = d
        self.fonts = fonts

    def line(self, a: Point, b: Point) -> None:
        _line(self.d, a, b, w=LW)

    def dot(self, p: Point) -> None:
        _dot(self.d, p, r=DOT_R)

    def lab(self, p: Point, text: str, font: ImageFont.FreeTypeFont, anchor: str = "mm") -> None:
        _label(self.d, p, text, font, anchor=anchor)

    def badge(self, p: Point, text: str) -> None:
        _sw_badge(self.d, p, text, self.fonts.sw)


def _draw_west_yard(pen: _Pen, a: Anchors) -> None:
    """Main West the full width with W-1 / W-2, Brick, the lead to Plane; Scale and the high Main East."""
    f = pen.fonts
    plane = (a.xb, Y0 + 2 * S_LEG + VERT)
    if plane[1] != W0:
        raise FullMapError(f"the Brick lead ends at y {plane[1]}, not on the Scale row {W0}")
    p1 = (a.xb - S_LEG, Y0 + S_LEG)
    p2 = (p1[0], p1[1] + VERT)
    stub_sw = (a.x_stub_sw, Y0)
    w2c = (a.x_stub_sw - S_LEG, Y0 + S_LEG)

    pen.line((a.x_stub, Y0), (a.x_end, Y0))
    pen.line(stub_sw, w2c)
    pen.line((a.x_stub, w2c[1]), w2c)
    stub_mid = (a.x_stub + w2c[0]) / 2
    pen.lab((stub_mid, Y0 - 18), bare("N0106"), f.track)
    pen.lab((stub_mid, w2c[1] + 20), bare("N0107"), f.track, "mt")
    pen.dot(stub_sw)
    pen.badge((a.x_stub_sw - 56, Y0 - 44), printed("N0014"))
    pen.dot((a.xb, Y0))
    pen.badge((a.xb + 56, Y0 - 44), printed("N0023"))
    pen.lab((a.xb + 28, Y0 + 56), station("st:brick"), f.cp)

    pen.line((a.xb, Y0), p1)
    pen.line(p1, p2)
    pen.line(p2, plane)
    pen.dot(plane)
    pen.lab((plane[0] - 60, plane[1]), station("st:plane"), f.cp, "rm")
    pen.badge((plane[0] + 56, plane[1] - 44), printed("N0027"))

    # Scale, Barn and S-R run east from Plane in one line that jogs up 45 degrees before the ladder, so the
    # yard sits close under Main West; Main East drops one row and runs east.
    me_corner = (a.xb + (ME_HI - W0), ME_HI)
    xj0 = a.takeoff_x + 40
    xj1 = xj0 + (W0 - S[0])
    pen.line(plane, (xj0, W0))
    pen.line((xj0, W0), (xj1, S[0]))
    pen.line((xj1, S[0]), (a.x_east_ladder, S[0]))  # S-R to the East End ladder
    pen.line((a.x_east_ladder, S[0]), (a.x_lead_sw, S[0]))  # S-R on to Main East's switch
    pen.line(plane, me_corner)
    pen.line(me_corner, (a.turn_x, ME_HI))
    pen.lab((a.xb + 150, W0 - 18), bare("N0105"), f.track)
    pen.lab((a.xb + 205, ME_HI - 18), bare("N0092"), f.track)


def _draw_barn(pen: _Pen, a: Anchors) -> None:
    """Switch 7's crossover, the engine house ladder 13 / 11 / 9 and EH-1 to EH-3."""
    sw9_x = a.takeoff_x - 300
    sw7_top, sw7_bot = barn_crossover(sw9_x, W0, ME_HI)
    sw7_mid = ((sw7_top[0] + sw7_bot[0]) / 2, (sw7_top[1] + sw7_bot[1]) / 2)
    pen.line(sw7_top, sw7_bot)
    for p in (sw7_top, sw7_mid, sw7_bot):
        pen.dot(p)
    pen.badge((sw7_mid[0] - 50, sw7_mid[1]), printed("N0047"))
    pen.lab((sw7_bot[0], ME_HI + 52), station("st:barn"), pen.fonts.cp)

    eh = {3: W0 - 70, 2: W0 - 112, 1: W0 - 154}
    x_eh = a.xb + 140
    sw9 = (sw9_x, eh[3])
    sw13, sw11, eh1_join, eh2_join = engine_lead(sw9_x, W0, eh)
    pen.line((x_eh, eh[1]), eh1_join)
    pen.line((x_eh, eh[2]), eh2_join)
    pen.line((x_eh, eh[3]), sw11)
    pen.line(sw13, eh1_join)
    pen.line(eh2_join, sw9)
    for p in (sw13, sw11, sw9):
        pen.dot(p)
    pen.badge((sw13[0] + 50, W0 - 34), printed("N0024"))  # east of the dot, clear of the 45 degree line
    pen.badge((sw11[0] + 56, sw11[1] - 30), printed("N0028"))
    pen.badge((sw9[0] + 56, sw9[1] - 30), printed("N0025"))
    for n, number in ((1, "N0089"), (2, "N0090"), (3, "N0091")):
        pen.lab((x_eh + 70, eh[n] - 14), bare(number), pen.fonts.et, "lm")


class _Ladder(NamedTuple):
    top: Point
    bot: Point

    def x_at(self, y: float) -> float:
        return self.top[0] + (self.bot[0] - self.top[0]) * (y - self.top[1]) / (self.bot[1] - self.top[1])


def _draw_ladder(pen: _Pen, ladder: _Ladder, switches: tuple[str, ...], badge_dx: float) -> None:
    """A yard ladder with a dot and a switch pill on S-R and S-1 … S-3; ``switches`` are permanent numbers."""
    pen.line(ladder.top, ladder.bot)
    for number, y in zip(switches, S[:4], strict=True):
        pen.dot((ladder.x_at(y), y))
        pen.badge((ladder.x_at(y) + badge_dx, y - 28), printed(number))


def _draw_east_crossover(pen: _Pen, a: Anchors) -> None:
    """The East End crossover: Main West ↔ S-R at 45 degrees, the mirror of Princess."""
    x = a.x_east_ladder - 260
    top = (x, Y0)
    bot = (x + (S[0] - Y0), S[0])
    pen.line(top, bot)
    pen.dot(top)
    pen.dot(bot)
    mid = (x + (S[0] - Y0) * 0.5, (Y0 + S[0]) / 2)
    pen.dot(mid)
    pen.badge((mid[0] - 60, mid[1]), printed("N0048"))


class Industry(NamedTuple):
    fill: str  # RRGGBB chip colour
    name: str


class IndustryTrack(NamedTuple):
    track: str
    industries: list[Industry]
    loads: str


def _industry_parts(master: dict | None = None) -> list[IndustryTrack]:
    """The East End industry tracks with their industries' names and fills from the crew master.

    Raises FullMapError naming the track when a colour id is not in the master.
    """
    master = crew_master.load() if master is None else master
    swatch = crew_master.swatches(master)
    parts = []
    for number, ids, loads in crew_master.track_industries(master, "east-end"):
        track = printed(number)
        unknown = [c for c in ids if c not in swatch]
        if unknown:
            raise FullMapError(f"{track}: colour {', '.join(unknown)} is not in {crew_master.MASTER.name}")
        parts.append(IndustryTrack(track, [Industry(swatch[c].fill, swatch[c].dest) for c in ids], loads))
    return parts


def _draw_yard_tracks(pen: _Pen, a: Anchors, west: _Ladder, east: _Ladder) -> None:
    """S-R's name, then S-1 … S-4 between the ladders, each with its industries right-justified and loads."""
    d, f = pen.d, pen.fonts
    pen.lab((a.x_west_ladder + 100, S[0] - 18), printed("N0104"), f.track, "lm")
    sep, gap = " · ", 8
    for i, (name, parts, spots) in enumerate(_industry_parts(), start=1):
        y = S[i]
        xs, xe = west.x_at(y), east.x_at(y)
        pen.line((xs, y), (xe, y))
        pen.lab((xs + 84, y - 18), name, f.track, "lm")
        # Industry label: name then chip, joined by " · " when there are two.
        widths = [d.textlength(n, font=f.ind) + gap + CHIP for _, n in parts]
        sep_w = d.textlength(sep, font=f.ind) + 14
        total = sum(widths) + sep_w * (len(parts) - 1)
        right = xe - 70  # right-justified, clear of the switch pill
        x = right - total
        ly = y - 20
        for j, (hexfill, nm) in enumerate(parts):
            pen.lab((x, ly), nm, f.ind, "lm")
            x += d.textlength(nm, font=f.ind) + gap
            _color_chip(d, (x + CHIP / 2, ly), hexfill, size=CHIP)
            x += CHIP
            if j < len(parts) - 1:
                pen.lab((x, ly), sep, f.ind, "lm")
                x += sep_w
        pen.lab((right, y + 16), spots, f.spot, "rm")


def _draw_main_east_low(pen: _Pen, a: Anchors, me_foot: Point) -> None:
    """Main East under the yard, rising to S-R at its switch, then east to Princess beside Main West."""
    f = pen.fonts
    me_turn_x = a.x_lead_sw - (ME_LOW - S[0]) * K
    pen.line(me_foot, (me_turn_x, ME_LOW))
    pen.line((me_turn_x, ME_LOW), (a.x_lead_sw, S[0]))
    pen.dot((a.x_lead_sw, S[0]))
    pen.badge((a.x_lead_sw - 36, S[0] - 28), printed("N0019"))
    pen.lab(((me_foot[0] + me_turn_x) / 2, ME_LOW - 18), bare("N0098"), f.track)

    pen.line((a.x_lead_sw, Y0 + P_GAP), (a.x_end, Y0 + P_GAP))
    pen.lab((a.x_lead_sw + 120, S[0] - 18), bare("N0093"), f.track)
    # Main West, twice, and West Ext along the top.
    pen.lab((a.xb + 470, Y0 - 18), bare("N0099"), f.track)
    pen.lab(((a.x_west_ladder + a.x_east_ladder) / 2, Y0 - 18), bare("N0099"), f.track)
    pen.lab((a.xp - 330, Y0 - 18), bare("N0108"), f.track)


def _draw_shenango(pen: _Pen, a: Anchors) -> None:
    """Princess, the two loop legs to the open octagon, K-1 / K-2, the coke works and the two yards."""
    d, f = pen.d, pen.fonts
    y2 = Y0 + P_GAP
    princess = (a.xp, Y0)
    xover_foot = (a.xp - P_GAP, y2)
    xover_mid = ((princess[0] + xover_foot[0]) / 2, (princess[1] + xover_foot[1]) / 2)
    pen.line(princess, xover_foot)
    pen.dot(princess)
    pen.dot(xover_mid)
    pen.dot(xover_foot)
    pen.lab((xover_mid[0], Y0 - 48), station("st:princess"), f.cp)
    pen.badge((xover_mid[0] + 46, xover_mid[1] + 4), printed("N0049"))

    y_top = Y0 - 100
    y_bot = y2 + 100
    k1_leg = (a.x_loop_sw + 110, y_top)
    k2_leg = (a.x_loop_sw + 110, y_bot)
    pen.line((a.x_loop_sw, Y0), k1_leg)
    pen.line(k1_leg, (a.x_tr, y_top))
    top_r = (a.x_vert, y_top + CORNER)
    bot_r = (a.x_vert, y_bot - CORNER)
    pen.line((a.x_tr, y_top), top_r)
    pen.line((a.x_loop_sw, y2), k2_leg)
    pen.line(k2_leg, (a.x_tr, y_bot))
    pen.line((a.x_tr, y_bot), bot_r)
    pen.line(top_r, bot_r)
    pen.dot((a.x_loop_sw, Y0))
    pen.dot((a.x_loop_sw, y2))
    pen.badge((a.x_loop_sw - 48, Y0 - 28), printed("N0011"))
    pen.badge((a.x_loop_sw - 48, y2 + 28), printed("N0017"))

    k_x = (a.x_loop_sw + a.x_end) / 2
    k1 = printed("N0096")
    pen.lab((k_x, Y0 - 18), k1, f.track)
    pen.lab((k_x, y2 + 18), printed("N0097"), f.track)
    ind_y = (Y0 + y2) / 2
    tl = k_x - d.textlength(k1, font=f.track) / 2
    _color_chip(d, (tl - CHIP / 2 - 10, ind_y), "000000", size=CHIP)
    pen.lab((tl, ind_y), station("st:coke-works"), f.ind, "lm")
    pen.lab(((k1_leg[0] + a.x_tr) / 2, y_top - 22), "McKee's Rocks / Scully Yard", f.note)
    pen.lab(((k2_leg[0] + a.x_tr) / 2, y_bot + 22), "McKeesport / Demmler Yard", f.note)


def draw() -> Image.Image:
    """The whole map, west to east: West Yard, Barn, the two ladders and the yard, Main East, Shenango."""
    a = anchors()
    img = Image.new("RGB", (int(a.x_vert + 70), int(ME_LOW + 110)), BG)
    pen = _Pen(ImageDraw.Draw(img), load_fonts())
    _draw_west_yard(pen, a)
    _draw_barn(pen, a)
    # South Yard's ladder runs down-right; Main East goes down its west side.
    west = _Ladder((a.x_west_ladder, S[0]), (a.x_west_ladder + 4 * G * K, S[4]))
    _draw_ladder(pen, west, ("N0015", "N0018", "N0020", "N0013"), 36)
    me_foot = (a.turn_x + (ME_LOW - ME_HI) * K, ME_LOW)
    pen.line((a.turn_x, ME_HI), me_foot)
    # East End's ladder runs down-left.
    east = _Ladder((a.x_east_ladder, S[0]), (a.x_east_ladder - 4 * G * K, S[4]))
    _draw_ladder(pen, east, ("N0010", "N0009", "N0026", "N0008"), -36)
    _draw_east_crossover(pen, a)
    _draw_yard_tracks(pen, a, west, east)
    _draw_main_east_low(pen, a, me_foot)
    _draw_shenango(pen, a)
    return img


def main() -> None:
    img = draw()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT)
    print(f"{OUT} {img.size}")


if __name__ == "__main__":
    main()
