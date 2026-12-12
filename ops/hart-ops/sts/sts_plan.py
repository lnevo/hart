"""The plan half of sts_push.py: the changes that bring a snapshot of an STS stack to the masters.

Everything here is read-only: it reads a snapshot folder and the master CSVs and returns a Plan, or prints one.
The writes and the stack checks are in sts_push.py. The caller puts this folder on sys.path, as sts_push.py does.
"""

from __future__ import annotations

import csv
import json
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

import sts_snapshot

NO_ROUTE = "no API route"
EDITOR, ADMIN = "editor", "admin"
# Master column -> API field, per kind. The location code and station need their own handling.
LOCATION_FIELDS = ("track", "spot", "rpt_station", "color", "remarks")
SHIPMENT_TEXT = (
    "description",
    "commodity",
    "car_code",
    "loading_location",
    "unloading_location",
    "special_instructions",
    "remarks",
)
SHIPMENT_INTS = ("min_interval", "max_interval", "min_amount", "max_amount")
SHIPMENT_NINTS = ("min_load_time", "max_load_time", "min_unload_time", "max_unload_time")
# The order apply sends in: a shipment create or PATCH may name a commodity or location created before it.
SEND_ORDER = (
    ("commodities", "create"),
    ("locations", "create"),
    ("locations", "update"),
    ("shipments", "create"),
    ("shipments", "update"),
    ("jobs", "update"),
    ("stations", "update"),
    ("shipments", "retire"),
    ("locations", "retire"),
)


class PushError(RuntimeError):
    """The push cannot run; the message says why."""


class FieldDiff(NamedTuple):
    column: str
    sts: str
    master: str


class NotCompared(NamedTuple):
    kind: str
    columns: list[str]


@dataclass
class Change:
    kind: str
    key: str
    action: str  # create, update, retire
    fields: list[FieldDiff] = field(default_factory=list)
    method: str = ""
    path: str = ""
    body: dict[str, Any] = field(default_factory=dict)
    blocked: str = ""  # why it is not sent; blank: it is sent
    needs: list[tuple[str, str]] = field(default_factory=list)  # (kind, code) this change needs created first
    route: str = ""  # the path as the stack's openapi.json lists it
    role: str = EDITOR  # the token role the write is sent with

    def send(self, method: str, route: str, path: str, body: dict[str, Any], role: str = EDITOR) -> Change:
        self.method, self.route, self.path, self.body, self.role = method, route, path, body, role
        return self

    @property
    def sendable(self) -> bool:
        return not self.blocked and bool(self.method)


@dataclass
class Plan:
    header: str
    changes: list[Change]
    not_compared: list[NotCompared]

    def sendable(self) -> list[Change]:
        return sorted((c for c in self.changes if c.sendable), key=lambda c: SEND_ORDER.index((c.kind, c.action)))


def whole(column: str, text: str) -> int:
    """A master number as the whole number the API takes; a ValueError naming the column when it is not one."""
    try:
        value = float(text)
        if value == int(value):
            return int(value)
    except (ValueError, OverflowError):
        pass
    raise ValueError(f"{column} {text!r}")


def digits_only(code: str) -> str:
    """The reason a create is not sent when STS would refuse its code (it reads a code of digits as an id)."""
    return f"the code {code!r} is only digits, which STS refuses" if code.isdigit() else ""


def read_master(path: Path, key: str) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return {(r.get(key) or "").strip(): r for r in csv.DictReader(handle)}


def location_create(code: str, row: dict[str, str], stations: set[str]) -> Change:
    change = Change("locations", code, "create")
    station = (row.get("station_name") or "").strip()
    change.blocked = digits_only(code)
    if change.blocked:
        return change
    if station not in stations:
        change.blocked = f"{NO_ROUTE}: station {station!r} is not in STS and stations have no create route"
        return change
    return change.send(
        "POST",
        "/locations",
        "/locations",
        {"code": code, "station": station, **{c: row.get(c) or "" for c in LOCATION_FIELDS}},
    )


