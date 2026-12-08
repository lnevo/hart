#!/usr/bin/env python3
"""Check the staging signal heads' wiring comments in the device master against wiring.csv; writes nothing.

main exits 1 naming each head whose device-master wiring (build_device_map.py writes it) is not wiring.csv's.
tables.xml is generated (build_tables.py, ADR-029), so nothing here edits it. The rest of the module is the naming
and comment rules the parked USS CTC scripts and audit_panel_contracts.py import:

- Track Main West Brick-Plane -> Track Brick-Plane
- Track n (CP) -> Track n, CP goes in the comment
- Blocks, occupancy/FB sensors, CTC internals, and plant turnouts get comments
"""

from __future__ import annotations

import csv
import functools
import re
import sys
from collections import OrderedDict
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib import devices, levels, paths  # noqa: E402
from hartlib.railroad_facts import FactsError  # noqa: E402
from hartlib.names import jmri_comment  # noqa: E402

ROOT = paths.REPO_ROOT
hartlib.root.use("jmri/layouts/hart/scripts")
from lcc_turnout_contract import identity_lcc_rows  # noqa: E402  the one reader of the MTT rows of the device master
from bean_comment_prose import (  # noqa: E402,F401
    _PLANT_NUM_RE,
    _PLANT_NUMBERS,
    _PLANT_PHRASES,
    _PROTECT_PROSE_RE,
    BLOCK_COMMENTS,
    OCC_SENSOR,
    TURNOUT_COMMENTS,
    refresh_block_prose,
)

WIRING = paths.WIRING  # wiring.csv: the wired heads (hartlib.wiring.digicon_rows)
SIGNAL_HEAD_PLAN = paths.SIGNAL_HEAD_PLAN
TABLES = paths.TABLES_XML

_SECTION_RE = re.compile(r'<section systemName="(IY:AUTO:\d+)" userName="([^"]*)"')
_SECTION_NAMES: dict[str, str] | None = None


def section_names(text: str | None = None) -> dict[str, str]:
    """Section systemName -> userName (e.g. IY:AUTO:0482 -> Mast 6LB:Mast 24RA)."""
    global _SECTION_NAMES
    if text is not None:
        return dict(_SECTION_RE.findall(text))
    if _SECTION_NAMES is None:
        _SECTION_NAMES = dict(_SECTION_RE.findall(TABLES.read_text(encoding="utf-8"))) if TABLES.is_file() else {}
    return _SECTION_NAMES


def section_direction_comment(system_name: str, names: dict[str, str] | None = None) -> str:
    """IS:IY:AUTO:0482:forward -> section direction sensor comment.

    These are the forward/reverse sensors JMRI creates for each SML-generated
    section (fsensorname/rsensorname), not warrant sensors.
    """
    body = system_name[len("IS:") :]
    section, _, direction = body.rpartition(":")
    name = (names if names is not None else section_names()).get(section)
    where = f"{name} ({section})" if name else section
    return f"SML section {direction} direction: {where}"


DEVICES = devices.MASTER

# Slash: "Node 4 / OU-1 / Ports 1,2 / DCC 100"
# Mid:   "Node: 4 | OU-1: Port: 1,2 | DCC: 100"
# Live:  "Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2"
_OBJECT_RE = re.compile(
    r"^Node:\s*(\d+)\s+(Turnout|Signal|Sensor|Block):\s*(\d+)\s*(?:\|(.*))?$",
    re.I | re.S,
)
_NODE_PIPE_RE = re.compile(r"^Node:\s*(\d+)\s*(?:\|(.*))?$", re.I | re.S)
_OLD_NODE_RE = re.compile(r"^Node\s+(\d+)\s*/(.*)$", re.I | re.S)
_BLOCK_NN_RE = re.compile(r"^Block\s+(\d+)-(\d+)$")
_DCC_RE = re.compile(r"(?:\|\s*)?DCC:\s*(\d+)|(?:/\s*)DCC\s+(\d+)", re.I)
_UNIT_RE = (
    re.compile(r"(OU|IN):\s*(\d+)\s+Ports:\s*([\d,]+)", re.I),
    re.compile(r"(OU|IN)-(\d+):\s*Port:\s*([\d,]+)", re.I),
    re.compile(r"(OU|IN)-(\d+)\s*/\s*Ports?\s*([\d,]+)", re.I),
)
_MAST_NUM_RE = re.compile(r"^Mast\s+(\d+)[LR]", re.I)
_PORT_ID_RE = re.compile(r"^C(\d+)-(OU|IN)(\d+)-(\d+)$", re.I)


