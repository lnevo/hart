#!/usr/bin/env python3
"""Push the STS-shaped masters to an STS stack through the REST API v1.

    python3 ops/hart-ops/sts/sts_push.py diff      # the default; read-only
    python3 ops/hart-ops/sts/sts_push.py apply     # one confirmed write at a time
    python3 ops/hart-ops/sts/sts_push.py review    # after a session: a fresh snapshot of the live STS, then diff

diff reads the stack at STS_API_URL (GET only, through sts_snapshot.py's pull into a temporary folder),
compares it with the masters sts_locations.csv, sts_shipments.csv, sts_stations.csv and sts_jobs.csv
(sts_snapshot.py's compare_kind) and prints each change per record, with the request that makes it or the
reason none is sent. --snapshot DIR compares a snapshot folder instead and reads no stack.

apply builds the same list from the stack, then sends each change it can make, in order (location creates,
shipment creates, shipment PATCHes, job description PATCHes), printing the request and asking before each
one. These are editor routes; STS_API_TOKEN must hold an editor or admin token. The writes go through the
sts-helpers client (lib/sts_api.py), whose guard refuses a stack other than STS_EXPECT_STACK (default uat).
A stack that calls itself live is refused unless STS_EXPECT_STACK=live is set for that run, and then only
from a terminal. After the writes it reads the stack again and prints what is left.

Not sent: a change that needs a route of sts-docker #23 (location PATCH and retire, shipment retire,
commodity POST and PATCH, station PATCH; admin routes, ruling 18), which is not merged or deployed, and a
change STS has no route for at all (station create or removal, job create or removal, car code create).
Both are listed with their reason.

review pulls the live STS into ops/hart-ops/data/sts_snapshot/ (sts_snapshot.py pull, GET only) and prints
the diff from it (ruling 2 of the data review): the owner decides each difference.

Exit 0: no changes (diff), every confirmed write sent (apply), or the review written and printed (review);
1: changes listed (diff) or a write skipped (apply); 2: an error.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import urllib.parse
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sts_snapshot  # noqa: E402
from sts_snapshot import SnapshotError  # noqa: E402

NEEDS_23 = "needs sts-docker #23"
NO_ROUTE = "no API route"
# Master column -> API field, per kind. The location code and station need their own handling.
LOCATION_FIELDS = ("track", "spot", "rpt_station", "color", "remarks")
SHIPMENT_TEXT = ("description", "commodity", "car_code", "loading_location", "unloading_location",
                 "special_instructions", "remarks")
SHIPMENT_INTS = ("min_interval", "max_interval", "min_amount", "max_amount")
SHIPMENT_NINTS = ("min_load_time", "max_load_time", "min_unload_time", "max_unload_time")
# The order apply sends in: a shipment create may name a location created before it.
SEND_ORDER = (("locations", "create"), ("shipments", "create"), ("shipments", "update"), ("jobs", "update"))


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
    needs: list[str] = field(default_factory=list)  # location codes this change needs created first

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
    change.method, change.path = "POST", "/locations"
    change.body = {"code": code, "station": station, **{c: row.get(c) or "" for c in LOCATION_FIELDS}}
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


def shipment_checks(row: dict[str, str], ref: dict[str, Any], change: Change, created: set[str]) -> None:
    """Block the change when a code it names is not in STS, or the master's consignment_id is blank or disagrees."""
    commodity = (row.get("commodity") or "").strip()
    if commodity not in ref["commodities"]:
        change.blocked = f"{NEEDS_23} (commodity POST): commodity {commodity!r} is not in STS"
        return
    want = (row.get("consignment_id") or "").strip()
    if not want:  # a blank id never equals STS's, so every apply would repeat the same PATCH
        change.blocked = (f"the master's consignment_id is blank; STS's id for commodity {commodity} is "
                          f"{ref['commodities'][commodity]}: fix the master")
        return
    if want != str(ref["commodities"][commodity]):
        change.blocked = (f"the master's consignment_id {want} is not STS's id {ref['commodities'][commodity]} "
                          f"for commodity {commodity}: fix the master")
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
            change.needs.append(code)
        else:
            change.blocked = f"{col} {code!r} is not in STS and this push does not create it"
            return


