#!/usr/bin/env python3
"""Main-level framing drawings: the framing plan for the whole level, the typical shelf section, the riser block
on the existing back L-girder, the new front girders (1x2 web on the face over a flat 1x3 flange, joists butted to the web), the girder
junctions, and the build sequence. Needs reportlab and shapely (room outlines from main_level_geometry).

Section geometry is in real inches, elevation 0 = top of the 3/4 ply subroadbed at the 0" grade (the SW peninsula
and the closet boxes past the helix); the north and west shelf decks are at -1 (-1.03) under 1 in foam. Staging deck top = -15. The framing plan is in room inches (x east, y south), the same as the cut plan.
Writes to the current directory unless given a path: run it from docs/benchwork/main_level/ (or pass
docs/benchwork/main_level/main_level_joist_construction.pdf) so the output stays in docs/.
"""
import sys

from reportlab.lib.colors import Color, black
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from main_level_geometry import (CLOSET, CLOSET_DECK, F_CL, F_NW, F_SW, NORTH, PEN, SW_TOP, WALL_GAP, WALLS, WEST)

OUT = sys.argv[1] if len(sys.argv) > 1 else "main_level_joist_construction.pdf"
PW, PH = landscape(letter)
PAGES = 7

# ---- stack (inches) ----
# North and west shelves (2026-12-06): the joists sit straight on the back L-girder flange and on the front girder's
# 1x3 flange, with no riser blocks, so their deck top is at -1 (-1.03). 1 in foam on top brings the grade back to 0
# and leaves room to carve below it. The SW peninsula, F3 and the closet boxes past the helix stay at 0. The SW closet strip
# drops with the west shelf.
PLY = 0.72            # 3/4 ply as measured
FLANGE_TOP = -3.25                          # existing back L-girder (as installed)
FLANGE_BOT = FLANGE_TOP - 0.75
WEB_BOT = FLANGE_BOT - 3.5
J_BOT = FLANGE_TOP                          # shelf joist (1x2 on edge) sits on the flange
J_TOP = J_BOT + 1.5
SHELF_TOP = J_TOP + PLY                     # shelf deck top, -1.03
FOAM = 1.0                                  # 1 in foam board on the shelf deck
PJ_TOP, PJ_BOT = -PLY, -PLY - 1.5           # peninsula joist, deck at 0
BLOCK_TOP, BLOCK_BOT = PJ_TOP, PJ_TOP - 2.5   # 1x3 riser block on a peninsula girder, top flush with the joist
# front girders: 1x2 web on edge, flush with the joist tops; 1x3 flange flat under it carries the joists. Its flange
# is level with the back girder flanges, so the girders meet them end to end (sheet 4).
FG_TOP = J_TOP
FG_FL_TOP = J_BOT     # web bottom = flange top = joist bottom
FG_BOT = FG_FL_TOP - 0.75
STAGING_TOP = -15.0
STAGING_RAIL = STAGING_TOP + 0.236 + 0.160  # 6 mm cork + Atlas code 83
DEPTH = 24.0          # shelf depth used for the typical section (west wall)
EDGE = DEPTH          # deck edge, from the wall
FG_OUT = EDGE         # west girder: web outer face on the deck edge
FG_WEB_IN = FG_OUT - 0.75
FG_FL_IN = FG_OUT - 2.5
ROD_X = (FG_FL_IN + FG_WEB_IN) / 2   # rod through the flange's joist bearing, between joists
GIRDER_X0 = 0.0       # existing girder: web against the wall, flange on top
WEB_X1 = GIRDER_X0 + 0.75
FLANGE_X1 = GIRDER_X0 + 1.5
BLOCK_L = 3.0
JOIST_X0 = 0.125      # 1/8 off the wall
BLOCK_X0 = JOIST_X0  # wall end square, flush with the joist end
CLIP = 1.0                                  # 1 x 1 45 deg chamfer on the bottom front corner, below the joist

# ---- framing plan (room inches) ----
Y_WALL_N, X_WALL_W = 47.5, 4.5
NG = (62.625, 65.125)              # north front girder flange, y; set back to the eased corner's front edge
NG_WEB = (63.5, 64.25)             # north web, centred on its flange: joists butt the back, lookouts the front
NG_X = (X_WALL_W + WALL_GAP, 158.5 - WALL_GAP)
WG = (26.0, 28.5)                  # west front girder flange, x; web on the deck edge
WG_WEB = (27.75, 28.5)
PG_N, PG_S = (218.5, 220.0), (247.0, 248.5)   # existing peninsula girders, 18 in in from each edge
PG_X1 = 100.0                      # drawn to here; verify the as-built end
# West girder (as built, 2026-12-06): its flange butts the north girder's flange and the peninsula's north girder
# flange (pocket screws); the web runs past each flange end and butts the web beyond. A short section of the same
# L-girder spans the peninsula girders, so the -1 shelf edge is carried to the SW closet corner.
WG_Y = (NG[1], PG_N[0])            # west flange: north flange edge to the peninsula's north girder
WS_Y = (PG_N[1], PG_S[0])          # short section flange, between the peninsula girders
WEB_PG_N = (PG_N[0] + PG_N[1]) / 2   # the two webs meet over the middle of the peninsula's north girder flange
WEB_PG_S = (PG_S[0] + PG_S[1]) / 2
NG_FL_X0 = X_WALL_W + 1.5          # north flange butts the west back girder's 1x2 flange; the web runs on over it
SPLICE = (X_WALL_W + 0.75, NG_FL_X0 + 1.75)   # 1x3 splice plate under that joint, 2-1/2 square
N_RODS = (X_WALL_W + 154 / 3, X_WALL_W + 2 * 154 / 3)
W_RODS = (WG_Y[0] + (PG_N[0] - WG_Y[0]) / 3, WG_Y[0] + 2 * (PG_N[0] - WG_Y[0]) / 3)
# joist stations (centres); every deck seam lands on a joist
N_JOISTS = [5.0, 21.0, 37.0, 53.0, 69.0, 85.0, 100.625, 116.625, 132.625, 148.625, 158.0]   # N1/N2 at 100.625
W_JOISTS = [71.0, 84.17, 97.33, 110.5, 125.44, 140.38, 155.31, 170.25, 185.19, 200.125]     # N/W 71, W1/W2 110.5
P_JOISTS = [5.375, 17.0, 28.875, 37.5, 46.5, 62.65, 78.8, 92.5, 104.5]   # beside the west web (W3/G4 28.5), F3/G1 46.5, G1/G2 78.8
Y_RIM = W_JOISTS[-1]               # last west joist runs on as the rim under F3
X_RIM_END = 46.5
X_NW_END = 38.5                    # the y 71 joist runs on under the NW fillet
SWT = unary_union([SW_TOP, box(X_WALL_W + WALL_GAP, 200.5, 28.4, 266.5)])
# closet: three 1x3 boxes on edge. The north and south boxes run the full depth from the wall openings to the
# east wall; a short box fills the east wall between them, its front rail under the inside edge of the helix track
CL_N, CL_S = (47.5, 65.0), (114.5, 131.5)          # north / south boxes (y), x 163 to the east wall; south as built, 15-1/2 joists
CL_BOX_X = [163.0, 181.0, 199.0, 217.0]           # their cross pieces (x), ends included, 18 in o.c.
X_CL_E = 204.0                                     # east box front edge, 13 in off the wall
CL_E_Y = [65.0, 77.25, 89.5, 101.75, 114.5]        # east box cross pieces (y), ends included; B2/B3 seam at 89.5
# B1 (the 0 in board from the helix to the south opening): on the helix at its post, a 1x3 joist on the wall stub,
# and a pair of 3/8 rods through its 10 in straight, halfway (as plywood_cut_plan.py)
X_B1_ROD, Y_B1, B1_ROD_OFF = 142.5, 121.45, 4.0

WOOD = Color(0.93, 0.85, 0.70)
WOOD_DK = Color(0.86, 0.74, 0.55)
NEW = Color(0.80, 0.35, 0.10)
PLYC = Color(0.96, 0.90, 0.76)
STEEL = Color(0.55, 0.57, 0.60)
CORK = Color(0.80, 0.62, 0.42)
ACCENT = Color(0.70, 0.12, 0.10)
DIMC = Color(0.10, 0.25, 0.55)
GREY = Color(0.45, 0.45, 0.45)
WALL = Color(0.82, 0.82, 0.82)
DECK = Color(0.97, 0.95, 0.90)
EXIST = Color(0.55, 0.55, 0.60)
CLOSETC = Color(0.20, 0.45, 0.30)
STEPC = Color(0.42, 0.28, 0.62)     # 1x3 on edge along the -1 / 0 step
LOWC = Color(0.86, 0.92, 0.97)      # deck at -1 (north and west shelves, SW closet strip)
LOW_ZONE = unary_union([NORTH, WEST, F_NW, CLOSET, F_CL])