def _units_from(body: str) -> list[tuple[str, str, str]]:
    for unit_re in _UNIT_RE:
        units = [(kind.upper(), num, ports.replace(" ", "")) for kind, num, ports in unit_re.findall(body or "")]
        if units:
            return units
    return []


def format_lcos_parts(
    node: str,
    units: list[tuple[str, str, str]],
    *,
    label: str | None = None,
    index: str | int | None = None,
    dcc: str | None = None,
) -> str:
    """`Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2` — `|` splits groups, not Ports."""
    head = f"Node: {node}"
    if label is not None and index is not None and str(index) != "":
        head += f" {label}: {index}"
    parts = [head]
    parts.extend(f"{kind}: {num} Ports: {ports}" for kind, num, ports in units)
    return jmri_comment(" | ".join(parts), dcc or "")


def format_lcos_comment(comment: str) -> str:
    """Rewrite Node/OU|IN/Ports[/DCC] comments to the live pipe grammar."""
    text = (comment or "").strip()
    if not text:
        return text
    match = _BLOCK_NN_RE.fullmatch(text)
    if match:
        return f"Node: {match.group(1)} Block: {int(match.group(2))}"

    label: str | None = None
    index: str | None = None
    body = ""
    match = _OBJECT_RE.fullmatch(text)
    if match:
        node, label, index, body = (
            match.group(1),
            match.group(2).title(),
            match.group(3),
            match.group(4) or "",
        )
        if label == "Block":
            return f"Node: {node} Block: {int(index)}"
    else:
        match = _NODE_PIPE_RE.fullmatch(text) or _OLD_NODE_RE.fullmatch(text)
        if not match:
            return text
        node, body = match.group(1), match.group(2) or ""

    dcc = None
    dcc_match = _DCC_RE.search(body)
    if dcc_match:
        dcc = dcc_match.group(1) or dcc_match.group(2)
        body = body[: dcc_match.start()] + body[dcc_match.end() :]
    units = _units_from(body)
    if not units:
        if label:
            return format_lcos_parts(node, [], label=label, index=index, dcc=dcc)
        return text
    return format_lcos_parts(node, units, label=label, index=index, dcc=dcc)


def comment_from_port_ids(
    port_ids: list[str],
    dcc: str | None = None,
    *,
    label: str | None = None,
    index: str | int | None = None,
) -> str:
    """Build `Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3` from C4-OU2-1 style port ids.

    Consecutive ports on the same OU stay comma-separated (G/Y/R order).
    A disc whose pins spill onto another OU gets an extra `| OU: n` group.
    """
    groups: list[tuple[str, str, str, list[str]]] = []
    for pid in port_ids:
        match = _PORT_ID_RE.match((pid or "").strip())
        if not match:
            continue
        node, kind, num, port = (
            match.group(1),
            match.group(2).upper(),
            match.group(3),
            match.group(4),
        )
        if groups and groups[-1][0] == node and groups[-1][1] == kind and groups[-1][2] == num:
            groups[-1][3].append(port)
        else:
            groups.append((node, kind, num, [port]))
    if not groups:
        return ""
    units = [(kind, num, ",".join(ports)) for _, kind, num, ports in groups]
    return format_lcos_parts(groups[0][0], units, label=label, index=index, dcc=dcc)


def jmri_head_user_name(mast_user_name: str, disc_role: str) -> str:
    """Wiring `Head 6LB T G` → JMRI `Head 6LB Top`."""
    base = (mast_user_name or "").replace("Mast ", "Head ", 1).strip()
    role = (disc_role or "").strip().upper()
    if role == "T":
        return f"{base} Top"
    if role == "B":
        return f"{base} Bottom"
    return base


