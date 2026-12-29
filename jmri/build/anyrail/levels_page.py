#!/usr/bin/env hart-python
"""Build the track plan article (www/build/track-plan.html): each level of the plan, drawn to scale.

    python3 jmri/build/anyrail/levels_page.py [--levels DIR] [--site HTML] [--artifact HTML [--panel PNG]] [--check]

DIR (default `jmri/build/anyrail/levels/`) holds what levels_svg.py wrote from the plan: a drawing per level (lower.svg, main.svg, and upper.svg if the plan has one) and
levels_meta.json, which names the plan version printed on the page. The site copy is written by www/scripts/site_views.py --tracked, not here; --site HTML writes one elsewhere, and --check
compares the site copy with what this builds. It is the Build section article; never edit it by hand. Every number on the page comes from levels_meta.json, from
block_lengths.csv and block_lengths_measured.csv (plan and timed block lengths, hartlib.layout.block_lengths) or from the helix tracks (hartlib.layout.railroad.read_helix_tracks:
plan_overrides.json, and preferences.json's track_labels for the names shown); nothing is typed here. A figure that
disagrees with another source, or a source that is missing, raises LevelsPageError, which main() prints as the exit
message.

The lower level is drawn and signalled on the plan's lengths. block_lengths_measured.csv holds a timed length only for
the blocks a loco was timed over (the test loop and the Switch 5 to Switch 15 run); the page sets those next to the
plan's.
"""

from __future__ import annotations

import argparse
import base64
import collections
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import railroad as railroad

hartlib.root.use("jmri/build/anyrail")
import levels_svg  # noqa: E402
from levels_facts import HELIX_SOURCE as HELIX_SOURCE
from levels_facts import LEVEL_NAMES as LEVEL_NAMES
from levels_facts import LOOP_START as LOOP_START
from levels_facts import HelixRow as HelixRow
from levels_facts import LevelMeta as LevelMeta
from levels_facts import LevelsPageError as LevelsPageError
from levels_facts import Meta as Meta
from levels_facts import TimedRow as TimedRow
from levels_facts import block_rows as block_rows
from levels_facts import climb as climb
from levels_facts import drawn_levels as drawn_levels
from levels_facts import helix_rows as helix_rows
from levels_facts import inches as inches
from levels_facts import line_climbs as line_climbs
from levels_facts import loop_fit_plan as loop_fit_plan
from levels_facts import loop_names as loop_names
from levels_facts import read_meta as read_meta
from levels_facts import run_passes as run_passes
from levels_facts import timed_groups as timed_groups
from levels_facts import timed_rows as timed_rows
from level_labels import label_box  # noqa: E402
from levels_svg import switch_key  # noqa: E402

TURNOUT_LABEL = re.compile(r'<text class="tl" x="([\d.-]+)" y="([\d.-]+)">([^<]*)</text>')
PLAN_VERSION = re.compile(r"\d+(\.\d+)*[A-Za-z]?")
SCALE_BAR_CM = 10  # the room under the drawing that keeps the scale bar off the track
TERMINAL_SWITCHES = {"7", "9", "11", "13"}  # the lower level text names these


class Sections(NamedTuple):
    """The article's parts, in page order."""

    intro: str
    lower_level: str
    lengths: str
    main: str
    upper: str  # "" for an empty upper level: the page leaves it out
    helix: str


def height_text(cm: float) -> str:
    """ "15 in (38.1 cm)" for a height read from the plan."""
    return "%g in (%.1f cm)" % (round(inches(abs(cm)), 2), abs(cm))


def laps_note(rows: list[TimedRow]) -> str:
    """ "33 laps (16 for East Ext)": the laps most blocks were timed over, and the exceptions."""
    laps = collections.Counter(r.laps for r in rows if r.laps)
    if not laps:
        raise LevelsPageError(
            "no loop block's note in block_lengths_measured.csv gives its laps ('+-N in over M laps')"
        )
    common = laps.most_common(1)[0][0]
    odd = [
        "%d for %s" % (r.laps, r.name.removeprefix("Track ").rstrip(" *")) for r in rows if r.laps and r.laps != common
    ]
    return "%d laps%s" % (common, " (%s)" % ", ".join(odd) if odd else "")


