#!/usr/bin/env hart-python
"""Build the text of the layout documentation page, behind/layout-docs.html on the site, from its template and the
layout's values; www/astro lays the page out.

The text is not committed (ADR-036): the site build makes it from the values the site package holds
(jmri/build/site/layout_docs_facts.py), and `make site-data` writes one into www/.

The page began as the Model Railroad Engineer SOQ (docs/ap/electrical) without the NMRA form, the
checklist, the requirement framing and the wiring-record appendix. It reads nothing from the SOQ, which was
submitted and is frozen; the page is a live document that follows the layout's data. Its text is
layout_docs_template.html, and its drawings and photos are files under www/assets/behind/layout-docs/, edited in
place. This script fills in the list of detected sections (with the labels of layout_docs_labels.csv, by permanent
number), the track names the template gives by block ID ({{name:<id>}}), the switch names and DCC addresses it gives
by turnout ID ({{turnout:switch:3}}, {{turnouts:switch:9,switch:11}}, {{dcc:switch:3}}), the station names it gives by
a switch of the station ({{station:switch:5}}) and the figures its text states (section count, RS-1, siding and yard
lengths, the siding's 50 ft cars at the plan's scale, the crossovers), and checks that drawing D2 states the same
count, plans P3 and P4 the same lengths, the plans' switch labels the live switch numbers and the drawings' station
labels (data-station) the live names.

    python3 www/scripts/build_layout_docs.py --check   # exit 1 if it does not build; write nothing
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

root.use("jmri/build/site")
import page_values  # noqa: E402
from layout_docs_facts import PageError, Section, Switch, Values  # noqa: E402


class LayoutDocsError(PageError):
    """The page's sources disagree with each other or with the template; the message names the file and the fix."""


ROOT = root.REPO_ROOT
PORTAL = ROOT / "www"
TEMPLATE = PORTAL / "scripts/layout_docs_template.html"
PAGE_REL = "behind/layout-docs.html"
DRAWINGS = PORTAL / "assets/behind/layout-docs/drawings"
D2 = DRAWINGS / "D2-propulsion-sections.svg"
P3 = DRAWINGS / "P3-passing-siding.svg"
P4 = DRAWINGS / "P4-yard.svg"
# SOQ wording that must not come back into the page's drawings (they began as SOQ copies).
SOQ_WORDS = (
    "Section 3.",
    "Section 4.",
    "Section 5.",
    "Appendix",
    "SOQ",
    "my own",
    "by me",
    "witness",
    "evaluator",
    "Requirement",
    "claim",
)
# The page's labels for the layout's sections, by the block's permanent number (a renamed or renumbered section keeps
# its label); layout_docs_labels.columns.csv describes the file. A new section needs its row there.
LABELS_CSV = PORTAL / "scripts/layout_docs_labels.csv"
LABEL_COLUMNS = ["id", "label"]


# The sections whose lengths the page's text states (facts), by permanent number
YARD = ("N0104", "N0100", "N0101", "N0102", "N0103")  # Y1 to Y5
RS1, SIDING = "N0099", "N0105"
PLANS = sorted(DRAWINGS.glob("P*.svg"))  # the plans, each labelled with every lower level switch number
# A switch label on the plans: "Sw <n>" on P0; on P1 to P5 a number in the labels' bold grey, which no other number has
P0_LABEL = re.compile(r"Sw (\d+)")
LABEL_FILL = "#5f6e7a"
LABEL_STYLE = ('font-weight="bold"', f'fill="{LABEL_FILL}"')
# A station's name in a drawing is a <text data-station="switch:<n>"> label (its text may sit in <tspan>s), which must
# hold the station that {{station:switch:<n>}} gives; an untagged element
# whose whole text is a station's name, in any case, stops the build. A name inside a longer label is not a station's.
SVG_TEXT = re.compile(r"<(text|tspan|title|desc)\b([^>]*)>(.*?)</\1>", re.S)
TSPAN = re.compile(r"<tspan\b[^>]*>(.*?)</tspan>", re.S)  # a line of a <text>, checked on its own too
DATA_STATION = re.compile(r'\bdata-station="([^"]*)"')
# The siding's "about n 50 ft cars". A 50 ft car is 50 scale ft over the body, about 6.9 in at
# 1:87.1; with 5 scale ft added for the couplers and the gap between cars (about 55 ft coupler face to coupler face),
# each car takes about 7.6 in of track. The scale is the plan's (plan_overrides.json, lower level scale_ratio).
CAR_FT, COUPLER_FT = 50, 5
NAME = re.compile(r"\{\{name:([^}]+)\}\}")  # {{name:<block id>}}: the store's name of a lower level block, "S-1"
OS = re.compile(r"os:(\d+)(:.+)?")  # an OS block's ID: its switch number, and a leg on a crossover half
# {{turnout:<id>}} a turnout's name ("Switch 3"), {{turnouts:<id>,<id>}} several ("Switches 9 and 11"), {{dcc:<id>}} its
# DCC address, {{station:<switch id>}} the station at that switch; each ID a lower level turnout's (switch:<n>)
SWITCHES = re.compile(r"\{\{(turnouts?|dcc|station):([^}]+)\}\}")
# What plans P3 and P4 (hand-edited files) must say: the page's figures.
PLAN_TEXT = {
    P3: "Passing siding, {SIDING_IN} in long (about {SIDING_CARS} cars of 50 ft)",
    P4: "Yard tracks Y1 to Y5, {YARD_IN} in long",
}


