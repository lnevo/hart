"""Amendment to the main level lumber cut list: the lengths measured in the room on 2026-11-29 and where the
pieces moved.

Usage: make_lumber_cut_list_changes.py <published cut list .html> <out.html> [<site copy>]

The stick bars and part names come from make_lumber_cut_list.py. The page takes its head, styles and site chrome
from the published cut list, so the two pages look alike and print alike. Each changed stick is checked with the
same 1/8 in kerf.
"""
import html
import re
import runpy
import shutil
import sys
from pathlib import Path

M = runpy.run_path(str(Path(__file__).resolve().parent / "make_lumber_cut_list.py"), run_name="lib")
L, frac, KERF, CSS = M["L"], M["frac"], M["KERF"], M["CSS"]
part = M["part"]

# Measured lengths (owner, 2026-11-29)
for i in range(1, 5):
    part(f"CN-J{i}", "1x3", 17.0, "North box: joist")
part("CE-L", "1x3", 48.0, "East box: wall ledger")
part("CE-R", "1x3", 48.5, "East box: front rail")
part("FN", "1x3", 152.5, "North girder flange")
part("WN", "1x2", 151.75, "North girder web")
for i in range(1, 5):
    part(f"X{i}", "1x3", 16.0, "Spare 16 (was CN-J%d)" % i)

# North and west shelves at -1 (owner, 2026-12-06): no riser blocks on the shelf joists, the girders butted end to
# end, a short west section between the peninsula girders, and the 1 in step at F3.
for i in range(1, 9):
    part(f"JW{i}", "1x2", 22.0, "West joist")

CHANGED = {"CN-J1", "CN-J2", "CN-J3", "CN-J4", "CE-L", "CE-R", "FN", "WN", "WW3", "BK3"}
NEW = {"WS-F", "WS-W", "SR", "BK1", "SP"}
MOVED = {"SW-W", "SW-L", "SW-J2", "SB", "RB6", "RB7", "RB8", "RB9", "RB10"}
DONE = {"E"}

RB = [f"RB{i}" for i in range(1, M["NBLK"] + 1)]
STICKS = [
    ("E", "1x3", 192.0, "new 16 ft · cut", ["CE-L", "CE-R", "CN-J1", "CN-J2", "CN-J3", "CN-J4"],
     "As cut: the east box long pieces and the four 17 in north box joists. SW-W no longer fits here."),
    ("F", "1x3", 192.0, "new 16 ft, straightest", ["FW", "SW-J1"],
     "SW-J2 moved to a spare 16. The extra room is margin for the west flange if it measures long."),
    ("G", "1x3", 192.0, "new 16 ft, second straightest", ["FN"],
     "North flange only. SW-L, the seat block and the five riser blocks moved to the spare 16s. "
     "Keep the end whole: at 39 in it is the new spare for the job."),
    ("H", "1x3", 192.0, "new 16 ft", ["SW-R", "WS-F", "SR", "BK1", "SP"] + RB[10:] + ["SW-W"],
     "Now only 4 riser blocks. The short west flange, the step rim and block and the splice plate come off "
     "after SW-R; SW-W off the end."),
    ("16a", "1x3", 16.0, "spare 16 from stick A", ["SW-L"], "Was CN-J1."),
    ("16b", "1x3", 16.0, "spare 16 from stick A", ["SW-J2"], "Was CN-J2."),
    ("16c", "1x3", 16.0, "spare 16 from stick B", ["SB"] + RB[5:8], "Was CN-J3."),
    ("16d", "1x3", 16.0, "spare 16 from stick B", RB[8:10], "Was CN-J4. The rest is spare for riser blocks."),
    ("1", "1x2", 192.0, "new 16 ft, straightest", ["WN", "JW0"], "North web is 2 in shorter."),
    ("8", "1x2", 192.0, "new 16 ft", ["JW8", "WS-W", "WW3", "BK2", "BK3"] + [f"LO{i}" for i in range(1, 12)],
     "The short west web joins it; BK1 moved to H as 1x3. JW8 is 22 as cut."),
]


