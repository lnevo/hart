"""The physical wiring source: jmri/layouts/hart/data/wiring.csv, one row per device on an LCOS node: the repo keeps
the wiring the inventory workbook holds, edited here.

The lower level's rows are what JMRI holds, as wired (status `wired`), and the ports assigned to devices not connected
yet (status `planned`: a button or relay on its port with nothing connected, a reserved calibration relay port). Main
and upper are still being designed: their devices are given nodes and ports by build_device_map.py's rule, except
the rows here, which the rule then leaves alone (status `planned` for a device the owner placed, `wired` once a
control point is wired and frozen).

Columns (COLUMNS):
- level 1, 2 or 3; kind: turnout, fb (turnout feedback), head (signal head), detector (block occupancy), button (a
  fascia button on an input), relay (on an output) or calibration (the relay on an output that resets the DCC power
  so the node's block detectors calibrate; every node with detectors has one reserved). Buttons
  and relays are wired on the nodes but have no JMRI device (live today, more to come); their
  index is blank. A calibration row's status is wired where the relay is in, planned where the port is reserved.
- id: every row has one, unique on its level. A row with a JMRI device holds the device's ID in the device master
  (hartlib.layout.device_ids): switch:<n>, fb:<n>:N|R, a head's <mast id>:top|bottom|single, a detector's det:<block id>
  (det:block:17C-29C, det:os:19). A row with no device of the master holds an id of its own (own_id), which is no
  device's: a button's button:<switch n> (button:35), a relay's relay:<words>, a calibration relay's
  calibration:<node slug> (calibration:north-lower-b), a main or upper track detector's its key (track_detector_id:
  det:track:227-241#1), and a lower level spare input's det:spare:<node slug>-<index> (det:spare:north-lower-a-2).
  Wire.id is the device's ID and is empty on such a row; Wire.row_id is the cell. The row holds no
  name: `read` gives each Wire the device's user name from the name store (hartlib.layout.devices.user_names; a detector's
  is its block's), so a rename in devices_field.csv changes no row here and the frozen pins stay as they are. A main
  or upper detector on a track is named by switch_a, switch_b, parallel and half instead (plan_tracks.track_key: lower
  number first), a key from the plan as well. A lower level detector with neither is a spare input.
- device: a button's, relay's or calibration relay's label (Switch 1 BTN, C4 calibration relay): they have no JMRI
  device, so no ID. Empty on every other row.
- node: a node_id of lcos_nodes.csv (Wire.node: its address). index: the LCOS number, "Turnout: <i>", "Sensor: <i>",
  "Signal: <i>" from 0, "Block: <i>" from 1 (1 to 8). board (OU<n> or IN<n>) and ports: where a turnout, feedback or
  head lands; a detector has neither (its input is the index). A head is on one node, but its three pins may span
  two OU boards: a port that is on another board than `board` names it, "OU<n>-<pin>"
  (board OU2, ports "7,OU3-8,OU3-7"). Every other device is on one board.
- status: wired or planned. notes: text for people. (Power districts are not mapped yet: the inventory's were
  old names, not real.)

The JMRI address follows from node and index (address), and the wiring text from all four (wiring_text): the device master
holds both only as written from here.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NamedTuple, get_args

from . import lcos_nodes

from . import paths
from .device_ids import HEAD_PLACES
from .levels import Level, parse_level
from .railroad_facts import LOWER_LEVEL, FactsError

if TYPE_CHECKING:
    from . import devices as devices_mod

PATH = paths.WIRING
COLUMNS = [
    "level",
    "kind",
    "id",
    "device",
    "switch_a",
    "switch_b",
    "parallel",
    "half",
    "node",
    "index",
    "board",
    "ports",
    "status",
    "notes",
    "number",
    "position",
]
Kind = Literal["turnout", "fb", "head", "detector", "button", "relay", "calibration"]
KINDS: tuple[Kind, ...] = get_args(Kind)
LOCAL = ("button", "relay", "calibration")  # on a node, no JMRI device: no index, no address
STATUSES = ("wired", "planned")


class LcosKind(NamedTuple):
    """How one kind of device sits on an LCOS node."""

    prefix: str  # the JMRI system name prefix
    uid: int  # the LCOS UID offset
    word: str  # the word in the wiring text
    board: str  # the board it lands on (OU or IN)
    ports: int  # ports per device


LCOS: dict[str, LcosKind] = {
    "turnout": LcosKind("M2T", 8, "Turnout", "OU", 2),
    "fb": LcosKind("M2S", 67, "Sensor", "IN", 1),
    "head": LcosKind("IH", 32, "Signal", "OU", 3),
    "detector": LcosKind("M2S", 0, "Block", "", 0),
    "button": LcosKind("", 0, "", "IN", 1),
    "relay": LcosKind("", 0, "", "OU", 1),
    "calibration": LcosKind("", 0, "", "OU", 1),
}
CAP = {"turnout": 8, "fb": 16, "head": 16, "detector": 8}  # LCOS numbers per node (a detector's from 1)
# A wiring text names a board by one digit, OU1 to OU9: the device map adds boards where a zone needs them
# (docs/wiring/README.md, "Digicon heads and OU boards"), and C4 has an OU5 for Mast 6R.
BOARD = re.compile(r"^(OU|IN)([1-9])$")
OWN_BOARD = re.compile(r"(OU[1-9])-([1-8])")  # a head's pin on another board than its row's: "OU3-8"


class Wire(NamedTuple):
    line: int
    level: Level
    kind: Kind
    device: str  # the user name (the name store's for a row with an id), a detector's block's
    switch_a: str
    switch_b: str
    parallel: str
    half: str
    node: int
    index: int | None  # type: ignore[assignment]  # a field named index hides tuple.index; callers read w.index
    board: str
    ports: tuple[int, ...]
    status: str
    notes: str
    boards: tuple[str, ...] = ()  # each port's board (a head's may span two OU boards); `board` if empty
    id: str = ""  # the device's ID (a detector's det:<block id>); empty on a row with an own id
    mast: str = ""  # a head's mast's user name (the name store's of its id less the place)
    row_id: str = ""  # the row's id cell: the device's ID, or the row's own id (own_id)

    @property
    def place(self) -> str:
        """A head's place on its mast, from its id (mast:...:top|bottom|single); "" for any other row."""
        tail = self.id.rsplit(":", 1)[-1] if self.kind == "head" else ""
        return tail if tail in HEAD_PLACES else ""

    @property
    def pins(self) -> list[tuple[str, int]]:
        """[(board, port)] in port order."""
        return list(zip(self.boards or (self.board,) * len(self.ports), self.ports))

    @property
    def port_text(self) -> str:
        """The ports grouped by board as the wiring text gives them: "OU: 2 Ports: 7 | OU: 3 Ports: 8,7"."""
        groups: list[tuple[str, list[int]]] = []
        for board, port in self.pins:
            if groups and groups[-1][0] == board:
                groups[-1][1].append(port)
            else:
                groups.append((board, [port]))
        return " | ".join(f"{b[:2]}: {b[2:]} Ports: {','.join(map(str, ps))}" for b, ps in groups)

    @property
    def address(self) -> str:
        """The JMRI system name: M2T, M2S or IH and node x 100 + the UID offset + the index (a detector's from 0).
        A button or relay has none (ValueError)."""
        if self.kind in LOCAL:
            raise ValueError(f"a {self.kind} has no JMRI address")
        prefix, uid, _word, _board, _n = LCOS[self.kind]
        return f"{prefix}{self.node * 100 + uid + self.lcos_index - (self.kind == 'detector')}"

    @property
    def lcos_index(self) -> int:
        """The LCOS index of a device with a JMRI address; ValueError for a button, relay or calibration relay."""
        if self.index is None:
            raise ValueError(f"line {self.line}: a {self.kind} has no LCOS index")
        return self.index

    @property
    def wiring_text(self) -> str:
        """The device's wiring as the device master and the JMRI comment tell it: "Node: 4 Turnout: 0 | OU: 1 Ports: 1,2",
        a detector's "Node: 13 Block: 1"."""
        word = LCOS[self.kind].word
        if self.kind in LOCAL:
            return f"Node: {self.node} | {self.port_text}"
        text = f"Node: {self.node} {word}: {self.index}"
        if self.kind == "detector":
            return text
        return f"{text} | {self.port_text}"

    @property
    def input(self) -> str:
        """A detector's node input as the block comment gives it: "Block 13-1"."""
        return f"Block {self.node}-{self.index}"


