"""One row of wiring.csv, checked, as hartlib.layout.wiring.read takes it: docs/wiring/README.md."""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, cast

from . import lcos_nodes, permanent_numbers, wiring
from .device_ids import HEAD_PLACES
from .levels import ALL_TEXTS, Level, either
from .railroad_facts import LOWER_LEVEL, FactsError
from .wiring import LOCAL, Kind, Wire

if TYPE_CHECKING:
    from . import devices as devices_mod


class LoadFailed(FactsError):
    """The device master or field file did not load: read() stops once with its message, not once per row."""


class BadRow(Exception):
    """One row's problem: read() collects its message and goes on to the next row."""


class Row(NamedTuple):
    """One row as the checks see it: its stripped cells by column, and `keyed` when its track's switches name it."""

    cells: Mapping[str, str]
    line: int
    kind: Kind
    keyed: bool

    @property
    def at(self) -> str:
        return f"line {self.line}"

    @property
    def level(self) -> Level:
        return int(self.cells["level"])


GENERATED_NAMES = ((re.compile(r"switch:(\d+)"), "Switch {}"), (re.compile(r"fb:(\d+):([NR])"), "FB Switch {} {}"))


class Names:
    """How read() names a row's id: `given` ({(level, id): user name}) when the caller passes one; else a lower level
    device by its field row's user name, or for a turnout or feedback row with none (or no field row) the name its id
    gives (Switch <n>, FB Switch <n> N), from the field file alone (any other device with no field row, a head the
    mast rule names, by the merged view) (`files`' field file, else the one beside the wiring file, else the
    repo's: a lower level builder reads the owner's cells there and never its own last output, ADR-029); any other
    level's by the merged view (`files`, else names_beside). Each file is read once, and only when a row needs it."""

    def __init__(
        self,
        path: Path,
        given: Mapping[tuple[str, str], str] | None,
        files: devices_mod.Files | None = None,
        levels: Iterable[int | str] | None = None,
    ) -> None:
        self.path, self.given, self.files = path, given, files
        self.wanted = None if levels is None else {str(lv) for lv in levels}
        self.field: dict[tuple[str, str], str] | None = None
        self.merged: Mapping[tuple[str, str], str] | None = None
        self.unloaded = ""  # why the merged view did not load, for a lower level row
        self._plan: set[str] | None = None

    def plan_switches(self) -> set[str]:
        """The switch numbers of the lower level plan graph (track_names.plan_switches): the schematic folder beside the
        wiring file when it has the plan, else the repo's. Read once, only when a row needs it."""
        if self._plan is None:
            from . import layer_files, track_names

            beside = Path(self.path).parent / "schematic"
            folder = beside if (beside / track_names.PLAN_GRAPHS["lower"]).is_file() else track_names.SCHEMATIC
            try:
                self._plan = set(
                    track_names.plan_switches("lower", layer_files.read("plan_overrides", "lower", folder), folder)
                )
            except (track_names.TrackNameError, layer_files.LayerFileError) as exc:
                raise LoadFailed(str(exc)) from exc
        return self._plan

    def _field_names(self) -> dict[tuple[str, str], str]:
        if self.field is None:
            from . import devices

            files = self.files
            if files is None:
                data = Path(self.path).parent
                files = devices.Files.under(data) if (data / devices.FIELD_FILE).is_file() else None
            try:
                index = devices.field_index(files)
            except FactsError as exc:
                raise LoadFailed(str(exc)) from exc
            self.field = {(k[0], k[1]): r["user_name"] for k, r in index.items()}
        return self.field

    def _generated_name(self, level: str, ident: str, named: bool, where: str) -> str:
        for pattern, form in GENERATED_NAMES:
            m = pattern.fullmatch(ident)
            if m:
                if not named and m.group(1) not in self.plan_switches():
                    raise FactsError(
                        f"{where}: {ident} is no level {level} device of the device master (the "
                        f"lower level plan has no switch {m.group(1)}: the ID is mistyped, or a new "
                        "export dropped it)"
                    )
                return form.format(*m.groups())
        return ""

    def _lower_level_name(self, level: str, ident: str, where: str) -> str:
        from . import devices

        name = self._field_names().get((level, ident))
        if name:
            return name
        # a turnout or feedback with no owner's name (no field row, or one with no user_name): the name its id
        # gives (a lower level device needs no field row)
        generated = self._generated_name(level, ident, name is not None, where)
        if not generated and name is not None:
            raise FactsError(f"{where}: {ident}'s row in {devices.FIELD_FILE} has no user_name: give it its name")
        return generated

    def _merged_names(self, level: str) -> Mapping[tuple[str, str], str]:
        if self.merged is None:
            from . import devices

            try:
                self.merged = (
                    devices.user_names(self.files) if self.files is not None else wiring.names_beside(self.path)
                )
            except FactsError as exc:
                if level != LOWER_LEVEL:
                    raise LoadFailed(str(exc)) from exc
                self.merged = {}
                self.unloaded = str(exc)
        return self.merged

    def __call__(self, level: str, ident: str, where: str) -> str:
        from . import devices

        if self.given is not None:
            return devices.name_of(self.given, level, ident, where)
        if level == LOWER_LEVEL:
            name = self._lower_level_name(level, ident, where)
            if name:
                return name
            # no field row (a lower level head or mast the mast rule names, a detector): the merged view; when that does
            # not load either (a field row taken out or moved to another id), the row stays unnamed and the lower level
            # builder, which finds it by id, says what is missing
        merged = self._merged_names(level)
        if level == LOWER_LEVEL and self.unloaded:
            return ""
        return devices.name_of(merged or {}, level, ident, where)

    def of_row(self, row: Row) -> tuple[str, str]:
        """(device, mast): the row's user name from the name store and, for a wired lower level head, its mast's."""
        r, kind, at, where = row.cells, row.kind, row.at, self.path.name
        ident = r["id"]
        device, mast = r["device"], ""
        if kind == "head" and ident and ident.rsplit(":", 1)[-1] not in HEAD_PLACES:
            raise BadRow(f"{at}: a head's id is its mast's id and its place ({', '.join(HEAD_PLACES)}), not {ident!r}")
        if ident and (self.wanted is None or r["level"] in self.wanted):
            try:
                device = self(r["level"], ident[len("det:") :] if kind == "detector" else ident, f"{where} {at}")
                if kind == "head" and row.level == wiring.FIELD:  # a wired head's mast: digicon_rows, wired_heads
                    mast = self(r["level"], ident.rsplit(":", 1)[0], f"{where} {at}")
            except LoadFailed:
                raise
            except FactsError as exc:
                raise BadRow(str(exc).removeprefix(f"{where} ")) from exc
        return device, mast


