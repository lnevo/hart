"""Main-level foam cut sheet: the 1 in XPS on the -1 deck, laid out on two 4 x 8 boards.

Usage: make_foam_cut_sheet.py <main.svg> <out.html>

<main.svg> is the AnyRail main level drawing (tools/anyrail/levels/main.svg, centimetres), used only to draw the
tracks on the plan. The foam covers the north shelf and the west shelf from the north strip to the south edge of
the SW peninsula top; the closet strip south of it stays at -1 for the bridges and the river. N1's wall corner is
rounded to the backdrop, and that offcut fills the inside corner where the north and west shelf fronts meet.
"""
import re
import sys
from pathlib import Path
from typing import NamedTuple

from shapely.affinity import rotate, translate
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from main_level_geometry import F_NW, NORTH, SW_TOP, WALL_GAP, disc  # noqa: E402

SHEET_L, SHEET_W = 96.0, 48.0
KERF = 0.125
RIP = 23.875                       # two strips and a kerf fit the 48 in board
X0 = 4.5 + WALL_GAP                # deck edge off the west wall
Y0 = 47.5 + WALL_GAP               # deck edge off the north wall
W_EDGE = 28.5                      # west shelf front edge
N_SEAM = 100.625                   # N1 / N2, on the deck seam
W_SEAM = 167.0                     # W1 / W2
PG_N = 218.5                       # the peninsula's north girder
TOP_S = 266.5                      # south edge of the SW peninsula top
BACKDROP_R = 10.0                  # NW wall corner, the same radius as the shelf-front fillet

CORNER = box(X0, Y0, X0 + BACKDROP_R, Y0 + BACKDROP_R).difference(disc(X0 + BACKDROP_R, Y0 + BACKDROP_R, BACKDROP_R))


class Part(NamedTuple):
    name: str
    kind: str          # north, west or fillet
    room: Polygon      # where it goes, room inches
    sheet: int
    on_sheet: Polygon  # where it is cut, sheet inches (x along the 96, y across the 48)


def _to_sheet(g: Polygon, x: float, y: float, turn: bool = False) -> Polygon:
    """Move a room piece to (x, y) on a sheet, turned a quarter if its long side runs north-south."""
    if turn:
        g = rotate(g, -90, origin=(0, 0))
    a, b, _, _ = g.bounds
    return translate(g, x - a, y - b)


class Layout(NamedTuple):
    parts: list[Part]
    cross: float       # where board 2's crosscut falls


def layout() -> Layout:
    n1 = NORTH.intersection(box(X0, 0, N_SEAM, 100)).difference(CORNER)
    n2 = NORTH.intersection(box(N_SEAM, 0, 158.5, 100))
    w1 = box(X0, 71.0, W_EDGE, W_SEAM)
    w2 = box(X0, W_SEAM, W_EDGE, PG_N)
    w3 = box(X0, PG_N, W_EDGE, TOP_S)
    cross = (W_EDGE - X0) + KERF
    n1_shift = (-X0, -Y0 + RIP + KERF)            # N1 and its cut-off corner keep their room positions
    return Layout([
        Part("W1", "west", w1, 1, _to_sheet(w1, 0, 0, turn=True)),
        Part("N1", "north", n1, 1, translate(n1, *n1_shift)),
        Part("F", "fillet", F_NW, 1, translate(CORNER, *n1_shift)),
        Part("W3", "west", w3, 2, _to_sheet(w3, 0, 0)),
        Part("N2", "north", n2, 2, _to_sheet(n2, cross, 0)),
        Part("W2", "west", w2, 2, _to_sheet(w2, cross, RIP + KERF, turn=True)),
    ], cross)


def fmt(v: float) -> str:
    w, f = int(v), round((v - int(v)) * 8)
    if f == 8:
        w, f = w + 1, 0
    return f"{w}" + {0: "", 1: "-1/8", 2: "-1/4", 3: "-3/8", 4: "-1/2", 5: "-5/8", 6: "-3/4", 7: "-7/8"}[f]


