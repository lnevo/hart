from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import budget_forecast  # noqa: E402
import build  # noqa: E402
import capacity  # noqa: E402
import pool_lines  # noqa: E402

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
USAGE = ".cache/hart/usage"


def mac(load1: float = 1.0) -> capacity.Snapshot:
    return capacity.Snapshot(8, load1, load1, 0, 8, 1, 0)


def box(state: str = "up", busy: int = 0) -> capacity.Remote:
    return capacity.Remote(state, 2, busy, 16, "box.example")


class Home(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        # why: only the made-up HOME is read, so no HART_ path of this host counts
        kept = {k: v for k, v in os.environ.items() if not k.startswith(("HART_", "WIN_RUN_", "API_JOBS_"))}
        env = mock.patch.dict(os.environ, kept | {"HOME": str(self.home)}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        for name, value in (("RESERVE_UNTIL", "2027-01-20T12:00"), ("USE_ALL_BY", "2027-01-20T19:00")):
            pinned = mock.patch.object(budget_forecast, name, value)
            pinned.start()
            self.addCleanup(pinned.stop)
        asked = mock.patch.object(pool_lines.engineer, "ask", return_value=None)
        asked.start()
        self.addCleanup(asked.stop)

    def put(self, rel: str, text: str) -> None:
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def lines(self, snapshot=mac, remote=box) -> dict[str, str]:
        return dict(line.split(": ", 1) for line in pool_lines.lines(snapshot, remote, NOW))


class Slots(Home):
    def test_nothing_probes_windows_while_the_flag_is_set(self) -> None:
        self.put(".hart_operating", "by=agent\ntask=x\n")
        with (
            mock.patch.object(capacity, "host_setting", return_value="22"),
            mock.patch.object(capacity.socket, "create_connection") as connect,
        ):
            line = self.lines(remote=capacity.remote_snapshot)["windows"]
        connect.assert_not_called()
        self.assertTrue(line.startswith("blocked: ") and line.endswith("not probed"), line)


class Public(Home):
    def rows(self, snapshot=mac, remote=box) -> dict[str, tuple]:
        found = pool_lines.rows(snapshot, remote, NOW)
        return {r["name"]: (r["state"], r["why"], r["age_min"]) for r in found}

    def test_the_rows_name_no_host_path_or_command(self) -> None:
        for state, want in (
            ("up", ("free", "2 of 2 job slots free", 0)),
            ("operating", ("blocked", "the operating flag is set", 0)),
            ("unreachable", ("blocked", "it did not answer", 0)),
            ("unset", ("no reading", "not set up", None)),
        ):
            with self.subTest(state=state):
                self.assertEqual(self.rows(remote=lambda state=state: box(state))["windows"], want)
        self.assertEqual(self.rows()["api"], ("no reading", "", None))
        budget_forecast.save_balance(
            budget_forecast.balance_path(), budget_forecast.Reading(60, NOW - timedelta(days=8))
        )
        self.assertEqual(self.rows()["api"], ("free", "$0.00 of $25.00 spent today, 0 jobs running", 8 * 24 * 60))
        self.put(".cache/hart/launch-log.tsv", "damaged\n")
        text = json.dumps(self.rows(remote=lambda: box("unreachable")))
        for secret in ("box.example", str(self.home), "make ", "HART_"):
            self.assertNotIn(secret, text)

    def test_a_pool_that_cannot_be_read_says_so_and_the_others_go_on(self) -> None:
        def broken() -> capacity.Remote:
            raise ImportError("box.example at 192.0.2.7, /Users/someone")

        got = self.rows(remote=broken)
        for secret in ("box.example", "192.0.2.7", "/Users/"):
            self.assertNotIn(secret, json.dumps(got))
        self.assertEqual(got["windows"], ("no reading", "its source could not be read", None))
        self.assertEqual(got["mac"], ("free", "8 agents free, light or editing, 1 heavy jobs free", 0))


class Failures(Home):
    def test_one_failing_pool_does_not_stop_the_others(self) -> None:
        self.put(f"{USAGE}/cursor.json", "not json")
        self.put(".cache/hart/statusline/plan-usage.json", '{"five_hour": {"percent": "x"}}')

        def broken() -> capacity.Snapshot:
            raise OSError("no load average")

        got = self.lines(broken)
        self.assertEqual(tuple(got), build.POOLS)
        self.assertEqual(got["mac"], "no reading: its source could not be read (OSError)")
        for pool in ("claude plan", "grok"):
            self.assertTrue(got[pool].startswith("no reading: its source could not be read"), got[pool])
        self.assertTrue(got["windows"].startswith("free: "), got["windows"])


if __name__ == "__main__":
    unittest.main()