class _Numbers(NamedTuple):
    """A row's node, LCOS index and pins as numbers (_numbers)."""

    node: int
    lcos: int | None  # the LCOS index (None for a button, relay or calibration relay)
    ports: tuple[int, ...]
    boards: tuple[str, ...]
    spans: tuple[re.Match[str] | None, ...]  # each port's "OU<n>-<pin>" match, None for a pin on the row's board


def with_ids(rows: Iterable[dict[Any, Any]], path: Path) -> list[dict[Any, Any]]:
    """The rows of the wiring file `path`, each with the ID its device has now (permanent_numbers.id_now)."""
    numbers = permanent_numbers.read(permanent_numbers.beside(path.parent))
    layer = {"detector": "occupancy"}
    try:
        return [
            {**r, "id": permanent_numbers.id_now(r, numbers, layer.get(r["kind"], r["kind"]), "", f"line {line}")}
            for line, r in enumerate(rows, 2)
        ]
    except FactsError as exc:
        raise FactsError(f"{path.name}: {exc}") from exc


def read_rows(path: Path) -> list[dict[str | None, Any]]:
    # csv.DictReader's rows: Any, as a None key holds a long row's extra fields (a list), every other key a str
    """wiring.csv's rows as csv reads them, joined (with_ids), after its header is checked against COLUMNS."""
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            rows, header = list(reader), reader.fieldnames or []
    except OSError as exc:
        raise FactsError(f"cannot read {path.name}: {exc}") from exc
    if list(header) != wiring.COLUMNS:
        raise FactsError(f"{path.name}: columns {list(header)}, not {wiring.COLUMNS}")
    return with_ids(rows, Path(path))