def shipment_change(code: str, row: dict[str, str], action: str, cols: list[str], ref: dict[str, Any],
                    created: set[str]) -> Change:
    change = Change("shipments", code, action)
    if action == "create":
        change.blocked = digits_only(code)
    if not change.blocked:
        shipment_checks(row, ref, change, created)
    if change.blocked:
        return change
    try:
        change.body = shipment_body(row, cols)
    except ValueError as err:
        change.blocked = f"the API takes whole numbers only; the master has {err}"
        return change
    if action == "create":
        change.method, change.path = "POST", "/shipments"
        change.body = {"code": code, **change.body}
    else:
        change.method, change.path = "PATCH", f"/shipments/{ref['shipment_ids'][code]}"
    return change


def plan_from(snapshot: Path, masters: list[tuple[str, Path, str]]) -> Plan:
    """The changes that bring the stack in the snapshot folder to the masters."""
    try:
        meta = json.loads((snapshot / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise PushError(f"cannot read {snapshot / 'meta.json'}: {err}") from err
    header = f"{meta.get('source', '?')} ({meta.get('stack', '?')}), read {meta.get('taken_at', '?')}"
    rows = {kind: sts_snapshot.read_snapshot_kind(snapshot, kind)
            for kind in ("locations", "shipments", "commodities", "car_codes", "stations", "jobs")}
    ref = {
        "commodities": {str(r.get("code")): r.get("id") for r in rows["commodities"]},
        "car_codes": {str(r.get("code")) for r in rows["car_codes"]},
        "locations": {str(r.get("code")) for r in rows["locations"]},
        "shipment_ids": {str(r.get("code")): r.get("id") for r in rows["shipments"]},
    }
    stations = {str(r.get("name")) for r in rows["stations"]}
    changes: list[Change] = []
    not_compared: list[NotCompared] = []
    created: set[str] = set()
    for kind, master, key in masters:
        report = sts_snapshot.compare_kind(kind, master, rows[kind], key)
        if report.missing_master:
            raise PushError(f"{master} does not exist")
        if report.not_compared:
            not_compared.append(NotCompared(kind, report.not_compared))
        mrows = read_master(master, key)
        diffs: dict[str, list[FieldDiff]] = {}
        for code, col, want, got in report.diffs:
            diffs.setdefault(code, []).append(FieldDiff(column=col, sts=got, master=want))
        for code in report.only_master:
            if kind == "locations":
                change = location_create(code, mrows[code], stations)
                created.update([code] if change.sendable else [])
            elif kind == "shipments":
                cols = [*SHIPMENT_TEXT, *SHIPMENT_INTS, *SHIPMENT_NINTS]
                change = shipment_change(code, mrows[code], "create", cols, ref, created)
            else:
                route = "station create" if kind == "stations" else "job create; jobs are made in STS"
                change = Change(kind, code, "create", blocked=f"{NO_ROUTE} ({route})")
            changes.append(change)
        for code, fields in diffs.items():
            if kind == "shipments":
                cols = [c for c, _, _ in fields if c != "consignment_id"]
                if any(c in ("commodity", "consignment_id") for c, _, _ in fields):
                    cols = list(dict.fromkeys(["commodity", *cols]))
                change = shipment_change(code, mrows[code], "update", cols, ref, created)
            elif kind == "jobs":
                change = Change(kind, code, "update", method="PATCH",
                                path=f"/jobs/{urllib.parse.quote(code, safe='')}",
                                body={"description": mrows[code].get("description") or ""})
                other = [c for c, _, _ in fields if c != "description"]
                if other:
                    change = Change(kind, code, "update", blocked=f"{NO_ROUTE} (job {', '.join(other)})")
            else:
                route = "location PATCH" if kind == "locations" else "station PATCH"
                change = Change(kind, code, "update", blocked=f"{NEEDS_23} ({route})")
            change.fields = fields
            changes.append(change)
        for code in report.only_sts:
            route = {"locations": f"{NEEDS_23} (location retire)", "shipments": f"{NEEDS_23} (shipment retire)",
                     "stations": f"{NO_ROUTE} (station removal)", "jobs": f"{NO_ROUTE} (job removal)"}[kind]
            changes.append(Change(kind, code, "retire", blocked=route))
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
            print(f"  request: {describe(change)}", file=out)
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


def stack_plan(masters: list[tuple[str, Path, str]], helpers: Helpers,
               operating: Callable[[], str | None]) -> Plan:
    with tempfile.TemporaryDirectory(prefix="sts_push_") as tmp:
        read_stack(Path(tmp), helpers, operating)
        return plan_from(Path(tmp), masters)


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


def apply(masters: list[tuple[str, Path, str]], helpers: Helpers = sts_snapshot.load_helpers,
          operating: Callable[[], str | None] = sts_snapshot.operating_reason,
          confirm: Callable[[str], bool] = ask, interactive: bool | None = None, out: Any = sys.stdout) -> int:
    api, _ = helpers()
    stack = check_target(api, sys.stdin.isatty() if interactive is None else interactive, operating)
    plan = stack_plan(masters, lambda: (api, _), operating)
    print_plan(plan, out)
    todo = plan.sendable()
    if not todo:
        return 0 if not plan.changes else 1
    if stack == "live" and not confirm("Live STS: a Pi backup was taken before this push (sts-live skill)? [y/N] "):
        print("stopped: no Pi backup confirmed; nothing sent", file=out)
        return 1
    done: set[str] = set()
    sent = skipped = 0
    for change in todo:
        missing = [c for c in change.needs if c not in done]
        if missing:
            print(f"skipped {change.kind} {change.key}: location {', '.join(missing)} was not created", file=out)
            skipped += 1
            continue
        if not confirm(f"[{stack}] send {describe(change)} ? [y/N] "):
            print(f"skipped {change.kind} {change.key}", file=out)
            skipped += 1
            continue
        try:
            send = api.post if change.method == "POST" else api.patch
            send(change.path, change.body)
        except (api.ApiError, SystemExit) as err:  # sts_api's per-write guard exits when the stack changed
            print(f"stopped: {err}; {sent} write(s) sent before it", file=out)
            return 2
        if change.kind == "locations":
            done.add(change.key)
        sent += 1
        print(f"sent {change.kind} {change.key}", file=out)
    print(f"{sent} write(s) sent, {skipped} skipped. The stack now:", file=out)
    after = stack_plan(masters, lambda: (api, _), operating)
    print_plan(after, out)
    return 0 if not skipped and not any(c.sendable for c in after.changes) else 1


def review(masters: list[tuple[str, Path, str]], snapshot: Path = sts_snapshot.SNAPSHOT_DIR,
           helpers: Helpers = sts_snapshot.load_helpers,
           operating: Callable[[], str | None] = sts_snapshot.operating_reason, out: Any = sys.stdout) -> int:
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
    p_rev = sub.add_parser("review", parents=[common],
                           help="after a session: pull the live STS into the snapshot folder, then diff")
    p_rev.add_argument("--out", type=Path, default=sts_snapshot.SNAPSHOT_DIR)
    args = parser.parse_args(args_in)
    masters = sts_snapshot.master_kinds(args.locations, args.shipments, args.stations, args.jobs)
    try:
        if args.cmd == "apply":
            return apply(masters)
        if args.cmd == "review":
            return review(masters, args.out)
        snapshot = getattr(args, "snapshot", None)
        if snapshot is not None:
            plan = plan_from(snapshot, masters)
        else:
            plan = stack_plan(masters, sts_snapshot.load_helpers, sts_snapshot.operating_reason)
        print_plan(plan, sys.stdout)
        return 1 if plan.changes else 0
    except (PushError, SnapshotError) as err:
        print(f"sts_push: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
