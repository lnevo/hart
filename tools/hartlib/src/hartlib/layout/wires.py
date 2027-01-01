"""One device of wiring.csv as a Wire, its kinds, columns and ids (hartlib.layout.wiring has the file's rules)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, NamedTuple, get_args

from . import lcos_nodes
from .device_ids import HEAD_PLACES
from .levels import Level
from .railroad_facts import LOWER_LEVEL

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
FIELD = 1  # the lower level: kept by hand as built, never frozen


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
    if r["level"] == LOWER_LEVEL:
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
    if r["level"] != LOWER_LEVEL or ident != want:
        raise ValueError(f"{at}: a spare input is a lower level detector's, with the id {want}, not {ident!r}")


def own_id(r: Mapping[str, str], node_id: str, index: int | None, at: str = "") -> str:
    """The row's device ID: its id cell, or "" when the cell is the row's own id (a button's, relay's or calibration
    relay's, a main or upper track detector's, a lower level spare input's; hartlib.layout.wiring's module text).
    ValueError naming `at` on an empty id or an own id not in its form."""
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