class View:
    def __init__(self, c, ox, oy, scale, xref=0.0, yref=0.0):
        """(xref, yref) in real inches lands on page point (ox, oy)."""
        self.c, self.ox, self.oy, self.k = c, ox, oy, 72.0 / scale
        self.xref, self.yref = xref, yref

    def p(self, x, y):
        return self.ox + (x - self.xref) * self.k, self.oy + (y - self.yref) * self.k

    def rect(self, x0, y0, x1, y1, fill=WOOD, stroke=black, lw=0.8, dash=None, xcut=False):
        c = self.c
        (a, b), (d, e) = self.p(min(x0, x1), min(y0, y1)), self.p(max(x0, x1), max(y0, y1))
        c.saveState()
        c.setLineWidth(lw)
        c.setStrokeColor(stroke)
        if dash:
            c.setDash(*dash)
        if fill is not None:
            c.setFillColor(fill)
        c.rect(a, b, d - a, e - b, stroke=1, fill=0 if fill is None else 1)
        if xcut:  # lumber cut in section (end grain)
            c.setLineWidth(0.4)
            c.line(a, b, d, e)
            c.line(a, e, d, b)
        c.restoreState()

    def poly(self, pts, fill=WOOD, lw=0.8, dash=None):
        c = self.c
        c.saveState()
        c.setLineWidth(lw)
        if dash:
            c.setDash(*dash)
        path = c.beginPath()
        path.moveTo(*self.p(*pts[0]))
        for q in pts[1:]:
            path.lineTo(*self.p(*q))
        path.close()
        if fill is not None:
            c.setFillColor(fill)
        c.drawPath(path, stroke=1, fill=0 if fill is None else 1)
        c.restoreState()

    def line(self, x0, y0, x1, y1, lw=0.6, color=black, dash=None):
        c = self.c
        c.saveState()
        c.setLineWidth(lw)
        c.setStrokeColor(color)
        if dash:
            c.setDash(*dash)
        c.line(*self.p(x0, y0), *self.p(x1, y1))
        c.restoreState()

    def text(self, x, y, s, size=7, color=black, anchor="l", bold=False, dx=0, dy=0):
        c = self.c
        c.saveState()
        c.setFillColor(color)
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        a, b = self.p(x, y)
        a += dx
        b += dy
        if anchor == "c":
            c.drawCentredString(a, b, s)
        elif anchor == "r":
            c.drawRightString(a, b, s)
        else:
            c.drawString(a, b, s)
        c.restoreState()

    def leader(self, x, y, tx, ty, s, size=7, anchor="l", color=black):
        """Leader from point (x,y) to label at (tx,ty)."""
        self.line(x, y, tx, ty, lw=0.4, color=color)
        a, b = self.p(x, y)
        self.c.saveState()
        self.c.setFillColor(color)
        self.c.circle(a, b, 1.2, stroke=0, fill=1)
        self.c.restoreState()
        lines = s.split("\n")
        for i, ln in enumerate(lines):
            self.text(tx, ty, ln, size=size, anchor=anchor, color=color,
                      dx=(3 if anchor == "l" else -3), dy=-2 - i * (size + 1.5))

    def dim_v(self, x, y0, y1, label, side="r", size=7, color=DIMC):
        self.line(x, y0, x, y1, lw=0.5, color=color)
        for y in (y0, y1):
            self.line(x - 0.12 * 72 / self.k, y, x + 0.12 * 72 / self.k, y, lw=0.5, color=color)
        ym = (y0 + y1) / 2
        self.text(x, ym, label, size=size, color=color, anchor="l" if side == "r" else "r",
                  dx=4 if side == "r" else -4, dy=-2)

    def dim_h(self, y, x0, x1, label, size=7, color=DIMC, above=True):
        self.line(x0, y, x1, y, lw=0.5, color=color)
        for x in (x0, x1):
            self.line(x, y - 0.12 * 72 / self.k, x, y + 0.12 * 72 / self.k, lw=0.5, color=color)
        self.text((x0 + x1) / 2, y, label, size=size, color=color, anchor="c",
                  dy=3 if above else -9)

    def screw(self, x0, y0, x1, y1):
        self.line(x0, y0, x1, y1, lw=1.1, color=ACCENT)
        a, b = self.p(x0, y0)
        self.c.saveState()
        self.c.setFillColor(ACCENT)
        self.c.circle(a, b, 1.6, stroke=0, fill=1)
        self.c.restoreState()


def ply(v, x0, x1, y_top, thick, dash=None, fill=PLYC):
    v.rect(x0, y_top - thick, x1, y_top, fill=fill, dash=dash)
    if not dash:
        for f in (1 / 3, 2 / 3):  # veneer lines
            v.line(x0, y_top - thick * f, x1, y_top - thick * f, lw=0.25, color=GREY)


def track(v, xc, y_base, cork=True, dash=None):
    """HO track in section: cork, tie, two rails (rail gauge 0.65)."""
    y = y_base
    if cork:
        v.poly([(xc - 1.0, y), (xc + 1.0, y), (xc + 0.85, y + 0.236), (xc - 0.85, y + 0.236)],
               fill=CORK if not dash else None, lw=0.4, dash=dash)
        y += 0.236
    v.rect(xc - 0.53, y, xc + 0.53, y + 0.077, fill=Color(0.35, 0.25, 0.2) if not dash else None,
           lw=0.3, dash=dash)
    for r in (-0.325, 0.325):
        v.rect(xc + r - 0.03, y + 0.077, xc + r + 0.03, y + 0.160, fill=black if not dash else None,
               lw=0.3, dash=dash)


def header(c, title, sub, page, pages, level="main level"):
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(36, PH - 40, title)
    c.setFont("Helvetica", 8.5)
    c.setFillColor(GREY)
    c.drawString(36, PH - 54, sub)
    c.drawRightString(PW - 36, PH - 40, f"HART {level}  |  sheet {page} of {pages}")
    c.drawRightString(PW - 36, PH - 54, "Dimensions in inches. 0.00 = top of 3/4 ply subroadbed (0\" grade).")
    c.setStrokeColor(black)
    c.setLineWidth(0.8)
    c.line(36, PH - 60, PW - 36, PH - 60)


def footer_note(c, lines, y=40, x=36, size=7.5, lead=10, color=GREY):
    c.setFont("Helvetica", size)
    c.setFillColor(color)
    for i, s in enumerate(lines):
        c.drawString(x, y + (len(lines) - 1 - i) * lead, s)


def scale_label(v, x, y, s):
    v.text(x, y, s, size=8, bold=True)


def frac(v, den=8):
    """Inches to the nearest 1/den, e.g. 23-7/8."""
    n = round(v * den)
    whole, rem = divmod(n, den)
    if rem == 0:
        return f"{whole}"
    while rem % 2 == 0:
        rem, den = rem // 2, den // 2
    return f"{whole}-{rem}/{den}" if whole else f"{rem}/{den}"


# ---------------------------------------------------------------- framing members (room inches)
def front_edge_y(x):
    hit = LineString([(x, 40), (x, 90)]).intersection(NORTH)
    return hit.bounds[3]


def deck_span(geom, x=None, y=None):
    line = LineString([(x, 40), (x, 320)]) if x is not None else LineString([(0, y), (230, y)])
    hit = line.intersection(geom)
    return None if hit.is_empty else hit.bounds


def members():
    """Every new framing member as (kind, x0, y0, x1, y1, length, stock). Length is along the member."""
    m = []

    def add(kind, x0, y0, x1, y1, stock="1x2"):
        length = max(x1 - x0, y1 - y0)
        m.append((kind, x0, y0, x1, y1, length, stock))

    # front girders: both run onto the seats; the west web starts on the north flange and is cut where the NW joist
    # and the rim cross on its flange
    add("girder", NG_FL_X0, NG[0], NG_X[1], NG[1], "1x3")                         # north flange
    add("girder_web", NG_X[0], NG_WEB[0], NG_X[1], NG_WEB[1])                      # north web
    add("girder", WG[0], WG_Y[0], WG[1], WG_Y[1], "1x3")                           # west flange
    cuts = [NG_WEB[1], W_JOISTS[0] - 0.375, W_JOISTS[0] + 0.375, Y_RIM - 0.375, Y_RIM + 0.375, WEB_PG_N]
    for y0, y1 in zip(cuts[::2], cuts[1::2]):
        add("girder_web", WG_WEB[0], y0, WG_WEB[1], y1)                            # west web pieces
    add("girder", WG[0], WS_Y[0], WG[1], WS_Y[1], "1x3")                           # short section, flange
    add("girder_web", WG_WEB[0], WEB_PG_N, WG_WEB[1], WEB_PG_S)                    # short section, web
    add("splice", SPLICE[0], NG[0], SPLICE[1], NG[1], "1x3")                       # NW joint splice plate
    for x in N_JOISTS:
        add("joist", x - 0.375, Y_WALL_N + WALL_GAP, x + 0.375, NG_WEB[0])
        y1 = Y_NW_STOP if x < X_NW_END + 0.5 else front_edge_y(x)
        add("lookout", x - 0.375, NG_WEB[1], x + 0.375, y1)
    for y in W_JOISTS:
        x1 = X_NW_END if y == W_JOISTS[0] else X_RIM_END if y == Y_RIM else WG_WEB[0]
        add("joist", X_WALL_W + WALL_GAP, y - 0.375, x1, y + 0.375)
    for x in P_JOISTS:
        y0, y1 = deck_span(SWT, x=x)[1], deck_span(SWT, x=x)[3]
        if x <= X_RIM_END:
            y0 = Y_RIM + 0.375 + (0.75 if x > WG[1] else 0.0)   # 0 in joists butt the step rim
        add("pjoist", x - 0.375, y0, x + 0.375, y1)
    # the 1 in step where the -1 shelf meets F3 (0): 1x3 on edge, tops at the 0 in joist top
    add("step", WG[1], W_JOISTS[-2] + 0.375, WG[1] + 0.75, Y_RIM - 0.375, "1x3")            # F3 / W2, on the web face
    add("step", WG[1], Y_RIM + 0.375, X_RIM_END, Y_RIM + 1.125, "1x3")                        # step rim under F3
    # seam blocking between the -1 joists (W2 / W3 joint); the east block butts the west web
    for xa, xb in ((P_JOISTS[0] + 0.375, P_JOISTS[1] - 0.375), (P_JOISTS[1] + 0.375, WG_WEB[0])):
        add("block", xa, 206.5 - 0.375, xb, 206.5 + 0.375)
    # closet: north and south boxes full depth, then the short east box between them
    for y0, y1 in (CL_N, CL_S):
        add("cl_ledger" if y0 == Y_WALL_N else "cl_rail", 163.0, y0, 217.0, y0 + 0.75, "1x3")
        add("cl_rail" if y0 == Y_WALL_N else "cl_ledger", 163.0, y1 - 0.75, 217.0, y1, "1x3")
        for i, x in enumerate(CL_BOX_X):
            x0 = x if i == 0 else x - 0.75 if i == len(CL_BOX_X) - 1 else x - 0.375
            add("cl_joist", x0, y0 + 0.75, x0 + 0.75, y1 - 0.75, "1x3")
    add("cl_ledger", 216.25, CL_N[1], 217.0, CL_S[0], "1x3")
    add("cl_rail", X_CL_E, CL_N[1], X_CL_E + 0.75, CL_S[0], "1x3")
    for i, y in enumerate(CL_E_Y):
        y0 = y if i == 0 else y - 0.75 if i == len(CL_E_Y) - 1 else y - 0.375
        add("cl_joist", X_CL_E + 0.75, y0, 216.25, y0 + 0.75, "1x3")
    # closet strip at the south end of the west wall: same 1x3 grid; the rail runs on to the peninsula girder
    # The west wall girder stops at the north peninsula girder, so the strip has its own ledger on the west wall too.
    add("cl_ledger", X_WALL_W, 301.75, 18.5, 302.5, "1x3")
    add("cl_ledger", X_WALL_W, 266.625, X_WALL_W + 0.75, 301.75, "1x3")
    add("cl_rail", 17.75, PG_S[0], 18.5, 301.75, "1x3")
    for y in (267.0, 284.0):
        add("cl_joist", X_WALL_W + 0.75, y - 0.375, 24.5 if y == 267.0 else 17.75, y + 0.375, "1x3")
    add("b1_joist", 157.75, Y_B1 - 7.0, 158.5, Y_B1 + 7.0, "1x3")
    return m


