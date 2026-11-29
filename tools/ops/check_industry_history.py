#!/usr/bin/env python3
"""Check ops/hart-ops/data/industry_history.csv (ruling 7 of 2026-11-28) beyond what its sidecar checks.

    python3 tools/ops/check_industry_history.py

hartlib.operations.read_industry_history reads it: every industry of industries.csv has a row and every row's
industry is one, the years are four digits (era_to may be present), no era ends before it starts, the verified
cell is yes, sts only or unverified, and no industry repeats a line. Prints the count per verified value and exits
0, or prints the first problem and exits 1.
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hartlib" / "src"))
from hartlib import operations  # noqa: E402


def main() -> int:
    try:
        history = operations.read_industry_history()
    except operations.OpsDataError as exc:
        print(f"check_industry_history: {exc}", file=sys.stderr)
        return 1
    counts = Counter(r.verified for rows in history.values() for r in rows)
    said = ", ".join(f"{counts[v]} {v}" for v in operations.HISTORY_VERIFIED)
    print(f"check_industry_history: {len(history)} industries, {sum(counts.values())} rows ({said})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