def length_table(rows: list[TimedRow], total_label: str | None = None) -> str:
    h = (
        '<div class="tw"><table><thead><tr><th>Block</th><th class="n">Plan, in</th><th class="n">Timed, in</th>'
        '<th class="n">Difference</th><th class="n">&plusmn;</th></tr></thead><tbody>'
    )
    for r in rows:
        h += (
            '<tr><td>%s</td><td class="n">%.1f</td><td class="n">%.1f</td><td class="n">%+.1f</td><td class="n">%s</td></tr>'
            % (
                r.name,
                r.plan_in,
                r.timed_in,
                r.timed_in - r.plan_in,
                "%.1f" % r.spread_in if r.spread_in is not None else "&ndash;",
            )
        )
    if total_label:
        plan, timed = sum(r.plan_in for r in rows), sum(r.timed_in for r in rows)
        h += (
            '<tr><td><b>%s</b></td><td class="n"><b>%.1f</b></td><td class="n"><b>%.1f</b></td>'
            '<td class="n"><b>%+.1f</b></td><td></td></tr>'
        ) % (total_label, plan, timed, timed - plan)
    return h + "</tbody></table></div>"


def figure(svg: str, bbox: list[float], label: str) -> str:
    """The level's drawing, cropped to its bbox with a margin, and a 100 cm scale bar."""
    pad = 12
    # why: a switch number is drawn last, on a plate in the card colour covering the text's whole box, so no line shows through it
    found = list(TURNOUT_LABEL.finditer(svg))
    boxes = [label_box(float(m.group(1)), float(m.group(2)), m.group(3)) for m in found]
    plates = "".join(
        '<rect class="tp" x="%.1f" y="%.1f" width="%.1f" height="%.0f" rx="1.5"/>' % (b.x, b.y, b.w, b.h) for b in boxes
    )
    svg = TURNOUT_LABEL.sub("", svg) + plates + "".join(m.group(0) for m in found)
    x, y = min([bbox[0], *(b.x for b in boxes)]) - pad, min([bbox[1], *(b.y for b in boxes)]) - pad
    foot = max([bbox[3], *(b.y + b.h for b in boxes)])
    w, hgt = max([bbox[2], *(b.x + b.w for b in boxes)]) + pad - x, foot + SCALE_BAR_CM + pad - y
    bar = (
        '<rect class="tp" x="%.0f" y="%.0f" width="30" height="8" rx="1.5"/><line class="scale" x1="%.0f" y1="%.0f" x2="%.0f" y2="%.0f"/><text class="rl" x="%.0f" y="%.0f">100 cm</text>'
        % (x + 5, y + hgt - 19, x + 6, y + hgt - 8, x + 106, y + hgt - 8, x + 6, y + hgt - 13)
    )
    return '<div class="plan"><svg viewBox="%.0f %.0f %.0f %.0f" role="img" aria-label="%s">%s%s</svg></div>' % (
        x,
        y,
        w,
        hgt,
        label,
        svg,
        bar,
    )


def summary_table(meta: Meta) -> str:
    h = (
        '<div class="tw"><table><thead><tr><th>Level</th><th class="n">Height above main</th>'
        '<th class="n">Switch parts</th><th class="n">Flex track</th></tr></thead><tbody>'
    )
    for level in drawn_levels(meta):
        lv = meta["levels"][level]
        flex = lv["flex_m"] + lv["ramp_m"]
        h += '<tr><td>%s</td><td class="n">%s</td><td class="n">%d</td><td class="n">%.1f m</td></tr>' % (
            LEVEL_NAMES[level],
            _and(["%+.1f" % h["cm"] if h["cm"] else "0" for h in lv["heights"]]) + " cm",
            lv["switches"],
            flex,
        )
    return h + "</tbody></table></div>"


def lines_text(meta: Meta) -> str:
    """The main level's low line and high line, and the climbs between them; "" when all its switches sit at one height."""
    heights, climbs = meta["levels"]["main"]["heights"], line_climbs(meta)
    if len(heights) < 2:
        return ""
    if len(heights) > 2 or not climbs:
        raise LevelsPageError("the main level is not a low line, a high line and climbs between them; rewrite the text")
    low, high = heights
    lengths = _and(["%.1f" % r["flex_m"] for r in climbs])
    return (
        " The main level is one level at two track heights: the low line, with %d switch parts, and the high line "
        "%s above it, with %d. Climbs with %s m of flex join the two."
        % (low["switches"], height_text(high["cm"] - low["cm"]), high["switches"], lengths)
    )


