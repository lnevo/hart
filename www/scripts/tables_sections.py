"""How behind/tables-file.html groups and describes the sections of tables.xml; the sizes come from
jmri/build/site/tables_facts.py."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from tables_facts import Facts, PageError, Parked

# Top-level sections in groups. Consecutive sections of one group share a row on the page.
# A section not listed here stops the build: describe it before it reaches the page.
GROUPS = {
    "jmriversion": ("start", "JMRI version", "The version of JMRI that stored the file."),
    "sensors": (
        "objects",
        "Sensors",
        "Inputs: occupancy and switch feedback from the layout, plus internal flags and helpers.",
    ),
    "turnouts": (
        "objects",
        "Turnouts",
        "The switches, their DCC twins, and internal turnouts for the main level.",
    ),
    "memories": (
        "objects",
        "Memories",
        "Small stored values, such as the fast-clock time and the mimic page's requests.",
    ),
    "signalheads": ("objects", "Signal heads", "Virtual heads that carry each lamp's color."),
    "signalmasts": ("objects", "Signal masts", "The signals, real and virtual, all stock Basic."),
    "blocks": ("objects", "Blocks", "Stretches of track, each with an occupancy sensor and paths to its neighbours."),
    "layoutblocks": ("objects", "Layout blocks", "The Layout Editor's view of each block."),
    "sections": ("objects", "Sections", "Dispatcher track pieces, mostly made from pairs of masts."),
    "transits": ("objects", "Transits", "Whole moves that the Dispatcher builds from sections."),
    "routes": (
        "objects",
        "Routes",
        "Sets of switches thrown together. None since the yard-ladder buttons were retired.",
    ),
    "signalmastlogics": ("objects", "Signal Mast Logic", "The rules that set a mast from the track ahead."),
    "logixs": ("objects", "Logix", None),  # filled with the count
    "conditionals": ("objects", "Conditionals", "The conditions and actions inside those Logix."),
    "timebase": ("objects", "Fast clock", "The settings of JMRI's fast clock."),
    "LogixNGs": (
        "objects",
        "LogixNG",
        'Newer logic that <a href="#logixng">hides windows and clears the main level block sensors at startup</a>: the LogixNGs, their ConditionalNGs and their actions.',
    ),
    "LogixNGConditionalNGs": ("objects", "LogixNG", None),
    "LogixNGDigitalActions": ("objects", "LogixNG", None),
    "ctcdata": ("objects", "CTC data", "The USS CTC machine's code buttons and settings."),
    "entryexitpairs": ("objects", "Entry/Exit", "Pairs that line a route from a click on the panel."),
    "paneleditor": ("panels", None, None),
    "LayoutEditor": ("panels", None, None),
    "filehistory": ("end", "File history", "A short record of loads and stores."),
}
# What the page calls a band where its title is not the public name.
BAND_WORDS = {"Lower level": "The lower level", "Main level": "The main level", "Coke Works": "The coke works"}


def _panels(band_panels: dict[str, str]) -> dict[str, str]:
    """What each panel is. A panel not listed here stops the build."""
    return {
        "USS CTC": "The lever machine, a Panel Editor screen.",
        "HART Railroad": "The track diagram, a Layout Editor panel.",
        **{
            name: f"{BAND_WORDS.get(title, title)} alone, a copy of the track diagram; hidden when the file loads."
            for name, title in band_panels.items()
        },
        "Dispatcher System": "A Layout Editor panel drawn by the Dispatcher System package.",
    }


class Row(TypedDict):
    group: str
    label: str
    note: str | None  # None: the Logix row, whose note is the count
    share: float
    parked: bool


class Layout(TypedDict):
    top: int
    rows: list[Row]
    share: dict[str, float]
    panels: int
    largest: tuple[str, float]


def layout(f: Facts) -> Layout:
    """The sections table's rows and the shares, from each section's size."""
    panels_said = _panels(f["bandPanels"])
    secs = f["sections"]
    total = sum(n for _, n, _ in secs)
    share: dict[str, float] = {}
    rows: list[Row] = []
    for tag, n, name in secs:
        if tag not in GROUPS:
            raise PageError(
                f"tables.xml has a top-level <{tag}> the page does not describe; add it to GROUPS in {Path(__file__).name}"
            )
        group, label, note = GROUPS[tag]
        share[group] = share.get(group, 0.0) + n / total
        if group == "panels":
            if name not in panels_said:
                raise PageError(
                    f"tables.xml has a panel {name!r} the page does not describe; add it to _panels in {Path(__file__).name}"
                )
            label, note = name, panels_said[name]
        if label is None:
            raise PageError(f"GROUPS[{tag!r}] has no label and is not a panel")
        if rows and rows[-1]["group"] == group and rows[-1]["label"] == label:
            rows[-1]["share"] += n / total
            continue
        rows.append({"group": group, "label": label, "note": note, "share": n / total, "parked": False})
    tags, names = {tag for tag, _n, _name in secs}, {name for _t, _n, name in secs if name}
    _add_parked_rows(rows, f["parkedFeatures"], panels_said, tags, names)
    biggest = max(rows, key=lambda r: r["share"])
    return {
        "top": len(secs),
        "rows": rows,
        "share": share,
        "panels": sum(1 for r in rows if r["group"] == "panels" and not r["parked"]),
        "largest": (biggest["label"], biggest["share"]),
    }


def _add_parked_rows(
    rows: list[Row], features: dict[str, Parked], panels: dict[str, str], tags: set[str], panel_names: set[str]
) -> None:
    order = list(GROUPS)
    panel_order = list(panels)

    def key(r: Row) -> tuple[int, int]:
        if r["group"] == "panels":
            return order.index("paneleditor"), panel_order.index(r["label"]) if r["label"] in panel_order else 99
        tag = next((t for t, g in GROUPS.items() if g[1] == r["label"] and g[0] == r["group"]), None)
        return (order.index(tag) if tag else 99), 0

    added: set[str] = set()
    for feature, held in sorted(features.items()):
        whole = held["sections"]
        new = [
            (t, GROUPS[t] if GROUPS[t][2] else (*GROUPS[t][:2], "Older-style logic items."))
            for t in whole
            if t not in tags and t in GROUPS and t not in added
        ]
        added.update(t for t, _g in new)
        title = held["panel"]
        if title and title not in panel_names:
            new.append((title, ("panels", title, panels.get(title, ""))))
        for tag, (group, label, note) in new:
            if label is None:
                raise PageError(f"GROUPS[{tag!r}] has no label for its parked row")
            row: Row = {"group": group, "label": label, "note": f"{note} Parked.", "share": 0.0, "parked": True}
            k = key(row)
            at = next((i for i, r in enumerate(rows) if key(r) > k), len(rows))
            rows.insert(at, row)
