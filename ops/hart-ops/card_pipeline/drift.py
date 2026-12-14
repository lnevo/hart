"""make drift: the masters against their copies, read only (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict
from pathlib import Path

from drift_kinds import live
from drift_kinds.car import CAR_ROSTERS, car_sides
from drift_kinds.core import COPY_NOTES, HART_ROOT, Side, rel
from drift_kinds.loco import ENGINE_ROSTERS, loco_sides
from drift_kinds.output import report, summary
from drift_kinds.registry import collect
from drift_kinds.sts import sts_sides

from hartops import operations

# why: the tests reach the kinds' names through this entry point
__all__ = [
    "CAR_ROSTERS",
    "COPY_NOTES",
    "ENGINE_ROSTERS",
    "HART_ROOT",
    "Side",
    "car_sides",
    "collect",
    "live",
    "loco_sides",
    "main",
    "operations",
    "rel",
    "report",
    "sts_sides",
    "summary",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "The masters (locos, cars, trains, industries, spots and the STS masters) against their copies, read only. "
            "--live compares with copies fetched now from the Pi and the STS instead of the repo's."
        )
    )
    parser.add_argument("--json", metavar="FILE", help="write the JSON summary to FILE (- prints it instead of text)")
    parser.add_argument("--all", action="store_true", help="list every record, not the first 20")
    parser.add_argument(
        "--live",
        action="store_true",
        help="fetch the Pi's Operations Pro and DecoderPro rosters and the STS read only into a temporary folder "
        "and compare with those; refused while the operating flag is set",
    )
    args = parser.parse_args(argv)
    head: list[str] = []
    try:
        if args.live:
            sides, sources = live.collect()
            head = [*live.header(sources), ""]
        else:
            sides, sources = collect(), []
        out = summary(sides)
        if args.live:
            out["live"] = [asdict(s) | {"path": None} for s in sources]
        data = json.dumps(out, indent=2) + "\n"
        if args.json and args.json != "-":
            Path(args.json).write_text(data, encoding="utf-8")
    except live.LiveError as err:
        print(f"drift: {err}", file=sys.stderr)
        return 2
    except (OSError, KeyError, ValueError, ET.ParseError, operations.OpsDataError) as err:
        print(f"drift: {err!r}", file=sys.stderr)
        return 2
    sys.stdout.write(data if args.json == "-" else "\n".join([*head, *report(sides, args.all)]) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