def size(g: Polygon) -> str:
    a, b, c, d = g.bounds
    return f"{fmt(c - a)} × {fmt(d - b)}"


def _pts(g: Polygon, f) -> str:
    return " ".join(f(x, y) for x, y in g.exterior.coords)


# why: the contrast check hides a label and judges what is behind its box, so track lines and cut lines under it
# count; a plate in the piece colour keeps the box clear (font size, glyph width as a share of it)
PLATE = {"pl": (20, 0.62), "pls": (15, 0.62), "dim": (13, 0.56)}


def plate(x: float, y: float, text: str, cls: str, kind: str, anchor: str = "middle") -> str:
    fs, cw = PLATE[cls]
    w = len(text) * cw * fs + 6
    x0 = x - w / 2 if anchor == "middle" else x - w if anchor == "end" else x - 3
    return (f'<rect x="{x0:.1f}" y="{y - fs:.1f}" width="{w:.1f}" height="{fs * 1.3:.1f}" rx="2" '
            f'class="lb {kind}"/>')


def sheet_svg(n: int, ps: list[Part], cross: float) -> str:
    s, pad = 7.0, 26.0
    p = lambda x, y: f"{pad + x * s:.1f},{pad + y * s:.1f}"
    out = [f'<svg viewBox="0 0 {SHEET_L * s + 2 * pad:.0f} {SHEET_W * s + 2 * pad + 12:.0f}" role="img" '
           f'aria-label="Board {n} of 2, 4 x 8 ft foam, with the pieces cut from it">',
           f'<rect x="{pad}" y="{pad}" width="{SHEET_L * s}" height="{SHEET_W * s}" class="board"/>']
    rx = 0.0 if n == 1 else cross
    ry = pad + (RIP + KERF / 2) * s
    out.append(f'<line x1="{pad + rx * s:.1f}" y1="{ry:.1f}" x2="{pad + SHEET_L * s}" y2="{ry:.1f}" class="cut"/>')
    if n == 2:
        cx = pad + (cross - KERF / 2) * s
        out.append(f'<line x1="{cx:.1f}" y1="{pad}" x2="{cx:.1f}" y2="{pad + SHEET_W * s}" class="cut"/>'
                   f'<text x="{cx:.1f}" y="{pad + SHEET_W * s + 18:.1f}" class="dim" text-anchor="middle">crosscut 23-7/8</text>')
    for part in (q for q in ps if q.sheet == n):
        out.append(f'<polygon points="{_pts(part.on_sheet, p)}" class="pc {part.kind}"/>')
        a, b, c, d = part.on_sheet.bounds
        mx, my = pad + (a + c) / 2 * s, pad + (b + d) / 2 * s
        big = part.kind != "fillet"
        cls = "pl" if big else "pls"
        out.append(plate(mx, my - 2, part.name, cls, part.kind))
        out.append(f'<text x="{mx:.1f}" y="{my - 2:.1f}" class="{cls}" text-anchor="middle">{part.name}</text>')
        if big:
            out.append(plate(mx, my + 16, size(part.room), "dim", part.kind))
            out.append(f'<text x="{mx:.1f}" y="{my + 16:.1f}" class="dim" text-anchor="middle">{size(part.room)}</text>')
    out.append(f'<text x="{pad}" y="{pad - 9}" class="dim">96 in</text>'
               f'<text x="{pad + SHEET_L * s + 6:.1f}" y="{pad + 24 * s:.1f}" class="dim">48</text>'
               f'<text x="{pad + SHEET_L * s:.1f}" y="{ry - 6:.1f}" class="dim" text-anchor="end">rip 23-7/8</text></svg>')
    return "\n".join(out)


def tracks(svg_path: Path) -> list[LineString]:
    text = svg_path.read_text(encoding="utf-8")
    return [LineString([(float(a) / 2.54, float(b) / 2.54) for a, b in (q.split(",") for q in pts.split())])
            for cls, pts in re.findall(r'<polyline class="(\w+)" points="([^"]+)"', text) if cls == "trk"]