def load_fitted_single_heads(path: Path | None = None) -> dict[str, str]:
    """Mast userName → packed ID for masts built as one head in JMRI.

    signal_head_plan.csv carries the fitted build; wiring.csv holds the
    wired heads. A planned two-head mast fitted as a dwarf (Mast 6LB,
    IH432 only) has a JMRI head named `Head 6LB`, not `Head 6LB Top`.
    """
    csv_path = path or SIGNAL_HEAD_PLAN
    if not csv_path.is_file():
        return {}
    out: dict[str, str] = {}
    with csv_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if (row.get("heads") or "").strip() == "1":
                out[(row.get("mast_user_name") or "").strip()] = (row.get("packed_ids") or "").strip()
    return out


def load_wiring_head_comments(path: Path | None = None, head_plan: Path | None = None) -> dict[str, str]:
    """JMRI head userName → LCOS port comment from wiring.csv's wired heads.

    Match by public head name, not packed IH. The wiring plan lists wired heads
    only (ADR-024); staging's other heads are internal names and get no port comment.
    """
    from hartlib import wiring

    csv_path = path or WIRING
    singles = load_fitted_single_heads(head_plan)
    ports: OrderedDict[str, list[str]] = OrderedDict()  # head -> its LCOS pins, in file order
    signal: dict[str, str] = {}  # head -> its LCOS signal object index
    if not csv_path.is_file():
        return {}
    for row in wiring.digicon_rows(csv_path):
        mast = (row.get("mast_user_name") or "").strip()
        role = row.get("disc_role") or ""
        if singles.get(mast) == (row.get("packed") or "").strip():
            role = "S"
        uname = jmri_head_user_name(mast, role)
        if not uname:
            continue
        ports.setdefault(uname, []).append((row.get("port_id") or "").strip())
        if not signal.get(uname):
            signal[uname] = (row.get("signal_index") or "").strip()
    out: dict[str, str] = {}
    for name, pins in ports.items():
        comment = comment_from_port_ids(pins, label="Signal", index=signal[name])
        if comment:
            out[name] = comment
    return out


def stale_head_comments(files: devices.Files | None = None, path: Path | None = None) -> list[str]:
    """The staging head rows of the device master whose wiring is not the comment wiring.csv gives them
    (load_wiring_head_comments of `path`), one line each; [] when they agree. build_device_map.py writes the head
    rows' wiring from wiring.csv, so a line here means it has not been run since wiring.csv changed. DevicesError
    when the master cannot be read; FactsError when wiring.csv or signal_head_plan.csv is missing (with no
    wiring.csv every head would pass unchecked)."""
    wiring_path = path or WIRING
    for need in (wiring_path, SIGNAL_HEAD_PLAN):
        if not need.is_file():
            raise FactsError(f"{paths.rel(need)} is missing: the staging head check reads it")
    comments = load_wiring_head_comments(wiring_path)
    heads = {r.user_name: r for r in devices.load(files) if r.level == levels.STAGING and r.layer == "head"}
    out = [
        f"{name}: wiring.csv gives {want!r}, the device master has {heads[name].wiring!r}"
        for name, want in sorted(comments.items())
        if name in heads and heads[name].wiring != want
    ]
    out += [
        f"{name}: in wiring.csv but no staging head row of the device master"
        for name in sorted(set(comments) - set(heads))
    ]
    return out


def switch_protected_by_mast(user_name: str) -> str | None:
    """USS even signal lever protects the odd switch in the same column."""
    match = _MAST_NUM_RE.match(user_name or "")
    if not match:
        return None
    number = int(match.group(1))
    if number >= 2000:
        return None
    if number % 2 == 0:
        return f"Switch {number - 1}"
    return f"Switch {number}"


def mast_protect_comment(user_name: str, existing: str) -> str:
    """SignalMast comment is `Brick | Switch 1`. Intermediates stay CP-only."""
    parts = [part.strip() for part in (existing or "").split("|") if part.strip()]
    cp = next((part for part in parts if not part.startswith("Switch ")), "")
    switch = switch_protected_by_mast(user_name)
    if switch:
        return f"{cp} | {switch}" if cp else switch
    return cp or existing


