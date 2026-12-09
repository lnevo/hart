#!/usr/bin/env python3
"""Push the STS-shaped masters to an STS stack through the REST API v1.

    python3 ops/hart-ops/sts/sts_push.py diff      # the default; read-only
    python3 ops/hart-ops/sts/sts_push.py apply     # one confirmed write at a time
    python3 ops/hart-ops/sts/sts_push.py review    # after a session: a fresh snapshot of the live STS, then diff

diff reads the stack at STS_API_URL (GET only, through sts_snapshot.py's pull into a temporary folder),
compares it with the masters sts_locations.csv, sts_shipments.csv, sts_stations.csv and sts_jobs.csv
(sts_snapshot.py's compare_kind) and prints each change per record, with the request that makes it or the
reason none is sent, by the same not-sent rules as apply (admin token, the stack's routes). --snapshot DIR
compares a snapshot folder instead, reads no stack and so does not check routes.

apply builds the same list from the stack, then sends each change it can make, in SEND_ORDER (commodity
creates first, retires last), printing the request and the token role and asking before each one.
Editor routes (location create, shipment create and PATCH, job description PATCH) use the token sts_api.py
finds (STS_API_TOKEN, STS_API_TOKEN_FILE, then the stack's bootstrap token). The routes of sts-docker #23
(location PATCH and retire, shipment retire, commodity POST, station PATCH) are admin (ruling 18) and use the
token in the file STS_ADMIN_TOKEN_FILE names; with no such file, those changes are listed as not sent. The
token itself is never printed. A route the stack's /openapi.json does not list, or that the call answers
with "No such API route", is listed as not sent. The writes go through the sts-helpers client
(lib/sts_api.py), whose guard refuses a stack other than STS_EXPECT_STACK (default uat). A stack that calls
itself live is refused unless STS_EXPECT_STACK=live is set for that run, and then only from a terminal and
after the Pi backup is confirmed. After the writes it reads the stack again and prints what is left.
A location retire that STS refuses with 409 (the location is still referenced) stops the run with
RetireConflict: it reads GET /locations/{id} back, says whether the location is already retired (gone),
still in use or something else, and lists the writes applied before it and the ones not applied.

A shipment create or PATCH whose commodity STS has and whose master consignment_id is blank is not sent:
the master gets STS's id first. A shipment naming a commodity STS lacks keeps a blank consignment_id, and
the commodity POST is sent before it.

A shipment only in STS is retired (turned off; STS keeps the row). The snapshot rows have no last_ship_date, so a
diff read from a stack asks GET /shipments/{id} and leaves out a shipment that is off already; a --snapshot diff
cannot tell and lists it.

Not sent, with the reason: a change STS has no route for (station create or removal, a station field other
than instructions, job create or removal, car code create). Commodity PATCH is never planned: STS's
commodities have no master, so the diff never calls for one.

review pulls the live STS into ops/hart-ops/data/sts_snapshot/ (sts_snapshot.py pull, GET only) and prints
the diff from it (ruling 2 of the data review): the owner decides each difference.

Exit 0: no changes (diff), every confirmed write sent (apply), or the review written and printed (review);
1: changes listed (diff) or a write skipped (apply); 2: an error.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import json
import os
import sys
import tempfile
import urllib.parse
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/sts")
import sts_snapshot  # noqa: E402
from sts_snapshot import SnapshotError  # noqa: E402

NO_ROUTE = "no API route"
EDITOR, ADMIN = "editor", "admin"
ADMIN_TOKEN_FILE = "STS_ADMIN_TOKEN_FILE"
NO_SUCH_ROUTE = "No such API route"  # the message of STS's 404 for a route it does not have
HTTP_METHODS = ("get", "post", "put", "patch", "delete")
SHIPMENT_OFF = 1000000  # STS's shipment switch: a last_ship_date above it is a shipment turned off (retired)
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
KIND_NAMES = {"commodities": "commodity", "locations": "location"}


class PushError(RuntimeError):
    """The push cannot run; the message says why."""


class RetireConflict(PushError):
    """STS answered a location retire with 409: the run stops after reading the location back."""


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


Helpers = Callable[[], tuple[Any, Any]]


def read_stack(folder: Path, helpers: Helpers, operating: Callable[[], str | None]) -> None:
    """A GET-only pull of STS_API_URL into folder (sts_snapshot.py pull)."""
    try:
        sts_snapshot.pull(folder, helpers=helpers, operating=operating)
    except SnapshotError as err:
        raise PushError(str(err)) from err


def stack_plan(masters: list[tuple[str, Path, str]], helpers: Helpers, operating: Callable[[], str | None]) -> Plan:
    with tempfile.TemporaryDirectory(prefix="sts_push_") as tmp:
        read_stack(Path(tmp), helpers, operating)
        plan = plan_from(Path(tmp), masters)
    api = helpers()[0]
    plan.changes = [c for c in plan.changes if not already_off(api, c)]
    return plan


def already_off(api: Any, change: Change) -> bool:
    """True for a shipment retire whose shipment STS has off already. The snapshot rows have no
    last_ship_date, so a retired shipment still shows there; GET /shipments/{id} has it."""
    if (change.kind, change.action) != ("shipments", "retire") or not change.sendable:
        return False
    try:
        row = api.get(change.path.removesuffix("/retire"))
    except api.ApiError as err:
        raise PushError(f"cannot read {change.path.removesuffix('/retire')}: {err}") from err
    try:
        return isinstance(row, dict) and float(row.get("last_ship_date") or 0) > SHIPMENT_OFF
    except (TypeError, ValueError):
        return False


def location_state(api: Any, change: Change) -> str:
    """The location a retire was refused for, as GET /locations/{id} has it now."""
    path = change.path.removesuffix("/retire")
    try:
        row = api.get(path)
    except api.ApiError as err:
        if getattr(err, "status", None) == 404:
            return f"already retired: GET {path} finds no location"
        return f"other: GET {path} failed: {err}"
    if isinstance(row, dict) and str(row.get("code")) == change.key:
        return f"still in use: GET {path} still has location {change.key}"
    code = row.get("code") if isinstance(row, dict) else None
    return f"other: GET {path} answers code {code!r}, not {change.key}"


def retire_conflict(api: Any, change: Change, err: Exception, sent: list[Change], rest: list[Change]) -> RetireConflict:
    """The stop for a 409 on a location retire: STS's reason, the location read back, and what was applied."""
    applied = "; ".join(f"{c.kind} {c.key} {c.action}" for c in sent) or "none"
    left = "; ".join(f"{c.kind} {c.key} {c.action}" for c in [change, *rest])
    return RetireConflict(
        f"location {change.key} retire refused with 409 ({getattr(err, 'message', '') or err}); "
        f"{location_state(api, change)}. Applied ({len(sent)}): {applied}. "
        f"Not applied ({len(rest) + 1}): {left}"
    )


