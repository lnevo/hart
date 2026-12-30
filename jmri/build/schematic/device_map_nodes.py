"""The LCOS node allocator of the main and upper device map (build_device_map.build): it hands out each node's
turnout, sensor, block and signal inputs and its OU boards' pins, holds the pinned detectors and the frozen devices of
wiring.csv first, and checks the boards once every device is placed. The lower level's nodes are as built
(lcos_nodes.csv level 1) and are never handed out here. A head takes only the pins it lights (hartlib.layout.head_lamps,
from the SML snapshot build_device_map.py reads) and goes on a node of its zone (docs/wiring/README.md, "Digicon heads
and OU boards")."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Literal, NamedTuple

from device_map_inputs import NODES, PINS, UID
from hartlib.layout import railroad
from hartlib.layout import head_lamps, wiring
from hartlib.layout.hand_lists import MastNode
from hartlib.layout.levels import LOWER
from map_error import MapError

Input = Literal["turnout", "block", "signal", "sensor"]  # what a node hands out, each numbered from 0
Pin = tuple[int, int]  # a pinned detector's (node, block input index from 0): read_pins' value


class InputSlot(NamedTuple):
    """An input a node gave out: its slot (the index among the node's inputs of that kind) and the packed LCOS ID."""

    slot: int
    packed: int


class DetectorInput(NamedTuple):
    """A block detector's input: its LCOS node, the block input slot on it, and the packed LCOS ID."""

    node: int
    slot: int
    packed: int


Port = tuple[int, int]  # (5V OU board, pin)


class HeadPlace(NamedTuple):
    """Where one head of a mast is placed: its signal slot on the node, the packed LCOS ID, and its pins in R, Y, G
    order (as many as it lights)."""

    signal: int
    packed: int
    ports: tuple[Port, ...]

    @property
    def text(self) -> str:
        """The pins as a device row's wiring text gives them, a group per board: "OU: 3 Ports: 1,2 | OU: 4 Ports: 1"."""
        groups: dict[int, list[int]] = {}
        for board, pin in self.ports:
            groups.setdefault(board, []).append(pin)
        return " | ".join(f"OU: {b} Ports: {','.join(map(str, ps))}" for b, ps in groups.items())


CAP: dict[Input, int] = {"turnout": 8, "block": 8, "signal": 16, "sensor": 16}
# the input a frozen wiring.csv row of each kind holds
FROZEN_INPUT: dict[wiring.Kind, Input] = {"turnout": "turnout", "fb": "sensor", "head": "signal"}
# DNOU8 boards per node: v85's most was 4; an OU5 goes where a zone needs a board and its nodes have four
MAX_OU = 5
FitMode = Literal["one", "span", "new"]  # one board in use, the node's boards in use together, a new board
LOWER_LEVEL = LOWER  # its nodes are as built (lcos_nodes.csv)


class NoBoardRoom(MapError):
    """The draft plant has no 5V board room left in an area for a mast's heads: the heads wait for the wiring plan
    (HEAD_NOT_WIRED). Any other MapError still stops the build."""


class Nodes:
    """Hands out LCOS UIDs per node, in each area's node order, a device's own level's nodes first. The lower level's
    rows of lcos_nodes.csv are the nodes as built, never handed out or pinned here."""

    def __init__(self, rows: Iterable[railroad.LcosNode]) -> None:
        self.pool: defaultdict[tuple[int, str], list[int]] = defaultdict(list)  # (level, area) -> its nodes
        self.area: dict[int, str] = {}
        self.as_built: set[int] = set()
        for r in rows:
            if r.level == LOWER_LEVEL:
                self.as_built.add(r.node)
            else:
                self.pool[(r.level, r.area)].append(r.node)
                self.area[r.node] = r.area
        # node -> {what: how many are given out or pinned}
        self.used: defaultdict[int, defaultdict[Input, int]] = defaultdict(lambda: defaultdict(int))
        # (node, what) -> the indices given out or pinned
        self.taken: defaultdict[tuple[int, Input], set[int]] = defaultdict(set)
        self.pins: dict[str, Pin] = {}  # block -> (node, index): wiring.csv's main and upper detectors
        # node -> {OU board: the pins its heads use}
        self.boards: defaultdict[int, defaultdict[int, set[int]]] = defaultdict(lambda: defaultdict(set))
        # (kind, device) -> wiring.csv's Wire of a frozen device
        self.frozen: dict[tuple[wiring.Kind, str], wiring.Wire] = {}
        self.turnout_boards: defaultdict[int, set[int]] = defaultdict(set)  # node -> its frozen turnouts' 12V boards
        self.frozen_turnouts: defaultdict[int, set[int]] = defaultdict(set)  # node -> their LCOS numbers
        self.snapshot: Mapping[str, object] | None = None  # sml_resolved.json (use_snapshot); None: 3 pins a head
        self.routes: dict[str, list[tuple[str, str | None]]] = {}  # head_lamps.routes of the snapshot
        self.masts: dict[str, MastNode] = {}
        self.switches: dict[str, int] = {}
        self.turnout_pins: defaultdict[int, set[Port]] = defaultdict(set)
        self.twelve_pins: defaultdict[int, set[Port]] = defaultdict(set)

    def use_snapshot(self, snap: Mapping[str, object], digicon: Iterable[str] | None = None) -> None:
        """Give each head the pins it lights from the SML snapshot `snap` (hartlib.layout.head_lamps.read) from now on;
        `digicon`: the masts signal_coordinator runs, whose disabled pairs still light their heads (None: those with
        a pair the snapshot stores disabled)."""
        self.snapshot = snap
        self.routes = head_lamps.routes(snap, digicon)

    def mast_pins(self, name: str, kind: str, heads: int) -> tuple[int, ...]:
        """The pins of each head of Mast `name` (`kind` its appearance type), top first: 1 pinned red, 2 red and
        yellow, else 3 (hartlib.layout.head_lamps.mast_pins); 3 each with no snapshot."""
        if self.snapshot is None:
            return (head_lamps.FULL,) * heads
        return head_lamps.mast_pins(self.snapshot, f"Mast {name}", kind, heads, self.routes)

    def pin(self, pins: Mapping[str, Pin]) -> None:
        """Hold each pinned detector's input (read_pins: {block: (node, input index)}) before any other is given out,
        so the rule never hands it to another block."""
        known = {n for nodes in self.pool.values() for n in nodes}
        for block, (node, k) in sorted(pins.items()):
            if node not in known:
                raise MapError(f"{PINS.name}: {block} is pinned to node {node}, which {NODES.name} does not list")
            self.taken[(node, "block")].add(k)
            self.used[node]["block"] += 1
        self.pins = dict(pins)

    def freeze(self, wires: Iterable[wiring.Wire]) -> None:
        """Hold the node, LCOS number and pins of each frozen device (wiring.csv's turnout, fb and head rows of levels
        2 and 3: a control point wired and frozen, freeze_wiring.py; the lower level's as built) before any other is
        given out, so the rule hands them to nothing else and gives the device the same values again (take_frozen).
        MapError on a node lcos_nodes.csv does not list for the row's level, or a row with no LCOS number."""
        known = {n for nodes in self.pool.values() for n in nodes}
        for w in wires:
            on_lower_level = w.level == LOWER_LEVEL
            if w.node not in (self.as_built if on_lower_level else known):
                raise MapError(
                    f"{PINS.name} line {w.line}: {w.device} is on node {w.node}, which {NODES.name} does "
                    f"not list for {'the lower level' if on_lower_level else 'main or upper'}"
                )
            if w.index is None:
                raise MapError(f"{PINS.name} line {w.line}: {w.device} has no LCOS number to freeze")
            what = FROZEN_INPUT[w.kind]
            self.taken[(w.node, what)].add(w.index)
            self.used[w.node][what] += 1
            if w.kind == "head":  # its pins, on one board or two
                for board, port in w.pins:
                    self.boards[w.node][int(board[2:])].add(port)
            elif w.kind == "turnout":
                self.turnout_boards[w.node].add(int(w.board[2:]))
                self.turnout_pins[w.node].update((int(b[2:]), p) for b, p in w.pins)
                self.frozen_turnouts[w.node].add(w.index)
            self.frozen[(w.kind, w.device)] = w

    def take_frozen(self, kind: wiring.Kind, device: str) -> wiring.Wire | None:
        """wiring.csv's Wire of a frozen device, once; None when it is not frozen."""
        return self.frozen.pop((kind, device), None)

    def check_frozen(self) -> None:
        """Stop when a frozen row names a device the map does not give (a stale or misspelt row)."""
        if self.frozen:
            raise MapError(
                f"{PINS.name}: frozen rows for devices the device map does not give: "
                f"{sorted(f'{k} {d}' for k, d in self.frozen)}"
            )

    def room(self, node: int, what: Input, n: int = 1) -> bool:
        """Whether `node` has `n` more inputs of `what` to give."""
        return self.used[node][what] + n <= CAP[what]

    def lower_level(self, level: int) -> None:
        """MapError when `level` is the lower level's, whose nodes are never handed out."""
        if level == LOWER_LEVEL:
            raise MapError(
                f"level {level} is the lower level: its nodes in {NODES.name} are as built, and the rule hands none out"
            )

    def pick(self, level: int, area: str, what: Input, n: int = 1, prefer: Sequence[int] = ()) -> int:
        """The first node with room for `n` of `what`: those of `prefer`, then the zone's (zone()) in their order.
        MapError when none has room, or on the lower level."""
        self.lower_level(level)
        for node in list(prefer) + self.zone(level, area):
            if self.room(node, what, n):
                return node
        raise MapError(f"level {level} {area}: no LCOS node left with room for {n} {what}(s); add one to {NODES.name}")

    def take(self, node: int, what: Input) -> InputSlot:
        """The node's lowest free index of `what` (one a pin holds is not free), and its packed id. A turnout's index
        is its board (index // 4 + 1, assign_ports): one on a board a frozen head is on is not free."""
        heads = {b for b, used in self.boards[node].items() if used}
        k = next(
            (
                i
                for i in range(CAP[what])
                if i not in self.taken[(node, what)] and not (what == "turnout" and i // 4 + 1 in heads)
            ),
            None,
        )
        if k is None:
            raise MapError(f"node {node}: no {what} left (frozen heads in wiring.csv hold boards {sorted(heads)})")
        self.taken[(node, what)].add(k)
        self.used[node][what] += 1
        return InputSlot(k, node * 100 + UID[what] + k)

    def take_pinned(self, block: str) -> DetectorInput | None:
        """The input of `block`'s pinned detector, once; None when it has no pin."""
        if block not in self.pins:
            return None
        node, k = self.pins.pop(block)
        return DetectorInput(node, k, node * 100 + UID["block"] + k)

    def detector(self, block: str, level: int, area: str, prefer: int, pin_level: dict[str, int]) -> DetectorInput:
        """The input of `block`'s detector: its pin, else the next free block input of the node `pick`
        gives (`prefer` first). MapError on a pin of another level (`pin_level`: {block: level} of the pins)."""
        pinned = self.pinned(block, level, pin_level)
        if pinned:
            return pinned
        node = self.pick(level, area, "block", prefer=[prefer])
        return DetectorInput(node, *self.take(node, "block"))

    def pinned(self, block: str, level: int, pin_level: dict[str, int]) -> DetectorInput | None:
        pinned = self.take_pinned(block)
        if pinned and pin_level.get(block, level) != level:
            raise MapError(f"{PINS.name}: {block} is a level {level} block, not level {pin_level[block]}")
        return pinned

    def check_pins(self) -> None:
        """Stop when a pin names a block the map has no detector row for (a stale or misspelt pin)."""
        if self.pins:
            raise MapError(f"{PINS.name}: pins for blocks the device map gives no detector: {sorted(self.pins)}")

    # 5V boards for heads, after the node's 12V turnout boards (call once every turnout and detector is placed)
    def twelve(self, node: int) -> set[int]:
        """The node's turnout boards (12V): the rule's turnouts' (index // 4 + 1, assign_ports) and the frozen
        turnouts' own boards."""
        rule = {k // 4 + 1 for k in self.taken[(node, "turnout")] if k not in self.frozen_turnouts[node]}
        return rule | self.turnout_boards[node]

    def n12(self, node: int) -> int:
        """The node's last 12V board, the highest a turnout is on (0 with none): the rule's heads go after it."""
        return max(self.twelve(node), default=0)

    def _free(self, node: int, board: int) -> list[int]:
        """The pins of one 5V OU board a head may use: all eight but those taken, and pin 8 of the first 5V board on a
        node with detectors (its calibration relay)."""
        cal = board == self.n12(node) + 1 and self.used[node]["block"]
        return [p for p in range(1, 9) if p not in self.boards[node][board] and not (cal and p == 8)]

    def five_volt(self, node: int) -> list[int]:
        """The node's 5V boards with a head on them, in board order."""
        return sorted(b for b, used in self.boards[node].items() if used and b > self.n12(node))

    def in_use(self, node: int) -> list[int]:
        """The node's 5V boards in use: those with a head, and on a node with detectors the first after its 12V boards
        (its calibration relay's)."""
        cal = {self.n12(node) + 1} if self.used[node]["block"] else set()
        return sorted(set(self.five_volt(node)) | cal)

    def _fit(self, node: int, pins: int, mode: FitMode) -> list[Port] | None:
        """`pins` free pins on the node, or None: on one board in use (a run of consecutive pins first, else its
        lowest free ones), across the boards in use in board order ("span"), or on the lowest 5V board not in use
        ("new", while the node has OU room): a gap below frozen heads' boards first, so freezing a control point
        moves no other head."""
        if mode == "new":
            board = next((b for b in range(self.n12(node) + 1, MAX_OU + 1) if b not in self.in_use(node)), MAX_OU + 1)
            return [(board, p) for p in range(1, pins + 1)] if board <= MAX_OU else None
        free = [(b, p) for b in self.in_use(node) for p in self._free(node, b)]
        if mode == "span":
            return free[:pins] if len(free) >= pins else None
        for board in self.in_use(node):
            mine = [p for b, p in free if b == board]
            run = next((f for f in mine if all(f + i in mine for i in range(pins))), None)
            if run is not None:
                return [(board, run + i) for i in range(pins)]
        for board in self.in_use(node):
            mine = [p for b, p in free if b == board]
            if len(mine) >= pins:
                return [(board, p) for p in mine[:pins]]
        return None

    def zone(self, level: int, area: str) -> list[int]:
        """The nodes a head of `level` and `area` may go on: the area's nodes, the level's first, its zone (ruling 19)."""
        self.lower_level(level)
        others = [n for (lv, a), ns in sorted(self.pool.items()) if a == area and lv != level for n in ns]
        return list(self.pool[(level, area)]) + others

    def use_switches(self, switches: Mapping[str, int]) -> None:
        bad = sorted(f"Switch {s} on {n}" for s, n in switches.items() if n not in self.area)
        if bad:
            raise MapError(f"switch_nodes.csv: {', '.join(bad)}, a node {NODES.name} does not list for main or upper")
        self.switches = dict(switches)

    def switch_node(self, s: str, area: str) -> int | None:
        node = self.switches.get(s)
        if node is not None and self.area[node] != area:
            raise MapError(f"switch_nodes.csv (ruling 19): Switch {s} on node {node} is off its zone, {area}")
        return node

    def use_masts(self, masts: Mapping[str, MastNode]) -> None:
        known = {n for nodes in self.pool.values() for n in nodes}
        bad = sorted(f"{m} on {v.node}" for m, v in masts.items() if v.node not in known)
        if bad:
            raise MapError(f"mast_nodes.csv: {', '.join(bad)}, a node {NODES.name} does not list for main or upper")
        self.masts = dict(masts)

    def check_homes(self, rows: Iterable[Mapping[str, object]], cp_of: Mapping[str, str]) -> None:
        zone = self.area
        turnout = {
            str(r["user_name"]): int(str(r["node"]))
            for r in rows
            if r["layer"] == "turnout" and r["role"] == "turnout" and r["node"]
        }
        cp_nodes: defaultdict[str, set[int]] = defaultdict(set)
        for s, cp in cp_of.items():
            if f"Switch {s}" in turnout:
                cp_nodes[cp].add(turnout[f"Switch {s}"])
        bad: list[str] = []
        on: defaultdict[str, set[int]] = defaultdict(set)
        for r in rows:
            mast = self.masts.get(str(r["id"])) if r["layer"] == "mast" else None
            if mast is None:
                continue
            sw = str(r["switch"] or "")
            homes = {turnout[f"Switch {sw}"]} if f"Switch {sw}" in turnout else set() if sw else cp_nodes[str(r["cp"])]
            if sw:
                on[sw].add(mast.node)
            if not homes:
                bad.append(f"{r['id']} has no home node")
            elif zone.get(mast.node) not in {zone.get(h) for h in homes}:
                bad.append(f"{r['id']} on node {mast.node} is off its home's zone (node {min(homes)})")
            elif mast.node not in homes and not mast.notes:
                bad.append(f"{r['id']} on node {mast.node} is off its home node {min(homes)} with no notes")
        bad += [
            f"Switch {s}'s masts are on nodes {', '.join(map(str, sorted(ns)))}" for s, ns in on.items() if len(ns) > 1
        ]
        if bad:
            raise MapError(f"mast_nodes.csv (ruling 19): {'; '.join(bad)}")

    def _twelve_fit(self, node: int, pins: int) -> list[Port] | None:
        for board in sorted(self.twelve(node)):
            rule = {
                2 * (k % 4) + d
                for k in self.taken[(node, "turnout")] - self.frozen_turnouts[node]
                if k // 4 + 1 == board
                for d in (1, 2)
            }
            used = rule | {p for b, p in self.turnout_pins[node] if b == board} | self.boards[node][board]
            free = [p for p in range(1, 9) if p not in used]
            run = next((f for f in free if all(f + i in free for i in range(pins))), None)
            if run is not None:
                return [(board, run + i) for i in range(pins)]
        return None

    def place_mast(
        self, level: int, area: str, pins: Sequence[int], prefer: Sequence[int] = (), mast: str = ""
    ) -> tuple[int, list[HeadPlace]]:
        """The node and each head's place for a mast whose heads take `pins` pins each, top first. The nodes are
        those of `prefer`, then the zone's (zone()); each needs signal inputs for every head. One board in use on any
        of them first (a board is added only where the zone needs it), then one new board, and only when no node has
        OU room left a node's boards in use together: a mast stays on one board where it fits, otherwise spans boards
        of one node, never two nodes. NoBoardRoom when no node of the zone has room; MapError on the lower level."""
        self.lower_level(level)
        listed = self.masts.get(mast)
        if listed and listed.twelve:
            ports = self._twelve_fit(listed.node, sum(pins)) if self.room(listed.node, "signal", len(pins)) else None
            if not ports:
                raise NoBoardRoom(f"{mast}: node {listed.node} has no run of {sum(pins)} free pins on a 12V board")
            self.twelve_pins[listed.node].update(ports)
            return listed.node, self._take_ports(listed.node, pins, ports)
        nodes = [listed.node] if listed else list(dict.fromkeys([*prefer, *self.zone(level, area)]))
        for mode in ("one", "new", "span"):
            for node in nodes:
                ports = self._fit(node, sum(pins), mode) if self.room(node, "signal", len(pins)) else None
                if ports:
                    return node, self._take_ports(node, pins, ports)
        if listed:
            raise NoBoardRoom(f"{mast}: node {listed.node} has no board room for {sum(pins)} pins")
        raise NoBoardRoom(
            f"level {level} {area}: no LCOS node of the zone has board room for a mast of "
            f"{sum(pins)} pins; raise MAX_OU or add a node to {NODES.name}"
        )

    def _take_ports(self, node: int, pins: Sequence[int], ports: Sequence[Port]) -> list[HeadPlace]:
        """Give each head its signal input and its share of `ports`, in order."""
        out, at = [], 0
        for n in pins:
            k, packed = self.take(node, "signal")
            out.append(HeadPlace(k, packed, tuple(ports[at : at + n])))
            at += n
        for board, pin in ports:
            self.boards[node][board].add(pin)
        return out

    def check_boards(self) -> None:
        """A node with detectors needs a 5V board for the calibration pin; no node may need more than MAX_OU; no head
        is on a 12V board, or on a detector node's calibration relay pin (pin 8 of its first 5V board)."""
        for node, boards in self.boards.items():
            n12 = self.n12(node)
            on12 = sorted(
                b
                for b, used in boards.items()
                if b in self.twelve(node) and used - {p for bb, p in self.twelve_pins[node] if bb == b}
            )
            if on12:
                raise MapError(
                    f"node {node}: heads on OU{', OU'.join(map(str, on12))}, a 12V board a turnout is on; "
                    "move the frozen head or turnout in wiring.csv"
                )
            if self.used[node]["block"] and 8 in boards.get(n12 + 1, set()):
                raise MapError(
                    f"node {node}: a head is on OU{n12 + 1}-8, the calibration relay's pin of a node with "
                    "detectors; move it in wiring.csv"
                )
        for node in self.boards:
            high = max(self.five_volt(node), default=0)
            if high > MAX_OU:
                raise MapError(
                    f"node {node}: a head is on OU{high}; a node has boards OU1 to OU{MAX_OU} at most; "
                    "move the frozen head in wiring.csv"
                )
        for node, used in self.used.items():
            five = max(len(self.five_volt(node)), 1 if used["block"] else 0)
            if self.n12(node) + five > MAX_OU:
                raise MapError(f"node {node} needs {self.n12(node) + five} DNOU8 boards; the limit is {MAX_OU}")