def public_comment(layer: str, user_name: str, comment: str) -> str:
    """Device-map / CSV comment as stored on the JMRI bean."""
    text = format_lcos_comment(comment)
    if layer in {"mast", "Signal mast", "Virtual mast"}:
        return mast_protect_comment(user_name, text)
    return text


BEAN_RE = re.compile(
    r"(<(sensor|turnout|block|layoutblock|memory|signalhead|signalmast|virtualsignalmast|route|LogixNG|ConditionalNG)\b[^>]*>)(.*?)(</\2>)",
    re.S,
)

CTC_SWITCH = {
    "1": "Switch 3",
    "2": "Switch 3 signals",
    "3": "Switch 1",
    "4": "Switch 1 signals",
    "5": "Switch 5",
    "6": "Switch 5 signals",
    "7": "Switch 7",
    "8": "Switch 7 signals",
    "9": "Switch 13",
    "10": "Switch 13 lock",
    "11": "Switch 15",
    "12": "Switch 15 lock",
    "13": "Switch 25",
    "14": "Switch 25 lock",
    "15": "Switch 27",
    "16": "Switch 27 lock",
    "17": "Switch 23",
    "18": "Switch 23 signals",
    "19": "Switch 29",
    "20": "Switch 29 lock",
    "21": "Switch 31",
    "22": "Switch 31 lock",
    "23": "Switch 33",
    "24": "Switch 33 signals",
    "25": "Switch 35",
    "26": "Switch 35 signals",
    "27": "Switch 37",
    "28": "Switch 37 signals",
    "29": "Switch 39",
    "30": "Switch 39 signals",
    "31": "Switch 9",
    "32": "Switch 9 lock",
    "33": "Switch 11",
    "34": "Switch 11 lock",
    "35": "Switch 17",
    "36": "Switch 17 lock",
    "37": "Switch 19",
    "38": "Switch 19 lock",
    "39": "Switch 21",
    "40": "Switch 21 lock",
}

CTC_SUFFIX = {
    "LEVER": "lever (ACTIVE=Normal)",
    "LOCKTOGGLE": "lock (ACTIVE=Local)",
    "CB": "code button",
    "LDGK": "left lamp",
    "NGK": "normal lamp",
    "RDGK": "right lamp",
    "LDGL": "left lever",
    "NGL": "normal lever",
    "RDGL": "right lever",
    "SWNI": "switch normal indicator",
    "SWRI": "switch reverse indicator",
    "CALLON": "call-on toggle",
    "UNLOCKEDINDICATOR": "unlocked indicator",
}

CTC_SUFFIX_SHORT = {
    "LEVER": "lever",
    "LOCKTOGGLE": "local",
    "CB": "code",
    "LDGK": "L lamp",
    "NGK": "N lamp",
    "RDGK": "R lamp",
    "LDGL": "L lever",
    "NGL": "N lever",
    "RDGL": "R lever",
    "SWNI": "N ind",
    "SWRI": "R ind",
    "CALLON": "call-on",
    "UNLOCKEDINDICATOR": "unlocked",
}

SPECIAL_SENSOR_USERNAMES = {
    "M2S201": "unused Block 2-2",
    "M2S307": "unused Block 3-8",
    "IS:DEBUGCTC": "CTC debug",
    "IS:FLEETING": "CTC fleeting",
    "IS:RELOADCTC": "CTC reload",
    "IS:PRECONDITIONING_ENABLED": "Dispatcher preconditioning",
    "ISCLOCKRUNNING": "Clock running",
    "MS01.01.02.00.00.FF.00.EA;01.01.02.00.00.FF.00.EB": "OLCB leftover 114",
    "MS01.01.02.00.00.FF.00.EC;01.01.02.00.00.FF.00.ED": "OLCB leftover 115",
}


def load_mtt_usernames() -> dict[str, str]:
    """Identity-row userNames for MTT* (device master: DCC Switch N), from lcc_turnout_contract.identity_lcc_rows."""
    return {token: user for token, (user, _comment) in identity_lcc_rows(DEVICES).items()}


MTT_USERNAMES = load_mtt_usernames()