ID_PREFIX = {"turnout": "switch:", "fb": "fb:", "head": "mast:", "detector": "det:"}  # a row's id by its kind
OWN_WORDS = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")  # the tail of a button's or relay's own id
TRACK_DETECTOR = "det:track:"  # a main or upper track detector's own id (track_detector_id)
SPARE_DETECTOR = "det:spare:"  # a lower level spare input's own id (spare_detector_id)


def track_detector_id(switch_a: str, switch_b: str, parallel: str = "", half: str = "") -> str:
    """The own id of a main or upper detector named by its track's key: det:track:<a>-<b>, then :p<parallel> and
    #<half> when given (det:track:227-241#1). freeze_wiring.py writes it on the rows it adds."""
    return (
        f"{TRACK_DETECTOR}{switch_a}-{switch_b}" + (f":p{parallel}" if parallel else "") + (f"#{half}" if half else "")
    )


def spare_detector_id(node_id: str, index: int) -> str:
    """The own id of a lower level input with no block: det:spare:<node slug>-<index> (det:spare:west-lower-a-8)."""
    return f"{SPARE_DETECTOR}{lcos_nodes.slug(node_id)}-{index}"


def names_beside(path: Path) -> Mapping[tuple[str, str], str]:
    """The name store's {(level, id): user name} for the wiring file `path`: the device master beside it (a test's
    copy puts devices_generated.csv and devices_field.csv there), else the repo's."""
    from . import devices

    data = Path(path).parent
    return devices.user_names(devices.Files.under(data) if (data / devices.GENERATED_FILE).is_file() else None)


