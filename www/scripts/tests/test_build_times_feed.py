"""The build-times feed builder: wiki/projects/gm-pages.md, lane L5."""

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

hartlib.root.use("www/scripts")
import build_times_feed as feed  # noqa: E402
from build_times_series import SERIES  # noqa: E402


class Points(unittest.TestCase):
    def test_a_point_read_again_replaces_the_earlier_one_and_the_rest_are_kept(self) -> None:
        old = [["2026-12-19T01:07:00Z", 800], ["2026-12-18T01:00:00Z", 5]]
        new = [["2026-12-19T01:07:00Z", 720]]
        self.assertEqual(feed.merge(old, new, width=1), [old[1], new[0]])
        self.assertEqual(len(feed.merge(old, new)), 3)

    def test_a_rebuilt_series_keeps_points_older_than_the_log_and_replaces_the_ones_inside_it(self) -> None:
        old = [["2026-11-01T00:00:00Z", 30, "cold"], ["2026-12-15T00:00:00Z", 999, "cold"]]
        new = [["2026-12-15T00:00:00Z", 20, "cold"]]
        docs = next(s for s in SERIES if s.id == "docs-checks")
        entry = feed.series_entry(docs, {"points": old, "cpu": old}, new, new, {}, "2026-12-01T00:00:00Z")
        self.assertEqual((entry["points"], entry["cpu"]), ([old[0], new[0]], [old[0], new[0]]))

    def test_a_point_gets_its_host_as_a_trailing_string_once_and_only_when_known(self) -> None:
        points = [["2026-12-20T10:00:00Z", 9], ["2026-12-20T10:00:01Z", 9], ["2026-12-20T10:00:00Z", 9, "mac"]]
        got = feed.with_hosts(points, {"2026-12-20T10:00:00Z": "windows"})
        self.assertEqual(got, [["2026-12-20T10:00:00Z", 9, "windows"], points[1], points[2]])

    def test_a_branch_name_holding_localhost_is_dropped_from_a_point_and_the_rest_stays(self) -> None:
        # why: the published tree may not name local hosts; no other test covers scrub()
        points = [
            ["2026-12-15T00:00:00Z", 30, "cold", 7, "abc", "fix-localhost-run"],
            ["2026-12-16T00:00:00Z", 20, "warm"],
        ]
        self.assertEqual(
            feed.scrub(points),
            [["2026-12-15T00:00:00Z", 30, "cold", 7, "abc", None], ["2026-12-16T00:00:00Z", 20, "warm"]],
        )

    def test_tag_counts_say_tagged_against_untagged_per_tag(self) -> None:
        points = {
            "ci-pr": [
                ["t1", 1, "full", "cold", 1, "a"],
                ["t2", 1, "full", "warm", 1, "b"],
                ["t3", 1, "docs", None, 2, "c"],
                ["t4", 1],
            ],
            "ci-pr-runs": [["t1", 1, "failure", None, None, None]],
        }
        got = feed.tag_counts(points, [])
        self.assertEqual(got["ci_pr_path"], {"full": 2, "docs": 1, "light": 0, "untagged": 1})
        self.assertEqual(got["ci_pr_cache_full"], {"cold": 1, "warm": 1, "untagged": 0})
        self.assertEqual(got["ci_pr_runs_path"], {"full": 0, "docs": 0, "light": 0, "untagged": 1})


class Build(unittest.TestCase):
    def test_the_points_cpu_and_step_tables_stay_when_the_log_has_been_cleared(self) -> None:
        words = "run=r1 host=mac"
        steps = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        lines = [
            [f"2026-12-20T01:0{n}:00Z", "ready", step, "10", "ok", "", "wt", "", "", "", words, "2.0"]
            for n, step in enumerate(steps)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "log.tsv"
            log.write_text("\n".join("\t".join(line) for line in lines) + "\n", encoding="utf-8")
            with mock.patch.multiple(feed.build_times_code, code_size=mock.DEFAULT, code_files=mock.DEFAULT):
                first = feed.build({}, 30, False, log)
                log.write_text("", encoding="utf-8")
                second = feed.build(first, 30, False, log)
        total = next(s for s in first["series"] if s["id"] == "ready-total")
        self.assertEqual(total["points"], [["2026-12-20T01:07:00Z", 80, "mac"]])
        self.assertEqual(total["cpu"], [["2026-12-20T01:07:00Z", 16.0]])
        self.assertNotIn("panels-warm", {s["id"] for s in first["series"]})
        for block in ("series", "station_steps", "panel_steps"):
            self.assertEqual(second[block], first[block])


class Main(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out, self.copy = self.root / "www/build-times.json", self.root / "cache/last-feed.json"

    def main(self, built: dict | None = None) -> tuple[int, str]:
        err = io.StringIO()
        argv = ["build_times_feed.py", "--out", str(self.out), "--no-github"]
        with (
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(feed.build_times_last, "LAST", self.copy),
            mock.patch.object(feed.build_times_last, "seed_from_git", return_value=False),
            mock.patch.object(feed.paths, "timings_log", return_value=None),
            mock.patch.object(feed, "land_dir", return_value=self.root / "runs"),
            mock.patch.object(feed, "build", return_value=built or {"series": []}),
            contextlib.redirect_stderr(err),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return feed.main(), err.getvalue()

    def test_main_stops_when_no_feed_reads_and_git_has_none(self) -> None:
        self.out.parent.mkdir(parents=True)
        self.out.write_text("{trunc", encoding="utf-8")
        code, err = self.main()
        self.assertEqual(code, 1)
        self.assertIn("build-times feed not built: no build-times feed could be read", err)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "{trunc")
        self.assertFalse(self.copy.exists())

    def test_main_writes_the_feed_and_the_copy_whole(self) -> None:
        self.assertEqual(self.main({"series": []})[0], 0)
        self.assertEqual(json.loads(self.out.read_text(encoding="utf-8")), {"series": []})
        self.assertEqual(self.copy.read_text(encoding="utf-8"), self.out.read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in self.out.parent.iterdir()], ["build-times.json"])


if __name__ == "__main__":
    unittest.main()