def car_inches(scale_ratio: float) -> float:
    """The track one 50 ft car takes, coupler allowance included, in inches at the plan's scale."""
    return (CAR_FT + COUPLER_FT) * 12 / scale_ratio


def turnout(values: Values, did: str) -> Switch:
    """The lower level turnout `did` (switch:<n>)."""
    if did not in values["switches"]:
        raise LayoutDocsError(
            f"build_layout_docs: {did} is no lower level turnout of the device master (a switch "
            "renumbered in the plan changes its ID; fix the template or build_layout_docs.py)"
        )
    return values["switches"][did]


def switch_number(values: Values, did: str) -> str:
    """The number in the name of the turnout `did` ("3" for "Switch 3")."""
    row = turnout(values, did)
    if not row["number"]:
        raise LayoutDocsError(
            f"build_layout_docs: turnout {did} is named {row['name']!r}, not Switch <n>; the page and its plans "
            "number the switches"
        )
    return row["number"]


def station_at(values: Values, did: str) -> str:
    """The station at the turnout `did`."""
    if not turnout(values, did)["station"]:
        raise LayoutDocsError(
            f"build_layout_docs: stations.csv gives the switch of {did} no one station on the lower level; the page "
            "names one"
        )
    return turnout(values, did)["station"]


def switches_text(numbers: list[str]) -> str:
    """ "Switch 7", or "Switches 7, 23 and 35"."""
    if len(numbers) == 1:
        return f"Switch {numbers[0]}"
    return f"Switches {', '.join(numbers[:-1])} and {numbers[-1]}"


def read_labels(path: Path = LABELS_CSV) -> dict[str, str]:
    """{permanent number: the page's label} of layout_docs_labels.csv, in file order. LayoutDocsError on a missing
    file, a header other than id,label, an empty cell or a number given twice."""
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
    except OSError as exc:
        raise LayoutDocsError(f"build_layout_docs: cannot read the section labels {path} ({exc})") from exc
    if not rows or rows[0] != LABEL_COLUMNS:
        raise LayoutDocsError(f"build_layout_docs: {path.name} must start with the header {','.join(LABEL_COLUMNS)}")
    out: dict[str, str] = {}
    for line, row in enumerate(rows[1:], 2):
        if len(row) != len(LABEL_COLUMNS) or not all(cell.strip() for cell in row):
            raise LayoutDocsError(f"build_layout_docs: {path.name} line {line}: give a permanent number and a label")
        number, text = row
        if number in out:
            raise LayoutDocsError(f"build_layout_docs: {path.name} line {line}: {number} has a label already")
        out[number] = text
    return out


def check_labels(labels: dict[str, str], rows: list[Section]) -> None:
    """Every labelled number is a detected section's: a label for a block the plan no longer has would hide a
    renumbered switch."""
    numbers = {s["number"] for s in rows}
    unknown = [n for n in labels if n not in numbers]
    if unknown:
        raise LayoutDocsError(
            f"build_layout_docs: {LABELS_CSV.name} labels {', '.join(unknown)}, no detected "
            "section; fix the number or drop the row"
        )


def label(section: Section, values: Values, labels: dict[str, str]) -> str:
    """The page's description of a detected section, by its permanent number (`labels`, read_labels); an OS block's by its
    turnout's number."""
    if section["number"] in labels:
        return labels[section["number"]]
    m = OS.fullmatch(section["id"])
    if m:
        number = switch_number(values, f"switch:{m.group(1)}")
        half = re.search(r"([ab])$", section["name"]) if m.group(2) else None
        return f"Turnout {number}{' (crossover half ' + half.group(1) + ')' if half else ''}"
    raise LayoutDocsError(
        f"build_layout_docs: no label for section {section['number'] or section['id']} ({section['name']}); add it to {LABELS_CSV.name}"
    )