def location_update(code: str, row: dict[str, str], cols: list[str], stations: set[str], ref: dict[str, Any]) -> Change:
    """PATCH /locations/{id} (admin) with the master's value of each column that differs."""
    change = Change("locations", code, "update")
    body: dict[str, Any] = {}
    for col in cols:
        if col == "station_name":
            station = (row.get(col) or "").strip()
            if station not in stations:
                change.blocked = f"{NO_ROUTE}: station {station!r} is not in STS and stations have no create route"
                return change
            body["station"] = station
        elif col in LOCATION_FIELDS:
            body[col] = row.get(col) or ""
        else:
            change.blocked = f"{NO_ROUTE} (location {col})"
            return change
    return change.send("PATCH", "/locations/{location}", f"/locations/{ref['location_ids'][code]}", body, ADMIN)


def station_update(name: str, row: dict[str, str], cols: list[str], ref: dict[str, Any]) -> Change:
    """PATCH /stations/{id} (admin); the route takes instructions only."""
    change = Change("stations", name, "update")
    other = [c for c in cols if c != "instructions"]
    if other:
        change.blocked = f"{NO_ROUTE} (station {', '.join(other)}; the station PATCH takes instructions only)"
        return change
    return change.send(
        "PATCH",
        "/stations/{id}",
        f"/stations/{ref['station_ids'][name]}",
        {"instructions": row.get("instructions") or ""},
        ADMIN,
    )


def retire(kind: str, code: str, ref: dict[str, Any]) -> Change:
    """POST .../retire (admin) for a location or shipment only in STS; stations and jobs have no removal route."""
    change = Change(kind, code, "retire")
    if kind == "locations":
        return change.send(
            "POST", "/locations/{location}/retire", f"/locations/{ref['location_ids'][code]}/retire", {}, ADMIN
        )
    if kind == "shipments":
        return change.send(
            "POST", "/shipments/{id}/retire", f"/shipments/{ref['shipment_ids'][code]}/retire", {}, ADMIN
        )
    change.blocked = f"{NO_ROUTE} ({'station' if kind == 'stations' else 'job'} removal)"
    return change


def shipment_body(row: dict[str, str], columns: Sequence[str]) -> dict[str, Any]:
    """The API body for the given master columns; a ValueError for a number the API cannot take."""
    body: dict[str, Any] = {}
    for col in columns:
        text = (row.get(col) or "").strip()
        if col in SHIPMENT_INTS:
            body[col] = whole(col, text)
        elif col in SHIPMENT_NINTS:
            body[col] = whole(col, text) if text else None
        elif col in SHIPMENT_TEXT:
            body[col] = row.get(col) or ""
    return body


def blank_id(sts_id: Any, commodity: str) -> str:
    return f"the master's consignment_id is blank: fill in STS's id {sts_id} for commodity {commodity}"


def shipment_checks(
    row: dict[str, str], ref: dict[str, Any], change: Change, created: set[str], new_commodities: set[str]
) -> None:
    """Block the change when a code it names is not in STS and is not made first, or the master's
    consignment_id is blank or disagrees while STS has the commodity. A commodity STS lacks goes into
    new_commodities (a commodity POST); its shipment's consignment_id stays blank until STS has made it."""
    commodity = (row.get("commodity") or "").strip()
    want = (row.get("consignment_id") or "").strip()
    if commodity not in ref["commodities"]:
        reason = "the master's commodity is blank" if not commodity else digits_only(commodity)
        if not reason and want:
            reason = (
                f"commodity {commodity!r} is not in STS yet, so the master's consignment_id {want} "
                "cannot be its id: blank it until STS has the commodity"
            )
        if reason:
            change.blocked = reason
            return
        new_commodities.add(commodity)
        change.needs.append(("commodities", commodity))
    elif not want:
        # STS has the commodity, so its id is known: a create or PATCH sent now would leave the master's id blank.
        change.blocked = blank_id(ref["commodities"][commodity], commodity)
        return
    elif want != str(ref["commodities"][commodity]):
        change.blocked = (
            f"the master's consignment_id {want} is not STS's id {ref['commodities'][commodity]} "
            f"for commodity {commodity}: fix the master"
        )
        return
    car_code = (row.get("car_code") or "").strip()
    if car_code not in ref["car_codes"]:
        change.blocked = f"{NO_ROUTE}: car code {car_code!r} is not in STS and car codes have no create route"
        return
    for col in ("loading_location", "unloading_location"):
        code = (row.get(col) or "").strip()
        if code in ref["locations"]:
            continue
        if code in created:
            change.needs.append(("locations", code))
        else:
            change.blocked = f"{col} {code!r} is not in STS and this push does not create it"
            return


