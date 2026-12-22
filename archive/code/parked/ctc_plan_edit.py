"""gen_ctc_track_plan.py's panel text edits (levers, Brick SIDI, Store form); docs/parked/UNPARK.md"""

from __future__ import annotations

import re
from collections import defaultdict

from ctc_plan_xml import GREEN_JEWEL, KNOCKOUT, SIG_LEVER_LN, SIG_LEVER_NR, U


def reposition_levers(text: str, uid_slot: dict[int, int]) -> str:
    """Slide existing UniqueID lever groups onto the 20-column slots (uid_slot: UniqueID -> slot)."""
    xs: dict[int, list[int]] = defaultdict(list)
    for m in re.finditer(r'sensor="IS(\d+):[^"]+" x="(\d+)"', text):
        xs[int(m.group(1))].append(int(m.group(2)))
    for uid, slot in uid_slot.items():
        if uid not in xs:
            continue
        cur = int(round((min(xs[uid]) - 12) / 65.0))
        delta = (12 + 65 * slot) - (12 + 65 * cur)
        if delta == 0:
            continue
        text = re.sub(
            r'(sensor="IS%d:[^"]+" x=")(\d+)(")' % uid,
            lambda m, d=delta: "%s%d%s" % (m.group(1), int(m.group(2)) + d, m.group(3)),
            text,
        )

    def _ms(m: re.Match) -> str:
        block = m.group(0)
        uid_m = re.search(r"IS(\d+):", block)
        if not uid_m:
            return block
        uid = int(uid_m.group(1))
        if uid not in uid_slot:
            return block
        xm = re.search(r'<multisensoricon x="(\d+)"', block)
        if not xm:
            return block
        x = int(xm.group(1))
        cur = int(round((x - 12) / 65.0))
        d = (12 + 65 * uid_slot[uid]) - (12 + 65 * cur)
        if d == 0:
            return block
        return re.sub(
            r'(<multisensoricon x=")(\d+)(")',
            lambda mm, delta=d: "%s%d%s" % (mm.group(1), int(mm.group(2)) + delta, mm.group(3)),
            block,
            count=1,
        )

    return re.sub(r"<multisensoricon\b.*?</multisensoricon>", _ms, text, flags=re.S)


def _replace_signal_lever(text: str, uid: int, xml: str) -> str:
    return re.sub(
        r'<multisensoricon x="\d+" y="492"[^>]*>.*?</multisensoricon>',
        lambda m, uid=uid, xml=xml: xml if ("IS%d:" % uid) in m.group(0) else m.group(0),
        text,
        flags=re.S,
    )


def _replace_sensoricon(text: str, sensor: str, xml: str) -> str:
    return re.sub(
        r'<sensoricon sensor="%s"[^>]*>.*?</sensoricon>' % re.escape(sensor),
        xml,
        text,
        count=1,
        flags=re.S,
    )


def _replace_knockout_at(text: str, x: int, xml: str) -> str:
    return re.sub(
        r'<positionablelabel x="%d" y="454"[^>]*>\s*<icon url="[^"]*knockout\.gif"[^>]*>.*?</positionablelabel>' % x,
        xml,
        text,
        count=1,
        flags=re.S,
    )


def _has_knockout_at(text: str, x: int) -> bool:
    return bool(
        re.search(
            r'x="%d" y="454"[^>]*>\s*<icon url="[^"]*knockout\.gif"' % x,
            text,
        )
    )


def fix_brick_signal_levers(text: str) -> str:
    """Column 1 = N/R, 101 = L/N. 102 stays L/N, 117 stays LNR."""
    text = _replace_signal_lever(text, 4, SIG_LEVER_NR.format(uid=4, x=20, u=U))
    text = _replace_signal_lever(text, 2, SIG_LEVER_LN.format(uid=2, x=85, u=U))

    if re.search(r'sensor="IS4:LDGK"', text):
        text = _replace_sensoricon(text, "IS4:LDGK", KNOCKOUT.format(x=16))
    if _has_knockout_at(text, 50) and not re.search(r'sensor="IS4:RDGK"', text):
        text = _replace_knockout_at(text, 50, GREEN_JEWEL.format(uid=4, kind="RDGK", x=50))

    if _has_knockout_at(text, 81) and not re.search(r'sensor="IS2:LDGK"', text):
        text = _replace_knockout_at(text, 81, GREEN_JEWEL.format(uid=2, kind="LDGK", x=81))
    if re.search(r'sensor="IS2:RDGK"', text):
        text = _replace_sensoricon(text, "IS2:RDGK", KNOCKOUT.format(x=115))

    if not _has_knockout_at(text, 180):
        text = re.sub(
            r'(<sensoricon sensor="IS6:NGK"[^>]*>.*?</sensoricon>)',
            r"\1\n    " + KNOCKOUT.format(x=180),
            text,
            count=1,
            flags=re.S,
        )
    return text


