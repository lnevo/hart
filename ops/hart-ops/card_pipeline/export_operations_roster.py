#!/usr/bin/env python3
"""Export HART_MergedCarRoster.xml → OperationsCarRoster.xml for JMRI Operations Pro.

Operations Pro receives the full fleet (freight + passenger + caboose + MOW).
Edit inventory in ``data/image_metadata.csv`` and rebuild via ``build_car_roster_sor.py``.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT  # noqa: E402

from card_errors import CardPipelineError  # noqa: E402

DATA = REPO_ROOT / "ops/hart-ops/data"
MERGED = DATA / "HART_MergedCarRoster.xml"
OPERATIONS = DATA / "OperationsCarRoster.xml"


def export_roster() -> None:
    """Write OPERATIONS from MERGED with a fresh export stamp; CardPipelineError when MERGED is missing."""
    if not MERGED.is_file():
        raise CardPipelineError(f"Missing {MERGED} — run build_car_roster_sor.py first")

    text = MERGED.read_text(encoding="utf-8")
    stamp = datetime.now().strftime("%a %b %d %H:%M:%S %Y")
    if "<!--Merged HART" in text:
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if line.strip().startswith("<!--Merged HART"):
                lines[i] = (
                    f"  <!--Exported to Operations Pro — {stamp} "
                    f"(source: HART_MergedCarRoster.xml)-->"
                )
                break
        text = "\n".join(lines) + "\n"

    OPERATIONS.write_text(text, encoding="utf-8")
    print(f"Wrote {OPERATIONS.name} from {MERGED.name}")


def main() -> None:
    """The command: export the roster, a CardPipelineError printed and exit 1."""
    try:
        export_roster()
    except CardPipelineError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