Y_NW_STOP = W_JOISTS[0] - 0.375


def riser_blocks():
    """(x0, y0, x1, y1) for each 1x3 riser block: only the 0 in peninsula joists, east of the west girder. The north
    and west shelf joists (and the two peninsula joists inside the -1 strip) sit straight on their girders."""
    b = []
    for x in [x for x in P_JOISTS if x > WG[1]]:
        for g in (PG_N, PG_S):
            yc = (g[0] + g[1]) / 2
            b.append((x + 0.375, yc - BLOCK_L / 2, x + 1.125, yc + BLOCK_L / 2))
    return b


class PlanView:
    """Room inches (x east, y south) onto the page; y runs down the page."""

    def __init__(self, c, ox, oy, k, x0, y0):
        self.c, self.ox, self.oy, self.k, self.x0, self.y0 = c, ox, oy, k, x0, y0

    def p(self, x, y):
        return self.ox + (x - self.x0) * self.k, self.oy - (y - self.y0) * self.k

    def geom(self, g, fill=None, stroke=black, lw=0.5, dash=None):
        polys = g.geoms if hasattr(g, "geoms") else [g]
        c = self.c
        for poly in polys:
            if poly.is_empty or poly.geom_type != "Polygon":
                continue
            c.saveState()
            c.setLineWidth(lw)
            if stroke is not None:
                c.setStrokeColor(stroke)
            if dash:
                c.setDash(*dash)
            path = c.beginPath()
            for ring in [poly.exterior] + list(poly.interiors):
                pts = list(ring.coords)
                path.moveTo(*self.p(*pts[0]))
                for q in pts[1:]:
                    path.lineTo(*self.p(*q))
                path.close()
            if fill is not None:
                c.setFillColor(fill)
            c.drawPath(path, stroke=1 if stroke is not None else 0, fill=0 if fill is None else 1)
            c.restoreState()

    def rect(self, x0, y0, x1, y1, fill=None, stroke=black, lw=0.4, dash=None):
        self.geom(box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), fill=fill, stroke=stroke, lw=lw, dash=dash)

    def text(self, x, y, s, size=6, color=black, anchor="l", bold=False, dx=0, dy=0):
        c = self.c
        c.saveState()
        c.setFillColor(color)
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        a, b = self.p(x, y)
        {"c": c.drawCentredString, "r": c.drawRightString, "l": c.drawString}[anchor](a + dx, b + dy, s)
        c.restoreState()

    def dot(self, x, y, r=2.2, fill=STEEL):
        a, b = self.p(x, y)
        self.c.saveState()
        self.c.setFillColor(fill)
        self.c.circle(a, b, r, stroke=1, fill=1)
        self.c.restoreState()

    def tag(self, x, y, s, size=7):
        """Detail callout: letter in a circle."""
        a, b = self.p(x, y)
        c = self.c
        c.saveState()
        c.setFillColor(Color(1, 1, 1))
        c.setStrokeColor(ACCENT)
        c.setLineWidth(0.8)
        c.circle(a, b, 6.5, stroke=1, fill=1)
        c.setFillColor(ACCENT)
        c.setFont("Helvetica-Bold", size)
        c.drawCentredString(a, b - 2.5, s)
        c.restoreState()


STYLE = {"girder": (NEW, 0.5), "girder_web": (Color(0.55, 0.20, 0.05), 0.5), "lookout": (WOOD_DK, 0.3), "joist": (WOOD_DK, 0.3), "pjoist": (WOOD_DK, 0.3),
         "block": (NEW, 0.3), "step": (STEPC, 0.3), "splice": (NEW, 0.4), "cl_ledger": (CLOSETC, 0.3), "cl_rail": (CLOSETC, 0.3), "cl_joist": (CLOSETC, 0.3), "b1_joist": (NEW, 0.3)}


# ---------------------------------------------------------------- sheet 1
def sheet_framing_plan(c):
    header(c, "Framing plan - main level, deck removed",
           "Looking down. Orange = new front girders; grey = existing girders.", 1, PAGES)
    v = PlanView(c, ox=40, oy=PH - 74, k=1.86, x0=0.0, y0=43.0)
    v.geom(WALLS, fill=WALL, stroke=GREY, lw=0.4)
    deck = unary_union([NORTH, WEST, F_NW, F_SW, SWT, CLOSET, F_CL, CLOSET_DECK])
    v.geom(deck, fill=DECK, stroke=GREY, lw=0.4, dash=(2, 1.5))
    v.geom(LOW_ZONE, fill=LOWC, stroke=None)
    v.text(95, 52.5, "DECK -1  (foam to 0)", size=6, color=DIMC, anchor="c", bold=True)
    v.text(66, 236, "DECK 0", size=6, color=GREY, anchor="c", bold=True)
    v.geom(PEN, fill=Color(0.90, 0.90, 0.90), stroke=GREY, lw=0.4)
    v.text(107, 136, "HELIX PENINSULA", size=6.5, color=GREY, anchor="c", bold=True)
    v.text(107, 142, "existing 2x4 structure", size=6, color=GREY, anchor="c")

    # existing L-girders (flanges)
    v.rect(X_WALL_W, Y_WALL_N, 158.5, Y_WALL_N + 1.5, fill=EXIST, stroke=None)
    v.rect(X_WALL_W, Y_WALL_N, X_WALL_W + 1.5, PG_N[0], fill=EXIST, stroke=None)   # stops at the peninsula girder
    for g in (PG_N, PG_S):
        v.rect(X_WALL_W + 1.5, g[0], PG_X1, g[1], fill=EXIST, stroke=None)
        v.rect(PG_X1, g[0], PG_X1 + 8, g[1], fill=None, stroke=EXIST, lw=0.5, dash=(1.5, 1.5))

    v.rect(140.3, Y_B1 - 5.0, 158.5, Y_B1 + 5.0, fill=DECK, stroke=GREY, lw=0.4, dash=(2, 1.5))
    mem = members()
    for kind, x0, y0, x1, y1, _, _ in mem:
        fill, lw = STYLE[kind]
        if fill is not None:
            v.rect(x0, y0, x1, y1, fill=fill, stroke=None if kind.startswith("girder") else black, lw=lw)
    for b in riser_blocks():
        v.rect(*b, fill=WOOD, stroke=black, lw=0.25)
    c.saveState()
    a, b = v.p(X_WALL_W + 13, 235)
    c.translate(a, b)
    c.rotate(-90)
    c.setFillColor(DIMC)
    c.setFont("Helvetica-Bold", 6)
    c.drawCentredString(0, 0, "DECK -1")
    c.restoreState()
    for x in N_RODS:
        v.dot(x, (NG[0] + NG_WEB[0]) / 2)
    for y in W_RODS:
        v.dot((WG[0] + WG_WEB[0]) / 2, y)
    for dy in (-B1_ROD_OFF, B1_ROD_OFF):
        v.dot(X_B1_ROD, Y_B1 + dy)

    # labels
    v.text(81, NG[1] + 3.5, f"NORTH FRONT GIRDER  {frac(NG_X[1] - NG_X[0])} wall to wall", size=6, color=NEW,
           anchor="c", bold=True)
    c.saveState()
    a, b = v.p(WG[1] + 3.0, 150)
    c.translate(a, b)
    c.rotate(-90)
    c.setFillColor(NEW)
    c.setFont("Helvetica-Bold", 6)
    c.drawCentredString(0, 0, f"WEST FRONT GIRDER  {frac(WG_Y[1] - WG_Y[0])}")
    c.restoreState()
    v.text(64, PG_N[0] - 2.0, "existing peninsula girder", size=5.5, color=GREY, anchor="c")
    v.text(64, PG_S[1] + 4.5, "existing peninsula girder", size=5.5, color=GREY, anchor="c")
    v.text(PG_X1 + 9, PG_N[1] + 2, "end: verify", size=5, color=GREY)
    v.text(149.4, Y_B1 + 9.0, "B1, 10 in", size=5.5, color=GREY, anchor="c")
    v.text(183, 90, "CLOSET 1x3 BOXES", size=6, color=CLOSETC, anchor="c", bold=True)
    v.text(N_RODS[0], NG[0] - 3.0, "rod", size=5.5, color=GREY, anchor="c")
    v.text(N_RODS[1], NG[0] - 3.0, "rod", size=5.5, color=GREY, anchor="c")
    for y in W_RODS:
        v.text(WG[0] - 1.5, y + 1.2, "rod", size=5.5, color=GREY, anchor="r")
    v.tag(X_WALL_W + 4, NG[1] + 4, "E")
    v.tag(WG[1] + 4.5, NG[1] + 5, "F")
    v.tag(WG[1] + 4, PG_N[0] - 6, "K")
    v.tag(WG[1] + 4, PG_S[1] + 4, "K")
    v.tag(158.5 - 4, NG[1] + 5, "G")
    v.tag(40, 192, "H")

    # legend + notes (page coordinates)
    lx, ly = 498, PH - 86
    rows = [(NEW, "New front girder: 1x2 web (dark) on a 1x3 flange"), (WOOD_DK, "New 1x2 joist or lookout"),
            (WOOD, "1x3 riser block (peninsula girders, 0 in deck only)"), (NEW, "1x2 blocking under a deck seam"),
            (STEPC, "1x3 on edge along the 1 in step (H)"), (LOWC, "Deck at -1: north, west, SW closet strip"),
            (CLOSETC, "Closet 1x3 boxes / grid (wall side, rail, cross piece)"), (EXIST, "Existing L-girder flange"),
            (STEEL, "3/8 rod, 2 per run, over a staging leg")]
    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(black)
    c.drawString(lx, ly, "LEGEND")
    for i, (col, s) in enumerate(rows):
        y = ly - 14 - i * 12
        c.setFillColor(col)
        if col is STEEL:
            c.circle(lx + 5, y + 3, 2.4, stroke=1, fill=1)
        else:
            c.rect(lx, y, 10, 6, stroke=1, fill=1)
        c.setFillColor(black)
        c.setFont("Helvetica", 7.5)
        c.drawString(lx + 16, y, s)
    notes = [
        "Joists run north-south on the north shelf, east-west on the west shelf and north-south on the SW "
        "peninsula, about 16 in o.c. Every deck seam lands on a joist or on blocking.",
        "North girder set back to the wall-stub end, web centred on its flange: joists butt its back, 1x2 lookouts "
        "in line carry the deck to the front edge (up to 7 in). West girder web on the deck edge.",
        f"Rods: nominal at the third points (north x {N_RODS[0]:.0f}, {N_RODS[1]:.0f}; west y {W_RODS[0]:.0f}, "
        f"{W_RODS[1]:.0f}). Move each one over a staging leg; keep every gap under 60 in.",
        "North and west shelves and the SW closet strip: joists straight on the girders, deck at -1, 1 in foam on "
        "top. SW peninsula, F3 and the closet boxes past the helix: deck at 0 on riser blocks. The step runs along the west girder face "
        "(x 28-1/2) and at the closet face (x 163).",
        "E: north girder at the west wall girder. F: west girder into the north girder. K: west girder at the "
        "peninsula girders, with the short section between them (sheet 4). G: wall stub. H: the step at F3 (sheet 5).",
        "Peninsula girders and joist ends at the tip: drawn to x 100; check the as-built girders before cutting "
        "the last two joists.",
        "Closet past the helix: three 1x3 boxes on edge. North and south run full depth to the east wall; a short "
        "13 in box fills the east wall between them, its front rail under the inside edge of the helix track and a "
        "cross piece under the B2/B3 seam (y 89.5). Cross pieces 18 in o.c. in the side boxes, 12-1/4 in the east box.",
        "B1 (0 in board, helix to the south opening): on the helix at its post and on a 1x3 joist on the wall stub. "
        "Past the curve it is 10 in wide to the wall: two 3/8 rods 4 in off the centre line, halfway; a temporary post "
        "under it until then.",
    ]
    y = ly - 14 - len(rows) * 12 - 16
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(lx, y, "NOTES")
    c.setFont("Helvetica", 7.2)
    y -= 12
    for s in notes:
        for ln in simpleSplit(s, "Helvetica", 7.2, 256):
            c.drawString(lx, y, ln)
            y -= 9
        y -= 4

    y -= 6
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(lx, y, "JOIST STATIONS (centres, room inches)")
    c.setFont("Helvetica", 7.2)
    for lbl, xs in (("North, x", N_JOISTS), ("West, y", W_JOISTS), ("Peninsula, x", P_JOISTS)):
        y -= 11
        for ln in simpleSplit(f"{lbl}: " + ", ".join(frac(s) for s in xs), "Helvetica", 7.2, 256):
            c.drawString(lx, y, ln)
            y -= 9
        y += 9
    footer_note(c, ["Room inches: x east from the west wall corner, y south from the north wall line (same as the "
                    "cut plan). Plan about 1:39 - work from the stations, not the drawing."], y=22, size=7)