def ask(prompt: str) -> bool:
    try:
        answer = input(prompt)
    except EOFError:
        answer = ""
    if not sys.stdin.isatty():
        print()  # a piped answer is not echoed; end the prompt's line
    return answer.strip().lower() in ("y", "yes")


def check_target(api: Any, interactive: bool, operating: Callable[[], str | None]) -> str:
    """The stack the writes go to; a PushError unless it is the one STS_EXPECT_STACK names."""
    url = api.base_url()
    if not sts_snapshot.target_is_local(url):
        reason = operating()
        if reason:
            raise PushError(f"the operating flag is set ({reason}); nothing is sent to {url}")
    try:
        health = api.get("/health")
        want = api.expected_stack()  # sts_api exits on a STS_EXPECT_STACK it does not know
    except (api.ApiError, SystemExit) as err:
        raise PushError(f"cannot check the stack at {url}: {err}") from err
    stack = health.get("stack", "") if isinstance(health, dict) else ""
    expected = os.environ.get("STS_EXPECT_STACK", "")
    if stack == "live" and expected != "live":
        raise PushError(f"{url} is the live STS: set STS_EXPECT_STACK=live for this one run to write to it")
    if stack != want:
        raise PushError(f"{url} is stack '{stack or 'unknown'}' but this run expects '{want}' (STS_EXPECT_STACK)")
    if stack == "live" and not interactive:
        raise PushError("a write to the live STS is confirmed at a terminal; stdin is not one")
    return stack


def admin_token() -> tuple[str, str]:
    """The admin token in the file STS_ADMIN_TOKEN_FILE names, with a blank reason; or blank and why there is none."""
    name = os.environ.get(ADMIN_TOKEN_FILE, "").strip()
    if not name:
        return "", f"{ADMIN_TOKEN_FILE} is not set"
    try:
        token = Path(name).expanduser().read_text(encoding="utf-8").strip()
    except OSError as err:
        return "", f"cannot read {ADMIN_TOKEN_FILE} {name}: {err.strerror or err}"
    return (token, "") if token else ("", f"{ADMIN_TOKEN_FILE} {name} is empty")