def _check_words(r: Mapping[str, str], at: str) -> None:
    if r["level"] not in ALL_TEXTS:
        raise BadRow(f"{at}: level is {either()}, not {r['level']!r}")
    if r["kind"] not in wiring.KINDS:
        raise BadRow(f"{at}: kind is one of {', '.join(wiring.KINDS)}, not {r['kind']!r}")
    if r["status"] not in wiring.STATUSES:
        raise BadRow(f"{at}: status is wired or planned, not {r['status']!r}")


def _numbers(row: Row, node: int) -> _Numbers:
    """The row's node address (given), index and pins, each a number in its kind's range."""
    r, kind, at = row.cells, row.kind, row.at
    try:
        index = None if kind in LOCAL and not r["index"] else int(r["index"])
        items = [p.strip() for p in r["ports"].split(",")] if r["ports"] else []
        spans = tuple(wiring.OWN_BOARD.fullmatch(p) for p in items)
        odd = [p for p, m in zip(items, spans) if not m and not p.isdigit()]
        if odd:
            raise BadRow(f"{at}: port {odd[0]!r} is a pin 1 to 8, or a pin on another board as OU<1-9>-<1-8>")
        ports = tuple(int(m.group(2)) if m else int(p) for p, m in zip(items, spans))
        boards = tuple(m.group(1) if m else r["board"] for m in spans)
    except ValueError as exc:
        raise BadRow(f"{at}: index and ports are numbers") from exc
    if any(spans) and kind != "head":
        raise BadRow(f"{at}: only a head's pins may span two boards; a {kind} is on its board alone")
    low = 1 if kind == "detector" else 0
    if kind in LOCAL:
        if index is not None:
            raise BadRow(f"{at}: a {kind} has no JMRI device, so no index")
    elif index is None or not low <= index < low + wiring.CAP[kind]:
        raise BadRow(f"{at}: a {kind}'s index is {low} to {low + wiring.CAP[kind] - 1}, not {index}")
    return _Numbers(node, index, ports, boards, spans)


def _check_naming(row: Row) -> None:
    """A local device has a label and nothing else; any other is named by its id, which starts with its kind's
    prefix."""
    r, kind, at = row.cells, row.kind, row.at
    ident = r["id"]
    if kind in LOCAL:
        if ident or row.keyed or not r["device"]:
            raise BadRow(f"{at}: a {kind} has no JMRI device, so no id or switches: give its label in device")
    elif r["device"]:
        raise BadRow(
            f"{at}: a {kind} is named by its id, not device (device is a button's, relay's or calibration "
            "relay's label)"
        )
    elif ident and not ident.startswith(wiring.ID_PREFIX[kind]):
        raise BadRow(f"{at}: a {kind}'s id starts {wiring.ID_PREFIX[kind]}, not {ident!r}")


def _check_detector(row: Row, nums: _Numbers) -> None:
    r, at = row.cells, row.at
    if r["board"] or nums.ports:
        raise BadRow(f"{at}: a detector has no board or ports (its input is its index)")
    if row.keyed and r["level"] == LOWER_LEVEL:
        raise BadRow(f"{at}: a lower level detector is named by its block's id alone, not by switches")
    if row.keyed and r["id"]:
        raise BadRow(f"{at}: a detector is named by its id or, on main and upper, by its switches, not both")


def _check_board(row: Row) -> None:
    r, kind, at = row.cells, row.kind, row.at
    m = wiring.BOARD.match(r["board"])
    want = wiring.LCOS[kind]
    if row.keyed:
        raise BadRow(f"{at}: a {kind} is named by its id alone")
    if kind not in LOCAL and not r["id"]:
        raise BadRow(f"{at}: a {kind} needs its id")
    if not m or m.group(1) != want.board:
        raise BadRow(
            f"{at}: a {kind} lands on an {want.board} board ({want.board}1 to {want.board}4), not {r['board']!r}"
        )


def _check_spans(row: Row, nums: _Numbers) -> None:
    r, at = row.cells, row.at
    spans, boards = nums.spans, nums.boards
    if spans and spans[0]:
        raise BadRow(
            f"{at}: the first pin {r['ports'].split(',')[0].strip()} is on the row's board {r['board']}: "
            "give it as a pin alone"
        )
    if any(s and s.group(1) == r["board"] for s in spans):
        raise BadRow(f"{at}: a pin on the row's own board {r['board']} is given as a pin alone, not {r['board']}-<pin>")
    if len(set(boards)) > 2:
        raise BadRow(f"{at}: a head spans at most two boards, not {', '.join(sorted(set(boards)))}")
    if any(boards[j] == r["board"] and boards[j - 1] != r["board"] for j in range(1, len(boards))):
        raise BadRow(f"{at}: a head's pins on {r['board']} come first, then those on the other board")