def sections_table(values: Values, labels: dict[str, str]) -> str:
    body = "".join(
        f'<tr><td class="num">{i}</td><td>{html.escape(label(s, values, labels))}</td>'
        f"<td>{html.escape(s['name'])}</td><td>C{s['node']} · {s['ch']}</td>"
        f'<td class="num">{"≈ " if s["estimate"] else ""}{s["inches"]:.0f}</td></tr>'
        for i, s in enumerate(values["sections"], 1)
    )
    return (
        '<div class="table-scroll long-reference" id="list-sections" role="region" tabindex="0"'
        ' aria-label="Section list">\n'
        '            <table class="data-table" id="tab-sections" tabindex="-1" aria-label="Section list">\n'
        '              <thead><tr><th scope="col">No.</th><th scope="col">Section</th><th scope="col">Layout name</th>'
        '<th scope="col">Node · ch</th><th scope="col">Length, in</th></tr></thead>\n'
        f"              <tbody>{body}</tbody>\n            </table>\n          </div>"
    )


def facts(values: Values) -> dict[str, str]:
    """The figures the page's text states, from the section list and rounded as it shows them. A length from plan
    estimates (marked ≈ in the list) is said as "about". The crossovers are named by their turnouts' numbers."""
    rows = values["sections"]
    inches = {s["number"]: float(f"{s['inches']:.0f}") for s in rows}
    estimate = {s["number"]: s["estimate"] for s in rows}
    named = {"RS1": [RS1], "SIDING": [SIDING], "YARD": list(YARD)}
    missing = [f"{entry} {bid}" for entry, ids in named.items() for bid in ids if bid not in inches]
    if missing:
        raise LayoutDocsError(
            f"build_layout_docs: no detected section for {', '.join(missing)}; the page states its "
            "length (fix the entry in build_layout_docs.py)"
        )

    def about(ids) -> str:
        return "about " if any(estimate[bid] for bid in ids) else ""

    yard = sorted(inches[bid] for bid in YARD)
    xings = sorted(
        {switch_number(values, f"switch:{m.group(1)}") for s in rows if (m := OS.fullmatch(s["id"])) and m.group(2)},
        key=int,
    )
    if not xings:
        raise LayoutDocsError("build_layout_docs: no crossover half in the section list; the page names the crossovers")
    listed = switches_text(xings)
    return {
        "SECTION_COUNT": str(len(rows)),
        "RS1_IN": f"{about([RS1])}{inches[RS1]:.0f}",
        "SIDING_IN": f"{about([SIDING])}{inches[SIDING]:.0f}",
        "SIDING_CARS": str(round(inches[SIDING] / car_inches(values["scale_ratio"]))),
        "YARD_IN": f"{about(YARD)}{yard[0]:.0f} to {yard[-1]:.0f}",
        "CROSSOVERS": f"{'crossovers' if len(xings) > 1 else 'a crossover'} at {listed}",
    }


def fill_names(text: str, values: Values) -> str:
    """Each {{name:<block id>}} in `text` replaced by the store's name of that lower level block."""

    def one(m: re.Match) -> str:
        if m.group(1) not in values["names"]:
            raise LayoutDocsError(
                f"build_layout_docs: the template names {m.group(1)}, no lower level device of the device master"
            )
        return html.escape(values["names"][m.group(1)])

    return NAME.sub(one, text)


def fill_switches(text: str, values: Values) -> str:
    """Each {{turnout:...}}, {{turnouts:...}}, {{dcc:...}} and {{station:...}} in `text` replaced."""

    def one(m: re.Match) -> str:
        kind, arg = m.groups()
        if kind == "turnouts":
            return html.escape(switches_text([switch_number(values, d.strip()) for d in arg.split(",")]))
        if kind == "station":
            return html.escape(station_at(values, arg))
        row = turnout(values, arg)
        if kind == "turnout":
            return html.escape(row["name"])
        if not row["dcc"]:
            raise LayoutDocsError(f"build_layout_docs: turnout {arg} has no DCC address in the device master")
        return html.escape(row["dcc"])

    return SWITCHES.sub(one, text)


def check_d2(count: int) -> None:
    """Drawing D2 says how many sections are wired its way; it must match the section list."""
    if not D2.is_file():
        raise LayoutDocsError(f"build_layout_docs: {D2.relative_to(ROOT)} is missing; the section count check reads it")
    said = re.search(r"All (\d+) detected sections", D2.read_text())
    if not said or int(said.group(1)) != count:
        raise LayoutDocsError(
            f"build_layout_docs: {D2.relative_to(ROOT)} says {said.group(1) if said else 'no'} detected "
            f"sections, block_lengths.csv has {count}; edit the drawing"
        )


def check_plans(fact: dict[str, str]) -> None:
    """Plans P3 and P4 state the siding's and the yard's lengths; they must be the page's."""
    for svg, text in PLAN_TEXT.items():
        want = text.format(**fact)
        if want not in svg.read_text():
            raise LayoutDocsError(
                f"build_layout_docs: {svg.relative_to(ROOT)} must say {want!r}, as the section list "
                "does; edit the drawing"
            )