MEMORY_USERNAMES = {
    "IMCURRENTTIME": "Current time",
    "IMIS:ISMEM:versionNo": "Dispatcher version",
    "IMRATEFACTOR": "Clock rate",
}

LOGIXNG_USERNAMES = {
    "IQ:AUTO:0001": "Hide windows on start",
    "IQC:AUTO:0001": "Hide WiThrottle",
    "IQC:AUTO:0002": "Hide USS CTC",
    "IQC:AUTO:0003": "Hide Dispatcher System",
    "IQC:AUTO:0004": "Hide HART Railroad under CATS",
    "IQDA:AUTO:0004": "Hide HART Railroad under CATS",
}


def child_text(body: str, tag: str) -> str:
    match = re.search(rf"<{tag}>(.*?)</{tag}>", body, re.S)
    return match.group(1).strip() if match else ""


def set_comment(body: str, comment: str) -> str:
    escaped = comment.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if re.search(r"<comment>.*?</comment>", body, re.S):
        return re.sub(
            r"<comment>.*?</comment>",
            f"<comment>{escaped}</comment>",
            body,
            count=1,
            flags=re.S,
        )
    # JMRI block schema: comment must precede path/permissive, not follow them.
    insert = f"\n      <comment>{escaped}</comment>"
    for tag in ("userName", "systemName"):
        match = re.search(rf"</{tag}>", body)
        if match:
            return body[: match.end()] + insert + body[match.end() :]
    return body.rstrip() + insert + "\n    "


def set_user_name(body: str, user_name: str, *, replace: bool = False) -> str:
    escaped = user_name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if re.search(r"<userName>.*?</userName>", body, re.S):
        if not replace:
            return body
        return re.sub(
            r"<userName>.*?</userName>",
            f"<userName>{escaped}</userName>",
            body,
            count=1,
            flags=re.S,
        )
    insert = f"\n      <userName>{escaped}</userName>"
    match = re.search(r"</systemName>", body)
    if match:
        return body[: match.end()] + insert + body[match.end() :]
    return insert + body


def ctc_user_name(system_name: str) -> str | None:
    match = re.fullmatch(r"IS(\d+):([A-Z]+)", system_name)
    if not match:
        return None
    number, suffix = match.group(1), match.group(2)
    plant = CTC_SWITCH.get(number)
    role = CTC_SUFFIX_SHORT.get(suffix, suffix.lower())
    if not plant:
        return f"CTC leftover {number} {role}"
    if plant.endswith(" signals"):
        num = plant.removeprefix("Switch ").removesuffix(" signals")
        return f"CTC {num} sig {role}"
    if plant.endswith(" lock"):
        num = plant.removeprefix("Switch ").removesuffix(" lock")
        return f"CTC {num} lock {role}"
    num = plant.removeprefix("Switch ")
    return f"CTC {num} {role}"


def allocate_user_name(candidate: str, used: set[str], system_name: str) -> str:
    if candidate and candidate not in used:
        return candidate
    fallback = system_name
    if fallback not in used:
        return fallback
    n = 2
    while f"{candidate} {n}" in used:
        n += 1
    return f"{candidate} {n}"


def user_name_for(kind: str, system_name: str) -> str | None:
    if kind == "sensor":
        if system_name in SPECIAL_SENSOR_USERNAMES:
            return SPECIAL_SENSOR_USERNAMES[system_name]
        return ctc_user_name(system_name) or system_name
    if kind == "turnout":
        return MTT_USERNAMES.get(system_name)
    if kind == "memory":
        return MEMORY_USERNAMES.get(system_name, system_name)
    if kind in {"LogixNG", "ConditionalNG"}:
        return LOGIXNG_USERNAMES.get(system_name, system_name)
    if kind in {
        "block",
        "layoutblock",
        "signalhead",
        "signalmast",
        "virtualsignalmast",
        "route",
    }:
        return system_name
    return system_name


def ctc_comment(system_name: str) -> str | None:
    match = re.fullmatch(r"IS(\d+):([A-Z]+)", system_name)
    if not match:
        return None
    number, suffix = match.group(1), match.group(2)
    plant = CTC_SWITCH.get(number, f"CTC column {number}")
    role = CTC_SUFFIX.get(suffix, suffix)
    return f"USS CTC {plant}: {role}"


