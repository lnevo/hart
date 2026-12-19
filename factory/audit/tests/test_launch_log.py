from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import launch_log  # noqa: E402

NOW = datetime(2026, 12, 19, 8, 0, tzinfo=timezone(timedelta(hours=-5)))


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = launch_log.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Record(unittest.TestCase):
    def test_a_launch_is_one_tab_separated_line_with_time_pool_cap_brief_and_name(self):
        launch = launch_log.make("API", "$4.50", "L2", "spend job", NOW)
        self.assertEqual(launch_log.line(launch), "2026-12-19T08:00:00-05:00\tapi\t4.5\tL2\tspend job\n")
        self.assertEqual(launch_log.parse(launch_log.line(launch)), launch)

    def test_missing_cap_and_brief_are_written_as_a_dash(self):
        launch = launch_log.make("plan", "", "", "process-engineer", NOW)
        self.assertEqual(launch_log.line(launch).split("\t")[2:4], ["-", "-"])

    def test_bad_input_is_refused(self):
        for args in (
            ("bogus", "1", "", "x"),
            ("api", "", "", "x"),
            ("plan", "-1", "", "x"),
            ("plan", "nan", "", "x"),
            ("plan", "lots", "", "x"),
            ("plan", "", "", " "),
            ("plan", "", "a\tb", "x"),
            ("plan", "", "", "two\nlines"),
            ("api", "4", "L2\u2028x", "job"),
            ("api", "4", "L2\u2029x", "job"),
            ("api", "4", "L2\x85x", "job"),
            ("plan", "", "", "x" * 121),
        ):
            with self.subTest(args=args), self.assertRaises(launch_log.LaunchError):
                launch_log.make(*args, NOW)

    def test_read_splits_only_on_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "launch-log.tsv"
            path.write_text("2026-12-19T08:00:00-05:00\tapi\t4\tL2\u2028x\tjob\n", encoding="utf-8")
            self.assertEqual(
                launch_log.read(path), ([launch_log.parse("2026-12-19T08:00:00-05:00\tapi\t4\tL2\u2028x\tjob")], 0)
            )

    def test_appends_keep_earlier_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "launch-log.tsv"
            launch_log.append(path, launch_log.make("plan", "", "L1", "a", NOW))
            launch_log.append(path, launch_log.make("codex", "", "", "b", NOW))
            launches, unreadable = launch_log.read(path)
        self.assertEqual([x.name for x in launches], ["a", "b"])
        self.assertEqual(unreadable, 0)

    def test_cli_add_then_totals(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"HART_LAUNCH_LOG": f"{tmp}/l.tsv"}):
            self.assertEqual(run("add", "--pool", "api", "--cap", "4", "--brief", "L2", "--name", "job")[0], 0)
            self.assertEqual(run("add", "--pool", "grok", "--name", "scan")[0], 0)
            code, _, err = run("add", "--pool", "api", "--name", "no-cap")
            self.assertEqual(code, 2)
            self.assertIn("needs a cap", err)
            code, out, _ = run("totals")
            self.assertEqual(code, 0)
            self.assertEqual(out.strip(), "Launches by pool, last 7 days: api 1, $4.00 cap; grok 1")
            data = json.loads(run("totals", "--json")[1])
        self.assertEqual(data["pools"], {"api": {"launches": 1, "cap": 4.0}, "grok": {"launches": 1, "cap": 0.0}})


class Totals(unittest.TestCase):
    def test_totals_count_launches_and_sum_caps_by_pool_inside_the_window(self):
        text = (
            f"{(NOW - timedelta(days=8)).isoformat()}\tapi\t10\t-\told\n"
            f"{(NOW - timedelta(days=2)).isoformat()}\tapi\t4\tL2\ta\n"
            f"{(NOW - timedelta(hours=1)).isoformat()}\tapi\t3.5\t-\tb\n"
            f"{NOW.isoformat()}\tcloud\t-\t-\tc\n"
            "not a launch line\n"
            "2026-12-19T08:00:00\tplan\t-\t-\tno-zone\n"
            "\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "l.tsv"
            path.write_text(text, encoding="utf-8")
            result = launch_log.summary(path, NOW)
        self.assertEqual(result.pools["api"], launch_log.PoolTotal(2, 7.5))
        self.assertEqual(result.pools["cloud"], launch_log.PoolTotal(1, 0.0))
        self.assertNotIn("plan", result.pools)
        self.assertEqual(result.unreadable, 2)
        self.assertIn("2 unreadable lines", launch_log.render(result, 7))

    def test_no_log_yet_gives_none_and_quiet_totals_print_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"HART_LAUNCH_LOG": f"{tmp}/l.tsv"}):
            self.assertIsNone(launch_log.summary(Path(tmp) / "l.tsv", NOW))
            self.assertEqual(run("totals", "--quiet"), (0, "", ""))
            self.assertIn("no launch log yet", run("totals")[1])
            Path(f"{tmp}/l.tsv").write_text("", encoding="utf-8")
            self.assertEqual(run("totals", "--quiet"), (0, "", ""))

    def test_log_path_follows_the_shared_cache_folder(self):
        with patch.dict(os.environ, {"HART_CACHE": "/x/cache"}, clear=False):
            os.environ.pop("HART_LAUNCH_LOG", None)
            self.assertEqual(launch_log.log_path(), Path("/x/cache/launch-log.tsv"))
        with patch.dict(os.environ, {"HART_LAUNCH_LOG": "/y/log.tsv"}):
            self.assertEqual(launch_log.log_path(), Path("/y/log.tsv"))


if __name__ == "__main__":
    unittest.main()
