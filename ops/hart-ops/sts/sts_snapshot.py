#!/usr/bin/env python3
"""A read-only snapshot of the live STS, and a comparison of it against the STS-shaped masters.

    python3 ops/hart-ops/sts/sts_snapshot.py pull      # GET only; writes ops/hart-ops/data/sts_snapshot/
    python3 ops/hart-ops/sts/sts_snapshot.py compare   # snapshot against the sts_*.csv masters

pull reads the STS REST API v1 at STS_API_URL (make sts-snapshot sets the Pi) through the sts-helpers
client (lib/sts_api.py) and the readers of tools/sync_hart_seed_config.py, both loaded from
HART_STS_HELPERS (default external/sts-helpers). It sends GET requests only: any other method is refused
before it leaves the process. It writes one JSON file per kind (locations, shipments, commodities,
car codes, cars, stations, jobs, pickup criteria, settings) and meta.json. It reads no owners, tokens or
backups. The snapshot folder takes only a pull from the stack /health calls "live"; --out writes
another folder from any stack. A non-local STS is not read while the operating flag is set.

compare reads the snapshot and the masters (--locations, --shipments by code; --stations, --jobs by name)
and prints, per kind, the keys only in the master, the keys only in STS and each field that differs. A master column is compared
when the snapshot row has a field of the same name; the other columns are listed as not compared.
A missing master is reported as "no master yet", not skipped. Exit 0: no differences; 1: differences;
2: the snapshot cannot be read.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import importlib.util
import json
import os
import sys
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, UTC
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

HART_ROOT = REPO_ROOT
OPS_DATA = HART_ROOT / "ops/hart-ops/data"
SNAPSHOT_DIR = OPS_DATA / "sts_snapshot"
LOCATIONS_MASTER = OPS_DATA / "sts_locations.csv"
SHIPMENTS_MASTER = OPS_DATA / "sts_shipments.csv"
STATIONS_MASTER = OPS_DATA / "sts_stations.csv"
JOBS_MASTER = OPS_DATA / "sts_jobs.csv"
CARD_PIPELINE = HART_ROOT / "ops/hart-ops/card_pipeline"
READ_TIMEOUT = 20
# Keys left out wherever they appear: a personal name, credentials.
DROPPED_KEYS = frozenset({"owner", "owner_id", "owner_name", "owners", "token", "api_token", "password"})
KINDS = (
    "locations",
    "shipments",
    "commodities",
    "car_codes",
    "cars",
    "stations",
    "jobs",
    "pickup_criteria",
    "settings",
)


class SnapshotError(RuntimeError):
    """The pull or the comparison cannot run; the message says why."""


def helpers_root() -> Path:
    env = os.environ.get("HART_STS_HELPERS", "").strip()
    return Path(env) if env else HART_ROOT / "external/sts-helpers"


def load_helpers(root: Path | None = None) -> tuple[ModuleType, ModuleType]:
    """The sts-helpers client and the seed sync module (whose fetch_* readers the pull calls)."""
    root = root or helpers_root()
    client = root / "lib/sts_api.py"
    sync = root / "tools/sync_hart_seed_config.py"
    for path in (client, sync):
        if not path.is_file():
            raise SnapshotError(
                f"{path} does not exist: set HART_STS_HELPERS to an sts-helpers checkout "
                "(the main checkout's external/sts-helpers)"
            )
    use("lib", root=root)
    import sts_api  # the module sync_hart_seed_config imports too

    spec = importlib.util.spec_from_file_location("sync_hart_seed_config", sync)
    if spec is None or spec.loader is None:
        raise SnapshotError(f"cannot load {sync}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return sts_api, module


@contextlib.contextmanager
def read_only_requests(seconds: int = READ_TIMEOUT) -> Iterator[None]:
    """Refuse every request that is not a GET, and cap each read's timeout (sts_api waits up to an hour)."""
    real = urllib.request.urlopen

    def opener(req: Any, data: Any = None, timeout: Any = None, *a: Any, **kw: Any) -> Any:
        method = req.get_method() if isinstance(req, urllib.request.Request) else ("POST" if data else "GET")
        if method != "GET" or data is not None:
            raise SnapshotError(f"refused {method} {getattr(req, 'full_url', req)}: the snapshot only reads")
        return real(req, data, seconds, *a, **kw)

    urllib.request.urlopen = opener  # type: ignore[assignment]
    try:
        yield
    finally:
        urllib.request.urlopen = real  # type: ignore[assignment]


def secret_name(name: Any) -> bool:
    """A key or a setting name that names a person or a credential."""
    text = str(name).lower()
    return text in DROPPED_KEYS or any(word in text for word in ("token", "password", "secret"))


