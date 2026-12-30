"""The tables file page, filled from the facts about the JMRI tables file (tables_facts.py).

behind/tables-file.html marks every number, name and excerpt that describes
tables.xml with a region:

    <!--tf:lines-->28,752<!--/tf-->

fill() replaces each region's contents with the value worked out from the file,
so the page cannot drift from it. build_tables_browser.py writes the page with
the browser data and checks both in factory/check.sh; prepare_site.py
fills the built copy on every site build.

A region the code does not know, or a known region missing from the page,
stops the build with a message (so does a fact the file no longer has, see
tables_facts.py). Fix the page text; never type a number into a region by
hand.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from tables_facts import Block, Facts as Values, LogixNG, PageError
import tables_sections


class Facts(Values, tables_sections.Layout):
    pass


REGION = re.compile(r"<!--tf:([a-z0-9-]+)-->(.*?)<!--/tf-->", re.S)

GROUP_HEADS = {"start": "At the start", "objects": "Objects", "panels": "Panels", "end": "At the end"}
# The parked features (hartlib.layout.parked.PARKED): their sections and panels are not in the file; the page lists them in
# their place with this note, and says so under the title.
PARKED_NOTE = (
    "Parked since the helix-join release (November 2026): not in the active panel; data kept in "
    "jmri/layouts/hart/parked/."
)
BAR_X, BAR_W = 8, 344  # the drawn-to-scale bar in the page's 360-wide figure
WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def word(n: int) -> str:
    return WORDS[n] if 0 <= n < len(WORDS) else f"{n:,}"


def count(n: int, one: str, many: str) -> str:
    """ "one detector", "seven detectors"."""
    return f"{word(n)} {one if n == 1 else many}"


def pct(share: float) -> str:
    return "under 1%" if share < 0.005 else f"{round(share * 100)}%"


def and_list(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _xml(lines: list[str]) -> str:
    return html.escape("\n".join(lines), quote=False)


def bar(obj: float, pan: float) -> str:
    """The drawn-to-scale Objects / Panels / rest bar."""
    x, rects, texts, done = BAR_X, [], [], 0.0
    for cls, label, share, tcls in (("own", "Objects", obj, "t-b t-w"), ("acc", "Panels", pan, "t-b t-d")):
        # Round the running edge, not each width, and leave 1px for the rest, so nothing runs past the bar.
        w = min(round(BAR_W * (done + share)), BAR_W - 1) - min(round(BAR_W * done), BAR_W - 1)
        done += share
        rects.append(f'<rect class="{cls}" x="{x}" y="14" width="{w}" height="34" rx="3"/>')
        texts.append(f'<text class="{tcls}" x="{x + w // 2}" y="36" text-anchor="middle">{label}</text>')
        x += w
    rects.append(
        f'<rect class="own" x="{x}" y="14" width="{max(1, BAR_X + BAR_W - x)}" height="34" rx="3" '
        'style="fill:var(--muted);stroke:var(--muted)"/>'
    )
    return "\n          ".join(rects + texts)


def _e(s: object) -> str:
    return html.escape(str(s), quote=False)


def _section_rows(f: Facts) -> str:
    """The sections table's rows, a heading row before each group."""
    body, group = [], None
    for r in f["rows"]:
        if r["group"] != group:
            group = r["group"]
            body.append(f'<tr><td colspan="3"><strong>{GROUP_HEADS[group]}</strong></td></tr>')
        note = (
            r["note"]
            if r["note"] is not None
            else f"{count(f['logix'], 'older-style logic item', 'older-style logic items').capitalize()}."
        )
        share = "parked" if r.get("parked") else pct(r["share"])
        body.append(f'<tr><td>{_e(r["label"])}</td><td>{note}</td><td class="num">{share}</td></tr>')
    return "\n            ".join(body)


def _shared_sentence(f: Facts) -> str:
    """How many detectors several layout blocks share, with the named examples."""
    n = f["sharedCount"]
    if n == 0:
        return "No detector is shared."
    ex = [f'"{_e(d)}" serves {_e(and_list(u))}' for d, u in f["sharedExamples"]]
    return f"{count(n, 'detector', 'detectors').capitalize()} {'is' if n == 1 else 'are'} shared." + (
        f" {', and '.join(ex)}." if ex else ""
    )


def _block_xml(blk: Block) -> str:
    return _xml(
        [
            "<block>",
            f"  <userName>{blk['name']}</userName>",
            f"  <occupancysensor>{blk['sensor']}</occupancysensor>",
            "</block>",
        ]
    )


def _sml_xml(s: dict[str, str]) -> str:
    sx = [f'<signalmastlogic source="{s["src"]}">', f'  <destinationMast destination="{s["dst"]}">']
    sx += [
        f"    <{k}>{s[k]}</{k}>"
        for k in ("enabled", "useLayoutEditor", "useLayoutEditorTurnouts", "useLayoutEditorBlocks", "associatedSection")
    ]
    sx += ["  </destinationMast>", "</signalmastlogic>"]
    return _xml(sx)


