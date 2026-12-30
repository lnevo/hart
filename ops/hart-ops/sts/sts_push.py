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

apply stops with an error, before any request, on a master shipment whose min_interval or min_amount is above
its maximum.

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
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core.paths import main_checkout  # noqa: E402
from hartlib.root import REPO_ROOT, use  # noqa: E402

use("ops/hart-ops/sts")
import sts_snapshot  # noqa: E402
from sts_plan import (  # noqa: E402
    ADMIN,
    NO_ROUTE,
    Change,
    Plan,
    PlanState,
    PushError,
    create_change,
    describe,
    drop_unneeded_commodities,
    kind_changes,
    plan_from,
    print_plan,
    read_master,
)
from sts_snapshot import SnapshotError  # noqa: E402

__all__ = [
    "NO_ROUTE",
    "Change",
    "PlanState",
    "PushError",
    "create_change",
    "kind_changes",
]

ADMIN_TOKEN_FILE = "STS_ADMIN_TOKEN_FILE"
NO_SUCH_ROUTE = "No such API route"  # the message of STS's 404 for a route it does not have
HTTP_METHODS = ("get", "post", "put", "patch", "delete")
SHIPMENT_OFF = 1000000  # STS's shipment switch: a last_ship_date above it is a shipment turned off (retired)
KIND_NAMES = {"commodities": "commodity", "locations": "location"}


class RetireConflict(PushError):
    """STS answered a location retire with 409: the run stops after reading the location back."""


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


BACKUP_MAX_AGE_HOURS = 24


def newest_dump_age() -> float | None:
    folder = Path(os.environ.get("STS_PI_COPY") or main_checkout() / "external/sts-docker-data/pi") / "db"
    check = REPO_ROOT / "tools/hosts/sts_dump_ok.sh"
    stamps = [
        p.stat().st_mtime
        for p in folder.glob("sts_db3_*.sql.gz")
        if subprocess.run(["bash", str(check), str(p)], capture_output=True).returncode == 0
    ]
    return (time.time() - max(stamps)) / 3600 if stamps else None


@dataclass(frozen=True)
class Console:
    confirm: Callable[[str], bool] = ask
    interactive: bool | None = None
    out: Any = sys.stdout
    backup_age: Callable[[], float | None] = newest_dump_age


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


class WriteRun:
    def __init__(self, todo: list[Change]) -> None:
        self.todo = todo
        self.sent = 0
        self.skipped = 0
        self.done: set[tuple[str, str]] = set()
        self.applied: list[Change] = []


def send_write(api: Any, change: Change, admin: str) -> None:
    send = api.post if change.method == "POST" else api.patch
    with token_for(change.role, admin):
        send(change.path, change.body)


def no_route_answer(err: Exception) -> bool:
    return getattr(err, "status", None) == 404 and getattr(err, "message", "") == NO_SUCH_ROUTE


def retire_refused(err: Exception, change: Change) -> bool:
    return getattr(err, "status", None) == 409 and (change.kind, change.action) == ("locations", "retire")


def write_changes(api: Any, run: WriteRun, admin: str, stack: str, console: Console) -> bool:
    out = console.out
    for n, change in enumerate(run.todo):
        if skip_write(change, run.done, stack, console.confirm, out):
            run.skipped += 1
            continue
        try:
            send_write(api, change, admin)
        except api.ApiError as err:
            if no_route_answer(err):
                print(
                    f"not sent {change.kind} {change.key}: the stack has no route {change.method} {change.route}",
                    file=out,
                )
                run.skipped += 1
                continue
            if retire_refused(err, change):
                # Declined, dependency-skipped and route-404 changes before it were not applied either.
                rest = [c for c in run.todo[:n] if not any(c is a for a in run.applied)] + run.todo[n + 1 :]
                raise retire_conflict(api, change, err, run.applied, rest) from err
            print(f"stopped: {err}; {run.sent} write(s) sent before it", file=out)
            return False
        except SystemExit as err:  # sts_api's per-write guard exits when the stack changed
            print(f"stopped: {err}; {run.sent} write(s) sent before it", file=out)
            return False
        if change.action == "create":
            run.done.add((change.kind, change.key))
        run.sent += 1
        run.applied.append(change)
        print(f"sent {change.kind} {change.key} ({change.role} token)", file=out)
    return True


def refuse_reversed(masters: list[tuple[str, Path, str]]) -> None:
    """A PushError for a master shipment whose minimum interval or amount is above its maximum."""
    for kind, path, key in masters:
        if kind != "shipments" or not path.exists():  # plan_from reports a missing master
            continue
        for code, row in read_master(path, key).items():
            for name in ("interval", "amount"):
                low, high = row.get(f"min_{name}"), row.get(f"max_{name}")
                try:
                    reversed_row = float(low or "") > float(high or "")
                except ValueError:  # blank or not a number: shipment_body blocks that change
                    continue
                if reversed_row:
                    raise PushError(f"shipment {code}: min_{name} {low} is above max_{name} {high}; nothing sent")


def apply(
    masters: list[tuple[str, Path, str]],
    helpers: Helpers = sts_snapshot.load_helpers,
    operating: Callable[[], str | None] = sts_snapshot.operating_reason,
    console: Console = Console(),
) -> int:
    out = console.out
    refuse_reversed(masters)
    api, _ = helpers()
    stack = check_target(api, sys.stdin.isatty() if console.interactive is None else console.interactive, operating)
    admin, admin_reason = admin_token()
    routes = stack_routes(api)
    plan = stack_plan(masters, lambda: (api, _), operating)
    hold_back(plan, routes, admin_reason)
    print_plan(plan, out)
    todo = plan.sendable()
    if not todo:
        return 0 if not plan.changes else 1
    age = console.backup_age() if stack == "live" else 0.0
    if age is None or age > BACKUP_MAX_AGE_HOURS:
        print(
            f"stopped: no Pi database dump newer than {BACKUP_MAX_AGE_HOURS} h (run make sts-pull); nothing sent",
            file=out,
        )
        return 1
    if stack == "live" and not console.confirm(
        "Live STS: a Pi backup was taken before this push (sts-live skill)? [y/N] "
    ):
        print("stopped: no Pi backup confirmed; nothing sent", file=out)
        return 1
    run = WriteRun(todo)
    if not write_changes(api, run, admin, stack, console):
        return 2
    print(f"{run.sent} write(s) sent, {run.skipped} skipped. The stack now:", file=out)
    after = stack_plan(masters, lambda: (api, _), operating)
    hold_back(after, routes, admin_reason)
    print_plan(after, out)
    return 0 if not run.skipped and not any(c.sendable for c in after.changes) else 1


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