def switch_note(lv: LevelMeta) -> str:
    """What the level's switch parts are: the double crossover and three-way, and the numbers two parts share."""
    if lv["threeways"] > 1 or lv["crossovers"] > 1:
        raise LevelsPageError("the level has more than one three-way or double crossover; switch_note needs a rewrite")
    bits = [name for name, n in (("a three-way", lv["threeways"]), ("a double crossover", lv["crossovers"])) if n]
    twice = sorted((s for s, n in collections.Counter(lv["labels"]).items() if n > 1), key=switch_key)
    note = ""
    if bits:
        note += (
            " %s counts as one part." % " and ".join(bits).capitalize()
            if len(bits) == 1
            else " %s each count as one part." % " and ".join(bits).capitalize()
        )
    if twice:
        note += " Switches %s each have two turnouts that carry the one number." % _and(twice)
    return note


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def level_words(meta: Meta) -> str:
    return _and([LEVEL_NAMES[level].lower() for level in drawn_levels(meta)])


def figures(levels: Path, meta: Meta) -> dict[str, str]:
    """{level: its drawing}, from the level's svg in `levels`."""
    out = {}
    for k in drawn_levels(meta):
        lv = meta["levels"][k]
        path = levels / (k + ".svg")
        try:
            svg = path.read_text()
        except OSError as exc:
            raise LevelsPageError(f"cannot read {path} ({exc.strerror}); run levels_svg.py") from exc
        out[k] = figure(svg, lv["bbox"], "%s level of plan %s" % (LEVEL_NAMES[k], meta["plan"]))
    return out


def intro_text(meta: Meta) -> str:
    lv = meta["levels"]
    ramp = climb(meta)
    above = " and the upper level %s above it" % height_text(lv["upper"]["height_cm"]) if ramp else ""
    up = ", and a ramp of %.1f m of flex climbs from the main level to the upper level" % ramp["flex_m"] if ramp else ""
    return (
        "<p>Track plans of the %s levels, drawn to scale in centimetres from layout plan version %s. "
        "The lower level lies %s below the main level%s. Two helix tracks join it to the main level%s.%s "
        "The drawings show track only and are generated from the plan file by script; "
        "each turnout carries its switch number on the railroad.</p>"
        % (level_words(meta), meta["plan"], height_text(lv["lower"]["height_cm"]), above, up, lines_text(meta))
        + summary_table(meta)
        + '<p class="muted">Switch parts are the plan&rsquo;s turnouts. Flex track is the total length of the flex pieces on the level, ramps included.</p>'
    )


def lower_level_text(low: LevelMeta, fig: str) -> str:
    if not set(low["labels"]) >= TERMINAL_SWITCHES:
        raise LevelsPageError(
            "the lower level drawing has no Switch 7, 9, 11 and 13; the engine terminal text needs them"
        )
    return (
        '<div class="key"><span class="k-trk">track</span><span class="k-ramp">helix, below its top layer</span></div>'
        + fig
        + "<p>%d switch parts and %.1f m of flex, with %.1f m of helix below its top layer drawn dotted. "
        "The plan includes the Switch 7 crossover, Switches 9, 11 and 13, and the engine terminal tracks EH-1 to EH-3.%s</p>"
        % (low["switches"], low["flex_m"], low["ramp_m"], switch_note(low))
    )


def lengths_text(plan: str, loop: list[TimedRow], run: list[TimedRow], notes: Mapping[str, str]) -> str:
    laps = laps_note(loop)
    loop_plan = loop_fit_plan((r.name for r in loop), notes)
    loco, slow, fast = run_passes((r.name for r in run), notes)
    return (
        "<h3>Plan lengths and timed lengths</h3>"
        "<p>The lower level is drawn and signalled on the plan&rsquo;s lengths. JMRI holds a timed length for the blocks a loco was timed over and the plan length for the rest. "
        "The test loop was timed over %s with each block taken as its share of the loop, fitted to the turnout positions of plan %s. "
        "%s timed the Switch 5 to Switch 15 run on two passes at different speeds (steps %s and %s). "
        "The loop blocks add up to %s in timed against %s in on plan %s.</p>"
        '<h3>Test loop</h3><p class="muted">Inches, in the order a loco runs the loop from Switch 5. &plusmn; is the spread over the laps.</p>'
        % (
            laps,
            loop_plan,
            loco,
            slow,
            fast,
            format(sum(r.timed_in for r in loop), ",.1f"),
            format(sum(r.plan_in for r in loop), ",.1f"),
            plan,
        )
        + length_table(loop, "Loop total")
        + "<h3>Switch 5 to Switch 15 run</h3>"
        + length_table(run)
    )