@contextlib.contextmanager
def token_for(role: str, admin: str) -> Iterator[None]:
    """An admin write sends the admin token: sts_api reads STS_API_TOKEN on every request, so it is set for the
    one call and put back after. An editor write sends the token sts_api finds by its own rules."""
    if role != ADMIN:
        yield
        return
    old = os.environ.get("STS_API_TOKEN")
    os.environ["STS_API_TOKEN"] = admin
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("STS_API_TOKEN", None)
        else:
            os.environ["STS_API_TOKEN"] = old


def stack_routes(api: Any) -> set[tuple[str, str]] | None:
    """(METHOD, path) for each route the stack's /openapi.json lists; None when the stack serves none (404)."""
    try:
        spec = api.request_raw("GET", "/openapi.json")
    except api.ApiError as err:
        if getattr(err, "status", None) == 404:
            return None
        raise PushError(f"cannot read the stack's openapi.json: {err}") from err
    except ValueError as err:  # a 200 that is not JSON (a proxy page, say)
        raise PushError(f"the stack's openapi.json is not JSON: {err}") from err
    paths = spec.get("paths") if isinstance(spec, dict) else None
    if not isinstance(paths, dict):
        return None
    return {(m.upper(), p) for p, ops in paths.items() if isinstance(ops, dict) for m in ops if m in HTTP_METHODS}


def hold_back(plan: Plan, routes: set[tuple[str, str]] | None, admin_reason: str, check_routes: bool = True) -> None:
    """Mark as not sent each change whose route the stack lacks, each admin change when there is no admin
    token, and each change that needs a create that is not sent. check_routes False (a --snapshot diff, no
    stack read) skips the route check."""
    for change in plan.changes:
        if not change.sendable:
            continue
        if check_routes and routes is None and change.role == ADMIN:
            change.blocked = "the stack serves no openapi.json, so its admin routes (sts-docker #23) are not known"
        elif check_routes and routes is not None and (change.method, change.route) not in routes:
            change.blocked = f"the stack has no route {change.method} {change.route} (its openapi.json)"
        elif change.role == ADMIN and admin_reason:
            change.blocked = f"no admin token: {admin_reason} (admin route, ruling 18)"
    made = {(c.kind, c.key) for c in plan.changes if c.sendable and c.action == "create"}
    for change in plan.changes:
        missing = [f"{KIND_NAMES.get(k, k)} {code}" for k, code in change.needs if (k, code) not in made]
        if change.sendable and missing:
            change.blocked = f"{', '.join(missing)} is not in STS and its create is not sent"
    drop_unneeded_commodities(plan.changes)


def drop_unneeded_commodities(changes: list[Change]) -> None:
    """A commodity POST is sent only for a commodity a sendable change names: a shipment blocked for
    another reason (an unknown location, a route or token the stack lacks) makes no commodity."""
    wanted = {code for c in changes if c.sendable for k, code in c.needs if k == "commodities"}
    for change in changes:
        if change.sendable and (change.kind, change.action) == ("commodities", "create") and change.key not in wanted:
            change.blocked = "no shipment this push sends names it"


def diff_plan(
    masters: list[tuple[str, Path, str]],
    snapshot: Path | None,
    helpers: Helpers = sts_snapshot.load_helpers,
    operating: Callable[[], str | None] = sts_snapshot.operating_reason,
) -> Plan:
    """The plan diff prints: the same not-sent rules as apply (admin token, the stack's routes, a create
    not sent). A --snapshot diff reads no stack, so it does not check routes."""
    if snapshot is not None:
        plan = plan_from(snapshot, masters)
        hold_back(plan, None, admin_token()[1], check_routes=False)
        return plan
    plan = stack_plan(masters, helpers, operating)
    hold_back(plan, stack_routes(helpers()[0]), admin_token()[1])
    return plan


def skip_write(
    change: Change, done: set[tuple[str, str]], stack: str, confirm: Callable[[str], bool], out: Any
) -> bool:
    missing = [f"{KIND_NAMES.get(k, k)} {code}" for k, code in change.needs if (k, code) not in done]
    if missing:
        print(f"skipped {change.kind} {change.key}: {', '.join(missing)} was not created", file=out)
        return True
    if not confirm(f"[{stack}] send with the {change.role} token: {describe(change)} ? [y/N] "):
        print(f"skipped {change.kind} {change.key}", file=out)
        return True
    return False


