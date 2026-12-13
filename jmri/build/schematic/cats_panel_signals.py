"""cats_panel.py's signals and masts on main and upper (levels 2 and 3): each masts.csv mast placed on its band at
its switch leg or APB turnback (level_signals) and bound to its tables.xml mast and CATS template
(level_mast_bindings). The track a mast faces is named through cats_panel_naming.py."""

from collections import defaultdict
from collections.abc import Mapping
from typing import Any, TypedDict

import build_device_map as bdm
from hartlib.layout import level_masts

from cats_panel_facts import CatsPanelError, Facts, mast_type, template_by_type
from cats_panel_shapes import legs_of, level_bands, mast_template
from cats_panel_bound import Bands, MastBinding
from cats_panel_naming import block_names, loop_half_edge, placeholder


class DeskSignal(TypedDict):
    """A main or upper mast put in a band's signals (level_signals), in the shape the plugin reads a drawn mast."""

    mast: str
    toward: str
    _toward_node: str
    _edge: str
    cm_from_toward: float
    edge_cm: float
    dir: str
    kind: str
    heads: int
    source: str


def intermediate_signal(
    bands: Bands, F: Facts, bound_bi: int, r: Mapping[str, Any], by_trial: Mapping[str, str]
) -> tuple[int, DeskSignal]:
    """(band index, signal) of an APB intermediate (a masts.csv row with no switch): at the turnback where
    the loop or split track's half it faces meets the half it protects, heading the way its row's dir says. The
    piece it stands on is the one that meets the protected half at a turnback, whatever the strands' order; only the
    halves joined there get edges of their own (loop_half_edge), so other loops on the band keep theirs. Never
    returns None: a mast it cannot place stops the build."""
    drawn = False
    meets = []  # (band index, piece, turnback, the other strands ending there) where it meets the protected half
    for bi, band, _opts in level_bands(bands, bound_bi):
        strands, nodes = band["strands"], band["nodes"]
        block = lambda k, strands=strands: by_trial.get(placeholder(strands[k]))
        ends = lambda k, strands=strands: (strands[k]["src"][0], strands[k]["dst"][0])
        pieces = [k for k in strands if block(k) == r["facing"]]
        drawn = drawn or bool(pieces)
        for k in pieces:
            for n in dict.fromkeys(ends(k)):
                # a level link's end (LINK:...) is no node of the band
                if n in nodes and nodes[n]["kind"].startswith("turn"):
                    others = [j for j in strands if j != k and n in ends(j)]
                    if any(block(j) == r["protects"] for j in others):
                        meets.append((bi, k, n, others))
    if not drawn:
        raise CatsPanelError(f"{r['mast']}: no desk band draws {r['facing']}")
    if len(meets) != 1:
        raise CatsPanelError(
            f"{r['mast']}: {r['facing']} meets {r['protects']} at "
            f"{'no' if not meets else len(meets)} turnback{'s' if len(meets) > 1 else ''} on the desk"
        )
    bi, sid, turn, others = meets[0]
    strands, opts = bands[bi][1]["strands"], bands[bi][2]
    for x in [strands[k] for k in [sid] + others if strands[k].get("loop_half")]:
        x.setdefault("plan_edge", x["edge"])
        x["edge"] = loop_half_edge(x["plan_edge"], x["loop_half"])
    t = strands[sid]
    return bi, {
        "mast": r["mast"].removeprefix(opts.get("mast_prefix", "")),
        "toward": "",
        "_toward_node": turn,
        "_edge": t["edge"],
        "cm_from_toward": 0.0,
        "edge_cm": t["cm"],
        "dir": r["dir"],
        "kind": "field",
        "heads": len(r["heads"]),
        "source": level_masts.PATH.name,
    }


def level_signals(bands: Bands, F: Facts, bound_bi: int) -> None:
    """Put each main and upper mast (masts.csv) in its band's signals, as the plugin reads a band's drawn
    masts: on the track it faces (the device map block holding the schematic track at that leg of its switch), at
    that switch (its toward end), heading the way its row's dir says, its heads from its row. The two halves of a
    balloon loop are one schematic track drawn twice: each half's piece gets an edge of its own (loop_half_edge,
    which placeholder reads back as the one track), so a mast finds its own half. `bands` is changed in place (a copy:
    name_loop_halves). Stops on a mast drawn at no switch leg or at two."""
    # each drawing key's block by ID through the one reader (drawn_keys), parts among them: a
    # part (a link inside an OS block) is a block of its own, its sensor its OS block's, so a mast may face it
    by_trial = block_names(F.device)
    added: defaultdict[int, list[DeskSignal]] = defaultdict(list)
    for r in F.level_masts:
        if level_masts.is_level_virtual(r["system_name"]):
            continue  # a hidden destination mast: no desk signal, as on staging
        if not r["switch"]:  # an APB intermediate
            bi, sg = intermediate_signal(bands, F, bound_bi, r, by_trial)
        else:
            bi, sg = switch_signal(bands, bound_bi, r, by_trial)
        added[bi].append(sg)
    _put_signals(bands, added)