def scrub(value: Any) -> Any:
    """The value without secret-named keys, and without name/value rows (GET /settings) of such a name."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if not secret_name(k)}
    if isinstance(value, list):
        return [scrub(v) for v in value if not (isinstance(v, dict) and secret_name(v.get("name", "")))]
    return value


def by_id(rows: list[Any]) -> list[Any]:
    """The rows in id order; a row that is not an object with a whole-number id stops the pull."""
    bad = [r for r in rows if not (isinstance(r, dict) and str(r.get("id", "")).isdigit())]
    if bad:
        raise SnapshotError(f"STS gave {len(bad)} row(s) without a whole-number id, such as {bad[0]!r}")
    return sorted(rows, key=lambda r: int(r["id"]))


def read_stations(api: Any) -> list[dict[str, Any]]:
    """GET /stations, and GET /stations/{id} for each row the list gives without its instructions."""
    rows = by_id(api.get_all("/stations"))
    if all("instructions" in r for r in rows):
        return rows
    return [r if "instructions" in r else api.get(f"/stations/{r['id']}") for r in rows]


def read_all(api: Any, sync: Any) -> dict[str, Any]:
    """Every kind of the snapshot, through the sync module's readers where it has one."""
    details = sync.fetch_job_details()
    stations = read_stations(api)
    names = {int(s["id"]): s.get("name", "") for s in stations}
    locations = sync.fetch_locations()
    for loc in locations:
        loc["station_name"] = names.get(int(loc["station"]), "")
    return {
        "locations": locations,
        "shipments": sync.fetch_shipments(*sync.fetch_lookup_maps()),
        "commodities": by_id(api.get_all("/commodities")),
        "car_codes": by_id(api.get_all("/car-codes")),
        "cars": by_id(api.get_all("/cars")),
        "stations": stations,
        "jobs": sync.fetch_jobs(details),
        "pickup_criteria": sync.fetch_pickup_criteria(details),
        "settings": api.get("/settings"),
    }


def car_live_sts() -> ModuleType:
    """The car workflow's live-STS module, for its operating-flag and local-target helpers."""
    use("ops/hart-ops/card_pipeline")
    import car_live_sts as module

    return module


def operating_reason() -> str | None:
    """The operating flag's reason when it is set (car_live_sts reads tools/hosts/operating.sh)."""
    module = car_live_sts()
    try:
        return module.operating_reason()  # type: ignore[no-any-return]
    except module.LiveStsError as err:
        raise SnapshotError(str(err)) from err


def target_is_local(url: str) -> bool:
    return car_live_sts().target_is_local(url)  # type: ignore[no-any-return]


