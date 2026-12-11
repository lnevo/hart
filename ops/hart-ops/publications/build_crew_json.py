#!/usr/bin/env python3
"""Build www/data/crew.json from the crew master ops/hart-ops/data/crew.json (ADR-039); the site writes it.

    python3 ops/hart-ops/publications/build_crew_json.py --check   exit 1 when www/data/crew.json differs from a build
    python3 www/scripts/site_views.py --tracked                    write it (make publications does)

build() is what www/scripts/site_views.py registers for data/crew.json; this script writes nothing.

The text is crew_master.build(), the one writer of www/data/crew.json (hartlib.ops.map_revision calls it too, when a
title block change reaches the station maps in make panels): the master less its docx-only fields, the spot sheet's industry names and
anchors from ops/hart-ops/data/industries.csv, and the schematic's revision and date from the title block
(hartlib.ops.map_revision.fields). It first runs crew_schema.problems() and
stops on any. Edit the master, never www/data/crew.json.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/publications")
import crew_master  # noqa: E402
from hartlib.ops.map_revision import fields  # noqa: E402

OUT = crew_master.SITE


def build() -> str:
    try:
        return crew_master.build(fields())
    except ValueError as e:
        raise SystemExit(f"build_crew_json: {e}") from e


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--check", action="store_true", help="exit 1 when www/data/crew.json is stale (the only mode)")
    ap.parse_args(argv)
    text = build()
    rel = OUT.relative_to(crew_master.REPO)
    current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
    if current != text:
        print(f"build_crew_json: {rel} differs from a build of the crew master; run make publications")
        return 1
    print(f"build_crew_json: {rel} is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