# ---------------------------------------------------------------- sheet 2
def sheet_section(c):
    header(c, "Typical shelf section - west wall at -1 (north wall the same, girder set back)",
           "Section through a joist, perpendicular to the wall. Joists straight on both girders, no riser blocks.",
           2, PAGES)
    v = View(c, ox=70, oy=528, scale=4, xref=-2.0, yref=5.6)
    foam_top = SHELF_TOP + FOAM

    v.rect(-2.0, STAGING_TOP - 1.2, 0, 5.6, fill=WALL, lw=0.6)
    v.text(-1.0, -8, "WALL", size=7, anchor="c", color=GREY)

    # +4.25 ledge (reference): its risers now stand on the -1 deck (or on the foam)
    ph = (2, 2)
    v.rect(JOIST_X0, foam_top, JOIST_X0 + 1.5, 3.75, fill=None, dash=ph, lw=0.6)
    ply(v, 0.25, 8.25, 3.75 + 0.47, 0.47, dash=ph)
    track(v, 3.5, 4.22, dash=ph)
    track(v, 6.0, 4.22, dash=ph)
    v.leader(8.25, 4.0, 10.0, 4.6, "+4.25 ledge: 1/2 ply on risers (reference only)", color=GREY)

    v.rect(0.25, SHELF_TOP, EDGE, foam_top, fill=Color(0.80, 0.90, 0.97), dash=(3, 2), lw=0.6)
    ply(v, 0.25, EDGE, SHELF_TOP, PLY)
    track(v, 13.5, foam_top)
    track(v, 16.0, foam_top)

    v.rect(JOIST_X0, J_BOT, FG_WEB_IN, J_TOP, fill=WOOD)

    v.rect(GIRDER_X0, FLANGE_BOT, FLANGE_X1, FLANGE_TOP, xcut=True)
    v.rect(GIRDER_X0, WEB_BOT, WEB_X1, FLANGE_BOT, xcut=True)

    # new front girder (cut)
    v.rect(FG_WEB_IN, FG_FL_TOP, FG_OUT, FG_TOP, xcut=True)
    v.rect(FG_FL_IN, FG_BOT, FG_OUT, FG_FL_TOP, xcut=True)
    # fascia, later
    v.rect(EDGE, FG_BOT - 0.25, EDGE + 0.25, foam_top, fill=None, dash=(2, 2), lw=0.5)

    # rod (beyond the cut, between joists)
    v.line(ROD_X, FG_FL_TOP + 0.35, ROD_X, STAGING_TOP - PLY - 0.4, lw=1.4, color=STEEL, dash=(4, 2))
    for y in (FG_FL_TOP, FG_BOT - 0.1, STAGING_TOP, STAGING_TOP - PLY - 0.1):
        v.rect(ROD_X - 0.4, y, ROD_X + 0.4, y + 0.1, fill=STEEL, lw=0.3)

    ply(v, 0.0, EDGE + 0.5, STAGING_TOP, PLY)
    for xc in (5.0, 9.5, 14.0, 18.5):
        track(v, xc, STAGING_TOP)
    v.text(12, STAGING_TOP - PLY - 0.8, "STAGING LEVEL deck (existing)", size=7, anchor="c", color=GREY)

    v.dim_v(13.0, J_BOT, STAGING_RAIL, f"{J_BOT - STAGING_RAIL:.2f} clear")
    v.dim_v(EDGE + 0.9, FG_BOT, STAGING_RAIL, f"{FG_BOT - STAGING_RAIL:.2f} clear")
    v.dim_v(GIRDER_X0 + 1.2, WEB_BOT, STAGING_RAIL, f"{WEB_BOT - STAGING_RAIL:.2f} clear")
    v.dim_v(EDGE + 0.9, SHELF_TOP, foam_top, "1 foam")
    v.dim_h(-12.6, 0, EDGE, f"{DEPTH:.0f} shelf depth (west wall; north wall 23-1/2 tapering to 17-1/2)")

    v.leader(GIRDER_X0 + 0.4, -6.2, 5.0, -6.9, "Existing L-girder: 1x4 web + 1x2 flange,\n"
             "flange top -3.25 (as installed)")
    v.leader(5.0, (J_TOP + J_BOT) / 2, 6.0, -5.2, "1x2 joist sits straight on the back flange:\n"
             "glue + #6 x 1-1/2 up through the flange, pilot")
    v.leader(17.5, (J_TOP + J_BOT) / 2, 10.0, 1.4, "1x2 joist on edge, about 16\" o.c., butts\nthe front web, sits on the flange")
    v.leader(FG_FL_IN + 0.3, FG_BOT + 0.3, 26.3, -3.0,
             "Front girder: 1x2 web on edge\non the face, flush with the joists;\n1x3 flange flat under it, level\n"
             "with the back flange (sheet 3)")
    v.leader(EDGE + 0.2, 0.2, 26.3, 1.6, "fascia on the front web,\nlater")
    v.leader(ROD_X, -10.0, 26.3, -10.0, "3/8-16 threaded rod, 2 per run,\nover a staging leg, through the\n"
             "flange between joists (sheet 3)")
    v.leader(20.5, SHELF_TOP - PLY / 2, 18.5, -6.3, "3/4 ply subroadbed (0.72 measured),\nglued + screwed to joists; top -1")
    v.leader(9.0, SHELF_TOP + FOAM / 2, 9.0, 3.3, "1 in foam board, top at 0: carve it for\n"
             "anything below grade", color=DIMC)

    ex, ey = 560, 170
    c.setFont("Helvetica-Bold", 8)
    c.setFillColor(black)
    c.drawString(ex, ey, "ELEVATIONS")
    rows = [(foam_top, "top of 1 in foam (grade 0)"), (SHELF_TOP, "top of 3/4 ply, north + west shelves"),
            (J_TOP, "joist top = front web top"), (J_BOT, "joist bottom = both flange tops"),
            (FG_BOT, "front + back flange bottom"),
            (WEB_BOT, "back girder web bottom"), (STAGING_RAIL, "staging railhead"),
            (STAGING_TOP, "staging deck top")]
    c.setFont("Helvetica", 7.5)
    for i, (y, s_) in enumerate(rows):
        c.drawRightString(ex + 32, ey - 12 - i * 10, f"{y:.2f}")
        c.drawString(ex + 40, ey - 12 - i * 10, s_)

    footer_note(c, [
        "The deck top lands at -1.03 (3.25 - 1.50 - 0.72), so 1 in foam finishes 1/32 below the 0 in deck on the "
        "peninsula and in the closet boxes: within tolerance. The track runs on the foam at 0, or down into it.",
        "North wall: the girder is set back to the wall-stub end with its web centred; 1x2 lookouts in line with the "
        "joists carry the deck to the front edge (sheet 3, N). Track = 0.236 cork + 0.160 Atlas code 83.",
        "Scale 1:4 on Letter landscape. Lumber cut in section shows an X; the joist is in side view. Ledge risers "
        "are 1 in taller than before if they stand on the ply.",
    ], y=22, size=7)


def block_pts():
    # square at the wall end (full bearing on the flange), a 45 deg chamfer on the bottom front corner
    return [(BLOCK_X0, BLOCK_TOP), (BLOCK_X0 + BLOCK_L, BLOCK_TOP), (BLOCK_X0 + BLOCK_L, BLOCK_BOT + CLIP),
            (BLOCK_X0 + BLOCK_L - CLIP, BLOCK_BOT), (BLOCK_X0, BLOCK_BOT)]