def main_text(mid: LevelMeta, fig: str, upper: bool = True) -> str:
    return (
        '<div class="key"><span class="k-trk">track</span><span class="k-ramp">the helix&rsquo;s top layer, and the %s</span></div>'
        % ("climb to the upper level" if upper else "climbs from the low line to the high line")
        + fig
        + "<p>%d switch parts and %.1f m of flex, with %.1f m of ramp drawn dotted.%s</p>"
        % (mid["switches"], mid["flex_m"], mid["ramp_m"], switch_note(mid))
    )


def upper_text(high: LevelMeta, fig: str) -> str:
    return (
        '<div class="key"><span class="k-trk">track</span></div>'
        + fig
        + "<p>%d switch parts and %.1f m of flex at %s above the main level.%s</p>"
        % (high["switches"], high["flex_m"], height_text(high["height_cm"]), switch_note(high))
    )


def helix_text(meta: Meta, helix: list[HelixRow]) -> str:
    cut = meta["cut_cm"]
    low, mid = meta["levels"]["lower"], meta["levels"]["main"]
    higher = sorted((r.top for r in helix if r.top_cm > mid["height_cm"]), key=switch_key)
    on = " to the low line, and the track to Switch %s climbs on to the high line" % _and(higher) if higher else ""
    h = (
        '<div class="tw"><table><thead><tr><th>Helix track</th><th class="n">From lower</th><th class="n">To main</th>'
        '<th class="n">Run, in</th><th class="n">Below %g cm, in</th><th class="n">Above, in</th></tr></thead><tbody>'
        % cut
    )
    for r in helix:
        h += (
            '<tr><td>%s</td><td class="n">Switch %s</td><td class="n">Switch %s</td><td class="n">%.1f</td>'
            '<td class="n">%.1f</td><td class="n">%.1f</td></tr>'
        ) % (r.shown, r.foot, r.top, r.run_in, r.below_in, r.above_in)
    return (
        "<p>The two helix tracks run from Switches %s on the lower level up to Switches %s on the main level, a rise of %s%s. "
        "The steepest piece of flex in any ramp is %.2f%%. The run is the plan&rsquo;s length from switch to switch, flex and straight track together; "
        "the schematic draws the lower level&rsquo;s share, up to the %g cm cut, and the main level&rsquo;s share above it. "
        'More on the <a href="../helix/index.html">helix page</a>.</p>'
        % (
            _and(sorted({r.foot for r in helix}, key=switch_key)),
            _and(sorted({r.top for r in helix}, key=switch_key)),
            height_text(mid["height_cm"] - low["height_cm"]),
            on,
            meta["max_grade_pct"],
            cut,
        )
        + h
        + "</tbody></table></div>"
    )


def sections(levels: Path, meta: Meta) -> Sections:
    """The article's parts from the drawings in `levels`, `meta` and the block tables."""
    blocks, measured = block_rows()
    lv = meta["levels"]
    fig = figures(levels, meta)
    helix = helix_rows(meta, blocks)
    lower_level = lower_level_text(lv["lower"], fig["lower"])
    intro = intro_text(meta)
    loop, run = timed_groups(blocks, measured)
    notes = {name: m.note for name, m in measured.items()}
    return Sections(
        intro=intro,
        lower_level=lower_level,
        lengths=lengths_text(meta["plan"], loop, run, notes),
        main=main_text(lv["main"], fig["main"], "upper" in fig),
        upper=upper_text(lv["upper"], fig["upper"]) if "upper" in fig else "",
        helix=helix_text(meta, helix),
    )