def _turnout_xml(turnout: tuple[str, str, str]) -> str:
    name, s1, s2 = turnout
    return _xml(
        [
            '<turnout feedback="TWOSENSOR"',
            f'         sensor1="{s1}"',
            f'         sensor2="{s2}">',
            f"  <userName>{name}</userName>",
            "</turnout>",
        ]
    )


def _thrown(switches: list[str]) -> str:
    if len(switches) > 1:
        return "Switches " + and_list(switches)
    return f"Switch {switches[0]}" if switches else "none"


def _logixng_rows(ng: LogixNG) -> str:
    rows = []
    for name, action, target in ng["rows"]:
        if action == "window":
            said = f"Window Management: {_e(f'hides the {target} window')}"
        else:
            said = f"Run Script: runs <code>{_e(target)}</code>"
        rows.append(f"<tr><td>{_e(name)}</td><td>{said}</td></tr>")
    return "\n            ".join(rows)


def _size_regions(f: Facts) -> dict[str, str]:
    obj, pan = f["share"].get("objects", 0), f["share"].get("panels", 0)
    return {
        "version": _e(f["version"]),
        "size": f"{f['bytes'] / 1e6:.1f} MB",
        "lines": f"{f['lines']:,}",
        "top": str(f["top"]),
        "objects": f"{max(1, round(obj * 100))}%",  # prose says "about N%", so never "under 1%"
        "panels": f"{max(1, round(pan * 100))}%",
        "panel-count": count(f["panels"], "panel", "panels"),
        "bar": bar(obj, pan),
        "largest": _e(f["largest"][0]),
        "largest-share": pct(f["largest"][1]),
        "sections": _section_rows(f),
        "parked": parked_note(f["parked"]),
    }


def _example_regions(f: Facts) -> dict[str, str]:
    e = _e
    blk, s = f["block"], f["sml"]
    sys_name, user, comment = f["sensor"]
    return {
        "sensor-pair": _xml([f"systemName  {sys_name}", f"userName    {user}"]),
        "sensor-user": e(user),
        "sensor-comment": e(comment),
        "layout-blocks": str(f["layoutBlocks"]),
        "detectors": str(f["detectors"]),
        "shared": _shared_sentence(f),
        "block-name": e(blk["name"]),
        "block-sensor": e(blk["sensor"]),
        "block-xml": _block_xml(blk),
        "block-sentence": (
            f"from {e(blk['name'])} you can go to {e(blk['closed'])} when {e(blk['turnout'])} is closed, "
            f"and to {e(blk['thrown'])} when it is thrown"
        ),
        "sml-xml": _sml_xml(s),
        "sml-section": e(s["associatedSection"]),
        "sml-parked": (
            " Sections, transits and Entry/Exit are parked since the helix-join release (November 2026); "
            "the masts and pairs stay live."
            if {"dispatcher", "nx"} <= set(f["parked"])
            else ""
        ),
        "turnout-xml": _turnout_xml(f["turnout"]),
    }


def _logixng_regions(f: Facts) -> dict[str, str]:
    e = _e
    return {
        "ctc-columns": str(f["ctcColumns"]),
        "logixng-name": e(f["logixng"]["name"]),
        "logixng-count": count(len(f["logixng"]["rows"]), "ConditionalNG", "ConditionalNGs"),
        "logixng-rows": _logixng_rows(f["logixng"]),
        "clear-name": e(f["clear"]["name"]),
        "clear-count": str(f["clear"]["count"]),
        "clear-turnouts": str(f["clear"]["turnouts"]),
        "clear-thrown": e(_thrown(f["clear"]["thrown"])),
    }


def regions(f: Facts) -> dict[str, str]:
    """Each region's HTML."""
    return {**_size_regions(f), **_example_regions(f), **_logixng_regions(f)}


def parked_note(features: list[str]) -> str:
    """The note under the page's title while features are parked (none when nothing is)."""
    if not features:
        return ""
    names = {
        "nx": "the Entry/Exit pairs",
        "dispatcher": "the Dispatcher System with its sections and transits",
        "uss": "the USS CTC (Centralized Traffic Control) machine with its CTC data",
    }
    return (
        f"<strong>Parked.</strong> Since the helix-join release (November 2026) "
        f"{and_list([names[x] for x in ('nx', 'dispatcher', 'uss') if x in features])} are not in the active "
        f"file; their data is kept in <code>jmri/layouts/hart/parked/</code>. The table below lists them in their "
        f"place."
    )


def fill(page: str, f: Values) -> str:
    """The page with every region replaced; stops on an unknown or missing region."""
    values = regions({**f, **tables_sections.layout(f)})
    seen = set()

    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in values:
            raise PageError(f"tables-file.html has a region tf:{key} that {Path(__file__).name} does not fill")
        seen.add(key)
        return f"<!--tf:{key}-->{values[key]}<!--/tf-->"

    out = REGION.sub(sub, page)
    missing = sorted(set(values) - seen)
    if missing:
        raise PageError(f"tables-file.html is missing regions: {', '.join('tf:' + k for k in missing)}")
    return out
