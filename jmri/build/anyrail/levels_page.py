#!/usr/bin/env hart-python
"""Build the track plan article (www/build/track-plan.html): each level of the plan, drawn to scale.

    python3 jmri/build/anyrail/levels_page.py [--levels DIR] [--site HTML] [--artifact HTML [--panel PNG]] [--check]

DIR (default `jmri/build/anyrail/levels/`) holds what levels_svg.py wrote from the plan: a drawing per level (lower.svg, main.svg, and upper.svg if the plan has one) and
levels_meta.json, which names the plan version printed on the page. The site copy is written by jmri/build/site/site_package.py --tracked, not here; --site HTML writes one elsewhere, and --check
compares the site copy with what this builds. It is the Build section article; never edit it by hand. Every number on the page comes from levels_meta.json, from
block_lengths.csv and block_lengths_measured.csv (plan and timed block lengths, hartlib.layout.block_lengths) or from the helix tracks (hartlib.layout.railroad.read_helix_tracks:
plan_overrides.json, and preferences.json's track_labels for the names shown); nothing is typed here. A figure that
disagrees with another source, or a source that is missing, raises LevelsPageError, which main() prints as the exit
message.

The lower level is drawn and signalled on the plan's lengths. block_lengths_measured.csv holds a timed length only for
the blocks a loco was timed over (the test loop and the timed run); the page sets those next to the
plan's.
"""

from __future__ import annotations

import argparse
import base64
import collections
import re
import sys
from collections.abc import Iterable, Mapping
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
from levels_facts import LOOP_START as LOOP_START
from levels_facts import NAMED as NAMED
from levels_facts import HelixRow as HelixRow
from levels_facts import LevelMeta as LevelMeta
from levels_facts import LevelsPageError as LevelsPageError
from levels_facts import Meta as Meta
from levels_facts import TimedRow as TimedRow
from levels_facts import base_level as base_level
from levels_facts import block_rows as block_rows
from levels_facts import drawn_levels as drawn_levels
from levels_facts import helix_pairs as helix_pairs
from levels_facts import helix_rows as helix_rows
from levels_facts import inches as inches
from levels_facts import level_climbs as level_climbs
from levels_facts import line_climbs as line_climbs
from levels_facts import loop_fit_plan as loop_fit_plan
from levels_facts import loop_names as loop_names
from levels_facts import read_meta as read_meta
from levels_facts import run_passes as run_passes
from levels_facts import timed_groups as timed_groups
from levels_facts import timed_rows as timed_rows
from levels_facts import title as title
from level_labels import label_box  # noqa: E402
from levels_svg import switch_key  # noqa: E402

TURNOUT_LABEL = re.compile(r'<text class="tl" x="([\d.-]+)" y="([\d.-]+)">([^<]*)</text>')
PLAN_VERSION = re.compile(r"\d+(\.\d+)*[A-Za-z]?")
SCALE_BAR_CM = 10  # the room under the drawing that keeps the scale bar off the track
NUMBERS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


class Sections(NamedTuple):
    """The article's parts, in page order."""

    intro: str
    levels: dict[str, str]
    helix: str  # "" for a plan with no helix: the page leaves it out
    lengths: list[tuple[str, str, str]]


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


def signed(cm: float) -> str:
    return "%+.1f" % cm if cm else "0"


def count(n: int, thing: str) -> str:
    """ "one helix track", "two helix tracks"."""
    return "%s %s%s" % (NUMBERS[n] if n < len(NUMBERS) else n, thing, "" if n == 1 else "s")


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + "." if text else ""


def switches(labels: Iterable[str]) -> str:
    """ "Switch 37", or "Switches 37 and 39" in number order."""
    found = sorted(set(labels), key=switch_key)
    return "Switch%s %s" % ("" if len(found) == 1 else "es", _and(found))


def summary_table(meta: Meta) -> str:
    base = base_level(meta)
    zero = any(h["cm"] == 0 for h in meta["levels"][base]["heights"])
    h = (
        '<div class="tw"><table><thead><tr><th>Level</th><th class="n">Height %s</th>'
        '<th class="n">Switch parts</th><th class="n">Flex track</th></tr></thead><tbody>'
    ) % ("above " + title(base).lower() if zero else "on the plan")
    for level in drawn_levels(meta):
        lv = meta["levels"][level]
        flex = lv["flex_m"] + lv["ramp_m"]
        h += '<tr><td>%s</td><td class="n">%s</td><td class="n">%d</td><td class="n">%.1f m</td></tr>' % (
            title(level),
            _and([signed(h["cm"]) for h in lv["heights"]]) + " cm",
            lv["switches"],
            flex,
        )
    return h + "</tbody></table></div>"


