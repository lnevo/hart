from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ctx_measure  # noqa: E402


def turn(at: str, mid: str, read: int, made: int, side: bool = False) -> dict:
    use = {"input_tokens": 1000, "cache_read_input_tokens": read, "cache_creation_input_tokens": made}
    return {"timestamp": at, "isSidechain": side, "message": {"id": mid, "usage": use, "output_tokens": 0}}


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
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "s.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            out = io.StringIO()
            argv = ["ctx_measure", "--since", "2026-12-10", "--until", "2026-12-11", "--folder", tmp]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
                self.assertEqual(ctx_measure.main(), 0)
        text = out.getvalue()
        self.assertIn("3 main turns", text)
        self.assertIn("turns above 200k context: 33%", text)
        self.assertIn("auto-compactions: 1 ", text)
        self.assertIn("cold-cache rewrites after more than 60 min idle: 1", text)

    def test_daily_lines(self) -> None:
        rows = [turn("2026-12-10T15:00:00Z", "a", 250_000, 0), turn("2026-12-11T15:00:00Z", "b", 10_000, 0)]
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "s.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            out = io.StringIO()
            argv = ["ctx_measure", "--since", "2026-12-10", "--until", "2026-12-12", "--folder", tmp, "--daily"]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
                ctx_measure.main()
        days = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([d["day"] for d in days], ["2026-12-10", "2026-12-11"])
        self.assertEqual((days[0]["big_turns"], days[1].get("big_turns", 0)), (1, 0))


if __name__ == "__main__":
    unittest.main()