def switch_signal(
    bands: Bands, bound_bi: int, r: Mapping[str, Any], by_trial: Mapping[str, str]
) -> tuple[int, DeskSignal]:
    """(band index, signal) of masts.csv row `r` at its switch: on the one leg of the switch whose track is in the
    block it faces (`by_trial`, block_names). A balloon loop's halves drawn at the switch each get an edge of their
    own (loop_half_edge), in `bands`. CatsPanelError on no such leg or several, on a track drawn twice there that is
    not a loop's halves, and on one piece of a track drawn on two levels."""
    bi, n, sid = _facing_leg(bands, bound_bi, r, by_trial)
    title, band, opts = bands[bi]
    s = band["strands"][sid]
    # pieces of its track that also end at this switch: the plugin would take the first (mast_piece)
    twins = [
        k for k, t in band["strands"].items() if k != sid and t["edge"] == s["edge"] and n in (t["src"][0], t["dst"][0])
    ]
    if twins:
        if not s.get("loop_half") or any(not band["strands"][k].get("loop_half") for k in twins):
            raise CatsPanelError(
                f"{r['mast']}: its track {s['edge']} is drawn more than once at Switch "
                f"{r['switch']} on {title}, and not as the halves of a balloon loop"
            )
        for t in [band["strands"][k] for k in [sid] + twins]:
            t.setdefault("plan_edge", t["edge"])
            t["edge"] = loop_half_edge(t["plan_edge"], t["loop_half"])
    if s["edge"].endswith(("x", "y")) and not s.get("loop_half"):
        raise CatsPanelError(f"{r['mast']}: its track {s['edge']} is one piece of a track drawn on two levels")
    key = r["mast"].removeprefix(opts.get("mast_prefix", ""))
    return bi, {
        "mast": key,
        "toward": str(band["nodes"][n]["label"]),
        "_toward_node": n,
        "_edge": s["edge"],
        "cm_from_toward": 0.0,
        "edge_cm": s["cm"],
        "dir": r["dir"],
        "kind": "field",
        "heads": len(r["heads"]),
        "source": level_masts.PATH.name,
    }


def _facing_leg(bands: Bands, bound_bi: int, r: Mapping[str, Any], by_trial: Mapping[str, str]) -> tuple[int, str, str]:
    hits = []
    for bi, band, _ in level_bands(bands, bound_bi):
        for n, d in band["nodes"].items():
            if d["kind"] not in ("switch", "dx") or bdm.base(d.get("label") or "") != r["switch"]:
                continue
            for sid in legs_of(d).values():
                if by_trial.get(placeholder(band["strands"][sid])) == r["facing"]:
                    hits.append((bi, n, sid))
    if len(hits) != 1:
        raise CatsPanelError(
            f"{r['mast']}: Switch {r['switch']} has {len(hits)} legs on track {r['facing']} on the "
            "desk; it must have one"
        )
    return hits[0]


def _put_signals(bands: Bands, added: Mapping[int, list[DeskSignal]]) -> None:
    """Put the `added` signals ({band index: signals}) in their bands' options, in place of the ones the sheet's
    signals.json[main_upper] draws for these masts: the desk places its own (balloon loop halves have edges of their
    own here), so it drops the file's, once, as the main and upper bands share one options object. CatsPanelError on a
    mast a band draws already."""
    for bi in added:
        opts = bands[bi][2]
        opts["signals"] = [sg for sg in opts.get("signals") or () if sg.get("source") != level_masts.PATH.name]
    for bi, sigs in sorted(added.items()):
        opts = bands[bi][2]
        clash = sorted({sg["mast"] for sg in opts.get("signals") or ()} & {sg["mast"] for sg in sigs})
        if clash:
            raise CatsPanelError(f"{bands[bi][0]}: masts {', '.join(clash)} are drawn there already")
        opts["signals"] = list(opts.get("signals") or ()) + sorted(sigs, key=lambda sg: sg["mast"])


def level_mast_bindings(bands: Bands, F: Facts, bound_bi: int) -> dict[str, MastBinding]:
    """{mast: {name, template}} for the main and upper masts level_signals drew: each a mast in tables.xml whose
    system name is its masts.csv row's, with its template by mast_template: its own signal_head_plan.csv
    row when it has one, else the template masts of its appearance type take. A row not drawn stops, but a virtual
    one (hidden, no desk signal)."""
    rows = {r["mast"]: r for r in F.level_masts}
    by_type = template_by_type()
    out: dict[str, MastBinding] = {}
    for bi, _band, opts in level_bands(bands, bound_bi):
        for sg in opts.get("signals") or ():
            name = level_masts.with_prefix(sg["mast"], opts.get("mast_prefix", ""))
            r = rows.get(name)
            if r is None:
                continue
            if F.mast_system.get(name) != r["system_name"]:
                raise CatsPanelError(
                    f"{name}: tables.xml has {F.mast_system.get(name) or 'no such mast'}, "
                    f"{level_masts.PATH.name} says {r['system_name']}"
                )
            template = mast_template(name, F, by_type)
            if template is None:
                raise CatsPanelError(
                    f"{name} on {bands[bi][0]}: no row of its own and no template for its type "
                    f"{mast_type(r['system_name'])} in signal_head_plan.csv"
                )
            out[sg["mast"]] = MastBinding(name=name, template=template)
    missing = sorted(
        set(rows)
        - {e["name"] for e in out.values()}
        - {m for m, r in rows.items() if level_masts.is_level_virtual(r["system_name"])}
    )
    if missing:
        raise CatsPanelError(f"main and upper masts not on the desk: {', '.join(missing)}")
    return out
