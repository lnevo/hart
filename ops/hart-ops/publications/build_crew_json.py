#!/usr/bin/env python3
"""The site's data/crew.json, built from the crew master (ADR-039); it is not committed (ADR-036).

    python3 ops/hart-ops/publications/build_crew_json.py           print it
    python3 ops/hart-ops/publications/build_crew_json.py --check   build it in memory; exit 1 when it does not build

The text is crew_master.build(): the master less its docx-only fields, the spot sheet's industry names and
anchors from ops/hart-ops/data/industries.csv, and the schematic's revision and date from the title block
(hartops.map_revision.fields). It first runs crew_schema.problems() and stops on any.
jmri/build/site/site_package.py takes it from here for the site build and the preview.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/lib")

use("ops/hart-ops/publications")
import crew_master  # noqa: E402
from hartops.map_revision import fields  # noqa: E402

OUT_REL = "data/crew.json"  # its path in the site


def build() -> str:
    try:
        return crew_master.build(fields())
    except ValueError as e:
        raise SystemExit(f"build_crew_json: {e}") from e


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--check", action="store_true", help="build it in memory and print no JSON")
    args = ap.parse_args(argv)
    text = build()
    print(f"build_crew_json: {OUT_REL} builds" if args.check else text, end="\n" if args.check else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