# ---------------------------------------------------------------- sheet 3
def sheet_front(c):
    header(c, "Details - front girder: 1x2 web on the face, 1x3 flange under it",
           "C: west, at a joist.  D: between joists, at a rod.  N: north girder, joist and lookout.  "
           "All cut across the girder.", 3, PAGES)
    mid = (J_TOP + J_BOT) / 2
    jx = (FG_FL_IN + FG_WEB_IN) / 2
    wx = (FG_WEB_IN + FG_OUT) / 2

    x0 = FG_FL_IN - 2.5
    f = View(c, ox=40, oy=470, scale=2, xref=x0, yref=0.9)
    f.text(x0, 0.9, "C   WEST, AT A JOIST   1:2", size=9, bold=True, dy=4)
    ply(f, x0, EDGE, 0, PLY)
    f.rect(x0, J_BOT, FG_WEB_IN, J_TOP, fill=WOOD)
    f.rect(FG_WEB_IN, FG_FL_TOP, FG_OUT, FG_TOP, xcut=True)
    f.rect(FG_FL_IN, FG_BOT, FG_OUT, FG_FL_TOP, xcut=True)
    f.screw(jx, FG_BOT - 0.15, jx, FG_FL_TOP + 0.6)
    f.screw(wx, FG_BOT - 0.15, wx, FG_FL_TOP + 0.6)
    f.dim_v(FG_OUT + 0.4, FG_TOP, FG_FL_TOP, "1-1/2")
    f.dim_v(FG_OUT + 0.4, FG_FL_TOP, FG_BOT, "3/4")
    f.dim_h(FG_BOT - 0.4, FG_FL_IN, FG_OUT, "2-1/2", above=False)
    f.text(x0 + 0.2, mid, "1x2 joist", size=7, dy=-2)
    f.leader(jx, FG_BOT - 0.1, x0, -4.4, "#6 x 1-1/4 up through the flange\ninto each joist, pilot", color=ACCENT)
    f.leader(wx, FG_BOT - 0.1, x0, -5.4, "girder: glue + #6 x 1-1/4 up through\nthe flange into the web every 8\"",
             color=ACCENT)

    x1 = FG_FL_IN - 1.0
    g = View(c, ox=265, oy=470, scale=2, xref=x1, yref=0.9)
    g.text(x1, 0.9, "D   BETWEEN JOISTS, AT A ROD   1:2", size=9, bold=True, dy=4)
    ply(g, x1, EDGE, 0, PLY)
    g.rect(FG_WEB_IN, FG_FL_TOP, FG_OUT, FG_TOP, xcut=True)
    g.rect(FG_FL_IN, FG_BOT, FG_OUT, FG_FL_TOP, xcut=True)
    g.line(ROD_X, FG_FL_TOP + 0.6, ROD_X, FG_BOT - 1.4, lw=3, color=STEEL)
    g.line(ROD_X, FG_BOT - 1.4, ROD_X, FG_BOT - 1.9, lw=3, color=STEEL, dash=(2, 2))
    for y in (FG_FL_TOP, FG_BOT - 0.1):
        g.rect(ROD_X - 0.55, y, ROD_X + 0.55, y + 0.1, fill=STEEL, lw=0.3)
    g.rect(ROD_X - 0.28, FG_FL_TOP + 0.1, ROD_X + 0.28, FG_FL_TOP + 0.38, fill=STEEL, lw=0.3)
    g.rect(ROD_X - 0.28, FG_BOT - 0.38, ROD_X + 0.28, FG_BOT - 0.1, fill=STEEL, lw=0.3)
    g.leader(ROD_X - 0.3, FG_FL_TOP + 0.25, x1, -5.6,
             "3/8-16 rod, 7/16 hole through the\nflange's joist bearing; nut + fender\nwasher on top and underneath")
    g.text(ROD_X + 0.3, FG_BOT - 1.7, "to the staging deck,", size=7, color=GREY)
    g.text(ROD_X + 0.3, FG_BOT - 2.05, "over a leg", size=7, color=GREY)

    # N: north girder, web centred on its flange (local inches: web back face at 0)
    hb = (2.5 - 0.75) / 2
    n = View(c, ox=455, oy=470, scale=2, xref=-2.0, yref=0.9)
    n.text(-2.0, 0.9, "N   NORTH, JOIST AND LOOKOUT   1:2", size=9, bold=True, dy=4)
    ply(n, -2.0, 6.75, 0, PLY)
    n.rect(-2.0, J_BOT, 0, J_TOP, fill=WOOD)
    n.rect(0.75, J_BOT, 6.75, J_TOP, fill=WOOD_DK)
    n.rect(0, FG_FL_TOP, 0.75, FG_TOP, xcut=True)
    n.rect(-hb, FG_BOT, 0.75 + hb, FG_FL_TOP, xcut=True)
    for x in (-hb / 2, 0.75 + hb / 2):
        n.screw(x, FG_BOT - 0.15, x, FG_FL_TOP + 0.6)
    n.dim_h(FG_BOT - 0.4, -hb, 0.75 + hb, "2-1/2", above=False)
    n.dim_h(0.45, 0.75, 6.75, "lookout, up to 7")
    n.text(-1.9, mid, "joist", size=7, dy=-2)
    n.text(3.6, mid, "1x2 lookout", size=7, anchor="c", dy=-2)
    n.leader(0.75 + hb / 2, FG_BOT - 0.1, -2.0, -4.4, "#6 x 1-1/4 up through the flange into\n"
             "the joist and the lookout, pilot", color=ACCENT)
    n.leader(0.4, -0.3, -2.0, -5.4, "web centred, 7/8 of bearing each side;\nthe ply runs over the web and ties\n"
             "the lookout to the joist behind it")

    footer_note(c, [
        "Build each girder on the bench: lay the 1x3 flange flat, glue the 1x2 web on edge on top - on the outer edge "
        "for the west girder, centred for the north - and screw up through the flange every 8\". One 16 ft piece of "
        "each per run.",
        "The web top is the joist top (-1.75), so the ply lies flush across both. Joists butt the web and sit on the "
        "flange. Lookouts on the north run sit in line with each joist. Drill the rod holes between joists, over a "
        "staging leg, two per run.",
    ], y=40)

# ---------------------------------------------------------------- sheet 4
def notes_at(v, x, y, lines, size=6.8):
    for i, s_ in enumerate(lines):
        v.text(x, y, s_, size=size, color=ACCENT if i == 0 else black, dy=-i * (size + 2.3))


def pocket(v, x, y, dx, dy):
    """Pocket screw seen in elevation: a short angled line ending in a dot."""
    v.line(x, y, x + dx, y + dy, lw=1.1, color=ACCENT)
    a, b = v.p(x, y)
    v.c.saveState()
    v.c.setFillColor(ACCENT)
    v.c.circle(a, b, 1.4, stroke=0, fill=1)
    v.c.restoreState()