TRACK_KEY = ("switch_a", "switch_b", "parallel", "half")


def named_by_switches(r: Mapping[str, str]) -> bool:
    return any(r[c] for c in TRACK_KEY)


def _check_local_id(r: Mapping[str, str], node_id: str, at: str) -> None:
    kind, ident = r["kind"], r["id"]
    tail = ident[len(kind) + 1 :] if ident.startswith(f"{kind}:") else ""
    want = f"calibration:{lcos_nodes.slug(node_id)}" if kind == "calibration" else ""
    if not OWN_WORDS.fullmatch(tail) or (want and ident != want):
        raise ValueError(f"{at}: a {kind}'s id is {want or kind + ':<lower-case words joined by ->'}, not {ident!r}")


def _check_track_detector_id(r: Mapping[str, str], at: str) -> None:
    ident = r["id"]
    want = track_detector_id(r["switch_a"], r["switch_b"], r["parallel"], r["half"])
    if r["level"] == "1":
        raise ValueError(f"{at}: a lower level detector is named by its block's id alone, not by switches")
    if not ident.startswith(TRACK_DETECTOR):
        raise ValueError(
            f"{at}: a detector is named by its id or, on main and upper, by its switches, not both "
            f"(its id is then {want})"
        )
    if ident != want:
        raise ValueError(f"{at}: a detector named by its track's switches has the id {want}, not {ident!r}")


def _check_spare_id(r: Mapping[str, str], node_id: str, index: int | None, at: str) -> None:
    ident = r["id"]
    want = spare_detector_id(node_id, index) if index is not None else "det:spare:<node slug>-<index>"
    if r["level"] != "1" or ident != want:
        raise ValueError(f"{at}: a spare input is a lower level detector's, with the id {want}, not {ident!r}")


def own_id(r: Mapping[str, str], node_id: str, index: int | None, at: str = "") -> str:
    """The row's device ID: its id cell, or "" when the cell is the row's own id (a button's, relay's or calibration
    relay's, a main or upper track detector's, a lower level spare input's; the module text). ValueError naming `at` on
    an empty id or an own id not in its form."""
    kind, ident = r["kind"], r["id"]
    if not ident:
        raise ValueError(
            f"{at}: every row has an id (a {kind} with no JMRI device has one of its own: the module "
            "text of hartlib.layout.wiring)"
        )
    if kind in LOCAL:
        _check_local_id(r, node_id, at)
        return ""
    if kind != "detector":
        return ident
    if named_by_switches(r):
        _check_track_detector_id(r, at)
        return ""
    if ident.startswith(TRACK_DETECTOR):
        raise ValueError(f"{at}: {ident} is a track detector's id: give its switch_a and switch_b (main and upper)")
    if ident.startswith(SPARE_DETECTOR):
        _check_spare_id(r, node_id, index, at)
        return ""
    return ident