CSS = """
.plan{background:var(--card);border:1px solid var(--rule);border-radius:6px;padding:8px;overflow-x:auto}
.plan svg{width:100%;height:auto;min-width:520px;display:block}
polyline,line,circle{fill:none;stroke-linecap:round}
.trk{stroke:var(--track);stroke-width:1.6}
.ramp{stroke:var(--sw7);stroke-width:1.5;stroke-dasharray:2 2.4}
.to{stroke:var(--fg);stroke-width:2}
.rl{font:5.5px var(--body);fill:var(--fg)}
.tl{font:600 7px var(--display);fill:var(--fg)}
.tk{stroke:var(--fg);stroke-width:.5}
.tp{fill:var(--card);stroke:none}
.scale{stroke:var(--fg);stroke-width:1.4}
.key{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:.85rem;color:var(--muted);margin-bottom:8px}
.key span::before{content:"";display:inline-block;width:22px;height:0;border-top:3px solid;vertical-align:middle;margin-right:6px}
.k-ramp::before{border-color:var(--sw7)!important;border-top-style:dotted!important}.k-trk::before{border-color:var(--track)!important}
.feature-body.lv{max-width:none;font-family:var(--font-body);font-size:1rem;line-height:1.55}
.feature-body.lv h2{margin-top:0}
.feature-body.lv p{max-width:70ch}
.lv li{max-width:70ch}
.lv h2 .num{display:block;font-size:.85rem;letter-spacing:.12em;color:var(--muted)}
.tw{overflow-x:auto}
.lv table{border-collapse:collapse;width:100%;font-size:.9rem;font-variant-numeric:tabular-nums}
.lv td,.lv th{text-align:left;padding:4px 8px 4px 0;border-bottom:1px solid var(--rule);vertical-align:top}
.lv td.n,.lv th.n{text-align:right;padding-left:10px}
.lv table.nw td.n{white-space:nowrap}
@media (max-width:480px){.lv table{font-size:.84rem}.lv td,.lv th{padding-right:6px}.lv td.n,.lv th.n{padding-left:6px}}
.lv th{font-weight:600;color:var(--muted);font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}
.lv ol,.lv ul{padding-left:1.3em;display:flex;flex-direction:column;gap:8px}
"""


def body(t: Sections) -> str:
    upper = '<section id="upper"><h2><span class="num">03</span>Upper level</h2>' + t.upper + "</section>"
    return (
        t.intro
        + '<section id="staging"><h2><span class="num">01</span>Lower level</h2>'
        + t.lower_level
        + t.lengths
        + "</section>"
        '<section id="main"><h2><span class="num">02</span>Main level</h2>'
        + t.main
        + "</section>"
        + (upper if t.upper else "")
        + '<section id="helix"><h2><span class="num">%s</span>Helix</h2>' % ("04" if t.upper else "03")
        + t.helix
        + "</section>"
    )