def apply(
    masters: list[tuple[str, Path, str]],
    helpers: Helpers = sts_snapshot.load_helpers,
    operating: Callable[[], str | None] = sts_snapshot.operating_reason,
    confirm: Callable[[str], bool] = ask,
    interactive: bool | None = None,
    out: Any = sys.stdout,
) -> int:
    api, _ = helpers()
    stack = check_target(api, sys.stdin.isatty() if interactive is None else interactive, operating)
    admin, admin_reason = admin_token()
    routes = stack_routes(api)
    plan = stack_plan(masters, lambda: (api, _), operating)
    hold_back(plan, routes, admin_reason)
    print_plan(plan, out)
    todo = plan.sendable()
    if not todo:
        return 0 if not plan.changes else 1
    if stack == "live" and not confirm("Live STS: a Pi backup was taken before this push (sts-live skill)? [y/N] "):
        print("stopped: no Pi backup confirmed; nothing sent", file=out)
        return 1
    done: set[tuple[str, str]] = set()
    sent = skipped = 0
    applied: list[Change] = []
    for n, change in enumerate(todo):
        if skip_write(change, done, stack, confirm, out):
            skipped += 1
            continue
        try:
            send = api.post if change.method == "POST" else api.patch
            with token_for(change.role, admin):
                send(change.path, change.body)
        except api.ApiError as err:
            if getattr(err, "status", None) == 404 and getattr(err, "message", "") == NO_SUCH_ROUTE:
                print(
                    f"not sent {change.kind} {change.key}: the stack has no route {change.method} {change.route}",
                    file=out,
                )
                skipped += 1
                continue
            if getattr(err, "status", None) == 409 and (change.kind, change.action) == ("locations", "retire"):
                # Declined, dependency-skipped and route-404 changes before it were not applied either.
                rest = [c for c in todo[:n] if not any(c is a for a in applied)] + todo[n + 1 :]
                raise retire_conflict(api, change, err, applied, rest) from err
            print(f"stopped: {err}; {sent} write(s) sent before it", file=out)
            return 2
        except SystemExit as err:  # sts_api's per-write guard exits when the stack changed
            print(f"stopped: {err}; {sent} write(s) sent before it", file=out)
            return 2
        if change.action == "create":
            done.add((change.kind, change.key))
        sent += 1
        applied.append(change)
        print(f"sent {change.kind} {change.key} ({change.role} token)", file=out)
    print(f"{sent} write(s) sent, {skipped} skipped. The stack now:", file=out)
    after = stack_plan(masters, lambda: (api, _), operating)
    hold_back(after, routes, admin_reason)
    print_plan(after, out)
    return 0 if not skipped and not any(c.sendable for c in after.changes) else 1


def review(
    masters: list[tuple[str, Path, str]],
    snapshot: Path = sts_snapshot.SNAPSHOT_DIR,
    helpers: Helpers = sts_snapshot.load_helpers,
    operating: Callable[[], str | None] = sts_snapshot.operating_reason,
    out: Any = sys.stdout,
) -> int:
    read_stack(snapshot, helpers, operating)
    print(f"wrote {snapshot}", file=out)
    plan = plan_from(snapshot, masters)
    print_plan(plan, out)
    return 0  # a review is a report: the snapshot is written and the diff printed


def main(argv: Sequence[str] | None = None) -> int:
    args_in = list(sys.argv[1:] if argv is None else argv)
    if not args_in or args_in[0] not in ("diff", "apply", "review", "-h", "--help"):
        args_in = ["diff", *args_in]  # diff is the default
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--locations", type=Path, default=sts_snapshot.LOCATIONS_MASTER)
    common.add_argument("--shipments", type=Path, default=sts_snapshot.SHIPMENTS_MASTER)
    common.add_argument("--stations", type=Path, default=sts_snapshot.STATIONS_MASTER)
    common.add_argument("--jobs", type=Path, default=sts_snapshot.JOBS_MASTER)
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_diff = sub.add_parser("diff", parents=[common], help="read-only: the stack (or --snapshot) against the masters")
    p_diff.add_argument("--snapshot", type=Path, help="compare this snapshot folder; no stack is read")
    sub.add_parser("apply", parents=[common], help="send each change the API can make, asking before each write")
    p_rev = sub.add_parser(
        "review", parents=[common], help="after a session: pull the live STS into the snapshot folder, then diff"
    )
    p_rev.add_argument("--out", type=Path, default=sts_snapshot.SNAPSHOT_DIR)
    args = parser.parse_args(args_in)
    masters = sts_snapshot.master_kinds(args.locations, args.shipments, args.stations, args.jobs)
    try:
        if args.cmd == "apply":
            return apply(masters)
        if args.cmd == "review":
            return review(masters, args.out)
        snapshot = getattr(args, "snapshot", None)
        plan = diff_plan(masters, snapshot)
        print_plan(plan, sys.stdout)
        return 1 if plan.changes else 0
    except (PushError, SnapshotError) as err:
        print(f"sts_push: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