def read(
    path: Path | None = None,
    names: Mapping[tuple[str, str], str] | None = None,
    levels: Iterable[int | str] | None = None,
    files: devices_mod.Files | None = None,
    nodes: Mapping[str, int] | None = None,
) -> list[Wire]:
    """The rows of wiring.csv, each checked. Stops (FactsError, naming the file and line) on a file not in COLUMNS, an
    unknown level, kind or status, a number that is not one, an index past its kind's range, a board or ports that do
    not fit the kind, a device given twice on its level, two devices on one LCOS number or on one port of a board, or an
    id the device master does not have. Each Wire's `device` is its id's user name in `names` ({(level, id): user name},
    hartlib.layout.devices.user_names; default a lower level device's field row, any other's the merged view:
    wiring_rows.Names), a detector's its block's, so the wiring follows a rename with no row changed. `levels` (default
    every level): the levels whose rows are named; a row of another level keeps its id and an empty `device`, so a lower
    level builder reading only the lower level's names never opens the generated file. `files` (a
    hartlib.layout.devices.Files): the device master a copy's builder names its rows from. `nodes`: {node_id:
    address}, default lcos_nodes.addresses_in."""
    from . import wiring_rows

    path = path or PATH
    nodes = lcos_nodes.addresses_in(Path(path).parent / "schematic") if nodes is None else nodes
    reading = wiring_rows.Reading(wiring_rows.Names(path, names, files, levels), nodes)
    out, bad = [], []
    for i, raw in enumerate(wiring_rows.read_rows(path), 2):
        try:
            out.append(reading.wire(raw, i))
        except wiring_rows.BadRow as exc:
            bad.append(str(exc))
    if bad:
        raise FactsError(f"{path.name}: " + "; ".join(bad))
    return out


DIGICON_COLUMNS = [
    "port_id",
    "parent_node_id",
    "mqtt_node",
    "board_location",
    "signal_index",
    "uid",
    "packed",
    "system_name",
    "user_name",
    "mast_user_name",
    "disc_role",
    "head_role",
    "lamp_color",
    "topic",
    "device_type",
    "voltage_rail",
    "notes",
]


_HEAD_TEXT = re.compile(r"Node: (\d+) Signal: (\d+)((?: \| OU: [1-9] Ports: \d+(?:,\d+)*)+)")
_HEAD_PORTS = re.compile(r"OU: ([1-9]) Ports: (\d+(?:,\d+)*)")


class HeadText(NamedTuple):
    """A head's wiring text, parsed: its node, LCOS signal and pins in R, Y, G order ("OU1-1")."""

    node: int
    signal: int
    pins: tuple[str, ...]


def head_text(text: str) -> HeadText | None:
    """The head wiring text of a device row ("Node: 14 Signal: 0 | OU: 1 Ports: 1,2,3"), parsed; None when the text
    is not a head's."""
    m = _HEAD_TEXT.fullmatch(text or "")
    if not m:
        return None
    pins = tuple(f"OU{b}-{p}" for b, ps in _HEAD_PORTS.findall(m.group(3)) for p in ps.split(","))
    return HeadText(int(m.group(1)), int(m.group(2)), pins)