def lines_text(meta: Meta, level: str) -> str:
    """The heights of a level's switches and the climbs between them: a low line and a high line when there are two; ""
    when all sit at one height."""
    heights, climbs = meta["levels"][level]["heights"], line_climbs(meta, level)
    if len(heights) < 2:
        return ""
    if len(heights) == 2:
        low, high = heights
        lines = "the low line, with %d switch parts, and the high line %s above it, with %d" % (
            low["switches"],
            height_text(high["cm"] - low["cm"]),
            high["switches"],
        )
    else:
        lines = _and(["%s cm, with %d switch parts" % (signed(h["cm"]), h["switches"]) for h in heights])
    text = "The %s level is one level at %s: %s." % (title(level).lower(), count(len(heights), "track height"), lines)
    if climbs:
        text += " %s with %s m of flex join%s %s." % (
            "Climbs" if len(climbs) > 1 else "A climb",
            _and(["%.1f" % r["flex_m"] for r in climbs]),
            "" if len(climbs) > 1 else "s",
            "the two" if len(heights) == 2 else "them",
        )
    return text


def switch_note(lv: LevelMeta) -> str:
    """What the level's switch parts are: the double crossovers and three-ways, and the numbers two parts share."""
    kinds = [(n, name) for name, n in (("three-way", lv["threeways"]), ("double crossover", lv["crossovers"])) if n]
    twice = sorted((s for s, n in collections.Counter(lv["labels"]).items() if n > 1), key=switch_key)
    note = ""
    if kinds:
        bits = " and ".join("a " + name if n == 1 else count(n, name) for n, name in kinds).capitalize()
        note += " %s %s as one part." % (bits, "counts" if sum(n for n, _ in kinds) == 1 else "each count")
    if twice:
        note += " Switches %s each have two turnouts that carry the one number." % _and(twice)
    return note


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def level_words(meta: Meta) -> str:
    return _and([title(level).lower() for level in drawn_levels(meta)])


def plural(meta: Meta) -> str:
    return "s" if len(drawn_levels(meta)) > 1 else ""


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
        out[k] = figure(svg, lv["bbox"], "%s level of plan %s" % (title(k), meta["plan"]))
    return out


def height_from(meta: Meta, level: str, base: str) -> str:
    """ "15 in (38.1 cm) below": how a level lies to the base level, lowest height to lowest height."""
    gap = meta["levels"][level]["height_cm"] - meta["levels"][base]["height_cm"]
    return "%s %s" % (height_text(gap), "below" if gap < 0 else "above")


def heights_text(meta: Meta) -> str:
    """How the levels lie to the base level, and the helix tracks and ramps that join them."""
    base = base_level(meta)
    others = [k for k in drawn_levels(meta) if k != base]
    lies = ["the %s level %s it" % (title(k).lower(), height_from(meta, k, base)) for k in others]
    if others:
        first, main = others[0], title(base).lower()
        lies[0] = "the %s level lies %s the %s level" % (title(first).lower(), height_from(meta, first, base), main)
    joins = [
        "%s join%s %s to the %s level"
        % (
            count(n, "helix track"),
            "s" if n == 1 else "",
            "it" if foot == others[0] else "the %s level" % title(foot).lower(),
            title(top).lower(),
        )
        for (foot, top), n in helix_pairs(meta).items()
    ] + [
        "a ramp of %.1f m of flex climbs from the %s level to the %s level"
        % (r["flex_m"], title(r["foot"]).lower(), title(r["top"]).lower())
        for r in level_climbs(meta)
    ]
    return " ".join(filter(None, [sentence(_and(lies)) if lies else "", sentence(", and ".join(joins))]))


def intro_text(meta: Meta) -> str:
    about = [heights_text(meta), *(lines_text(meta, level) for level in drawn_levels(meta))]
    return (
        "<p>Track plan%s of the %s level%s, drawn to scale in centimetres from layout plan version %s. %s"
        "The drawings show track only and are generated from the plan file by script; "
        "each turnout carries its switch number on the railroad.</p>"
        % (plural(meta), level_words(meta), plural(meta), meta["plan"], "".join(t + " " for t in about if t))
        + summary_table(meta)
        + '<p class="muted">Switch parts are the plan&rsquo;s turnouts. Flex track is the total length of the flex pieces on the level, ramps included.</p>'
    )