def drawn_switches(svg: str) -> list[str]:
    """The switch numbers a plan's switch labels print, in number order."""
    out = set()
    for attrs, body in re.findall(r"<text\b([^>]*)>([^<]*)<", svg):
        body = body.strip()
        if m := P0_LABEL.fullmatch(body):
            out.add(m.group(1))
        elif body.isdigit() and all(a in attrs for a in LABEL_STYLE):
            out.add(body)
    return sorted(out, key=int)


def check_switch_labels(values: Values, plans=PLANS) -> None:
    """The plans (hand-edited files) label every lower level switch by its number ("Sw 3" on P0, "3" on the others);
    they must label the live turnouts' numbers, so a switch renumbered or renamed stops here until they are edited."""
    live = sorted({switch_number(values, did) for did in values["switches"]}, key=int)
    for svg in plans:
        drawn = drawn_switches(Path(svg).read_text())
        if drawn != live:
            raise LayoutDocsError(
                f"build_layout_docs: {Path(svg).name} labels switches {', '.join(drawn)}, the "
                f"device master has {', '.join(live)}; edit the drawing"
            )


def svg_texts(svg: str) -> list[tuple[str, str]]:
    """(attributes, plain text) of each <text>, <tspan>, <title> and <desc> in `svg`, inner tags stripped."""
    return [(attrs, html.unescape(re.sub(r"<[^>]*>", "", inner)).strip()) for _, attrs, inner in SVG_TEXT.findall(svg)]


def check_station_labels(values: Values, drawings=None) -> None:
    """The drawings (hand-edited files) name a station only in a data-station label, and each such label holds the
    name stations.csv gives the station at that switch; so a station renamed there stops here until they are edited."""
    names = {name.casefold() for name in values["stations"]}
    for svg in sorted(DRAWINGS.glob("*.svg")) if drawings is None else drawings:
        text = Path(svg).read_text()
        tagged = [(m.group(1), body) for attrs, body in svg_texts(text) if (m := DATA_STATION.search(attrs))]
        for did, body in tagged:
            want = station_at(values, did)
            if body != want:
                raise LayoutDocsError(
                    f"build_layout_docs: {Path(svg).name} labels the station at {did} {body!r}, "
                    f"stations.csv has {want!r}; edit the drawing"
                )
        untagged = SVG_TEXT.sub(lambda m: "" if DATA_STATION.search(m.group(2)) else m.group(0), text)
        tspans = [html.unescape(re.sub(r"<[^>]*>", "", t)).strip() for t in TSPAN.findall(untagged)]
        for body in [b for _, b in svg_texts(untagged)] + tspans:
            if body.casefold() in names:
                raise LayoutDocsError(
                    f"build_layout_docs: {Path(svg).name} names {body} outside a data-station label; "
                    'label it <text data-station="switch:<n>"> so the build checks it against '
                    "stations.csv"
                )


def check_drawings() -> None:
    """No SOQ wording in the visible text of the page's drawings."""
    for svg in sorted(DRAWINGS.glob("*.svg")):
        text = " ".join(re.findall(r"<(?:text|tspan|title|desc)\b[^>]*>([^<]*)", svg.read_text()))
        for word in SOQ_WORDS:
            if word in text:
                raise LayoutDocsError(
                    f"build_layout_docs: {svg.relative_to(ROOT)} says {word!r}, SOQ wording; edit the drawing"
                )


def page_text(values: Values, plans=None, drawings=None, labels: Path = LABELS_CSV) -> str:
    """The page. `plans` are copies of the plans, `drawings` copies of all the drawings and `labels` a copy of
    layout_docs_labels.csv; None the repo's."""
    named = read_labels(labels)
    check_labels(named, values["sections"])
    fact = facts(values)
    page = fill_switches(fill_names(TEMPLATE.read_text(encoding="utf-8"), values), values)
    page = page.replace("{{SECTIONS_TABLE}}", sections_table(values, named))
    for key, value in fact.items():
        page = page.replace("{{" + key + "}}", value)
    if "{{" in page:
        raise LayoutDocsError("build_layout_docs: a placeholder is left in the page")
    check_d2(len(values["sections"]))
    check_plans(fact)
    check_switch_labels(values, PLANS if plans is None else plans)
    check_station_labels(values, drawings)
    check_drawings()
    return page


def view(package: Path | None = None) -> str:
    """The page's data, as JSON, from the values the site package holds, or worked out now with no package."""
    text = page_text(page_values.get("layout-docs", LayoutDocsError, package))
    return json.dumps({"reader": text}, ensure_ascii=False) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="what it does in any case: build the page, write nothing")
    ap.parse_args()
    try:
        view()
    except PageError as exc:
        raise SystemExit(str(exc)) from exc
    print(f"build_layout_docs: {PAGE_REL} builds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