def load_device_map_comments() -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """The JMRI comments of staging's rows of the device master (hartlib.devices.comment_of), by the LCOS or LCC system names
    in their system_name and by (bean kind, user name)."""
    path = DEVICES
    by_sys: dict[str, str] = {}
    by_user: dict[tuple[str, str], str] = {}
    if not path.is_file():
        return by_sys, by_user

    layer_kind = {
        "turnout": "turnout",
        "occupancy": "sensor",
        "fb": "sensor",
        "head": "signalhead",
        "mast": "signalmast",
        "block": "block",
    }
    for row in devices.load(path):
        layer, user = row.layer, row.user_name
        if row.level != levels.STAGING or layer not in layer_kind:
            continue
        comment = public_comment(layer, user, devices.comment_of(row))
        if not comment:
            continue
        if layer != "mast" and row.system_name.startswith(("M2T", "M2S", "IH", "MTT")):
            by_sys[row.system_name] = comment  # a mast's system name holds its heads', whose rows give theirs
        xml_kind = layer_kind[layer]
        by_user[(xml_kind, user)] = comment
        if xml_kind == "signalmast":
            by_user[("virtualsignalmast", user)] = comment
    return by_sys, by_user


DEVICE_MAP_COMMENTS_BY_SYS, DEVICE_MAP_COMMENTS_BY_USER = load_device_map_comments()


@functools.cache
def wiring_head_comments() -> dict[str, str]:
    """load_wiring_head_comments of the committed files, read the first time a head comment is asked for (not at
    import: the parked USS CTC scripts import this module, and a fault in wiring.csv is main()'s to report)."""
    return load_wiring_head_comments()


def comment_for(kind: str, system_name: str, user_name: str, existing: str) -> str | None:
    if existing and re.search(r"(?:\bstop\b|not a station)", existing, re.I):
        return existing
    # A block's own description beats the device-map area name ("South
    # Yard"), so a block that stops being a station keeps its prose.
    if kind == "block" and user_name in BLOCK_COMMENTS:
        return BLOCK_COMMENTS[user_name]
    if kind == "signalhead":
        wired = wiring_head_comments().get(user_name)
        if wired:
            return wired
    mapped = DEVICE_MAP_COMMENTS_BY_SYS.get(system_name) or DEVICE_MAP_COMMENTS_BY_USER.get((kind, user_name))
    if mapped:
        if kind in {"signalmast", "virtualsignalmast"}:
            return public_comment("mast", user_name, mapped)
        return format_lcos_comment(mapped)
    if kind == "block":
        return BLOCK_COMMENTS.get(user_name)
    # LayoutBlock XSD requires <metric> before <comment>; JMRI omits metric
    # when it is the default, so a comment here fails schema validation.
    if kind == "layoutblock":
        return None
    if kind == "turnout":
        if user_name in TURNOUT_COMMENTS:
            return TURNOUT_COMMENTS[user_name]
        if system_name.startswith("MTT"):
            # Device-map comments come from CSV identity rows above. Never
            # invent "leftover" text that would let cleanup treat MTT as junk.
            if existing and existing.startswith("Node:"):
                return existing
            return None
        return None
    if kind == "sensor":
        if user_name in OCC_SENSOR:
            return OCC_SENSOR[user_name]
        if user_name.startswith("Switch ") and " FB " in user_name:
            return existing or f"Points feedback {user_name}"
        ctc = ctc_comment(system_name)
        if ctc:
            extra = ""
            if "rests Thrown" in existing:
                extra = "; rests Thrown"
            return ctc + extra
        if user_name.startswith("MoveTo") and user_name.endswith("_stored"):
            station = user_name[len("MoveTo") : -len("_stored")].replace("_", " ")
            return f"Dispatcher System MoveTo for {station}"
        if user_name.startswith("MoveInProgress"):
            station = user_name[len("MoveInProgress") :].replace("_", " ")
            return f"Dispatcher System move-in-progress for {station}"
        if system_name == "IS:RELOADCTC":
            return "Reload USS CTC configuration in place"
        if system_name == "ISCLOCKRUNNING":
            return "JMRI fast-clock running"
        if system_name == "IS:PRECONDITIONING_ENABLED":
            return "Dispatcher preconditioning enable"
        if system_name == "IS:DEBUGCTC":
            return existing or "USS CTC debug"
        if system_name == "IS:FLEETING":
            return existing or "USS CTC fleeting"
        if system_name.startswith("IS:IY:AUTO:"):
            return section_direction_comment(system_name)
        if system_name.startswith("ISNX:"):
            mast = system_name.split(":", 1)[-1]
            return existing or (
                f"Entry/Exit at mast {mast}. Full interlock. CATS CTC and USS Logic off while NX is in use."
            )
        if system_name.startswith("IS:DS"):
            return existing or f"Dispatcher System {user_name or system_name}"
        if "unused LCOS" in existing and user_name.startswith("unused "):
            return existing
        if user_name.startswith("unused ") or user_name.startswith("OLCB leftover"):
            return existing or user_name
        return None
    if existing:
        return None
    if kind in {"signalmast", "virtualsignalmast"}:
        return mast_protect_comment(user_name, existing) if user_name else None
    if kind == "signalhead":
        return f"Head {user_name}" if user_name else None
    if kind == "memory":
        return {
            "IMCURRENTTIME": "JMRI fast-clock time",
            "IMIS:ISMEM:versionNo": "Dispatcher System version",
            "IMRATEFACTOR": "JMRI fast-clock rate",
        }.get(system_name)
    if kind == "route":
        return f"Route {user_name}" if user_name else None
    return None