def dotted(meta: Meta, level: str) -> list[str]:
    """What a level draws dotted: its share of the helix tracks, and the climbs that start on it."""
    pairs, own = helix_pairs(meta), line_climbs(meta, level)
    two = len(meta["levels"][level]["heights"]) == 2
    return [
        *(["helix&rsquo;s top layer"] if any(top == level for _, top in pairs) else []),
        *(["helix below its top layer"] if any(foot == level for foot, _ in pairs) else []),
        *([("climbs from the low line to the high line" if two else "climbs on the level")] if own else []),
        *("climb to the %s level" % title(r["top"]).lower() for r in level_climbs(meta) if r["foot"] == level),
    ]


def level_text(meta: Meta, level: str, fig: str) -> str:
    """A level's key, drawing and counts."""
    lv, base, dots = meta["levels"][level], base_level(meta), dotted(meta, level)
    below = dots == ["helix below its top layer"]
    key = "helix, below its top layer" if below else "the " + ", and the ".join(dots)
    if dots:
        more = ", with %.1f m of %s drawn dotted" % (lv["ramp_m"], dots[0] if below else "ramp")
    else:
        more = "" if level == base else " at %s the %s level" % (height_from(meta, level, base), title(base).lower())
    note = NAMED[level].note if level in NAMED else ""
    return (
        '<div class="key"><span class="k-trk">track</span>%s</div>'
        % ('<span class="k-ramp">%s</span>' % key if dots else "")
        + fig
        + "<p>%d switch parts and %.1f m of flex%s.%s%s</p>"
        % (lv["switches"], lv["flex_m"], more, " " + note if note else "", switch_note(lv))
    )


def lengths_text(
    plan: str, loop: list[TimedRow], run: list[TimedRow], notes: Mapping[str, str]
) -> list[tuple[str, str, str]]:
    laps = laps_note(loop)
    loop_plan = loop_fit_plan((r.name for r in loop), notes)
    loco, run_name, slow, fast = run_passes((r.name for r in run), notes)
    intro = (
        "<p>The lower level is drawn and signalled on the plan&rsquo;s lengths. JMRI holds a timed length for the blocks a loco was timed over and the plan length for the rest. "
        "The test loop was timed over %s with each block taken as its share of the loop, fitted to the turnout positions of plan %s. "
        "%s timed the %s run on two passes at different speeds (steps %s and %s). "
        "The loop blocks add up to %s in timed against %s in on plan %s.</p>"
        % (
            laps,
            loop_plan,
            loco,
            run_name,
            slow,
            fast,
            format(sum(r.timed_in for r in loop), ",.1f"),
            format(sum(r.plan_in for r in loop), ",.1f"),
            plan,
        )
    )
    loop_note = (
        '<p class="muted">Inches, in the order a loco runs the loop from %s. &plusmn; is the spread over the laps.</p>'
        % LOOP_START.removeprefix("OS ")
    )
    return [
        ("lengths", "Plan lengths and timed lengths", intro),
        ("test-loop", "Test loop", loop_note + length_table(loop, "Loop total")),
        ("switch-run", f"{run_name} run", length_table(run)),
    ]


def helix_rise(meta: Meta, joins: tuple[str, str], rows: list[HelixRow]) -> str:
    """Which switches the helix tracks between two levels join, and how far they rise."""
    low, top = (meta["levels"][k] for k in joins)
    higher = [r.top for r in rows if r.top_cm > top["height_cm"]]
    on = ""
    if higher and len(top["heights"]) == 2:
        on = " to the low line, and the track%s to %s climb%s on to the high line" % (
            ("s", switches(higher), "") if len(higher) > 1 else ("", switches(higher), "s")
        )
    return "The %s run%s from %s on the %s level up to %s on the %s level, a rise of %s%s. " % (
        "helix track" if len(rows) == 1 else count(len(rows), "helix track"),
        "s" if len(rows) == 1 else "",
        switches(r.foot for r in rows),
        title(joins[0]).lower(),
        switches(r.top for r in rows),
        title(joins[1]).lower(),
        height_text(top["height_cm"] - low["height_cm"]),
        on,
    )


