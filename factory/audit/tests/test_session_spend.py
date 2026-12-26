from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import headquarters  # noqa: E402
import session_spend as ss  # noqa: E402
import statusline_context as sl  # noqa: E402

T0 = datetime.fromisoformat("2026-12-19T22:00:00-05:00")
SID = "11111111-aaaa-4bbb-8ccc-222222222222"


def iso(hour: str) -> str:
    return f"2026-12-19T{hour}-05:00"


def _upsert_many(path: Path, name: str) -> None:
    for i in range(5):
        ss.upsert(path, name, "api", float(i), T0)


class SessionSpend(unittest.TestCase):
    def test_billed_to(self) -> None:
        self.assertEqual(ss.billed_to({}), "plan")
        self.assertEqual(ss.billed_to({"CLAUDE_CODE_OAUTH_TOKEN": "x"}), "plan")
        self.assertEqual(ss.billed_to({"ANTHROPIC_API_KEY": "k"}), "api")
        self.assertEqual(ss.billed_to({"ANTHROPIC_AUTH_TOKEN": "k"}), "api")
        self.assertEqual(ss.billed_to({"ANTHROPIC_API_KEY": ""}), "plan")

    def test_api_job_session_is_skipped(self) -> None:
        self.assertIsNone(ss.billed_to({"ANTHROPIC_API_KEY": "k", "HART_API_JOB": "20261219-1"}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.tsv"
            env = {"ANTHROPIC_API_KEY": "k", "HART_API_JOB": "j"}
            with patch.dict(os.environ, {"HART_API_SESSIONS": str(path)}):
                self.assertFalse(ss.record({"session_id": SID, "cost": {"total_cost_usd": 1}}, T0, env))
            self.assertFalse(path.exists())

    def test_upsert_keeps_one_row_with_latest_cost(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "sessions.tsv"
            ss.upsert(path, SID, "api", 1.0, T0)
            later = datetime.fromisoformat("2026-12-19T22:30:00-05:00")
            ss.upsert(path, SID, "api", 2.5, later)
            ss.upsert(path, "other", "plan", 9.0, later)
            rows = ss.load(path)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[SID][2], "2.5000")
            self.assertEqual(rows[SID][3], T0.isoformat())
            self.assertEqual(rows[SID][4], later.isoformat())
            self.assertNotIn("k", path.read_text())

    def test_record_rejects_bad_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"HART_API_SESSIONS": f"{tmp}/s.tsv"}):
            bad: list[Any] = [
                {},
                {"session_id": "../x", "cost": {"total_cost_usd": 1}},
                {"session_id": SID},
                {"session_id": SID, "cost": {"total_cost_usd": float("nan")}},
                {"session_id": SID, "cost": {"total_cost_usd": -1}},
                [],
                None,
            ]
            for data in bad:
                self.assertFalse(ss.record(data, T0, {}), data)

    def test_statusline_never_fails_on_recorder(self) -> None:
        import io

        out = io.StringIO()
        payload = json.dumps({"session_id": SID, "cost": {"total_cost_usd": 1}, "model": {"display_name": "M"}})
        with (
            patch.dict(
                os.environ,
                {
                    "HART_EVENTS_DIR": "off",
                    "HART_API_SESSIONS": "/nonexistent/s.tsv",
                    "HART_STATUSLINE_DIR": "/nonexistent/sl",
                },
            ),
            patch.object(ss, "record", side_effect=RuntimeError("boom")),
        ):
            self.assertEqual(sl.main(io.StringIO(payload), out), 0)
        self.assertIn("M", out.getvalue())

    def test_statusline_records(self) -> None:
        import io

        payload = json.dumps({"session_id": SID, "cost": {"total_cost_usd": 0.42}})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.tsv"
            env = {
                "HART_API_SESSIONS": str(path),
                "HART_STATUSLINE_DIR": tmp,
                "HART_EVENTS_DIR": tmp + "/ev",
                "ANTHROPIC_API_KEY": "k",
            }
            with patch.dict(os.environ, env):
                os.environ.pop("HART_API_JOB", None)
                sl.main(io.StringIO(payload), io.StringIO())
            self.assertEqual(ss.load(path)[SID][1:3], ["api", "0.4200"])

    def test_panel_subtracts_api_sessions_only(self) -> None:
        now = datetime.fromisoformat("2026-12-19T23:00:00-05:00")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ledger.tsv").write_text("id\tagent\tstatus\tcost_usd\tturns\tseconds\n", encoding="utf-8")
            (root / "bal.toml").write_text('balance = 60.29\nat = "2026-12-19T21:41:00-05:00"\n', encoding="utf-8")
            sess = root / "sessions.tsv"
            sess.write_text(
                ss.HEADER + "\n"
                f"a\tapi\t3.0000\t{iso('21:50:00')}\t{iso('22:50:00')}\n"
                f"b\tplan\t40.0000\t{iso('21:50:00')}\t{iso('22:50:00')}\n"
                f"c\tapi\t7.0000\t{iso('21:00:00')}\t{iso('22:50:00')}\n",
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {
                    "HART_API_BALANCE": str(root / "bal.toml"),
                    "HART_API_SESSIONS": str(sess),
                    "HART_API_JOBS_DIR": str(root),
                },
            ):
                spend = headquarters.api_spend(root / "ledger.tsv", now)
            assert spend is not None
            self.assertEqual(spend["left"], 57.29)
            self.assertEqual(spend["reading"], 60.29)
            self.assertEqual(spend["sessions"]["plan"], 40.0)
            self.assertEqual(spend["sessions"]["sessions"], 3)

    def test_parallel_upserts_keep_every_session(self) -> None:
        import multiprocessing

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.tsv"
            names = [f"s{i}" for i in range(3)]
            procs = [multiprocessing.Process(target=_upsert_many, args=(path, n)) for n in names]
            for p in procs:
                p.start()
            for p in procs:
                p.join(60)
                self.assertEqual(p.exitcode, 0)
            self.assertEqual(sorted(ss.load(path)), sorted(names))
            self.assertEqual([f.name for f in Path(tmp).iterdir() if f.name.startswith(".sessions-")], [])

    def test_failed_replace_leaves_no_temp_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.tsv"
            with patch.object(ss.os, "replace", side_effect=OSError("x")), self.assertRaises(OSError):
                ss.upsert(path, SID, "api", 1.0, T0)
            self.assertEqual([f.name for f in Path(tmp).iterdir() if f.name.startswith(".sessions-")], [])


if __name__ == "__main__":
    unittest.main()