def plan_svg(ps: list[Part], lines: list[LineString]) -> str:
    s, x0, y0, x1, y1 = 3.0, 0.0, 40.0, 168.0, 312.0
    p = lambda x, y: f"{(x - x0) * s:.1f},{(y - y0) * s:.1f}"
    view = box(x0, y0, x1, y1)
    out = [f'<svg viewBox="0 0 {(x1 - x0) * s:.0f} {(y1 - y0) * s:.0f}" role="img" '
           f'aria-label="Plan of the north and west shelves with each foam piece in place">']
    for wall in (box(0, 43, 168, 47.5), box(0, 43, 4.5, 307), box(4.5, 302.5, 168, 307)):
        out.append(f'<polygon points="{_pts(wall, p)}" class="wall"/>')
    for deck in (NORTH, box(X0, 71, W_EDGE, TOP_S)):
        out.append(f'<polygon points="{_pts(deck, p)}" class="deck"/>')
    out.append(f'<polygon points="{_pts(box(X0, TOP_S, 18.5, 302.5), p)}" class="river"/>')
    for part in ps:
        out.append(f'<polygon points="{_pts(part.room, p)}" class="pc {part.kind}"/>')
    out.append(f'<polygon points="{_pts(SW_TOP, p)}" class="top"/>')
    out.append(f'<line x1="{(X0 - x0) * s:.1f}" y1="{(PG_N - y0) * s:.1f}" x2="{(100 - x0) * s:.1f}" '
               f'y2="{(PG_N - y0) * s:.1f}" class="girder"/>')
    for line in lines:
        if line.intersects(view):
            out.append(f'<polyline points="{" ".join(p(x, y) for x, y in line.coords)}" class="trk"/>')

    def label(x, y, t, cls="pl", anchor="middle"):
        out.append(f'<text x="{(x - x0) * s:.1f}" y="{(y - y0) * s:.1f}" class="{cls}" text-anchor="{anchor}">{t}</text>')

    for part in ps:
        a, b, c, d = part.room.bounds
        lx, ly = (a + c) / 2 + (2.5 if part.kind == "fillet" else 0), (b + d) / 2 + (2 if part.kind == "fillet" else 3)
        cls = "pl" if part.kind != "fillet" else "pls"
        out.append(plate((lx - x0) * s, (ly - y0) * s, part.name, cls, part.kind))
        label(lx, ly, part.name, cls)
    label(104, 215.5, "peninsula north girder", "dim", "start")
    label(80, 240, "upper's peninsula top (dashed)", "dim", "start")
    label(22, 286, "closet strip: no foam,", "dim", "start")
    label(22, 294, "bridges and river", "dim", "start")
    out.append("</svg>")
    return "\n".join(out)


KIND = {"north": "North shelf", "west": "West shelf", "fillet": "Inside corner, from N1's wall corner"}


def page(lay: Layout, lines: list[LineString]) -> str:
    ps, cross = lay
    order = ["N1", "N2", "W1", "W2", "W3", "F"]
    rows = "".join(f'<tr><td class="pid">{q.name}</td><td>{KIND[q.kind]}</td><td class="num">{size(q.room)}</td>'
                   f'<td class="num">{q.room.area / 144:.1f}</td></tr>' for q in sorted(ps, key=lambda q: order.index(q.name)))
    total = sum(q.room.area for q in ps) / 144
    return TEMPLATE.format(s1=sheet_svg(1, ps, cross), s2=sheet_svg(2, ps, cross), plan=plan_svg(ps, lines),
                           rows=rows, total=f"{total:.0f}")