def helix_table(joins: tuple[str, str], rows: list[HelixRow]) -> str:
    h = (
        '<div class="tw"><table><thead><tr><th>Helix track</th><th class="n">From %s</th><th class="n">To %s</th>'
        '<th class="n">Run, in</th><th class="n">Below %g cm, in</th><th class="n">Above, in</th></tr></thead><tbody>'
        % (title(joins[0]).lower(), title(joins[1]).lower(), rows[0].cut_cm)
    )
    for r in rows:
        h += (
            '<tr><td>%s</td><td class="n">Switch %s</td><td class="n">Switch %s</td><td class="n">%.1f</td>'
            '<td class="n">%.1f</td><td class="n">%.1f</td></tr>'
        ) % (r.shown, r.foot, r.top, r.run_in, r.below_in, r.above_in)
    return h + "</tbody></table></div>"


def helix_text(meta: Meta, helix: list[HelixRow]) -> str:
    if not helix:
        return ""
    groups = {joins: [r for r in helix if r.levels == joins] for joins in helix_pairs(meta)}
    cuts = sorted({r.cut_cm for r in helix})
    one = [title(k).lower() + " level" for k in helix[0].levels] if len(groups) == 1 else ["level below", "level above"]
    return (
        "<p>%sThe steepest piece of flex in any ramp is %.2f%%. The run is the plan&rsquo;s length from switch to switch, flex and straight track together; "
        "the schematic draws the %s&rsquo;s share, up to the %s cm cut%s, and the %s&rsquo;s share above it. "
        'More on the <a href="../helix/index.html">helix page</a>.</p>'
        % (
            "".join(helix_rise(meta, joins, rows) for joins, rows in groups.items()),
            meta["max_grade_pct"],
            one[0],
            _and(["%g" % z for z in cuts]),
            "" if len(cuts) == 1 else "s",
            one[1],
        )
        + "".join(helix_table(joins, rows) for joins, rows in groups.items())
    )


def sections(levels: Path, meta: Meta) -> Sections:
    """The article's parts from the drawings in `levels`, `meta` and the block tables."""
    blocks, measured = block_rows()
    helix = helix_rows(meta, blocks)
    text = {level: level_text(meta, level, fig) for level, fig in figures(levels, meta).items()}
    loop, run = timed_groups(blocks, measured)
    notes = {name: m.note for name, m in measured.items()}
    return Sections(intro_text(meta), text, helix_text(meta, helix), lengths_text(meta["plan"], loop, run, notes))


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


def parts(t: Sections) -> list[tuple[str, str, str]]:
    """(anchor, heading, text) of each numbered section."""
    out = [(NAMED[k].anchor if k in NAMED else k, title(k) + " level", text) for k, text in t.levels.items()]
    return out + ([("helix", "Helix", t.helix)] if t.helix else [])


# The flat scenery drawing (owner, 2026-12-31): made in the design package, not from the plan by script, and on the site copy only.
SCENERY = (
    "scenery",
    "Scenery",
    "<p>Buildings, roads, trees and bridges planned for the main level. The labels on this drawing, such as 01-6R, are design labels, "
    "not the railroad&rsquo;s switch numbers.</p>"
    '<p class="scenery"><a href="../benchwork/main-level-scenery.png"><img width="1856" height="2800" data-webp-widths="640,1100,1856" '
    'data-sizes="(max-width: 60rem) calc(100vw - 2.5rem), 56rem" src="../assets/build/main-level-scenery.jpg" '
    'alt="Main level scenery plan: the industries around the walls, Shenango Coke Works and North Yard on the center peninsula, and Aristech Chemical and Main Street on the south one." '
    'loading="lazy" decoding="async"></a></p>'
    '<p><a href="../benchwork/main-level-scenery.png">Open the full-size drawing</a> or <a href="../benchwork/index.html#full/scenery">see the scenery in 3D</a>. '
    "Building and tree heights in the 3D view are provisional.</p>",
)


def body(sections: list[tuple[str, str, str]], intro: str) -> str:
    return intro + "".join(
        '<section id="%s"><h2><span class="num">%02d</span>%s</h2>%s</section>' % (anchor, n, heading, text)
        for n, (anchor, heading, text) in enumerate(sections, 1)
    )


SITE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Track plan — HART</title>
  <meta name="description" content="Track plan@S@ of the @LEVELS@ level@S@ drawn to scale from plan @PLAN@, with @HELIX@the plan and timed block lengths.">
  <link rel="stylesheet" href="../css/ops.css">
  <script src="../js/theme.js"></script>
  <link rel="stylesheet" href="../css/theme.css">
  <link rel="stylesheet" href="../css/article-history.css">
  <link rel="stylesheet" href="../css/build-plans.css">