def sheet_junctions(c):
    header(c, "Details - girder joints, as built (zoomed in)",
           "Plans from above with the deck off; elevations below each plan.", 4, PAGES)
    SPL = Color(0.95, 0.88, 0.70)

    # ---- E plan
    e = PlanView(c, ox=40, oy=PH - 92, k=17.0, x0=0.5, y0=58.0)
    e.text(0.5, 58.0, "E   NORTH GIRDER AT THE WEST WALL GIRDER   1:4", size=8.5, bold=True, dy=6)
    e.rect(0.5, 58.0, X_WALL_W, 69.5, fill=WALL, stroke=GREY)
    e.rect(X_WALL_W, 58.0, NG_FL_X0, 69.5, fill=EXIST, stroke=black, lw=0.4)          # west back flange
    e.rect(SPLICE[0], NG[0], SPLICE[1], NG[1], fill=SPL, stroke=ACCENT, lw=0.7, dash=(3, 2))
    e.rect(NG_FL_X0, NG[0], 12.5, NG[1], fill=NEW, stroke=black, lw=0.4)               # north flange
    e.rect(X_WALL_W + WALL_GAP, NG_WEB[0], 12.5, NG_WEB[1], fill=WOOD_DK, stroke=black, lw=0.5)   # north web
    e.rect(X_WALL_W + WALL_GAP, 58.0, X_WALL_W + WALL_GAP + 0.75, NG_WEB[0], fill=WOOD, lw=0.4)  # N1 joist
    e.text(NG_FL_X0 + 0.3, 68.6, "west wall girder: 1x2 flange on a 1x4 web", size=6, color=GREY)
    e.text(12.4, NG[0] - 0.3, "north 1x3 flange", size=6, anchor="r")
    e.text(12.4, NG_WEB[1] - 0.1, "1x2 web", size=6, anchor="r", color=Color(1, 1, 1))
    e.text(8.0, NG[1] + 1.3, "splice plate under (dashed)", size=6, color=ACCENT)
    e.text(X_WALL_W + 1.6, 59.2, "joist N1", size=6)
    # ---- E elevation, looking north (west back girder cut)
    ee = View(c, ox=40, oy=PH - 335, scale=4, xref=0.5, yref=1.0)
    ee.text(0.5, 1.0, "E   ELEVATION, LOOKING NORTH   1:4", size=8.5, bold=True, dy=4)
    ee.rect(0.5, WEB_BOT - 0.5, X_WALL_W, 0.6, fill=WALL, lw=0.5)
    ee.rect(X_WALL_W, WEB_BOT, X_WALL_W + 0.75, FLANGE_BOT, xcut=True, fill=EXIST)
    ee.rect(X_WALL_W, FLANGE_BOT, NG_FL_X0, FLANGE_TOP, xcut=True, fill=EXIST)
    ee.rect(NG_FL_X0, FG_BOT, 13.0, FG_FL_TOP, fill=NEW)
    ee.rect(X_WALL_W + WALL_GAP, FG_FL_TOP, 13.0, FG_TOP, fill=WOOD_DK)
    ee.rect(SPLICE[0], FG_BOT - 0.75, SPLICE[1], FG_BOT, fill=SPL)
    ply(ee, X_WALL_W + WALL_GAP, 13.0, SHELF_TOP, PLY)
    ee.rect(X_WALL_W + WALL_GAP, SHELF_TOP, 13.0, SHELF_TOP + FOAM, fill=Color(0.80, 0.90, 0.97), dash=(3, 2), lw=0.5)
    for x in ((SPLICE[0] + NG_FL_X0) / 2, (NG_FL_X0 + SPLICE[1]) / 2):
        ee.screw(x, FG_BOT - 0.75, x, FG_BOT + 0.55)
    ee.dim_h(FG_BOT - 1.2, SPLICE[0], SPLICE[1], "2-1/2", above=False)
    ee.leader(NG_FL_X0, (FG_BOT + FG_FL_TOP) / 2, 7.2, -6.4, "1x3 flange butts the 1x2 flange", color=black)
    ee.leader(3.0 + X_WALL_W, (FG_TOP + FG_FL_TOP) / 2, 7.2, -5.0, "1x2 web runs on over the back\nflange and sits on it")
    ee.leader(SPLICE[1] - 0.3, FG_BOT - 0.4, 7.2, -7.6, "1x3 splice plate, 2-1/2 x 2-1/2, glue +\n"
              "#6 x 1-1/4 up into each flange", color=ACCENT)
    notes_at(ee, 0.5, -9.6, ["Both flanges are at -3.25 to -4, so they meet end to",
                             "end; the splice plate under the joint ties them."])

    # ---- F plan
    f = PlanView(c, ox=290, oy=PH - 92, k=15.5, x0=20.5, y0=58.0)
    f.text(20.5, 58.0, "F   WEST GIRDER INTO THE NORTH GIRDER   1:4", size=8.5, bold=True, dy=6)
    f.rect(20.5, NG[0], 34.5, NG[1], fill=NEW, stroke=black, lw=0.4)
    f.rect(20.5, NG_WEB[0], 34.5, NG_WEB[1], fill=WOOD_DK, stroke=black, lw=0.5)
    f.rect(WG[0], NG[1], WG[1], 72.0, fill=NEW, stroke=black, lw=0.4)
    f.rect(WG_WEB[0], NG_WEB[1], WG_WEB[1], W_JOISTS[0] - 0.375, fill=WOOD_DK, stroke=black, lw=0.5)
    f.rect(WG_WEB[0], W_JOISTS[0] + 0.375, WG_WEB[1], 72.0, fill=WOOD_DK, stroke=black, lw=0.5)
    f.rect(20.5, W_JOISTS[0] - 0.375, 34.5, W_JOISTS[0] + 0.375, fill=WOOD, lw=0.4)
    f.text(20.7, NG[0] - 0.3, "north 1x3 flange, web centred", size=6)
    f.text(WG[0] - 0.3, 68.0, "west 1x3 flange", size=6, anchor="r")
    f.text(WG_WEB[1] + 0.3, 68.0, "1x2 web on the face", size=6)
    f.text(20.7, W_JOISTS[0] - 0.7, "NW joist (y 71) crosses on the flange", size=6)
    f.text(WG[1] + 0.4, NG[1] - 0.2, "7/8 overhang", size=6, color=DIMC)
    # ---- F elevation, looking west (north girder cut, west girder in elevation)
    fe = View(c, ox=290, oy=PH - 335, scale=4, xref=60.5, yref=1.0)
    fe.text(60.5, 1.0, "F   ELEVATION, LOOKING WEST   1:4", size=8.5, bold=True, dy=4)
    fe.rect(NG[0], FG_BOT, NG[1], FG_FL_TOP, xcut=True, fill=NEW)
    fe.rect(NG_WEB[0], FG_FL_TOP, NG_WEB[1], FG_TOP, xcut=True, fill=WOOD_DK)
    fe.rect(NG[1], FG_BOT, 73.0, FG_FL_TOP, fill=NEW)
    fe.rect(NG_WEB[1], FG_FL_TOP, W_JOISTS[0] - 0.375, FG_TOP, fill=WOOD_DK)
    fe.rect(W_JOISTS[0] - 0.375, FG_FL_TOP, W_JOISTS[0] + 0.375, FG_TOP, xcut=True, fill=WOOD)
    fe.rect(W_JOISTS[0] + 0.375, FG_FL_TOP, 73.0, FG_TOP, fill=WOOD_DK)
    ply(fe, 60.5, 73.0, SHELF_TOP, PLY)
    fe.screw(NG_WEB[0] - 0.6, (FG_TOP + FG_FL_TOP) / 2, NG_WEB[1] + 1.3, (FG_TOP + FG_FL_TOP) / 2)
    pocket(fe, NG[1] + 1.6, FG_BOT + 0.15, -1.6, 0.45)
    fe.leader(NG_WEB[0] - 0.4, (FG_TOP + FG_FL_TOP) / 2, 60.5, -5.6,
              "2x #6 x 2 face-screwed through the north\nweb into the end of the west web", color=ACCENT)
    fe.leader(NG[1] + 1.0, FG_BOT + 0.3, 66.0, -7.2, "west flange butts the north flange:\nglue + 2 pocket screws "
              "from below", color=ACCENT)
    fe.leader(NG[1] - 0.5, FG_TOP - 0.3, 66.5, -3.9, "west web overhangs its flange 7/8\nand butts the north web")
    fe.text(W_JOISTS[0], FG_TOP + 0.15, "NW joist", size=6, anchor="c", dy=2)
    notes_at(fe, 60.5, -9.6, ["No gusset: the pocket screws and the web",
                              "overlap make the corner."])

    # ---- K plan
    k = PlanView(c, ox=545, oy=PH - 92, k=5.0, x0=12.0, y0=214.0)
    k.text(12.0, 214.0, "K   WEST GIRDER AT THE PENINSULA GIRDERS   1:13", size=8.5, bold=True, dy=6)
    k.geom(box(12.0, 214.0, WG[1], 253.0), fill=LOWC, stroke=None)
    k.geom(box(WG[1], 214.0, 44.0, 253.0), fill=DECK, stroke=None)
    for g in (PG_N, PG_S):
        k.rect(12.0, g[0], 44.0, g[1], fill=EXIST, stroke=black, lw=0.3)
    k.rect(WG[0], 214.0, WG[1], WG_Y[1], fill=NEW, stroke=black, lw=0.4)
    k.rect(WG[0], WS_Y[0], WG[1], WS_Y[1], fill=NEW, stroke=black, lw=0.4)
    k.rect(WG_WEB[0], 214.0, WG_WEB[1], WEB_PG_N, fill=WOOD_DK, stroke=black, lw=0.5)
    k.rect(WG_WEB[0], WEB_PG_N, WG_WEB[1], WEB_PG_S, fill=WOOD_DK, stroke=black, lw=0.5)
    for x in P_JOISTS[1:5]:
        if x > 44.0:
            break
        y0 = Y_RIM + 1.125 if x > WG[1] else Y_RIM + 0.375
        k.rect(x - 0.375, max(y0, 214.0), x + 0.375, 253.0, fill=WOOD, lw=0.3)
    for b_ in riser_blocks():
        if b_[0] < 44.0 and b_[1] > 214.0:
            k.rect(*b_, fill=WOOD_DK, lw=0.25)
    k.text(43.8, PG_N[0] - 0.5, "peninsula north girder", size=5.5, color=GREY, anchor="r")
    k.text(43.8, PG_S[1] + 1.6, "peninsula south girder", size=5.5, color=GREY, anchor="r")
    k.text(WG[0] - 0.5, 233.5, "short section", size=6, color=NEW, anchor="r", bold=True)
    k.text(WG[0] - 0.5, 235.3, f"flange {frac(WS_Y[1] - WS_Y[0])}", size=6, anchor="r")
    k.text(WG[0] - 0.5, 237.1, f"web {frac(WEB_PG_S - WEB_PG_N)}", size=6, anchor="r")
    k.text(13.0, 252.2, "-1 (west strip)", size=6, color=DIMC)
    k.text(31.0, 252.2, "0 (peninsula)", size=6, color=GREY)
    k.text(17.6, 216.0, "joist", size=5.5, color=GREY)
    # ---- K elevation, looking west at the north peninsula girder
    ke = View(c, ox=545, oy=PH - 335, scale=4, xref=213.5, yref=1.0)
    ke.text(213.5, 1.0, "K   ELEVATION AT THE NORTH ONE   1:4", size=8.5, bold=True, dy=4)
    ke.rect(PG_N[0], FLANGE_BOT, PG_N[1], FLANGE_TOP, xcut=True, fill=EXIST)
    ke.rect(PG_N[0], WEB_BOT, PG_N[0] + 0.75, FLANGE_BOT, xcut=True, fill=EXIST)
    ke.rect(213.5, FG_BOT, WG_Y[1], FG_FL_TOP, fill=NEW)
    ke.rect(WS_Y[0], FG_BOT, 225.5, FG_FL_TOP, fill=NEW)
    ke.rect(213.5, FG_FL_TOP, WEB_PG_N, FG_TOP, fill=WOOD_DK)
    ke.rect(WEB_PG_N, FG_FL_TOP, 225.5, FG_TOP, fill=WOOD_DK)
    ply(ke, 213.5, 225.5, SHELF_TOP, PLY)
    pocket(ke, WG_Y[1] - 1.5, FG_BOT + 0.15, 1.5, 0.45)
    pocket(ke, WS_Y[0] + 1.5, FG_BOT + 0.15, -1.5, 0.45)
    ke.screw(WEB_PG_N + 1.4, FG_TOP - 0.4, WEB_PG_N - 0.9, FG_TOP - 0.4)
    ke.leader(WEB_PG_N + 1.0, FG_TOP - 0.4, 213.5, -5.6, "the two webs overhang 3/4 each and\nbutt over the flange; "
              "screw through\none into the other's end", color=ACCENT)
    ke.leader(WG_Y[1] - 0.7, FG_BOT + 0.3, 219.8, -8.6, "flanges butt the peninsula flange:\nglue + 2 pocket "
              "screws each", color=ACCENT)
    ke.text(PG_N[0] - 0.2, WEB_BOT + 0.4, "existing", size=6, color=GREY, anchor="r")
    notes_at(ke, 213.5, -10.8, ["Same joint at the south one: the short", "web runs 3/4 onto its flange."])

    footer_note(c, [
        "With the riser blocks gone the front 1x3 flanges sit at -3.25 to -4, level with the existing 1x2 flanges, so each "
        "girder meets the next end to end and its web carries on over the flange it meets.",
        "Drawn from the joints as built (2026-12-06): check the overhangs in the room. E and F are at the NW corner, K at "
        "both peninsula girders (sheet 1).",
    ], y=24, size=7)