TEMPLATE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Main level foam cut sheet — HART</title>
<meta name="description" content="Cut sheet for the 1 in foam on the main level's -1 deck: six pieces from two 4 x 8 boards, and a plan of where each one goes.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@500;600;700&family=Source+Sans+3:wght@400;600&family=JetBrains+Mono:wght@400;600&display=swap">
<link rel="stylesheet" href="../../css/ops.css">
<script src="../../js/theme.js"></script>
<style>
:root {{
  --bg: #f6f5f1; --panel: #ffffff; --cp-ink: #1f2326; --cp-muted: #5f666b; --cp-rule: #d9d6cc;
  --board: #f6dde4; --north: #e48fa8; --west: #9cc6df; --fillet: #efc067; --deck: #efe6d2; --wallc: #b9b9b9;
  --river: #cfe6f0; --cp-accent: #b4532a;
  --f-display: "Barlow Condensed", "Arial Narrow", sans-serif;
  --f-body: "Source Sans 3", "Segoe UI", system-ui, sans-serif;
  --f-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #16191b; --panel: #1e2225; --cp-ink: #e9e7e1; --cp-muted: #a2a8ab; --cp-rule: #33393d;
  --board: #4a2c36; --north: #8f3f5c; --west: #2f6685; --fillet: #7c5f1b; --deck: #2a2a22; --wallc: #555;
  --river: #16384a; --cp-accent: #e08a5f; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --bg: #16191b; --panel: #1e2225; --cp-ink: #e9e7e1; --cp-muted: #a2a8ab; --cp-rule: #33393d;
  --board: #4a2c36; --north: #8f3f5c; --west: #2f6685; --fillet: #7c5f1b; --deck: #2a2a22; --wallc: #555;
  --river: #16384a; --cp-accent: #e08a5f; color-scheme: dark; }}
body {{ background: var(--bg); color: var(--cp-ink); font: 16px/1.5 var(--f-body); margin: 0; }}
.wrap {{ max-width: 1120px; margin: 0 auto; padding-block: 28px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
  display: grid; gap: 32px; }}
h1, h2 {{ font-family: var(--f-display); font-weight: 700; letter-spacing: .01em; text-wrap: balance; margin: 0; }}
h1 {{ font-size: clamp(2.2rem, 5vw, 3.2rem); line-height: 1; }}
h2 {{ font-size: 1.9rem; line-height: 1.1; margin-bottom: 12px; }}
p {{ margin: 0 0 10px; max-width: 72ch; }}
.lede {{ color: var(--cp-muted); font-size: 1.1rem; }}
figure {{ margin: 0; background: var(--panel); border: 1px solid var(--cp-rule); border-radius: 6px; padding: 12px; }}
figure svg {{ width: 100%; height: auto; display: block; }}
figcaption {{ font-size: .9rem; color: var(--cp-muted); margin-top: 6px; }}
.boards {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }}
.two {{ display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 6fr); gap: 24px; align-items: start; }}
.board {{ fill: var(--board); stroke: var(--cp-ink); stroke-width: 1.5; }}
.cut {{ stroke: var(--cp-ink); stroke-width: 1.5; stroke-dasharray: 6 4; }}
.pc {{ stroke: var(--cp-ink); stroke-width: 1.2; }}
.pc.north {{ fill: var(--north); }} .pc.west {{ fill: var(--west); }} .pc.fillet {{ fill: var(--fillet); }}
.lb {{ stroke: none; }} .lb.north {{ fill: var(--north); }} .lb.west {{ fill: var(--west); }} .lb.fillet {{ fill: var(--fillet); }}
.wall {{ fill: var(--wallc); }} .deck {{ fill: var(--deck); stroke: var(--cp-muted); stroke-width: .8; }}
.river {{ fill: var(--river); stroke: var(--cp-muted); stroke-width: .8; }}
.top {{ fill: none; stroke: var(--cp-ink); stroke-width: 1.6; stroke-dasharray: 7 5; }}
.girder {{ stroke: var(--cp-accent); stroke-width: 2; }}
.trk {{ fill: none; stroke: var(--cp-ink); stroke-width: 1.2; opacity: .5; }}
svg text {{ fill: currentColor; font-family: var(--f-body); paint-order: stroke; stroke: var(--panel); stroke-width: 4px; stroke-linejoin: round; }}
.pl {{ font: 700 20px var(--f-display); }} .pls {{ font: 700 15px var(--f-display); }} .dim {{ font-size: 13px; fill: var(--cp-muted); }}
.key {{ display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: .9rem; color: var(--cp-muted); }}
.key i {{ display: inline-block; width: 20px; height: 10px; margin-right: 6px; border: 1px solid var(--cp-muted); vertical-align: 0; }}
table {{ border-collapse: collapse; width: 100%; font-size: .95rem; }}
th, td {{ padding: 7px 8px; border-bottom: 1px solid var(--cp-rule); text-align: left; }}
td.num, th.num {{ text-align: right; white-space: nowrap; font-family: var(--f-mono); font-size: .85rem; }}
td.pid {{ font: 600 .9rem var(--f-mono); }}
ol {{ padding-left: 1.2em; max-width: 72ch; margin: 0; }} li {{ margin-bottom: 6px; }}
@media (max-width: 900px) {{ .boards, .two {{ grid-template-columns: minmax(0, 1fr); }} }}
</style>
<main class="wrap">
  <header>
    <h1>Main level foam cut sheet</h1>
    <p class="lede">1 in XPS foam on the -1 deck brings the north and west shelves back to 0. Six pieces from two 4 x 8 boards
      cover the north shelf and the west shelf to the south edge of the SW peninsula top. The closet strip past it stays at
      -1 for the bridges and the river.</p>
    <p class="key"><span><i style="background:var(--north)"></i>north shelf</span><span><i style="background:var(--west)"></i>west shelf</span><span><i style="background:var(--fillet)"></i>inside corner (N1's wall corner)</span><span><i style="background:var(--board)"></i>spare</span></p>
  </header>
  <section>
    <h2>The two boards</h2>
    <div class="boards">
      <figure>{s1}<figcaption>Board 1. Rip at 23-7/8. One strip is W1 as it comes; cut N1 to 23-3/8 wide from the other and round its wall corner to the backdrop (10 in radius). The piece that comes off is F.</figcaption></figure>
      <figure>{s2}<figcaption>Board 2. First crosscut 23-7/8 off one end: that full-width piece is W3. Rip the 72 in that is left at 23-7/8, and cut N2 (23-3/8 wide, front corner eased as drawn) and W2 from the two strips. About 14 and 20 in are spare.</figcaption></figure>
    </div>
  </section>
  <section class="two">
    <figure>{plan}<figcaption>Looking down, north at the top, to scale. The red line is the peninsula's north girder; the dashed outline is the upper's SW peninsula top above. The closet strip (blue) stays at -1.</figcaption></figure>
    <div>
      <h2>Pieces</h2>
      <table><thead><tr><th>Piece</th><th>Where</th><th class="num">Size, in</th><th class="num">sq ft</th></tr></thead>
        <tbody>{rows}</tbody><tfoot><tr><td></td><td><b>Total</b></td><td></td><td class="num"><b>{total}</b></td></tr></tfoot></table>
      <h2 style="margin-top:24px">Laying it</h2>
      <ol>
        <li>North: N1 from the wall corner, its rounded corner under the backdrop, to the deck seam at x 100-5/8; then N2 to the end, its front corner eased to the deck edge.</li>
        <li>F goes in the inside corner where the north and west shelf fronts meet, turned the same way it came off N1.</li>
        <li>West: W1 butts under the north strip, W2 runs to the peninsula's north girder, and W3 on to the south edge of the peninsula top.</li>
        <li>Keep the foam 1/8 in off the walls, like the deck, and glue it down with a foam-safe adhesive.</li>
      </ol>
    </div>
  </section>
</main>
<footer class="site-footer" data-ops-footer></footer>
<script src="../../js/nav.js"></script>
<script>HARTOps.mountChrome("build-foam").catch(function (e) {{ console.error(e); }});</script>
</html>
"""


def main(argv: list[str]) -> None:
    if len(argv) != 3:
        raise SystemExit(__doc__)
    Path(argv[2]).write_text(page(layout(), tracks(Path(argv[1]))), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv)