def _ctc_uid_block(text: str, uid: int) -> re.Match | None:
    return re.search(
        r"<ctcCodeButtonData>\s*<UniqueID>%d</UniqueID>.*?</ctcCodeButtonData>" % uid,
        text,
        re.S,
    )


def _sidi_signal_list(tag: str, names: list[str]) -> str:
    if not names:
        return "      <%s />" % tag
    inner = "\n".join("        <signal>%s</signal>" % n for n in names)
    return "      <%s>\n%s\n      </%s>" % (tag, inner, tag)


def _set_sidi_lists(block: str, direction: str, ltr: list[str], rtl: list[str], swap_trl: bool) -> str:
    block = re.sub(
        r"<SIDI_TrafficDirection>[A-Z]+</SIDI_TrafficDirection>",
        "<SIDI_TrafficDirection>%s</SIDI_TrafficDirection>" % direction,
        block,
        count=1,
    )
    block = re.sub(
        r"      <SIDI_LeftRightTrafficSignals(?: />|>.*?</SIDI_LeftRightTrafficSignals>)",
        _sidi_signal_list("SIDI_LeftRightTrafficSignals", ltr),
        block,
        count=1,
        flags=re.S,
    )
    block = re.sub(
        r"      <SIDI_RightLeftTrafficSignals(?: />|>.*?</SIDI_RightLeftTrafficSignals>)",
        _sidi_signal_list("SIDI_RightLeftTrafficSignals", rtl),
        block,
        count=1,
        flags=re.S,
    )
    if not swap_trl:
        return block
    left_m = re.search(r"<TRL_LeftRules(?: />|>(.*?)</TRL_LeftRules>)", block, re.S)
    right_m = re.search(r"<TRL_RightRules(?: />|>(.*?)</TRL_RightRules>)", block, re.S)
    if not left_m or not right_m:
        return block
    left_inner = left_m.group(1) if left_m.lastindex else ""
    right_inner = right_m.group(1) if right_m.lastindex else ""

    def rules(tag: str, inner: str | None) -> str:
        if not inner or not inner.strip():
            return "      <%s />" % tag
        return "      <%s>%s</%s>" % (tag, inner, tag)

    block = re.sub(
        r"      <TRL_LeftRules(?: />|>.*?</TRL_LeftRules>)",
        rules("TRL_LeftRules", right_inner),
        block,
        count=1,
        flags=re.S,
    )
    block = re.sub(
        r"      <TRL_RightRules(?: />|>.*?</TRL_RightRules>)",
        rules("TRL_RightRules", left_inner),
        block,
        count=1,
        flags=re.S,
    )
    return block


def patch_brick_sidi(text: str) -> str:
    """Switch 1 (UID 13, Mast 2L) codes from R; Switch 3 (UID 14, Masts 4RA/4RB)
    codes from L, to match the 2-position levers."""
    specs = (
        (13, "RIGHT", ["Mast 2L"], []),
        (14, "LEFT", [], ["Mast 4RA", "Mast 4RB"]),
    )
    for uid, direction, ltr, rtl in specs:
        m = _ctc_uid_block(text, uid)
        if not m:
            continue
        block = m.group(0)
        already = "<SIDI_TrafficDirection>%s</SIDI_TrafficDirection>" % direction in block
        block = _set_sidi_lists(block, direction, ltr, rtl, swap_trl=not already)
        text = text[: m.start()] + block + text[m.end() :]
    return text


def store_format(panel: str) -> str:
    """The USS panel as a PanelPro Store writes it into tables.xml, so a rebuild changes
    only what it means to: items locked (editable="false"), fonts as family plus name,
    and degrees="0" on every icon. GUIObjects.xml keeps the generator's own form."""
    panel = panel.replace('editable="true"', 'editable="false"')
    panel = re.sub(r'fontname="([A-Za-z]+)\.(?:plain|bold|italic|bolditalic)"', r'fontFamily="\1" fontname="\1"', panel)
    panel = re.sub(r'(<[a-zA-Z]+ url="[^"]*") scale="', r'\1 degrees="0" scale="', panel)
    # Mast icons: the Store writes degrees after litmode.
    panel = re.sub(r'(<signalmasticon [^>]*?) degrees="0"( clickmode="\d+" litmode="\w+")', r'\1\2 degrees="0"', panel)
    # Head icons: no degrees on the tag, and no lunar icons (these heads have none).
    panel = re.sub(r'(<signalheadicon [^>]*?) degrees="0"', r"\1", panel)
    panel = re.sub(r"\n\s*<(flash)?lunar [^>]*>\s*<rotation>0</rotation>\s*</(flash)?lunar>", "", panel)
    # The background plate sits at the panel's own indent.
    return re.sub(r'\n[ \t]+(<positionablelabel x="-?\d+" y="0" level="1" )', r"\n    \1", panel)