@dataclass
class PlanState:
    ref: dict[str, Any]
    stations: set[str]
    created: set[str] = field(default_factory=set)
    new_commodities: set[str] = field(default_factory=set)


def shipment_change(code: str, row: dict[str, str], action: str, cols: list[str], state: PlanState) -> Change:
    ref = state.ref
    change = Change("shipments", code, action)
    if action == "create":
        change.blocked = digits_only(code)
    if not change.blocked:
        shipment_checks(row, ref, change, state.created, state.new_commodities)
    if change.blocked:
        return change
    try:
        change.body = shipment_body(row, cols)
    except ValueError as err:
        change.blocked = f"the API takes whole numbers only; the master has {err}"
        return change
    if action == "create":
        return change.send("POST", "/shipments", "/shipments", {"code": code, **change.body})
    return change.send("PATCH", "/shipments/{id}", f"/shipments/{ref['shipment_ids'][code]}", change.body)


def read_stack_rows(snapshot: Path) -> tuple[str, dict[str, list[dict[str, Any]]], dict[str, Any]]:
    try:
        meta = json.loads((snapshot / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise PushError(f"cannot read {snapshot / 'meta.json'}: {err}") from err
    header = f"{meta.get('source', '?')} ({meta.get('stack', '?')}), read {meta.get('taken_at', '?')}"
    rows = {
        kind: sts_snapshot.read_snapshot_kind(snapshot, kind)
        for kind in ("locations", "shipments", "commodities", "car_codes", "stations", "jobs")
    }
    ref = {
        "commodities": {str(r.get("code")): r.get("id") for r in rows["commodities"]},
        "car_codes": {str(r.get("code")) for r in rows["car_codes"]},
        "locations": {str(r.get("code")) for r in rows["locations"]},
        "shipment_ids": {str(r.get("code")): r.get("id") for r in rows["shipments"]},
        "location_ids": {str(r.get("code")): r.get("id") for r in rows["locations"]},
        "station_ids": {str(r.get("name")): r.get("id") for r in rows["stations"]},
    }
    return header, rows, ref


def create_change(kind: str, code: str, row: dict[str, str], state: PlanState) -> Change:
    if kind == "locations":
        change = location_create(code, row, state.stations)
        state.created.update([code] if change.sendable else [])
        return change
    if kind == "shipments":
        cols = [*SHIPMENT_TEXT, *SHIPMENT_INTS, *SHIPMENT_NINTS]
        return shipment_change(code, row, "create", cols, state)
    route = "station create" if kind == "stations" else "job create; jobs are made in STS"
    return Change(kind, code, "create", blocked=f"{NO_ROUTE} ({route})")


def shipment_update(code: str, row: dict[str, str], fields: list[FieldDiff], state: PlanState) -> Change:
    fill = [d for d in fields if d.column == "consignment_id" and not str(d.master or "").strip()]
    if fill and len(fill) == len(fields):
        # STS has the commodity now (made by an earlier push, say); the master's blank id is the gap.
        return Change("shipments", code, "update", blocked=blank_id(fill[0].sts, (row.get("commodity") or "").strip()))
    cols = [c for c, _, _ in fields if c != "consignment_id"]
    if any(c in ("commodity", "consignment_id") for c, _, _ in fields):
        cols = list(dict.fromkeys(["commodity", *cols]))
    return shipment_change(code, row, "update", cols, state)


def update_change(kind: str, code: str, row: dict[str, str], fields: list[FieldDiff], state: PlanState) -> Change:
    if kind == "shipments":
        return shipment_update(code, row, fields, state)
    if kind == "jobs":
        change = Change(kind, code, "update").send(
            "PATCH",
            "/jobs/{job}",
            f"/jobs/{urllib.parse.quote(code, safe='')}",
            {"description": row.get("description") or ""},
        )
        other = [c for c, _, _ in fields if c != "description"]
        if other:
            change = Change(kind, code, "update", blocked=f"{NO_ROUTE} (job {', '.join(other)})")
        return change
    if kind == "locations":
        return location_update(code, row, [c for c, _, _ in fields], state.stations, state.ref)
    return station_update(code, row, [c for c, _, _ in fields], state.ref)


def kind_changes(
    kind: str, report: sts_snapshot.KindReport, mrows: dict[str, dict[str, str]], state: PlanState
) -> list[Change]:
    diffs: dict[str, list[FieldDiff]] = {}
    for code, col, want, got in report.diffs:
        diffs.setdefault(code, []).append(FieldDiff(column=col, sts=got, master=want))
    changes = [create_change(kind, code, mrows[code], state) for code in report.only_master]
    for code, fields in diffs.items():
        change = update_change(kind, code, mrows[code], fields, state)
        change.fields = fields
        changes.append(change)
    changes.extend(retire(kind, code, state.ref) for code in report.only_sts)
    return changes


def plan_from(snapshot: Path, masters: list[tuple[str, Path, str]]) -> Plan:
    """The changes that bring the stack in the snapshot folder to the masters."""
    header, rows, ref = read_stack_rows(snapshot)
    state = PlanState(ref, {str(r.get("name")) for r in rows["stations"]})
    changes: list[Change] = []
    not_compared: list[NotCompared] = []
    for kind, master, key in masters:
        report = sts_snapshot.compare_kind(kind, master, rows[kind], key)
        if report.missing_master:
            raise PushError(f"{master} does not exist")
        if report.not_compared:
            not_compared.append(NotCompared(kind, report.not_compared))
        changes.extend(kind_changes(kind, report, read_master(master, key), state))
    for code in sorted(state.new_commodities):
        changes.append(
            Change("commodities", code, "create").send("POST", "/commodities", "/commodities", {"code": code}, ADMIN)
        )
    drop_unneeded_commodities(changes)
    return Plan(header, changes, not_compared)


def describe(change: Change) -> str:
    return f"{change.method} {change.path} {json.dumps(change.body, ensure_ascii=False, sort_keys=True)}"


def print_plan(plan: Plan, out: Any) -> None:
    print(f"STS {plan.header}", file=out)
    if not plan.changes:
        print("no changes: the stack agrees with the masters", file=out)
    for change in plan.changes:
        print(f"{change.kind} {change.key}: {change.action}", file=out)
        for diff in change.fields:
            print(f"  {diff.column}: STS {diff.sts!r}, master {diff.master!r}", file=out)
        if change.sendable:
            print(f"  request: {describe(change)} ({change.role} token)", file=out)
        else:
            print(f"  not sent: {change.blocked}", file=out)
    for kind, cols in plan.not_compared:
        print(f"{kind}: not compared (no such field in the stack's rows): {', '.join(cols)}", file=out)
    sent = len(plan.sendable())
    print(f"{len(plan.changes)} change(s): {sent} the API can make, {len(plan.changes) - sent} not sent", file=out)


def drop_unneeded_commodities(changes: list[Change]) -> None:
    """A commodity POST is sent only for a commodity a sendable change names: a shipment blocked for
    another reason (an unknown location, a route or token the stack lacks) makes no commodity."""
    wanted = {code for c in changes if c.sendable for k, code in c.needs if k == "commodities"}
    for change in changes:
        if change.sendable and (change.kind, change.action) == ("commodities", "create") and change.key not in wanted:
            change.blocked = "no shipment this push sends names it"