# ---------------------------------------------------------------- sheet 5
def sheet_details(c):
    header(c, "Details - north girder at the wall stub, and the 1 in step at F3",
           "G: north girder east end.  H: the step where the -1 west shelf meets F3 and the peninsula at 0.  "
           "S: section across the step.", 5, PAGES)

    # G: north girder at the wall stub, plan (top left)
    g = PlanView(c, ox=60, oy=PH - 100, k=9.0, x0=148.0, y0=58.0)
    g.text(148.0, 58.0, "G   NORTH GIRDER AT THE WALL STUB, PLAN   1:8", size=9, bold=True, dy=4)
    g.rect(158.5, 58.0, 163.0, 65.0, fill=WALL, stroke=GREY)
    g.rect(158.5, 63.5, 163.0, 65.0, fill=None, stroke=GREY, dash=(2, 2))
    g.text(160.75, 61.0, "stub", size=6.5, color=GREY, anchor="c")
    g.rect(148.0, NG[0], 158.375, NG[1], fill=WOOD, lw=0.5)
    g.rect(148.0, NG_WEB[0], 158.375, NG_WEB[1], fill=WOOD_DK, lw=0.5)
    g.rect(157.75, NG[1] - 2.5, 158.5, NG[1], fill=Color(0.95, 0.88, 0.70), stroke=ACCENT, lw=0.7)
    g.text(148.2, NG[0] - 0.6, "north girder (web centred on the flange)", size=6.5, color=GREY)
    g.text(163.4, 64.0, "end stud", size=6.5, color=GREY)
    g.text(157.5, NG[1] + 1.4, "seat block", size=6.5, color=ACCENT, anchor="r")
    notes_at(g, 148.0, 68.5, [
        f"Seat block: 1x3 x 4 long, flat on the wall at the end stud, top at {FG_BOT:.2f} under",
        "the flange end (1 in lower than before). 2x #8 x 2-1/2 through the block into the",
        "end stud; #8 x 3 down through the web and flange into the block. Girder end 1/8",
        "off the wall. The closet deck past x 163 stays at 0: the 1 in foam meets it flush."], size=7)

    # S: section across the step at y 205, looking north (bottom left)
    sv = View(c, ox=60, oy=300, scale=4, xref=14.0, yref=3.0)
    sv.text(14.0, 3.0, "S   SECTION ACROSS THE STEP AT Y 205, LOOKING NORTH   1:4", size=9, bold=True, dy=4)
    jx = P_JOISTS[1]
    sv.rect(jx - 0.375, J_BOT, jx + 0.375, J_TOP, xcut=True)
    sv.rect(WG[0], FG_BOT, WG[1], FG_FL_TOP, fill=WOOD)
    sv.rect(WG_WEB[0], FG_FL_TOP, WG_WEB[1], FG_TOP, xcut=True, fill=WOOD_DK)
    p3 = P_JOISTS[2]
    sv.rect(p3 - 0.375, PJ_BOT, p3 + 0.375, PJ_TOP, xcut=True)
    ply(sv, 14.0, WG[1], SHELF_TOP, PLY)
    sv.rect(14.0, SHELF_TOP, WG[1], SHELF_TOP + FOAM, fill=Color(0.80, 0.90, 0.97), dash=(3, 2), lw=0.5)
    ply(sv, WG[1], 34.0, 0.0, PLY)
    sv.leader(jx, J_BOT + 0.2, 14.0, -5.4, "joist inside the -1 strip,\nstraight on the peninsula girders")
    sv.leader(WG[1] - 0.3, FG_BOT + 0.2, 22.0, -6.6, "west girder (L, web on the face)")
    sv.leader(p3 + 0.2, PJ_BOT + 0.2, 29.5, -4.4, "peninsula joist at 0,\non riser blocks")
    sv.leader(20.0, SHELF_TOP + 0.5, 16.0, 1.6, "1 in foam on W2 / W3, top at 0", color=DIMC)
    sv.leader(32.0, -0.35, 29.0, 1.6, "F3 / G4 at 0")
    sv.dim_v(WG[1] + 0.2, SHELF_TOP, 0.0, "1-1/32")

    # H: the step at F3, plan (right)
    h = PlanView(c, ox=470, oy=PH - 100, k=5.2, x0=4.0, y0=178.0)
    h.text(4.0, 178.0, "H   THE STEP AT F3, PLAN   1:14", size=9, bold=True, dy=4)
    h.geom(unary_union([WEST, F_SW, SWT]).intersection(box(4.0, 178.0, 50.0, 214.0)), fill=DECK, stroke=GREY,
           lw=0.4, dash=(2, 1.5))
    h.geom(LOW_ZONE.intersection(box(4.0, 178.0, 50.0, 214.0)), fill=LOWC, stroke=None)
    h.geom(F_SW, fill=None, stroke=ACCENT, lw=0.6, dash=(3, 2))
    h.text(41.0, 192.0, "F3 at 0", size=8, color=ACCENT, bold=True, anchor="c")
    h.text(12.0, 196.0, "W2 at -1", size=8, color=DIMC, bold=True, anchor="c")
    h.rect(X_WALL_W, 178.0, X_WALL_W + 1.5, 214.0, fill=EXIST, stroke=None)
    h.rect(WG[0], 178.0, WG[1], 214.0, fill=NEW, stroke=None)
    for kind, x0, y0, x1, y1, _, _ in members():
        if kind in ("joist", "pjoist", "block", "step", "girder_web") and x0 < 50 and y1 > 178 and y0 < 214:
            fill, lw = STYLE[kind]
            h.rect(max(x0, 4.0), max(y0, 178.0), min(x1, 50.0), min(y1, 214.0), fill=fill, lw=lw)
    h.text(30.0, Y_RIM - 1.0, "rim at -1, on to x 46-1/2", size=6.5)
    h.text(31.5, Y_RIM + 3.2, "step rim", size=6.5, color=STEPC, bold=True)
    h.text(30.4, 189.5, "step", size=6.5, color=STEPC, bold=True)
    h.text(30.4, 191.6, "block", size=6.5, color=STEPC, bold=True)
    h.text(6.0, 205.3, "blocking (W2/W3 seam)", size=6.5, color=NEW)
    h.text(30.0, 213.0, "peninsula joists at 0", size=6.5, color=GREY)
    notes_at(h, 4.0, 217.5, [
        "The rim (last west joist) stays at -1 and crosses the west girder on its",
        "flange; the web is cut either side, 2x #6 x 2 through the rim into each end.",
        f"Step rim: 1x3 on edge, {frac(X_RIM_END - WG[1])} long, glued + screwed to the rim's south",
        "face, top at -0.72 (bottom flush with the rim's). The peninsula joists butt",
        "it: 2x #6 x 2 each. Step block: 1x3 on edge between the last two west",
        f"joists, {frac(W_JOISTS[-1] - W_JOISTS[-2] - 0.75)} long, glued + screwed to the west web's outer face,",
        "top at -0.72. F3 bears on both; W2 runs to the web face at x 28-1/2.",
        "Blocking: 1x2 on edge between the -1 joists, ends 2x #6 x 2."], size=7)

    footer_note(c, [
        "The step runs along the west girder's outer face (x 28-1/2) from F3 to the SW closet corner: W1-W3 and the "
        "closet strip at -1, F3, G1-G4 and the peninsula at 0. 1 in foam on the -1 side brings it level.",
        "The SW closet strip's ledgers and rail drop with it: their tops at -1.75, the same as the shelf joists.",
    ], y=26, size=7)


# ---------------------------------------------------------------- sheet 6
def sheet_plan(c):
    header(c, "Plan - typical 8 ft bay, west wall, deck removed  +  riser block pattern (peninsula only)",
           "Looking down. Joists about 16\" o.c., straight on the back flange, butted to the front web.", 6, PAGES)
    v = View(c, ox=50, oy=372, scale=12, xref=-2.0, yref=-2.0)
    L = 96.0
    v.rect(-2, -2, L + 2, 0, fill=WALL, lw=0.5)
    v.text(L / 2, -1.6, "WALL", size=7, anchor="c", color=GREY, dy=2)
    v.rect(0, GIRDER_X0, L, FLANGE_X1, fill=WOOD, lw=0.6)
    v.text(L + 0.6, (GIRDER_X0 + FLANGE_X1) / 2, "existing girder flange", size=6.5, dy=-2)
    v.rect(0, FG_FL_IN, L, FG_OUT, fill=WOOD, lw=0.6)
    v.rect(0, FG_WEB_IN, L, FG_OUT, fill=WOOD_DK, lw=0.6)
    v.text(L + 0.6, FG_FL_IN + 0.6, "1x3 flange under the joist", size=6.5, dy=-2)
    v.text(L + 0.6, FG_FL_IN - 0.6, "ends; 1x2 web on the face", size=6.5, dy=-2)
    xs = [0.375 + 16 * i for i in range(7)]
    xs[-1] = L - 0.375
    for x in xs:
        v.rect(x - 0.375, JOIST_X0, x + 0.375, FG_WEB_IN, fill=WOOD, lw=0.6)
    a, b = v.p(40.375, ROD_X)
    c.setFillColor(STEEL)
    c.circle(a, b, 3, stroke=1, fill=1)
    v.text(41.5, FG_FL_IN - 0.8, "rod, only where a staging leg is", size=6.5, dy=-2)
    v.dim_h(-4.0, xs[0], xs[1], "16 o.c.", above=False)
    v.dim_v(-3.5, 0, EDGE, "24", side="l")
    v.text(xs[2] + 1.0, 14, "1x2 joist", size=6.5)

    p = View(c, ox=80, oy=100, scale=1)
    p.text(0, 3.2, f"RISER BLOCK - FULL SIZE PATTERN (1:1), {len(riser_blocks())} on the peninsula girders", size=9, bold=True)
    H = BLOCK_TOP - BLOCK_BOT
    p.poly([(0, H), (BLOCK_L, H), (BLOCK_L, CLIP), (BLOCK_L - CLIP, 0), (0, 0)], fill=WOOD_DK)
    p.line(0, H - (PJ_TOP - PJ_BOT), BLOCK_L, H - (PJ_TOP - PJ_BOT), lw=0.4, color=GREY, dash=(3, 2))
    p.text(BLOCK_L / 2, H - (PJ_TOP - PJ_BOT), "joist bottom line", size=6.5, color=GREY, anchor="c", dy=2)
    p.dim_h(H + 0.3, 0, BLOCK_L, frac(BLOCK_L))
    p.dim_h(-0.3, 0, BLOCK_L - CLIP, frac(BLOCK_L - CLIP), above=False)
    p.text(0, -0.75, "square end goes to the wall", size=6.5, color=GREY)
    p.dim_v(-0.3, 0, H, frac(H), side="l")
    p.dim_v(BLOCK_L + 0.3, 0, CLIP, frac(CLIP))
    p.text(BLOCK_L / 2, 1.75, "grain  ->", size=7, anchor="c", color=GREY)
    p.text(BLOCK_L - CLIP / 2, CLIP / 2, "45 deg", size=7, color=ACCENT, dx=-30, dy=-2)

    tx = 500
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(tx, 280, "PER 8 FT BAY (24\" deep, west wall)")
    rows = [
        ("1x2 joists", f"7 @ {frac(FG_WEB_IN - JOIST_X0)}", "wall gap 1/8 to the front web"),
        ("1x2 front web", "96", "on edge, on the face"),
        ("1x3 front flange", "96", "flat, under web + joists"),
        ("3/4 ply", "24 x 96", "one rip per bay"),
    ]
    c.setFont("Helvetica", 8)
    for i, (a_, b_, n_) in enumerate(rows):
        y = 264 - i * 13
        c.setFillColor(black)
        c.drawString(tx, y, a_)
        c.drawString(tx + 85, y, b_)
        c.setFillColor(GREY)
        c.drawString(tx + 140, y, n_)
    footer_note(c, [
        "The front girders go in as one 16 ft piece per run, no splice. Butt joints in the 3/4 ply land on a joist; "
        "the joist stations on sheet 1 already sit under every seam.",
        "Scales: plan 1:12, pattern 1:1 - print at 100% and check the 3\" dimension with a rule before tracing. "
        "Riser blocks only go on the 0 in peninsula joists, centred on each peninsula girder flange.",
    ], y=22, size=7)