def field_heads(files: devices_mod.Files | None = None) -> list[Wire]:
    """The main and upper heads swapped in by their device rows (a head row whose assignment is field, ADR-028), as
    Wires from the row's node and wiring text ("Node: 33 Signal: 0 | OU: 3 Ports: 1,2,3": wiring.csv's frozen pins, or
    the rule's), in the device master's order. `files` (a hartlib.layout.devices.Files): the device master to read, default
    the repo's. FactsError on such a row whose wiring text is not a head's, or whose jmri_name is not the LCOS head
    that text gives."""
    from . import devices

    rows = list(devices.load(files))
    masts = {(r.level_cell, r.id): r.user_name for r in rows if r.layer == "mast"}
    out, bad = [], []
    for r in rows:
        if r.layer != "head" or r.level_cell == LOWER_LEVEL or r.assignment != "field":
            continue
        h = head_text(r.wiring)
        if not h:
            bad.append(
                f"level {r.level_cell} head {r.user_name}: wiring {r.wiring!r} is not "
                "Node: <n> Signal: <i> | OU: <b> Ports: <p,p,p>"
            )
            continue
        pins = [(b, int(p)) for b, p in (pin.split("-") for pin in h.pins)]
        level = parse_level(r.level_cell, f"head {r.user_name}")  # a level-less row stops here
        w = Wire(
            0,
            level,
            "head",
            r.user_name,
            "",
            "",
            "",
            "",
            h.node,
            h.signal,
            pins[0][0],
            tuple(p for _b, p in pins),
            "wired",
            r.notes,
            tuple(b for b, _p in pins),
            r.id,
            masts.get((r.level_cell, r.id.rsplit(":", 1)[0]), ""),
        )
        if w.address != r.jmri_name:
            bad.append(
                f"level {r.level_cell} head {r.user_name}: jmri_name {r.jmri_name!r} is not the LCOS head "
                f"{w.address} its wiring gives"
            )
            continue
        out.append(w)
    if bad:
        raise FactsError("the device master's field heads: " + "; ".join(bad))
    return out


def digicon_rows(path: Path | None = None, files: devices_mod.Files | None = None) -> list[dict[str, str]]:
    """The wired Digicon searchlight heads, one row per lamp pin, in the columns the old signal_wiring.csv had
    (DIGICON_COLUMNS): the lower level's wiring.csv head rows of status wired (its heads are bound as built), and each
    main or upper head whose device row's assignment is field (field_heads, from `files`, else the device master
    beside the wiring file, else the repo's): a main or upper head frozen in wiring.csv is still a virtual head in JMRI
    until its row swaps the physical one in. Each head is one LCOS signal object, its three ports R (Stop), Y
    (Approach) and G (Clear) in that order. A head named "Head <mast> Top" or "Bottom" is its mast's top (T) or bottom
    (B) disc; a head with neither is the mast's one disc (S), its lamps "Head <mast> R". board_location is the node's
    place in lcos_nodes.csv ("West - Lower"). FactsError on a head whose name is not "Head <mast>[ Top| Bottom]"."""
    from . import devices

    level_name = {1: "Lower", 2: "Main", 3: "Upper"}
    place = {n.node: f"{n.area} - {level_name[n.level]}" for n in lcos_nodes.read_lcos_nodes(lcos_nodes.PATH)}
    if files is None:
        data = Path(path or PATH).parent
        files = devices.Files.under(data) if (data / devices.GENERATED_FILE).is_file() else None
    lower_level = [w for w in read(path) if w.kind == "head" and w.status == "wired" and w.level == FIELD]
    out, bad = [], []
    for w in lower_level + field_heads(files):
        # the mast and the place come from the head's id, not its name, so a renamed head keeps its lamps
        key = w.mast.removeprefix("Mast ")
        if not w.mast.startswith("Mast ") or not w.place:
            bad.append(
                f"line {w.line}: {w.id!r} is no head of a mast (Mast <key>, its id ending top, bottom or single)"
            )
            continue
        role = {"top": "T", "bottom": "B"}.get(w.place, "S")
        lamp_of = f"Head {key} {role}" if role != "S" else f"Head {key}"
        uid = LCOS["head"].uid + w.lcos_index
        packed = w.node * 100 + uid
        for (board, port), lamp in zip(w.pins, "RYG"):
            out.append(
                dict(
                    port_id=f"C{w.node}-{board}-{port}",
                    parent_node_id=f"C{w.node}",
                    mqtt_node=str(w.node),
                    board_location=place.get(w.node, ""),
                    signal_index=str(w.index),
                    uid=str(uid),
                    packed=str(packed),
                    system_name=f"IH{packed}",
                    user_name=f"{lamp_of} {lamp}",
                    mast_user_name=w.mast,
                    disc_role=role,
                    head_role=role,
                    lamp_color=lamp,
                    topic=f"track/signalhead/{packed}",
                    device_type="Searchlight Signal Head",
                    voltage_rail="5V",
                    notes=f"LCOS Signal {w.index} UID {uid}; STOP/APPROACH/CLEAR; lamp {lamp}",
                )
            )
    if bad:
        raise FactsError(f"{(path or PATH).name}: " + "; ".join(bad))
    return out