def _check_port_count(row: Row, nums: _Numbers) -> None:
    kind, ports, want = row.kind, nums.ports, wiring.LCOS[row.kind]
    # A head takes one port per lamp it lights: 1 to 3 (the main and upper heads, hartlib.layout.head_lamps).
    fits = 1 <= len(ports) <= want.ports if kind == "head" else len(ports) == want.ports
    if not fits or not all(1 <= p <= 8 for p in ports):
        took = f"1 to {want.ports}" if kind == "head" else f"{want.ports}"
        raise BadRow(f"{row.at}: a {kind} takes {took} port(s) of 1 to 8, not {row.cells['ports']!r}")


def _check_pins(row: Row, nums: _Numbers) -> None:
    if row.kind == "detector":
        _check_detector(row, nums)
        return
    _check_board(row)
    _check_spans(row, nums)
    _check_port_count(row, nums)


class Claims:
    """Who holds each device name, LCOS number and pin so far: a second row on one is refused."""

    def __init__(self) -> None:
        self.names: dict[tuple[int, str, str], int] = {}
        self.numbers: dict[tuple[int, str, int | None], int] = {}
        self.pins: dict[tuple[int, str, int], int] = {}

    def claim(self, row: Row, name: str, nums: _Numbers) -> None:
        """Record the row's name, number and pins; BadRow when another row holds one, and nothing is recorded."""
        line, level, kind, at = row.line, row.level, row.kind, row.at
        if name and (level, kind, name) in self.names:
            raise BadRow(f"{at}: {kind} {name} is line {self.names[level, kind, name]}'s as well")
        number = (nums.node, wiring.LCOS[kind].word, nums.lcos)
        if kind not in LOCAL and number in self.numbers:
            raise BadRow(
                f"{at}: node {nums.node} {wiring.LCOS[kind].word} {nums.lcos} is line {self.numbers[number]}'s as well"
            )
        own = list(zip(nums.boards, nums.ports))
        if len(set(own)) != len(own):
            raise BadRow(f"{at}: a pin is given twice ({row.cells['ports']})")
        taken = [(b, p) for b, p in own if (nums.node, b, p) in self.pins]
        if taken:
            raise BadRow(
                f"{at}: node {nums.node} "
                + ", ".join(f"{b}-{p} is line {self.pins[nums.node, b, p]}'s" for b, p in taken)
            )
        if name:
            self.names[level, kind, name] = line
        if kind not in LOCAL:
            self.numbers[number] = line
        for b, p in own:
            self.pins[nums.node, b, p] = line


@dataclass(frozen=True)
class Reading:
    """What one read's rows share: the name store, {node_id: address} and what the rows so far hold."""

    names: Names
    nodes: Mapping[str, int]
    claims: Claims = field(default_factory=Claims)

    def wire(self, raw: Mapping[str | None, object], line: int) -> Wire:
        """One csv row as a checked Wire; BadRow naming its line otherwise."""
        at = f"line {line}"
        if None in raw:
            raise BadRow(f"{at}: more fields than columns")
        r = {str(k): str(v or "").strip() for k, v in raw.items()}
        _check_words(r, at)
        row = Row(r, line, cast(Kind, r["kind"]), wiring.named_by_switches(r))
        try:
            nums = _numbers(row, lcos_nodes.address_of(self.nodes, r["node"], at))
            ident = wiring.own_id(r, r["node"], nums.lcos, at)
        except ValueError as exc:
            raise BadRow(str(exc)) from exc
        row_id = r["id"]
        row = row._replace(cells={**r, "id": ident})  # the checks below see the device's ID ("" for an own id)
        _check_naming(row)
        _check_pins(row, nums)
        device, mast = self.names.of_row(row)
        self.claims.claim(row, row_id, nums)
        return Wire(
            line,
            row.level,
            row.kind,
            device,
            r["switch_a"],
            r["switch_b"],
            r["parallel"],
            r["half"],
            nums.node,
            nums.lcos,
            r["board"],
            nums.ports,
            r["status"],
            r["notes"],
            nums.boards,
            ident,
            mast,
            row_id,
        )