def check():
    out = []
    for sid, stock, cap, src, parts, note in STICKS:
        assert all(L[p][0] == stock for p in parts), sid
        used = sum(L[p][1] for p in parts) + KERF * len(parts)
        left = cap - used
        assert left >= 0, f"{sid} over by {-left:.3f}"
        out.append((sid, stock, cap, src, parts, note, used, left))
        print(f"{sid:>3} left {left:7.3f}  {' '.join(parts)}")
    return out


def rows(parts):
    out = []
    for p in parts:
        if p.startswith("RB"):
            continue
        st, ln, name, m = L[p]
        tag = ('<span class="tag new">new part</span>' if p in NEW else
               '<span class="tag new">new length</span>' if p in CHANGED else
               '<span class="tag mv">moved here</span>' if p in MOVED else "")
        flag = '<span class="tag">measure first</span>' if m else ""
        out.append(f'<tr><td class="pid">{p}</td><td>{html.escape(name)} {tag}{flag}</td>'
                   f'<td class="num">{frac(ln)}</td></tr>')
    blocks = [p for p in parts if p.startswith("RB")]
    if blocks:
        tag = '<span class="tag mv">moved here</span>' if set(blocks) & MOVED else ""
        out.append(f'<tr><td class="pid">RB × {len(blocks)}</td><td>Riser blocks, 1 × 1 chamfer on the bottom '
                   f'front corner {tag}</td><td class="num">3</td></tr>')
    return "".join(out)


EXTRA_CSS = """
.tag.new { color: var(--cp-ink); background: var(--pine); border-color: var(--pine-edge); }
.tag.mv { color: var(--cp-muted); border-color: var(--cp-muted); }
.cp-card.done { opacity: .85; }
.chg td:nth-child(3), .chg td:nth-child(4) { font-family: var(--f-mono); font-variant-numeric: tabular-nums; white-space: nowrap; }
.chg td.was { color: var(--cp-muted); text-decoration: line-through; }
.check { list-style: none; padding: 0; margin: 0; display: grid; gap: 8px; }
.check li { display: flex; gap: 10px; align-items: baseline; }
.check li::before { content: ""; flex: none; width: 13px; height: 13px; border: 1.5px solid var(--cp-ink); border-radius: 2px; transform: translateY(2px); }
@page { size: letter; margin: 0.5in; }
@media print {
  :root, :root[data-theme="dark"] {
    --bg: #fff; --panel: #fff; --cp-ink: #000; --cp-muted: #444; --cp-rule: #bbb;
    --pine: #ecd9ae; --pine-edge: #a8874a; --blk: #d9c08a; --stick: #f6f3ea; --cp-accent: #9a3f1a; --flag: #fbe7dc;
    color-scheme: light; }
  body { font-size: 9.5pt; line-height: 1.35; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .wrap { max-width: none; padding: 0; gap: 12px; }
  h1 { font-size: 22pt; } h2 { font-size: 15pt; } h3 { font-size: 12pt; }
  .intro, .section, .sticks { gap: 8px; }
  .verify { padding: 10px 12px; gap: 6px; }
  .check { gap: 4px; }
  .cp-card { padding: 8px 10px; gap: 5px; }
  .sid { height: 1.5rem; min-width: 1.5rem; font-size: .9rem; }
  td, th { padding: 2px 8px 2px 0; }
  table { font-size: 9pt; }
  .tag { font-size: 6.5pt; }
  .sticks { grid-template-columns: 1fr 1fr; }
  .cp-card.wide { grid-column: 1 / -1; }
  .site-header, .site-footer, .back { display: none !important; }
  .cp-card, .verify, tr { break-inside: avoid; }
  h2 { break-after: avoid; }
  .drawing svg { min-width: 0; }
}
"""