def dump(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def write_snapshot(out: Path, kinds: dict[str, Any], meta: dict[str, Any]) -> None:
    """Each kind's file, then meta.json; a file is replaced only once its new text is written. The old meta.json
    goes first, so a write that stops part-way leaves no meta.json and compare refuses the mixed folder."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "meta.json").unlink(missing_ok=True)
    for name, text in [*((k, dump(scrub(kinds[k]))) for k in KINDS), ("meta", dump(meta))]:
        tmp = out / f".{name}.json.tmp"
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(out / f"{name}.json")


def pull(
    out: Path,
    helpers: Callable[[], tuple[Any, Any]] = load_helpers,
    operating: Callable[[], str | None] = operating_reason,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    """Read every kind and write the snapshot; returns the row count per kind."""
    api, sync = helpers()
    url = api.base_url()
    if not target_is_local(url):
        reason = operating()
        if reason:
            raise SnapshotError(f"the operating flag is set ({reason}); {url} is not read")
    try:
        with read_only_requests():
            health = api.get("/health")
            stack = health.get("stack", "") if isinstance(health, dict) else ""
            if out.resolve() == SNAPSHOT_DIR.resolve() and stack != "live":
                raise SnapshotError(
                    f"{url} is stack '{stack or 'unknown'}', not live; the snapshot folder holds only the "
                    "live STS (pass --out for another folder)"
                )
            kinds = scrub(read_all(api, sync))
    except api.ApiError as err:
        raise SnapshotError(f"STS at {url} refused the read: {err}") from err
    except (OSError, ValueError, TypeError, KeyError) as err:
        raise SnapshotError(
            f"cannot read STS at {url} (a timeout, or a row missing a field the readers need): "
            f"{type(err).__name__}: {err}"
        ) from err
    counts = {k: len(v) if isinstance(v, (list, dict)) else 0 for k, v in kinds.items()}
    meta = {
        "source": url,
        "stack": stack,
        "taken_at": now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "counts": counts,
        "built_by": "ops/hart-ops/sts/sts_snapshot.py pull",
    }
    write_snapshot(out, kinds, meta)
    return counts


# --- compare ---------------------------------------------------------------------------------------


@dataclass
class KindReport:
    kind: str
    master: Path
    missing_master: bool = False
    only_master: list[str] = field(default_factory=list)
    only_sts: list[str] = field(default_factory=list)
    diffs: list[tuple[str, str, str, str]] = field(default_factory=list)  # code, column, master, sts
    not_compared: list[str] = field(default_factory=list)

    @property
    def differs(self) -> bool:
        return bool(self.only_master or self.only_sts or self.diffs)


def same(master: str, sts: Any) -> bool:
    """Equal as text, or as numbers ("1" and 1.0); None and "" are the same blank."""
    a = master.strip()
    b = "" if sts is None else str(sts).strip()
    if isinstance(sts, bool):
        b = "yes" if sts else "no"
    if a == b:
        return True
    try:
        return float(a) == float(b)
    except ValueError:
        return False


def read_snapshot_kind(snapshot: Path, kind: str) -> list[dict[str, Any]]:
    path = snapshot / f"{kind}.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise SnapshotError(f"cannot read the snapshot {path}: {err} (run make sts-snapshot first)") from err
    if not isinstance(rows, list):
        raise SnapshotError(f"{path} is not a list of rows")
    return rows


def compare_kind(kind: str, master: Path, sts_rows: list[dict[str, Any]], key: str = "code") -> KindReport:
    report = KindReport(kind, master)
    if not master.is_file():
        report.missing_master = True
        return report
    with master.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = list(reader.fieldnames or [])
        rows = list(reader)
    if key not in columns:
        raise SnapshotError(f"{master} has no '{key}' column")
    sts = {str(r.get(key, "")): r for r in sts_rows}
    fields = {f for r in sts_rows for f in r}
    compared = [c for c in columns if c != key and c in fields]
    report.not_compared = [c for c in columns if c != key and c not in fields]
    seen: set[str] = set()
    for line, row in enumerate(rows, start=2):
        code = (row.get(key) or "").strip()
        if not code or code in seen:
            raise SnapshotError(f"{master} line {line}: {'blank' if not code else 'repeated'} {key} {code!r}")
        seen.add(code)
        live = sts.get(code)
        if live is None:
            report.only_master.append(code)
            continue
        for col in compared:
            if not same(row.get(col) or "", live.get(col)):
                report.diffs.append(
                    (code, col, row.get(col) or "", "" if live.get(col) is None else str(live.get(col)))
                )
    report.only_sts = sorted(c for c in sts if c not in seen)
    return report


def print_report(report: KindReport, out: Any) -> None:
    rel = report.master.relative_to(HART_ROOT) if report.master.is_relative_to(HART_ROOT) else report.master
    if report.missing_master:
        print(f"{report.kind}: no master yet ({rel} does not exist; lane R2 seeds it from the snapshot)", file=out)
        return
    if not report.differs:
        print(f"{report.kind}: {rel} agrees with the snapshot", file=out)
    else:
        print(f"{report.kind}: {rel} differs from the snapshot", file=out)
        for code in report.only_master:
            print(f"  only in the master: {code}", file=out)
        for code in report.only_sts:
            print(f"  only in STS: {code}", file=out)
        for code, col, want, got in report.diffs:
            print(f"  {code} {col}: master {want!r}, STS {got!r}", file=out)
    if report.not_compared:
        print(f"  not compared (no such field in the snapshot): {', '.join(report.not_compared)}", file=out)


def master_kinds(
    locations: Path = LOCATIONS_MASTER,
    shipments: Path = SHIPMENTS_MASTER,
    stations: Path | None = STATIONS_MASTER,
    jobs: Path | None = JOBS_MASTER,
) -> list[tuple[str, Path, str]]:
    """(snapshot kind, master, key column) for each master compared; a None master is left out."""
    kinds = [
        ("locations", locations, "code"),
        ("shipments", shipments, "code"),
        ("stations", stations, "name"),
        ("jobs", jobs, "name"),
    ]
    return [(kind, master, key) for kind, master, key in kinds if master is not None]


def compare(
    snapshot: Path,
    locations: Path,
    shipments: Path,
    stations: Path | None = None,
    jobs: Path | None = None,
    *,
    out: Any = sys.stdout,
) -> int:
    """The snapshot against each master given; stations and jobs only when their master is passed."""
    meta_path = snapshot / "meta.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise SnapshotError(f"cannot read {meta_path}: {err} (run make sts-snapshot first)") from err
    print(
        f"snapshot of {meta.get('source', '?')} ({meta.get('stack', '?')}), taken {meta.get('taken_at', '?')}", file=out
    )
    reports = [
        compare_kind(kind, master, read_snapshot_kind(snapshot, kind), key)
        for kind, master, key in master_kinds(locations, shipments, stations, jobs)
    ]
    for report in reports:
        print_report(report, out)
    return 1 if any(r.differs for r in reports) else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_pull = sub.add_parser("pull", help="GET every kind from STS_API_URL into the snapshot folder")
    p_pull.add_argument("--out", type=Path, default=SNAPSHOT_DIR, help="folder to write (default: %(default)s)")
    p_cmp = sub.add_parser("compare", help="the snapshot against the STS-shaped masters")
    p_cmp.add_argument("--snapshot", type=Path, default=SNAPSHOT_DIR)
    p_cmp.add_argument("--locations", type=Path, default=LOCATIONS_MASTER)
    p_cmp.add_argument("--shipments", type=Path, default=SHIPMENTS_MASTER)
    p_cmp.add_argument("--stations", type=Path, default=STATIONS_MASTER)
    p_cmp.add_argument("--jobs", type=Path, default=JOBS_MASTER)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "pull":
            counts = pull(args.out)
            print(f"wrote {args.out}: " + ", ".join(f"{k} {n}" for k, n in counts.items()))
            return 0
        return compare(args.snapshot, args.locations, args.shipments, args.stations, args.jobs)
    except SnapshotError as err:
        print(f"sts_snapshot: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
