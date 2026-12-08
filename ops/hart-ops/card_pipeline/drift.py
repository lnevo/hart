"""make drift: the loco and car masters against their copies, read only (docs/data/drift.md)."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from drift_kinds.car import CAR_ROSTERS, car_sides
from drift_kinds.core import COPY_NOTES, HART_ROOT, Side, rel
from drift_kinds.loco import ENGINE_ROSTERS, loco_sides
from drift_kinds.output import report, summary
from drift_kinds.registry import collect
from drift_kinds.sts import sts_sides

from hartlib import operations

# why: the tests reach the kinds' names through this entry point
__all__ = [
    "CAR_ROSTERS",
    "COPY_NOTES",
    "ENGINE_ROSTERS",
    "HART_ROOT",
    "Side",
    "car_sides",
    "collect",
    "loco_sides",
    "main",
    "operations",
    "rel",
    "report",
    "sts_sides",
    "summary",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The loco and car masters against their copies, read only.")
    parser.add_argument("--json", metavar="FILE", help="write the JSON summary to FILE (- prints it instead of text)")
    parser.add_argument("--all", action="store_true", help="list every record, not the first 20")
    args = parser.parse_args(argv)
    try:
        sides = collect()
        data = json.dumps(summary(sides), indent=2) + "\n"
        if args.json and args.json != "-":
            Path(args.json).write_text(data, encoding="utf-8")
    except (OSError, KeyError, ValueError, ET.ParseError, operations.OpsDataError) as err:
        print(f"drift: {err!r}", file=sys.stderr)
        return 2
    sys.stdout.write(data if args.json == "-" else "\n".join(report(sides, args.all)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