def calibration_ports(path: Path | None = None) -> set[str]:
    """The port IDs of wiring.csv's calibration relays ("C4-OU2-8"): no lamp may be put on one."""
    return {f"C{w.node}-{w.board}-{w.ports[0]}" for w in read(path) if w.kind == "calibration"}


# --- one way: rules -> proposal (devices_generated.csv) -> freeze_wiring.py -> wiring.csv -> device map ------------
# freeze_wiring.py is the only writer of main and upper rows with status wired. Its rows carry the note below, which
# names the control point; that note is how a frozen control point is told from one the rule still proposes for.

FREEZE_NOTE = re.compile(r"frozen from the device map's rule \((?P<cp>[^,()]+), \d{4}-\d{2}-\d{2}\)")
FIELD = 1  # the lower level: kept by hand as built, never frozen
FROZEN_KINDS = ("turnout", "fb", "head")  # the devices whose node, number and pins the build holds


def freeze_note(cp: str, day: str) -> str:
    """The note freeze_wiring.py puts on each row it writes."""
    return f"frozen from the device map's rule ({cp}, {day})"


def frozen_cp(w: Wire) -> str | None:
    """The control point whose freeze wrote this row (from its note), or None."""
    m = FREEZE_NOTE.search(w.notes)
    return m.group("cp") if m else None


class Held(NamedTuple):
    """What wiring.csv holds of main and upper, which the build reads instead of proposing."""

    devices: list[Wire]  # turnout, fb and head rows: node, LCOS number and pins kept (Nodes.freeze)
    detectors: list[Wire]  # detector rows, planned (the owner's pin) or wired (frozen): inputs kept (read_pins)
    cps: frozenset[str]  # the control points frozen: the build proposes no device for them


def held(path: Path | None = None, wires: list[Wire] | None = None) -> Held:
    """The main and upper rows of wiring.csv the build takes as given (`wires`: rows already read)."""
    wires = read(path) if wires is None else wires
    upper = [w for w in wires if w.level != FIELD]
    return Held(
        [w for w in upper if w.kind in FROZEN_KINDS],
        [w for w in upper if w.kind == "detector"],
        frozenset(cp for w in upper if (cp := frozen_cp(w))),
    )


def canonical(rows: list[dict]) -> str:
    """wiring.csv's text as freeze_wiring.py writes it: lower, main, upper in file order, LF lines."""
    order = {"1": 0, "2": 1, "3": 2}
    buf = io.StringIO()
    out = csv.DictWriter(buf, COLUMNS, lineterminator="\n")
    out.writeheader()
    out.writerows(sorted(rows, key=lambda r: order[r["level"]]))
    return buf.getvalue()


def audit(path: Path | None = None) -> list[str]:
    """What shows wiring.csv was changed other than by freeze_wiring.py: a main or upper row wired with no freeze
    note, a frozen control point with a row not wired, or text that is not the form freeze_wiring.py writes.
    (The lower level's rows are kept by hand, as built; main and upper rows still planned are the owner's pins.)"""
    path = path or PATH
    text = path.read_bytes().decode("utf-8")  # as written: line ends and all
    wires = read(path)
    problems = []
    for w in wires:
        if w.level == FIELD or w.kind in LOCAL:  # the lower level's, and a node's own buttons and relays, are by hand
            continue
        who = w.device or "-".join(x for x in (w.switch_a, w.switch_b) if x)
        cp = frozen_cp(w)
        if w.status == "wired" and not cp:
            problems.append(
                f"line {w.line}: main/upper {w.kind} {who} is wired, but no freeze wrote it (make wiring-freeze CP=...)"
            )
        if cp and w.status != "wired":
            problems.append(f"line {w.line}: {w.kind} {who} is of {cp}, which is frozen, but is {w.status}")
    try:
        same = canonical(list(csv.DictReader(io.StringIO(text, newline="")))) == text
    except (ValueError, KeyError, csv.Error):  # a row with fields past the columns
        same = False
    if not same:
        problems.append(
            "the text is not the form freeze_wiring.py writes (columns, LF lines, lower then main then upper)"
        )
    return problems