SITE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Track plan — HART</title>
  <meta name="description" content="Track plans of the @LEVELS@ levels drawn to scale from plan @PLAN@, with the helix and the plan and timed block lengths.">
  <link rel="stylesheet" href="../css/ops.css">
  <script src="../js/theme.js"></script>
  <link rel="stylesheet" href="../css/article.css">
  <style>
    :root{--track:#6b7a86;--sw7:#a85a10;--fg:var(--ink);--display:var(--font-display);--body:var(--font-body)}
    :root[data-theme="dark"]{--track:#8d9892;--sw7:#e0994f}
    @media screen and (prefers-color-scheme:dark){:root[data-theme="device"]{--track:#8d9892;--sw7:#e0994f}}
    .lv section,.lv .plan{min-width:0;max-width:100%%}
    .lv h3{font-family:var(--font-display);font-size:1.15rem;margin:1.6rem 0 .4rem;color:var(--brand-2)}
%s
  </style>
</head>
<body>
  <header class="site-header" data-ops-header></header>
  <main>
    <article class="feature">
      <header class="feature-head">
        <h1>Track plan</h1>
        <p class="standfirst">@CAPITAL_LEVELS@ level drawn to scale from plan @PLAN@, with the helix and the plan and timed block lengths.</p>
        <p class="byline">The Build · November 2026</p>
      </header>
      <nav class="feature-toc" aria-label="On this page">
        <h2>On this page</h2>
        <ol>
          <li><a href="#staging">Lower level</a></li>
          <li><a href="#main">Main level</a></li>@UPPER_LINK@
          <li><a href="#helix">Helix</a></li>
        </ol>
      </nav>
      <div class="feature-body lv">
%s
      </div>
    </article>
  </main>
  <footer class="site-footer" data-ops-footer></footer>
  <script src="../js/nav.js"></script>
  <script>document.addEventListener("DOMContentLoaded", function () { HARTOps.mountChrome("build-track-plan"); });</script>
</body>
</html>
"""

ART = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Level Plans @PLAN@</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Space+Grotesk:wght@600&display=swap">
<style>
:root{--bg:#f6f7f5;--fg:#1d2320;--muted:#5d6862;--rule:#d5dbd7;--track:#8d9892;--sw7:#b5651d;--card:#ffffff;--display:"Space Grotesk",system-ui,sans-serif;--body:"Inter",system-ui,sans-serif;color-scheme:light}
@media (prefers-color-scheme:dark){:root[data-theme="device"]{--bg:#141816;--fg:#e4e9e6;--muted:#9aa59f;--rule:#2c3330;--track:#6b7570;--sw7:#e0994f;--card:#1b201e;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#141816;--fg:#e4e9e6;--muted:#9aa59f;--rule:#2c3330;--track:#6b7570;--sw7:#e0994f;--card:#1b201e;color-scheme:dark}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 var(--body)}
.wrap{max-width:1100px;margin:0 auto;padding:24px max(16px,env(safe-area-inset-right,0px)) 48px max(16px,env(safe-area-inset-left,0px))}
h1{font-family:var(--display);font-size:1.7rem;margin:0 0 4px;text-wrap:balance}
h2{font-family:var(--display);font-size:1.35rem;margin:2.2rem 0 8px}
h3{font-family:var(--display);font-size:1.05rem;margin:1.6rem 0 6px}
p{margin:.5rem 0;max-width:70ch}.muted{color:var(--muted)}
a{color:var(--track)}
%s
.panel img{border:1px solid var(--rule);border-radius:6px;background:#121418;max-width:100%%}  /* colour-ok: the schematic's own dark backing */
</style></head><body><div class="wrap"><h1>Level plans from plan @PLAN@</h1>
<p class="muted">@CAPITAL_LEVELS@ level, drawn to scale from plan @PLAN@.</p>
<div class="lv">
%s
</div>
@PANEL@
</div></body></html>
"""


def render(levels: Path) -> tuple[str, str]:
    """(site html, artifact html without a panel picture) for the drawings in `levels`."""
    meta = read_meta(levels)
    plan = meta["plan"]
    if not isinstance(plan, str) or not PLAN_VERSION.fullmatch(plan):
        raise LevelsPageError(f"the plan version is a number like 5.6I, not {plan!r}")
    t = sections(levels, meta)
    names = level_words(meta)
    fills = {
        "@PLAN@": plan,
        "@LEVELS@": names,
        "@CAPITAL_LEVELS@": names.capitalize(),
        "@UPPER_LINK@": '\n          <li><a href="#upper">Upper level</a></li>' if t.upper else "",
    }
    site, art = (page % (CSS, body(t)) for page in (SITE, ART))
    for token, text in fills.items():
        site, art = site.replace(token, text), art.replace(token, text)
    return site, art


def panel_section(png: Path) -> str:
    """The artifact copy's Layout Editor picture, embedded."""
    try:
        data = base64.b64encode(png.read_bytes()).decode()
    except OSError as exc:
        raise LevelsPageError(f"cannot read the panel picture {png} ({exc.strerror})") from exc
    return (
        '<section class="panel"><h3>The panel, for comparison</h3><p class="muted">Layout Editor view of the built lower level, not to scale.</p>'
        '<img alt="Layout Editor panel" src="data:image/png;base64,%s"></section>' % data
    )


def check_site(levels: Path, site: Path) -> int | str:
    if levels == HERE / "levels" and (drawn := levels_svg.main(["--check"])):
        return drawn
    try:
        text = render(levels)[0]
    except LevelsPageError as exc:
        return str(exc)
    if not site.is_file() or site.read_text() != text:
        return f"{site} differs from what levels_page.py builds; run www/scripts/site_views.py --tracked --only build/track-plan.html"
    print("levels_page: the site article is current")
    return 0


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--levels", default=str(HERE / "levels"), help="folder levels_svg.py wrote")
    ap.add_argument("--site", help="the Build article to write, or to compare with under --check")
    ap.add_argument("--artifact", help="also write the standalone artifact copy here")
    ap.add_argument("--panel", help="a Layout Editor picture for the artifact copy only")
    ap.add_argument("--check", action="store_true", help="write nothing; fail if the site article differs")
    a = ap.parse_args(argv)
    if a.panel and not a.artifact:
        ap.error("--panel goes into the artifact copy only; give --artifact too")
    if a.check:
        if not a.site:
            ap.error("--check needs --site: the article to compare")
        sys.exit(check_site(Path(a.levels), Path(a.site)))
    try:
        site, art = render(Path(a.levels))
    except LevelsPageError as exc:
        raise SystemExit(str(exc)) from exc
    if a.site:
        Path(a.site).write_text(site)
    elif not a.artifact:
        print(
            "levels_page: nothing written; the site copy is www/scripts/site_views.py --tracked --only build/track-plan.html"
        )
    if a.artifact:
        # the panel picture goes into the artifact copy only, so a missing one leaves the site article written
        try:
            extra = panel_section(Path(a.panel)) if a.panel else ""
        except LevelsPageError as exc:
            raise SystemExit(str(exc)) from exc
        Path(a.artifact).write_text(art.replace("@PANEL@", extra))


if __name__ == "__main__":
    main()
