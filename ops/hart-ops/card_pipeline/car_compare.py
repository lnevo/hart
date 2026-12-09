"""bin/cars compare: report how each tool differs from the car repository. Reads only.

The sections are roster ids per tool, the out-of-service flags, the field differences (car_fields)
and, with --live-sts, the live STS (car_live_sts). The STS seed is retired and not read here.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from car_fields import NOT_CARS, field_targets, print_diffs
from car_live_sts import print_live_sts
from car_ops_roster import ops_ids, ops_out_of_service
from car_records import CarRow, FieldDiff
from car_repo import (
    OPS,
    STS_HELPERS,
    out_of_service_ids,
    read_rows,
    row_id,
)

URL_NEEDS_LIVE = "--sts-url only applies together with --live-sts"


def print_if_present(path: Path, show_all: bool, make_diffs: Callable[[], list[FieldDiff]]) -> None:
    """Print make_diffs() for a tool file, or say the file is missing instead of reporting 0."""
    if not path.is_file():
        print(f"  Cannot check: {path} is missing")
        return
    print_diffs(make_diffs(), show_all)


def print_field_sections(rows: list[CarRow], ops_path: Path, show_all: bool) -> None:
    """Field differences for cars present in the repository and a tool (read only)."""
    for _key, heading, path, make_diffs in field_targets(rows, ops_path):
        print(f"\n{heading}:")
        print_if_present(path, show_all, make_diffs)


def id_drift(master: set[str], locos: set[str], ids: set[str]) -> tuple[list[str], list[str]]:
    return sorted(master - locos - ids), sorted(ids - master)


def print_id_sections(master: set[str], locos: set[str], ops_live: Path) -> None:
    """Roster ids missing from, or extra in, the roster export and Operations Pro."""
    targets = {
        "Roster export": ops_ids(OPS),
        "Operations Pro": ops_ids(ops_live),
    }
    for name, ids in targets.items():
        missing, extra = id_drift(master, locos, ids)
        print(f"\n{name}: {len(ids)} cars")
        print(f"  Missing there: {len(missing)} {' '.join(missing)}")
        print(f"  Not in repository: {len(extra)} {' '.join(extra)}")


def print_service(rows: list[CarRow], ops_live: Path) -> None:
    out = out_of_service_ids(rows)
    print(f"\nOut of service in the repository: {len(out)} {' '.join(sorted(out))}")
    live_flags = ops_out_of_service(ops_live)
    print(f"  Operations Pro should add: {' '.join(sorted(out - live_flags)) or 'none'}")
    print(f"  Operations Pro should clear: {' '.join(sorted(live_flags - out)) or 'none'}")
    subprocess.run([sys.executable, str(STS_HELPERS / "tools/sync_hart_status.py"), "--check"], check=False)


def cmd_compare(args: argparse.Namespace) -> int:
    rows, _ = read_rows()
    ops_live = Path(args.ops_live)
    master = {row_id(r) for r in rows if row_id(r)}
    locos = {row_id(r) for r in rows if (r.get("car_type") or "") in NOT_CARS}
    print_id_sections(master, locos, ops_live)
    print_service(rows, ops_live)
    show_all = getattr(args, "all", False)
    if getattr(args, "sts_url", None) and not getattr(args, "live_sts", False):
        print(URL_NEEDS_LIVE, file=sys.stderr)
        return 2
    print_field_sections(rows, ops_live, show_all)
    if getattr(args, "live_sts", False):
        if getattr(args, "sts_url", None):
            os.environ["STS_API_URL"] = args.sts_url  # this run only
        return print_live_sts(rows, show_all)
    return 0