</head>
<body>
  <header class="site-header" data-ops-header data-section-nav="build"></header>
  <main id="content" class="full-bleed build-plan track-plan" tabindex="-1">
    <div class="article-head">
      <div class="headline">
        <nav aria-label="Breadcrumb"><p class="byline"><a href="index.html">The Build · November 2026</a></p></nav>
        <h1>Track plan</h1>
        <p>@CAPITAL_LEVELS@ level drawn to scale from plan @PLAN@, with @HELIX@the plan and timed block lengths.</p>
      </div>
    </div>
    <div class="reader">
      <nav class="guide" id="page-jump" aria-label="On this page">
        <div class="guide-title">On this page</div>
        <button hidden type="button" class="contents" aria-controls="sections" aria-expanded="false">
          <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="M2 5h16M2 10h16M2 15h16"/></svg> Contents
        </button>
        <div id="sections">
@LINKS@
        </div>
        <a class="return" href="#content">Back to top ↑</a>
      </nav>
      <article class="story" aria-label="Track plan">
@BODY@
      </article>
    </div>
  </main>
  <footer class="site-footer" data-ops-footer></footer>
  <script src="../js/nav.js"></script>
  <script src="../js/article-history.js"></script>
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


def site_table(text: str, label: str) -> str:
    return text.replace(
        '<div class="tw">', f'<div class="table-scroll wide" role="region" aria-label="{label}" tabindex="0">'
    )


def site_section(part: tuple[str, str, str], n: int) -> str:
    anchor, label, text = part
    text = site_table(text, label).replace(
        '<div class="plan">', f'<div class="sheet" role="region" aria-label="{label}" tabindex="0">'
    )
    return (
        f'        <section id="{anchor}" tabindex="-1"><h2><span class="num">{n:02d}</span>{label}</h2>{text}</section>'
    )


def site_page(t: Sections) -> str:
    shown = parts(t)
    drawings = shown[: len(t.levels)]
    more = [*shown[len(t.levels) :], SCENERY]
    links = [
        *((anchor, label, "") for anchor, label, _ in drawings),
        ("comparison", "Level comparison", "sub"),
        *((anchor, label, "sub") for anchor, label, _ in t.lengths),
        *((anchor, label, "") for anchor, label, _ in more),
    ]
    jumps = "\n".join(
        f'          <a href="#{anchor}" class="sub">{label}</a>'
        if style
        else f'          <a href="#{anchor}">{label}</a>'
        for anchor, label, style in links
    )
    anchor, label, intro = t.lengths[0]
    counts = site_table(t.intro, "Level comparison")
    body = [
        '        <div class="levels">',
        *(site_section(part, n) for n, part in enumerate(drawings, 1)),
        "        </div>",
        f'        <section id="comparison" tabindex="-1" aria-label="Level comparison">{counts}</section>',
        f'        <section id="{anchor}" tabindex="-1"><h2>{label}</h2>{intro}',
        *(
            f'          <h3 id="{anchor}" tabindex="-1">{label}</h3>{site_table(text, label)}'
            for anchor, label, text in t.lengths[1:]
        ),
        "        </section>",
        *(site_section(part, n) for n, part in enumerate(more, len(drawings) + 1)),
    ]
    return SITE.replace("@LINKS@", jumps).replace("@BODY@", "\n".join(body))


def render(levels: Path) -> tuple[str, str]:
    """(site html, artifact html without a panel picture) for the drawings in `levels`."""
    meta = read_meta(levels)
    plan = meta["plan"]
    if not isinstance(plan, str) or not PLAN_VERSION.fullmatch(plan):
        raise LevelsPageError(f"the plan version is a number like 5.6I, not {plan!r}")
    t = sections(levels, meta)
    names = level_words(meta)
    art_parts = parts(t)
    anchor, heading, text = art_parts[0]
    timed = "".join(f"<h3>{label}</h3>{content}" for _, label, content in t.lengths)
    art_parts[0] = (anchor, heading, text + timed)
    site, art = site_page(t), ART % (CSS, body(art_parts, t.intro))
    fills = {
        "@PLAN@": plan,
        "@LEVELS@": names,
        "@CAPITAL_LEVELS@": names.capitalize(),
        "@S@": plural(meta),
        "@HELIX@": "the helix and " if t.helix else "",
    }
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
        return f"{site} differs from what levels_page.py builds; run jmri/build/site/site_package.py --tracked --only build/track-plan.html"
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
            "levels_page: nothing written; the site copy is jmri/build/site/site_package.py --tracked --only build/track-plan.html"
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
