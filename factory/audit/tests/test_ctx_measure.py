from __future__ import annotations

import json
import sys
import tempfile
import unittest
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ctx_measure  # noqa: E402


def turn(at: str, mid: str, read: int, made: int, side: bool = False) -> dict:
    use = {"input_tokens": 1000, "cache_read_input_tokens": read, "cache_creation_input_tokens": made}
    return {"timestamp": at, "isSidechain": side, "message": {"id": mid, "usage": use, "output_tokens": 0}}


def scanned(rows: list[dict], since: str, until: str) -> dict[str, Counter]:
    tz = datetime.now().astimezone().tzinfo
    days: dict[str, Counter] = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "s.jsonl")
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        lo, hi = (datetime.fromisoformat(d).replace(tzinfo=tz) for d in (since, until))
        ctx_measure.scan(path, lo, hi, days)
    return days


class Measures(unittest.TestCase):
    def test_window_sidechains_big_turns_compactions_and_cold_rewrites(self) -> None:
        rows = [
            turn("2026-12-10T15:00:00Z", "a", 10_000, 0),
            turn("2026-12-10T15:00:00Z", "a", 10_000, 0),  # why: a repeated message id counts once
            turn("2026-12-10T15:05:00Z", "b", 250_000, 0),
            turn("2026-12-10T17:00:00Z", "c", 0, 150_000),  # why: two hours idle, then a mostly new cache
            turn("2026-12-10T17:01:00Z", "d", 300_000, 0, side=True),
            {"timestamp": "2026-12-10T17:02:00Z", "type": "system", "subtype": "compact_boundary"},
            turn("2026-12-12T15:00:00Z", "e", 300_000, 0),  # why: outside the window
        ]
        total = sum(scanned(rows, "2026-12-10", "2026-12-11").values(), Counter())
        self.assertEqual((total["turns"], total["big_turns"]), (3, 1))
        self.assertEqual((total["compactions"], total["cold"]), (1, 1))

    def test_daily_lines(self) -> None:
        rows = [turn("2026-12-10T15:00:00Z", "a", 250_000, 0), turn("2026-12-11T15:00:00Z", "b", 10_000, 0)]
        days = scanned(rows, "2026-12-10", "2026-12-12")
        self.assertEqual(sorted(days), ["2026-12-10", "2026-12-11"])
        self.assertEqual((days["2026-12-10"]["big_turns"], days["2026-12-11"]["big_turns"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