def is_block_name_pass(body: str) -> bool:
    """True for the names-only first-pass <block> JMRI writes before the full one."""
    tags = set(re.findall(r"<([A-Za-z][\w]*)\b", body))
    return tags <= {"systemName", "userName"}


def refresh_comments(text: str) -> tuple[str, int]:
    changed = 0
    used = {
        match.group(1).strip()
        for match in re.finditer(r"<userName>(.*?)</userName>", text, re.S)
        if match.group(1).strip()
    }

    def repl(match: re.Match[str]) -> str:
        nonlocal changed
        open_tag, kind, body, close_tag = match.group(1), match.group(2), match.group(3), match.group(4)
        system_name = child_text(body, "systemName")
        user_name = child_text(body, "userName")
        existing = child_text(body, "comment")
        if not user_name:
            candidate = user_name_for(kind, system_name)
            if candidate:
                user_name = allocate_user_name(candidate, used, system_name)
                used.add(user_name)
                body = set_user_name(body, user_name)
                changed += 1
        elif kind == "sensor":
            ctc_name = ctc_user_name(system_name)
            if ctc_name and ctc_name != user_name:
                used.discard(user_name)
                used.add(ctc_name)
                body = set_user_name(body, ctc_name, replace=True)
                user_name = ctc_name
                changed += 1
        if kind == "block" and is_block_name_pass(body):
            # JMRI writes every block twice; the first pass holds names only
            # (BlockManagerXml.store). Comments belong on the full pass.
            return open_tag + body + close_tag
        comment = comment_for(kind, system_name, user_name, existing)
        if comment and comment != existing:
            changed += 1
            body = set_comment(body, comment)
        return open_tag + body + close_tag

    return BEAN_RE.sub(repl, text), changed


def main() -> int:
    """Check the wiring comments of the staging signal heads in the device master against wiring.csv
    (stale_head_comments): 0 when they agree, 1 naming each head that differs (run
    tools/schematic/build_device_map.py), 2 when the master, wiring.csv or signal_head_plan.csv cannot be read."""
    paths.exit_if_overridden(Path(__file__).name)
    try:
        stale = stale_head_comments()
    except (devices.DevicesError, FactsError) as exc:
        print(f"check_bean_comments.py: {exc}", file=sys.stderr)
        return 2
    for line in stale:
        print(f"check_bean_comments.py: {line}", file=sys.stderr)
    if stale:
        print("check_bean_comments.py: run python3 tools/schematic/build_device_map.py", file=sys.stderr)
        return 1
    print("device master: head comments current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