def page(sticks):
    def card(s):
        sid, stock, cap, src, parts, note, used, left = s
        tight = ' <span class="tag">tight</span>' if left < 1 else ""
        cls = "cp-card first" + (" done" if sid in DONE else "") + (" wide" if cap > 100 else "")
        return (f'<article class="{cls}"><h3><span class="sid">{sid}</span>{stock} · {frac(cap)} in '
                f'<span class="src">{html.escape(src)} · {frac(left, 8)} in left{tight}</span></h3>'
                f'<p class="small">{html.escape(note)}</p>'
                f'<div class="drawing">{M["bar"](parts, cap)}</div>'
                f'<div class="tbl"><table><thead><tr><th>Part</th><th>What</th><th>Length</th></tr></thead>'
                f'<tbody>{rows(parts)}</tbody></table></div></article>')

    chg = [
        ("CN-J1 to J4", "North box joists", "16", "17", "Cut 4 at 17 from stick E. The four 16s already cut are spare."),
        ("CE-L", "East box wall ledger", "49-1/2", "48", "Stick E."),
        ("CE-R", "East box front rail", "49-1/2", "48-1/2", "Stick E."),
        ("FN", "North girder flange", "153-3/4", "152-1/2", "Stick G."),
        ("WN", "North girder web", "153-3/4", "151-3/4", "Stick 1."),
        ("SW-W", "SW strip west ledger", "stick E", "stick H", "35-1/8, off H's 46-1/2 end."),
        ("SW-L", "SW strip south ledger", "stick G", "spare 16", "14."),
        ("SW-J2", "SW strip south joist", "stick F", "spare 16", "12-1/2."),
        ("SB, RB × 5", "Seat block and riser blocks", "stick G", "spare 16s", "Frees G's end as the job spare."),
    ]
    chg2 = [
        ("RB", "Riser blocks", "39", "14", "Only the 7 peninsula joists at 0 take them, one on each peninsula girder. "
         "The north and west joists sit straight on the girders."),
        ("FN", "North girder flange", "152-1/2", "152-1/2", "Butts the west wall girder's 1x2 flange (as built)."),
        ("FW", "West girder flange", "154-7/8", "153-3/8", "Butts the north flange and the peninsula's north girder."),
        ("WW3", "West web, south end", "19-1/2", "18-3/4", "Overhangs 3/4 onto the peninsula girder."),
        ("WS-F, WS-W", "Short west section", "-", "27 / 28-1/2", "Between the peninsula girders: 1x3 flange on H, "
         "1x2 web on stick 8."),
        ("JW1 to JW8", "West joists", "23-1/8", "22", "As cut in the room."),
        ("SR, BK1", "Step rim and step block", "BK1 14-3/16 1x2", "18 and 14-3/16 1x3", "On edge along the 1 in "
         "step at F3. Stick H."),
        ("SP", "Splice plate", "-", "2-1/2", "1x3 under the NW girder joint. Stick H."),
        ("BK3", "Seam block, W2 / W3", "11-1/8", "10-3/8", "Now butts the west web."),
        ("JP3 to JP5", "Peninsula joists by F3", "66", "65-1/4", "Butt the step rim."),
    ]
    row = lambda r: (f'<tr><td class="pid">{r[0]}</td><td>{r[1]}</td><td class="was">{r[2]}</td><td><b>{r[3]}</b></td>'
                     f'<td class="small">{r[4]}</td></tr>')
    trs = "".join(row(r) for r in chg)
    trs2 = "".join(row(r) for r in chg2)
    body = f"""<main class="wrap">
  <header class="intro">
    <p class="small back"><a href="main-level-lumber-cut-list.html">&larr; Main level cut list</a></p>
    <p class="eyebrow">HART main level · cut list · amendments, 29 Nov and 6 Dec 2026</p>
    <h1>Main level 1x2 and 1x3: amendments</h1>
    <p>Goes with the <a href="main-level-lumber-cut-list.html">main level cut list</a>. On 29 Nov five parts measured
    different from the drawing, so some pieces moved to other sticks. On 6 Dec the north and west shelves dropped to
    -1: their joists sit straight on the girders, so most riser blocks are gone and a few parts are new. Only the
    sticks that changed are shown here. Every other stick is cut as on the cut list. Each stick was checked with a
    1/8 in kerf between cuts.</p>
    <div class="key"><span>cut to the drawing</span><span class="k-m">measure first</span><span class="k-b">riser blocks</span><span class="k-s">left over</span></div>
  </header>

  <section class="verify" aria-labelledby="chg2-title">
    <h2 id="chg2-title">6 Dec: north and west shelves at -1</h2>
    <div class="tbl"><table class="chg"><thead><tr><th>Part</th><th>What</th><th>Was</th><th>Now</th><th>Where</th></tr></thead>
    <tbody>{trs2}</tbody></table></div>
  </section>

  <section class="verify" aria-labelledby="chg-title">
    <h2 id="chg-title">29 Nov: measured in the room</h2>
    <div class="tbl"><table class="chg"><thead><tr><th>Part</th><th>What</th><th>Was</th><th>Now</th><th>Where</th></tr></thead>
    <tbody>{trs}</tbody></table></div>
  </section>

  <section class="verify" aria-labelledby="watch-title">
    <h2 id="watch-title">Keep in mind</h2>
    <ul class="check">
      <li><span><b>The job spare moved from E to G.</b> E's 57-1/2 in end went into the 17s. G's end, about 39 in once
      FN is cut, is the spare now. Don't cut it up.</span></li>
      <li><span><b>Long 1x3 spares.</b> G's 39 in end and H's 27 in end are the spares for a miscut 54 in rail or
      ledger, SW-R or CE-L/CE-R. Past that, one more 16 ft 1x3.</span></li>
      <li><span><b>The girders are up.</b> FW, FN and the webs are cut and joined as built (framing sheet 4). If the
      short west section is already cut too, skip WS-F and WS-W.</span></li>
      <li><span><b>The 16s are 1x3.</b> Don't use them for 1x2 parts such as the 15-7/8 north joists: they stand an
      inch taller.</span></li>
      <li><span><b>Stick H has room again.</b> With 25 fewer riser blocks it carries the short west flange, the step
      pieces and the splice plate and still ends about 27 in long, a second spare.</span></li>
      <li><span><b>The step pieces are 1x3.</b> SR and BK1 stand on edge with their tops at -0.72, 1 in above the
      shelf joists, so F3 stays at 0 (framing sheet 5).</span></li>
    </ul>
  </section>

  <section class="section">
    <h2>Sticks that changed</h2>
    <p>Cut each stick left to right, longest piece first.</p>
    <div class="sticks">{"".join(card(s) for s in sticks)}</div>
  </section>
</main>"""

    return wrap(body)


TITLE = "Main level cut list amendment — HART"
DESC = ("Amendment to the main level lumber cut list: the lengths measured in the room and the sticks the "
        "pieces moved to.")
TEMPLATE = ""


def wrap(body):
    """Head, styles and site chrome from the published cut list; the body is this page's."""
    t = TEMPLATE
    head = t[:t.index("</style>")]
    head = re.sub(r"<title>.*?</title>", f"<title>{TITLE}</title>", head, count=1)
    head = re.sub(r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{DESC}">', head,
                  count=1)
    chrome = t[t.index("</style>"):t.index("<main")]
    tail = t[t.index("</main>") + len("</main>"):]
    return head + EXTRA_CSS + chrome + body + tail


if __name__ == "__main__":
    TEMPLATE = Path(sys.argv[1]).read_text()
    out = Path(sys.argv[2])
    out.write_text(page(check()))
    if len(sys.argv) > 3:
        shutil.copyfile(out, sys.argv[3])