# ---------------------------------------------------------------- materials
ON_HAND = {"1x2": [], "1x3": [144.0, 144.0, 144.0, 108.0]}   # sticks already in the shop: 3 x 12 ft + 9 ft of 1x3
RECUT = {"1x2": [], "1x3": [54.0, 16.0, 16.0, 16.0]}   # south closet box: a rail and 3 joists lost to splits, cut again


def stick_count(lengths, stock_len=96.0, kerf=0.125, on_hand=()):
    """First-fit decreasing, filling the on-hand sticks first; returns the number of new stock sticks."""
    caps = list(on_hand)
    bins = [0.0] * len(caps)
    for ln in sorted(lengths, reverse=True):
        for i, used in enumerate(bins):
            if used + ln + kerf <= (caps[i] if i < len(caps) else stock_len):
                bins[i] = used + ln + kerf
                break
        else:
            bins.append(ln + kerf)
    return len(bins) - len(caps)


def materials():
    mem = members()
    out = dict(joists=sum(1 for m in mem if m[0] in ("joist", "pjoist")), blocks=len(riser_blocks()),
               lookouts=sum(1 for m in mem if m[0] == "lookout"), cl_members=sum(1 for m in mem if m[0].startswith("cl_")))
    for stock, extra in (("1x2", []), ("1x3", [BLOCK_L] * len(riser_blocks()) + [4.0])):   # + seat block
        lengths = [m[5] for m in mem if m[6] == stock] + extra + RECUT[stock]
        long_ = [ln for ln in lengths if ln > 95.0]
        short = [ln for ln in lengths if ln <= 95.0]
        out[f"n16_{stock}"] = len(long_)
        out[f"n8_{stock}"] = stick_count(short, on_hand=ON_HAND[stock])
        out[f"lf_{stock}"] = sum(lengths)
    out["girders"] = [m[5] for m in mem if m[0] in ("girder", "girder_web")]
    return out

# ---------------------------------------------------------------- sheet 7
def sheet_steps(c):
    header(c, "Assembly sequence, fasteners and lumber", "", 7, PAGES)
    steps = [
        "1.  Build the front girders on the bench: 1x3 flange flat, 1x2 web on edge on top - outer edge for the "
        "west girder (an L), centred for the north (a T) - glue + screw up every 8\". Leave the west web out where "
        "the NW joist and the rim cross (H); run it 7/8 past the flange's north end and 3/4 past its south end (F, K). "
        "Build the short west section between the peninsula girders the same way.",
        "2.  Mark the staging legs under each front edge. Pick two per run, keeping every gap under 60\". Drill "
        "7/16 holes through the flange there, between joist stations (detail D).",
        "3.  North girder: the web runs over the west wall girder's flange, the 1x3 flange butts it, a 1x3 splice "
        "plate under the joint (E); the east end on the seat block at the wall-stub end stud (G). Prop at mid-span "
        "with the web top at -1.75.",
        "4.  West girder: flange butts the north flange with pocket screws, web face-screwed through the north web "
        "(F); at the south end the flange butts the peninsula's north girder flange and the web overhangs it (K). "
        "Then the short section from there to the south peninsula girder, the same joint at each end.",
        "5.  Run the rods to the staging deck. Level both girders with the nuts, then lock with the opposing nuts.",
        "6.  Set the north and west joists at the sheet 1 stations, straight on the back flange, butted to the front "
        "web: screw up through both flanges into each joist. North: a 1x2 lookout in line with each joist. The rim "
        "and the NW joist run on past the west girder (H). The two joists inside the -1 strip south of the rim sit "
        "straight on the peninsula girders.",
        "7.  The step at F3 (H): the 1x3 step rim on the rim's south face and the 1x3 step block on the west web, "
        "tops at -0.72. Cut the riser blocks (pattern, sheet 6) for the peninsula joists at 0 and set those joists.",
        "8.  Fit the seam blocking. Build the closet boxes (north, south, then the short east box) and screw their wall "
        "sides into studs; then the SW closet strip at -1: the south and west wall ledgers, rail, joists.",
        "9.  Dry-lay the 3/4 ply; seams on joists or blocking. Glue + screw every 8\" along each joist, keeping "
        "screws out from under the track centrelines (feeders). Then 1 in foam on the -1 deck. Fascia last.",
    ]
    c.setFont("Helvetica", 8.6)
    c.setFillColor(black)
    y = PH - 86
    for s in steps:
        for ln in simpleSplit(s, "Helvetica", 8.6, 430):
            c.drawString(36, y, ln)
            y -= 11
        y -= 4

    tx = 495
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(tx, PH - 86, "FASTENERS")
    rows = [
        ("Girder flange to web", "glue + #6 x 1-1/4 @ 8\""),
        ("Flange up into joist", "#6 x 1-1/4, pilot"),
        ("Back flange up into joist", "#6 x 1-1/2, pilot"),
        ("Splice plate (E)", "glue + #6 x 1-1/4 each flange"),
        ("Flange butts (F, K)", "glue + 2 pocket screws"),
        ("Web ends (F, K)", "2x #6 x 2 face-screwed"),
        ("Step rim / block (H)", "glue + #6 x 1-1/4 @ 6\""),
        ("Riser block to joist", "glue + 2x #6 x 1-1/4"),
        ("Seat block (G)", "2x #8 x 2-1/2, 1x #8 x 3"),
        ("Rim, blocking ends", "2x #6 x 2"),
        ("Ply to joists", "glue + #6 x 1-1/4 @ 8\""),
        ("Rods", "3/8 nut + fender washer\neach side, 7/16 hole"),
    ]
    c.setFont("Helvetica", 8)
    yy = PH - 102
    for a_, b_ in rows:
        c.setFillColor(black)
        c.drawString(tx, yy, a_)
        for j, ln in enumerate(b_.split("\n")):
            c.setFillColor(GREY)
            c.drawString(tx + 118, yy - j * 10, ln)
        yy -= 12 + 10 * (b_.count("\n"))

    mt = materials()
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(tx, yy - 12, "LUMBER (from the framing plan)")
    c.setFont("Helvetica", 8)
    lines = [
        ("1x2, 16 ft", f"{mt['n16_1x2']}", "front girder webs"),
        ("1x3, 16 ft", f"{mt['n16_1x3']}", "front girder flanges"),
        ("1x2, 8 ft", f"{mt['n8_1x2']}", f"{mt['joists']} joists, {mt['lookouts']} lookouts, rim, blocking"),
        ("1x3, 8 ft", f"{mt['n8_1x3']}", f"{mt['blocks']} riser blocks, closets, SW strip, step"),
        ("1x3 on hand", "3 x 12 ft", "+ 1 x 9 ft, cut first"),
        ("1x2 / 1x3 net", f"{mt['lf_1x2'] / 12:.0f} / {mt['lf_1x3'] / 12:.0f} ft", "before offcuts"),
        ("3/8-16 rod", "2 x 72\"", "4 pieces ~14\" + 2 under B1"),
        ("Nuts / fender washers", "24 / 24", ""),
        ("1 in foam, 4x8", "3 sheets", "north + west shelves, SW strip"),
    ]
    for i, (a_, b_, n_) in enumerate(lines):
        y = yy - 26 - i * 11
        c.setFillColor(black)
        c.drawString(tx, y, a_)
        c.drawString(tx + 88, y, b_)
        c.setFillColor(GREY)
        c.drawString(tx + 140, y, n_)

    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 9.5)
    y0 = yy - 26 - len(lines) * 11 - 10
    c.drawString(tx, y0, "CLEARANCE OVER STAGING")
    c.setFont("Helvetica", 8)
    for i, (a_, b_) in enumerate([
        ("Under joists", f"{J_BOT - STAGING_RAIL:.2f}"),
        ("Under front girder", f"{FG_BOT - STAGING_RAIL:.2f}"),
        ("Under back girder web", f"{WEB_BOT - STAGING_RAIL:.2f}"),
    ]):
        c.drawString(tx, y0 - 13 - i * 11, a_)
        c.drawString(tx + 118, y0 - 13 - i * 11, b_ + " in")
    c.setFillColor(GREY)
    c.setFont("Helvetica", 7)
    c.drawString(tx, y0 - 50, "Railhead = staging deck + 0.236 cork + 0.160 track.")


def main():
    c = canvas.Canvas(OUT, pagesize=(PW, PH))
    c.setTitle("HART main level - framing")
    for f in (sheet_framing_plan, sheet_section, sheet_front, sheet_junctions, sheet_details, sheet_plan, sheet_steps):
        f(c)
        c.showPage()
    c.save()
    print(OUT)
    mt = materials()
    print({k: (round(v, 1) if isinstance(v, float) else v) for k, v in mt.items() if k != "girders"},
          [round(g, 2) for g in mt["girders"]])


if __name__ == "__main__":
    main()
